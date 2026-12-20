#!/usr/bin/env bash
set -euo pipefail
WS=/mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe
D="$WS/patches/android/option-a-v2/stockabi-nvme-diag"
SB="$WS/patches/android/option-a-v2/slot-b-test"
AVB="$WS/research/src/aosp-avb/avbtool.py"
INIT_FP='Radxa/a527_radxa_a5_arm64/a527-radxa-a5:13/TQ2A.230405.003.B2/yw01241502:userdebug/test-keys'

aarch64-linux-gnu-gcc -static -O2 -Wall -o "$D/init.aarch64" "$D/init.c"
rm -rf "$D/init_root"
mkdir -p "$D/init_root/dev" "$D/init_root/proc" "$D/init_root/sys" "$D/init_root/tmp"
install -m 0755 "$D/init.aarch64" "$D/init_root/init"
find "$D/init_root" -exec touch -h -d '2026-12-19 00:00:00 UTC' {} +
(cd "$D/init_root" && find . -print0 | sort -z | cpio --null --reproducible -o -H newc --quiet | gzip -9 -n > "$D/initramfs-diag.cpio.gz")

python3 "$SB/mkbootimg.py" --header_version 4 --os_version 13.0.0 --os_patch_level 2023-08 \
  --ramdisk "$D/initramfs-diag.cpio.gz" -o "$D/init_boot_b-stockabi-diag.raw"
cp "$D/init_boot_b-stockabi-diag.raw" "$D/init_boot_b-stockabi-diag.img"
python3 "$AVB" add_hash_footer --image "$D/init_boot_b-stockabi-diag.img" \
  --partition_size 8388608 --partition_name init_boot \
  --salt 563fc5667f83e8698cb7307b0eecea79986f399f6846f264100d8beb6b0d370e \
  --algorithm NONE \
  --prop 'com.android.build.init_boot.os_version:13' \
  --prop "com.android.build.init_boot.fingerprint:$INIT_FP" \
  --prop 'com.android.build.init_boot.security_patch:2023-08-05' >/dev/null

sha256sum "$D/init.c" "$D/init.aarch64" "$D/initramfs-diag.cpio.gz" "$D/init_boot_b-stockabi-diag.img" | tee "$D/hashes.txt"
ls -l "$D/init_boot_b-stockabi-diag.img"
