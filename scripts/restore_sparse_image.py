#!/usr/bin/env python3
"""Restore a compressed Android sparse image (.simg.gz) to a sparse raw disk image.

Usage:
  python restore_sparse_image.py android13-nvme-128g-r6-clean.simg.gz out.raw

Works on Windows (creates an NTFS sparse file) and Linux (seek holes).
The raw output is the exact 128,035,676,160-byte NVMe disk image (logical size);
only the real data (~3.9 GB) is allocated.

Flash the resulting raw image to the NVMe SSD with dd / Etcher / Win32DiskImager,
or on Linux extract with `gzip -dc ... | simg2img - /dev/nvme0n1`.
"""
import gzip, os, struct, sys

MAGIC = 0xED26FF3A
CHUNK_RAW = 0xCAC1
CHUNK_FILL = 0xCAC2
CHUNK_DONT_CARE = 0xCAC3
CHUNK_CRC32 = 0xCAC4


def set_windows_sparse(path):
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes
    FSCTL_SET_SPARSE = 0x000900C4
    CreateFileW = ctypes.windll.kernel32.CreateFileW
    CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                            wintypes.HANDLE]
    CreateFileW.restype = wintypes.HANDLE
    h = CreateFileW(path, 0xC0000000, 3, None, 3, 0x80, None)
    if h in (None, wintypes.HANDLE(-1).value):
        return
    ret = wintypes.DWORD(0)
    ctypes.windll.kernel32.DeviceIoControl(h, FSCTL_SET_SPARSE, None, 0, None, 0,
                                           ctypes.byref(ret), None)
    ctypes.windll.kernel32.CloseHandle(h)


def read_exact(f, n):
    buf = f.read(n)
    if len(buf) != n:
        raise SystemExit("unexpected EOF")
    return buf


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    raw_in = open(src, "rb")
    if src.endswith(".gz"):
        f = gzip.GzipFile(fileobj=raw_in, mode="rb")
    else:
        f = raw_in
    hdr = read_exact(f, 28)
    magic, major, minor, fhsz, chsz, blksz, total_blks, total_chunks, csum = struct.unpack("<IHHHHIIII", hdr)
    if magic != MAGIC:
        raise SystemExit(f"not an Android sparse image (magic={magic:#x})")
    if fhsz != 28 or chsz != 12:
        raise SystemExit(f"unsupported header sizes {fhsz}/{chsz}")
    total_size = total_blks * blksz
    print(f"simg: {total_blks} blocks x {blksz} = {total_size} bytes, {total_chunks} chunks", flush=True)
    with open(dst, "wb") as out:
        out.truncate(0)
        out.close()
    set_windows_sparse(dst)
    with open(dst, "r+b", buffering=0) as out:
        written_blocks = 0
        for i in range(total_chunks):
            ch = read_exact(f, 12)
            ctype, reserved, cblks, total_sz = struct.unpack("<HHII", ch)
            data_len = total_sz - 12
            if ctype == CHUNK_DONT_CARE:
                out.seek(cblks * blksz, os.SEEK_CUR)
            elif ctype == CHUNK_RAW:
                if data_len != cblks * blksz:
                    raise SystemExit(f"bad RAW chunk {i}")
                left = data_len
                while left:
                    b = f.read(min(left, 16 << 20))
                    if not b:
                        raise SystemExit("short RAW chunk")
                    out.write(b)
                    left -= len(b)
            elif ctype == CHUNK_FILL:
                fill = read_exact(f, 4)
                left = cblks * blksz
                chunk = (fill * ((1 << 20) // 4 + 1))[:1 << 20]
                while left:
                    n = min(left, len(chunk))
                    out.write(chunk[:n])
                    left -= n
            elif ctype == CHUNK_CRC32:
                f.read(data_len)
            else:
                raise SystemExit(f"unsupported chunk type {ctype:#x} at {i}")
            written_blocks += cblks
            if (i + 1) % 100 == 0 or i + 1 == total_chunks:
                print(f"  chunk {i+1}/{total_chunks} blocks={written_blocks}", flush=True)
        if written_blocks != total_blks:
            raise SystemExit(f"block count mismatch: {written_blocks} != {total_blks}")
        # Ensure exact logical length (hole at the end if any).
        out.seek(total_size - 1)
        out.write(b"\0")
        out.flush()
        os.fsync(out.fileno())
    print("DONE", dst, os.path.getsize(dst), flush=True)


if __name__ == "__main__":
    main()
