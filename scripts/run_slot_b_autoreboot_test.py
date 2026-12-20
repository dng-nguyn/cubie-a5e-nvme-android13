#!/usr/bin/env python3
"""Write one slot-B diagnostic variant (autoreboot init) over ADB and capture a cold reboot.

Unattended-safe design:
- writes only slot B partitions + misc block512 (never slot A)
- diagnostic init uses RB_AUTOBOOT instead of RB_POWER_OFF, so board returns to slot A
- captures COM7 UART from before reboot through diagnostic + Android return
"""
import argparse
import hashlib
import pathlib
import re
import subprocess
import sys
import threading
import time

import serial

ROOT = pathlib.Path(r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe")
ADB = r"C:\Users\Admin\Downloads\platform-tools\adb.exe"
import os
# Wi-Fi antenna removed: default to the Ethernet address configured via serial
# console (eth0 192.168.1.251/24 + ip rule pref 30000 lookup main).
TARGET = os.environ.get("CUBIE_ADB_TARGET", "192.168.1.251:5555")
PKG = ROOT / "patches" / "android" / "option-a-v2" / "slot-b-v2c-autoreboot"
MISC_B = ROOT / "logs" / "slot-b-backup-20261219" / "misc-slot-b.img"
MISC_B_SHA = "6c09afbf63653114dab3e8d0fb7153151807a70c155c61f1dea63c8ab9a05959"
COM = "COM7"
BAUD = 115200

COMMON = {
    "init": "init_boot_b-diag-autoreboot.img",
    "dtbo": "dtbo_b-stock.img",
}
CONFIGS = {
    "legacy-v2c-rev1": {
        "boot": "boot_b-legacy-phy.img",
        "vendor": "vendor_boot_b-diag-legacy-phy.img",
        "vbmeta": "vbmeta_b-unsigned-legacy-phy-autoreboot.img",
        **COMMON,
    },
    "legacy-parity": {
        "boot": "boot_b-legacy-phy-parity.img",
        "vendor": "vendor_boot_b-diag-legacy-phy.img",
        "vbmeta": "vbmeta_b-unsigned-legacy-phy-parity-autoreboot.img",
        **COMMON,
    },
    "dw-instr": {
        "boot": "boot_b-dw-host-instr.img",
        "vendor": "vendor_boot_b-diag-dw-host.img",
        "vbmeta": "vbmeta_b-unsigned-dw-host-instr-autoreboot.img",
        **COMMON,
    },
    "dw-mode": {
        "boot": "boot_b-dw-host-mode.img",
        "vendor": "vendor_boot_b-diag-dw-host.img",
        "vbmeta": "vbmeta_b-unsigned-dw-host-mode-autoreboot.img",
        **COMMON,
    },
    "dw-mode-reset10": {
        "boot": "boot_b-dw-host-mode-reset10.img",
        "vendor": "vendor_boot_b-diag-dw-host.img",
        "vbmeta": "vbmeta_b-unsigned-dw-host-mode-reset10-autoreboot.img",
        **COMMON,
    },
    "dw-mode-reset10-perst100": {
        "boot": "boot_b-dw-host-mode-reset10-perst100.img",
        "vendor": "vendor_boot_b-diag-dw-host.img",
        "vbmeta": "vbmeta_b-unsigned-dw-host-mode-reset10-perst100-autoreboot.img",
        **COMMON,
    },
    "dw-no0c94": {
        "boot": "boot_b-dw-host-mode-reset10-perst100-no0c94.img",
        "vendor": "vendor_boot_b-diag-dw-host.img",
        "vbmeta": "vbmeta_b-unsigned-dw-host-mode-reset10-perst100-no0c94-autoreboot.img",
        **COMMON,
    },
}
PART_NAMES = {"boot": "boot_b", "vendor": "vendor_boot_b", "init": "init_boot_b", "dtbo": "dtbo_b", "vbmeta": "vbmeta_b"}


def adb(args, timeout=60, check=True, binary=False):
    cmd = [ADB, "-s", TARGET] + args
    p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if check and p.returncode != 0:
        raise RuntimeError("adb %s failed rc=%d\n%s\n%s" % (args, p.returncode, p.stdout[-1000:], p.stderr[-1000:]))
    if binary:
        return p.stdout
    return p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def sh(cmd, timeout=60, check=True):
    return adb(["shell", cmd], timeout=timeout, check=check)


def file_sha(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def wait_slot_a(timeout=240):
    """Wait for board to go away and come back as booted Android slot A."""
    deadline = time.time() + timeout
    saw_down = False
    while time.time() < deadline:
        try:
            subprocess.run([ADB, "connect", TARGET], capture_output=True, timeout=5)
            p = subprocess.run([ADB, "-s", TARGET, "shell", "getprop sys.boot_completed"], capture_output=True, timeout=8)
            out = p.stdout.decode("utf-8", "replace").strip()
            if p.returncode == 0 and out == "1":
                slot, _ = sh("getprop ro.boot.slot_suffix", timeout=8, check=False)
                slot = slot.strip()
                if saw_down and slot == "_a":
                    return True, slot
                if not saw_down:
                    # still old Android instance
                    time.sleep(1)
                    continue
            else:
                saw_down = True
        except Exception:
            saw_down = True
        time.sleep(2)
    return False, "timeout"


class UartCapture(threading.Thread):
    def __init__(self, port, path):
        super().__init__(daemon=True)
        self.ser = serial.Serial(port, BAUD, timeout=0.1)
        self.ser.reset_input_buffer()
        self.path = pathlib.Path(path)
        self.stop = threading.Event()
        self.buf = bytearray()
        self.f = open(self.path, "wb")

    def run(self):
        while not self.stop.is_set():
            try:
                d = self.ser.read(4096)
                if d:
                    self.f.write(d)
                    self.f.flush()
                    self.buf.extend(d)
            except Exception:
                time.sleep(0.1)
        try:
            self.ser.close()
        except Exception:
            pass
        self.f.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, choices=sorted(CONFIGS))
    args = ap.parse_args()
    cfg = CONFIGS[args.config]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log_path = ROOT / "logs" / ("uart-slot-b-autoreboot-%s-%s.txt" % (args.config, stamp))
    summary_path = ROOT / "logs" / ("slot-b-autoreboot-%s-%s.txt" % (args.config, stamp))

    # verify local files
    expected = {}
    for k, fname in cfg.items():
        p = PKG / fname
        if not p.is_file():
            raise SystemExit("missing " + str(p))
        expected[PART_NAMES[k]] = file_sha(p)
    if file_sha(MISC_B) != MISC_B_SHA:
        raise SystemExit("misc-bootctrl-b.bin hash mismatch")

    subprocess.run([ADB, "connect", TARGET], capture_output=True, timeout=10)
    boot, _ = sh("getprop sys.boot_completed")
    slot, _ = sh("getprop ro.boot.slot_suffix")
    root, _ = sh("su 0 id")
    if boot.strip() != "1" or slot.strip() != "_a" or "uid=0" not in root:
        raise SystemExit("precondition failed: boot=%r slot=%r root=%r" % (boot, slot, root))

    # backup current misc block512 locally
    bdir = ROOT / "logs" / "slot-b-autoreboot-backups"
    bdir.mkdir(parents=True, exist_ok=True)
    # Single remote command argument so the shell handles 2>/dev/null (avoid
    # the old 24-byte "dd: bad arg 2>/dev/null" backup files).
    cur_misc = adb(
        ["exec-out", "su 0 dd if=/dev/block/by-name/misc bs=512 count=1 2>/dev/null"],
        binary=True, timeout=30,
    )
    if len(cur_misc) != 512:
        raise SystemExit("misc boot-control backup size invalid: %d (expected 512)" % len(cur_misc))
    (bdir / ("misc-before-%s-%s.bin" % (args.config, stamp))).write_bytes(cur_misc)

    # push files
    remote = "/data/local/tmp/autoreboot-%s" % args.config
    sh("rm -rf %s; mkdir -p %s" % (remote, remote))
    for k, fname in cfg.items():
        out, err = adb(["push", str(PKG / fname), remote + "/" + fname], timeout=180)
    adb(["push", str(MISC_B), remote + "/misc-slot-b.img"], timeout=60)
    # verify device-side hashes
    for k, fname in cfg.items():
        out, _ = sh("sha256sum %s/%s" % (remote, fname))
        if out.split()[0] != expected[PART_NAMES[k]]:
            raise SystemExit("push hash mismatch for " + fname)
    out, _ = sh("sha256sum %s/misc-slot-b.img" % remote)
    if out.split()[0] != MISC_B_SHA:
        raise SystemExit("pushed misc hash mismatch")

    # write partitions
    write_log = []
    for k, fname in cfg.items():
        part = PART_NAMES[k]
        cmd = "su 0 dd if=%s/%s of=/dev/block/by-name/%s bs=1048576 conv=fsync 2>&1" % (remote, fname, part)
        out, _ = sh(cmd, timeout=120)
        write_log.append("write %s <- %s: %s" % (part, fname, out.strip()))
        rb, _ = sh("su 0 sha256sum /dev/block/by-name/%s" % part, timeout=120)
        got = rb.split()[0]
        if got != expected[part]:
            raise SystemExit("readback mismatch %s: %s != %s" % (part, got, expected[part]))
        write_log.append("verify %s OK %s" % (part, got))
    # full 16 MiB misc partition from misc-slot-b.img (suffix b, B active)
    out, _ = sh("su 0 dd if=%s/misc-slot-b.img of=/dev/block/by-name/misc bs=1048576 conv=fsync 2>&1" % remote, timeout=120)
    write_log.append("write misc <- misc-slot-b.img: " + out.strip())
    rb, _ = sh("su 0 sha256sum /dev/block/by-name/misc", timeout=120)
    got = rb.split()[0]
    if got != MISC_B_SHA:
        raise SystemExit("misc readback mismatch: %s != %s" % (got, MISC_B_SHA))
    write_log.append("verify misc OK " + got)

    print("\n".join(write_log))

    # Start UART capture then reboot
    cap = UartCapture(COM, log_path)
    cap.start()
    time.sleep(1.0)
    subprocess.run([ADB, "-s", TARGET, "reboot"], capture_output=True, timeout=10)
    ok, slot_after = wait_slot_a(timeout=240)
    # keep capturing a little after return
    time.sleep(8)
    cap.stop.set()
    cap.join(timeout=5)
    uart_text = cap.buf.decode("utf-8", "replace")

    # Save summary and key evidence
    lines = [ln for ln in uart_text.splitlines() if re.search(r"(?i)HELLO|BOOT0|attempting slot|pcie|phy|nvme|DIAG DONE|rebooting to Android|endpoint|LnkSta|link up|speed change|timeout", ln)]
    diag_done = [ln for ln in uart_text.splitlines() if "DIAG DONE" in ln]
    present = any("nvme0=PRESENT" in ln for ln in diag_done)
    endpoint = "0000:01:00.0" in uart_text or "144d:" in uart_text
    link_up = ("link up success" in uart_text) or ("Phy link never came up" not in uart_text and "nvme0=PRESENT" in uart_text)
    summary = []
    summary.append("config=%s stamp=%s" % (args.config, stamp))
    summary.append("uart_log=%s (%d bytes)" % (log_path, len(cap.buf)))
    summary.append("writes:\n" + "\n".join(write_log))
    summary.append("return_ok=%s slot_after=%s" % (ok, slot_after))
    summary.append("diag_done=%r" % (diag_done[-1] if diag_done else None))
    summary.append("nvme_present=%s endpoint_seen=%s link_up_heuristic=%s" % (present, endpoint, link_up))
    summary.append("--- key lines ---\n" + "\n".join(lines[-160:]))
    summary_path.write_text("\n".join(summary) + "\n", encoding="utf-8")

    # verify Android slot A after return
    if ok:
        subprocess.run([ADB, "connect", TARGET], capture_output=True, timeout=10)
        post_boot, _ = sh("getprop sys.boot_completed")
        post_slot, _ = sh("getprop ro.boot.slot_suffix")
        post_root, _ = sh("su 0 id")
        print("returned Android: boot=%s slot=%s root=%s" % (post_boot.strip(), post_slot.strip(), post_root.strip()))
    else:
        print("WARNING: board did not return to Android slot A within timeout")
    print("SUMMARY:", summary_path)
    print(summary[-1])


if __name__ == "__main__":
    main()


