#!/usr/bin/env bash
# Android bootstrap with a wait-for-NVMe wrapper instead of a fixed sleep.
#  - vendor ramdisk /init = preinit_waitdrive (loads modules, waits for
#    nvme0 live + nvme0n1 partitions, then execs /system/bin/init)
#  - init_boot /init = same wrapper, /init.android = stock Android init
#  - full module list (stock minus sunxi_pd_test.ko)
#  - DTB gen2 + CLDO1 always-on
set -euo pipefail
WS=/mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe
STAGE="$WS/patches/android/option-a-v2/sd-bootstrap/slot-b-rev1"
DIAG="$WS/patches/android/option-a-v2/stockabi-nvme-diag"
SB="$WS/patches/android/option-a-v2/slot-b-test"
MK="$SB/mkbootimg.py"
AVB="$WS/research/src/aosp-avb/avbtool.py"
WORK=/home/dinhcap/cubie/stockabi-bootstrap-waitdrive

aarch64-linux-gnu-gcc -static -O2 -Wall -o "$DIAG/preinit_waitdrive.aarch64" "$DIAG/preinit_waitdrive.c"

# ---- init_boot: wrapper /init + Android /init.android ----------------------
rm -rf "$WORK/ib"; mkdir -p "$WORK/ib/unpacked" "$WORK/ib/root"
python3 "$SB/unpack_bootimg.py" --boot_img "$STAGE/init_boot_b.img" --out "$WORK/ib/unpacked" >/dev/null
lz4 -d -c "$WORK/ib/unpacked/ramdisk" > "$WORK/ib/ramdisk.cpio"
(cd "$WORK/ib/root" && cpio -id --quiet < "$WORK/ib/ramdisk.cpio")
mv "$WORK/ib/root/init" "$WORK/ib/root/init.android"
install -m 0755 "$DIAG/preinit_waitdrive.aarch64" "$WORK/ib/root/init"
find "$WORK/ib/root" -exec touch -h -d '2026-12-19 00:00:00 UTC' {} +
(cd "$WORK/ib/root" && find . -print0 | sort -z | cpio --null --reproducible -o -H newc --quiet | gzip -9 -n > "$WORK/ib/initramfs.cpio.gz")
python3 "$MK" --header_version 4 --os_version 13.0.0 --os_patch_level 2023-08 \
  --ramdisk "$WORK/ib/initramfs.cpio.gz" -o "$WORK/ib/init_boot.raw"
cp "$WORK/ib/init_boot.raw" "$STAGE/init_boot_b-waitdrive.img"
python3 "$AVB" add_hash_footer --image "$STAGE/init_boot_b-waitdrive.img" \
  --partition_size 8388608 --partition_name init_boot \
  --salt 563fc5667f83e8698cb7307b0eecea79986f399f6846f264100d8beb6b0d370e \
  --algorithm NONE \
  --prop 'com.android.build.init_boot.os_version:13' \
  --prop 'com.android.build.init_boot.fingerprint:Radxa/a527_radxa_a5_arm64/a527-radxa-a5:13/TQ2A.230405.003.B2/yw01241502:userdebug/test-keys' \
  --prop 'com.android.build.init_boot.security_patch:2023-08-05' >/dev/null

# ---- full modules.load minus sunxi_pd_test.ko -----------------------------
rm -rf "$WORK/stock"; mkdir -p "$WORK/stock"
(cd "$WORK/stock" && lz4 -d -c "$SB/vendor_boot_a_unpacked/vendor_ramdisk00" | cpio -id --quiet 2>/dev/null)
grep -v '^sunxi_pd_test\.ko$' "$WORK/stock/lib/modules/modules.load" > "$WORK/modules.load.full"

# ---- vendor ramdisk: wrapper /init + full modules.load --------------------
rm -rf "$WORK/vr"; mkdir -p "$WORK/vr/root"
cd "$WORK/vr/root"
lz4 -d -c "$STAGE/vendor_ramdisk_trimmed.cpio.gz" | cpio -id --quiet 2>/dev/null
rm -f init
install -m 0755 "$DIAG/preinit_waitdrive.aarch64" init
cp "$WORK/modules.load.full" lib/modules/modules.load
while read -r m; do
  [ -e "lib/modules/$m" ] || { echo "missing module $m"; exit 1; }
done < lib/modules/modules.load
find . -exec touch -h -d '2026-12-19 00:00:00 UTC' {} +
find . -print0 | sort -z | cpio --null --reproducible -o -H newc --quiet 2>/dev/null | lz4 -l -9 -c > "$WORK/vendor_ramdisk_waitdrive.cpio.lz4"
sha256sum "$WORK/vendor_ramdisk_waitdrive.cpio.lz4"

# ---- vendor_boot ----------------------------------------------------------
BOOTCONFIG="$SB/vendor_boot_a_unpacked/bootconfig"
DTB="$STAGE/dtb-slot-a-gen2-cldo1on.dtb"
VENDOR_CMDLINE='printk.devkmsg=on androidboot.verifiedbootstate=orange pcie_aspm=off nvme_core.default_ps_max_latency_us=0 nvme.max_host_mem_size_mb=0 selinux=1 androidboot.selinux=permissive firmware_class.path=/vendor/etc/firmware bootconfig buildvariant=userdebug'
VENDOR_FP='Radxa/a527_radxa_a5_arm64/a527-radxa-a5:13/TQ2A.230405.003.B2/yw01241625:userdebug/test-keys'
OUT="$STAGE/vendor_boot_b-gen2-cldo1on-waitdrive.img"
python3 "$MK" --header_version 4 --pagesize 2048 --base 0 \
  --kernel_offset 0x40080000 --ramdisk_offset 0x43400000 --tags_offset 0x40000100 \
  --dtb_offset 0x43300000 --vendor_cmdline "$VENDOR_CMDLINE" --board arm64 \
  --dtb "$DTB" --vendor_bootconfig "$BOOTCONFIG" \
  --ramdisk_type 1 --ramdisk_name '' \
  --vendor_ramdisk_fragment "$WORK/vendor_ramdisk_waitdrive.cpio.lz4" \
  --vendor_boot "$WORK/vendor_boot.raw"
cp "$WORK/vendor_boot.raw" "$OUT"
python3 "$AVB" add_hash_footer --image "$OUT" \
  --partition_size 33554432 --partition_name vendor_boot \
  --salt 0f2e092ce2e0d2214275b24975e8659fadf6be887003245d4091e3bb0b0dc7ec \
  --algorithm NONE \
  --prop "com.android.build.vendor_boot.fingerprint:$VENDOR_FP" >/dev/null
sha256sum "$DIAG/preinit_waitdrive.c" "$DIAG/preinit_waitdrive.aarch64" \
  "$STAGE/init_boot_b-waitdrive.img" "$OUT"
ls -l "$OUT"