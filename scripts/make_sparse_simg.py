#!/usr/bin/env python3
"""Convert the NTFS-sparse raw NVMe image to an Android sparse image (simg)
without reading the sparse holes. Usage: make_sparse_simg.py SRC.raw DST.simg"""
import os, struct, sys, time

sys.path.insert(0, r"C:\Users\Admin\Desktop\Cubie-A5E-NVMe\scripts")
from clone_sparse_file import query_ranges

BLK = 4096
MAX_RAW_BLOCKS = 16384  # 64 MiB per RAW chunk
TYPE_RAW = 0xCAC1
TYPE_DONT_CARE = 0xCAC3


def main():
    src, dst = sys.argv[1], sys.argv[2]
    size = os.path.getsize(src)
    if size % BLK:
        raise SystemExit("size not 4K aligned")
    total_blks = size // BLK
    ranges = query_ranges(src, size)
    print("allocated ranges", len(ranges), "bytes", sum(e - s for s, e in ranges), flush=True)
    br = []
    for s, e in ranges:
        bs = s // BLK
        be = (e + BLK - 1) // BLK
        if br and bs <= br[-1][1]:
            br[-1][1] = max(br[-1][1], be)
        else:
            br.append([bs, be])
    chunks = []
    cur = 0
    for bs, be in br:
        if bs > cur:
            chunks.append((TYPE_DONT_CARE, cur, bs - cur))
        pos = bs
        while pos < be:
            n = min(be - pos, MAX_RAW_BLOCKS)
            chunks.append((TYPE_RAW, pos, n))
            pos += n
        cur = be
    if cur < total_blks:
        chunks.append((TYPE_DONT_CARE, cur, total_blks - cur))
    print("simg chunks", len(chunks), "raw blocks", sum(n for t, o, n in chunks if t == TYPE_RAW), flush=True)
    with open(src, "rb", buffering=0) as fi, open(dst, "wb", buffering=0) as fo:
        fo.write(struct.pack("<IHHHHIIII", 0xED26FF3A, 1, 0, 28, 12, BLK,
                             total_blks, len(chunks), 0))
        t0 = time.time()
        for idx, (t, blk, n) in enumerate(chunks):
            if t == TYPE_DONT_CARE:
                fo.write(struct.pack("<HHII", TYPE_DONT_CARE, 0, n, 12))
            else:
                fo.write(struct.pack("<HHII", TYPE_RAW, 0, n, 12 + n * BLK))
                fi.seek(blk * BLK)
                left = n * BLK
                while left:
                    b = fi.read(min(left, 32 << 20))
                    if not b:
                        raise SystemExit("short read")
                    fo.write(b)
                    left -= len(b)
            if (idx + 1) % 20 == 0 or idx + 1 == len(chunks):
                print(f"  chunk {idx+1}/{len(chunks)} ({time.time()-t0:.1f}s)", flush=True)
        fo.flush()
        os.fsync(fo.fileno())
    print("DONE", dst, os.path.getsize(dst), flush=True)


if __name__ == "__main__":
    main()
