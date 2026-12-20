#!/usr/bin/env bash
# Package stock-ABI-compatible SPI NOR tool boot pair (offline, read-only on out-spinor-tool):
#   1. boot_b-spinor-tool.img (64 MiB AVB-footered boot image: out-spinor-tool Image + stock boot_a_unpacked/ramdisk)
#   2. vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img (32 MiB AVB-footered vendor_boot image:
#      identical to vendor_boot_b-gen2-cldo1on-waitdrive.img except dtb-slot-a-gen2-cldo1on-spinor.dtb)
#   3. Copy Image, vmlinux.symvers, System.map, .config into research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack-spinor-tool/
set -euo pipefail

WS=/mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe
OUT=/home/dinhcap/cubie/stock/out-spinor-tool
STAGE="$WS/patches/android/option-a-v2/sd-bootstrap/slot-b-rev1"
SB="$WS/patches/android/option-a-v2/slot-b-test"
MK="$SB/mkbootimg.py"
UNPACK="$SB/unpack_bootimg.py"
AVB="$WS/research/src/aosp-avb/avbtool.py"
ART="$WS/research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack-spinor-tool"
REF_SYMVERS="$WS/research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack-diag-v10-trace/vmlinux.symvers"
REF_VB="$STAGE/vendor_boot_b-gen2-cldo1on-waitdrive.img"

KERNEL="$OUT/arch/arm64/boot/Image"
SYMVERS="$OUT/vmlinux.symvers"
SYSMAP="$OUT/System.map"
CONFIG="$OUT/.config"
DTB="$STAGE/dtb-slot-a-gen2-cldo1on-spinor.dtb"
BOOT_RAMDISK="$SB/boot_a_unpacked/ramdisk"
BOOTCONFIG="$SB/vendor_boot_a_unpacked/bootconfig"
VRAM=/home/dinhcap/cubie/stockabi-bootstrap-waitdrive/vendor_ramdisk_waitdrive.cpio.lz4

BOOTIMG="$STAGE/boot_b-spinor-tool.img"
VBIMG="$STAGE/vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img"

WORK=$(mktemp -d /tmp/spinor-tool-pkg.XXXXXX)
trap 'rm -rf "$WORK"' EXIT

check_sha_prefix() {
  local path="$1"
  local want="$2"
  local got
  got=$(sha256sum "$path" | awk '{print $1}')
  if [[ "$got" != "$want"* ]]; then
    echo "ERROR: SHA-256 mismatch for $path: got $got, expected prefix $want" >&2
    exit 1
  fi
  printf 'OK  %s  %s\n' "$got" "$path"
}

echo "=== Verifying input SHA-256 prefixes ==="
check_sha_prefix "$KERNEL"       "2c814282"
check_sha_prefix "$DTB"          "ae80dad8"
check_sha_prefix "$REF_VB"       "e80bc59e"
check_sha_prefix "$BOOT_RAMDISK" "e3b0c442"
check_sha_prefix "$BOOTCONFIG"   "7fbd7cff"
check_sha_prefix "$VRAM"         "1ed3040b"

echo "=== Verifying additive stock-ABI symbol compatibility ==="
python3 - "$REF_SYMVERS" "$SYMVERS" <<'PY'
import sys

def load(path):
    d = {}
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            parts = line.rstrip('\n').split('\t')
            if len(parts) >= 2:
                d[parts[1]] = parts[0]
    return d

ref = load(sys.argv[1])
cur = load(sys.argv[2])
removed = sorted(set(ref) - set(cur))
changed = sorted(k for k in (set(ref) & set(cur)) if ref[k] != cur[k])
added = sorted(set(cur) - set(ref))
print(f"ABI check: ref={len(ref)} cur={len(cur)} added={len(added)} removed={len(removed)} changed_crc={len(changed)}")
if removed or changed:
    print(f"ERROR: ABI break detected! removed={removed[:10]} changed={changed[:10]}", file=sys.stderr)
    sys.exit(1)
PY

echo "=== Archiving kernel build artifacts (read-only copy) ==="
mkdir -p "$ART"
cp -f "$KERNEL"  "$ART/Image"
cp -f "$SYMVERS" "$ART/vmlinux.symvers"
cp -f "$SYSMAP"  "$ART/System.map"
cp -f "$CONFIG"  "$ART/.config"

echo "=== Building boot_b-spinor-tool.img (64 MiB) ==="
python3 "$MK" --header_version 4 --os_version 13.0.0 --os_patch_level 2023-08 \
  --kernel "$KERNEL" \
  --ramdisk "$BOOT_RAMDISK" \
  --cmdline "" -o "$WORK/boot_b-spinor-tool.raw"
cp -f "$WORK/boot_b-spinor-tool.raw" "$BOOTIMG"
python3 "$AVB" add_hash_footer --image "$BOOTIMG" \
  --partition_size 67108864 --partition_name boot \
  --salt a01770fffa9fd8912378bd580d934d9a16fed373880fea25fc901e89176eb095 \
  --algorithm NONE \
  --prop "com.android.build.boot.os_version:13" \
  --prop "com.android.build.boot.fingerprint:Radxa/a527_radxa_a5_arm64/a527-radxa-a5:13/TQ2A.230405.003.B2/yw01241625:userdebug/test-keys" \
  --prop "com.android.build.boot.security_patch:2023-08-05" >/dev/null

echo "=== Building vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img (32 MiB) ==="
VENDOR_CMDLINE='printk.devkmsg=on androidboot.verifiedbootstate=orange pcie_aspm=off nvme_core.default_ps_max_latency_us=0 nvme.max_host_mem_size_mb=0 selinux=1 androidboot.selinux=permissive firmware_class.path=/vendor/etc/firmware bootconfig buildvariant=userdebug'
VENDOR_FP='Radxa/a527_radxa_a5_arm64/a527-radxa-a5:13/TQ2A.230405.003.B2/yw01241625:userdebug/test-keys'
python3 "$MK" --header_version 4 --pagesize 2048 --base 0 \
  --kernel_offset 0x40080000 --ramdisk_offset 0x43400000 --tags_offset 0x40000100 \
  --dtb_offset 0x43300000 --vendor_cmdline "$VENDOR_CMDLINE" --board arm64 \
  --dtb "$DTB" --vendor_bootconfig "$BOOTCONFIG" \
  --ramdisk_type 1 --ramdisk_name '' \
  --vendor_ramdisk_fragment "$VRAM" \
  --vendor_boot "$WORK/vendor_boot_b-gen2-cldo1on-waitdrive-spinor.raw"
cp -f "$WORK/vendor_boot_b-gen2-cldo1on-waitdrive-spinor.raw" "$VBIMG"
python3 "$AVB" add_hash_footer --image "$VBIMG" \
  --partition_size 33554432 --partition_name vendor_boot \
  --salt 0f2e092ce2e0d2214275b24975e8659fadf6be887003245d4091e3bb0b0dc7ec \
  --algorithm NONE \
  --prop "com.android.build.vendor_boot.fingerprint:$VENDOR_FP" >/dev/null

echo "=== Writing images.sha256 ==="
sha256sum \
  "$BOOTIMG" \
  "$VBIMG" \
  "$ART/Image" \
  "$ART/vmlinux.symvers" \
  "$ART/System.map" \
  "$ART/.config" \
  "$DTB" | tee "$ART/images.sha256"

echo "=== Verifying unpacked outputs ==="
mkdir -p "$WORK/ub" "$WORK/uv_ref" "$WORK/uv_new"
python3 "$UNPACK" --boot_img "$BOOTIMG" --out "$WORK/ub" > "$WORK/ub.info"
python3 "$UNPACK" --boot_img "$REF_VB"  --out "$WORK/uv_ref" > "$WORK/uv_ref.info"
python3 "$UNPACK" --boot_img "$VBIMG"   --out "$WORK/uv_new" > "$WORK/uv_new.info"

echo "--- boot_b-spinor-tool.img unpack summary ---"
cat "$WORK/ub.info"
check_sha_prefix "$WORK/ub/kernel" "2c814282"
cmp -s "$BOOT_RAMDISK" "$WORK/ub/ramdisk" && echo "OK  boot ramdisk matches stock boot_a_unpacked/ramdisk"

echo "--- vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img unpack summary ---"
cat "$WORK/uv_new.info"
check_sha_prefix "$WORK/uv_new/dtb" "ae80dad8"
cmp -s "$WORK/uv_ref/bootconfig" "$WORK/uv_new/bootconfig" && echo "OK  bootconfig matches waitdrive reference verbatim"
cmp -s "$WORK/uv_ref/vendor_ramdisk00" "$WORK/uv_new/vendor_ramdisk00" && echo "OK  vendor_ramdisk00 matches waitdrive reference verbatim"

REF_CMD=$(grep '^vendor command line args: ' "$WORK/uv_ref.info")
NEW_CMD=$(grep '^vendor command line args: ' "$WORK/uv_new.info")
if [[ "$REF_CMD" != "$NEW_CMD" ]]; then
  echo "ERROR: cmdline mismatch!" >&2
  echo "REF: $REF_CMD" >&2
  echo "NEW: $NEW_CMD" >&2
  exit 1
fi
if [[ "$NEW_CMD" == *"nvme.diag_"* ]]; then
  echo "ERROR: unexpected nvme.diag_ flag in cmdline: $NEW_CMD" >&2
  exit 1
fi
echo "OK  cmdline matches waitdrive reference verbatim (no nvme.diag_* flags)"

echo "--- fdtget SPI NOR node verification ---"
SPI_PATH="/soc@3000000/spi@4025000"
SPI_STATUS=$(fdtget "$WORK/uv_new/dtb" "$SPI_PATH" status)
SPI_PINCTRL=$(fdtget "$WORK/uv_new/dtb" "$SPI_PATH" pinctrl-names)
FLASH_COMPAT=$(fdtget "$WORK/uv_new/dtb" "$SPI_PATH/flash@0" compatible)
FLASH_REG=$(fdtget "$WORK/uv_new/dtb" "$SPI_PATH/flash@0" reg)
FLASH_FREQ=$(fdtget "$WORK/uv_new/dtb" "$SPI_PATH/flash@0" spi-max-frequency)
echo "SPI node path: $SPI_PATH"
echo "status: $SPI_STATUS"
echo "pinctrl-names: $SPI_PINCTRL"
echo "flash@0 compatible: $FLASH_COMPAT"
echo "flash@0 reg: $FLASH_REG"
echo "flash@0 spi-max-frequency: $FLASH_FREQ"
[[ "$SPI_STATUS" == "okay" ]] || { echo "ERROR: unexpected SPI status: $SPI_STATUS" >&2; exit 1; }
[[ "$FLASH_COMPAT" == *"jedec,spi-nor"* ]] || { echo "ERROR: unexpected flash compatible: $FLASH_COMPAT" >&2; exit 1; }

echo "--- AVB footer checks ---"
python3 "$AVB" info_image --image "$BOOTIMG"
echo "---"
python3 "$AVB" info_image --image "$VBIMG"

echo "=== File sizes ==="
ls -l "$BOOTIMG" "$VBIMG" "$ART/Image" "$ART/vmlinux.symvers" "$ART/System.map" "$ART/.config" "$ART/images.sha256"
