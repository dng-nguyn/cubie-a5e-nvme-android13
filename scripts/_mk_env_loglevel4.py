import struct, zlib, hashlib, pathlib
stage = pathlib.Path(r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe\patches\android\option-a-v2\sd-bootstrap\slot-b-rev1")
d = (stage / "env_b-full.img").read_bytes()
ENV = 131072; DATA = ENV - 4
assert len(d) == 262144
assert struct.unpack_from("<I", d, 0)[0] == (zlib.crc32(d[4:ENV]) & 0xffffffff)
data = d[4:ENV]
old = b"loglevel=8\x00"
assert data.count(old) == 1, data.count(old)
new = data.replace(old, b"loglevel=4\x00", 1)
new = new[:DATA].ljust(DATA, b"\x00")
crc = zlib.crc32(new) & 0xffffffff
out = struct.pack("<I", crc) + new + b"\x00" * (262144 - ENV)
assert len(out) == 262144
p = stage / "env_b-full-loglevel4.img"
p.write_bytes(out)
d2 = p.read_bytes()
assert struct.unpack_from("<I", d2, 0)[0] == (zlib.crc32(d2[4:ENV]) & 0xffffffff)
print("wrote", p.name, len(out), "crc", hex(crc), "sha", hashlib.sha256(out).hexdigest())
