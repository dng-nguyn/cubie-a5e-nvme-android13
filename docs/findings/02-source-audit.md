# Source Audit — Verified Facts and Design Implications

Date: 2026-12-18
Scope: host-side source audit; no board interaction (192.168.1.209 unreachable at time of audit).

Repositories inspected:
- `research/src/aw-u-boot-2018` @ `bb3a8452e9af4e49c6acb1a8a3c04220acf85e05` (Android 13 vendor U-Boot)
- `research/src/radxa-u-boot` @ `4c7078c` (`cubie-aiot-v1.4.6`)
- `research/src/orangepi-u-boot` @ `cf5885b` ("Support nvme ssd boot")
- `research/src/aw-saturn` @ `413fccf` (`device/softwinner/saturn`)
- `research/src/aw-common` @ `479da81` (`device/softwinner/common`)
- `research/src/aw-device-config-a527` @ `7f845e6` (`radxa_a5e` config)
- `research/src/radxa-allwinner-device` @ `acf01fa` (`device-a527-v1.5.0`)
- `research/src/aw-system-core`, `aosp-system-core`, `aosp-avb`

## 1. Allwinner U-Boot storage architecture (confirmed)

### 1.1 Storage type and NOR dispatch
- `include/spare_head.h`: `SUNXI_BOOT_STORAGE` enum is:
  - `STORAGE_NAND = 0`
  - `STORAGE_SD = 1`
  - `STORAGE_EMMC = 2`
  - `STORAGE_NOR = 3`
  - `STORAGE_EMMC3 = 4`
  - `STORAGE_SPI_NAND = 5`
  - `STORAGE_SD1 = 6`
  - `STORAGE_EMMC0 = 7`
  - `STORAGE_UFS = 8`
- `drivers/sunxi_flash/sunxi_flash.c` `sunxi_flash_boot_init()` (around lines 272-370):
  - `STORAGE_NOR` currently binds `current_flash = &sunxi_spinor_desc` and calls `sunxi_spinor_desc.init(workmode, 0)`.
  - `sprite_flash` is then set to `current_flash`.
- `drivers/sunxi_flash/sunxi_flash.c` `sunxi_flash_read/write/phyread/phywrite/size()` simply dispatch to `current_flash->*`.
- `drivers/sunxi_flash/spinor/spinor.c`:
  - `sunxi_flash_spinor_read()` applies `sunxi_flashmap_logical_offset(FLASHMAP_SPI_NOR, LINUX_LOGIC_OFFSET)` (not for `phyread`).
  - `sunxi_flash_spinor_size()` returns `flash->size / 512`.
  - `spinor_secure_storage_read/write()` are stubs returning `-1` (lines ~642-649).
  - `sunxi_spinor_desc` has `.secstorage_read = spinor_secure_storage_read`, `.secstorage_write = spinor_secure_storage_write`.
- `sun55iw3p1_nor_defconfig` / `sun55iw3p1_defconfig`:
  - `CONFIG_SPINOR_UBOOT_OFFSET=128`
  - `CONFIG_SPINOR_LOGICAL_OFFSET=2016`
  - `CONFIG_SUNXI_SPINOR=y`, `CONFIG_SUNXI_FLASH=y`
  - Android flags present: `CONFIG_ANDROID_BOOT_IMAGE=y`, `CONFIG_SUNXI_AVB=y`, `CONFIG_SUNXI_ANDROID_BOOT=y`, `CONFIG_ANDROID_AB=y`, `CONFIG_SUNXI_ANDROID_OVERLAY=y`, `CONFIG_SUNXI_SECURE_STORAGE=y`
  - `sun55iw3p1_nor_defconfig` has `#CONFIG_SUNXI_SECURE_BOOT=y` (disabled); `sun55iw3p1_defconfig` has `CONFIG_SUNXI_SECURE_BOOT=y`.

### 1.2 `sunxi_flash` legacy block device
- `sunxi_flash_init_blk()` (lines ~930-970) creates `sunxi_flash_blk_dev` with:
  - `if_type = IF_TYPE_SUNXI_FLASH`, `blksz = 512`, `block_read = sunxi_block_read`, `block_write = sunxi_block_write`
  - `sunxi_block_read()` calls `sunxi_flash_phyread` for SD/EMMC/EMMC0/UFS and `sunxi_flash_read` otherwise (so for `STORAGE_NOR` it calls `sunxi_flash_read`).
- `sunxi_flash_get_dev()` sets `lba = sunxi_flash_size()`.
- `sunxi_partition_get_info()` uses `blk_get_devnum_by_typename("sunxi_flash", 0)` and `part_get_info()`.

**Implication:** If `current_flash` is switched to an NVMe `sunxi_flash_desc` with 512-byte sectors, the existing `sunxi_flash` legacy block device automatically becomes an NVMe GPT block device. No changes are needed in `sunxi_partition` for the common path.

### 1.3 GPT / partition parsing
- `board/sunxi/sys_partition.c`:
  - `sunxi_partition_init()` reads sector 0 of `sunxi_flash` into a `SUNXI_MBR_SIZE` (16 KiB) buffer. It checks for Allwinner MBR magic `"softw411"`; if present, validates CRC and copies `mbr->lockflag` to `gd->lockflag`. If magic is absent (standard GPT protective MBR), it simply returns 0; `gd->lockflag` remains default 0.
  - `sunxi_partition_get_info()`:
    - `logic_offset` is set from `sunxi_flashmap_logical_offset(FLASHMAP_SDMMC, ...)` for SD/EMMC, UFS for UFS, and **0 for everything else, including `STORAGE_NOR`**.
    - It looks up partitions via `part_get_info()` (U-Boot generic GPT/MBR parser) on the `sunxi_flash` block device.
    - `info->start -= logic_offset` (0 for NOR).
  - `sunxi_partition_get_offset_byname()` returns `info.start` (0 means not found).
  - `sunxi_replace_android_ab_system()` maps partition names listed in `ab_partition_list` to `_a`/`_b` via `ab_select_slot_from_partname("misc")`; default list is `bootloader, env, boot, vendor_boot, init_boot, dtbo, vbmeta, vbmeta_system, vbmeta_vendor`.
- **Implication:** a standard GPT with protective MBR and exact partition names should parse. `gd->lockflag` stays 0 (not `SUNXI_UNLOCKED=0xA5`), so AVB treats the device as locked by default. Verify on hardware that `sunxi_android_boot()` behaves as locked/green as expected.
- **Risk:** `sunxi_partition_init()` also serves as a sanity check for Allwinner MBR; with standard GPT it does not set `lockflag`, but does not fail. Check `gd->securemode` / `lockflag` values on target.

### 1.4 Android boot image v4 / init_boot / vendor_boot
- `common/image-android.c` already contains Android 13 logic:
  - `get_init_boot_hdr_addr()` and `android_image_get_ramdisk()` load the generic ramdisk from `init_boot` when present (lines ~438-520).
  - `get_vendor_hdr_addr()` and `android_image_get_vendor_bootconfig()` / vendor ramdisk handling are present (lines ~92-120, ~523-559).
  - `android_image_get_dtbo()` / `CONFIG_SUNXI_ANDROID_OVERLAY` support exists.
- `board/sunxi/android/sunxi_android_boot.c`:
  - AVB verification uses `sunxi_partition_get_offset_byname("vbmeta")` etc. and `sunxi_flash_read()`; all reads go through the storage abstraction.
  - `gd->lockflag == SUNXI_UNLOCKED` gives orange/unlocked; otherwise locked/green flow.
  - `sunxi_avb_setup_env()` sets `androidboot.vbmeta.*` and `androidboot.veritymode` in `bootargs`.
- **Implication:** Allwinner's U-Boot already supports the Android 13 boot image layout (boot/init_boot/vendor_boot/dtbo). We do not need to add boot image v4 parsing; just make `sunxi_flash_read()` return NVMe data.

### 1.5 AVB, rollback, A/B
- `board/sunxi/android/sunxi_avb.c` reads `vbmeta`, `vbmeta_system`, `vbmeta_vendor` and boot partitions through `sunxi_flash_read`; it does **not** appear to use `sunxi_secure_storage` for rollback.
- `common/avb_verify.c`:
  - `read_rollback_index()` always returns 0 ("For now we always return 0 as the stored rollback index", lines ~607-617).
  - `write_rollback_index()` is a no-op (lines ~625+).
  - **Implication:** AVB rollback protection is effectively absent/stubbed in this U-Boot; moving to NVMe does not add a new rollback-storage dependency. `sunxi_avb` still verifies signatures/hashes.
- `common/android_ab.c`:
  - `ab_select_slot()` reads `misc` via `sunxi_flash`/`blk` and optionally uses `sunxi_secure_storage_write_or_read("set-active-boot-slot", ...)` under `CONFIG_SUNXI_SECURE_STORAGE`.
  - The secure-storage call is checked with `if ((ret >= 0) && ...)`; if secure storage fails (SPI NOR stubs return -1), it falls back to `misc`.
  - **Implication:** `CONFIG_SUNXI_SECURE_STORAGE=y` on NOR is not fatal for A/B; slot selection should still use `misc` on NVMe. Verify `ab_select_slot_from_partname("misc")` on hardware.
- `sunxi_android_boot.c`/`sunxi_avb.c` do not call `board_quiesce_devices()`; `board_quiesce_devices()` is weak in `common/bootm.c` and only called by RTOS/Melis paths. **PCIe handoff quiesce must be added explicitly to the Android boot path** (or via a board hook called before kernel jump).

## 2. PCIe / NVMe driver delta

### 2.1 What `aw-u-boot-2018` already has
- Generic `drivers/nvme/` (U-Boot 2018.07 DM NVMe: `nvme-uclass.c`, `nvme.c`, `nvme_show.c`).
- Generic PCI and `drivers/phy/allwinner/sunxi-cadence-combophy.c` (Cadence combo PHY, not the Innosilicon one needed for A527 PCIe per Radxa config).
- **Missing** relative to `radxa-u-boot`:
  - `drivers/pci/pcie_sunxi_rc.c` (13,164 bytes)
  - `drivers/pci/pcie-sunxi-plat.c` (10,914 bytes)
  - `drivers/pci/pcie-sunxi.h` (17,180 bytes)
  - `drivers/phy/allwinner/sunxi-inno-combophy.c` (18,233 bytes)
  - Kconfig/Makefile entries: `CONFIG_PCIE_ALLWINNER_RC`, `CONFIG_AW_INNO_COMBOPHY`.
  - Defconfig options in `radxa-cubie-a5e_defconfig`: `CONFIG_PCIE_ALLWINNER_RC=y`, `CONFIG_AW_INNO_COMBOPHY=y`, `CONFIG_NVME=y`, `CONFIG_PCI=y`, `CONFIG_DM_PCI=y`, `CONFIG_CMD_PCI=y`, `CONFIG_PCIE_PERST_GPIO="PH11"`, `CONFIG_PCIE_WAKE_GPIO="PH12"`, `CONFIG_PCIE_POWER_GPIO="PL11"`.
- `radxa-u-boot` `pcie_sunxi_rc.c` includes `../../board/sunxi/cubie_board.h` and uses `radxa_get_hw_info()` only under `CONFIG_RADXA_UNIFIED_IMAGE`; otherwise it uses the three `CONFIG_PCIE_*_GPIO` strings. Porting to Android U-Boot can compile without `CONFIG_RADXA_UNIFIED_IMAGE` and rely on the config strings; either stub/remove the `cubie_board.h` include or port the header.
- Power/reset sequence in `sunxi_pcie_host_init()`:
  - `sunxi_pcie_plat_ltssm_disable(pci)`
  - configure reset/wake/power GPIOs
  - power low, 100 ms, power high, reset low, 100 ms, reset high
  - 100 ms, setup RC, establish link, speed change.
  - `sunxi_pcie_exit()` calls `sunxi_pcie_plat_hw_deinit()` which exits PHY, powers off 3.3V/1.8V, and disables clocks.
- **Handoff risk:** current Radxa code leaves the link up and does not call `sunxi_pcie_exit()` before Linux. The known Allwinner `pcie-sunxi-rc` "pcie is already link up / Speed change timeout" handoff issue is consistent with this. A safe quiesce should disable LTSSM and assert PERST# while keeping 3.3V rail on, then let Linux retrain.

### 2.2 `pcie_sunxi_rc.c` compatibility for A527
- Uses `dev_read_u32_default(dev, "max-link-speed", 1)`, `dev_read_string(dev, "pcie1v8_supply")`/`pcie3v3_supply`, `generic_phy_get_by_name(dev, "pcie-phy", ...)`.
- Requires DTS `&pcie` node with `pcie-phy`, `max-link-speed`, `pcie3v3-supply`, `reset-gpios`, `wake-gpios` and `&combophy` with `phy_use_sel = <0>`.
- Existing `aw-device-config-a527/configs/radxa_a5e/linux-5.15/board.dts` (kernel DTS) has these nodes:
  - `&combophy { phy_use_sel = <0>; clk-freq-100M; }`
  - `&pcie { reset-gpios = <&pio PH 11 GPIO_ACTIVE_HIGH>; wake-gpios = <&pio PH 12 GPIO_ACTIVE_HIGH>; pcie3v3-supply = <&reg_3v3_pcie>; clk-freq-100M; }`
  - `reg_3v3_pcie` on `PL11` with `GPIO_ACTIVE_HIGH`.
  - **But `uboot-board.dts` (U-Boot DTS) currently has no PCIe/combophy/regulator nodes**; those must be added for U-Boot.
- Note: kernel `board.dts` has no `max-link-speed` visible in grep; Radxa U-Boot defconfig doesn't set it either (driver default 1 = Gen1?). The document says Gen2; verify DTS/`max-link-speed` and actual link speed. The A527 PCIe RC may train Gen2; `pcie_sunxi_host_speed_change` uses `pci->link_gen`.

## 3. Build test (host-side)

- Installed WSL Debian build dependencies (gcc, cross compilers, make, bison, flex, dtc, sgdisk, simg2img, etc.).
- `aw-u-boot-2018` config succeeds in WSL:
  - `make ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- sun55iw3p1_defconfig`
- Full build with GCC 14 initially failed only because of `-Werror` warnings (`-Wattributes`, etc.); with `KCFLAGS=-Wno-error` it compiles all objects and links until:
  - `undefined reference to sunxi_challenge`
  - `board/sunxi/sunxi_challenge.c` is generated empty because the `xxd` source blob (e.g., `sunxi_challenge.bin`) is absent from the source-only clone. This is expected for a partial BSP tree; the real build environment supplies the challenge blob or build scripts.
- Conclusion: the source tree is buildable; our patches should be validated in the real BSP build environment or with a stub for `sunxi_challenge` in local experiments.

## 4. Android device config findings (repo state; live build may differ)

### 4.1 Product / fstab
- `aw-saturn/a527_radxa_a5e_arm64.mk`:
  - `PRODUCT_PLATFORM_PATH` = `device/softwinner/saturn`
  - `PRODUCT_DEVICE` = `a527-radxa-a5e`
  - includes `device-common.mk`.
- `aw-saturn/a527-radxa-a5e/device-common.mk`:
  - `CONFIG_AW_FSTAB_TEMPLATE := $(PRODUCT_PLATFORM_PATH)/for_Reserve0/fstab.sun55iw3p1`
  - `BOARD_HAS_SECURE_OS := false`
  - `BOARD_HAS_FILE_ENCRYPT := true`
- `aw-saturn/for_Reserve0/fstab.sun55iw3p1` (the template actually selected):
  - `/data` is **ext4** with `noatime,nosuid,nodev,barrier=1,data=ordered,...` — **no `fileencryption=`, no `inlinecrypt`, no `keydirectory=`**.
  - `/metadata`, `/treadahead`, `/media_data`, `/boot`, `/misc`, `/super`, `/frp`, `/Reserve0` entries.
  - voldmanaged entries: `4020000.sdmmc/mmc_host/mmc*` (`extsd`) and `usb*`; **no `voldmanaged=pcie` entry**.
- `aw-saturn/common/storage/fstab.template` (not selected by this product, but likely for other variants):
  - `/data` f2fs with `inlinecrypt`, `fileencryption=aes-256-xts:aes-256-cts`, `keydirectory=/metadata/vold/metadata_encryption`; no `metadata_encryption=` flag.
  - same voldmanaged extsd/usb entries; no pcie.
- `aw-common/fstab/gen.sh`:
  - If `BOARD_HAS_SECURE_OS != true`, strips `,avb=.*$` from generated fstab.
  - If `BOARD_HAS_FILE_ENCRYPT != true`, strips `,fileencryption=.*$`.
- **Important discrepancy:** the user-reported live build (`a527_radxa_a5`, `eng.yw.20250124`, FBE enabled, AVB enabled, `voldmanaged=pcie` present, OP-TEE running) does **not** match the current `radxa_a5e` repo config, which disables secure OS, uses an fstab template without FBE, and has no PCIe voldmanaged entry. This confirms the live firmware is an earlier/different build; **Phase 0 must dump the live fstab, cmdline, DT, and modules and base patches on that, not blindly on the repo's radxa_a5e config**.

### 4.2 PCIe/PHY module timing
- `aw-saturn/common/system/init.secondmodules.rc`:
  - `on init`: `insmod /vendor/lib/modules/sunxi-inno-combophy.ko` and `insmod /vendor/lib/modules/pcie_sunxi_host.ko`.
  - This is **second-stage init**, after first-stage mount. On a no-SD design where `super`/`vbmeta`/`metadata` are on NVMe, PCIe/NVMe must be available **before first-stage mount**.
  - Therefore `sunxi-inno-combophy` and `pcie_sunxi_host` must be built-in (`=y`) or moved into the first-stage vendor ramdisk and loaded early. Simply relying on `init.secondmodules.rc` is too late.
- `aw-device-config-a527/configs/radxa_a5e/linux-5.15/bsp_defconfig` (349-line fragment):
  - `CONFIG_AW_INNO_COMBOPHY=y`, `CONFIG_PHY_SUNXI_PLAT=y`, `CONFIG_PCI=y`, `CONFIG_DM_VERITY=y`, `CONFIG_TEE=y`, `CONFIG_OPTEE=y`.
  - No `CONFIG_NVME_CORE`, `CONFIG_BLK_DEV_NVME`, `CONFIG_PCIE_DW*`, `CONFIG_AW_PCIE_RC`, `CONFIG_BLK_INLINE_ENCRYPTION*` lines found in this fragment. The live kernel reportedly has `CONFIG_NVME_CORE=y`/`CONFIG_BLK_DEV_NVME=y`; this fragment may be merged with a base defconfig or the live build differs. Verify full `/proc/config.gz` on target.

### 4.3 Partitions
- `aw-saturn/a527-radxa-a5e/system/sys_partition.fex` defines 28 named entries (27 plus `UDISK`):
  `bootloader_a`, `bootloader_b`, `env_a`, `env_b`, `boot_a`, `boot_b`, `vendor_boot_a`, `vendor_boot_b`, `init_boot_a`, `init_boot_b`, `super`, `misc`, `vbmeta_a`, `vbmeta_b`, `vbmeta_system_a`, `vbmeta_system_b`, `vbmeta_vendor_a`, `vbmeta_vendor_b`, `frp`, `empty`, `metadata`, `treadahead`, `private`, `dtbo_a`, `dtbo_b`, `media_data`, `Reserve0`, `UDISK`.
- `super` size 3.5G; `UDISK` last with no fixed size (expand to disk).
- `aw-device-config-a527/configs/radxa_a5e/linux-5.15/sys_partition.fex` is the Linux layout (boot-resource/env/boot/rootfs/riscv0/dsp0), not the Android layout.

### 4.4 SELinux / ueventd
- `aw-common/sepolicy/vendor/file_contexts` already labels generic `/dev/block/by-name/*` symlinks (not per-platform path):
  - `userdata`, `UDISK`, `Reserve0`, `misc`, `private`, `boot(_.)?`, `init_boot(_.)?`, `vendor_boot(_.)?`, `dtbo(_.)?`, `super(_.)?`, `metadata(_.)?`, `vbmeta.*(_.)?`, etc.
  - `/dev/block/nvme*` is not explicitly listed; `/dev/block/sda` is labeled `root_block_device`. Need add `/dev/block/nvme0n1` and `/dev/block/nvme0n1p[0-9]+` labels (e.g., `block_device` or `root_block_device` consistent with policy).
  - Because fstab uses `/dev/block/by-name/*`, the existing by-name labels apply once `boot_devices` resolves to NVMe. But `ueventd`/`init` may need explicit `/dev/block/nvme*` labels/permissions.
- `aw-saturn/common/system/ueventd.sun55iw3p1.rc` sets permissions only for `/dev/block/by-name/misc` and `/dev/block/by-name/frp`; no per-platform sdmmc path rules. Mirroring to `4800000.pcie` may not be necessary for by-name symlinks, but `/dev/block/nvme*` nodes need correct ownership/SELinux.
- `aw-saturn/common/secure/config.mk`:
  - `BOARD_HAS_SECURE_OS ?= true`; when true, adds `libteec`, `tee_supplicant`, KeyMint/Keymaster TAs, Gatekeeper TA, `android.hardware.security.keymint@2.0-service-aw`, `android.hardware.gatekeeper@1.0-service-aw`.
  - When false, `SECURE_OS_OPTEE := no` and no OP-TEE packages. Current radxa_a5e sets false; live device reportedly has OP-TEE services running -> live build likely has secure OS enabled.

## 5. OP-TEE storage research (preliminary)

- Allwinner Tina docs ("安全存储" / Secure Storage):
  - OP-TEE Secure Storage has two backends: **REE FS** (encrypted files under `/data/tee`) and **RPMB** (eMMC RPMB partition).
  - Docs state RPMB requires eMMC and a special optee.bin; REE FS is supported on a subset of platforms (older list does not include A527).
  - U-Boot can load `keybox` keys (including `rpmb_key`) into OP-TEE; keybox is stored in a reserved flash region, not ordinary filesystem.
- The Android 13 TAs in `aw-common/optee_ta` (Keymaster/KeyMint, Gatekeeper) contain strings such as `secure storage corrupt`, `tee write err`, `gatekeeper_password_storage_object`, and hardware attestation key names (`rsa_key`, `ec_key`, certs). They use OP-TEE TEE storage APIs.
- The running board uses microSD (no eMMC). If OP-TEE uses RPMB, it would need SD RPMB or a special binary; more likely it uses REE FS `/data/tee` on the Android data partition. If so, moving `/data` to NVMe keeps keys persistent and SD-free is viable.
- The Allwinner U-Boot "secure storage" (`sprite_secstorage.c`, raw sector 12288 on eMMC in A523-root) is a **different** mechanism from OP-TEE secure storage; it stores U-Boot items like `fastboot_status_flag`, `device_unlock`, HDCP/Widevine keys. Do not conflate them.
- **P0 verification on live board (when reachable):**
  - `getprop | grep -iE 'crypto|tee|optee|keymaster|gatekeeper|verifiedboot'`
  - `dmesg | grep -iE 'optee|tee|rpmb|secure|keymaster|gatekeeper'`
  - `ls -la /data/tee /metadata/vold /metadata/vold/metadata_encryption 2>&1`
  - `ps -A | grep -iE 'tee|optee|keymaster|gatekeeper'`
  - `cat /vendor/etc/fstab.sun55iw3p1`
  - `cat /proc/cmdline`
  - `ls -l /dev/block/by-name /dev/block/nvme*`
  - `lsmod | grep -iE 'pcie|combphy|nvme'`
  - `mount | grep -E 'data|metadata'`
  - If root: `cat /proc/config.gz | gunzip | grep -E 'BLK_INLINE|FS_ENCRYPTION|NVME|PCIE|AW_PCIE|INNO|OPTEE'`
- **Tentative conclusion:** SD-free likely works with OP-TEE REE FS on `/data`; RPMB dependency is the main blocker to rule out. This must be confirmed before flashing. If RPMB is in use, Option A needs an OP-TEE storage change (e.g., REE FS config or NVMe RPMB support in OP-TEE), which is significantly more work.

## 6. Immediate engineering decisions

1. **Proceed with Option A as the target**: patched vendor U-Boot 2018.07 in SPI NOR + NVMe GPT. U-Boot source evidence supports this: boot image v4/init_boot/vendor_boot already handled, AVB reads via `sunxi_flash`, standard GPT accepted, secure storage failures non-fatal.
2. **First code work (host-side, no hardware):**
   - Port `pcie_sunxi_rc.c`, `pcie-sunxi-plat.c`, `pcie-sunxi.h`, `sunxi-inno-combophy.c`, Kconfig/Makefile entries into `aw-u-boot-2018`.
   - Add `drivers/sunxi_flash/nvme_blk.c` and hook `STORAGE_NOR` in `sunxi_flash_boot_init()`.
   - Create `sun55iw3p1_android_nor_nvme_defconfig` and DTS additions.
   - Add `board_quiesce_devices()`/PCIe quiesce for kernel handoff.
3. **Do not flash anything** until:
   - live board is reachable and read-only baseline captured;
   - OP-TEE storage backend confirmed (no RPMB/eMMC dependency);
   - SPI NOR backup verified;
   - FEL/SD recovery verified;
   - boot_package_nor size measured against 16 MiB layout.
4. **Do not trust current repo's `radxa_a5e` fstab/secure-OS settings as the live baseline**; they differ from the reported running firmware. Use live dumps to decide patches, then align repo configs.
