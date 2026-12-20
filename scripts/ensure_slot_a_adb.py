#!/usr/bin/env python3
"""Wait for Android slot A and bring up Ethernet ADB (192.168.1.251:5555).

Strategy: passively listen on COM7. Once userspace is clearly running
(markers like "healthd", "init: ", or an existing "console:/" prompt), send a
bare CR to elicit the console shell prompt, then send SHORT, unquoted setup
commands (a long quoted `sh -c` line can leave the shell at a `>` continuation
prompt if a character is lost). Ctrl-C is sent first to clear any pending
continuation line. Writes only happen after userspace markers / >=15 s of
listening, so U-Boot autoboot cannot be interrupted.
"""
import os
import subprocess
import sys
import time

import serial

ADB = r"C:\Users\Admin\Downloads\platform-tools\adb.exe"


def _detect_target():
    env_target = os.environ.get("CUBIE_ADB_TARGET", "").strip()
    if env_target:
        return env_target
    try:
        p = subprocess.run([ADB, "devices", "-l"], capture_output=True, text=True, timeout=8)
        for line in (p.stdout or "").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device" and "device:a527-radxa-a5" in line:
                return parts[0]
    except Exception:
        pass
    return "192.168.1.251:5555"


TARGET = _detect_target()
SETUP_CMDS = (
    "su 0 ip link set eth0 up",
    "su 0 ip addr add %s/24 dev eth0" % TARGET.split(":")[0],
    "su 0 ip rule add pref 30000 lookup main",
    "su 0 setprop service.adb.tcp.port 5555",
    "su 0 setprop ctl.restart adbd",
)
USERSPACE_MARKERS = (b"healthd", b"console:/", b"init: ", b"init: starting")


def adb_ready():
    try:
        subprocess.run([ADB, "connect", TARGET], capture_output=True, timeout=8)
        p = subprocess.run(
            [ADB, "-s", TARGET, "shell",
             "getprop sys.boot_completed; getprop ro.boot.slot_suffix; getprop ro.boot.boot_devices"],
            capture_output=True, timeout=10,
        )
        out = (p.stdout or b"").decode("utf-8", "replace")
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        if p.returncode != 0 or len(lines) < 3:
            return False
        boot_done, slot, boot_devs = lines[0], lines[1], " ".join(lines[2:])
        return (
            boot_done == "1"
            and slot == "_a"
            and "4020000.sdmmc" in boot_devs
            and "pcie" not in boot_devs
        )
    except Exception:
        return False


def try_fastboot_reset(s):
    """If the board sits in U-Boot fastboot (after a failed Android init reboot
    to 'bootloader'), send the documented COM7 sequence: CR, Ctrl-C, CR, then
    'reset'. Only called when the recent serial buffer mentions fastboot/=>."""
    s.write(b"\r\n")
    time.sleep(0.4)
    s.read(8192)
    s.write(b"\x03")
    time.sleep(0.4)
    s.read(8192)
    s.write(b"\r\n")
    time.sleep(0.4)
    s.read(8192)
    s.write(b"reset\r\n")
    time.sleep(0.8)
    s.read(8192)


def run_setup(s):
    s.write(b"\x03")
    time.sleep(0.3)
    s.read(8192)
    for cmd in SETUP_CMDS:
        s.write((cmd + "\r\n").encode())
        time.sleep(0.7)
        s.read(8192)


def ensure(timeout=300):
    t0 = time.time()
    if adb_ready():
        return True
    try:
        s = serial.Serial("COM7", 115200, timeout=0.2)
    except Exception:
        return False
    buf = b""
    userspace_seen = False
    last_cr = 0.0
    last_adb = 0.0
    last_setup = 0.0
    last_rx = time.time()
    try:
        while time.time() - t0 < timeout:
            ch = s.read(8192)
            if ch:
                last_rx = time.time()
                buf = (buf + ch)[-8000:]
                if any(m in ch for m in USERSPACE_MARKERS):
                    userspace_seen = True
            now = time.time()
            if b"console:/" in buf and now - last_setup > 6:
                run_setup(s)
                buf = b""
                last_setup = now
                for _ in range(8):
                    time.sleep(1.5)
                    if adb_ready():
                        return True
                last_adb = time.time()
            elif (b"fastboot" in buf.lower() or b"=>" in buf) and now - last_cr > 8:
                try_fastboot_reset(s)
                buf = b""
                last_cr = now
            elif (now - last_rx > 20 and now - last_cr > 10 and not userspace_seen):
                # Serial silent: most likely U-Boot fastboot waiting for USB
                # (a failed Android init reboot). Try the documented exit
                # sequence; harmless in kernel/userspace console states.
                try_fastboot_reset(s)
                buf = b""
                last_cr = now
                last_rx = time.time()
            elif userspace_seen and now - last_cr > 5:
                s.write(b"\r\n")
                last_cr = now
            elif not userspace_seen and now - t0 > 15 and now - last_cr > 5:
                s.write(b"\r\n")
                last_cr = now
            if now - last_adb > 5:
                if adb_ready():
                    return True
                last_adb = time.time()
    finally:
        s.close()
    return False


if __name__ == "__main__":
    ok = ensure(int(sys.argv[1]) if len(sys.argv) > 1 else 300)
    print(("SLOT_A_ADB_OK " + TARGET) if ok else ("SLOT_A_ADB_FAIL " + TARGET))
    sys.exit(0 if ok else 1)