# Android AVB / boot-env / fstab workstream - Option A v2

Date: 2026-12-18
Scope: host-side source work plus **read-only** probes of the running Radxa at
`192.168.1.209`.  No SPI or NVMe writes, no reboot, no flash.
Related: `research/05-android-init-storage.md`, `findings/02-source-audit.md`,
`patches/android/option-a-v2/README.md`.

## 0. Bottom line

The first Option A implementation must target the **working software-KeyMint
baseline**, not OP-TEE:

- OP-TEE probe fails: `ro.boot.secure_os_exist=0`, and the kernel log says
  `AW_keymint_2 : no optee, use software keymint`.
- FBE and metadata encryption nevertheless work:
  `ro.crypto.state=encrypted`, `ro.crypto.type=file`,
  `ro.crypto.metadata.enabled=true`, `/data` is F2FS with
  `fileencryption=aes-256-xts:aes-256-cts` and
  `keydirectory=/metadata/vold/metadata_encryption`.
- AVB is enforced and its fstab flags are present **even though secure OS is
  absent**.  The old `gen.sh` rule that stripped `avb=` when
  `BOARD_HAS_SECURE_OS != true` was therefore wrong.
- The earlier PCIe "link failure" was observed with an empty M.2 slot.  A
  PM991/PM991a-class 128 GB NVMe is now installed and works under
  Linux/Armbian on the same board, but Android still enumerates only the PCIe
  root port (2.5 GT/s x1, no endpoint).  The drive running hot with no
  apparent ASPM is treated as a symptom of the never-trained link, not as the
  root cause.  The Android 5.15 board DTS is the leading suspect (see 2.7 and
  6.3).

## 1. Live access and evidence

Two independent paths were used:

- UART: `COM7`, 115200 8N1, Android shell (uid 2000), through
  `scripts/serial_exec.ps1`.
- ADB: `adb connect 192.168.1.209:5555`, `su 0` (uid 0).

Raw captures:

- `logs/live-baseline-01.txt` - props, cmdline attempt, identity
- `logs/live-baseline-02.txt` - fstab, partitions, mounts, config, modules
- `logs/live-baseline-03.txt` - services, DT paths, crypto props, config
- `logs/live-baseline-adb.txt` - consolidated root capture

The unrelated phone at `192.168.1.8:5555` was not touched.

## 2. Live baseline (2025-01-24 build)

```text
ro.build.fingerprint = Radxa/a527_radxa_a5_arm64/a527-radxa-a5:13/
                       TQ2A.230405.003.B2/eng.yw.20250124.150333:userdebug/test-keys
ro.product.device    = a527-radxa-a5
ro.boot.secure_os_exist = 0
ro.boot.slot_suffix      = _a
ro.boot.veritymode       = enforcing
ro.boot.flash.locked     = 1
ro.boot.vbmeta.device_state = locked
ro.boot.vbmeta.avb_version  = 2.0
ro.crypto.state          = encrypted
ro.crypto.type           = file
ro.crypto.metadata.enabled = true
ro.crypto.volume.contents_mode  = aes-256-xts
ro.crypto.volume.filenames_mode = aes-256-cts
```

Key services:

```text
vold                                     running
keystore2                                running
android.hardware.security.keymint@2.0-service-aw   running
android.hardware.gatekeeper@1.0-service-aw         running
gatekeeperd                              running
tee_supplicant                           running
optee                                    running (module)
```

The kernel log is decisive:

```text
[16.848267] AW_keymint_2 : starting aw keymint service
[16.849129] AW_keymint_2 : no optee, use software keymint
[16.849...] AW_keymint_2 : adding keymint service instance:
            android.hardware.security.keymint.IKeyMintDevice/default
```

`tee_supplicant` and the `optee` module can be present while the OP-TEE probe
still fails; do not use "service exists" as proof that OP-TEE is functional.

`aw-saturn/common/secure/config.mk` includes
`android.hardware.security.keymint@2.0-service-aw` and
`android.hardware.gatekeeper@1.0-service-aw` outside the
`BOARD_HAS_SECURE_OS` block.  Only `libteec`, `tee_supplicant` and the TAs are
conditional.  Therefore `BOARD_HAS_SECURE_OS := false` still provides the
software KeyMint/Gatekeeper pair and the FBE/metadata path; no OP-TEE packages
are required for the first implementation.

### 2.1 `/proc/bootconfig` (root)

The live bootconfig contains the expected Android keys but **no
`androidboot.boot_devices`**:

```text
androidboot.dynamic_partitions = "true"
androidboot.dynamic_partitions_retrofit = "true"
androidboot.selinux = "enforcing"
androidboot.dtbo_idx = "0", "1", "2"
androidboot.force_normal_boot = "1"
androidboot.slot_suffix = "_a"
androidboot.vbmeta.avb_version = "2.0"
androidboot.vbmeta.device_state = "locked"
androidboot.veritymode = "enforcing"
androidboot.mode = "normal"
androidboot.secure_os_exist = "0"
```

### 2.2 Where the live `boot_devices` comes from

`ro.boot.boot_devices` is:

```text
soc@3000000/4020000.sdmmc.soc@3000000/4022000.sdmmc.soc@3000000
```

The property layer renders a list with dots.  The raw DT property is:

```text
/proc/device-tree/firmware/android/boot_devices
soc@3000000/4020000.sdmmc,soc@3000000/4022000.sdmmc,soc@3000000
```

So the live build is using the **DT fallback**, not bootconfig.  AOSP
`GetBootDevices()` checks bootconfig first, then cmdline, then
`/proc/device-tree/firmware/android/boot_devices`.  Adding the BoardConfig key
to vendor_boot bootconfig will therefore supersede the live SD-only DT list.
The live `/proc/bootconfig` already carries BoardConfig keys such as
`androidboot.dtbo_idx` and `androidboot.dynamic_partitions`, confirming that
the vendor_boot bootconfig path is parsed on this board.

### 2.3 Live fstab

`/vendor/etc/fstab.sun55iw3p1` (3024 bytes) contains:

```text
system  /system  erofs  ro  wait,first_stage_mount,logical,slotselect,avb=vbmeta,avb_keys=/avb
system  /system  ext4   ro,barrier=1  wait,first_stage_mount,logical,slotselect,avb=vbmeta,avb_keys=/avb
system_dlkm /system_dlkm ext4 ro wait,first_stage_mount,logical,slotselect
vendor  /vendor  erofs  ro  wait,first_stage_mount,logical,slotselect
vendor_dlkm /vendor_dlkm erofs ro wait,first_stage_mount,logical,slotselect
product /product erofs ro wait,first_stage_mount,logical,slotselect
/dev/block/by-name/userdata /data f2fs noatime,nosuid,nodev,discard,
  reserve_root=128000,resuid=0,resgid=1065
  wait,check,formattable,quota,reservedsize=128M,latemount,checkpoint=fs,
  fileencryption=aes-256-xts:aes-256-cts,
  keydirectory=/metadata/vold/metadata_encryption
/dev/block/by-name/metadata /metadata ext4 nodev,noatime,nosuid,errors=panic
  wait,first_stage_mount,formattable,check
/dev/block/by-name/treadahead /treadahead ...
/dev/block/by-name/media_data /oem vfat ...
/dev/block/by-name/boot /boot emmc defaults defaults
/dev/block/by-name/misc /misc emmc defaults defaults
/dev/block/by-name/super /super emmc defaults defaults
/dev/block/by-name/frp /persistent emmc defaults defaults
/devices/platform/*/4020000.sdmmc/mmc_host/mmc* auto auto defaults
  voldmanaged=extsd:auto,encryptable=footer
/devices/platform/**/usb* auto auto defaults
  voldmanaged=usb:auto,encryptable=footer
/devices/platform/*/*.pcie* auto auto defaults
  voldmanaged=pcie:auto,encryptable=footer
```

Notes:

- No `inlinecrypt` on `/data`; the mount output confirms it.
- `reservedsize=128M`, not the 500M from `for_Reserve0`.
- The live build has **no Reserve0** partition/fstab entry.  The target repo
  partition table does, so Option A v2 retains it.
- The live `pcie` voldmanaged entry is appropriate for a boot-from-SD build
  with an optional external NVMe.  It must **not** be copied into Option A:
  `4800000.pcie` is then the Android boot disk, and vold would treat
  `super`/`userdata` as removable.

### 2.4 Mounts and encryption

```text
/dev/block/by-name/metadata /metadata ext4 rw,seclabel,nosuid,nodev,noatime,errors=panic
/dev/block/dm-7 /data f2fs rw,lazytime,seclabel,nosuid,nodev,noatime,
  background_gc=on,discard,no_heap,user_xattr,inline_xattr,acl,inline_data,
  inline_dentry,flush_merge,extent_cache,mode=adaptive,active_logs=6,
  reserve_root=128000,resuid=0,resgid=1065,...
```

`/data` is `dm-7`, i.e. metadata-encrypted; FBE is active on top.

### 2.5 Partition / NVMe state

`/proc/partitions` and `/dev/block/by-name` show only `mmcblk0p*`; there is no
`nvme0n1`.  `/sys/class/nvme` is empty.  The PCIe root port exists:

```text
/sys/bus/pci/devices/0000:00:00.0 ->
  .../soc@3000000/4800000.pcie/pci0000:00/0000:00:00.0
```

This confirms the platform path `soc@3000000/4800000.pcie`.  The earlier
empty-slot captures showed only the root port; the slot now contains a
PM991/PM991a-class 128 GB NVMe, which enumerates under Linux/Armbian on this
same Cubie A5E, yet Android still shows only `0000:00:00.0` at 2.5 GT/s x1
with no endpoint on bus 1 and no `nvme0n1`.  The drive runs hot with no
apparent ASPM; that is a symptom of a link that never trains, not the primary
fault.  The live Android DT has `max-link-speed = 2`, `num-lanes = 1`,
`phy_use_sel = 0`, `resets`, `power-domains` and `clk-freq-100M`, but has no
GMA340 mux regulators and no `pcie1v8-supply`; PB6/PB7 are unclaimed.  See
2.7 for the DTS comparison and the patch.

### 2.6 Kernel configuration (live `/proc/config.gz`)

```text
CONFIG_AW_PCIE_RC=y
CONFIG_AW_INNO_COMBOPHY=y
CONFIG_PHY_SUNXI_PLAT=m
CONFIG_NVME_CORE=y
CONFIG_BLK_DEV_NVME=y
CONFIG_BLK_INLINE_ENCRYPTION=y
CONFIG_BLK_INLINE_ENCRYPTION_FALLBACK=y
CONFIG_FS_ENCRYPTION_INLINE_CRYPT=y
CONFIG_DM_DEFAULT_KEY=y
CONFIG_OPTEE=m
CONFIG_F2FS_FS=y
```

The Android repo default defconfig is different: `AW_PCIE_RC=m`,
`AW_INNO_COMBOPHY=m`, `PHY_SUNXI_PLAT=m`, no `BLK_DEV_NVME`.  The kernel patch
sets the PCIe/PHY/NVMe symbols to `=y`.  The live kernel already has the RC,
combo PHY and NVMe built in, but `PHY_SUNXI_PLAT` is a module.  Because
first-stage mount must see NVMe before second-stage `init`, `PHY_SUNXI_PLAT`
must also be built in (or placed in the vendor ramdisk and loaded before first
stage).

### 2.7 PCIe SSD enumeration: Android 5.15 vs Radxa DTS / 6.6 commit

Drive: PM991/PM991a-class 128 GB PCIe 3.0 x4 NVMe (not a single exact model).
Symptom: Android enumerates only the root port `0000:00:00.0` (2.5 GT/s x1,
max 5.0 GT/s x1), no endpoint on bus 1, no `nvme0n1`; the drive runs hot with
no apparent ASPM.  Linux/Armbian on the same board enumerates the same drive.
Heat/no-ASPM is recorded as a symptom of the untrained link, not as root
cause.

Comparison of the local DTS files:

| Item | `aw-device-config-a527/configs/radxa_a5e/linux-5.15/board.dts` | `radxa-allwinner-device/configs/cubie_a5e/linux-5.15/board.dts` | Live Android DT |
| --- | --- | --- | --- |
| `max-link-speed` | absent | absent | `2` (Gen2) |
| `num-lanes` | absent | `<1>` | `1` |
| `phy_use_sel` | `<0>` (PCIe) | `<0>` (PCIe) | `0` |
| `combophy resets` | commented out | `<&ccu RST_BUS_PCIE_USB3>` | present |
| `reset-gpios` | PH11 ACTIVE_HIGH | PH11 ACTIVE_HIGH | PH11 ACTIVE_HIGH |
| `wake-gpios` | PH12 ACTIVE_HIGH | PH12 ACTIVE_HIGH | PH12 ACTIVE_HIGH |
| `pcie3v3-supply` | `reg_3v3_pcie` (PL11) | `reg_pcie_3v3` (PL11) | present |
| `pcie1v8-supply` | **absent** | `tmp_pcie_1v8` | **absent** |
| `clk-freq-100M` | combophy + pcie | pcie | combophy + pcie |
| `power-domains` | from dtsi | from dtsi | present |
| GMA340 mux | `reg_mac340` drives PB6 and PB7 **both ACTIVE_HIGH** | `gma340_oe` PB7 ACTIVE_LOW + `gma340_pcie` PB6 ACTIVE_HIGH | no GMA340 nodes; PB6/PB7 unclaimed |
| `usbc2`/`xhci2`/`u2phy` | all `okay` alongside `pcie` | disabled in `USE_PCIE` mode | enabled (`12.usbc2` present) |
| PERST timing | no board reset-assert/deassert props | none | none |

The `aw-device` board file is PRO2-derived (`board = "A527",
"A527-PRO2-AXP717C"`).  The wrong `reg_mac340` model drives PB7 high, which
disables the GMA340 output enable (active-low); the Radxa 5.15 board instead
drives PB7 low and PB6 high (PCIe select) and supplies the 1.8 V rail.  This
is the most likely reason the same SSD enumerates under Armbian but not under
Android, even though the Android root port driver itself binds.

Live DT/root confirmation (read-only ADB/su, `logs/live-dt-pcie-verify.txt`
and `logs/live-dt-pcie-props.txt`):

- `/mac340` exists and its `gpio` property is two entries with phandle
  `0x33`, pins 6 and 7, both flags `0` (ACTIVE_HIGH); `/__symbols__/reg_mac340`
  exists and there is no `gma340-oe`/`gma340-pcie` node.
- `/soc@3000000/pcie@4800000`: `status=okay`, `num-lanes=1`,
  `max-link-speed=2`, `reset-gpios` PH11 flags 0, `wake-gpios` PH12 flags 0,
  `pcie3v3-supply` present, **`pcie1v8-supply` absent**.
- `/soc@3000000/phy@4f00000` (combophy): `status=okay`, `phy_use_sel=0`,
  `clk-freq-100M` present, **no `resets` property**.
- `/soc@3000000/usbc2@12`, its `xhci2-controller@4d00000`, and
  `/soc@3000000/phy@4e00000` (`u2phy`): all `status=okay`.
- Kernel log: `get gma340-oe is fail, 22` / `get gma340-sel is fail, 22`.
  The driver is looking for the Radxa GMA340 nodes while the DT exposes the
  PRO2 `mac340` node on the wrong controller (`r_pio`) with active-high
  semantics.  This confirms the DT mismatch is the primary fault, not the
  SSD or the PCIe root-port hardware.

The Radxa Sep-2026 commit `2c5b8d09d6a5efa8e9613af35a1bf8aa36e7d5dc`
("fix: cubie-a5e: fix PCIe SSD enumeration", Feng Zhang, 2026-09-14) is for
Linux **6.6**: it changes the 6.6 `board.dts` `reset-gpios` to
`GPIO_ACTIVE_LOW` and changes the 6.6 defconfig from `CONFIG_AW_PCIE_RC=y` to
`CONFIG_PCIE_DW_SUNXI_HOST=y`, because the new DesignWare host driver did not
bind with the legacy compatible.  It is not applicable verbatim to this
Android 5.15 tree, which uses the legacy `CONFIG_AW_PCIE_RC` / `sunxi-pcie`
driver and the 5.15 Radxa DTS keeps `reset-gpios` ACTIVE_HIGH.  Do not flip
5.15 PERST polarity or swap the driver without a hardware test; first port
the 5.15 board description (mux, 1.8 V supply, lanes, combophy reset).

## 3. Fix 1 - AVB fstab flags decoupled from OP-TEE

### 3.1 Root cause

`research/src/aw-common/fstab/gen.sh` conditioned AVB removal on
`BOARD_HAS_SECURE_OS`:

```sh
if [ "$BOARD_HAS_SECURE_OS" != "true" ]; then
    sed -i 's/,avb=.*$//g' $dst
    if [ "$BOARD_HAS_FILE_ENCRYPT" != "true" ]; then
        sed -i 's/,fileencryption=.*$//g' $dst
    fi
fi
```

`aw-saturn/a527-radxa-a5e/device-common.mk` sets
`BOARD_HAS_SECURE_OS := false`, so the generator removed `avb=vbmeta` and
`avb_keys=/avb` even though `aw-saturn/BoardConfig.mk` sets
`BOARD_AVB_ENABLE := true`.  This is exactly the v1 failure recorded in the
review:

```text
system /system erofs ro wait,first_stage_mount,logical,slotselect
```

The live fstab proves the correct behavior: secure OS is absent
(`secure_os_exist=0`) yet the live system rows still have `avb=vbmeta` and
`avb_keys=/avb`.

### 3.2 Exact fix

`aw-common/fstab/Android.mk` now exports `BOARD_AVB_ENABLE` to all four
generator invocations (vendor, first-stage, vendor-ramdisk recovery, recovery).
`gen.sh` now uses:

```sh
# AVB fstab flags are a property of AVB signing, not of OP-TEE/secure OS.
# Keep them whenever BOARD_AVB_ENABLE is true. ...
if [ "$BOARD_AVB_ENABLE" != "true" ]; then
    sed -i 's/,avb=.*$//g' $dst
fi

# File-based encryption is independent of AVB/secure OS.
if [ "$BOARD_HAS_FILE_ENCRYPT" != "true" ]; then
    sed -i 's/,fileencryption=.*$//g' $dst
fi
```

No OP-TEE/`BOARD_HAS_SECURE_OS` term remains in the AVB decision.  Products
must define `BOARD_AVB_ENABLE` explicitly; the current platform BoardConfig
does.

Two additional generator fixes are included:

1. The inner `$(wildcard $(CONFIG_AW_FSTAB_TEMPLATE))` guard was removed.  A
   bad path used to skip fstab generation silently; now the build fails at
   `cp`.
2. The non-AB `sed '/userdata/i ...'` commands are anchored on
   `^/dev/block/by-name/userdata`.  The substring `userdata` in comments
   previously caused duplicate `/cache` and `/recovery` rows.

### 3.3 Test output

`scripts/test_android_fstab_gen.sh` runs `gen.sh` for the four Android.mk
targets with the real product flags:

```sh
PRODUCT_VIRTUAL_AB=true
BOARD_AVB_ENABLE=true
BOARD_HAS_SECURE_OS=false
BOARD_HAS_FILE_ENCRYPT=true
```

Result (LF tree):

```text
047e08188400644255c275683333151b035a14b0a0272645332d48d87f1638b2  vendor/etc/fstab.sun55iw3p1
047e08188400644255c275683333151b035a14b0a0272645332d48d87f1638b2  vendor_ramdisk/first_stage_ramdisk/fstab.sun55iw3p1
047e08188400644255c275683333151b035a14b0a0272645332d48d87f1638b2  vendor_ramdisk/system/etc/recovery.fstab
047e08188400644255c275683333151b035a14b0a0272645332d48d87f1638b2  recovery/root/system/etc/recovery.fstab
```

All four copies are identical and contain two `avb=vbmeta,avb_keys=/avb`
rows.  The test also checks:

- `BOARD_AVB_ENABLE=false` removes both `avb=` flags;
- `PRODUCT_VIRTUAL_AB=false` removes `slotselect`, inserts exactly one
  `/cache` and one `/recovery` row, and keeps AVB;
- `/data` keeps `fileencryption=` and `keydirectory=` and has no
  `inlinecrypt`;
- `Reserve0` is present;
- only the USB `voldmanaged` row is present.

A Windows `core.autocrlf=true` checkout can make the applied file CRLF; the
Android/Linux tree is LF.  The hash above is for LF.

## 4. Fix 2 - `setargs_nor` for Android/NVMe

`aw-saturn/common/system/env.cfg` gained:

```text
nor_root=/dev/nvme0n1
setargs_nor=setenv bootargs ... root=${nor_root} init=${init} cma=${cma}
  slub_min_objects=${slub_min_objects} snum=${snum} mac_addr=${mac}
  wifi_mac=${wifi_mac} bt_mac=${bt_mac} specialstr=${specialstr} gpt=1
  androidboot.force_normal_boot=${force_normal_boot}
  androidboot.slot_suffix=${slot_suffix}
```

This matches the Android arguments in `setargs_nand` and `setargs_mmc`.
`nor_root` is a placeholder because Android first-stage init mounts from the
fstab; `root=` is not used for the Android data/system mount.

U-Boot parts:

- `board/sunxi/board_helper.c` `sunxi_update_bootcmd()` replaces
  `setargs_nand` with `setargs_nor` for `STORAGE_NOR`;
- `patches/uboot/0001-cubie-a5e-uboot-nvme.patch` adds `setargs_nor` to
  `check_user_data()` and recognises `run setargs_nor boot_normal` in
  `update_bootargs()`, so `androidboot.mode=normal` is appended;
- the live bootconfig already shows `androidboot.mode = "normal"`,
  `androidboot.force_normal_boot = "1"` and `androidboot.slot_suffix = "_a"`,
  confirming those arguments arrive through the existing NAND/MMC path.

**No `androidboot.boot_devices` in `env.cfg`.**  The live bootconfig has no
such key (the live value comes from DT).  Option A v2 adds it once through
`BOARD_BOOTCONFIG`:

```make
BOARD_BOOTCONFIG += androidboot.boot_devices=soc@3000000/4800000.pcie
```

At runtime `GetBootDevices()` reads bootconfig before DT, so this supersedes
the live SD-only DT list.  Adding the same key to `env.cfg` as well would
produce a redefined bootconfig key, which Linux rejects.

## 5. Fix 3 - fstab / FBE / Reserve0 / Option A vold

Target fstab (`a527-radxa-a5e/system/fstab.sun55iw3p1`) is the live F2FS/FBE
line, with these intentional differences:

| Item | Live (SD boot) | Option A v2 target |
| --- | --- | --- |
| `/data` type/flags | F2FS, no inlinecrypt, `reservedsize=128M` | same |
| FBE | `fileencryption=aes-256-xts:aes-256-cts` | same |
| metadata key | `keydirectory=/metadata/vold/metadata_encryption` | same |
| avb rows | present | present |
| `extsd` vold | present | removed (no microSD) |
| `pcie` vold | present (external NVMe) | removed (boot disk is NVMe) |
| `Reserve0` | absent in live build | retained for repo partition table |
| USB vold | present | retained |

Fallbacks are in `patches/android/option-a-v2/fallback/`:

- `fstab.sun55iw3p1.fbe-nometadata` - F2FS + per-file FBE, no
  `keydirectory=`; use if `/metadata` key handling fails.
- `fstab.sun55iw3p1.ext4-nofbe` - ext4, no FBE/inlinecrypt; bring-up only.

`inlinecrypt` is intentionally omitted initially even though the live kernel
has `BLK_INLINE_ENCRYPTION` and its fallback.  Add it only as a separate,
measured change.

## 6. Fix 4 - `boot_devices` and patch set

`patches/android/option-a-v2/` contains:

```text
BoardConfig.mk.patch
device-common.mk.patch
env-cfg-setargs-nor.patch
system-fstab.patch
fstab-avb-gen.patch
sepolicy-file_contexts.patch
kernel-android13_arm64_defconfig.patch
board-dts-pcie.patch
system/fstab.sun55iw3p1
fallback/fstab.sun55iw3p1.fbe-nometadata
fallback/fstab.sun55iw3p1.ext4-nofbe
README.md
```

`BoardConfig.mk.patch` adds exactly one key:

```make
BOARD_BOOTCONFIG += androidboot.boot_devices=soc@3000000/4800000.pcie
```

There is no second assignment in `env.cfg`, `BOARD_KERNEL_CMDLINE`, or another
patch.  The live platform path is confirmed by
`/sys/bus/pci/devices/0000:00:00.0` and by the presence of
`/sys/bus/platform/devices/4800000.pcie`.

### 6.1 Apply checks

Against clean clones (after resetting the prior cancelled attempt):

```text
git -C research/src/aw-saturn apply --check -p4 <4 aw-saturn patches>       exit 0
git -C research/src/aw-common apply --check -p4 <2 aw-common patches>       exit 0
git -C research/src/aw-device-config-a527 apply --check -p4 <kernel + board-dts patches>  exit 0
```

Each patch also passes individually with `-p4`.  The clones were left clean
after the check.

### 6.2 U-Boot durability patch (0004)

`patches/uboot/0004-nvme-durability.patch` (applies on top of `0001`; check
passed) replaces the earlier flush/erase stubs:

- `nvme_blk_flush()` issues `nvme_cmd_flush` on the namespace when the
  Identify Controller VWC bit 0 says a volatile write cache is present; if
  VWC is absent, it returns 0 because writes are already durable.
- `blk_dflush()` / `aw_blk_dflush()` route legacy `sunxi_flash` and DM NVMe
  block descriptors to that flush op; `sunxi_flash_nvme_write_end()` now
  flushes.
- bounded `sunxi_flash_nvme_erase_area()` zero-fills in 64 KiB chunks and
  flushes.  Full-device `erase`/`force_erase` remain disabled by design so
  fastboot/sprite cannot destroy the GPT and Android data.
- `ab_control_store()` flushes after writing A/B metadata to `misc`, and
  `write_recovery_msg_to_misc()` flushes after its misc write; the
  `sunxi_get_bootcmd_from_misc()` misc write already flushed.

Android-side assessment: normal Android A/B/OTA writes go through Linux block
devices, not these U-Boot paths.  `burnboot()` in `aw-common/recovery` calls
`fsync()` after its writes (`Utils.cpp` `writeWithSeek`, and `Burn*.cpp`), and
`package_extract_file()` / update_engine / boot-control writes rely on the
Linux NVMe driver's flush-on-fsync/REQ_PREFLUSH.  Those last sources are not
in the local clones, so verify them in the full recovery/update_engine tree;
0004 itself does not indicate an Android durability change.  Two separate
gaps remain: (a) `releasetools.py` + `burnboot()` select SD/NAND/UFS from
`boot_type` and have no SPI-NOR branch, so the Option A boot0/U-Boot OTA path
is still not covered; (b) the `usb_fastboot.c` `reboot-fastboot` misc write
still lacks an explicit flush (U-Boot fastboot path, not Android OTA).

### 6.3 PCIe board DTS patch (Option A v2)

`patches/android/option-a-v2/board-dts-pcie.patch` targets
`research/src/aw-device-config-a527` (`configs/radxa_a5e/linux-5.15/board.dts`)
and applies cleanly with `git apply --check -p4`.  It:

- adds `tmp_pcie_1v8` (always-on fixed regulator) and
  `pcie1v8-supply = <&tmp_pcie_1v8>`;
- replaces the PRO2 `reg_mac340` (PB6/PB7 both ACTIVE_HIGH) with
  `gma340_oe` (PB7 ACTIVE_LOW) and `gma340_pcie` (PB6 ACTIVE_HIGH), both
  always-on;
- enables `resets = <&ccu RST_BUS_PCIE_USB3>` on `&combophy`;
- disables `&usbc2`, `&xhci2` and `&u2phy` so they do not contend for the
  shared combo PHY/GMA340 mux with PCIe (matching the Radxa 5.15 `USE_PCIE`
  branch);
- adds `num-lanes = <1>` and explicit `max-link-speed = <2>` on `&pcie`;
- keeps `phy_use_sel = <0>`, `clk-freq-100M`, `pcie3v3-supply`, and the 5.15
  legacy-driver `reset-gpios = PH11 GPIO_ACTIVE_HIGH` /
  `wake-gpios = PH12 GPIO_ACTIVE_HIGH`.

Expected hardware effect after rebuilding `board.dtb`/`bImage`: PB7 low
(GMA340 OE enabled), PB6 high (PCIe path selected), 3.3 V and modeled 1.8 V
supplies present, combophy out of reset, and the root port trained to Gen2 x1
with the PM991/PM991a-class drive visible as `0000:01:00.0` and `nvme0n1`.
If the endpoint still does not appear, measure PB6/PB7/PERST# and rails, and
inspect the 5.15 legacy RC driver's reset handling; porting the 6.6
DesignWare driver plus ACTIVE_LOW PERST is a larger follow-up.

### 6.4 Test build recipe (full tree not present on this host/WSL)

Host/WSL search result: no full Android/longan tree or build output exists on
this machine.  Checked C:, D:, E: and WSL `/home/dinhcap` (including
`~/work`, `~/work/dev`, `~/cubie`, `~/uboot-aw`, `~/work/ub`, `/opt`,
`/mnt/c`, `/mnt/d`, `/mnt/e`).  Only the config clones
(`aw-device-config-a527`, `aw-saturn`, `aw-common`), U-Boot trees, and the
WSL `~/work/dev` config clone exist; there is no `longan/` directory,
`kernel/linux-5.15/Makefile`, `sun55iw3p1.dtsi`, `bImage`, `boot.img`, or
`vendor_boot.img`.  WSL does have `aarch64-linux-gnu-gcc`, `arm-linux-gnueabi-gcc`,
`dtc`, and `make`, but that is not enough to build without the kernel source
and Android tree.  The search result is recorded in
`logs/host-tree-search-20261218.txt`; the user must build on a machine with the
full SDK.

Required full-tree paths (from `research/src/radxa-manifests/`):

```text
$ANDROID_ROOT/longan/kernel/linux-5.15/Makefile
$ANDROID_ROOT/longan/kernel/linux-5.15/scripts/build.sh
$ANDROID_ROOT/longan/build.sh
$ANDROID_ROOT/longan/device/config/chips/a527/configs/radxa_a5e/linux-5.15/board.dts
$ANDROID_ROOT/longan/device/config/chips/a527/configs/default/linux-5.15/android13_arm64_defconfig
$ANDROID_ROOT/longan/out/a527/radxa_a5e/android/       (bImage, dtb, dtbo.img)
$ANDROID_ROOT/build/envsetup.sh
$ANDROID_ROOT/device/softwinner/saturn
$ANDROID_ROOT/device/softwinner/common
$ANDROID_ROOT/out/target/product/a527-radxa-a5e/       (boot.img, vendor_boot.img, init_boot.img, dtbo.img)
```

Exact build sequence (run from the project root as `$PROJECT`, with the full
tree at `$ANDROID_ROOT`):

```sh
# 0. Sanity checks: fail early if the full tree is missing.
export ANDROID_ROOT=/path/to/android13
export LONGAN=$ANDROID_ROOT/longan
test -f "$LONGAN/kernel/linux-5.15/Makefile"
test -x "$LONGAN/kernel/linux-5.15/scripts/build.sh"
test -f "$ANDROID_ROOT/build/envsetup.sh"

# 1. Apply the Android config patches and the PCIe DTS/kernel patches.
git -C "$ANDROID_ROOT/device/softwinner/saturn" apply -p4 \
  "$PROJECT/patches/android/option-a-v2/BoardConfig.mk.patch" \
  "$PROJECT/patches/android/option-a-v2/device-common.mk.patch" \
  "$PROJECT/patches/android/option-a-v2/env-cfg-setargs-nor.patch" \
  "$PROJECT/patches/android/option-a-v2/system-fstab.patch"
git -C "$ANDROID_ROOT/device/softwinner/common" apply -p4 \
  "$PROJECT/patches/android/option-a-v2/fstab-avb-gen.patch" \
  "$PROJECT/patches/android/option-a-v2/sepolicy-file_contexts.patch"
git -C "$LONGAN/device/config/chips/a527" apply -p4 \
  "$PROJECT/patches/android/option-a-v2/kernel-android13_arm64_defconfig.patch" \
  "$PROJECT/patches/android/option-a-v2/board-dts-pcie.patch"

# 2. Configure longan for A527 / radxa_a5e / Android / linux-5.15 / default SD.
cd "$LONGAN"
./build.sh config
# Select: platform=android, ic=a527, board=radxa_a5e,
#         kernel=linux-5.15, flash=default (do NOT select nor for an SD test).
# Non-interactive alternative on this build.sh revision:
# ./build.sh autoconfig -i a527 -b radxa_a5e -o android -k linux-5.15 -n default -a arm64

# 3. Build kernel + board DTB.  This runs kernel/linux-5.15/scripts/build.sh
#    and build_dts, producing longan/out/a527/radxa_a5e/android/bImage and
#    the board DTB/dtb inputs.
./build.sh kernel
ls -l "$LONGAN/out/a527/radxa_a5e/android/bImage"
ls -l "$LONGAN/out/a527/radxa_a5e/android/" | grep -Ei 'dtb|dtbo'

# Verify the compiled DTB has the new nodes before building Android.
dtc -I dtb -O dts "$LONGAN/out/a527/radxa_a5e/android/sunxi.dtb" \
  2>/dev/null | grep -E 'gma340|mac340|pcie1v8-supply|num-lanes|max-link-speed'

# 4. Build Android boot images.  BoardConfig uses
#    PRODUCT_PREBUILT_PATH=longan/out/a527/radxa_a5e/android for bImage,
#    dtbo.img and BOARD_PREBUILT_DTBIMAGE_DIR (DTB included in boot.img).
cd "$ANDROID_ROOT"
source build/envsetup.sh
lunch a527_radxa_a5e_arm64-userdebug
m -j"$(nproc)" bootimage vendor_bootimage init_bootimage dtboimage
ls -l "$ANDROID_ROOT/out/target/product/a527-radxa-a5e/"{boot,vendor_boot,init_boot,dtbo}.img

# 5. Optional minimal DTS-only test (does not rebuild the kernel or apply
#    the PHY=y config; useful only to test enumeration with the existing
#    bImage):
# cd "$LONGAN" && ./build.sh dts
# Then repeat the Android bootimage build and confirm the rebuilt DTB was
# picked up from longan/out/a527/radxa_a5e/android/.

# 6. Package a disposable microSD image (not SPI, not SSD).
cd "$LONGAN"
./build.sh pack          # with flash=default above; output under out/a527/radxa_a5e/pack_out/
# Write the generated SD image to a disposable microSD only:
# sudo dd if=<sd_image.img> of=/dev/sdX bs=4M conv=fsync status=progress
```

Do not flash SPI NOR or the SSD for this test.  Boot the disposable SD with
the SSD installed and check in Android:

```sh
dmesg | grep -iE 'gma340|pcie|nvme|combphys'
ls -l /sys/bus/pci/devices/
ls -l /dev/nvme0n1
cat /sys/bus/pci/devices/0000:00:00.0/current_link_speed
cat /sys/bus/pci/devices/0000:00:00.0/current_link_width
```

Expected: the `get gma340-oe/sel is fail` messages disappear; PB7 is low and
PB6 high; `0000:01:00.0` appears on bus 1; link speed becomes 5.0 GT/s x1;
`/dev/nvme0n1` exists.  If the endpoint still does not appear, capture the
new DTB properties and PCIe/PHY/regulator logs before changing the 5.15
driver or PERST polarity.

### 6.5 Faster test path: DTBO overlay (no bImage rebuild)

A DTBO overlay is feasible and was built under
`patches/android/option-a-v2/dtbo-test/`:

```text
pcie-gma340-overlay.dts / .dtbo   fix the PCIe/GMA340 DT
noop-overlay.dts / .dtbo          keep dtbo_idx=0,1,2 valid
make_dtbo_img.py                  build the Android dt_table image
dtbo-test.img                     3-entry image: overlay, no-op, no-op
README.md                         test/AVB instructions
```

The live base DTB exports all required labels (`/__symbols__` has 389
entries): `pio`, `ccu`, `pcie`, `combophy`, `usbc2`, `xhci2`, `u2phy`,
`reg_mac340`.  The compiled overlay has fixups for those labels and local
symbols/fixups for `pcie_1v8`, `gma340_oe`, `gma340_pcie`.  Applying the
overlay plus two no-op entries to the live merged DTB with `fdtoverlay`
succeeded and produced:

```text
mac340                 = disabled
gma340-oe gpio         = <pio 1 7 1>   (PB7 ACTIVE_LOW)
gma340-pcie gpio       = <pio 1 6 0>   (PB6 ACTIVE_HIGH)
pcie1v8-supply         = present
pcie resets            = <ccu 58>      (RST_BUS_PCIE_USB3)
pcie num-lanes/speed   = 1 / 2
pcie reset/wake        = <pio 7 11 0> / <pio 7 12 0>
usbc2/xhci2/u2phy      = disabled
```

The live `androidboot.dtbo_idx=0,1,2` means the replacement image must retain
three entries; `dtbo-test.img` does (entry 0 = overlay, entries 1/2 = empty).

**AVB gate.**  The live board is locked/verifying: `ro.boot.flash.locked=1`,
`ro.boot.vbmeta.device_state=locked`, `ro.boot.veritymode=enforcing`.
`vbmeta_a` contains a hash descriptor for `dtbo` (Image Size 1568, salt
`020f84...`, digest `a3df254f...`); the live `dtbo_a` first 1568 bytes hash
exactly to that digest.  Replacing it changes the size/hash, so a verifier
that checks the descriptor will reject it.  U-Boot `sunxi_android_boot.c`
explicitly verifies the boot image via vbmeta, while
`lib/libfdt/ufdt_support.c` loads/applies `dtbo` without an explicit AVB call
in this tree; stock U-Boot *may* apply it without checking, but that is not
proven and must not be claimed as a boot guarantee.  If it is rejected,
re-sign `dtbo`/`vbmeta` with the vendor private key (not available locally)
or use an unlocked/verity-disabled test build.  Test only a disposable
microSD; do not modify live `vbmeta_a`/`dtbo_a`.

**Exact next action:** on a host with a disposable Android SD image (or a
spare card), identify the `dtbo_a` GPT start sector with `sgdisk -p`/`-i`,
write `dtbo-test.img` at that sector in the image/card copy with
`dd ... bs=512 seek=<start> conv=notrunc,fsync`, boot that disposable SD with
the SSD installed, and check `dmesg | grep -i gma340`, PCI devices/link speed
and `/dev/nvme0n1`.  Full commands and AVB notes are in
`patches/android/option-a-v2/dtbo-test/README.md`.

## 7. Remaining issues / blockers

1. **PCIe SSD still not enumerated in Android 5.15.**  A
   PM991/PM991a-class 128 GB NVMe is installed and enumerates under
   Linux/Armbian on the same board, but Android still sees only the root port
   (2.5 GT/s x1, no endpoint).  Apply `board-dts-pcie.patch`, rebuild the DTB
   and verify `0000:01:00.0` / `nvme0n1` / Gen2 x1; the drive running hot with
   no ASPM is a symptom, not the root cause.  If the patch alone does not
   enumerate the drive, measure PB6/PB7/PERST#/rails and evaluate porting the
   6.6 DesignWare driver + ACTIVE_LOW PERST (commit `2c5b8d0`).  No full
   kernel/Android tree exists on this host/WSL, so the user must build the
   test image using the recipe in 6.4.  Only after enumeration, create the
   fresh 28-partition GPT and verify `/dev/block/by-name` before any flash.
2. **U-Boot NVMe durability and OTA bootloader path.**  `0004` now covers
   NVMe Flush (VWC-gated), `blk_dflush`, `write_end`, `ab_control_store()`,
   recovery misc writes, and bounded `erase_area()` zero-fill+flush; see
   6.2.  Full-device erase remains disabled, and the `usb_fastboot.c`
   `reboot-fastboot` misc write still has no explicit flush.  Verify the
   SSD's VWC/flush behavior and A/B state across reset.  Separately,
   `releasetools.py`/`burnboot()` have no SPI-NOR branch, so the Option A
   boot0/U-Boot OTA path still needs a design/change.
3. **Recovery.**  Live has no `/vendor/etc/recovery.fstab`; only the host-side
   generated recovery copy was checked.  Verify the packed recovery ramdisk,
   first-stage fstab and recovery fstab on a test boot.
4. **`Reserve0`.**  It is target-only; ensure the Option A GPT creates it and
   that first-stage can mount it.  The live build does not have it.
5. **PHY module timing.**  `PHY_SUNXI_PLAT=m` on the live kernel.  If the new
   `bImage` keeps it as a module, it must be in the vendor ramdisk and loaded
   before first-stage mount; otherwise NVMe will not appear in time.  If it is
   built in, the second-stage `insmod` lines in
   `common/system/init.secondmodules.rc` may log "File exists"/"No such file";
   remove them only after confirming the built-in path enumerates NVMe.
6. **Hardware-backed keys.**  OP-TEE probe fails; this workstream intentionally
   keeps software KeyMint/Gatekeeper.  Hardware-backed keys/attestation need a
   separate OP-TEE bring-up.
7. **AVB rollback.**  U-Boot rollback index read/write are stubbed; AVB
   signatures and dm-verity can work, but do not claim rollback protection.
8. **`voldmanaged=pcie`.**  The live line must not be copied to Option A for
   the boot NVMe.  If a second data-only NVMe is added, give it a distinct
   path/volume name and test vold behavior separately.
9. **SPI packing.**  This set does not change boot0 offsets, TOC1 size limits
   or the SPI container.  Keep the existing layout and verify the packed image
   separately.

## 8. Read-only post-build checklist

Before any SPI/NVMe write, and only with a verified recovery path:

```sh
getprop ro.boot.boot_devices
cat /proc/bootconfig
cat /proc/cmdline
cat /vendor/etc/fstab.sun55iw3p1
ls -l /dev/block/by-name
ls -l /dev/block/nvme*
ls -l /sys/bus/pci/devices
cat /proc/config.gz | toybox zcat | grep -E 'AW_PCIE_RC|AW_INNO_COMBOPHY|PHY_SUNXI_PLAT|NVME|BLK_INLINE|FS_ENCRYPTION|DM_DEFAULT_KEY|OPTEE'
mount | grep -E ' /data | /metadata '
getprop | grep -E 'crypto|verity|secure_os'
```

Expected on the new Option A build:

- `/proc/bootconfig` contains exactly one
  `androidboot.boot_devices = "soc@3000000/4800000.pcie"`;
- `/vendor/etc/fstab.sun55iw3p1` still has two `avb=vbmeta,avb_keys=/avb`
  system rows, FBE and keydirectory on `/data`, no `inlinecrypt`, `Reserve0`,
  and no `extsd`/`pcie` voldmanaged rows;
- `/dev/block/by-name` is populated from NVMe (all 28 names) and
  `/dev/block/nvme0n1` exists;
- `/metadata` and `/data` mount, `ro.crypto.metadata.enabled=true`, and
  software KeyMint still reports `no optee, use software keymint` unless OP-TEE
  is separately fixed;
- `ro.boot.veritymode=enforcing`, `ro.boot.vbmeta.device_state=locked`.