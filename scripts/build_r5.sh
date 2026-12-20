#!/usr/bin/env bash
set -euo pipefail
export R5=/mnt/c/Users/Admin/Documents/Codex/2026-12-18/r/outputs/a5e-spi-r2/r5
R4=/mnt/c/Users/Admin/Documents/Codex/2026-12-18/r/outputs/a5e-spi-r2/r4
proj=/mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe
work=$(mktemp -d /home/dinhcap/cubie/spi-r5.XXXXXX)
echo "$work" > "$R5/build-dir.txt"
cp -a /home/dinhcap/cubie/aw-prod "$work/aw-prod"
mkdir "$work/board"
cp "$R5/uboot-board.dts" "$work/board/"
cd "$work/aw-prod"
patch -p1 < "$R5/changes-from-aw-prod.patch"
cp "$R5/aw-prod.config" .config
export SOURCE_DATE_EPOCH=1753755395
make ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error LICHEE_BOARD_CONFIG_DIR="$work/board" olddefconfig > "$R5/r5-olddefconfig.log" 2>&1
make -j8 ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error LICHEE_BOARD_CONFIG_DIR="$work/board" u-boot.bin u-boot.dtb > "$R5/r5.log" 2>&1
cp .config "$R5/aw-prod.config"
cp .config "$R5/aw-prod.config.built"
cp dts/dt.dtb "$R5/u-boot.dtb" 2>/dev/null || cp u-boot.dtb "$R5/u-boot.dtb"
cp u-boot.bin "$R5/u-boot.bin"
cp u-boot-nodtb.bin "$R5/u-boot-nodtb.bin" 2>/dev/null || true
grep -n "SUNXI_COMP" .config
ls -l u-boot.bin u-boot.dtb
echo "--- dtb check vs r4 ---"
cmp dts/dt.dtb "$R4/u-boot.dtb" && echo "dtb identical to r4" || echo "DTB DIFFERS"
echo "--- u-boot.bin embedded dtb check ---"
python3 - "$R5/u-boot.bin" "$R5/u-boot.dtb" <<'PY'
import sys, struct, hashlib
ub=open(sys.argv[1],'rb').read()
dtb=open(sys.argv[2],'rb').read()
off=0x4F0
o=struct.unpack_from('<I', ub, off)[0]
print('dtb offset in header @0x4F0 =', hex(o), 'len field @0x4F4 =', hex(struct.unpack_from('<I',ub,0x4F4)[0]))
idx=ub.find(dtb[:64])
print('dtb header found in u-boot.bin at', hex(idx) if idx>=0 else idx)
print('embedded dtb == u-boot.dtb:', idx>=0 and ub[idx:idx+len(dtb)]==dtb)
print('u-boot.bin sha256', hashlib.sha256(ub).hexdigest(), 'size', len(ub))
PY
echo "--- pack ---"
python3 "$proj/scripts/build_spinor_candidate.py" "$R4/pack/cubie-a5e-spinor-candidate.img" "$R5/u-boot.bin" "$R5/pack" > "$R5/pack.log" 2>&1
tail -20 "$R5/pack.log"
cmp "$R5/pack/env.bin" "$proj/images/spinor-candidate-ll4-bd2/env-nvme-ll4-bd2.fex" && echo "env identical to env-nvme-ll4-bd2.fex"
python3 "$proj/scripts/validate_spi_image.py" "$R5/pack/cubie-a5e-spinor-candidate.img" > "$R5/validation.txt" 2>&1 || true
tail -25 "$R5/validation.txt"
sha256sum "$R5/u-boot.bin" "$R5/u-boot.dtb" "$R5/pack/cubie-a5e-spinor-candidate.img"
