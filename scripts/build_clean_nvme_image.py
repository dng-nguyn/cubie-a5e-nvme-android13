#!/usr/bin/env python3
"""Build the clean full NVMe Android 13 image for Cubie A5E (R6)."""
import hashlib, os, struct, sys, time

sys.path.insert(0, r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe\scripts")
import image_common as ic

SRC = r"D:\Cubie-A5E-NVMe\images\android13-nvme-128g-stockabi-legacy-phy-pm9b1-v2c-rev1.raw"
DST = r"D:\Cubie-A5E-NVMe\images\android13-nvme-128g-r6-clean.raw"
SIZE = 128035676160
CHUNK = 32 << 20

NEW = {
    "env_a":    (r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe\images\spinor-candidate-ll4-bd2\env_a-nvme-ll4-bd2.img",
                 "ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1"),
    "boot_a":   (r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe\patches\android\option-a-v2\sd-bootstrap\slot-b-rev1\boot_b-msiack.img",
                 "c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673"),
    "vendor_boot_a": (r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe\patches\android\option-a-v2\sd-bootstrap\slot-b-rev1\vendor_boot_b-gen2-cldo1on-waitdrive.img",
                      "5299df576a4d07e4e5fb8558bf71946252b56e25efc879ad7f2ca965ba7255be"),
    "init_boot_a": (r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe\patches\android\option-a-v2\sd-bootstrap\slot-b-rev1\init_boot_b-waitdrive.img",
                    "fb7f099f4bd365e510e33b9f3c7c057e195708542421f832c5072874324681ec"),
    "vbmeta_a": (r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe\images\spinor-candidate-ll4-bd2\vbmeta_a-nvme-ll4-bd2.img",
                 "ffb7d8863800022e33fd05825396a5c5e4bffc3419ab4542e09c12cca2e9aec4"),
}
COPY_FROM_SRC = ["super", "dtbo_a", "vbmeta_system_a", "vbmeta_vendor_a"]


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def parse_gpt(f):
    f.seek(512)
    g = f.read(512)
    assert g[:8] == b"EFI PART"
    num = struct.unpack_from("<I", g, 80)[0]
    esz = struct.unpack_from("<I", g, 84)[0]
    ent_lba = struct.unpack_from("<Q", g, 72)[0]
    f.seek(ent_lba * 512)
    ents = f.read(num * esz)
    parts = {}
    for i in range(num):
        e = ents[i * esz:(i + 1) * esz]
        if e[:16] == b"\0" * 16:
            continue
        name = e[56:128].decode("utf-16le").rstrip("\0")
        first, last = struct.unpack_from("<QQ", e, 32)
        parts[name] = (first, last)
    return parts


def copy_range(fi, fo, start, length, label):
    fi.seek(start)
    fo.seek(start)
    h = hashlib.sha256()
    done = 0
    t0 = time.time()
    while done < length:
        b = fi.read(min(CHUNK, length - done))
        if not b:
            raise SystemExit("short read in %s" % label)
        fo.write(b)
        h.update(b)
        done += len(b)
    dt = time.time() - t0
    print(f"  copied {label:16s} {length:>12d} B sha256={h.hexdigest()} ({dt:.1f}s)", flush=True)
    return h.hexdigest()


def main():
    assert os.path.getsize(SRC) == SIZE and os.path.getsize(SRC) > 0
    for name, (path, want) in NEW.items():
        got = sha_file(path)
        if got != want:
            raise SystemExit(f"hash mismatch {name}: {got} != {want}")
        print(f"input OK {name:14s} {os.path.getsize(path):>10d} {got}", flush=True)
    with open(SRC, "rb") as f:
        parts = parse_gpt(f)
    print("parts", len(parts), flush=True)

    print("creating sparse", DST, flush=True)
    ic.create_sparse_file(DST, SIZE, sparse=True)
    with open(SRC, "rb") as fi, open(DST, "r+b", buffering=0) as fo:
        # GPT primary + protective MBR (first 1 MiB) and backup GPT (last 1 MiB)
        copy_range(fi, fo, 0, 1 << 20, "gpt-primary")
        copy_range(fi, fo, SIZE - (1 << 20), 1 << 20, "gpt-backup")
        # kept partition payloads from source raw
        for name in COPY_FROM_SRC:
            first, last = parts[name]
            off = first * 512
            ln = (last - first + 1) * 512
            h = copy_range(fi, fo, off, ln, name)
            if name == "super" and h != "c937ace63fc48a9626c024960c38455d97ae03f1fc33c50fd0ca064ea07475d8":
                raise SystemExit("unexpected source super hash " + h)
        # new slot-A boot images
        for name, (path, want) in NEW.items():
            first, last = parts[name]
            off = first * 512
            part_len = (last - first + 1) * 512
            data = open(path, "rb").read()
            if len(data) > part_len:
                raise SystemExit(f"{name} too large")
            fo.seek(off)
            fo.write(data)
            print(f"  wrote {name:16s} {len(data):>12d} B at {off} sha256={hashlib.sha256(data).hexdigest()}", flush=True)
        fo.flush()
        os.fsync(fo.fileno())
    print("DONE", DST, os.path.getsize(DST), "sparse=", ic.is_ntfs_sparse(DST) if hasattr(ic, "is_ntfs_sparse") else "?")


if __name__ == "__main__":
    main()
