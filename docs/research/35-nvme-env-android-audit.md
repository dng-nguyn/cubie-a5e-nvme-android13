# 35 — NVMe env source, GPT geometry/validator, Android boot integration, and final fixed stock-ABI candidates

> **Follow-up (see `research/39-pm9b1-exact-geometry.md`)**: the real PM9B1 drive is
> 128,035,676,160 B / 250,069,680 sectors (69,680 sectors larger than the 128,000,000,000 B
> profile used here). Exact-geometry candidates `*-stockabi-<variant>-pm9b1.raw` preserve all
> fixed content from this report and relocate the backup GPT to the last LBA with userdata
> ending at the new last usable LBA. The fixed images referenced below are unchanged.

Date: 2026-12-19. Scope: **offline only**. No NVMe/SSD, SPI NOR, microSD, ADB, UART, COM7 or
`192.168.1.8` action was performed. All work is host-side under
`C:\Users\Admin\Desktop\Cubie-A5E-NVMe` and WSL Debian; raw candidates are ordinary files.

This report also closes the remaining items in `research/31-stockabi-nvme-image-handoff.md`
(swap-script path bug, media_data/vfat, final validation/hashes, boot-compatibility audit) and
records the env-source and Android-integration findings from the parent audit handoff §4.

---

## 0. Bottom line

| Topic | Verdict / result |
| --- | --- |
| **NVMe env source** | The exact packed U-Boot candidate (`79efe2a1…`) redirects `current_flash` to NVMe on a successful `STORAGE_NOR` probe and then loads the `env` partition **from NVMe** (`env_a` via A/B alias). The original stock-ABI images had zero `env_a`/`env_b`; `env_import` CRC fails (stored `0x0` vs computed `0x8b2a7ae8`) and U-Boot falls back to its built-in `bootcmd=run distro_bootcmd`, which is not defined in this build. The valid SPI env is **never used** when NVMe probe succeeds. **Fix applied:** validated `env.fex` installed in NVMe `env_a` in the new fixed images. |
| **misc / empty slot B** | Blank misc makes U-Boot write `ab_control_default()` (A and B both 15/7/0), decrement A to 6 and store it on NVMe. If A is not marked successful within 7 attempts, empty slot B is selected and boot fails. **Fix applied:** explicit fresh misc with slot A 15/1/successful and slot B priority 0 / tries 0 (unbootable); CRC `0xbe6dfacf` valid. |
| **GPT geometry / validator** | The backup warning in `logs/stockabi-region-*.log` was a **validator false positive** (`parse_gpt_header` applied the primary entry-array test to the backup header). Fixed in `scripts/image_common.py` and added backup/primary consistency checks. Both original and fixed images: primary header CRC `0x939c49f1`, entries CRC `0x3b021a5c`, backup header CRC `0xe03800c5`, identical entry arrays, 28 partitions, userdata ends at last usable `0xee6b25e`. |
| **media_data / `/oem`** | Stock fstab marks `media_data` vfat `formattable`; `fs_mgr` cannot format vfat (`-EINVAL`), which can trigger recovery on second-stage mount. **Fix applied:** pre-formatted empty 16 MiB FAT16 filesystem at raw offset `0xFC000000` (`ad2e069e…`, `fsck.vfat` clean, label `OEM`). |
| **Swap script** | Fixed three bugs: Windows paths in `ramdisk-modules.json` / `vendor_dlkm-modules.json` (now `wslp()`-converted), AVB salt hex being path-converted by `wslp()`, and vendor_dlkm EROFS rebuild missing `-zlz4hc`/`--do_not_generate_fec`. Dry run with `D:\...\tmp\stockabi-swaptest` succeeded; `--apply` tested on a disposable sparse clone (not on deliverables); new EROFS + hashtree + vbmeta descriptor + `avbtool verify_image` verified. |
| **Five-file USB fixes** | Staged five stock-ABI-built modules (hashes match the parent-audit `--trial-usb` candidates), debug-stripped to fit the fixed 18.84 MB vendor_dlkm partition, and integrated into both fixed images: `ehci-sunxi.ko`, `ohci-hcd.ko`, `ohci-sunxi.ko`, `sunxi-hci.ko` in ramdisk; plus `ohci-pci.ko` (and all five) in vendor_dlkm. Packed-artifact `check-stock-providers.py`: **72/72 ramdisk, 60/60 early modules.load, 154/154 vendor**, both variants, rc=0 (static only). |
| **fstab / vold** | Stock ramdisk `first_stage_ramdisk/fstab.sun55iw3p1` and `/vendor/etc/fstab.sun55iw3p1` are byte-identical (`1501c5ac…`) and still contain `/devices/platform/*/*.pcie* voldmanaged=pcie:auto,encryptable=footer`. On Option A the PCIe device is the boot disk; vold could claim the boot namespace as removable media. **Not changed in the fixed images** (vendor fstab is inside AVB-covered super vendor EROFS; patching requires full vendor/super rebuild or overlay). Remaining blocker; exact patch already exists (`patches/android/option-a-v2/system/fstab.sun55iw3p1`). |
| **Integrity** | `vbmeta_a` is Algorithm NONE (unsigned) with rebuilt hash descriptors for boot/vendor_boot/init_boot/dtbo and refreshed vendor_dlkm hashtree; vendor children remain stock RSA. All offline GPT/AVB/avbtool checks pass. Non-secure U-Boot ignores verification result (reporting only). Runtime dm-verity/FBE/KeyMint/hardware behavior still requires target testing. |

### Final fixed images (new artifacts; originals untouched)

| Variant | Path (D:) | Logical size | NTFS allocated | Full-file SHA-256 |
| --- | --- | ---: | ---: | --- |
| dw-host | `D:\Cubie-A5E-NVMe\images\android13-nvme-128g-stockabi-dw-host-fixed.raw` | 128,000,000,000 B | 3,903,455,232 B (3.635 GiB, 11 ranges) | `9e445f86650c2dc1eff346da1138a8819fc30f4fff2128a3af4de8c62e1b974f` |
| legacy-phy | `D:\Cubie-A5E-NVMe\images\android13-nvme-128g-stockabi-legacy-phy-fixed.raw` | 128,000,000,000 B | 3,903,455,232 B (3.635 GiB, 11 ranges) | `3d9db5c555ecf6d0bbf792b90de281ee0965d226f8e57e556b269e371a127268` |

Workspace symlinks: `images/android13-nvme-128g-stockabi-<variant>-fixed.raw` (and for the
preserved originals `images/android13-nvme-128g-stockabi-<variant>.raw`). Full hashes were
computed in clean background runs over all 128,000,000,000 logical bytes (249.2 s / 248.7 s).
Disk note: D: was 34.67 GB free before the fixed build and **28.06 GB free** after building both
fixed sparse images and cleaning `D:\Cubie-A5E-NVMe\tmp\stockabi-*`; the two
`*.raw.swap-backup-<timestamp>` directories beside the fixed images (~51 MB each) are kept for
rollback of vendor_boot_a/vendor_dlkm_a/vbmeta_a. `D:\...\pulled-live\` and
`D:\...\tmp\super-logical\` were preserved.

---

## 1. U-Boot environment source — proof on the exact packed candidate

### 1.1 Exact build identity

The SPI candidate `images/spinor-candidate-env-nvme/u-boot-raw.bin` (508,050 B) is
`79efe2a17be896fcce4909fdafb609aa8a94837d75caed9fbf1ee034d81ada9b`; `u-boot-item.bin`
(524,288 B) is `36a4bff7…25ccb`; diagnostic binary is `34d0dd06…54424`.

The candidate was reproduced **byte-for-byte** in WSL from
`aw-u-boot-2018 @ bb3a845` + `patches/uboot/0001-cubie-a5e-uboot-nvme.patch` (the preserved
`/home/dinhcap/cubie/aw-ref` tree) + `patches/uboot/0004-nvme-durability.patch` + board DTS
`patches/uboot/uboot-board-min.dts` copied as `/tmp/board-min/uboot-board.dts`:

```sh
make -j8 ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error \
     LICHEE_BOARD_CONFIG_DIR=/tmp/board-min
# -> u-boot.bin 508050 B  sha256 79efe2a17be896fcce4909fdafb609aa8a94837d75caed9fbf1ee034d81ada9b
```

The four source files traced below are byte-identical between that exact-build tree and the
current `aw-prod` tree (hashes in `logs/nvme-env-audit-20261219/env-source-proof.txt`). Note the
current `aw-prod/u-boot.bin` (`85c0c3be…`) differs because `aw-prod` has later changes; all
conclusions here were confirmed on the exact candidate binary by disassembly and strings.

Evidence: `logs/nvme-env-audit-20261219/env-source-proof.txt`,
`exact-candidate-sunxi_flash_init_ext.disasm.txt`,
`exact-candidate-env_sunxi_flash_load.disasm.txt`,
`exact-candidate-sunxi_ab_alias.disasm.txt`.

### 1.2 Source trace (line numbers in `aw-prod` / exact-build tree)

1. **`common/board_r.c`** — `init_sequence_r` runs `initr_sunxi_plat` (line 1073) **before**
   `initr_env` (line 1076). `initr_sunxi_plat` calls `sunxi_flash_init_ext()` at line 561.
   `env_init()` ran earlier in `board_init_f` and points `gd->env_addr` at the built-in
   `default_environment` (`bootcmd=run distro_bootcmd`) without touching storage.
2. **`drivers/sunxi_flash/sunxi_flash.c`** — `sunxi_flash_init_ext()` calls
   `sunxi_flash_boot_init(storage_type, workmode)` (SPI NOR init, line 587). With
   `CONFIG_SUNXI_FLASH_NVME=y`, exact candidate code at `0x4a02c220`:
   `cmp r6,#3` (`STORAGE_NOR`) → `bne` skip → `bl sunxi_flash_nvme_probe`; if return 0 it stores
   `&sunxi_nvme_desc` into `current_flash` (`0x4a02c25c..0x4a02c262`) and prints
   `"sunxi_flash: using NVMe for Android partitions"` (present once in candidate at file
   offset `0x5958e`). There is **no** `STORAGE_SD` branch in the production candidate
   (`0003` is diagnostic-only). Then `sunxi_flash_init_blk()` creates the legacy
   `sunxi_flash_blk_dev` with `block_read = sunxi_block_read`. For `STORAGE_NOR`,
   `sunxi_block_read` (lines 955–968) calls `sunxi_flash_read` (not `phyread`), which calls
   `current_flash->read` — now **NVMe**.
3. **`env/sunxi_flash.c`** — `env_sunxi_flash_load()` (lines 321–432):
   `blk_get_devnum_by_typename("sunxi_flash", 0)` (line 343) returns the legacy descriptor;
   `sunxi_flash_try_partition(desc, "env", &info)` (line 348) resolves the partition name and
   reads its GPT via `blk_dread` → `sunxi_block_read` → NVMe; `read_env()` (lines 228–236,
   called at 363) reads `(CONFIG_ENV_SIZE+511)/512 = 256` sectors (131,072 B) from the start of
   `env_a`; `env_import(buf, 1)` (line 414) checks the 32-bit CRC stored in the first 4 bytes
   against `crc32(0, buf+4, 131068)`. Failure calls `set_default_env(errmsg)` (line 418).
   `CONFIG_SUNXI_ENV_BACKUP` is **not set** in `.config` (single 128 KiB env at partition start).
4. **`board/sunxi/sys_partition.c`** — `sunxi_flash_try_partition()` (lines 377–424) calls
   `sunxi_replace_android_ab_system("env", temp)` (line 405). `sunxi_replace_android_ab_system`
   (lines 281–310) unconditionally calls `ab_select_slot_from_partname("misc")` (line 294)
   under `CONFIG_ANDROID_AB`, then appends `_a`/`_b` if the name is in `ab_partition_list`
   (`bootloader, env, boot, vendor_boot, init_boot, dtbo, vbmeta, vbmeta_system,
   vbmeta_vendor`). The loop compares `temp` (`env_a`) first, so the lookup is **`env_a`** for
   slot A (and `env_b` if slot B were selected).
5. **`common/android_ab.c`** — blank misc: `ab_control_create_from_disk` reads 512 B at misc
   offset `0x800` (2048); stored CRC `0` ≠ computed `0x807077e9` → prints
   `"ANDROID: Invalid CRC-32"`, calls `ab_control_default()` (A and B both priority 15,
   tries 7, successful 0; suffix `"a"`), sets `store_needed=1`, decrements selected slot A to
   tries 6, and `ab_control_store()` writes the block + CRC back to **NVMe misc** with
   `blk_dflush()` (0004).
6. **Boot command** — `sunxi_update_bootcmd()` (`board/sunxi/board_helper.c:807-854`) sets
   `slot_suffix` from `ab_select_slot_from_partname("misc")` (static cached result) and runs
   the env's `bootcmd`. With loaded `env.fex`, `bootcmd=run setargs_nor boot_normal`;
   `boot_normal=sunxi_flash read 50000000 boot;bootm 50000000` calls `do_sunxi_flash` →
   `sunxi_flash_try_partition(desc,"boot")` → `boot_a` on NVMe and `sunxi_flash_read` from NVMe.
   With default env, `bootcmd=run distro_bootcmd` and there is **no** `distro_bootcmd=`
   definition anywhere in the candidate (`bootcmd=run distro_bootcmd` occurs exactly once at
   file offset `0x49f31`).

### 1.3 Behaviour matrix

| NVMe probe | Env source | Result |
| --- | --- | --- |
| succeeds (SPI boot) | NVMe `env_a` all zero (original stock-ABI image) | `sunxi_block_read` → NVMe; reads zeros from `env_a`; stored CRC 0 vs computed `0x8b2a7ae8` → `set_default_env`; `bootcmd=run distro_bootcmd` (undefined) → **no Android boot**. SPI env ignored. |
| succeeds | NVMe `env_a` = validated `env.fex` (fixed image) | CRC `0xf57c7047` valid → 31 entries loaded; `bootcmd=run setargs_nor boot_normal`; `root=/dev/nvme0n1`, `slot_suffix=_a`; `boot_normal` reads `boot_a` from NVMe → Android `bootm`. |
| fails (no link) | SPI env valid (`0x120000`) | `current_flash` remains SPI NOR; env loads from SPI; but `sunxi_flash read … boot` also reads SPI NOR GPT, which has no `boot` partition (only `boot-resource` + `env`) → boot fails. |

`env.fex` validated: 131,072 B, stored CRC `0xf57c7047` = computed over `[4:131072]`, 31
entries, `0xff` padding after double NUL, keys include `bootcmd=run setargs_nor boot_normal`,
`nor_root=/dev/nvme0n1`, `slot_suffix=_a`, `boot_normal=sunxi_flash read 50000000 boot;bootm 50000000`,
`ab_partition_list=…env…`; no `boot_devices` key (single source remains DTB/BoardConfig).
All-zero data CRC proof: CRC32 of 131,068 zero bytes = `0x8b2a7ae8` ≠ stored `0`.

**Fix applied (offline):** `scripts/integrate_nvme_env_into_image.py` clones a raw image and
installs `images/nvme-boot/env.fex` at the start of `env_a` (GPT offset `0x4400000`,
262,144 B partition; remaining 128 KiB zero-padded), leaving SPI candidate env untouched and
`env_b` zero (empty slot B is made unbootable by misc). An optional bootloader change to keep
env on SPI even after the NVMe redirect would require a separate explicit env-flash handle
(`boot_flash`/SPI descriptor) in `env/sunxi_flash.c`; it is not needed for the fixed images and
was not applied to the frozen SPI candidate.

---

## 2. Geometry, GPT validator reconciliation, and real-drive requirement

### 2.1 Layout and CRC verification (both original and fixed images)

128,000,000,000 B = 250,000,000 logical sectors × 512 B:

| Region | LBAs |
| --- | --- |
| protective MBR / primary header | 0 / 1 |
| primary entry array (128 × 128 B = 16,384 B) | 2..33 |
| usable range | 34..249,999,966 (`0x22..0xee6b25e`) |
| backup entry array | 249,999,967..249,999,998 |
| backup header | 249,999,999 |

Measured: primary header CRC stored/calc `0x939c49f1`, primary entries CRC
`0x3b021a5c` (SHA-256 `38f56682…3ff21c`); backup header CRC stored/calc `0xe03800c5`,
alternate LBA 1, backup entries CRC `0x3b021a5c`, **byte-identical to primary**; 28 partitions,
userdata last ends at last usable LBA; no errors/warnings. Evidence:
`logs/nvme-env-audit-20261219/geometry-stockabi-*.{txt,json}` (originals) and
`geometry-stockabi-*-fixed.{txt,json}` (fixed).

### 2.2 Validator bug and fix

`scripts/image_common.py:parse_gpt_header()` applied
`if first_usable < entry_lba + entry_sectors: warn("first_usable_lba … overlaps the primary entry array")`
to **both** headers. For the backup header `entry_lba` is near the end of the disk, so
`34 < 249,999,967+32` always warned. Fix:

- `parse_gpt_header(..., is_backup=False)`: primary keeps the original check; backup checks
  `last_usable >= entry_lba` and `alternate_lba == 1`.
- `parse_gpt_file()` backup validation additionally checks backup header
  `first_usable_lba`, `last_usable_lba`, `disk_guid`, `num_partition_entries`,
  `sizeof_partition_entry` equal the primary, and that the backup entry array is byte-identical
  to the primary entry array.
- New `scripts/check_nvme_gpt_geometry.py` performs an independent direct read-only check
  (stored header CRC vs recomputed with CRC field zeroed, both entry arrays, range overlap).
- SPI validation unchanged: `validate_spi_image.py` on
  `images/spinor-candidate-env-nvme/cubie-a5e-spinor-candidate.img` remains exit 0 with the one
  expected `backup GPT absent (Allwinner SPI-NOR convention)` warning.
- `validate_android_gpt.py` on both original and both fixed images: **OK (0 warnings)**.

### 2.3 Real PM991a before final SSD write (mandatory read-only gate)

Capacity is **not** inferred from the "128 GB" label. After NVMe enumeration (read-only), collect:

```sh
nvme id-ctrl /dev/nvme0n1 -H          # model, serial, firmware, VWC etc.
nvme id-ns  /dev/nvme0n1 -H           # NSZE/NCAP/NUSE, FLBAS, LBAF/LBADS
cat /sys/block/nvme0n1/queue/logical_block_size
cat /sys/block/nvme0n1/size            # 512-byte sectors
blockdev --getsize64 /dev/nvme0n1
sgdisk -p /dev/nvme0n1
```

Acceptance: `logical_block_size == 512` (LBA format 0 / 512e). **Stop if the namespace is 4Kn
(4096 B logical)** — the U-Boot NVMe backend rejects non-512 block sizes and falls back to SPI
NOR, and the GPT/image layout is 512e only. If `size`/capacity differs from 250,000,000 sectors,
rebuild the image with the actual namespace sector count (so the backup GPT sits at the true
last LBA) before any write; never write this 128 GB-profile image to a larger SSD and leave a
non-terminal backup GPT. Current U-Boot has `CONFIG_SYS_64BIT_LBA` unset (2 TiB 512-B limit).

---

## 3. `misc`, A/B slot handling, boot-control HAL, and first boot

### 3.1 Blank misc vs exact U-Boot / HAL (evidence: `logs/nvme-env-audit-20261219/misc-slot-hal-evidence.txt`)

- Blank misc → U-Boot CRC mismatch (`0` vs `0x807077e9`) → `ab_control_default()` sets both
  slots 15/7/0, selects slot A (index 0), decrements A to tries=6, stores CRC-valid BCB on NVMe
  misc. Both slots are eligible; if A is not marked successful within 7 attempts, empty slot B
  is selected.
- Stock boot-control HAL in vendor image:
  `vendor/bin/hw/android.hardware.boot@1.2-service` +
  `vendor/lib64/hw/android.hardware.boot@1.0-impl-1.2.so`. `BootControl::Init()` reads
  `ro.boot.slot_suffix` and finds `/dev/block/by-name/misc` (strings `/dev/block/by-name`,
  `/misc`, `failed to find /misc partition`); `MarkBootSuccessful()` at `0xc9e0` updates the
  2-byte slot metadata with `(old & ~0xE0) | 0x90` → `tries_remaining=1, successful_boot=1`
  (priority preserved), recomputes CRC and writes misc; `SetSlotAsUnbootable()` clears the
  priority nibble. It does not zero tries, so successful slot A remains bootable.
- `androidboot.slot_suffix=_a` is set by U-Boot `sunxi_update_bootcmd()` from misc selection;
  fstab `slotselect` maps system/vendor/product/vendor_dlkm/etc. to `_a`; super LP metadata has
  only `_a` extents (all `_b` logical partitions size 0) and all slot-B GPT partitions are zero.

### 3.2 Explicit fresh misc in fixed images

`patches/android/option-a-v2/nvme-env-audit/misc-fresh-slot-a-b-unbootable.img` (16,777,216 B,
SHA-256 `fe4dcd8d45bfe87f6be7559b2b778ff15e71008f9b136ecb8bb39ada28a10065`), BCB at `0x800`:
suffix `a`, magic `BCAB`, version 1, nb_slot 2, CRC `0xbe6dfacf`; slot A = priority 15,
tries 1, successful 1; slot B = priority 0, tries 0, successful 0 (skipped/unbootable); all
other bytes zero. Generated by `scripts/make_misc_fresh_slot_a.py`. Effect: slot A always
selected, retry count never exhausted, empty slot B never chosen; OTA to B is intentionally
impossible (no slot-B boot chain and vendor signing key unavailable). Slot-A failure recovery:
no automatic B fallback; recovery must use the external microSD/UART route (no `recovery`
partition exists; env `boot_recovery` points to a non-existent `recovery` partition).

### 3.3 First boot, partitions, FBE and KeyMint/Gatekeeper

- `fstab.sun55iw3p1` (stock, unchanged in ramdisk/vendor): `metadata` ext4
  `first_stage_mount,formattable,check`; `treadahead` ext4 same; `media_data` vfat ro
  `first_stage_mount,formattable,check` at `/oem`; `userdata` f2fs
  `check,formattable,latemount,checkpoint=fs,fileencryption=aes-256-xts:aes-256-cts,keydirectory=/metadata/vold/metadata_encryption`;
  `super`/`system`/`vendor`/`product`/`vendor_dlkm`/`system_dlkm` logical `slotselect`,
  AVB hashtree protected.
- `media_data` zero was a real blocker: `fs_mgr_do_format()` supports only ext4/f2fs, vfat
  returns `-EINVAL`; first-stage ignores formattable mount failure but second-stage
  `mount_all /vendor/etc/fstab.sun55iw3p1 --early` in `init.sun55iw3p1.rc:37-42` can return
  needs-recovery and reboot. Fixed by pre-formatting the 16 MiB partition as fresh empty FAT16
  (`mkfs.vfat -F 16 -n OEM`), raw offset `0xFC000000`, SHA-256
  `ad2e069e31d7bf3eb0b198861ad6b14821688845849c8b6d2a8d9dfe106fb678`; `fsck.vfat -n` clean
  (1 file/volume label, 0/8167 clusters); both fixed images hash-match at offset `0xFC000000`.
- `vendor_dlkm` is a logical, slot-selected EROFS first-stage mount (`vendor_dlkm /vendor_dlkm
  erofs ro wait,first_stage_mount,logical,slotselect`); `/vendor/lib/modules` is a symlink to
  `/vendor_dlkm/lib/modules`; `init.gpu.mali.rc` loads `/vendor/lib/modules/mali_kbase.ko` on
  `late-fs`; `init.net.rc` loads network modules from `/vendor_dlkm/lib/modules`. In the fixed
  images the vendor_dlkm EROFS is rebuilt (lz4hc, 18,399,232 B) and its vbmeta_a hashtree
  descriptor updated; module paths preserved. `init.secondmodules.rc` `on init` references
  `sunxi-inno-combophy.ko`/`pcie_sunxi_host.ko` which are built into the stock-ABI kernels
  (absent in vendor_dlkm; harmless insmod failures as on stock).
- `metadata`/`treadahead`/`userdata`/`frp`/`Reserve0`/slot B/frp are zero in the fixed images,
  to be formatted on first boot; `metadata` keys from live microSD were deliberately not copied.
- KeyMint/Gatekeeper: vendor has `android.hardware.security.keymint@2.0-service-aw` and
  `android.hardware.gatekeeper@1.0-service-aw` plus software libraries; live microSD baseline
  with `ro.boot.secure_os_exist=0` proved the software fallback works:
  `AW_keymint_2 : no optee, use software keymint`, `vendor.keymint-default` and
  `vendor.gatekeeper-1-0` running, `/data` mounted as `dm-7` metadata-encrypted. The SPI
  candidate has no OP-TEE item; U-Boot reports `secure_os_exist=0`, so the same software
  path applies. A cold restart with fresh metadata/userdata, key creation/use, Gatekeeper
  enrollment and data unlock remains to be tested on hardware.
- SELinux: stock vendor bootconfig has `androidboot.selinux=enforcing` (live `/proc/bootconfig`
  showed enforcing, overriding vendor cmdline `selinux=1 androidboot.selinux=permissive`);
  vendor ramdisk `sepolicy`, `plat_*_contexts`, file_contexts label `/dev/block/by-name/misc`
  and metadata partitions. No change made; runtime AVC/denials must be checked on target.

---

## 4. fstab / vold audit (remaining blocker)

Extracted stock vendor ramdisk (`/first_stage_ramdisk/fstab.sun55iw3p1`) and stock vendor
partition (`/vendor/etc/fstab.sun55iw3p1`) are byte-identical (SHA-256
`1501c5ac0bcbcf9b75cd1a679593d872ecc2132e062b0fca0a926f2ad90886ac`). Both contain:

```
/devices/platform/*/4020000.sdmmc/mmc_host/mmc*  auto auto defaults voldmanaged=extsd:auto,encryptable=footer
/devices/platform/**/usb*                        auto auto defaults voldmanaged=usb:auto,encryptable=footer
/devices/platform/*/*.pcie*                      auto auto defaults voldmanaged=pcie:auto,encryptable=footer
```

Under Option A NVMe is the Android boot disk (`super`/`userdata`/etc. are all partitions of
the same namespace at `soc@3000000/4800000.pcie`); the broad `pcie` voldmanaged rule lets
vold treat the boot namespace as removable/adoptable media. `patches/android/option-a-v2/system/fstab.sun55iw3p1`
already contains the intended Option A replacement (drops extsd and pcie voldmanaged lines,
adds `/Reserve0`, keeps USB, preserves all mount/encryption/AVB/first-stage flags). It was
**not** applied in the fixed images because:

- the first-stage copy is inside the AVB-covered `vendor_boot_a` ramdisk;
- the second-stage copy and vold's fstab are inside the stock RSA-signed super `vendor`
  EROFS image (`vbmeta_vendor_a` signature key unavailable);
- applying only the ramdisk copy would not stop second-stage vold from reading the vendor copy.

Required final fix: rebuild/overlay vendor ramdisk and vendor partition fstab through the
authorized Android build/overlay process (or full vendor image rebuild + re-signed AVB chain),
then re-run all GPT/AVB/avbtool/provider validations. Boot namespace must be excluded from
`voldmanaged` before production.

---

## 5. Swap script fixes and tests (handoff §3.1)

Files changed:
`patches/android/option-a-v2/nvme-image-stockabi/swap_stockabi_modules.py`,
`build_stockabi_components.py`, `vendor_dlkm_build_wsl.sh`.

1. `ramdisk-modules.json` and `vendor_dlkm-modules.json` values are now converted via
   `wslp()` so WSL python can open them; same conversion added to the rebuilt-modules branch of
   `build_stockabi_components.py`.
2. `run_wsl(script, args, raw_args=())`: the AVB salt hex string is passed unbracketed by
   `wslp()` (previously the salt was converted to `/mnt/c/.../<hex>`).
3. `vendor_dlkm_build_wsl.sh`: original vendor_dlkm is compressed EROFS; added `-zlz4hc`
   (without it the 154 modules expand to ~46 MB and fail the 18,403,328 B limit). The offline
   WSL image has no AOSP `fec` binary, so the footer is built with `--do_not_generate_fec`
   (descriptor `fec_num_roots=0, fec_size=0`; dm-verity still protects the partition; stock FEC
   can be restored by dropping that flag where `fec` exists).

Tests (offline):
- **Swaptest dry run** (`D:\Cubie-A5E-NVMe\tmp\stockabi-swaptest\{ramdisk,vendor_dlkm}`,
  daemon `dw-host`): PASS `DRY_RUN_OK`; 3 ramdisk modules replaced (`axp2101-i2c`,
  `ccu-sun55iw3`, `pinctrl-sun55iw3`), 4 vendor modules replaced (`aic8800_fdrv`,
  `ccu-sun55iw3`, `ohci-pci`, `vin_v4l2`), EROFS 18,395,136 B, tree 151,552 B, fec 0.
  `avbtool verify_image` on `vendor_dlkm-new.img`: footer/NONE vbmeta + sha256 hashtree
  verified (18,395,136 B); new vbmeta_a vendor_dlkm descriptor equals the image descriptor
  (image_size/tree_offset/tree_size/fec/salt/root_digest match). Logs:
  `logs/nvme-env-audit-20261219/swap-script-swaptest-dryrun.log`,
  `swap-swaptest-avbtool-vendor_dlkm.log`; report `records/swap-dryrun-dw-host.json`.
- **Swaptest `--apply`** on a disposable sparse clone
  (`D:\...\tmp\stockabi-swaptest\disposable.raw`, clone verified 10 ranges, 3.60 GiB): PASS
  `APPLIED_OK`; backups created for vendor_boot_a (offset `0xC600000`, 32 MiB),
  vendor_dlkm_a (offset `0x4F600000`, 18,841,600 B, pre-swap stock hash `44821d52…`),
  vbmeta_a (offset `0xF2600000`, 128 KiB); readback hashes equal new components; GPT re-parse
  clean. Disposable copy and backup were deleted after verification. Log:
  `logs/nvme-env-audit-20261219/swap-script-swaptest-apply-disposable.log`; report
  `records/swap-dw-host-20261219-150649.json`. No `--apply` was ever run on the original
  stock-ABI deliverables.
- `scripts/clone_sparse_file.py` bug found and fixed during this work: `query_ranges()` passed
  `(offset,length)` to `ic.merge_ranges()` which expects `(start,end)`, silently dropping
  ranges; fixed to append `(fo, fo+ln)`. Without this fix the clone lost all payload/GPT ranges.
  Verified: clone now copies all 10 ranges (3,869,638,656 B) and is used for the fixed images.

---

## 6. Five-file USB module substitution (handoff §3.4 / parent audit)

### 6.1 Staging provenance and debug-strip

The only build output matching the parent-audit `--trial-usb` verified candidate hashes was
`/home/dinhcap/cubie/stock/out-stock` (built from the public stock-ABI source with stock
config / clang-r450784d; all five have vermagic
`5.15.119-aiot-t527-android13-v1.0 SMP preempt mod_unload modversions aarch64`):

| Module | Raw candidate SHA-256 | Staged stripped SHA-256 | Size raw → stripped |
| --- | --- | --- | --- |
| `ehci-sunxi.ko` | `3b43f583…b4aebc` | `5829fb74…bb5dd` | 507,840 → 54,240 |
| `ohci-hcd.ko` | `bbc76090…deb81` | `817f247c…b658b9` | 687,144 → 85,296 |
| `ohci-sunxi.ko` | `aadc7a48…0ac15` | `650cea6d…07823c` | 469,080 → 48,312 |
| `ohci-pci.ko` | `c862d4a1…022d` | `f72b893c…20c01` | 324,912 → 20,728 |
| `sunxi-hci.ko` | `37c7ddc7…41ea` | `112c50ad…1d5fb` | 626,008 → 104,328 |

The raw modules carry debug sections and cannot fit the fixed 18,841,600-byte vendor_dlkm
partition: EROFS lz4hc with raw five = 19,398,656 B > limit 18,403,328 B (kernel EROFS
supports only LZ4, `CONFIG_EROFS_FS_ZIP`; no ZSTD), whereas `aarch64-linux-gnu-strip
--strip-debug` yields 18,399,232 B ≤ 18,403,328 B. Stripping removes only debug sections;
vermagic/`__versions`/exports are preserved and re-validated. Staging materialized at
`research/artifacts/stock-abi-modules/usb-five/{ramdisk,vendor_dlkm}/` (hashes in
`hashes.txt`): ramdisk gets the four modules `ehci-sunxi`, `ohci-hcd`, `ohci-sunxi`,
`sunxi-hci`; vendor_dlkm gets all five (including `ohci-pci` and the provider `sunxi-hci`,
because stock vendor_dlkm also contains stale copies of the other three that init.secondmodules
loads). This is the narrow five-file substitution, **not** the old broad 13+31 replacement.

### 6.2 Packed-artifact static verification

`parent-audit-20261219/check-stock-providers.py` was run in WSL against the **packed artifacts**
(extracted fixed `vendor_boot_a` ramdisk and extracted fixed `vendor_dlkm` EROFS), with
`--verify-image` checking the raw `Image-*` export table:

| Variant | Packed ramdisk | Early `modules.load` | Packed vendor_dlkm | Exit |
| --- | ---: | ---: | ---: | ---: |
| dw-host | 72/72 | 60/60 | 154/154 | 0 |
| legacy-phy | 72/72 | 60/60 | 154/154 | 0 |

Logs: `logs/nvme-env-audit-20261219/providers-dw-host-fixed.txt`,
`providers-legacy-phy-fixed.txt`; packed module hashes:
`packed-usb-module-hashes.txt`. Remaining same-named byte differences are only six unrelated
modules (`gslX680new`, `gt9xx`, `init-input`, `sunxi-lradc`, `sunxi_usb_udc`, `sunxi_usbc`),
which are ABI-clean. **Static-only limit:** module load order, runtime USB host operation,
signatures (unsigned accepted because `MODULE_SIG_FORCE` unset) and behavior must still be
tested on target. If the module worker later publishes different official staging, re-run the
one-command swap on a disposable copy/new artifact.

---

## 7. Fixed offline candidate images — components, build, validation, hashes

### 7.1 Build procedure (reproducible; originals never modified)

```powershell
# 1) clone original + install env_a / misc / preformatted media_data
python scripts\integrate_nvme_env_into_image.py `
  --source D:\Cubie-A5E-NVMe\images\android13-nvme-128g-stockabi-<v>.raw `
  --env images\nvme-boot\env.fex `
  --misc patches\android\option-a-v2\nvme-env-audit\misc-fresh-slot-a-b-unbootable.img `
  --payload media_data=patches\android\option-a-v2\nvme-env-audit\media_data-fresh-vfat.img `
  --output D:\Cubie-A5E-NVMe\images\android13-nvme-128g-stockabi-<v>-fixed.raw `
  --stage-payload-dir patches\android\option-a-v2\nvme-env-audit\payloads-<v>-fixed `
  --json logs\... --report logs\...
# 2) apply five-file USB substitution in place (backup dir kept beside raw)
$env:MSYS2_ARG_CONV_EXCL='*'
python patches\android\option-a-v2\nvme-image-stockabi\swap_stockabi_modules.py `
  --variant <v> --raw D:\...\...-<v>-fixed.raw `
  --ramdisk-modules-dir research\artifacts\stock-abi-modules\usb-five\ramdisk `
  --vendor-dlkm-modules-dir research\artifacts\stock-abi-modules\usb-five\vendor_dlkm --apply
```

Artifacts: `patches/android/option-a-v2/nvme-env-audit/` (misc, media_data, payloads,
`fixed-components/<v>/`, `fixed-components-hashes.txt`, `final-region-hashes.json`),
`scripts/integrate_nvme_env_into_image.py`, `scripts/make_misc_fresh_slot_a.py`,
`patches/android/option-a-v2/nvme-env-audit/make_media_data_vfat.sh`,
`scripts/check_nvme_gpt_geometry.py`.
Fixed-component hashes:

| Component | dw-host SHA-256 | legacy-phy SHA-256 |
| --- | --- | --- |
| `vendor_ramdisk-fixed.cpio.gz` | `ae4e93ba86ef530e36da7f14db744631dd0b9fd7a6113f6c4590a09f5d4d701a` | `01d3f17ada3b739000d8acd07c75074151f3c0cc0749021e23b1e78a00eaf1cb` |
| `vendor_boot_a-fixed.img` | `c1912eba85d68df269251e2a82717e6e664062924bb145a67385268378cf732f` | `ee00f4d97f517ac26233c7563222d1426322e0132f4d8aad3daa80ae38f4bf4a` |
| `vbmeta_a-fixed.img` | `52ca6a984e4ffdbcb7367b50ff7de17b09ada4ef21db4e8e7b381307c2286738` | `caa2a1abf6087ccb94d6e2a8cfe2141ca45f681e353bc8dc588aa3e25b0b1964` |
| `vendor_dlkm-fixed.img` (both) | `1741f216ee516750b20042e014af8773884d3e146ad97999d82c570b374cdd5b` | same |
| `env_a.img` (256 KiB padded, both) | `8391ac30a558bc22ecdbaaf8169fccc1388948f7f1f737cb435a33ac0a79db8f` | same |
| `misc.img` (both) | `fe4dcd8d45bfe87f6be7559b2b778ff15e71008f9b136ecb8bb39ada28a10065` | same |
| `media_data.img` (both) | `ad2e069e31d7bf3eb0b198861ad6b14821688845849c8b6d2a8d9dfe106fb678` | same |

Per-partition raw readback checks (`final-region-hashes.txt`): env_a `0x4400000` 262,144 B =
`8391ac30…`; boot_a `0x4600000` unchanged stock-ABI; vendor_boot_a `0xC600000` 32 MiB = fixed
hash; init_boot_a `0x10600000` unchanged; misc `0xF1600000` 16 MiB = `fe4dcd8d…`; vbmeta_a
`0xF2600000` 128 KiB = fixed hash; dtbo_a `0xFBC00000` unchanged; media_data `0xFC000000`
16 MiB = `ad2e069e…`; `vendor_dlkm_a` inside super at raw `0x4F600000` 18,841,600 B =
`1741f216…` — all match.

### 7.2 Validation results (fixed images)

- **GPT**: `validate_android_gpt.py` OK 0 warnings; `check_nvme_gpt_geometry.py` OK=True
  (evidence `logs/nvme-env-audit-20261219/gpt-stockabi-*-fixed.*`,
  `geometry-stockabi-*-fixed.*`; backups copied to `images/android13-nvme-128g-stockabi-*-fixed.*`).
- **Region quick**: `verify_nvme_image.py --skip-zero-regions` ALL_OK=True, 28/28 partitions,
  no GPT errors/warnings, relocated AVB footers valid, vbmeta headers valid (dw 83.6 s,
  legacy 78.4 s; logs `region-quick-*-fixed.*`).
- **Region full** (all 28 regions incl. 115.194 GiB zero userdata and 3.5 GiB super):
  dw-host **ALL_OK=True, elapsed 363.4 s, exit 0**; legacy-phy **ALL_OK=True, elapsed
  363.1 s, exit 0**; 28/28 partitions match payload/zero expectations, `super` actual SHA-256
  `c937ace63fc48a96…` equals expected modified super, `gpt_errors=none`, `gpt_warnings=none`,
  relocated AVB footers/vbmeta headers OK. Logs `region-full-*-fixed.{txt,json,log}`, copied
  to `images/android13-nvme-128g-stockabi-*-fixed.region-verify.*`.
  Expected modified super reference used for comparison:
  `super-expected-fixed.img` SHA-256 `c937ace63fc48a9626c024960c38455d97ae03f1fc33c50fd0ca064ea07475d8`
  (stock `super.img` `885c2e7b…` + vendordlkm-fixed at offset `0x3E000000`).
- **AVB chain** (`verify_avb_chain.py` with fixed staged components + expected super):
  both **OVERALL_OK=True**, exit 0; `vbmeta_a` NONE flags 0 rollback 0 loc 0, 2 chain + 15 prop
  + 4 hash + 3 hashtree; chains to stock RSA `vbmeta_system_a`/`vbmeta_vendor_a`; slot-A boot
  footers ok; all five super hashtrees `root_ok=True tree_bytes_ok=True bounds_ok=True`;
  vendor_dlkm `image=18399232 tree=151552 fec=0` (fec_ok None) ok. Logs
  `avb-chain-*-fixed.txt`.
- **`avbtool verify_image`** on partitions extracted from the final raw image + expected super:
  all 7 commands exit 0 per variant (boot 41,938,944 B; vendor_boot 22,059,008 B; init_boot
  2,351,104 B; dtbo 1,568 B; vbmeta_system/vendor RSA + hashtrees; vendor_dlkm 18,399,232 B
  hashtree verified; chain following verifies product 162,455,552, system_dlkm 262,144,
  vendor_dlkm 18,399,232, system 721,113,088, vendor 135,032,832). Logs
  `avbtool-verify-*-fixed.txt`.
- **Packed module provider audit**: both variants 72/72 ramdisk, 60/60 early, 154/154 vendor,
  exit 0 (`providers-*-fixed.txt`).
- **Full-file SHA-256**: see §0 table; `images/android13-nvme-128g-stockabi-*-fixed.sha256`.
- **Original stock-ABI images clean re-hash** (same values as handoff, confirming stopped run
  did not alter them): dw-host `1cca23ae…3477b45` (246.1 s), legacy-phy `b964429e…ffe6a31`
  (245.5 s).

---

## 8. Remaining blockers and dated hardware test checklist (2026-12-19)

### Blockers before production / final SPI deployment

1. **PCIe link training / NVMe enumeration unproven** on the stock-ABI kernels (prior HW runs
   showed root port only, no endpoint/NVMe). Without NVMe enumeration first-stage mount cannot
   find `super`/`metadata`; the fixed images are offline-only.
2. **Real PM991a identity/LBA/capacity unread** (no `/dev/nvme*` yet). Must pass read-only
   `id-ctrl`/`id-ns`/`lsblk`/`blockdev` gate; stop if 4Kn; rebuild for actual `nsze` sector
   count if not 250,000,000 sectors.
3. **Stock fstab/vold `pcie` removable rule** remains in fixed images (both ramdisk and
   AVB-signed vendor fstab). Boot namespace could be claimed by vold; must rebuild/overlay
   vendor ramdisk + vendor partition fstab through authorized Android build or full vendor
   rebuild/re-sign before production.
4. **Unsigned top `vbmeta_a` (Algorithm NONE)** accepted only by non-secure boot reporting path
   (not enforced). A secure/locked bootloader would reject it; vendor private key unavailable.
   Runtime dm-verity/first-stage libavb acceptance of NONE vbmeta is not hardware-tested.
5. **Vendor_dlkm rebuilt without FEC** (`fec_num_roots=0`; `fec` tool absent offline). dm-verity
   tree is valid; restore FEC by rebuilding with AOSP `fec` if required. Vendor_dlkm partition
   contents changed → super LP metadata unchanged, vbmeta_a descriptor updated; no blob hash
   check in LP metadata.
6. **Five-file USB modules are debug-stripped copies** of stock/out-stock build outputs; static
   provider audit passes, but runtime USB host/standby behavior and module signatures/load
   order are untested. If worker adopts different official staging, re-run swap script on a new
   artifact.
7. **Recovery route**: no `recovery` partition; `boot_recovery` references non-existent
   partition; slot-B empty/unbootable; relying on slot A only. Recovery must be external
   microSD/UART. SPI flash packaging is still not flashed/tested.
8. **Hardware first boot & peripherals untested**: fresh metadata/treadahead/userdata format,
   FBE/metadata encryption + KeyMint/Gatekeeper across cold restart, `mali_kbase`/display,
   network, Bluetooth, USB, TFT, thermal, SELinux denials, dm-verity state, storage errors.

### Dated hardware test checklist (target date 2026-12-19+; only after parent authorization)

- [ ] **Read-only link gate**: cold boot diagnostic microSD U-Boot auto/diag; capture UART
      `pcie link up`/Gen speed, endpoint `144d:…`, `nvme0n1`; no SSD writes.
- [ ] **Read-only identity gate**: on a kernel/init with NVMe, run `nvme id-ctrl`, `nvme id-ns`,
      `cat /sys/block/nvme0n1/{size,queue/logical_block_size}`, `blockdev --getsize64`.
      Record model/serial/firmware/NSZE/LBAF/LBADS; require 512 B logical; stop if 4Kn.
      If capacity ≠ 250,000,000 sectors, rebuild image for actual size and re-run validators.
- [ ] **SD-assisted first boot** (before SPI): write fixed candidate only to a disposable
      target/backup; verify boot-to-Android from NVMe, confirm partitions mounted from
      `/dev/block/by-name/*` on NVMe and `super`/`metadata`/`userdata` are `nvme0n1p*`.
- [ ] **GPT/layout live check**: `sgdisk -p`, `lsblk`, confirm backup GPT at true device end,
      primary/backup CRCs, 28 partitions, userdata last; confirm env_a `0xf57c7047`.
- [ ] **First-boot formatting**: confirm `metadata` ext4, `treadahead` ext4, `media_data` FAT16
      mounts `/oem` ro (no recovery reboot), `userdata` f2fs mounted via dm metadata-encrypted
      (`/dev/block/dm-*` on `/data`), no fresh MMC/NVMe/PCIe/fs errors.
- [ ] **Slot/misc**: after boot read `/dev/block/by-name/misc` at 0x800, verify BCB suffix `a`,
      A successful=1/tries=1, B priority0/tries0, CRC; confirm `ro.boot.slot_suffix=_a`,
      `ro.boot.veritymode=enforcing`, `ro.boot.vbmeta.*`; cold restart ≥3 times and confirm
      still slot A (no fallback to B).
- [ ] **KeyMint/Gatekeeper/FBE cold restart**: disposable test data; create/use key and screen
      lock/PIN, reboot, verify unlock and key still usable; confirm software fallback
      (`ro.boot.secure_os_exist=0`, `AW_keymint_2 : no optee, use software keymint`) and no
      KeyMint/Gatekeeper crash loop; verify `/data/vendor/tee` and metadata encryption state.
- [ ] **dm-verity/SELinux**: `adb shell getprop ro.boot.veritymode`, `dmctl`/`verity_update_state`
      logs, `logcat`/`dmesg` for avc/verity errors, `ls -Z /dev/block/by-name/*`,
      `mount | grep -E 'system|vendor|product|vendor_dlkm'`; confirm enforcing (bootconfig wins).
- [ ] **USB five-file runtime**: `lsmod`/`dmesg` confirm `sunxi_hci`, `ehci_sunxi`,
      `ohci_hcd`, `ohci_sunxi`, `ohci_pci` load without CRC errors; test USB host devices
      (keyboard/mouse/storage), ADB USB, and no regression in MMC/SD.
- [ ] **Peripherals/outcome**: graphics + `mali_kbase` loaded and GPU/TFT UI/login working,
      display, Wi-Fi, Bluetooth, thermal (sustained storage load), no fresh PCIe/NVMe/MMC
      errors; record whether original app crash reproduces.
- [ ] **Only after all above pass**: evaluate final SPI candidate (with env in NVMe env_a; SPI
      candidate image unchanged unless rebuilt) under recovery plan; verify cold boot with SD
      absent, UART proof SPI → NVMe → Android, repeated cold restart, recovery path usable.

---

## 9. Evidence index

- Env proof/disassembly: `logs/nvme-env-audit-20261219/env-source-proof.txt`,
  `exact-candidate-*.disasm.txt`, `misc-slot-hal-evidence.txt`.
- Geometry/validator: `scripts/check_nvme_gpt_geometry.py`,
  `logs/nvme-env-audit-20261219/geometry-stockabi-*`, `gpt-stockabi-*`.
- Fixed image build/integrate/swap: `logs/nvme-env-audit-20261219/final-*-integrate.*`,
  `final-*-swap-usb5.log`, `swap-script-swaptest-*`, `swap-usb5-dryrun-dw-host.log`,
  `media_data-*`, `final-region-hashes.txt`.
- Validation: `logs/nvme-env-audit-20261219/region-quick-*-fixed.*`,
  `region-full-*-fixed.*`, `avb-chain-*-fixed.txt`, `avbtool-verify-*-fixed.txt`,
  `avbtool-stage-*-fixed.log`, `providers-*-fixed.txt`, `packed-usb-module-hashes.txt`,
  `super-expected-fixed.sha256.txt`, full hash logs in `logs/.../*.raw.sha256`.
- Components/manifests: `patches/android/option-a-v2/nvme-env-audit/` (including
  `fixed-components-hashes.txt`, `fixed-components/`, `payloads-*-fixed/`, `final-region-hashes.json`),
  `research/artifacts/stock-abi-modules/usb-five/`.
- Records copied under `images/android13-nvme-128g-stockabi-*-fixed.*` (and originals
  `images/android13-nvme-128g-stockabi-*.*`); workspace raw symlinks created.
- Preserved sources: `D:\Cubie-A5E-NVMe\pulled-live\`, original raw images on D:, SPI candidate
  directories under `images/`.
