#!/usr/bin/env python3
"""Build a candidate 16 MiB SPI NOR image for the Cubie A5E.

The candidate keeps the reference boot0/boot_param, env and GPT locations,
rebuilds the TOC1 boot package with a patched U-Boot, and reuses the original
BL31 monitor, SCP and board DTB from the reference image.  It deliberately
does not include OP-TEE or the Android boot.img/rootfs.

Usage:
  python3 build_spinor_candidate.py <reference.img> <u-boot-prod.bin> \
      <out-dir> [u-boot-diag.bin]

The output directory receives boot0.bin, toc1.bin, env.bin, gpt.bin,
u-boot-item.bin, the full 16 MiB image, manifest.json and README.md.
"""
import hashlib
import json
import struct
import sys
import time
import zlib
from pathlib import Path

STAMP_VALUE = 0x5F0A6C39
TOC_MAGIC = 0x89119800
TOC1_HEADER_END = 0x3B45494D
TOC_ITEM_END = 0x3B454949
TOC_BASE = 0x10000
TOC_MAX = 966656                 # 1888 sectors, sunxi_flash_spinor_download_toc()
BOOT0_MAX = 63488                # 124 sectors, sunxi_flash_spinor_download_spl()
ITEM_HEADER = 0x40
ITEM_SIZE = 0x170
UBOOT_ALIGN = 0x4000
IMG_SIZE = 16 * 1024 * 1024


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def align_up(value, alignment):
    return (value + alignment - 1) & ~(alignment - 1)


def sunxi_checksum(data, field_offset):
    """Allwinner add_sum/check_sum: word sum with field zero + STAMP_VALUE."""
    buf = bytearray(data)
    buf[field_offset:field_offset + 4] = b"\0\0\0\0"
    if len(buf) % 4:
        buf += b"\0" * (4 - len(buf) % 4)
    words = struct.unpack("<%dI" % (len(buf) // 4), bytes(buf))
    return (sum(words) + STAMP_VALUE) & 0xFFFFFFFF


def parse_toc1(ref):
    base = TOC_BASE
    name, magic, add_sum, serial, status, items_nr, valid_len, vmaj, vmin, r0, r1, r2, end = \
        struct.unpack_from("<16sIIIIIIIIIII I", ref, base)
    items = []
    for i in range(items_nr):
        off = base + ITEM_HEADER + i * ITEM_SIZE
        iname = ref[off:off + 64].split(b"\0")[0].decode("ascii", "replace")
        doff, dlen, enc, typ, run, index = struct.unpack_from("<IIIIII", ref, off + 64)
        iend = struct.unpack_from("<I", ref, off + ITEM_SIZE - 4)[0]
        items.append({
            "name": iname,
            "data_offset": doff,
            "data_len": dlen,
            "encrypt": enc,
            "type": typ,
            "run_addr": run,
            "index": index,
            "end": iend,
            "data": ref[base + doff:base + doff + dlen],
        })
    return {
        "base": base,
        "name": name.rstrip(b"\0").decode("ascii", "replace"),
        "magic": magic,
        "add_sum": add_sum,
        "items_nr": items_nr,
        "valid_len": valid_len,
        "end": end,
        "items": items,
    }


def build_uboot_item(raw):
    item_len = align_up(len(raw), UBOOT_ALIGN)
    buf = bytearray(raw) + b"\0" * (item_len - len(raw))
    # spare_boot_ctrl_head fields used by the Allwinner pack tool
    struct.pack_into("<I", buf, 0x10, UBOOT_ALIGN)   # align_size
    struct.pack_into("<I", buf, 0x14, item_len)       # length
    struct.pack_into("<I", buf, 0x18, item_len)       # uboot_length
    struct.pack_into("<I", buf, 0x0C, 0)              # check_sum provisional
    csum = sunxi_checksum(buf, 0x0C)
    struct.pack_into("<I", buf, 0x0C, csum)
    dtb_offset = struct.unpack_from("<I", buf, 0x4F0)[0]
    return bytes(buf), item_len, csum, dtb_offset


def build_toc1(old, uboot_item, uboot_len):
    """Re-layout only the TOC1 item table; keep the 0x800 u-boot start."""
    monitor = next(i for i in old["items"] if i["name"] == "monitor")
    scp = next(i for i in old["items"] if i["name"] == "scp")
    dtb = next(i for i in old["items"] if i["name"] == "dtb")

    entries = []
    off = 0x800
    entries.append(("u-boot", off, uboot_item))
    off = align_up(off + uboot_len, 0x400)
    entries.append(("monitor", off, monitor["data"]))
    off = align_up(off + len(monitor["data"]), 0x400)
    entries.append(("scp", off, scp["data"]))
    off = align_up(off + len(scp["data"]), 0x1000)
    entries.append(("dtb", off, dtb["data"]))
    end = off + len(dtb["data"])
    valid_len = align_up(end, 0x400)

    buf = bytearray(b"\0" * valid_len)
    # 0x40-byte TOC1 header
    struct.pack_into("<16sIIIIIIIIIII I", buf, 0,
                     b"sunxi-package\0\0\0", TOC_MAGIC, 0, old["add_sum"] and 0,
                     0, 4, valid_len, 0, 0, 0, 0, 0, TOC1_HEADER_END)
    for idx, (name, doff, data) in enumerate(entries):
        base = ITEM_HEADER + idx * ITEM_SIZE
        struct.pack_into("<64sIIIIII", buf, base,
                         name.encode("ascii"), doff, len(data), 0, 3, 0, 0)
        struct.pack_into("<I", buf, base + ITEM_SIZE - 4, TOC_ITEM_END)
        buf[doff:doff + len(data)] = data

    struct.pack_into("<I", buf, 0x14, 0)
    add_sum = sunxi_checksum(buf, 0x14)
    struct.pack_into("<I", buf, 0x14, add_sum)
    items = [{
        "name": n,
        "data_offset": o,
        "data_len": len(d),
        "abs_offset": TOC_BASE + o,
        "sha256": sha256(d),
    } for n, o, d in entries]
    return bytes(buf), valid_len, add_sum, end, items


def build_gpt(ref):
    """Keep the reference GPT header geometry, keep boot-resource + env."""
    mbr = bytearray(ref[0xFC000:0xFC200])
    hdr = bytearray(ref[0xFC200:0xFC400])
    count = struct.unpack_from("<I", hdr, 80)[0]
    esize = struct.unpack_from("<I", hdr, 84)[0]
    entries = bytearray(ref[0xFC400:0xFC400 + count * esize])
    # Keep only the first two entries (boot-resource, env); zero the stale
    # boot/rootfs/UDISK entries from the reference image.
    for i in range(2, count):
        entries[i * esize:(i + 1) * esize] = b"\0" * esize
    struct.pack_into("<I", hdr, 88, 0)
    ecrc = zlib.crc32(bytes(entries)) & 0xFFFFFFFF
    struct.pack_into("<I", hdr, 88, ecrc)
    struct.pack_into("<I", hdr, 16, 0)
    hcrc = zlib.crc32(bytes(hdr[:struct.unpack_from("<I", hdr, 12)[0]])) & 0xFFFFFFFF
    struct.pack_into("<I", hdr, 16, hcrc)

    region = bytearray(b"\xff" * 0x4000)
    region[:len(mbr)] = mbr
    region[0x200:0x400] = hdr
    region[0x400:0x400 + len(entries)] = entries
    return bytes(region), count, esize, ecrc, hcrc


def main():
    if len(sys.argv) not in (4, 5):
        raise SystemExit(__doc__)
    ref_path = Path(sys.argv[1])
    prod_path = Path(sys.argv[2])
    out_dir = Path(sys.argv[3])
    diag_path = Path(sys.argv[4]) if len(sys.argv) == 5 else None

    ref = ref_path.read_bytes()
    if len(ref) != IMG_SIZE:
        raise SystemExit("reference image is not 16 MiB")

    old = parse_toc1(ref)
    if old["magic"] != TOC_MAGIC:
        raise SystemExit("bad TOC1 magic")
    raw = prod_path.read_bytes()
    item, item_len, item_csum, dtb_offset = build_uboot_item(raw)
    if item_len > TOC_MAX:
        raise SystemExit("u-boot item too large")
    toc1, valid_len, toc_sum, toc_end, toc_items = build_toc1(old, item, item_len)
    if valid_len > TOC_MAX:
        raise SystemExit("TOC1 exceeds 966656 bytes")

    boot0 = ref[:0x10000]
    boot0_len = struct.unpack_from("<I", boot0, 0x10)[0]
    if boot0_len > BOOT0_MAX:
        raise SystemExit("boot0 exceeds 63488 bytes")
    boot0_csum = struct.unpack_from("<I", boot0, 0x0C)[0]
    if sunxi_checksum(boot0[:boot0_len], 0x0C) != boot0_csum:
        raise SystemExit("boot0 checksum mismatch")

    env = ref[0x120000:0x140000]
    env_crc = struct.unpack_from("<I", env, 0)[0]
    if zlib.crc32(env[4:]) & 0xFFFFFFFF != env_crc:
        raise SystemExit("env CRC mismatch")

    gpt, gpt_count, gpt_esize, gpt_ecrc, gpt_hcrc = build_gpt(ref)

    img = bytearray(b"\xff" * IMG_SIZE)
    img[0:0x10000] = boot0
    img[TOC_BASE:TOC_BASE + valid_len] = toc1
    img[0xFC000:0x100000] = gpt
    img[0x120000:0x140000] = env

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "boot0.bin").write_bytes(boot0[:boot0_len])
    (out_dir / "boot0-padded.bin").write_bytes(boot0)
    (out_dir / "toc1.bin").write_bytes(toc1)
    (out_dir / "u-boot-item.bin").write_bytes(item)
    (out_dir / "u-boot-raw.bin").write_bytes(raw)
    (out_dir / "env.bin").write_bytes(env)
    (out_dir / "gpt.bin").write_bytes(gpt)
    (out_dir / "cubie-a5e-spinor-candidate.img").write_bytes(img)
    if diag_path:
        (out_dir / "u-boot-diagnostic.bin").write_bytes(diag_path.read_bytes())

    free_ranges = [
        {"start": TOC_BASE + valid_len, "end": 0xFC000,
         "bytes": 0xFC000 - (TOC_BASE + valid_len)},
        {"start": 0x100000, "end": 0x120000, "bytes": 0x20000},
        {"start": 0x140000, "end": IMG_SIZE, "bytes": IMG_SIZE - 0x140000},
    ]
    manifest = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "reference": {"path": str(ref_path), "size": len(ref), "sha256": sha256(ref)},
        "layout": {
            "boot0": {"offset": 0, "length_field": boot0_len, "check_sum": "0x%08x" % boot0_csum},
            "boot_param": {"offset": 0xF800, "length": 0x800},
            "toc1": {"offset": TOC_BASE, "valid_len": valid_len,
                     "add_sum": "0x%08x" % toc_sum, "end": TOC_BASE + toc_end,
                     "max": TOC_MAX, "headroom": TOC_MAX - valid_len,
                     "items": toc_items},
            "gpt": {"offset": 0xFC000, "length": 0x4000, "entries": gpt_count,
                    "entry_size": gpt_esize, "entries_crc32": "0x%08x" % gpt_ecrc,
                    "header_crc32": "0x%08x" % gpt_hcrc},
            "env": {"offset": 0x120000, "length": len(env), "crc32": "0x%08x" % env_crc},
            "free": free_ranges,
            "free_total": sum(r["bytes"] for r in free_ranges),
        },
        "production_uboot": {
            "raw_size": len(raw), "raw_sha256": sha256(raw),
            "item_len": item_len, "item_sha256": sha256(item),
            "check_sum": "0x%08x" % item_csum, "dtb_offset": dtb_offset,
            "fits_original_507904_allocation": len(raw) <= 0x7C000,
        },
        "image": {"path": "cubie-a5e-spinor-candidate.img", "size": len(img), "sha256": sha256(img)},
        "artifacts": sorted(p.name for p in out_dir.iterdir() if p.is_file()),
        "notes": [
            "No OP-TEE item is present; monitor is the original BL31-only image.",
            "No Android boot.img/rootfs is included; 0x140000..0x1000000 is erased.",
            "TOC1 was re-laid out because the patched U-Boot is larger than the reference 0x7c000 item.",
            "env is byte-identical to the reference and still needs an Android/NVMe env rewrite before hardware boot.",
            "GPT retains only boot-resource + env entries; the reference stale boot/rootfs/UDISK entries were removed.",
        ],
    }
    if diag_path:
        diag = diag_path.read_bytes()
        manifest["diagnostic_uboot"] = {"path": str(diag_path), "raw_size": len(diag), "sha256": sha256(diag)}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    readme = f"""# Cubie A5E SPI NOR candidate

Generated from `{ref_path.name}` ({sha256(ref)[:16]}...).

* boot0: {boot0_len} bytes (limit {BOOT0_MAX}), checksum `0x{boot0_csum:08x}`
* TOC1: {valid_len} bytes (limit {TOC_MAX}), headroom {TOC_MAX - valid_len}, add_sum `0x{toc_sum:08x}`
* patched U-Boot raw: {len(raw)} bytes, sha256 `{sha256(raw)}`
* U-Boot item: {item_len} bytes, check_sum `0x{item_csum:08x}`
* env: 128 KiB at 0x120000, CRC32 `0x{env_crc:08x}`
* image: {len(img)} bytes, sha256 `{sha256(img)}`

TOC1 items: `{', '.join(i['name'] for i in toc_items)}`.
No OP-TEE and no Android boot.img/rootfs are present.  The environment is
preserved verbatim and must be rewritten for NVMe boot before flashing.
"""
    (out_dir / "README.md").write_text(readme)
    print(readme)
    print("wrote", out_dir)


if __name__ == "__main__":
    main()