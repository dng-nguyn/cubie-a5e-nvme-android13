"""Passive COM7 capture across a manual power cycle (cold boot)."""
import pathlib, sys, time, serial

out = pathlib.Path(sys.argv[1])
secs = int(sys.argv[2]) if len(sys.argv) > 2 else 150
s = serial.Serial("COM7", 115200, timeout=0.2)
with out.open("wb") as f:
    print("CAPTURING", out, flush=True)
    t0 = time.monotonic()
    while time.monotonic() - t0 < secs:
        b = s.read(4096)
        if b:
            f.write(b)
            f.flush()
s.close()
print("DONE", out, out.stat().st_size, flush=True)
