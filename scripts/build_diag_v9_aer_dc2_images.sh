#!/usr/bin/env bash
# Build AER + Device Control 2 diagnostic images (v9 + AER + DC2 delta).
set -euo pipefail
WS=/mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe
OUT=/home/dinhcap/cubie/stock/out-stock
STAGE="$WS/patches/android/option-a-v2/sd-bootstrap/slot-b-rev1"
MK="$WS/patches/android/option-a-v2/slot-b-test/mkbootimg.py"
AVB="$WS/research/src/aosp-avb/avbtool.py"
A="$WS/research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack-diag-v9-aer-dc2"
IMG="$A/Image-5.15.119-aiot-t527-android13-v1.0-legacy-phy-v2c-rev1-msiack-diag-v9-aer-dc2"
VRAM=/home/dinhcap/cubie/stockabi-diag-vram-strict/vendor_ramdisk_diag-strict-nommc.cpio.lz4
BOOTCONFIG="$WS/patches/android/option-a-v2/slot-b-test/vendor_boot_a_unpacked/bootconfig"
DTB="$STAGE/dtb-slot-a-gen2-cldo1on.dtb"

mkdir -p "$A"
cp "$OUT/arch/arm64/boot/Image" "$IMG"
cp "$OUT/vmlinux.symvers" "$A/vmlinux.symvers"
cp "$OUT/System.map" "$A/System.map"
cp "$OUT/.config" "$A/config"
cp "$OUT/build-image-v9-aer.log" "$A/build-image.log"
cp /home/dinhcap/cubie/stock/backup-v9-aer-prep/pci.c.v9-orig "$A/pci.c.v9-orig"
cp /home/dinhcap/cubie/stock/backup-v9-aer-prep/pci.c.aer-orig "$A/pci.c.aer-orig"
sha256sum "$IMG" "$A/vmlinux.symvers" "$VRAM" "$DTB"

python3 "$MK" --header_version 4 --os_version 13.0.0 --os_patch_level 2023-08 \
  --kernel "$IMG" \
  --ramdisk "$WS/patches/android/option-a-v2/slot-b-test/boot_a_unpacked/ramdisk" \
  --cmdline "" -o /tmp/boot_b-msiack-diag-v9-aer-dc2.raw
cp /tmp/boot_b-msiack-diag-v9-aer-dc2.raw "$STAGE/boot_b-msiack-diag-v9-aer-dc2.img"
python3 "$AVB" add_hash_footer --image "$STAGE/boot_b-msiack-diag-v9-aer-dc2.img" \
  --partition_size 67108864 --partition_name boot \
  --salt a01770fffa9fd8912378bd580d934d9a16fed373880fea25fc901e89176eb095 \
  --algorithm NONE \
  --prop "com.android.build.boot.os_version:13" \
  --prop "com.android.build.boot.fingerprint:Radxa/a527_radxa_a5_arm64/a527-radxa-a5:13/TQ2A.230405.003.B2/yw01241625:userdebug/test-keys" \
  --prop "com.android.build.boot.security_patch:2023-08-05" >/dev/null
sha256sum "$STAGE/boot_b-msiack-diag-v9-aer-dc2.img"

VENDOR_CMDLINE='printk.devkmsg=on androidboot.verifiedbootstate=orange pcie_aspm=off nvme_core.default_ps_max_latency_us=0 nvme.max_host_mem_size_mb=0 nvme.diag_single_vector=1 nvme.diag_pm9_aer=1 nvme_core.io_timeout=2 selinux=1 androidboot.selinux=permissive firmware_class.path=/vendor/etc/firmware bootconfig buildvariant=userdebug'
VENDOR_FP='Radxa/a527_radxa_a5_arm64/a527-radxa-a5:13/TQ2A.230405.003.B2/yw01241625:userdebug/test-keys'
OUTIMG="$STAGE/vendor_boot_b-diag-v9-aer-dc2-to2.img"
python3 "$MK" --header_version 4 --pagesize 2048 --base 0 \
  --kernel_offset 0x40080000 --ramdisk_offset 0x43400000 --tags_offset 0x40000100 \
  --dtb_offset 0x43300000 --vendor_cmdline "$VENDOR_CMDLINE" --board arm64 \
  --dtb "$DTB" --vendor_bootconfig "$BOOTCONFIG" \
  --ramdisk_type 1 --ramdisk_name '' \
  --vendor_ramdisk_fragment "$VRAM" \
  --vendor_boot /tmp/vendor_boot_b-diag-v9-aer-dc2-to2.raw
cp /tmp/vendor_boot_b-diag-v9-aer-dc2-to2.raw "$OUTIMG"
python3 "$AVB" add_hash_footer --image "$OUTIMG" \
  --partition_size 33554432 --partition_name vendor_boot \
  --salt 0f2e092ce2e0d2214275b24975e8659fadf6be887003245d4091e3bb0b0dc7ec \
  --algorithm NONE \
  --prop "com.android.build.vendor_boot.fingerprint:$VENDOR_FP" >/dev/null
sha256sum "$OUTIMG"
ls -l "$STAGE/boot_b-msiack-diag-v9-aer-dc2.img" "$OUTIMG"
