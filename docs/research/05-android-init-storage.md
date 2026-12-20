# Android 13 init / storage audit — Cubie A5E (A527 / sun55iw3p1)

Date: 2026-12-18
Scope: host-side source audit only.  Board `192.168.1.209` was not touched.

Sources reused (no re-clone):

| Clone | Commit | Tree path |
| --- | --- | --- |
| `research/src/aw-saturn` | `413fccf` | `device/softwinner/saturn` |
| `research/src/aw-common` | `479da81` | `device/softwinner/common` |
| `research/src/aw-device-config-a527` | `7f845e6` | A527 kernel board configs |
| `research/src/aosp-system-core` | `2af20c4` | AOSP `system/core` reference |
| `research/src/aw-system-core` | `13a953f` | Allwinner `system/core` (same init/fs_mgr boot_devices logic) |
| `research/src/aosp-avb` | `3e0cd9e` | `libavb_user` / AVB reference |
| `research/src/aw-u-boot-2018` | `bb3a845` | Android 13 U-Boot |

Companion findings: `findings/02-source-audit.md`, `findings/00-session-log.md`.
Patch drafts: `patches/android/` (see `patches/android/README.md`).

> **Live-firmware caveat.** The repo product config is not the reported running firmware.
> `findings/02-source-audit.md` §4.1 records that the live board runs OP-TEE, FBE and AVB,
> and its fstab has a `voldmanaged=pcie` entry, whereas the repo `a527-radxa-a5e` config sets
> `BOARD_HAS_SECURE_OS := false`, selects a `for_Reserve0` fstab with unencrypted ext4 `/data`,
> and has no PCIe vold entry.  Capture the live fstab/cmdline/bootconfig/modules first and
> rebase the fstab/BoardConfig edits onto that baseline.  The `boot_devices`, kernel-config,
> SELinux and partition-uniqueness edits below are invariant.

---

## 1. How Android maps NVMe partitions to `/dev/block/by-name`

### 1.1 `boot_devices` parsing (AOSP `fs_mgr`)

`GetBootDevices()` is the single source of truth for which block devices get the global
`/dev/block/by-name/*` symlinks.  Priority order in `aosp-system-core/fs_mgr/fs_mgr_fstab.cpp:874-917`:

1. **Bootconfig** `androidboot.boot_devices` (or singular `boot_device`), lines 878-889:
   - removes quotes and splits on **spaces**; trims one trailing comma from each token.
   - This matches `/proc/bootconfig` list formatting (`key = "a", "b"`).
2. **Kernel cmdline** `androidboot.boot_devices`, lines 891-895:
   - splits on **commas**.
3. **DT** `android_dt_dir/boot_devices` (`/proc/device-tree/firmware/android/boot_devices`), lines 876, 891.
4. `/proc/cmdline` `androidboot.boot_device` singular, lines 897-908.
5. **Fstab fallback** `ExtraBootDevices(fstab)`, lines 462-503 and 910-917:
   - only extracts `<type>/<device>` from fstab paths of the form
     `/dev/block/<type>/<device>/by-name/<partition>`;
   - explicitly **skips** `/dev/block/by-name/...` (lines 478-481).

Consequence: the repo fstab uses only `/dev/block/by-name/*`.  If
`androidboot.boot_devices` is absent, `ExtraBootDevices()` returns an empty set and no global
by-name links are created.  `findings/02-source-audit.md` and a repo-wide search show no
`androidboot.boot_devices` in `aw-saturn`, `aw-common`, `aw-device-config-a527` or U-Boot.
Either the live `env`/bootconfig carries it outside these files, or the live fstab uses
platform paths.  Verify with `getprop ro.boot.boot_devices` and `cat /proc/bootconfig`.

Bootconfig list handling is also documented in `aw-common/recovery/Utils.cpp:153-162`:
`BOARD_BOOTCONFIG := key=value1,value2,value3` becomes `/proc/bootconfig`
`key = "value1", "value2", "value3"`.

### 1.2 Sysfs path → device string (AOSP `init`)

`DeviceHandler::GetBlockDeviceSymlinks()` (`aosp-system-core/init/devices.cpp:368-430`):

- `FindPlatformDevice(uevent.path, &device)` is tried first (line 374; implementation lines
  224-251).  It walks up from the block device's sysfs path to the nearest parent whose
  `subsystem` symlink resolves to `/sys/bus/platform`, strips `/sys`, then lines 375-384 strip
  `/devices/platform/` (or `/devices/`).
- For NVMe behind the A527 PCIe RC, the expected sysfs path is:

  ```
  /sys/devices/platform/soc@3000000/4800000.pcie/pci0000:00/0000:00:00.0/nvme/nvme0/nvme0n1/nvme0n1pN
  ```

  The nearest platform ancestor is `4800000.pcie`, so `device` becomes exactly:

  ```
  soc@3000000/4800000.pcie
  ```

  Note the AOSP `FindPciDevicePrefix()` path (`devices.cpp:60-85`, used at line 386) is **not**
  reached for NVMe because the platform lookup wins.  Therefore do **not** use
  `pci0000:00/0000:00:00.0` or `0000:00:00.0`; use the platform path.
- `is_boot_device = boot_devices_.find(device) != end` (line 406).
- For each partition uevent (`partition_name` non-empty, lines 407-418):
  - always creates `/dev/block/platform/<device>/by-name/<partition>`;
  - creates global `/dev/block/by-name/<partition>` **only if** `is_boot_device`.
- `HandleUevent()` calls `MakeDevice()` with the link list (`devices.cpp:518-550`), and
  `MakeDevice()` labels the node using `SelabelLookupFileContextBestMatch(path, links, ...)`
  (`devices.cpp:284-296`).  Thus a by-name link with a specific `file_contexts` label is enough
  to label the underlying `/dev/block/nvme0n1pN` node even without a direct NVMe rule.

`boot_devices` is loaded both in first-stage init and in second-stage ueventd:

- `init/block_dev_initializer.cpp:32-37` (`BlockDevInitializer` constructor) → first-stage mount.
- `init/ueventd.cpp:341-345` (`ueventd_main` DeviceHandler) → late/second-stage devices.

### 1.3 First-stage mount requirements

`FirstStageMount::InitDevices()` (`aosp-system-core/init/first_stage_mount.cpp:270-290`):

- adds the super partition name (`GetSuperDeviceName`, lines 293-299);
- adds dm-verity / AVB required devices (`GetDmVerityDevices`);
- calls `InitRequiredDevices()` → `BlockDevInitializer::InitDevices()` (`block_dev_initializer.cpp:106-126`),
  which regenerates uevents and then polls for **10 s** if partitions are missing.
- After that, `Realpath("/dev/block/by-name/" + super_partition_name_)` is required when logical
  partitions are present (`first_stage_mount.cpp:282-287`).  No global by-name super link →
  first-stage mount fails.
- fstab entries marked `first_stage_mount` in the repo template: `/system`, `/system_dlkm`,
  `/vendor`, `/vendor_dlkm`, `/product`, `/metadata`, `/treadahead`, `/media_data` (`/oem`),
  `/Reserve0` (`for_Reserve0/fstab.sun55iw3p1:5-14,21`).  `/data` is `latemount` (line 11).

### 1.4 AVB / boot-control dependencies

- `aosp-avb/libavb_user/avb_ops_user.cpp:56-71` opens `/dev/block/by-name/<partition>` first.
  If that fails, lines 92-114 fall back to the `/misc` fstab entry and derive sibling paths
  from its directory.  Both paths require the global by-name namespace (or platform-path
  fstab entries with matching siblings).
- `init/README.ueventd.md:31-36` documents that `/dev/block/by-name/<PARTNAME>` is created only
  "if the device is a boot device".
- `aw-common/recovery/Utils.cpp:153-162` special-cases `androidboot.boot_devices` when parsing
  recovery bootconfig; recovery raw OTA updates (`aw-common/releasetools.py:25-49`) write to
  `/dev/block/by-name/bootloader`, `env`, `vbmeta*`, `dtbo`, so recovery also needs the right
  `boot_devices` set.

**Conclusion:** adding `androidboot.boot_devices` is mandatory for any design whose fstab uses
`/dev/block/by-name/*`, including both Option A and Option B.

---

## 2. Kernel / PCIe / NVMe readiness before first-stage mount

### 2.1 Current kernel config

The product selects `LICHEE_KERN_DEFCONF := android13_arm64_defconfig` and Linux 5.15
(`aw-saturn/a527-radxa-a5e/system/bsp-config.mk:1-2`).  In the cloned default config
`aw-device-config-a527/configs/default/linux-5.15/android13_arm64_defconfig`:

- lines 60-65: `CONFIG_AW_PCIE_RC=m`, `CONFIG_AW_INNO_COMBOPHY=m`, `CONFIG_PHY_SUNXI_PLAT=m`
  → all modules, not built-in;
- lines 419-426: `CONFIG_PCIEPORTBUS=y`, `CONFIG_PCIEAER=y`, `CONFIG_PCIE_DW_PLAT_EP=y`,
  no `CONFIG_BLK_DEV_NVME` line anywhere;
- lines 239-240: `CONFIG_BLK_INLINE_ENCRYPTION=y`, `CONFIG_BLK_INLINE_ENCRYPTION_FALLBACK=y`;
- lines 458-459: `CONFIG_DM_CRYPT=y`, `CONFIG_DM_DEFAULT_KEY=y`;
- lines 705-710: `CONFIG_F2FS_FS=y`, `CONFIG_FS_ENCRYPTION=y`, `CONFIG_FS_ENCRYPTION_INLINE_CRYPT=y`.

The board fragment `aw-device-config-a527/configs/radxa_a5e/linux-5.15/bsp_defconfig` is only
349 lines and has `CONFIG_AW_INNO_COMBOPHY=y`, `CONFIG_PHY_SUNXI_PLAT=y`, `CONFIG_PCI=y`,
`CONFIG_DM_VERITY=y`, `CONFIG_TEE=y`, `CONFIG_OPTEE=y`, but **no** `CONFIG_AW_PCIE_RC`,
`CONFIG_BLK_DEV_NVME`, `CONFIG_NVME_CORE`, or `CONFIG_BLK_INLINE_ENCRYPTION*`.  The live kernel
is reported to have `NVME_CORE=y`/`BLK_DEV_NVME=y`; verify `/proc/config.gz` before relying on it.

For reference, the Radxa Linux 5.15 config has both built-in:
`radxa-allwinner-device/configs/cubie_a5e/linux-5.15/cubie_a5e_defconfig:64` `CONFIG_AW_PCIE_RC=y`
and `:360` `CONFIG_BLK_DEV_NVME=y`.

### 2.2 Module timing is too late for Option A

`aw-saturn/common/system/init.secondmodules.rc:52-55` loads:

```
on init
    insmod /vendor/lib/modules/sunxi-inno-combophy.ko
    insmod /vendor/lib/modules/pcie_sunxi_host.ko
```

`on init` is **second-stage init**, after first-stage mount.  `vendor_ramdisk.modules` is the
list of boot-required modules copied to vendor ramdisk (`aw-saturn/README.md:25`), and neither
PCIe module is in it.  `aw-saturn/BoardConfig.mk:143-149` builds
`BOARD_VENDOR_RAMDISK_KERNEL_MODULES` from `CONFIG_AW_VENDOR_RAMDISK_CFG_FILES` only.

- **Option A (system/super/metadata on NVMe):** if `AW_PCIE_RC` stays `=m`, the NVMe disk does
  not exist during first-stage mount.  The 10 s poll in `BlockDevInitializer::InitDevices()`
  will time out.  PCIe PHY/RC must be built-in (`=y`) or placed in vendor ramdisk and loaded
  before first stage.  The patch sets all three to `=y`.
- **Option B1 (only `/data` on NVMe, system on SD):** first stage mounts SD and does not need
  NVMe.  PCIe modules loaded in second-stage `on init` run before `on late-fs`
  (`init.sun55iw3p1.rc:12,51-53`), so `/data` (latemount) can appear in time.  However,
  **recovery** has a different init (`init.recovery.sun55iw3p1.rc:1-20`) that does not load
  these modules, so recovery/OTA/factory-reset cannot see NVMe unless they are built-in or
  explicitly added to recovery.  Building them in (`=y`) is still the recommended choice.
- **Option B2 (super + data on NVMe, boot slots on SD):** first-stage and recovery both need
  NVMe; same requirement as Option A.

### 2.3 DTS audit (`board.dts` / `uboot-board.dts`)

- Kernel DTS `aw-device-config-a527/configs/radxa_a5e/linux-5.15/board.dts:1014-1027`
  enables the combo PHY and PCIe:
  - `&combophy { phy_use_sel = <0>; clk-freq-100M; status = "okay"; }` (PCIE, not USB3);
  - `&pcie { reset-gpios = <&pio PH 11 ...>; wake-gpios = <&pio PH 12 ...>;
    pcie3v3-supply = <&reg_3v3_pcie>; clk-freq-100M; status = "okay"; }`.
  The `4800000.pcie` unit address and `soc@3000000` parent come from the A527 SoC dtsi, which
  is not in the clones.  Confirm the live path under `/sys/devices/platform/` before fixing
  `boot_devices`.
- The same repo's U-Boot DTS `configs/radxa_a5e/uboot-board.dts` has an **uncommitted**
  working-tree addition at lines 1244-1251 (`&pcie { status = "okay"; }`,
  `&combophy { status = "okay"; }`); the committed file at `7f845e6` does not have these nodes.
  Treat this as user/subagent work and do not overwrite it.  U-Boot PCIe/PHY nodes and
  `max-link-speed` must match the kernel/RC driver (see `findings/02-source-audit.md` §2.2);
  a mismatch can cause the handoff/link-training failure that makes NVMe disappear at boot.
- `board.dts` does not itself set a `boot_devices` DT property; Android `GetBootDevices()`
  uses bootconfig/cmdline unless the live bootloader injects
  `/proc/device-tree/firmware/android/boot_devices`.  Check that path on the live board.

### 2.4 Build note

`aw-saturn/a527-radxa-a5e/device-common.mk:13` copies `$(PRODUCT_PREBUILT_PATH)/bImage` as the
kernel.  Changing the kernel defconfig requires rebuilding the A527 kernel and updating that
prebuilt `bImage`; Android's `BOARD_BOOTCONFIG`/`env.cfg` edits alone are not enough.

U-Boot dependency: `aw-u-boot-2018/drivers/sunxi_flash/sunxi_flash.c:272-345` has no NVMe
case in `sunxi_flash_boot_init()` (only NAND/SPI-NAND, SD/EMMC, UFS, SPI NOR).  The U-Boot
patch in `patches/uboot/` adds the NVMe backend for `STORAGE_NOR`; Option A requires that work
and `CONFIG_NVME`/PCIe in the Android U-Boot defconfig (absent from
`aw-u-boot-2018/configs/sun55iw3p1_defconfig`, while `radxa-cubie-a5e_defconfig:74-77` has
`CONFIG_NVME=y`, `CONFIG_PCIE_ALLWINNER_RC=y`).  Option B1 keeps U-Boot on SD and does not
depend on the U-Boot NVMe backend.

---

## 3. fstab, `gen.sh`, FBE and inlinecrypt

### 3.1 Repo config discrepancy

- `aw-saturn/a527-radxa-a5e/device-common.mk:66` selects
  `for_Reserve0/fstab.sun55iw3p1`.
- `device-common.mk:140` sets `BOARD_HAS_SECURE_OS := false`;
  `:143` sets `BOARD_HAS_FILE_ENCRYPT := true`.
- `aw-saturn/for_Reserve0/fstab.sun55iw3p1:11` has `/data` as **ext4** with no `inlinecrypt`,
  no `fileencryption=`, no `keydirectory=`.  Lines 19-20 have only SD `extsd` and USB
  `voldmanaged` entries; no PCIe entry.
- `aw-saturn/common/storage/fstab.template:11` (not selected by this product) has F2FS
  `/data` with `inlinecrypt`, `fileencryption=aes-256-xts:aes-256-cts`,
  `keydirectory=/metadata/vold/metadata_encryption`, `checkpoint=fs`.
- `aw-common/fstab/gen.sh:9-19`:
  - if `PRODUCT_VIRTUAL_AB=false`: strips `slotselect`, inserts `/cache` and `/recovery` before
    `/data`;
  - if `BOARD_HAS_SECURE_OS != true`: strips `,avb=.*$` from every line (so AVB flags in the
    fstab disappear even though `BOARD_AVB_ENABLE := true` in `aw-saturn/BoardConfig.mk:62-84`);
  - if `BOARD_HAS_FILE_ENCRYPT != true`: strips `,fileencryption=.*$`.

So the repo's `BOARD_HAS_FILE_ENCRYPT := true` currently has no effect because the selected
fstab contains no `fileencryption=` flag.  If live firmware is FBE-enabled, its fstab is
different; use the live one as the base.

### 3.2 Generated fstab locations

`aw-common/fstab/Android.mk:1-70` generates four copies from `CONFIG_AW_FSTAB_TEMPLATE`:
`/vendor/etc/fstab.sun55iw3p1`, vendor ramdisk first-stage
`first_stage_ramdisk/fstab.sun55iw3p1`, vendor ramdisk `system/etc/recovery.fstab`, and
recovery `root/system/etc/recovery.fstab`.  `aw-saturn/common/system/init.sun55iw3p1.rc:39,41,53`
mounts `/vendor/etc/fstab.sun55iw3p1` early/late.  Because `Android.mk:2` wraps everything in
`ifneq ($(wildcard $(CONFIG_AW_FSTAB_TEMPLATE)),)`, a wrong path silently skips fstab
generation.  The patch drops the `wildcard` wrapper and points at the device-specific file.

### 3.3 Inlinecrypt / FBE fallback

- Kernel support exists in `android13_arm64_defconfig`: `BLK_INLINE_ENCRYPTION=y`,
  `BLK_INLINE_ENCRYPTION_FALLBACK=y` (lines 239-240), `DM_DEFAULT_KEY=y` (459),
  `FS_ENCRYPTION_INLINE_CRYPT=y` (710), `F2FS_FS=y` (705).
- NVMe hardware inline-crypto keyslots are generally not exposed by the vendor NVMe driver.
  With `BLK_INLINE_ENCRYPTION_FALLBACK=y`, blk-crypto falls back to the software crypto API, so
  the `inlinecrypt` mount option still works.  If a future/GKI config disables the fallback,
  remove `inlinecrypt` from `/data` mount options.
- `keydirectory=/metadata/vold/metadata_encryption` requires `/metadata` to be mounted
  (`first_stage_mount`, line 12) and KeyMint/Gatekeeper to be functional.  If metadata
  encryption fails, remove `,keydirectory=...`; per-file FBE can still use
  `fileencryption=aes-256-xts:aes-256-cts`.
- If KeyMint/FBE is unusable (e.g. no OP-TEE on the repo config), remove
  `,fileencryption=...` and set `BOARD_HAS_FILE_ENCRYPT := false`; `gen.sh` will strip it.
  `patches/android/fallback/fstab.sun55iw3p1.ext4-nofbe` is the simplest bring-up fstab.
- `checkpoint=fs` is F2FS-specific; do not combine it with ext4.
- `reservedsize=128M` (common template) vs `500M` (Reserve0) is a space-reservation choice;
  keep live value if rebasing.

---

## 4. ueventd / SELinux

### 4.1 What exists

- `aw-common/sepolicy/vendor/file_contexts:71-104` labels block devices and by-name links:
  `/dev/block/nand0`, `mmcblk0/1`, `sda` → `root_block_device`;
  `mmcblk0p1/1p1` → `sdcard_block_device`;
  `/dev/block/by-name/userdata` → `userdata_block_device`;
  `misc` → `misc_block_device`; `boot/init_boot/bootloader/env/dtbo/vendor_boot` →
  `boot_block_device`; `system/vendor/product/system_dlkm` → `system_block_device`;
  `super` → `super_block_device`; `metadata/treadahead/media_data` → `metadata_block_device`;
  `vbmeta*` → `ab_block_device`; `frp` → `frp_block_device`.
- There is **no** `/dev/block/nvme*` rule.  Because `MakeDevice()` labels via the by-name link
  (`devices.cpp:290`), an NVMe partition node still gets the correct by-name label once
  `boot_devices` works.  Without a direct rule, the whole disk `/dev/block/nvme0n1` and any
  partition whose by-name link is missing have no specific label, and ueventd can fail with
  "not created; cannot find SELinux label" (`devices.cpp:290-293`).
- `aw-saturn/common/system/ueventd.sun55iw3p1.rc:34-35` only adds permissions for
  `/dev/block/by-name/misc` (`0660 system root`) and `/dev/block/by-name/frp`
  (`0660 system system`).  Everything else defaults to `0600 root root`
  (`init/README.ueventd.md:24-27`), which is sufficient for init/fs_mgr/vold/update_engine
  running as root; no per-NVMe ueventd rule is required for mounting.
- `aw-common/sepolicy/vendor/vold.te:6` allows `vold block_device:blk_file getattr`; labeling
  NVMe nodes `block_device` fits this existing rule.  `update_engine.te:11-13` allows
  `block_device` getattr/ioctl, `metadata_block_device` getattr, `ab_block_device` rw.
- `genfs_contexts` has no PCIe/NVMe sysfs rule.  Basic block access does not need one; add a
  `genfscon sysfs /devices/platform/soc@3000000/4800000.pcie ...` rule only if a specific HAL
  reports a sysfs denial.

### 4.2 Required / recommended edits

Add defensive labels in `aw-common/sepolicy/vendor/file_contexts` (patch
`option-a/sepolicy-file_contexts.patch`, also copied to option-b):

```
/dev/block/nvme[0-9]+n[0-9]+        u:object_r:block_device:s0
/dev/block/nvme[0-9]+n[0-9]+p[0-9]+ u:object_r:block_device:s0
```

The by-name-specific rules remain more specific and win for the Android partitions.
No `ueventd.sun55iw3p1.rc` change is needed for Option A or B; if the live firmware adds
per-device rules for `4800000.pcie`, mirror the exact live rule rather than inventing one.

### 4.3 `voldmanaged=pcie`

The repo fstab has no PCIe vold entry (`for_Reserve0/fstab.sun55iw3p1:19-20`).  Live firmware
is reported to have one.  Do **not** add a broad `voldmanaged=pcie` rule for the same NVMe that
holds `/data`/`super`: vold would treat the Android boot disk as removable/adoptable storage.
Only keep a `pcie` vold entry if it targets a separate namespace/device (for example a second
NVMe or a data-only disk), and copy the exact live path pattern after inspecting
`/proc/mounts`, `/dev/block/by-name` and vold logs.  For both options below the patch leaves
the boot NVMe out of `voldmanaged`.

---

## 5. Option A — no microSD (SPI NOR → NVMe Android)

Architecture: SPI NOR holds boot0/U-Boot; Android GPT and all 28 partitions live on NVMe.
Requires the U-Boot NVMe backend (`patches/uboot/`) and built-in kernel PCIe/NVMe.

### 5.1 Exact edits

1. **BoardConfig** — `aw-saturn/a527-radxa-a5e/BoardConfig.mk` after line 9:
   ```make
   BOARD_BOOTCONFIG += androidboot.boot_devices=soc@3000000/4800000.pcie
   ```
   Patch: `patches/android/option-a/BoardConfig.mk.patch`.

2. **U-Boot env** — `aw-saturn/common/system/env.cfg:27-28`: append
   `androidboot.boot_devices=soc@3000000/4800000.pcie` to both `setargs_nand` and
   `setargs_mmc`.  U-Boot's `update_bootargs()` calls
   `android_image_cmdline_to_vendorbootconfig()` (`aw-u-boot-2018/board/sunxi/sunxi_bootargs.c:269`,
   `:537-590`), which moves every `androidboot.*` cmdline key into vendor_boot bootconfig via
   `addBootConfigParameters()` (`common/libxbc.c:61-90`).  The raw comma/list value is valid
   bootconfig (Linux 5.15 `lib/bootconfig.c` parses an unquoted comma as an array and allows
   `@`, `/`, `.` in values).  Patch: `option-a/alternative-env.cfg.patch`.
   **Use this alternative only if the live `/proc/bootconfig` shows the BoardConfig key is
   lost.  Do not apply both patches:** the appended cmdline key would duplicate the existing
   bootconfig key, and Linux's bootconfig parser rejects a redefined key (`Value is
   redefined`), potentially discarding the entire bootconfig.

3. **fstab** — create `aw-saturn/a527-radxa-a5e/system/fstab.sun55iw3p1` from
   `patches/android/option-a/system/fstab.sun55iw3p1`, and change
   `device-common.mk:66` to:
   ```make
   CONFIG_AW_FSTAB_TEMPLATE := $(PRODUCT_DEVICE_PATH)/system/fstab.sun55iw3p1
   ```
   Patch: `option-a/device-common.mk.patch`.
   Key properties:
   - `/data` F2FS with `inlinecrypt`, `fileencryption=aes-256-xts:aes-256-cts`,
     `keydirectory=/metadata/vold/metadata_encryption`, `checkpoint=fs`;
   - external-SD `voldmanaged` line removed (no microSD); USB retained;
   - `/Reserve0` entry retained; `BOARD_ROOT_EXTRA_FOLDERS += Reserve0` already in
     `a527-radxa-a5e/BoardConfig.mk:31`;
   - system/vendor/product entries unchanged (gen.sh strips `,avb=...` while secure OS is
     false; if live has secure OS true, keep live AVB flags).

4. **Partition table** — no change to `a527-radxa-a5e/system/sys_partition.fex` needed for
   NVMe.  The last entry is `UDISK` (lines 199-202); U-Boot renames it to
   `CONFIG_LAST_PARTITION_NAME` = `"userdata"` when building the GPT
   (`aw-u-boot-2018/configs/sun55iw3p1_defconfig:102`;
   `aw-u-boot-2018/sprite/sprite_download.c:709-710`), which matches the fstab's
   `/dev/block/by-name/userdata`.  Ensure the U-Boot build actually uses
   `CONFIG_LAST_PARTITION_NAME="userdata"` (the `radxa-cubie-a5e_defconfig` does not set it).
   `super` is 3.5G; `userdata` expands to the remaining NVMe capacity.

5. **Kernel** — `aw-device-config-a527/configs/default/linux-5.15/android13_arm64_defconfig`:
   ```diff
   -CONFIG_AW_PCIE_RC=m
   -CONFIG_AW_INNO_COMBOPHY=m
   +CONFIG_AW_PCIE_RC=y
   +CONFIG_AW_INNO_COMBOPHY=y
   -CONFIG_PHY_SUNXI_PLAT=m
   +CONFIG_PHY_SUNXI_PLAT=y
   +CONFIG_BLK_DEV_NVME=y
   ```
   Patch: `option-a/kernel-android13_arm64_defconfig.patch`.  Rebuild `bImage` and replace
   `$(PRODUCT_PREBUILT_PATH)/bImage`.  If the live kernel config already has `BLK_DEV_NVME=y`
   and built-in PCIe, only verify; do not duplicate.  If keeping `=m`, add
   `sunxi-inno-combophy.ko`, `phy-sunxi-plat.ko`, `pcie_sunxi_host.ko` to
   `a527-radxa-a5e/system/vendor_ramdisk.modules` (and remove the too-late `on init` insmods
   from `init.secondmodules.rc`), and add them to recovery.

6. **SELinux** — apply `option-a/sepolicy-file_contexts.patch` to
   `aw-common/sepolicy/vendor/file_contexts` (adds NVMe whole-disk/partition fallback labels).
   No ueventd.rc change.

### 5.2 Boot flow and caveats (Option A)

- First-stage init reads `boot_devices` from bootconfig → matches
  `soc@3000000/4800000.pcie` → creates `/dev/block/by-name/{super,metadata,treadahead,
  media_data,Reserve0,...}`.  Then `fs_mgr` mounts `/metadata`, etc., creates dm-linear
  logical partitions from `/dev/block/by-name/super`, and mounts system/vendor/product.
  `/data` is mounted late with FBE.
- **U-Boot must provide NVMe GPT** with names matching fstab and `ab_partition_list`
  (`env.cfg:22`: bootloader, env, boot, vendor_boot, dtbo, vbmeta, vbmeta_system, vbmeta_vendor,
  init_boot).  `sunxi_replace_android_ab_system()` (`aw-u-boot-2018/board/sunxi/sys_partition.c:314-350`)
  reads `misc` from NVMe via `sunxi_flash`; slot switch and OTA raw updates depend on the
  NVMe backend.
- **OTA / A-B (Option A):** `PRODUCT_VIRTUAL_AB` defaults true
  (`aw-saturn/common/storage/config.mk:3,33`), super is 3.5G with groups `sb`
  (`aw-saturn/BoardConfig.mk:161-167`), `update_engine` uses `/data` for COW snapshots and
  `/dev/block/by-name/super` + boot slots + `/misc` all on NVMe.  Android side works once
  `boot_devices` creates the by-name links; U-Boot/recovery must read/write NVMe for slot
  selection and `releasetools.py` raw writes (`bootloader`, `env`, `vbmeta*`, `dtbo`).  A/B
  rollback/`burnboot()` also goes through `sunxi_flash`, so U-Boot NVMe read/write is
  end-to-end critical.
- **AVB:** `BOARD_HAS_SECURE_OS=false` makes `gen.sh` strip `avb=` fstab flags, so Android
  mounts without dm-verity even though images are signed.  If live firmware uses secure OS,
  keep `BOARD_HAS_SECURE_OS := true` and do not strip AVB; confirm KeyMint/FBE storage
  (OP-TEE REE FS on `/data` vs RPMB) before removing SD.
- **FBE/KeyMint:** live firmware reportedly runs OP-TEE; repo config disables it.  If
  `BOARD_HAS_SECURE_OS=false` is kept, FBE may fail because KeyMint is unavailable; use the
  fallback fstab or enable secure OS.  Also `metadata` is only 16 MiB; keep an eye on
  `/metadata/vold/metadata_encryption` space.

---

## 6. Option B — SD bootstrap + NVMe data

### 6.1 Recommended hybrid (B1): SD boot/system, NVMe `/data` only

SD keeps the existing Android boot/system layout (bootloader, env, boot_a/b, vendor_boot_a/b,
init_boot_a/b, super, misc, vbmeta*, frp, empty, metadata, treadahead, private, dtbo_a/b,
media_data, Reserve0) and the `misc` slot metadata.  NVMe holds a single `userdata` partition
for `/data`.  This is the lowest-risk fallback: U-Boot stays on SD and does not need the NVMe
backend; only Linux needs PCIe/NVMe for `/data`.

Exact edits:

1. **BoardConfig** — `aw-saturn/a527-radxa-a5e/BoardConfig.mk` after line 9:
   ```make
   BOARD_BOOTCONFIG += androidboot.boot_devices=soc@3000000/4020000.sdmmc,soc@3000000/4800000.pcie
   ```
   `4020000.sdmmc` is the A527 SD controller (cf. fstab `4020000.sdmmc` and genfs entries for
   `4021000.sdmmc` in `aw-common/sepolicy/vendor/genfs_contexts`).  Verify on the live board:
   `ls -l /sys/class/block/mmcblk0/device` / `readlink -f /sys/class/block/mmcblk0` should show
   `soc@3000000/4020000.sdmmc`; if the live DT path differs, use the live path.
   Patch: `option-b/BoardConfig.mk.patch`.
2. **env.cfg (alternative only)** — if the live boot chain does not preserve the BoardConfig
   key, use `option-b/alternative-env.cfg.patch` instead, not in addition.  U-Boot moves the
   cmdline value to bootconfig; the comma list becomes `/proc/bootconfig`
   `"soc@3000000/4020000.sdmmc", "soc@3000000/4800000.pcie"`, which `GetBootDevices()` splits
   and trims correctly (`fs_mgr_fstab.cpp:878-889`, `aw-common/recovery/Utils.cpp:153-162`).
   Applying both creates a duplicate `androidboot.boot_devices` key, which bootconfig rejects.
3. **fstab** — `option-b/system/fstab.sun55iw3p1` (same F2FS/FBE `/data`, keeps SD
   `voldmanaged` line, Reserve0 retained) and `option-b/device-common.mk.patch`.
   `/metadata` stays on SD, so `keydirectory=/metadata/vold/metadata_encryption` remains valid;
   `/data` is on NVMe via `/dev/block/by-name/userdata`.
4. **SD partition table** — avoid a second `userdata` name on SD.  Two equivalent ways:
   - **B1a (patch supplied):** rename the last `UDISK` in `a527-radxa-a5e/system/sys_partition.fex`
     to `sd_data`.  U-Boot's GPT conversion only renames an entry literally named `UDISK` to
     `CONFIG_LAST_PARTITION_NAME` (`sprite_download.c:709-710`), so `sd_data` stays `sd_data`;
     it still expands to fill SD as the last partition.  Verify the Allwinner pack tool accepts
     the non-`UDISK` last partition name.
   - **B1b (U-Boot-side):** keep `UDISK` in `sys_partition.fex`, but change the Option-B U-Boot
     config `CONFIG_LAST_PARTITION_NAME` from `"userdata"` to `"sd_data"`
     (`aw-u-boot-2018/configs/sun55iw3p1_defconfig:102`).  The GPT then exposes `sd_data`
     while the pack tool still sees its expected `UDISK`.
   Either way, do not expose a second `userdata`: init/ueventd would create two global
   `/dev/block/by-name/userdata` links (race / wrong device).  fstab does not reference
   `sd_data`.
5. **NVMe GPT** — create one partition named `userdata` on NVMe (basic data type GUID 0700),
   e.g. `option-b/mk-nvme-userdata-gpt.sh /dev/nvme0n1` (destructive; run only after
   verifying the namespace and backing up).  No Android build output is needed because
   `/data` is `formattable`; fs_mgr/vold formats it on first boot.
6. **Kernel** — apply `option-b/kernel-android13_arm64_defconfig.patch` (same built-in
   `AW_PCIE_RC`, `AW_INNO_COMBOPHY`, `PHY_SUNXI_PLAT`, `BLK_DEV_NVME`).  Built-in is
   recommended so recovery can see NVMe; if kept as modules for normal boot, add the three
   modules to recovery or `init.recovery.sun55iw3p1.rc` (current recovery rc only loads
   touch/USB/power modules, lines 1-20).
7. **SELinux** — apply `option-b/sepolicy-file_contexts.patch` (same NVMe fallback labels).
   `ueventd.sun55iw3p1.rc` unchanged; by-name misc/frp permissions already exist.

### 6.2 OTA / A-B behavior under Option B1

- `PRODUCT_VIRTUAL_AB ?= true` (`aw-saturn/common/storage/config.mk:3`) enables Virtual A/B
  (`launch_with_vendor_ramdisk.mk`, line 33), `androidboot.dynamic_partitions=true` and
  `dynamic_partitions_retrofit=true` (`aw-saturn/BoardConfig.mk:166-167`).  `super` (3.5G),
  boot slots, `misc`, `vbmeta*` remain on SD; only `/data` is on NVMe.
- Bootloader slot selection: `ab_select_slot_from_partname("misc")` reads `misc` from SD via
  `sunxi_flash`; boot_a/b, vendor_boot, init_boot, vbmeta*, dtbo remain on SD.  **No U-Boot
  changes are needed for A/B.**
- `update_engine`: writes new logical system/vendor/product into `super` on SD, writes boot
  slots/vbmeta on SD; uses `/data` (NVMe) for Virtual A/B COW/snapshot storage.  Snapshot
  merge on next boot depends on NVMe `/data` being present and mountable; if NVMe fails, the
  OTA merge cannot complete and `/data`-dependent boot fails (SD recovery remains available).
- Recovery (`vendor_boot` on SD): raw OTA updater (`aw-common/releasetools.py:25-49`) writes
  `/dev/block/by-name/bootloader`, `env`, `vbmeta*`, `dtbo` on SD; it needs SD in
  `boot_devices` (included).  `burnboot()`/`UpdateBoot` (`releasetools.py:55-74`) updates
  bootloader on SD, avoiding U-Boot NVMe write support.  Factory reset / `fastboot oem
  unlock` from Android erases `/dev/block/by-name/userdata` on NVMe via
  `aw-common/fastboot/Fastboot.cpp:145-165` (it tries `USERDATA_DEV_PATH` then `UDISK`), so
  the NVMe node must be visible in recovery/Android.
- Caveat: U-Boot-side `erase_userdata` (`drivers/sunxi_usb/usb_fastboot.c:515-565`) uses
  `CONFIG_LAST_PARTITION_NAME="userdata"` on the boot storage (SD).  With `UDISK` renamed to
  `sd_data`, U-Boot fastboot cannot erase the NVMe userdata; Android fastboot HAL can.
- If `PRODUCT_VIRTUAL_AB=false`, `gen.sh` inserts `/cache` and `/recovery` before `/data`;
  those would be on SD only if added to `sys_partition.fex`; current A/B layout does not
  define them.  Do not mix `false` with the existing 28-entry A/B partition table without
  updating the partition table.

### 6.3 Option B2 (system/super also on NVMe, boot slots on SD)

If SD should only be a small bootstrap (bootloader/boot_a/b/vendor_boot/init_boot/dtbo/vbmeta/
misc) and NVMe should hold `super`, `metadata`, `treadahead`, `media_data`, `Reserve0`,
`private`, `frp` and `userdata`:

- SD GPT keeps only the bootstrap names; NVMe GPT gets the data/system names.  No duplicate
  names across the two GPTs.  The SD `UDISK` must still be renamed/removed to avoid a second
  `userdata`.
- `boot_devices` remains the dual list; first-stage init waits for NVMe `super`/`metadata`
  (10 s poll) and needs built-in PCIe/NVMe (same as Option A).
- U-Boot loads kernel/ramdisk from SD and does not need NVMe for boot; `misc` remains on SD,
  so A/B slot switch still uses SD.  `update_engine` writes `super`/logical partitions on NVMe
  and boot slots/vbmeta on SD; `/data` COW on NVMe.  Boot control uses SD `misc`.
- Recovery must have PCIe/NVMe built-in (or modules in recovery ramdisk) to mount `super` and
  `/data`; otherwise OTA/factory reset fails.
- `releasetools.py` raw writes to `/dev/block/by-name/bootloader`, `env`, `vbmeta*`, `dtbo`
  still target SD; `super` is updated through update_engine.  Verify `super` is not in
  `VENDOR_PARTITIONS` (it is not; only via OTA payload).
- Risk: a first-stage NVMe probe timeout or PCIe handoff failure bricks the slot switch until
  SD recovery is used; keep a recovery SD image.

---

## 7. Required edits summary

| Item | Option A | Option B1 |
| --- | --- | --- |
| `BOARD_BOOTCONFIG` boot_devices | `soc@3000000/4800000.pcie` | `soc@3000000/4020000.sdmmc,soc@3000000/4800000.pcie` |
| `env.cfg` `setargs_*` (alternative only) | same single value | same dual value |
| fstab template | new device-specific F2FS/FBE, no extsd vold | new device-specific F2FS/FBE, extsd vold retained |
| `/data` partition | NVMe `UDISK`→GPT `userdata` | NVMe GPT `userdata`; SD `UDISK`→`sd_data` |
| Kernel PCIe/NVMe | built-in (`=y`) mandatory | built-in recommended (recovery); modules work for normal boot if recovery updated |
| SELinux | add `/dev/block/nvme[0-9]+n[0-9]+(p[0-9]+)?` → `block_device` | same |
| ueventd.rc | no change | no change |
| U-Boot NVMe backend | mandatory (patches/uboot) | not needed for boot/A-B |
| A/B & OTA | all on NVMe; U-Boot/recovery need NVMe | boot/system/misc on SD; `/data` COW on NVMe |

## 8. Pre-flash / live verification checklist (read-only)

Run only when `192.168.1.209` is reachable and explicitly approved; do not mutate state.

```sh
getprop ro.boot.boot_devices
cat /proc/cmdline
cat /proc/bootconfig
cat /vendor/etc/fstab.sun55iw3p1
cat /vendor/etc/ueventd.rc
ls -l /dev/block/by-name
ls -l /dev/block/nvme* /dev/block/pci 2>&1
ls -l /sys/class/block/nvme0n1 /sys/class/block/mmcblk0 2>&1
readlink -f /sys/class/block/nvme0n1/device 2>&1
readlink -f /sys/class/block/mmcblk0 2>&1
lsmod | grep -iE 'pcie|combphy|nvme|phy_sunxi'
mount | grep -E ' /data | /metadata | /mnt/media_rw'
cat /proc/config.gz | gunzip | grep -E 'BLK_INLINE|FS_ENCRYPTION|NVME|PCIE|AW_PCIE|INNO|OPTEE|DM_DEFAULT_KEY'
```

Expected/confirmations:

- `/sys/devices/platform/soc@3000000/4800000.pcie/...` is the real NVMe platform path; if
  `4800000.pcie` is named differently in the live DT, update `boot_devices` accordingly.
- `ro.boot.boot_devices` or `/proc/bootconfig` already contains the right value if the live
  fstab uses global by-name.  If it already exists, **do not add a second key**; correct the
  existing source/value only, otherwise bootconfig rejects the duplicate key.  If absent, add
  exactly one source (BoardConfig preferred, env.cfg alternative).
- `/vendor/etc/fstab.sun55iw3p1` on live has FBE/AVB/pcie voldmanaged: diff it against
  `option-*/system/fstab.sun55iw3p1` and merge, do not overwrite blindly.
- `/proc/config.gz` confirms `CONFIG_BLK_DEV_NVME`, `CONFIG_AW_PCIE_RC`,
  `CONFIG_AW_INNO_COMBOPHY`, `CONFIG_PHY_SUNXI_PLAT`, `CONFIG_BLK_INLINE_ENCRYPTION_FALLBACK`,
  `CONFIG_FS_ENCRYPTION_INLINE_CRYPT`, `CONFIG_DM_DEFAULT_KEY`.
- `ls -l /dev/block/by-name` shows all partitions; `ls -l /dev/block/nvme*` shows nodes with
  non-empty SELinux labels (`ls -Z`).

## 9. Caveats / open risks

1. **Live firmware divergence** is the largest risk: repo fstab/secure-OS/AVB config does not
   match the reported running build.  Rebase patches on live dumps before flashing.
2. **U-Boot NVMe backend** (Option A) must be complete for reads *and* writes (`misc` slot
   updates, `releasetools` raw writes, `burnboot`, AVB).  A read-only NVMe path is not enough.
3. **PCIe handoff** from U-Boot to Linux (`pcie-sunxi-rc` link/speed change timeout class) can
   make first-stage NVMe disappear; Option A/B2 need a quiesce or reliable retrain.  Option B1
   still needs Linux PCIe for `/data` but boot can proceed without it until late-fs.
4. **Recovery visibility** of NVMe: built-in PCIe/NVMe or explicit recovery modules/rc; the
   current `init.recovery.sun55iw3p1.rc` has none.
5. **FBE key storage**: with `BOARD_HAS_SECURE_OS=false` the repo has no OP-TEE packages; live
   reportedly runs OP-TEE.  If OP-TEE uses RPMB on SD/eMMC, removing SD breaks KeyMint/FBE
   even though the fstab looks correct (see `findings/02-source-audit.md` §5).  Confirm REE FS
   vs RPMB before Option A.
6. **`gen.sh` strips AVB flags** when `BOARD_HAS_SECURE_OS != true`; `BOARD_AVB_ENABLE=true`
   alone does not make fstab verify.  If secure OS is enabled, keep AVB flags.
7. **F2FS/ext4**: `checkpoint=fs` only for F2FS; if falling back to ext4 remove it and
   `inlinecrypt`/FBE as appropriate.  `reservedsize` must leave room for Virtual A/B COW on
   `/data`.
8. **Duplicate by-name names**: never leave `UDISK` (renamed to `userdata`) on SD when NVMe
   also has `userdata`; the patch renames it to `sd_data`.
9. **`voldmanaged=pcie`** from live firmware should not be applied to the Android boot NVMe;
   only use it for a genuinely separate external NVMe namespace.
10. **Kernel config source**: `bsp_defconfig` is a 349-line fragment and does not contain
    PCIe/NVMe/inline-crypto symbols; the Android build uses `android13_arm64_defconfig`
    (`bsp-config.mk:1`).  Verify the live kernel config and rebuild `bImage`.
