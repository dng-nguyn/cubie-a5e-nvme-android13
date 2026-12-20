"""Issue a serial-console reboot and capture UART for N seconds."""
import pathlib, sys, time, serial

out = pathlib.Path(sys.argv[1])
secs = int(sys.argv[2]) if len(sys.argv) > 2 else 75
s = serial.Serial("COM7", 115200, timeout=0.2)
# wake console
s.write(b"\r")
time.sleep(0.4)
s.reset_input_buffer()
s.write(b"su 0 sync; su 0 reboot\r\n")
with out.open("wb") as f:
    print("REBOOT SENT; CAPTURING", out, flush=True)
    t0 = time.monotonic()
    while time.monotonic() - t0 < secs:
        b = s.read(4096)
        if b:
            f.write(b)
            f.flush()
s.close()
print("DONE", out, out.stat().st_size, flush=True)
