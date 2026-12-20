# 42 — SD-assisted Android boot from NVMe: stock vs test U-Boot, slot-B vs slot-A bootstrap

Date: 2026-12-19. Scope: **offline source/artifact audit only** — no board, ADB, UART/COM7,
microSD, SPI or SSD action. Sources: `research/src/aw-u-boot-2018` (@ `bb3a845`),
`research/src/aosp-system-core` / `aw-system-core`, WSL `~/cubie/longan/kernel/linux-5.15`,
`patches/uboot/*`, `research/18/20/21/27/30/33/35/39/40`, `D:\...\pulled-live`, and
`logs/slot-b-autoreboot-legacy-v2c-rev1-20261219-162731.txt`.

---

## 0. Bottom line and recommendation

1. **Stock Android microSD U-Boot has no NVMe support.** Source/defconfig
   (`configs/sun55iw3p1_defconfig`: no `CONFIG_NVME`, `CONFIG_PCIE_ALLWINNER_RC`,
   `CONFIG_SUNXI_FLASH_NVME`, `CONFIG_CMD_NVME`, `CONFIG_CMD_PCI`; `drivers/sunxi_flash`
   only SD/eMMC/NAND/SPI-NOR/UFS) and live behavior agree. `drivers/nvme` and `cmd/nvme`
   exist in the tree but are not built; NVMe comes only from patched U-Boot
   (`patches/uboot/0001` PCIe/NVMe + `0004` flush, `0003` SD diagnostic swap, test-AVB
   bypass) used by `images/test-uboot*` and `images/spinor-candidate*`. The exact live
   microSD U-Boot binary (`2018.07-00005-g63500d6`) was never dumped; the stock SPI-NOR
   U-Boot `help` log also has no `pci`/`nvme` commands (`research/27` §1).
2. **Do not use test U-Boot or SPI for the first NVMe proof.** Every microSD test package
   still ships the 77,824 B vendor `boot0_sdcard.bin` (`e9bc1796…`) which produced the
   silent no-UART hang in the Auto2 live run; stock boot0 is 69,632 B (`655a7d27…`).
   Auto3 still includes/writes it and (without `0003`) does not boot from NVMe; keep it
   offline. `images/test-uboot/test-uboot-sd.bin` (`d9d0bf14…`, with `0003`) *would* boot
   Android from NVMe env/boot via microSD U-Boot, but only after the incompatible boot0
   replacement (or an untested stock-boot0 + package-TOC1-only write). SPI candidate
   `spinor-candidate-env-nvme` (`a1017e5a…`) remains gated behind a proven full backup.
3. **Recommended first hardware proof: stock microSD U-Boot + microSD slot-B Android boot
   set while Android storage (super/system/vendor/metadata/userdata/misc/vbmeta) lives on
   NVMe.** Slot A stays 100% stock; slot B gets copies of the exact fixed NVMe slot-A boot
   images plus a custom `env_b` that hardcodes `androidboot.slot_suffix=_a`, and copies of
   the fixed `vbmeta_a`/`vbmeta_system_a`/`vbmeta_vendor_a` in slot-B vbmeta partitions.
   U-Boot loads kernel/ramdisk/DTB from microSD slot B, passes `slot_suffix=_a` (so
   Android naturally selects NVMe `_a`), and Android's first-stage init builds by-name links
   only for NVMe using the fixed DTB's NVMe-only `boot_devices`. A failed B boot costs one
   power cycle: U-Boot decrements B tries to 0 and the next reset boots stock slot A.
4. **Simpler fallback (touches slot A):** replace only microSD slot-A `boot_a`,
   `vendor_boot_a`, `vbmeta_a` with the fixed NVMe images. Natural `_a` works identically;
   `init_boot_a` and `dtbo_a` are already byte-identical. Higher operational risk because
   the recovered card no longer boots standalone until 3 partitions are restored from
   `D:\...\pulled-live` via card reader/raw writer (no full-card raw backup exists).
5. **Two cautions for the exact PM9B1 image:** (a) use **NVMe-only** `boot_devices`, not the
   “dual” DTB — with dual boot_devices the microSD partitions and NVMe partitions share
   names (`super`, `misc`, `metadata`, `userdata`, `vbmeta_a`, …), `symlink()` returns
   `EEXIST`, and the first-enumerated mmc links win (see §2.2). (b) the live PM9B1 success
   so far is with the `v2c-rev1` legacy diagnostic kernel (`logs/slot-b-autoreboot-…162731`:
   `pci_devices=2`, `nvme0=PRESENT`, endpoint `144d:a80b`, 512-byte LBA, 250,069,680
   sectors). The exact raw image ships `boot_a-stockabi-legacy-phy.img` (`d943bf81…`),
   which is a different build and has not yet been run on PM9B1. If it fails to link, use
   `scripts/swap_boot_artifacts_pm9b1.py` with the v2c-rev2 parity kernel/vendor_boot (or
   retest slot-B images built from it) before blaming the NVMe layout.

---

## 1. U-Boot: slot selection, env, and NVMe support

### 1.1 Stock microSD U-Boot (live, `2018.07-00005-g63500d6`)

* **Secure policy:** live `secure enable bit: 0` → `gd->securemode == 0`. `sunxi_android_boot()`
  (`board/sunxi/android/sunxi_android_boot.c:207-225`) only calls
  `android_vbmeta_avb_verify()` in the non-secure branch and **discards its return value**;
  unsigned/modified `boot`/`vendor_boot`/`dtbo` images are accepted (`research/18` §2–3).
  The vbmeta reporting path appends `androidboot.vbmeta.{avb_version,hash_alg,size,digest,
  device_state}` and `androidboot.veritymode` to bootargs.
* **A/B slot selection:** `sunxi_replace_android_ab_system()`
  (`board/sunxi/sys_partition.c:281-310`) calls `ab_select_slot_from_partname("misc")` and
  appends `_a`/`_b` to names in `ab_partition_list` (`bootloader, env, boot, vendor_boot,
  init_boot, dtbo, vbmeta, vbmeta_system, vbmeta_vendor`). `ab_select_slot()`
  (`common/android_ab.c:182-330`) picks highest-priority bootable slot; if the selected
  slot is not `successful_boot`, it decrements `tries_remaining`, writes the CRC-valid BCB
  back to misc, and records `slot_suffix`. `tries_remaining` reaching 0 makes that slot
  unbootable → automatic fallback to the other slot.
* **Env and bootcmd:** `sunxi_update_bootcmd()` (`board/sunxi/board_helper.c:806-851`) maps
  `setargs_nand`→`setargs_mmc` for SD, then sets env `slot_suffix=_b` if misc selects B
  else `_a` (only if `boot_a` exists). Env load uses the A/B alias too: with slot B active
  U-Boot reads **`env_b`** (`env/sunxi_flash.c:321-432` → `sys_partition.c:405`); the live
  slot-B test proved an invalid/zero `env_b` stops at the U-Boot prompt (`research/09` §9.9).
  `setargs_mmc` expands `androidboot.slot_suffix=${slot_suffix}`.
* **NVMe:** stock `sun55iw3p1_defconfig` has no `CONFIG_NVME`/`CONFIG_PCIE_ALLWINNER_RC`/
  `CONFIG_SUNXI_FLASH_NVME`/`CONFIG_CMD_NVME`/`CONFIG_CMD_PCI`; stock
  `drivers/sunxi_flash/sunxi_flash.c` (`sunxi_flash_init_ext` ~line 540) initializes only
  SD/eMMC/NAND/SPI-NOR/UFS via `current_flash`, and has no `sunxi_flash_nvme_*` symbols.
  The NVMe/PCIe backend (`sunxi_flash_nvme_probe`, `sunxi_nvme_desc`, `current_flash`
  swap) exists only in patch `0001-cubie-a5e-uboot-nvme.patch`; `0004` adds flush; `0003`
  allows the swap when booted from `STORAGE_SD` (diagnostic only).
* `patches/uboot/README.md`: production candidate is NOR-only; `0003` is diagnostic-only;
  `CONFIG_SYS_64BIT_LBA` unset (2 TiB limit); NVMe must be 512-byte LBA.

### 1.2 Exact packaged test U-Boot variants (`images/`)

| Package | Raw U-Boot / TOC1 | Build / behavior | SD boot0 | Safe verdict |
| --- | --- | --- | --- | --- |
| `test-uboot/` | `test-uboot-sd.bin` `d9d0bf14…`; `boot_package-sd.bin` `fda60342…` (939,008 B) | `aw-diag` `0001+0003+0004` + test-AVB-bypass; `CONFIG_NVME/CMD_NVME/CMD_PCI/PCIE_ALLWINNER_RC/AW_INNO_COMBOPHY/SUNXI_FLASH_NVME=y`; from SD `0003` swaps `current_flash` to NVMe → env from NVMe `env_a`, `boot_normal` reads NVMe `boot_a` and boots Android. Also `env-sd.fex` (`c20bdecd…`) for SD root. | `boot0_sdcard.bin` `e9bc1796…` 77,824 B | **Not safe on microSD as packaged** (boot0 mismatch); would be the direct NVMe-boot loader if a stock-boot0-compatible package existed. |
| `test-uboot-nvme-diag/` | `test-uboot-nvme-diag.bin` `75f1b3a6…`; TOC1 `7b22fc09…` | Diag bootcmd `pci enum; pci; … nvme scan/info/detail/part`, then `=>`; never `bootm`, no misc writes (`research/27`). | same `e9bc1796…` | Offline/historical only. |
| `test-uboot-nvme-diag-auto3/` | `test-uboot-nvme-diag-auto3.bin` `2c8057b6…`; TOC1 `fbcbfc52…` | `aw-test-spi` + `0001+0004+0005+test-AVB-bypass` (**no `0003`**). Restores stashed primary/backup TOC1 then boot0, probes NVMe, continues Android **from microSD**, not NVMe. Auto/auto2 quarantined; Auto3 offline-only and **not live-ready** (`research/33` §4.2/§7). | same `e9bc1796…` (README, stash/restore) | Do not write to working card; same boot0 hang risk + writes boot0. |
| `spinor-candidate/` | raw `79efe2a1…` (508,050 B), TOC1 `955,392 B`, env `0x190691d1` | Production NVMe U-Boot `0001+0004`, NOR-only (`SSPI` 16 MiB image `aacc2604…`). | SPI boot0 61,440 B | SPI not flashed; no proven full-chip backup/restore. |
| `spinor-candidate-env-nvme/` | same raw `79efe2a1…`; image `a1017e5a…` | Same + validated `env.fex` at `0x120000` (`75d75b1d…`, CRC `0xf57c7047`); TOC1 end-magic/add_sum repaired; validation PASS (`research/20` §4). | SPI boot0 61,440 B | Correct final SPI direction, but hold SPI until SD-assisted NVMe boot proven (audit gate). |

Notes: microSD reserved-area geometry from live card: stock boot0 136 sectors at sector 16,
live primary TOC1 3,264 sectors at sector 32,800 with 4 items (u-boot 1,277,952 B, monitor,
scp, dtb); backup TOC1 region 24,576 all zero; free stash gap 28,672–32,799 (`research/30`
§2). Test TOC1 is only 939,008 B (1,834 sectors) with a different small U-Boot and reference
SPI monitor/scp/dtb. Writing package TOC1 while keeping stock boot0 is untested and would
need a cloned/disposable card and 20 MiB backup first.

---

## 2. Android first-stage init: bootconfig, `boot_devices`, `slot_suffix`

### 2.1 How the final bootconfig is assembled

The `vendor_boot` bootconfig is 177 B, 5 keys, SHA `7fbd7cff…`:
`androidboot.load_modules_parallel=true`, `androidboot.dynamic_partitions=true`,
`androidboot.dynamic_partitions_retrofit=true`, `androidboot.selinux=enforcing`,
`androidboot.dtbo_idx=0,1,2`. It has **no** `boot_devices` and **no** `slot_suffix`.

At `bootm`, U-Boot runs `update_bootargs()` (`board/sunxi/sunxi_bootargs.c:271-380`) and
`update_vendorbootconfig_and_bootgargs()` → `android_image_cmdline_to_vendorbootconfig()`
(`sunxi_bootargs.c:504-589`): every `androidboot.*` token in `bootargs` is appended to the
in-memory vendor bootconfig with `addBootConfigParameters()` (`common/libxbc.c:61-95`),
which has **no duplicate check**, and `bootargs` is rewritten without those tokens.

Linux `lib/bootconfig.c` (`xbc_parse_kv`, line ~627-656 in WSL longan 5.15) rejects a
second `key=value` with the same key: `xbc_parse_error("Value is redefined", ...)`;
`xbc_init()` fails and the **entire bootconfig is discarded** (`init/main.c:457-466`;
`/proc/bootconfig` then yields no androidboot properties, while U-Boot has already stripped
them from cmdline). **Never add `androidboot.slot_suffix` or `boot_devices` to the vendor
bootconfig while U-Boot also supplies it from bootargs.** U-Boot appends `slot_suffix`
(from `setargs_*`), `force_normal_boot`, `mode`, `hardware`, `boot_type`,
`secure_os_exist`, `trustchain`, `drmkey`, `serialno`, `vbmeta.*`/`veritymode`,
`dramfreq`, `dramsize`.

### 2.2 `boot_devices` precedence and the dual-DTB trap

`GetBootDevices()` (`fs_mgr/fs_mgr_fstab.cpp:874-918`, called from
`init/block_dev_initializer.cpp:33`) order:

1. `/proc/bootconfig` key `androidboot.boot_devices` (then `androidboot.boot_device`),
2. `/proc/cmdline` `boot_devices`,
3. DT `/proc/device-tree/firmware/android/boot_devices` (comma-split),
4. `/proc/cmdline` singular `androidboot.boot_device`,
5. fstab fallback `ExtraBootDevices()`.

It reads bootconfig directly (not `ro.boot.boot_devices`). `DeviceHandler::GetBlockDeviceSymlinks()`
(`init/devices.cpp:368-432`) creates global `/dev/block/by-name/<partition>` symlinks
**only if** the device path (e.g. `soc@3000000/4800000.pcie`) is in `boot_devices_`. If
both mmc and PCIe are listed, both microSD and NVMe partitions produce the same names;
the second `symlink()` fails `EEXIST` and the first wins (`devices.cpp:475-481`). Since
microSD is probed before NVMe and both GPTs carry `super`, `misc`, `metadata`,
`userdata`, `vbmeta_a`, etc., a **dual** `boot_devices` DTB can bind `/dev/block/by-name/*`
to the microSD partitions instead of NVMe. Use **NVMe-only**
`soc@3000000/4800000.pcie` (already in the fixed NVMe DTB `45d48378…`/`898fb27d…` and
`vendor_boot_a-fixed.img`) for any microSD-staged Android that mounts NVMe storage.
`research/20` §2's “dual for microSD bootstrap” suggestion is unsafe for full Android
first-stage mounting; dual was fine only for the custom diagnostic init.

### 2.3 `slot_suffix` precedence — and how slot B can still use NVMe `_a`

* U-Boot's partition alias (`boot`→`boot_b`, `env`→`env_b`, `vbmeta`→`vbmeta_b`, …) and
  `env` `slot_suffix` are driven solely by the microSD `misc` BCB.
* Android `fs_mgr_get_slot_suffix()` (`fs_mgr/fs_mgr_slotselect.cpp:48-53`) calls
  `fs_mgr_get_boot_config("slot_suffix")`, order (`fs_mgr/fs_mgr_boot_config.cpp:142-172`):
  1. DT `/proc/device-tree/firmware/android/slot_suffix` (when DT `compatible=="android,firmware"`),
  2. `ro.boot.slot_suffix` property,
  3. `/proc/bootconfig` `androidboot.slot_suffix`,
  4. `/proc/cmdline` `androidboot.slot_suffix`.
* `init` `PropertyInit()` (`init/property_service.cpp:1301-1305`) runs `ProcessKernelDt()`
  → `ProcessKernelCmdline()` → `ProcessBootconfig()`; `ro.*` properties are write-once
  (`PropertySet()` lines 191-195: later sets return “Read-only property was already set”;
  `InitPropertySet()` only logs the error). So a DT `slot_suffix` (or kernel-cmdline
  `androidboot.slot_suffix`) beats a bootconfig `androidboot.slot_suffix`; **bootconfig
  can never override cmdline/DT** for a property.
* For a slot-B boot, U-Boot otherwise expands `androidboot.slot_suffix=${slot_suffix}` to
  `_b`; Android would then look for `super_b`/logical `_b` (empty on NVMe) and `vbmeta_b`.
  Two ways to force `_a` without touching slot A:
  1. **Recommended: custom microSD `env_b`** (loaded only when misc selects B) whose
     `setargs_mmc` hardcodes `androidboot.slot_suffix=_a` instead of
     `${slot_suffix}`. U-Boot still aliases partitions to `_b` (kernel/ramdisk come from
     microSD `boot_b`/`vendor_boot_b`/`init_boot_b`), but bootargs/bootconfig get `_a`
     everywhere; Android sees `_a` with no override/duplicate error.
     (Changing the env `slot_suffix=_a` variable alone is **not** enough:
     `sunxi_update_bootcmd()` overwrites it to `_b` after loading env.)
  2. Uniform alternative: add `/firmware/android/slot_suffix = "_a"` to the DTB inside
     `vendor_boot_b` (keep stock 5-key bootconfig; do not add slot suffix there). Source
     confirms DT wins in `ProcessKernelDt()` and `fs_mgr_get_boot_config()`. Android then
     logs one benign `Init cannot set 'ro.boot.slot_suffix' to '_b'` error.
* **AVB digest coupling (important for slot B):** `AvbHandle::Open()` computes the digest
  of the vbmeta structs it loads from by-name for `slot_suffix` and compares it with the
  bootconfig `androidboot.vbmeta.{size,hash_alg,digest}` reported by U-Boot
  (`fs_mgr/libfs_avb/fs_avb.cpp:106-180, 388-466`). With `ro.boot.verifiedbootstate`
  absent (stock non-secure U-Boot), `IsDeviceUnlocked()` is false
  (`libfs_avb/util.cpp:109-116`), so digest mismatch is fatal. U-Boot computes its digest
  (`sunxi_avb.c:18-31, 51-56, 118-220`) from the **active microSD slot's**
  `vbmeta_b`,`vbmeta_system_b`,`vbmeta_vendor_b`. Therefore put byte-identical copies of
  the NVMe fixed `vbmeta_a`,`vbmeta_system_a`,`vbmeta_vendor_a` into microSD
  `vbmeta_b`,`vbmeta_system_b`,`vbmeta_vendor_b`: U-Boot reports the fixed digest and
  Android recomputes the same digest from NVMe `_a`. Fixed vbmeta sizes are 4,928 +
  1,728 + 1,728 = **8,384 bytes**; SHA-256 digests: legacy-phy
  `697743644ccc0b006b47a079efe0325cf433c6b6a398436a11ec3bc6a8ce9e7f`, dw-host
  `79cb91dc8f1571cf7338b61fd590642ba03b9fbc3d2719eccb32c7aba23a0859`.
  (A DT `verifiedbootstate=orange` would make `allow_verification_error` true and tolerate
  a digest mismatch, but changes security state and is not recommended for this test.)

---

## 3. Option A1 (recommended): slot-B microSD bootstrap, slot A untouched

Precondition: exact PM9B1 raw image written and read-back verified
(`android13-nvme-128g-stockabi-<v>-pm9b1.raw`; legacy-phy SHA
`e97a77d6…88b4b551`, dw-host `83199556…b989d4e`), and the card's slot A is the healthy
recovered stock Android (`boot_a 002b3413…`, `vendor_boot_a e9686353…`, `init_boot_a
c17135b8…`, `dtbo_a 6d4ab22f…`, `vbmeta_a 75427b37…`, `env_a 8eb6ef2d…`, `misc cb5236b6…`).

### 3.1 Exact slot-B files to write (legacy-phy shown; dw-host alternatives in parentheses)

| microSD partition | Payload | Size | SHA-256 |
| --- | --- | ---: | --- |
| `boot_b` | fixed `boot_a` (`patches/.../nvme-image-stockabi/boot_a-stockabi-legacy-phy.img`) | 67,108,864 | `d943bf81a4ac2f43194df3605d042053587028fb2c432bd159926852632ef587` (`313eff2b61d8548ab9dafcbde0dc1b339a11cd4bfee76b9a5e2c649005e0a6a4`) |
| `vendor_boot_b` | fixed `vendor_boot_a` (`nvme-env-audit/fixed-components/legacy-phy/vendor_boot_a-fixed.img`): fixed vendor ramdisk + NVMe-only DTB `45d48378…` + stock 177 B 5-key bootconfig | 33,554,432 | `ee00f4d97f517ac26233c7563222d1426322e0132f4d8aad3daa80ae38f4bf4a` (`c1912eba85d68df269251e2a82717e6e664062924bb145a67385268378cf732f`) |
| `init_boot_b` | stock `init_boot_a` (identical to NVMe `init_boot_a`) | 8,388,608 | `c17135b812d68765fcbd809f33d293ad2d1d1a409fee56338b9626a89e6ba811` |
| `dtbo_b` | stock `dtbo_a` | 2,097,152 | `6d4ab22f96f2a12eabc0650a781847601b1193082098b263d1d16cd906e78721` |
| `vbmeta_b` | fixed `vbmeta_a` (`fixed-components/<v>/vbmeta_a-fixed.img`) | 131,072 | `caa2a1abf6087ccb94d6e2a8cfe2141ca45f681e353bc8dc588aa3e25b0b1964` (`52ca6a984e4ffdbcb7367b50ff7de17b09ada4ef21db4e8e7b381307c2286738`) |
| `vbmeta_system_b` | `nvme-image-stockabi/vbmeta_system_a.img` | 65,536 | `f9201cae4296c7ffd9521efc9c21aa92e9d872978115c7577b11611164281d7f` |
| `vbmeta_vendor_b` | `nvme-image-stockabi/vbmeta_vendor_a.img` | 65,536 | `b98201b85fe1faea0defcf928ee9a449b020256891b363dbaab509496cb9c81c` |
| `env_b` | custom 128 KiB env from `pulled-live/env_a.img` first 128 KiB (CRC `0x878d7f7d`, 31 entries) with `setargs_mmc` token `androidboot.slot_suffix=${slot_suffix}` → `androidboot.slot_suffix=_a`; CRC32 recomputed over bytes `[4:131072]` and placed LE at offset 0; zero/0xff padding to 128 KiB; verify stored==calc and 31 entries | 131,072 written (partition 262,144) | new hash to record in manifest |
| `misc` block at byte `0x800` | 512 B from `scripts/make_misc_slot_b.py` on a fresh full misc image/backup: suffix `b`, A prio14/tries1/succ1, B prio15/tries1/succ0, CRC `0x22fde4e3` pattern (verify CRC in script output) | 512 | write only block at partition offset 2048 |

No `vendor_boot` rebuild is needed with the custom `env_b` route: `vendor_boot_b` is the
existing verified fixed image (AVB hash footer valid, partition name `vendor_boot`).
If the DT `slot_suffix` route is chosen instead, rebuild `vendor_boot_b` from the same
fixed components with the DTB patched to add `/firmware/android/slot_suffix="_a"` (keep
NVMe-only `boot_devices` and 5-key bootconfig unchanged), using the existing
`mkbootimg.py`/`avbtool add_hash_footer` parameters (salt `0f2e092c…`, Algorithm NONE,
fingerprint prop), then verify with `unpack_bootimg.py`, `fdtget` and `avbtool
verify_image`; in that case leave `env_b` as the stock copy.
Do **not** use `test-uboot`/SPI for this test. Do **not** put `slot_suffix` or
`boot_devices` into the vendor bootconfig.

### 3.2 Expected boot chain (legacy-phy)

1. Stock boot0/U-Boot from microSD; `secure enable bit: 0`; `ANDROID: Attempting slot b,
   tries remaining 1` (U-Boot decrements B→0 and stores microSD misc); `Loading
   Environment from SUNXI_FLASH... OK` from `env_b`.
2. DTB read from microSD `vendor_boot_b`; `boot_normal` reads microSD `boot_b` → kernel;
   `vbmeta_b/system_b/vendor_b` from microSD produce `total_size = 8384` and digest
   `69774364…` (legacy).
3. Bootargs/bootconfig carry `androidboot.slot_suffix=_a` (from custom `env_b`), plus
   U-Boot vbmeta/mode/hardware keys; stock 5 keys remain; no duplicate keys → kernel logs
   `Load bootconfig: …`.
4. Kernel 5.15.119 stock-ABI legacy-phy: `inno-combphy 4f00000.phy: Sub System Version:
   0x10000`, `sunxi-pcie 4800000.pcie: PCI host bridge to bus 0000:00`, endpoint
   `0000:01:00.0 [144d:a80b]`, `nvme nvme0: pci function 0000:01:00.0`, `nvme0n1` with 28
   partitions; absence of `Speed change timeout` / `Phy link never came up` /
   `I/O tag ... timeout`.
5. Android first-stage init: `Using Android DT directory /proc/device-tree/firmware/android/`;
   `GetBootDevices()` reads DT `soc@3000000/4800000.pcie`; `/dev/block/by-name/super` →
   `nvme0n1p11`, `by-name/misc` → NVMe `misc`; `super_a` logical partitions created from
   NVMe super; `vbmeta_a` digest matches `androidboot.vbmeta.digest`; dm-verity mounts
   `system_a`/`vendor_a`/`product_a`/`vendor_dlkm_a` from NVMe; fresh `metadata`/`userdata`
   formatted/encrypted on NVMe; Android boots. Verify: `getprop ro.boot.slot_suffix` → `_a`;
   `getprop sys.boot_completed` → `1`; `ls -l /dev/block/by-name/super` → nvme; `mount`
   shows `/dev/block/dm-*` from NVMe; `ro.boot.vbmeta.digest` equals the fixed digest;
   `ro.boot.verifiedbootstate` remains empty (non-secure U-Boot).

### 3.3 Risks (slot B)

* Novel combination (stock U-Boot slot-B boot + NVMe-only Android storage + `_a` suffix
  via custom `env_b`) is source-verified but not hardware-tested. Failure modes are
  contained: U-Boot env bad CRC → prompt (reset returns A); kernel/Android mount failure →
  power cycle, B tries already 0 → stock A boots.
* `env_b` must have valid CRC/length; if invalid, U-Boot drops to prompt with default env
  (recover via reset/power cycle or card reader restoring `env_b`).
* microSD must actually contain `vbmeta_system_b`/`vbmeta_vendor_b` partitions with the
  sizes above (the layout does; fresh check via GPT/`by-name` before writing).
* `fstab`/vold `voldmanaged=pcie:auto` blocker and fresh-data FBE/KeyMint remain from
  `research/35`; first boot formats userdata (do not interrupt).
* PM9B1 link is intermittent on Armbian and exact stock-ABI legacy-phy kernel on PM9B1 is
  untested; if no link in UART, swap `boot_b`/`vbmeta_b` (and corresponding NVMe
  boot_a/vendor_boot_a/vbmeta_a via `scripts/swap_boot_artifacts_pm9b1.py`) to v2c-rev2
  parity legacy set (`boot_b 5c7922fa…`, `vendor_boot_b` rebuilt from parity kernel DTB +
  fixed ramdisk/bootconfig, `vbmeta` matching) or test the exact kernel first with the
  already-proven v2c-rev1 slot-B diag set.
* NVMe I/O timeouts/ASPM seen on Armbian (`research/37`); if Android boots but stalls, try
  kernel args `pcie_aspm=off nvme_core.default_ps_max_latency_us=0` via env/bootargs in a
  follow-up, not by changing slot A.

---

## 4. Option A2 (fallback): microSD slot-A replacement

Replace on the microSD’s **slot A** (misc stays selecting A; slot A stock fallback is lost
until restored):

| Partition | Write (legacy-phy; dw-host alternative) | Restore from `D:\Cubie-A5E-NVMe\pulled-live` |
| --- | --- | --- |
| `boot_a` | `d943bf81…` (`313eff2b…`) | `boot_a.img` `002b3413…` |
| `vendor_boot_a` | `ee00f4d9…` (`c1912eba…`) | `vendor_boot_a.img` `e9686353…` |
| `vbmeta_a` | `caa2a1ab…` (`52ca6a98…`) | `vbmeta_a.img` `75427b37…` |
| `init_boot_a`, `dtbo_a` | **no write**: already byte-identical to fixed `init_boot_a-stock.img` `c17135b8…` / `dtbo_a-stock.img` `6d4ab22f…` | unchanged |

Why it is semantically simpler: misc selects A, U-Boot sets `slot_suffix=_a` naturally,
reads microSD slot-A `boot_a`/`vendor_boot_a`/`init_boot_a`/`dtbo_a`/`vbmeta_a`; fixed
microSD `vbmeta_a` bytes equal NVMe `vbmeta_a` so U-Boot digest matches Android’s NVMe
`vbmeta_a`; NVMe-only DTB sends Android storage to NVMe; no slot-B copies, no `env_b`,
no misc write. `env_a` stays stock.
Risks: modifies the only recovered card’s slot A; if the NVMe boot fails, stock Android
no longer boots from the card until the three partitions are restored via card reader
(raw partition writer at GPT offsets; `win_card_reader_recover.py` only handles the first
20 MiB) or, if Android/ADB is partly up, `dd`. No full 14.4 GiB raw card backup exists
(only first 20 MiB + pulled-live partitions; `userdata`/`treadahead`/`private`/`Reserve0`
were not pulled). Backups needed: fresh hash-verified copies of `boot_a`,
`vendor_boot_a`, `init_boot_a`, `dtbo_a`, `vbmeta_a`, `misc`, `env_a` (pulled-live already
has exact slot-A copies), plus a pre-write hash log; restore by writing the three
partitions back and verifying against pulled-live hashes.

---

## 5. Recommended minimal hardware sequence

1. **Offline preparation (no hardware):** create a package dir (e.g.
   `patches/android/option-a-v2/slot-b-nvme-android/`) with the table in §3.1: copy the
   fixed images, generate custom `env_b.fex` with CRC/entry/byte-diff self-checks, generate
   `misc-block-slot-b.bin` from a full misc image, write `hashes.txt` + manifest; verify
   `fdtget` on `vendor_boot_b` DTB shows `boot_devices = soc@3000000/4800000.pcie` and no
   `slot_suffix` needed; verify bootconfig is the stock 177 B 5-key file and contains no
   `slot_suffix`/`boot_devices`; verify `avbtool verify_image` on `boot_b`, `vendor_boot_b`,
   `init_boot_b`, `dtbo_b`, `vbmeta_b`.
2. **Write NVMe (authorized, from current Armbian microSD):** read-only PM9B1 gate (model
   MZ9L4128HCHQ-00BH1, 250,069,680 sectors, LBA 512), run gated
   `patches/android/option-a-v2/nvme-env-audit/ssh_write_pm9b1.sh` for the exact legacy-phy
   PM9B1 raw (or dw-host variant matching your slot-B files), read-back verify; power off.
   (If using the separate slot-B writer path, use its verified payload instead.)
3. **Prepare Android microSD:** swap in the recovered Android microSD. It should boot stock
   slot A first (healthy). Via ADB root: record slot-A hashes; back up current slot-B
   partitions, `env_b` (256 KiB), full `misc` (16 MiB); push §3.1 files to `/tmp` or
   `/data/local/tmp`; `dd` to `boot_b`, `vendor_boot_b`, `init_boot_b`, `dtbo_b`,
   `vbmeta_b`, `vbmeta_system_b`, `vbmeta_vendor_b`; write 128 KiB `env_b` at offset 0;
   write 512 B slot-B block to `misc` at offset 2048 (`bs=512 seek=4 count=1 conv=notrunc`);
   read back and hash all; confirm slot-A hashes unchanged. (Never touch `boot_a`,
   `vendor_boot_a`, `init_boot_a`, `dtbo_a`, `vbmeta_a`, `env_a`, `super`, `userdata`.)
4. **Cold boot with UART COM7 @115200 capture**; watch §3.2 markers.
5. **Success checks via ADB/UART:** `getprop ro.boot.slot_suffix` = `_a`;
   `getprop sys.boot_completed` = `1`; `ls -l /dev/block/by-name/super` → `/dev/block/...`
   nvme; `mount | grep -E 'system|vendor|data'` uses NVMe-backed dm devices; `dmesg` shows
   `nvme0n1: p1 … p28` and no timeouts; record `/proc/bootconfig`, `/proc/cmdline`,
   `sys/block/nvme0n1` stats, and logcat for FBE/vold issues. If UART shows
   `Failed to parse bootconfig: Value is redefined` → a duplicate key was introduced
   (stop; fix package). If `nvme0` absent → link/kernel issue, not layout.
6. **Failure / rollback:** power cycle once: U-Boot sees B tries 0, skips B, selects A
   (prio14, succ1), rewrites suffix `a`, boots stock microSD Android. If stuck at `=>`
   prompt or misc uncertain: restore the 512 B misc block (offset 2048) from the fresh
   backup via card reader, or on ADB-capable slot A restore via `dd`; restore `env_b`
   (128 KiB original) and slot-B partitions from backups. Slot A needs no restore because
   it was never written. NVMe image is untouched by boot test (Android may write fresh
   `metadata`/`userdata`/misc on NVMe as intended).
7. **Only after this proof:** evaluate test U-Boot from SPI (`spinor-candidate-env-nvme`,
   after full-chip backup/recovery validation) and microSD-free boot; then the remaining
   production blockers (`voldmanaged=pcie:auto`, unsigned `vbmeta_a`, FBE/KeyMint cold
   restart, no slot-B fallback, vendor_dlkm FEC).

---

## 6. Evidence index (key files)

* U-Boot: `research/src/aw-u-boot-2018/board/sunxi/board_helper.c:806-851`;
  `board/sunxi/sys_partition.c:281-310,377-424`; `common/android_ab.c:182-330,337`;
  `board/sunxi/android/sunxi_android_boot.c:35-78,207-225`;
  `board/sunxi/android/sunxi_avb.c:18-31,51-56,118-220`;
  `board/sunxi/sunxi_bootargs.c:271-380,504-589`; `common/libxbc.c:61-95`;
  `configs/sun55iw3p1_defconfig`; `drivers/sunxi_flash/sunxi_flash.c`;
  `patches/uboot/README.md`, `0001`,`0003`,`0004`; `research/18`, `20`, `21`, `27`, `30`, `33`.
* Android: `research/src/aosp-system-core/init/property_service.cpp:191-195,620-628,1241-1282,1301-1305`;
  `init/util.cpp:241-263,452-466`; `init/devices.cpp:368-432,475-481`;
  `init/block_dev_initializer.cpp:33`; `fs_mgr/fs_mgr_boot_config.cpp:119-172`;
  `fs_mgr/fs_mgr_fstab.cpp:874-918`; `fs_mgr/fs_mgr_slotselect.cpp:48-53`;
  `fs_mgr/libfs_avb/fs_avb.cpp:106-180,388-466`; `fs_mgr/libfs_avb/util.cpp:109-116`;
  WSL `~/cubie/longan/kernel/linux-5.15/lib/bootconfig.c:627-656`;
  `~/cubie/longan/kernel/linux-5.15/init/main.c:390-500`.
* Images/reports: `research/39-pm9b1-exact-geometry.md`,
  `research/35-nvme-env-android-audit.md`, `research/24/26-nvme-image-integrated.md`,
  `research/31-stockabi-nvme-image-handoff.md`, `research/40-armbian-parity-v2c-rev2.md`,
  `images/android13-nvme-128g-stockabi-legacy-phy-pm9b1.manifest.json`,
  `patches/android/option-a-v2/nvme-env-audit/fixed-components/`,
  `patches/android/option-a-v2/nvme-image-stockabi/`,
  `logs/slot-b-autoreboot-legacy-v2c-rev1-20261219-162731.txt` (live PM9B1 slot-B diag:
  `nvme0=PRESENT`, endpoint `144d:a80b`, 512 B LBA, 250,069,680 sectors, reboot to A),
  `logs/slot-b-backup-20261219/`, `D:\Cubie-A5E-NVMe\pulled-live\` (slot-A backups),
  `scripts/make_misc_slot_b.py`, `scripts/swap_boot_artifacts_pm9b1.py`.
