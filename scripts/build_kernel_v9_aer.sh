#!/usr/bin/env bash
# Apply the PM9B1 AER snapshot diagnostic patch to the v9 instrumented kernel
# source (backup first) and rebuild Image. Config/ABI unchanged.
set -euo pipefail
SRC=/home/dinhcap/cubie/stock/linux-5.15
OUT=/home/dinhcap/cubie/stock/out-stock
PATCH=/mnt/c/Users/Admin/Documents/Codex/2026-12-18/r/outputs/pm9b1-v9-aer-snapshot.patch
BK=/home/dinhcap/cubie/stock/backup-v9-aer-prep
mkdir -p "$BK"
if [ ! -f "$BK/pci.c.v9-orig" ]; then
  cp "$SRC/drivers/nvme/host/pci.c" "$BK/pci.c.v9-orig"
fi
echo "orig pci.c sha256:"
sha256sum "$BK/pci.c.v9-orig"
if ! grep -q 'diag_pm9_aer' "$SRC/drivers/nvme/host/pci.c"; then
  cd "$SRC"
  patch -p1 < "$PATCH"
fi
echo "patched pci.c sha256:"
sha256sum "$SRC/drivers/nvme/host/pci.c"

TC=/home/dinhcap/cubie/toolchain/clang-r450784d
export PATH=$TC/bin:$PATH
export LD_LIBRARY_PATH=$TC/lib64:${LD_LIBRARY_PATH:-}
export HOSTLDFLAGS=-fuse-ld=lld
cd "$SRC"
make -C "$SRC" O="$OUT" ARCH=arm64 LLVM=1 LLVM_IAS=1 \
  CROSS_COMPILE=aarch64-linux-gnu- CC=clang HOSTCC=clang LD=ld.lld HOSTLD=ld.lld \
  NM=llvm-nm OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump READELF=llvm-readelf \
  STRIP=llvm-strip CLANG_TRIPLE=aarch64-linux-gnu- BSP_TOP=bsp/ \
  KERNEL_SRC_DIR="$SRC" KERNEL_OUT_DIR="$OUT" WERROR=0 \
  -j8 Image > "$OUT/build-image-v9-aer.log" 2>&1
tail -8 "$OUT/build-image-v9-aer.log"
sha256sum "$OUT/arch/arm64/boot/Image" "$OUT/vmlinux.symvers"
grep -c 'diag_pm9_aer' "$OUT/System.map" || true
