#!/usr/bin/env python3
"""Strict NVMe slot-A target safety helper and writer for Radxa Cubie A5E.

Read-only by default (`--preflight-only`). Pass `--write` to back up, write,
and verify allowlisted slot-A partitions on `/dev/block/nvme0n1`.

CRITICAL SAFETY NOTE:
When booted from microSD slot-A recovery (`4020000.sdmmc`), `/dev/block/by-name/*`
resolves to `mmcblk0p*` (the microSD card), NOT `nvme0n1p*`. This tool ALWAYS
resolves NVMe targets directly as `/dev/block/nvme0n1p<idx>` and validates
`/sys/class/block/nvme0n1p<idx>/uevent` (`DEVTYPE=partition` and
`PARTNAME=<part>`) plus exact `blockdev --getsize64`. It refuses to touch
`mmcblk*`, `super`, `metadata`, `media_data`, `userdata`, or any partition not
in the strict 5-partition allowlist.
"""
import argparse
import hashlib
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe")
ADB = r"C:\Users\Admin\Downloads\platform-tools\adb.exe"
DEFAULT_BACKUP_DIR = ROOT / "logs" / "nvme-slot-a-backups"

EXPECTED_DEVICE = "a527-radxa-a5"
EXPECTED_NVME_DISK = "/dev/block/nvme0n1"
EXPECTED_NVME_SECTORS = 250069680
EXPECTED_SECTOR_SIZE = 512
EXPECTED_NVME_SIZE = EXPECTED_NVME_SECTORS * EXPECTED_SECTOR_SIZE  # 128035676160
EXPECTED_MODEL_TOKENS = ("PM9B1", "SAMSUNG")

# Exact allowlist of writable NVMe slot-A partitions: part_name -> (gpt_pidx, size_bytes)
NVME_ALLOWLIST = {
    "env_a": (3, 262144),
    "boot_a": (5, 67108864),
    "vendor_boot_a": (7, 33554432),
    "init_boot_a": (9, 8388608),
    "vbmeta_a": (13, 131072),
}

# Read-only inspectable partitions (never writable by this tool).
NVME_INSPECT_ONLY = {
    "misc": (12, 16777216),
    "vbmeta_a": (13, 131072),
}

# Explicitly forbidden write targets (belt-and-suspenders on top of allowlist).
FORBIDDEN_PARTS = frozenset({
    "bootloader_a",
    "bootloader_b",
    "env_b",
    "boot_b",
    "vendor_boot_b",
    "init_boot_b",
    "super",
    "misc",
    "vbmeta_b",
    "vbmeta_system_a",
    "vbmeta_system_b",
    "vbmeta_vendor_a",
    "vbmeta_vendor_b",
    "frp",
    "empty",
    "metadata",
    "treadahead",
    "private",
    "dtbo_a",
    "dtbo_b",
    "media_data",
    "userdata",
})

DEFAULT_IMAGES = {
    "env_a": ROOT / "images" / "spinor-candidate-ll4-bd2" / "env_a-nvme-ll4-bd2.img",
    "boot_a": ROOT / "patches" / "android" / "option-a-v2" / "sd-bootstrap" / "slot-b-rev1" / "boot_b-msiack.img",
    "vendor_boot_a": ROOT / "patches" / "android" / "option-a-v2" / "sd-bootstrap" / "slot-b-rev1" / "vendor_boot_b-gen2-cldo1on-waitdrive.img",
    "init_boot_a": ROOT / "patches" / "android" / "option-a-v2" / "sd-bootstrap" / "slot-b-rev1" / "init_boot_b-waitdrive.img",
    "vbmeta_a": ROOT / "images" / "spinor-candidate-ll4-bd2" / "vbmeta_a-nvme-ll4-bd2.img",
}

AVB_ALGORITHMS = {
    0: "NONE",
    1: "SHA256_RSA2048",
    2: "SHA256_RSA4096",
    3: "SHA256_RSA8192",
    4: "SHA512_RSA2048",
    5: "SHA512_RSA4096",
    6: "SHA512_RSA8192",
}


def file_sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_adb_target() -> str:
    env_target = os.environ.get("CUBIE_ADB_TARGET", "").strip()
    if env_target:
        return env_target
    try:
        p = subprocess.run([ADB, "devices", "-l"], capture_output=True, text=True, timeout=8)
        for line in (p.stdout or "").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device" and "device:" + EXPECTED_DEVICE in line:
                return parts[0]
    except Exception:
        pass
    return "192.168.1.251:5555"


def adb_run(target: str, args, timeout=60, check=True, binary=False):
    cmd = [ADB, "-s", target] + list(args)
    p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if check and p.returncode != 0:
        raise RuntimeError(
            "adb %s failed rc=%d\nstdout=%s\nstderr=%s"
            % (args, p.returncode, p.stdout[-1000:], p.stderr[-1000:])
        )
    if binary:
        return p.stdout
    return p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def adb_sh(target: str, cmd: str, timeout=60, check=True):
    return adb_run(target, ["shell", cmd], timeout=timeout, check=check)


def assert_write_allowed(part: str, dev_path: str) -> None:
    """Hard safety gate: refuse forbidden names, non-allowlisted names, or mmcblk*."""
    if not part or "mmcblk" in part.lower():
        raise SystemExit("STOP forbidden target partition name %r" % (part,))
    if part in FORBIDDEN_PARTS:
        raise SystemExit("STOP partition %r is explicitly forbidden for write" % (part,))
    if part not in NVME_ALLOWLIST:
        raise SystemExit("STOP partition %r is not in NVME_ALLOWLIST" % (part,))
    idx, _size = NVME_ALLOWLIST[part]
    expected_path = "/dev/block/nvme0n1p%d" % idx
    if "mmcblk" in dev_path.lower():
        raise SystemExit("STOP refusing to touch mmcblk device %r" % (dev_path,))
    if dev_path != expected_path:
        raise SystemExit(
            "STOP target device mismatch for %s: expected %s, got %r"
            % (part, expected_path, dev_path)
        )


def parse_uevent(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


def detect_boot_mode(boot_devices_str: str) -> str:
    """Classify active boot device as 'pcie' or 'sdmmc' (reject ambiguous/other)."""
    s = boot_devices_str.strip()
    has_pcie = "pcie" in s
    has_sdmmc = "4020000.sdmmc" in s
    if has_pcie and not has_sdmmc:
        return "pcie"
    if has_sdmmc and not has_pcie:
        return "sdmmc"
    raise SystemExit("STOP unexpected/ambiguous ro.boot.boot_devices: %r" % (s,))


def inspect_misc_bcb(data: bytes) -> dict:
    """Read-only summary of Android misc partition (BCB + optional slot control bytes)."""
    def cstr(b: bytes) -> str:
        return b.split(b"\x00", 1)[0].decode("ascii", "replace")

    command = cstr(data[0:32]) if len(data) >= 32 else ""
    status = cstr(data[32:64]) if len(data) >= 64 else ""
    recovery = cstr(data[64:1088]) if len(data) >= 1088 else ""
    stage = cstr(data[1088:1120]) if len(data) >= 1120 else ""
    ab_magic = data[2052:2056] if len(data) >= 2056 else b""
    ab_slot_suffix = cstr(data[2048:2052]) if len(data) >= 2052 else ""
    all_zero = (data == b"\x00" * len(data))
    first64_hex = data[:64].hex()
    return {
        "size": len(data),
        "all_zero": all_zero,
        "command": command,
        "status": status,
        "recovery": recovery,
        "stage": stage,
        "ab_slot_suffix": ab_slot_suffix,
        "ab_magic_hex": ab_magic.hex(),
        "first64_hex": first64_hex,
    }


def inspect_vbmeta_header(data: bytes) -> dict:
    """Read-only parser for AVB0 vbmeta header and descriptor summary."""
    if len(data) < 256:
        raise ValueError("vbmeta image too short: %d bytes" % len(data))
    (
        magic,
        ver_maj,
        ver_min,
        auth_size,
        aux_size,
        alg_type,
        _hash_off,
        _hash_size,
        _sig_off,
        _sig_size,
        _pk_off,
        _pk_size,
        _pkm_off,
        _pkm_size,
        desc_off,
        desc_size,
        rollback_index,
        flags,
        _rb_loc,
    ) = struct.unpack_from("!4s2L2QL2Q2Q2Q2Q2QQLL", data, 0)
    if magic != b"AVB0":
        raise ValueError("invalid vbmeta magic: %r (expected b'AVB0')" % (magic,))

    aux_start = 256 + auth_size
    d_start = aux_start + desc_off
    d_end = d_start + desc_size
    descriptors = []
    if d_end <= len(data):
        pos = d_start
        while pos + 16 <= d_end:
            tag, num_bytes = struct.unpack_from(">QQ", data, pos)
            desc = data[pos: pos + 16 + num_bytes]
            if pos + 16 + num_bytes > d_end:
                break
            if tag == 0 and len(desc) >= 32:  # PROPERTY
                _t, _nb, key_len, val_len = struct.unpack_from("!QQQQ", desc, 0)
                key = desc[32:32 + key_len].decode("ascii", "replace")
                val = desc[33 + key_len:33 + key_len + val_len].decode("ascii", "replace")
                descriptors.append({"type": "property", "key": key, "value": val})
            elif tag == 1 and len(desc) >= 180:  # HASHTREE (120 + 60 reserved)
                (
                    _t, _nb, _dm_ver, _img_sz, _tree_off, _tree_sz,
                    _dblk, _hblk, fec_num_roots, _fec_off, _fec_sz,
                    alg_raw, part_len, salt_len, root_len, _dflags,
                ) = struct.unpack_from("!QQLQQQLLLQQ32sLLLL", desc, 0)
                alg = alg_raw.split(b"\x00", 1)[0].decode("ascii", "replace")
                name = desc[180:180 + part_len].decode("ascii", "replace")
                root_off = 180 + part_len + salt_len
                root_digest = desc[root_off:root_off + root_len].hex()
                descriptors.append({
                    "type": "hashtree",
                    "partition": name,
                    "hash_alg": alg,
                    "fec_num_roots": fec_num_roots,
                    "root_digest": root_digest,
                })
            elif tag == 2 and len(desc) >= 132:  # HASH (72 + 60 reserved)
                (
                    _t, _nb, _img_sz, alg_raw, part_len, salt_len, digest_len, _dflags,
                ) = struct.unpack_from("!QQQ32sLLLL", desc, 0)
                alg = alg_raw.split(b"\x00", 1)[0].decode("ascii", "replace")
                name = desc[132:132 + part_len].decode("ascii", "replace")
                dig_off = 132 + part_len + salt_len
                digest = desc[dig_off:dig_off + digest_len].hex()
                descriptors.append({
                    "type": "hash",
                    "partition": name,
                    "hash_alg": alg,
                    "digest": digest,
                })
            elif tag == 4 and len(desc) >= 92:  # CHAIN_PARTITION (28 + 64 reserved)
                (
                    _t, _nb, rb_loc, part_len, _pk_len,
                ) = struct.unpack_from("!QQLLL", desc, 0)
                name = desc[92:92 + part_len].decode("ascii", "replace")
                descriptors.append({
                    "type": "chain_partition",
                    "partition": name,
                    "rollback_index_location": rb_loc,
                })
            else:
                descriptors.append({"type": "tag_%d" % tag, "raw_len": num_bytes})
            step = 16 + num_bytes
            pos += (step + 7) & ~7

    return {
        "magic": "AVB0",
        "libavb_version": "%d.%d" % (ver_maj, ver_min),
        "algorithm": AVB_ALGORITHMS.get(alg_type, "UNKNOWN(%d)" % alg_type),
        "algorithm_type": alg_type,
        "rollback_index": rollback_index,
        "flags": flags,
        "descriptors_count": len(descriptors),
        "descriptors": descriptors,
    }


def verify_nvme_slot_a_targets(read_fn, images_map: dict, printer=print) -> tuple:
    """Verify live device identity, NVMe disk, boot mode, local files, and targets.

    Returns (boot_mode, verified) where verified maps part_name -> metadata dict.
    """
    if not images_map:
        raise SystemExit("STOP empty target partition set")

    # 1. Validate requested partition names before running any device commands.
    for part in images_map:
        if part in FORBIDDEN_PARTS:
            raise SystemExit("STOP partition %r is explicitly forbidden for write" % (part,))
        if part not in NVME_ALLOWLIST:
            raise SystemExit("STOP unknown/disallowed target partition %r" % (part,))
        idx, _size = NVME_ALLOWLIST[part]
        assert_write_allowed(part, "/dev/block/nvme0n1p%d" % idx)

    def match(cmd: str, want: str) -> str:
        got = read_fn(cmd).strip()
        if got != want:
            raise SystemExit("STOP %r expected %r, got %r" % (cmd, want, got))
        return got

    # 2. Board, root, and boot-device verification.
    match("getprop ro.product.device", EXPECTED_DEVICE)
    match("su 0 id -u", "0")
    boot_devices = read_fn("getprop ro.boot.boot_devices").strip()
    boot_mode = detect_boot_mode(boot_devices)
    if printer:
        printer(
            "boot_mode=%s (ro.boot.boot_devices=%r); mmcblk0 is NEVER touched"
            % (boot_mode, boot_devices)
        )

    # 3. Verify /dev/block/nvme0n1 identity and exact disk size.
    exists = read_fn("su 0 test -b %s && echo OK" % EXPECTED_NVME_DISK).strip()
    if exists != "OK":
        raise SystemExit("STOP %s block device missing (got %r)" % (EXPECTED_NVME_DISK, exists))

    model = read_fn("su 0 cat /sys/block/nvme0n1/device/model").strip()
    model_upper = model.upper()
    if not any(tok in model_upper for tok in EXPECTED_MODEL_TOKENS):
        raise SystemExit(
            "STOP unexpected nvme0n1 model %r (expected one of %s)"
            % (model, ", ".join(EXPECTED_MODEL_TOKENS))
        )

    match("su 0 blockdev --getsize64 " + EXPECTED_NVME_DISK, str(EXPECTED_NVME_SIZE))

    # 4. Verify each local image and corresponding NVMe partition node.
    verified = {}
    for part, local_path in images_map.items():
        local_path = pathlib.Path(local_path)
        idx, part_size = NVME_ALLOWLIST[part]
        expected_node = "nvme0n1p%d" % idx
        expected_path = "/dev/block/" + expected_node
        assert_write_allowed(part, expected_path)

        if not local_path.is_file():
            raise SystemExit("STOP local file missing: %s" % local_path)
        local_size = local_path.stat().st_size
        if local_size <= 0:
            raise SystemExit("STOP local file empty: %s" % local_path)
        if local_size > part_size:
            raise SystemExit(
                "STOP local file %s too large: %d > %d"
                % (local_path, local_size, part_size)
            )
        local_sha = file_sha256(local_path)

        # In pcie boot mode, /dev/block/by-name/<part> MUST point to nvme0n1p<idx>.
        # In sdmmc recovery mode, /dev/block/by-name/* points to mmcblk0p* so we
        # intentionally do NOT follow by-name and instead verify nvme0n1p<idx> directly.
        if boot_mode == "pcie":
            match("su 0 readlink -f /dev/block/by-name/" + part, expected_path)

        match("su 0 blockdev --getsize64 " + expected_path, str(part_size))
        ue = parse_uevent(read_fn("su 0 cat /sys/class/block/%s/uevent" % expected_node))
        if ue.get("DEVTYPE") != "partition" or ue.get("PARTNAME") != part:
            raise SystemExit(
                "STOP wrong partition identity for %s on %s (DEVTYPE=%r PARTNAME=%r)"
                % (part, expected_node, ue.get("DEVTYPE"), ue.get("PARTNAME"))
            )

        verified[part] = {
            "part": part,
            "index": idx,
            "path": expected_path,
            "node": expected_node,
            "size": part_size,
            "local_path": local_path,
            "local_size": local_size,
            "local_sha256": local_sha,
        }
    return boot_mode, verified


def verify_readback_padding_aware(
    target: str,
    dev_path: str,
    part_size: int,
    local_size: int,
    local_sha256: str,
) -> tuple:
    """Verify partition readback on device.

    If local_size == part_size: compares remote `sha256sum <dev>` directly.
    If local_size < part_size: reads full partition bytes via `exec-out`, checks
    first `local_size` bytes match `local_sha256`, and verifies remainder is zero.
    Returns (ok_bool, detail_str).
    """
    if local_size == part_size:
        out, _ = adb_sh(target, "su 0 sha256sum %s" % dev_path, timeout=120)
        remote_sha = out.split()[0].lower()
        return (remote_sha == local_sha256.lower(), "full_sha256=%s" % remote_sha)

    data = adb_run(
        target,
        ["exec-out", "su 0 dd if=%s bs=131072 2>/dev/null" % dev_path],
        binary=True,
        timeout=120,
    )
    if len(data) != part_size:
        return (False, "readback_len=%d expected=%d" % (len(data), part_size))
    prefix_sha = hashlib.sha256(data[:local_size]).hexdigest()
    if prefix_sha != local_sha256.lower():
        return (False, "prefix_sha256=%s expected=%s" % (prefix_sha, local_sha256))
    trailing = data[local_size:]
    if any(trailing):
        first_nz = next(i for i, b in enumerate(trailing) if b != 0)
        return (False, "trailing_nonzero_at_offset=%d" % (local_size + first_nz))
    return (True, "prefix_sha256=%s trailing_zeros=%d" % (prefix_sha, len(trailing)))


def backup_partition(target: str, part: str, dev_path: str, part_size: int, backup_dir: pathlib.Path, stamp: str) -> pathlib.Path:
    """Save and hash-verify a full backup of a single NVMe partition before writing."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    assert_write_allowed(part, dev_path)
    live_sha_out, _ = adb_sh(target, "su 0 sha256sum %s" % dev_path, timeout=120)
    live_sha = live_sha_out.split()[0].lower()
    raw = adb_run(
        target,
        ["exec-out", "su 0 dd if=%s bs=131072 2>/dev/null" % dev_path],
        binary=True,
        timeout=180,
    )
    if len(raw) != part_size:
        raise SystemExit(
            "STOP backup size invalid for %s (%s): got %d, expected %d"
            % (part, dev_path, len(raw), part_size)
        )
    raw_sha = hashlib.sha256(raw).hexdigest()
    if raw_sha != live_sha:
        raise SystemExit(
            "STOP backup hash mismatch for %s (%s): local=%s remote=%s"
            % (part, dev_path, raw_sha, live_sha)
        )
    out_path = backup_dir / ("%s-before-nvme-write-%s.img" % (part, stamp))
    out_path.write_bytes(raw)
    out_path.with_suffix(".sha256").write_text("%s  %s\n" % (raw_sha, out_path.name), encoding="ascii")
    return out_path


def inspect_live_partition_readonly(target: str, part: str) -> None:
    """Read-only inspection of `misc` BCB or `vbmeta_a` AVB header on nvme0n1."""
    if part not in NVME_INSPECT_ONLY:
        raise SystemExit("STOP %r is not in NVME_INSPECT_ONLY" % (part,))
    idx, part_size = NVME_INSPECT_ONLY[part]
    node = "nvme0n1p%d" % idx
    dev_path = "/dev/block/" + node
    ue_out, _ = adb_sh(target, "su 0 cat /sys/class/block/%s/uevent" % node, timeout=15)
    ue = parse_uevent(ue_out)
    if ue.get("DEVTYPE") != "partition" or ue.get("PARTNAME") != part:
        raise SystemExit(
            "STOP inspect identity mismatch for %s on %s (DEVTYPE=%r PARTNAME=%r)"
            % (part, node, ue.get("DEVTYPE"), ue.get("PARTNAME"))
        )
    size_out, _ = adb_sh(target, "su 0 blockdev --getsize64 " + dev_path, timeout=15)
    if size_out.strip() != str(part_size):
        raise SystemExit(
            "STOP inspect size mismatch for %s on %s: got %s expected %d"
            % (part, dev_path, size_out.strip(), part_size)
        )
    if part == "misc":
        # Read first 4 KiB for BCB summary (no write).
        data = adb_run(
            target,
            ["exec-out", "su 0 dd if=%s bs=4096 count=1 2>/dev/null" % dev_path],
            binary=True,
            timeout=30,
        )
        info = inspect_misc_bcb(data)
        print("INSPECT misc (%s) BCB: all_zero=%s command=%r status=%r stage=%r ab_suffix=%r ab_magic=0x%s"
              % (dev_path, info["all_zero"], info["command"], info["status"],
                 info["stage"], info["ab_slot_suffix"], info["ab_magic_hex"]))
    elif part == "vbmeta_a":
        data = adb_run(
            target,
            ["exec-out", "su 0 dd if=%s bs=131072 count=1 2>/dev/null" % dev_path],
            binary=True,
            timeout=30,
        )
        info = inspect_vbmeta_header(data)
        print("INSPECT vbmeta_a (%s): alg=%s flags=%d rollback=%d descriptors=%d"
              % (dev_path, info["algorithm"], info["flags"], info["rollback_index"], info["descriptors_count"]))
        for d in info["descriptors"]:
            if d["type"] in ("hash", "hashtree", "chain_partition"):
                print("  - %s: %s" % (d["type"], d.get("partition", "")))


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument(
        "--preflight-only",
        action="store_true",
        help="Read-only preflight check (default if --write is not given)",
    )
    mode.add_argument(
        "--write",
        action="store_true",
        help="Back up, write allowlisted slot-A partitions to nvme0n1, and verify readback",
    )
    ap.add_argument("--backup-dir", type=pathlib.Path, default=DEFAULT_BACKUP_DIR,
                    help="Directory to store read-back backups before writing")
    ap.add_argument("--parts", default=",".join(NVME_ALLOWLIST.keys()),
                    help="Comma-separated subset of allowlisted partitions (default: all 5)")
    ap.add_argument("--env-a", type=pathlib.Path, default=DEFAULT_IMAGES["env_a"])
    ap.add_argument("--boot-a", type=pathlib.Path, default=DEFAULT_IMAGES["boot_a"])
    ap.add_argument("--vendor-boot-a", type=pathlib.Path, default=DEFAULT_IMAGES["vendor_boot_a"])
    ap.add_argument("--init-boot-a", type=pathlib.Path, default=DEFAULT_IMAGES["init_boot_a"])
    ap.add_argument("--vbmeta-a", type=pathlib.Path, default=DEFAULT_IMAGES["vbmeta_a"])
    ap.add_argument("--inspect-misc", action="store_true",
                    help="Read-only inspect of nvme0n1p12 misc BCB header")
    ap.add_argument("--inspect-vbmeta", action="store_true",
                    help="Read-only inspect of live nvme0n1p13 vbmeta_a descriptors")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    do_write = bool(args.write)

    selected = [p.strip() for p in args.parts.split(",") if p.strip()]
    if not selected:
        raise SystemExit("STOP empty --parts selection")

    all_paths = {
        "env_a": args.env_a,
        "boot_a": args.boot_a,
        "vendor_boot_a": args.vendor_boot_a,
        "init_boot_a": args.init_boot_a,
        "vbmeta_a": args.vbmeta_a,
    }
    images_map = {}
    for p in selected:
        if p in FORBIDDEN_PARTS:
            raise SystemExit("STOP partition %r is explicitly forbidden for write" % (p,))
        if p not in NVME_ALLOWLIST:
            raise SystemExit("STOP partition %r is not in NVME_ALLOWLIST" % (p,))
        images_map[p] = all_paths[p]

    # Local-only precheck before touching ADB.
    for part, lpath in images_map.items():
        _idx, max_size = NVME_ALLOWLIST[part]
        if not lpath.is_file():
            raise SystemExit("STOP local file missing: %s" % lpath)
        lsize = lpath.stat().st_size
        if lsize <= 0 or lsize > max_size:
            raise SystemExit("STOP local size invalid for %s: %d (limit %d)" % (lpath, lsize, max_size))
        lsha = file_sha256(lpath)
        print("local OK %-14s size=%8d sha256=%s file=%s" % (part, lsize, lsha, lpath))
        if part == "vbmeta_a":
            info = inspect_vbmeta_header(lpath.read_bytes())
            print("  local vbmeta_a: alg=%s flags=%d rollback=%d descriptors=%d"
                  % (info["algorithm"], info["flags"], info["rollback_index"], info["descriptors_count"]))

    target = detect_adb_target()
    subprocess.run([ADB, "connect", target], capture_output=True, timeout=10)

    def _read(cmd: str) -> str:
        out, _ = adb_sh(target, cmd, timeout=15)
        return out.strip()

    boot_mode, verified = verify_nvme_slot_a_targets(_read, images_map)
    for part, meta in verified.items():
        print("preflight OK %-14s -> %s (size=%d, boot_mode=%s, target=%s)"
              % (part, meta["path"], meta["size"], boot_mode, target))

    if args.inspect_misc:
        inspect_live_partition_readonly(target, "misc")
    if args.inspect_vbmeta:
        inspect_live_partition_readonly(target, "vbmeta_a")

    if not do_write:
        print("PREFLIGHT_ONLY PASS (zero writes)")
        return 0

    stamp = time.strftime("%Y%m%d-%H%M%S")
    # 1. Back up every target partition before writing ANY partition.
    for part, meta in verified.items():
        bpath = backup_partition(target, part, meta["path"], meta["size"], args.backup_dir, stamp)
        print("backup OK %-14s -> %s" % (part, bpath))

    # 2. Push, re-verify identity, write via dd, and perform padding-aware readback check.
    remote_dir = "/data/local/tmp/nvme-slot-a-%s" % stamp
    adb_sh(target, "rm -rf %s && mkdir -p %s" % (remote_dir, remote_dir))
    try:
        for part, meta in verified.items():
            dev_path = meta["path"]
            node = meta["node"]
            part_size = meta["size"]
            local_path = meta["local_path"]
            local_size = meta["local_size"]
            local_sha = meta["local_sha256"]
            assert_write_allowed(part, dev_path)

            push_path = local_path
            push_sha = local_sha
            tmp_padded = None
            try:
                if local_size < part_size:
                    # Zero-pad to exact partition size so stale trailing bytes never survive.
                    fd, tname = tempfile.mkstemp(prefix=part + "-padded-", suffix=".img")
                    os.close(fd)
                    tmp_padded = pathlib.Path(tname)
                    raw = local_path.read_bytes()
                    tmp_padded.write_bytes(raw + b"\x00" * (part_size - local_size))
                    push_path = tmp_padded
                    push_sha = file_sha256(tmp_padded)

                remote_file = "%s/%s.img" % (remote_dir, part)
                adb_run(target, ["push", str(push_path), remote_file], timeout=180)
                rsha_out, _ = adb_sh(target, "sha256sum " + remote_file, timeout=60)
                if rsha_out.split()[0].lower() != push_sha:
                    raise SystemExit("STOP pushed file hash mismatch for %s" % part)

                # Re-verify physical NVMe partition identity immediately before dd.
                if boot_mode == "pcie":
                    cur_link = _read("su 0 readlink -f /dev/block/by-name/" + part)
                    if cur_link != dev_path:
                        raise SystemExit("STOP by-name mapping changed before write: %s -> %s" % (part, cur_link))
                ue = parse_uevent(_read("su 0 cat /sys/class/block/%s/uevent" % node))
                if ue.get("DEVTYPE") != "partition" or ue.get("PARTNAME") != part:
                    raise SystemExit("STOP uevent identity changed before write for %s on %s" % (part, node))
                cur_sz = _read("su 0 blockdev --getsize64 " + dev_path)
                if cur_sz != str(part_size):
                    raise SystemExit("STOP partition size changed before write for %s: %s" % (part, cur_sz))

                dd_out, _ = adb_sh(
                    target,
                    "su 0 dd if=%s of=%s bs=131072 conv=fsync 2>&1" % (remote_file, dev_path),
                    timeout=180,
                )
                print("write OK %-14s -> %s: %s" % (part, dev_path, dd_out.strip().replace("\n", " | ")))

                ok, detail = verify_readback_padding_aware(target, dev_path, part_size, local_size, local_sha)
                if not ok:
                    raise SystemExit("STOP readback verification failed for %s (%s): %s" % (part, dev_path, detail))
                print("verify OK %-14s (%s): %s" % (part, dev_path, detail))
            finally:
                if tmp_padded is not None and tmp_padded.exists():
                    tmp_padded.unlink()
    finally:
        adb_sh(target, "rm -rf %s" % remote_dir, check=False)

    print("WRITE_AND_VERIFY PASS (%d partitions)" % len(verified))
    return 0


if __name__ == "__main__":
    sys.exit(main())
