#!/usr/bin/env python3
"""Unattended live test: write slot-B SD-assisted NVMe bootstrap files and boot.

Slot B microSD gets the exact fixed NVMe slot-A boot images + custom env_b that
sets androidboot.slot_suffix=_a. Android should mount its system/data from NVMe
while kernel/ramdisk/DTB come from microSD slot B. Slot A untouched.
"""
import argparse
import hashlib
import os
import pathlib
import re
import subprocess
import time

from run_slot_b_autoreboot_test import (
    ADB, TARGET, ROOT, UartCapture, adb, sh, file_sha, wait_slot_a
)

STAGE = ROOT / "patches" / "android" / "option-a-v2" / "sd-bootstrap" / "slot-b-rev1"

# Observed stock microSD recovery card layout. Deliberately strict on any
# backing-device, index, size, or GPT PARTNAME change (both stock microSD and
# NVMe Android report ro.boot.slot_suffix=_a and uid=0).
SD_PARTS = {
    "boot_b": (6, 67108864),
    "vendor_boot_b": (8, 33554432),
    "init_boot_b": (10, 8388608),
    "dtbo_b": (25, 2097152),
    "vbmeta_b": (14, 131072),
    "vbmeta_system_b": (16, 65536),
    "vbmeta_vendor_b": (18, 65536),
    "env_b": (4, 262144),
    "misc": (12, 16777216),
}

FILES = {
    "boot_b": ("boot_b-msiack.img", "c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673"),
    "vendor_boot_b": ("vendor_boot_b-gen2-cldo1on-waitdrive.img", "e80bc59ec0ade55095fb2955a00f0d6a4c6cb4297af7bdf802ce5e46269b30a4"),
    "init_boot_b": ("init_boot_b-waitdrive.img", "5fc54f96cecf7a1a39ff7688bf6b090acbdd39cc58ed99a3ba18c7e9e1ee3562"),
    "dtbo_b": ("dtbo_b.img", "6d4ab22f96f2a12eabc0650a781847601b1193082098b263d1d16cd906e78721"),
    "vbmeta_b": ("vbmeta_b.img", "5706d1e00742cd79c448976da4f0276b0ccfbf236cdab2adcba126b572d384a7"),
    "vbmeta_system_b": ("vbmeta_system_b.img", "f9201cae4296c7ffd9521efc9c21aa92e9d872978115c7577b11611164281d7f"),
    "vbmeta_vendor_b": ("vbmeta_vendor_b.img", "b98201b85fe1faea0defcf928ee9a449b020256891b363dbaab509496cb9c81c"),
    "env_b": ("env_b-full-loglevel4.img", "47b96f520c2656ba89e4ffd54c17cd1861ef346fb48c5a8c08fd17eca7fe5453"),
    "misc": ("misc.img", "6c09afbf63653114dab3e8d0fb7153151807a70c155c61f1dea63c8ab9a05959"),
}


def verify_sd_recovery_targets(read_fn, files_map=None, stage_dir=None):
    """Verify board is booted from stock microSD slot-A recovery and validate
    every destination partition node, size, PARTNAME, and local image size/hash.
    Returns dict mapping partition name -> verified /dev/block/mmcblk0pN path.
    """
    if files_map is None:
        files_map = FILES
    if stage_dir is None:
        stage_dir = STAGE

    def match(cmd, want):
        got = read_fn(cmd).strip()
        if got != want:
            raise SystemExit("STOP %r expected %r, got %r" % (cmd, want, got))

    match("getprop ro.product.device", "a527-radxa-a5")
    match("getprop sys.boot_completed", "1")
    match("getprop ro.boot.slot_suffix", "_a")
    devices = read_fn("getprop ro.boot.boot_devices").strip()
    if "4020000.sdmmc" not in devices or "pcie" in devices:
        raise SystemExit("STOP unexpected boot devices %r" % (devices,))
    match("su 0 id -u", "0")
    match("su 0 cat /sys/block/mmcblk0/device/type", "SD")
    match("su 0 readlink -f /dev/block/by-name/super", "/dev/block/mmcblk0p11")
    match("su 0 readlink -f /dev/block/by-name/userdata", "/dev/block/mmcblk0p27")
    match("su 0 ls /sys/block/dm-0/slaves", "mmcblk0p11")
    match("su 0 ls /sys/block/dm-6/slaves", "mmcblk0p27")

    verified = {}
    for part, (fname, sha) in files_map.items():
        if part not in SD_PARTS:
            raise SystemExit("STOP unknown target partition %r" % (part,))
        index, size = SD_PARTS[part]
        p = stage_dir / fname
        if not p.is_file():
            raise SystemExit("STOP local file missing: %s" % p)
        local_size = p.stat().st_size
        if part == "misc":
            if local_size != size:
                raise SystemExit("STOP local misc size invalid: %d (expected %d)" % (local_size, size))
        elif local_size > size:
            raise SystemExit("STOP local file %s too large: %d > %d" % (p, local_size, size))
        if file_sha(p) != sha:
            raise SystemExit("STOP local hash mismatch: %s" % p)

        expected_node = "mmcblk0p%d" % index
        expected_path = "/dev/block/" + expected_node
        match("su 0 readlink -f /dev/block/by-name/" + part, expected_path)
        match("su 0 blockdev --getsize64 " + expected_path, str(size))
        ue = read_fn("su 0 cat /sys/class/block/%s/uevent" % expected_node).splitlines()
        if "PARTNAME=" + part not in ue or "DEVTYPE=partition" not in ue:
            raise SystemExit("STOP wrong partition identity for %s on %s" % (part, expected_node))
        verified[part] = expected_path
    return verified


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--preflight-only", action="store_true",
                    help="Verify local images and live microSD recovery targets without writing or rebooting")
    args = ap.parse_args()

    stamp = time.strftime("%Y%m%d-%H%M%S")
    uart_log = ROOT / "logs" / ("uart-sd-bootstrap-nvme-%s.txt" % stamp)
    summary_log = ROOT / "logs" / ("sd-bootstrap-nvme-%s.txt" % stamp)

    # Validate local staging files first before touching ADB.
    for part, (fname, sha) in FILES.items():
        if part not in SD_PARTS:
            raise SystemExit("STOP unknown target partition %r" % (part,))
        _, max_size = SD_PARTS[part]
        p = STAGE / fname
        if not p.is_file():
            raise SystemExit("local file missing: %s" % p)
        local_size = p.stat().st_size
        if (part == "misc" and local_size != max_size) or local_size > max_size:
            raise SystemExit("local size invalid for %s: %d (limit %d)" % (p, local_size, max_size))
        if file_sha(p) != sha:
            raise SystemExit("local hash mismatch: %s" % p)

    subprocess.run([ADB, "connect", TARGET], capture_output=True, timeout=10)

    def _read(cmd):
        out, _ = sh(cmd, timeout=15)
        return out.strip()

    verified_paths = verify_sd_recovery_targets(_read, FILES, STAGE)
    for part, path in verified_paths.items():
        print("preflight OK %s -> %s (target=%s)" % (part, path, TARGET))
    if args.preflight_only:
        print("PREFLIGHT_ONLY PASS (zero writes)")
        return

    misc_dev = verified_paths["misc"]
    # Back up the full 16 MiB misc partition before overwriting it.  Keep the
    # remote command as ONE argument so adb's remote shell interprets the
    # redirection (passing "2>/dev/null" as a separate argv made dd fail and
    # previously produced 24-byte "dd: bad arg" backup files).
    bdir = ROOT / "logs" / "sd-bootstrap-backups"
    bdir.mkdir(parents=True, exist_ok=True)
    if _read("su 0 readlink -f /dev/block/by-name/misc") != misc_dev:
        raise SystemExit("STOP misc mapping changed before backup")
    live_misc_sha, _ = sh("su 0 sha256sum %s" % misc_dev, timeout=30)
    live_misc_sha = live_misc_sha.split()[0]
    cur_misc = adb(
        ["exec-out", "su 0 dd if=%s bs=1048576 2>/dev/null" % misc_dev],
        binary=True, timeout=90,
    )
    if len(cur_misc) != 16 * 1024 * 1024:
        raise SystemExit("misc backup size invalid: %d (expected 16777216)" % len(cur_misc))
    cur_misc_sha = hashlib.sha256(cur_misc).hexdigest()
    if cur_misc_sha != live_misc_sha:
        raise SystemExit("misc backup hash mismatch: local=%s remote=%s" % (cur_misc_sha, live_misc_sha))
    backup_path = bdir / ("misc-before-sd-bootstrap-%s.img" % stamp)
    backup_path.write_bytes(cur_misc)
    (backup_path.with_suffix(".sha256")).write_text("%s  %s\n" % (cur_misc_sha, backup_path.name), encoding="ascii")
    print("backup misc OK %s (%d bytes) %s" % (backup_path, len(cur_misc), cur_misc_sha))

    remote = "/data/local/tmp/sd-bootstrap-%s" % stamp
    sh("rm -rf %s; mkdir -p %s" % (remote, remote))
    write_log = []
    for part, (fname, sha) in FILES.items():
        dev_path = verified_paths[part]
        adb(["push", str(STAGE / fname), remote + "/" + fname], timeout=180)
        out, _ = sh("sha256sum %s/%s" % (remote, fname))
        if out.split()[0] != sha:
            raise SystemExit("push hash mismatch " + fname)
        # Re-verify physical target mapping immediately before every write.
        if _read("su 0 readlink -f /dev/block/by-name/" + part) != dev_path:
            raise SystemExit("STOP target mapping changed before writing %s (expected %s)" % (part, dev_path))
        out, _ = sh("su 0 dd if=%s/%s of=%s bs=1048576 conv=fsync 2>&1" % (remote, fname, dev_path), timeout=120)
        write_log.append("write %s (%s) <- %s: %s" % (part, dev_path, fname, out.strip()))
        rb, _ = sh("su 0 sha256sum %s" % dev_path, timeout=120)
        if rb.split()[0] != sha:
            raise SystemExit("readback mismatch %s (%s): %s" % (part, dev_path, rb.split()[0]))
        write_log.append("verify %s (%s) OK %s" % (part, dev_path, sha))
    # Free /data/local/tmp immediately; these multi-MB staging copies are not
    # needed after the partitions are written and verified.
    sh("rm -rf %s" % remote, check=False)
    print("\n".join(write_log))

    cap = UartCapture("COM7", uart_log)
    cap.start()
    time.sleep(1.0)
    subprocess.run([ADB, "-s", TARGET, "reboot"], capture_output=True, timeout=10)
    # Fresh first boot on NVMe may take a while (format metadata/userdata, dexopt). Capture 260s by default.
    time.sleep(int(os.environ.get("BOOT_CAPTURE_SECONDS", "260")))
    cap.stop.set()
    cap.join(timeout=5)
    uart_text = cap.buf.decode("utf-8", "replace")
    pat = re.compile(r"pcie|nvme|PHY enabled|Attempting slot|Loading Environment|Load bootconfig|slot_suffix|GetBootDevices|by-name|super|vbmeta|fs_mgr|F2FS|EXT4|f2fs|vold|metadata|userdata|mediatek|keymint|gatekeeper|zygote|surfaceflinger|Boot|boot|SELinux|avc|init:|reboot|panic|ERROR|Error|failed", re.I)
    lines = [ln for ln in uart_text.splitlines() if pat.search(ln)]
    summary = []
    summary.append("stamp=%s uart_log=%s (%d bytes)" % (stamp, uart_log, len(cap.buf)))
    summary.append("writes:\n" + "\n".join(write_log))
    summary.append("--- filtered tail ---\n" + "\n".join(lines[-400:]))
    summary_log.write_text("\n".join(summary) + "\n", encoding="utf-8")

    # try adb/ping after boot (bounded; board may have no network with fresh userdata)
    try:
        subprocess.run([ADB, "connect", TARGET], capture_output=True, timeout=5)
        p = subprocess.run([ADB, "-s", TARGET, "shell", "getprop sys.boot_completed; getprop ro.boot.slot_suffix; getprop ro.boot.boot_devices; mount | grep -E ' /data | /system | /vendor ' | head"], capture_output=True, timeout=8)
        print("ADB check rc=%d out=%r err=%r" % (p.returncode, p.stdout.decode('utf-8','replace')[:1000], p.stderr.decode('utf-8','replace')[:300]))
    except Exception as e:
        print("ADB check failed/timeout:", type(e).__name__)
    print("SUMMARY:", summary_log)
    print("\n".join(lines[-120:]))


if __name__ == "__main__":
    main()












