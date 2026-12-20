# Option A v2 - SPI NOR U-Boot -> NVMe Android (software KeyMint baseline)

Date: 2026-12-18
Supersedes: `patches/android/option-a/` (v1 used `inlinecrypt`, `reservedsize=128M`
in a different combination, and did not include the AVB generator fix).

This set is based on the **live 2025-01-24 build** read over UART (`COM7`) and
ADB (`192.168.1.209:5555`, root), not only on the repo defaults.  The live
device runs with:

- `ro.boot.secure_os_exist=0` and `AW_keymint_2 : no optee, use software keymint`
- `ro.crypto.state=encrypted`, `ro.crypto.type=file`,
  `ro.crypto.metadata.enabled=true`
- FBE + metadata encryption working with the software KeyMint/Gatekeeper pair
- AVB flags still present in the live fstab (`avb=vbmeta,avb_keys=/avb`)
- no NVMe namespace (`/dev/nvme0n1` absent) because the M.2 slot is empty;
  the PCIe root port `0000:00:00.0` is enumerated under
  `soc@3000000/4800000.pcie`

Therefore the first implementation targets **software KeyMint/Gatekeeper and
preserves FBE/AVB**.  It does **not** require OP-TEE.  Hardware-backed keys are a
later milestone.

## Inventory and target repositories

| Patch / file | Repository (clone root) | Purpose |
| --- | --- | --- |
| `fstab-avb-gen.patch` | `research/src/aw-common` | Pass `BOARD_AVB_ENABLE` to `gen.sh`; make AVB retention depend on AVB, not OP-TEE; keep FBE independent; remove the silent `wildcard` guard; fix non-AB `sed /userdata/` duplicate insertion. |
| `sepolicy-file_contexts.patch` | `research/src/aw-common` | Defensive `/dev/block/nvme[0-9]+n[0-9]+(p[0-9]+)?` labels. |
| `BoardConfig.mk.patch` | `research/src/aw-saturn` | Single source of `androidboot.boot_devices=soc@3000000/4800000.pcie`. |
| `device-common.mk.patch` | `research/src/aw-saturn` | Select the device-specific Option A fstab. |
| `env-cfg-setargs-nor.patch` | `research/src/aw-saturn` | Android `setargs_nor` matching `setargs_nand`/`setargs_mmc` (slots, `force_normal_boot`, no `boot_devices`). |
| `system-fstab.patch` | `research/src/aw-saturn` | New `a527-radxa-a5e/system/fstab.sun55iw3p1` with the live F2FS/FBE flags, `Reserve0`, no SD/boot-disk vold entry. |
| `kernel-android13_arm64_defconfig.patch` | `research/src/aw-device-config-a527` | Built-in `AW_PCIE_RC`, `AW_INNO_COMBOPHY`, `PHY_SUNXI_PLAT`, `BLK_DEV_NVME` so NVMe exists before first-stage mount. |
| `board-dts-pcie.patch` | `research/src/aw-device-config-a527` | Ports the Radxa Cubie A5E PCIe description to the Android 5.15 board DTS: GMA340 mux (PB7 active-low OE, PB6 active-high PCIe select), 1.8 V supply, `num-lanes = <1>`, `max-link-speed = <2>`, combophy reset. |
| `system/fstab.sun55iw3p1` | (reference copy) | LF copy of the new device fstab. |
| `fallback/fstab.sun55iw3p1.fbe-nometadata` | (fallback) | F2FS + per-file FBE, **no** metadata keydirectory. |
| `fallback/fstab.sun55iw3p1.ext4-nofbe` | (fallback) | ext4 /data, no FBE/inlinecrypt; bring-up only. |
| `dtbo-test/` | (test package) | `dtbo-test.img` overlay that fixes GMA340 mux, `pcie1v8`, combophy reset, and disables usbc2/xhci2/u2phy without rebuilding bImage; see `dtbo-test/README.md` for AVB and disposable-microSD steps. |
| `nvme-image/` | (verified NVMe install set) | Complete-chain slot-A NVMe payloads: `boot_a-*`, `vendor_boot_a-*-nvme.img` (adds bootconfig `androidboot.boot_devices=…pcie`), stock `init_boot_a`/`dtbo_a`, complete replacement `vbmeta_a-complete-unsigned-*` (2 chains + 3 hashtrees + 4 hashes), stock signed `vbmeta_system_a`/`vbmeta_vendor_a`, fresh `misc-fresh-slot-a.img`, and `nvme-install-manifest.json`. See `research/19-nvme-image-completeness.md`. |

## Apply / check

From the project root, with clean clones:

```sh
git -C research/src/aw-saturn apply --check -p4 \
  patches/android/option-a-v2/BoardConfig.mk.patch \
  patches/android/option-a-v2/device-common.mk.patch \
  patches/android/option-a-v2/env-cfg-setargs-nor.patch \
  patches/android/option-a-v2/system-fstab.patch

git -C research/src/aw-common apply --check -p4 \
  patches/android/option-a-v2/fstab-avb-gen.patch \
  patches/android/option-a-v2/sepolicy-file_contexts.patch

git -C research/src/aw-device-config-a527 apply --check -p4 \
  patches/android/option-a-v2/kernel-android13_arm64_defconfig.patch \
  patches/android/option-a-v2/board-dts-pcie.patch
```

All three commands returned `0` on 2026-12-18.  Each patch was also checked
individually.  Drop `--check` to apply.

Do **not** apply the old `option-a/alternative-env.cfg.patch` with this set:
that v1 file adds `androidboot.boot_devices` to `env.cfg` and would duplicate
the BoardConfig key.

## What changed, and why

### 1. AVB flags are no longer tied to OP-TEE / `BOARD_HAS_SECURE_OS`

`aw-common/fstab/gen.sh` previously did:

```sh
if [ "$BOARD_HAS_SECURE_OS" != "true" ]; then
    sed -i 's/,avb=.*$//g' $dst
    ...
fi
```

The live board proves that this is wrong: `ro.boot.secure_os_exist=0`,
software KeyMint is in use, and the live `/vendor/etc/fstab.sun55iw3p1` still
contains `avb=vbmeta,avb_keys=/avb` on both system rows.  v2 changes the
condition to `BOARD_AVB_ENABLE != true` and passes `BOARD_AVB_ENABLE` from
`aw-common/fstab/Android.mk`.  `BOARD_AVB_ENABLE := true` is already set in
`aw-saturn/BoardConfig.mk`.  File encryption is now stripped only when
`BOARD_HAS_FILE_ENCRYPT != true`, independently of both AVB and secure OS.

Also fixed:

- removed the inner `$(wildcard $(CONFIG_AW_FSTAB_TEMPLATE))` guard so a bad
  fstab path fails the build instead of silently producing no fstab;
- the non-AB `sed '/userdata/i ...'` now anchors on
  `^/dev/block/by-name/userdata`, so comments that mention "userdata" no
  longer get duplicate `/cache` and `/recovery` rows.

### 2. Android `setargs_nor`

`aw-saturn/common/system/env.cfg` keeps the existing
`setargs_nand`/`setargs_mmc` and adds:

- `nor_root=/dev/nvme0n1` (placeholder; Android init uses the fstab, not
  `root=`);
- `setargs_nor` with the same Android arguments as `setargs_nand`/`mmc`:
  `androidboot.force_normal_boot=${force_normal_boot}` and
  `androidboot.slot_suffix=${slot_suffix}`.

U-Boot changes the default `bootcmd` from `setargs_nand` to `setargs_nor` when
the boot storage is `STORAGE_NOR` (`board/sunxi/board_helper.c`).  The patched
`board/sunxi/sunxi_bootargs.c` (already in `patches/uboot/0001-...`) adds
`setargs_nor` to `check_user_data()` and recognises
`run setargs_nor boot_normal` in `update_bootargs()`, so
`androidboot.mode=normal` is appended like the NAND/MMC paths.

**`androidboot.boot_devices` is deliberately absent from `env.cfg`.**  It has
exactly one source: `BOARD_BOOTCONFIG` in
`a527-radxa-a5e/BoardConfig.mk`.

### 3. `boot_devices` exactly once

`BoardConfig.mk` adds exactly:

```make
BOARD_BOOTCONFIG += androidboot.boot_devices=soc@3000000/4800000.pcie
```

Live evidence:

- `/proc/bootconfig` has **no** `androidboot.boot_devices` key;
- the live `ro.boot.boot_devices` comes from the DT property
  `/proc/device-tree/firmware/android/boot_devices`:
  `soc@3000000/4020000.sdmmc,soc@3000000/4022000.sdmmc,soc@3000000`;
- `GetBootDevices()` prefers bootconfig over DT, so the BoardConfig value
  supersedes the SD-only DT list on the new build.

Do not also add the key to `env.cfg`: U-Boot moves `androidboot.*` cmdline keys
into vendor_boot bootconfig, and a redefined bootconfig key is rejected.  The
v2 `env-cfg-setargs-nor.patch` does not add it.

### 4. Fstab: live F2FS/FBE baseline

The new target fstab uses the live `/data` flags:

```text
f2fs noatime,nosuid,nodev,discard,reserve_root=128000,resuid=0,resgid=1065
wait,check,formattable,quota,reservedsize=128M,latemount,checkpoint=fs,
fileencryption=aes-256-xts:aes-256-cts,
keydirectory=/metadata/vold/metadata_encryption
```

- **No `inlinecrypt` initially** (live mount output has none).
- `Reserve0` is retained for the repo partition table
  (`BOARD_ROOT_EXTRA_FOLDERS += Reserve0`).
- No external-SD `voldmanaged` line for Option A.
- **No `voldmanaged=pcie`** for `4800000.pcie`: in Option A that path is the
  Android boot disk (`super`/`userdata`), not removable storage.  A second,
  data-only NVMe needs its own explicit platform path and volume name.
- USB `voldmanaged` remains.

Fallbacks:

1. Primary: F2FS + metadata-encrypted FBE (above).
2. `fallback/...fbe-nometadata`: drop only `keydirectory=`; per-file FBE stays.
3. `fallback/...ext4-nofbe`: ext4, no FBE/inlinecrypt; set
   `BOARD_HAS_FILE_ENCRYPT := false` if using it.

### 5. Kernel / PCIe / NVMe

Live `/proc/config.gz` already has `CONFIG_AW_PCIE_RC=y`,
`CONFIG_AW_INNO_COMBOPHY=y`, `CONFIG_NVME_CORE=y`, `CONFIG_BLK_DEV_NVME=y`,
`CONFIG_BLK_INLINE_ENCRYPTION=y`, `CONFIG_BLK_INLINE_ENCRYPTION_FALLBACK=y`,
`CONFIG_FS_ENCRYPTION_INLINE_CRYPT=y`, `CONFIG_DM_DEFAULT_KEY=y`,
`CONFIG_OPTEE=m`.

`CONFIG_PHY_SUNXI_PLAT` is **`=m`** on the live kernel (module
`phy_sunxi_plat` is in `lsmod`).  For Option A, PCIe/PHY must be available
before first-stage mount.  The kernel patch sets `PHY_SUNXI_PLAT=y` as well as
the other three symbols; the repo default config has all four as `=m`/absent.
Rebuild `bImage` and update `$(PRODUCT_PREBUILT_PATH)/bImage`; the Android
patch alone does not rebuild the kernel.

### 6. PCIe SSD enumeration DTS fix (PM991/PM991a-class 128 GB)

A PM991/PM991a-class 128 GB NVMe enumerates under Linux/Armbian on the same
Cubie A5E but Android still shows only the root port (`0000:00:00.0`,
2.5 GT/s x1, no endpoint, no `nvme0n1`); the drive runs hot with no apparent
ASPM, which is a symptom of the untrained link.

`board-dts-pcie.patch` ports the Radxa 5.15 Cubie A5E PCIe description into
the Android `aw-device-config-a527` board DTS:

- replace the PRO2 `reg_mac340` (PB6 and PB7 both ACTIVE_HIGH) with
  `gma340_oe` (PB7 ACTIVE_LOW) and `gma340_pcie` (PB6 ACTIVE_HIGH);
- add `tmp_pcie_1v8` and `pcie1v8-supply`;
- enable `resets = <&ccu RST_BUS_PCIE_USB3>` on `&combophy`;
- disable `usbc2`/`xhci2`/`u2phy` so they do not contend for the shared
  combo PHY/GMA340 mux in PCIe mode;
- add `num-lanes = <1>` and `max-link-speed = <2>`;
- keep `phy_use_sel = <0>`, `clk-freq-100M`, `pcie3v3-supply`, and PH11/PH12
  ACTIVE_HIGH for the 5.15 legacy RC driver.

Radxa commit `2c5b8d0` (Sep 2026) is Linux **6.6** only: it switches to
`CONFIG_PCIE_DW_SUNXI_HOST=y` and makes PERST `GPIO_ACTIVE_LOW`.  Do not apply
that polarity/driver change verbatim to this 5.15 tree without a hardware
test.

### Building a test boot image (full tree not present on this host/WSL)

No full Android/longan tree or `bImage`/`boot.img`/`vendor_boot.img` exists
on the host or WSL; only the config clones and U-Boot trees were found.  On a
machine with the full SDK (`$ANDROID_ROOT`):

```sh
export LONGAN=$ANDROID_ROOT/longan
# Required: $LONGAN/kernel/linux-5.15/Makefile, $LONGAN/build.sh,
#           $LONGAN/device/config/chips/a527, $ANDROID_ROOT/build/envsetup.sh

git -C "$ANDROID_ROOT/device/softwinner/saturn" apply -p4 \
  "$PWD"/patches/android/option-a-v2/{BoardConfig.mk,device-common.mk,env-cfg-setargs-nor,system-fstab}.patch
git -C "$ANDROID_ROOT/device/softwinner/common" apply -p4 \
  "$PWD"/patches/android/option-a-v2/{fstab-avb-gen,sepolicy-file_contexts}.patch
git -C "$LONGAN/device/config/chips/a527" apply -p4 \
  "$PWD"/patches/android/option-a-v2/{kernel-android13_arm64_defconfig,board-dts-pcie}.patch

cd "$LONGAN"
./build.sh config        # platform=android ic=a527 board=radxa_a5e
                         # kernel=linux-5.15 flash=default (SD, not nor)
./build.sh kernel        # -> longan/out/a527/radxa_a5e/android/bImage + DTB
dtc -I dtb -O dts "$LONGAN/out/a527/radxa_a5e/android/sunxi.dtb" \
  | grep -E 'gma340|mac340|pcie1v8-supply|num-lanes|max-link-speed'

cd "$ANDROID_ROOT"
source build/envsetup.sh
lunch a527_radxa_a5e_arm64-userdebug
m -j"$(nproc)" bootimage vendor_bootimage init_bootimage dtboimage
# -> out/target/product/a527-radxa-a5e/{boot,vendor_boot,init_boot,dtbo}.img

cd "$LONGAN" && ./build.sh pack   # disposable microSD image; never flash SPI/SSD for this test
```

Full details, expected paths and verification commands are in
`research/06-android-avb-bootenv.md` section 6.4.  Do not flash SPI or format
the SSD for this test.

## Generator test (reproducible)

Run with Git Bash/WSL after applying `fstab-avb-gen.patch`:

```sh
bash scripts/test_android_fstab_gen.sh /tmp/fstab-lf
```

Result on 2026-12-18 (LF tree):

```text
--- sha256 (all four must match) ---
047e08188400644255c275683333151b035a14b0a0272645332d48d87f1638b2  .../vendor/etc/fstab.sun55iw3p1
047e08188400644255c275683333151b035a14b0a0272645332d48d87f1638b2  .../first_stage_ramdisk/fstab.sun55iw3p1
047e08188400644255c275683333151b035a14b0a0272645332d48d87f1638b2  .../vendor_ramdisk/system/etc/recovery.fstab
047e08188400644255c275683333151b035a14b0a0272645332d48d87f1638b2  .../recovery/root/system/etc/recovery.fstab
--- system rows (expect 2 avb) ---
system  /system  erofs  ro  wait,first_stage_mount,logical,slotselect,avb=vbmeta,avb_keys=/avb
system  /system  ext4   ro,barrier=1  wait,first_stage_mount,logical,slotselect,avb=vbmeta,avb_keys=/avb
...
ALL FSTAB GENERATOR CHECKS PASSED
```

The test also verifies:

- `BOARD_AVB_ENABLE=false` strips both `avb=` flags;
- `PRODUCT_VIRTUAL_AB=false` strips `slotselect`, inserts exactly one
  `/cache` and one `/recovery` row, and keeps AVB;
- `/data` retains `fileencryption=` and `keydirectory=` and has no
  `inlinecrypt`;
- `Reserve0` is present;
- only the USB `voldmanaged` row is present (no `extsd`, no `pcie`).

Note: when applying patches on Windows with `core.autocrlf=true`, the new fstab
may be checked out CRLF and the copied output will be CRLF; the Android/Linux
build tree is LF.  The hash above is for the LF tree.

## Remaining issues / not yet proven

1. **PCIe SSD still not enumerated in Android 5.15.**  A
   PM991/PM991a-class 128 GB NVMe is installed and works under Linux/Armbian
   on the same board, but Android still shows only the root port
   (`0000:00:00.0`, 2.5 GT/s x1, no endpoint).  Apply
   `board-dts-pcie.patch`, rebuild the DTB, and verify `0000:01:00.0` /
   `nvme0n1` / Gen2 x1.  The drive running hot with no ASPM is a symptom, not
   the root cause.  If the DTS fix alone does not enumerate it, measure
   PB6/PB7/PERST#/rails and evaluate the 6.6 DesignWare driver + ACTIVE_LOW
   PERST path (commit `2c5b8d0`).  Only after enumeration, create the fresh
   28-partition GPT.
2. **A/B and U-Boot NVMe durability.**  `patches/uboot/0004-nvme-durability.patch`
   now implements VWC-gated NVMe Flush, `blk_dflush`, `write_end`,
   `ab_control_store()` misc flush, recovery misc flush, and bounded
   `erase_area()` zero-fill+flush.  Full-device erase remains disabled, and
   the `usb_fastboot.c` `reboot-fastboot` misc write still has no explicit
   flush.  Verify the SSD's VWC/flush behavior and A/B state across reset.
   Android-side `burnboot()` writes call `fsync()`; `package_extract_file()`
   and update_engine/boot-control writes rely on Linux block-layer flush and
   must be checked in the full recovery tree.  Separately, `releasetools.py`/
   `burnboot()` have no SPI-NOR branch, so Option A boot0/U-Boot OTA still
   needs a design/change.
3. **Recovery fstab.**  Live `/vendor/etc/recovery.fstab` does not exist, so
   only the generated recovery copy was verified host-side.  Verify the packed
   recovery ramdisk and `/vendor/etc/fstab.sun55iw3p1` on a test boot.
4. **`Reserve0` is target-only.**  The live fstab and partition list do not
   contain `Reserve0`; it is retained for the repo partition table.  Confirm
   the Option A GPT actually creates it before relying on the entry.
5. **Hardware-backed keys.**  OP-TEE probe fails (`secure_os_exist=0`); this
   patch intentionally uses software KeyMint/Gatekeeper.  Hardware-backed keys
   remain a separate milestone.
6. **AVB rollback.**  U-Boot `read_rollback_index` always returns 0 and
   `write_rollback_index` is a no-op; do not claim rollback protection.
7. **SPI/packing.**  This set does not change the SPI image layout, boot0 read
   limits, or the NVMe GPT.  Keep the existing offsets and verify the packed
   container separately.

---

## P2 update — NVMe image completeness (2026-12-19, offline)

Full evidence and tables are in `research/19-nvme-image-completeness.md`.
Read-only ADB pulls and host verification only; no device writes.

### Live super logical partitions

* `super` is 3,758,096,384 B; liblp metadata is version 10.2 with 3 identical
  slots (SHA-256 tables verified), 4 KiB logical block size and groups
  `sb_a`/`sb_b`.
* Allocated slot-A logical partitions: `system_a` 734,961,664 B, `vendor_a`
  137,695,232 B, `product_a` 165,638,144 B, `vendor_dlkm_a` 18,841,600 B,
  `system_dlkm_a` 348,160 B. Max physical extent end = 1,059,409,920 B.
* **Slot-B records exist but are empty:** `system_b`, `vendor_b`, `product_b`,
  `vendor_dlkm_b`, `system_dlkm_b` each have **0 extents / 0 bytes** in `sb_b`.
  No `dm-*_b` devices exist. A slot-B install is not possible from this super.

### vbmeta coverage — stock vs experimental slot B

* Stock `vbmeta_a` (`flags=0`; `hashtree_disabled=0`, `verification_disabled=0`;
  `SHA256_RSA2048`, vendor key SHA-1 `4728165b…c133`, rollback 0/loc 0) has:
  2 chain descriptors (`vbmeta_system` loc 1, `vbmeta_vendor` loc 2), 4 hash
  descriptors (`boot`, `dtbo`, `init_boot`, `vendor_boot`), 3 hashtree
  descriptors (`product`, `system_dlkm`, `vendor_dlkm`), 15 props.
  `vbmeta_system_a` (`system` hashtree, rollback 1,691,193,600) and
  `vbmeta_vendor_a` (`vendor` hashtree, rollback 1,691,193,600) are signed by
  the same vendor key.
* `slot-b-test/vbmeta_b-unsigned-*.img` have only 4 hashes + 8 props. They are
  missing **both chains** and **all 5 hashtrees**, and `vbmeta_system_b` /
  `vbmeta_vendor_b` / all `_b` logical data are absent. Do not use them as an
  install vbmeta.
* Also corrected: slot B boot partitions are **not all zero** on the live
  microSD. `boot_b`/`vendor_boot_b`/`init_boot_b` have zeroed first 4 MiB (no
  header) but retain partial byte-identical remnants of stock slot-A images
  (with AVB0/AVBf fragments); they are invalid and must not be copied.

### Cleanest NVMe install path (single-slot A)

1. Use the 28-partition GPT from `sys_partition.fex` (512e, PM991a 128g profile
   = 128,000,000,000 B, 1 MiB alignment, 4 MiB front gap, userdata last
   123,688,238,592 B).
2. Left untouched from stock (all verified): `super` (SHA-256 `885c2e7b…ba9d`),
   `init_boot_a`, `dtbo_a`, `vbmeta_system_a`, `vbmeta_vendor_a`.
3. New kernel: `nvme-image/boot_a-dw-host.img` (or `-legacy-phy`) +
   `nvme-image/vendor_boot_a-*-nvme.img` (stock DTB/ramdisk + bootconfig line
   `androidboot.boot_devices=soc@3000000/4800000.pcie`). The existing
   `slot-b-test` vendor_boot images reuse the stock bootconfig (no boot_devices)
   and their DT is SD-only, so they cannot mount NVMe super/userdata.
4. Replace `vbmeta_a` with `nvme-image/vbmeta_a-complete-unsigned-dw-host.img`
   (or `-legacy-phy`): built by `scripts/make_complete_vbmeta_a.py` from stock
   descriptors (2 chain + 15 prop + 3 hashtree kept) plus new matching hash
   descriptors. All roots/tree bytes/hashes verified against stock `super` and
   the new boot images. `flags=0`.
5. **Vendor signing key absent:** the complete `vbmeta_a` is Algorithm NONE
   (unsigned). Stock locked U-Boot rejects it; it is for an unlocked device or
   a patched SPI U-Boot that accepts unsigned `vbmeta_a`. Do not use the
   partial `vbmeta_b`, do not edit lock state in secure storage, and do not
   mix stock metadata with fresh userdata. With a future own-key U-Boot/Android
   trust set, the generator accepts `--algorithm SHA256_RSA2048 --key …`.
6. Fresh partitions, zero-filled by the manifest policy: `metadata`, `userdata`
   (both formattable, formatted on first boot together), `misc` (use
   `nvme-image/misc-fresh-slot-a.img`: slot A prio 15/tries 1/successful 1,
   slot B prio 0, valid CRC `0x0296fd7c`), `treadahead`, `media_data`,
   `Reserve0`, `frp`, `empty`, `private`, all `*_b`, and `bootloader_*`/`env_*`
   (SPI NOR owns the boot chain and env in Option A).
7. `boot_devices` has one source for the full NVMe install:
   `androidboot.boot_devices=soc@3000000/4800000.pcie` (bootconfig, supersedes
   DT). For a transitional mixed SD/NVMe test, list both pcie and SD paths.
   A production vendor_boot should still be rebuilt from the patched tree for
   the target fstab (no `pcie` voldmanaged, `Reserve0` entry); the `-nvme`
   vendor_boot images here reuse the stock vendor ramdisk.

### Tooling / evidence

* `scripts/verify_avb_chain.py` verifies signatures, hash footers and super
  hashtree roots/tree bytes. All passed for stock chain and the new complete
  `vbmeta_a` images.
* `scripts/image_common.py` / `scripts/mk_android_nvme_img.py` AVB parsing and
  synthetic generation were fixed to big-endian AVB layout; real dry-run now
  passes AVB footer/vbmeta/hash checks.
* Manifest: `patches/android/option-a-v2/nvme-image/nvme-install-manifest.json`
  (built by `scripts/build_nvme_manifest.py`), containing 28-partition layout,
  fresh-partition policy, profiles (`recommended-dw-host`,
  `recommended-legacy-phy`, `stock-verified-slot-a-baseline`), source hashes,
  boot_devices/AVB consistency and preflight checks.
* Large ADB pulls must be checked against device-side hashes: the first 3.5 GiB
  super pull had 12/896 4 MiB chunks corrupted in transit; repaired with
  device-side per-chunk hashes, final local SHA-256 matches device
  `885c2e7b…ba9d`.