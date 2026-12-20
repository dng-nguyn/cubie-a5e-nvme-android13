#!/usr/bin/env bash
# Build an init_boot image whose /init is the preinit wait wrapper and whose
# /init.android is the stock Android first-stage init (taken from the stock
# init_boot_b.img). The vendor ramdisk has no /init, so this /init runs as PID 1.
set -euo pipefail
WS=/mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe
STAGE="$WS/patches/android/option-a-v2/sd-bootstrap/slot-b-rev1"
DIAG="$WS/patches/android/option-a-v2/stockabi-nvme-diag"
SB="$WS/patches/android/option-a-v2/slot-b-test"
AVB="$WS/research/src/aosp-avb/avbtool.py"
WORK=/home/dinhcap/cubie/stockabi-bootstrap-preinit

aarch64-linux-gnu-gcc -static -O2 -Wall -o "$DIAG/preinit_wait.aarch64" "$DIAG/preinit_wait.c"

rm -rf "$WORK/ib"; mkdir -p "$WORK/ib/unpacked" "$WORK/ib/root"
python3 "$SB/unpack_bootimg.py" --boot_img "$STAGE/init_boot_b.img" --out "$WORK/ib/unpacked" >/dev/null
lz4 -d -c "$WORK/ib/unpacked/ramdisk" > "$WORK/ib/ramdisk.cpio"
(cd "$WORK/ib/root" && cpio -id --quiet < "$WORK/ib/ramdisk.cpio")
mv "$WORK/ib/root/init" "$WORK/ib/root/init.android"
install -m 0755 "$DIAG/preinit_wait.aarch64" "$WORK/ib/root/init"
find "$WORK/ib/root" -exec touch -h -d '2026-12-19 00:00:00 UTC' {} +
(cd "$WORK/ib/root" && find . -print0 | sort -z | cpio --null --reproducible -o -H newc --quiet | gzip -9 -n > "$WORK/ib/initramfs-preinit.cpio.gz")
ls -l "$WORK/ib/initramfs-preinit.cpio.gz"

python3 "$SB/mkbootimg.py" --header_version 4 --os_version 13.0.0 --os_patch_level 2023-08 \
  --ramdisk "$WORK/ib/initramfs-preinit.cpio.gz" -o "$WORK/ib/init_boot_b-preinit.raw"
cp "$WORK/ib/init_boot_b-preinit.raw" "$STAGE/init_boot_b-preinit.img"
python3 "$AVB" add_hash_footer --image "$STAGE/init_boot_b-preinit.img" \
  --partition_size 8388608 --partition_name init_boot \
  --salt 563fc5667f83e8698cb7307b0eecea79986f399f6846f264100d8beb6b0d370e \
  --algorithm NONE \
  --prop 'com.android.build.init_boot.os_version:13' \
  --prop 'com.android.build.init_boot.fingerprint:Radxa/a527_radxa_a5_arm64/a527-radxa-a5:13/TQ2A.230405.003.B2/yw01241502:userdebug/test-keys' \
  --prop 'com.android.build.init_boot.security_patch:2023-08-05' >/dev/null
sha256sum "$DIAG/preinit_wait.c" "$DIAG/preinit_wait.aarch64" "$STAGE/init_boot_b-preinit.img"
ls -l "$STAGE/init_boot_b-preinit.img"