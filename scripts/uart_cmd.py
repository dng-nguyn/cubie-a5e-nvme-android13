#!/usr/bin/env python3
"""Send one or more shell commands to the Android serial console on COM7 and
print what comes back. Usage: uart_cmd.py "cmd" [wait_seconds]"""
import sys
import time

import serial

port = sys.argv[1] if len(sys.argv) > 1 else "COM7"
cmd = sys.argv[2] if len(sys.argv) > 2 else ""
wait = float(sys.argv[3]) if len(sys.argv) > 3 else 4.0

s = serial.Serial(port, 115200, timeout=0.3)
try:
    s.write(b"\r\n")
    time.sleep(0.3)
    s.read(8192)
    if cmd:
        s.write(cmd.encode() + b"\r\n")
    t = time.time()
    data = b""
    while time.time() - t < wait:
        data += s.read(8192)
finally:
    s.close()
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stdout.write(data.decode("utf-8", "replace"))