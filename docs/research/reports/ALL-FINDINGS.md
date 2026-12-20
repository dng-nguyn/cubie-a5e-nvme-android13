# Cubie A5E — Native SD-Free NVMe Android 13 Boot

## Consolidated Findings

Date: 2026-12-18  
Target: Radxa Cubie A5E, Allwinner A527 (`sun55iw3p1`), Android 13  
Goal: boot Android 13 with **no microSD card**, using onboard 16 MiB SPI NOR for the boot chain and M.2 2230 NVMe for Android storage.

> **Status:** source-level implementation is ready; hardware validation has **not** been performed.  
> **Board safety:** `192.168.1.209` was never modified. No flashing, rebooting, writing, or live probing was performed during this work.

---

## 1. Executive summary

**P0 conclusion: a no-microSD design is technically viable and now has a source-level implementation.**

The three critical questions resolved as follows:

1. **OP-TEE / Keymaster / Gatekeeper / FBE** — no blocker. The A527 OP-TEE binary is **REE FS-only**. Secure files live under **`/data/vendor/tee`** on the Android data filesystem. RPMB is not used. With `/data` and `/metadata` on NVMe, keys and FBE state persist without SD/eMMC.
2. **U-Boot** — the vendor U-Boot 2018.07 can be extended to boot Android from an NVMe GPT. A patch set now adds the required AW block bridge, A527 PCIe RC, INNO combo PHY, NVMe cache/DMA fixes, `sunxi_flash` NVMe backend, DTS nodes, bootargs fixes and PCIe quiesce. The patched tree builds successfully (`u-boot.bin` 507,618 bytes).
3. **Android** — the required first-stage changes are known and patch drafts exist: exact `boot_devices`, built-in PCIe/NVMe, F2FS/FBE fstab, SELinux fallback labels, and Option A/B partition layouts. No fundamental Android storage blocker was found.

The remaining work is **hardware verification and careful flashing**, not architecture discovery.

---

## 2. Hardware / platform baseline

| Item | Finding |
|---|---|
| SoC | Allwinner A527, `sun55iw3p1`, A523 family, 8× Cortex-A55, Mali-G57 MC1 |
| Boot medium | 16 MiB SPI NOR on SPI0/SPIF |
| Data medium | M.2 2230 NVMe via DesignWare PCIe RC at `0x04800000` (`4800000.pcie`), 1 lane, Gen2, INNO combo PHY at `0x04f00000` |
| PCIe power / control | 3.3 V rail on `PL11`; PERST# `PH11`; WAKE `PH12`; GMA340 mux `PB6` (PCIe select, active-high), `PB7` (OE, active-low) |
| Recovery | BootROM FEL + USB OTG; SPI NOR can be programmed via `sunxi-fel` / `fel-spiflash`; SD-card BootROM override remains a bring-up fallback |
| Live board state | `192.168.1.209` was unreachable at all probe attempts (ping, TCP 5555, ADB). No live baseline exists yet. |

### 2.1 Important live-firmware divergence

The user-reported live build (`a527_radxa_a5`, `eng.yw.20250124`) has OP-TEE, FBE, AVB and a `voldmanaged=pcie` entry. The current repo `a527-radxa-a5e` config differs:

- `BOARD_HAS_SECURE_OS := false`
- selected fstab has ext4 `/data` with no FBE/inlinecrypt
- no PCIe voldmanaged entry

Therefore: **do not treat the repo `radxa_a5e` config as the live baseline.** Capture live fstab, `/proc/bootconfig`, `/proc/cmdline`, kernel config, modules and partition layout first, then rebase the patches.

---

## 3. OP-TEE secure storage — the critical result

### 3.1 Binary evidence

Two A527 OP-TEE copies were inspected:

| File | Size | SHA-256 |
|---|---:|---|
| `aw-device-config-a527/bin/optee_sun55iw3p1.bin` | 304,144 | `3b919a601d863bbfc2a445e4a91df30a84b1bac39699daaeef41e8f87c4cee13` |
| `radxa-allwinner-device/bin/optee_sun55iw3p1.bin` | 304,176 | `a4b61f8d85ab24b758e4ce8e44abce20478d3804fc728231554c62ec6fe984f6` |

The binary contains:

- `core/tee/tee_ree_fs.c`
- `core/tee/fs_dirfile.c`
- `dirf.db`
- `ree_fs_*`, `tee_fs_dirfile_*`, `fs_htree`
- the literal string `rpmb fs support not enable`

It does **not** contain:

- `tee_rpmb_fs.c`
- `rpmb_fs_setup`
- `rpmb_fs_parameters`
- `rpmb_read` / `rpmb_write`

Conclusion: **the A527 OP-TEE build uses REE FS, not RPMB.**

### 3.2 Where the data lives

Allwinner Android sepolicy labels:

```text
/data/vendor/tee(/.*)?   u:object_r:tee_data_file:s0
```

There is no `/data/tee` label. The TEE file store is under `/data/vendor/tee`. OP-TEE itself does not need a flash driver: `tee-supplicant` performs RPC file operations in the normal Linux filesystem. On a no-SD design, `/data` is the NVMe `userdata` partition, so TEE objects persist.

### 3.3 Keymaster / KeyMint

The KeyMint TAs contain strings such as:

- `GENERATE KEY AS KEYBLOB MASTER KEY TO DERIVE BLOB AES KEY`
- `chipid`
- `AwWrapper.cpp`
- `Error deriving master key`

The key-blob master key is derived internally from device identity (chip ID / HUK path). Android keystore stores the resulting key blobs in `/data/misc/keystore`. Those persist with `/data` on NVMe.

If `ro.boot.secure_os_exist=0`, the AW KeyMint HAL falls back to AOSP software KeyMint. Keys still persist in `/data/misc/keystore`, but without hardware-backed security.

### 3.4 Gatekeeper

The Gatekeeper TA explicitly uses a TEE persistent object:

```text
gatekeeper_password_storage_object
tee read length err
tee write err
secure storage corrupt
```

With REE FS, this object lives under `/data/vendor/tee`. Lock-screen credentials persist with `/data` on NVMe.

### 3.5 FBE / metadata

The reported live fstab uses:

```text
/data f2fs ... inlinecrypt ... fileencryption=aes-256-xts:aes-256-cts,keydirectory=/metadata/vold/metadata_encryption
```

Boot chain:

1. `/metadata` first-stage mount from NVMe
2. KeyMint starts (TEE or software)
3. vold reads the wrapped `/data` master key from `/metadata/vold/metadata_encryption`
4. KeyMint unwraps it
5. `/data` mounts
6. `tee-supplicant` can access `/data/vendor/tee`

No step requires SD/eMMC. The hard requirement is that both `metadata` and `userdata` resolve to NVMe.

### 3.6 RPMB ruling

RPMB is not in use:

- no RPMB FS in the A527 OP-TEE binary
- no `rpmb_key` in `keybox_list` (live env has `hdcpkey,widevine`)
- no eMMC RPMB partition on an SD-only board
- Allwinner RPMB would require eMMC plus a special RPMB-enabled OP-TEE binary

### 3.7 U-Boot secure storage is different

Allwinner U-Boot's `sunxi_secure_storage` / `sprite_secstorage.c` is a raw-flash item store (unlock flags, Widevine/HDCP, etc.). It is **not** OP-TEE storage. On SPI NOR its read/write functions are stubs returning `-1`. This does not block Android boot; A/B falls back to `misc`. It may affect fastboot unlock persistence and HDCP/Widevine keys.

### 3.8 P0 / P1 conclusion

**P0: GO.** No OP-TEE storage blocker, provided live `/data` and `/metadata` are NVMe-backed.

**P1 live checks:**

- `ro.boot.secure_os_exist = 1`
- `tee_supplicant` and KeyMint/Gatekeeper TAs present
- `/data/vendor/tee` exists on NVMe
- `/metadata/vold/metadata_encryption` is first-stage on NVMe
- no RPMB activity
- create test key → reboot → key still usable

---

## 4. U-Boot 2018.07 findings

### 4.1 Storage architecture

- `include/spare_head.h`: `STORAGE_NOR = 3`; there is no `STORAGE_NVME`. The ROM boot source stays SPI NOR.
- `sunxi_flash_boot_init()` binds `STORAGE_NOR` to `sunxi_spinor_desc`.
- `sunxi_flash_read/write/phyread/size` dispatch through `current_flash`.
- `sunxi_flash` legacy block device uses 512-byte sectors; `sunxi_block_read()` uses `sunxi_flash_read` for NOR.
- `sunxi_partition_get_info()` uses `blk_get_devnum_by_typename("sunxi_flash", 0)` and `part_get_info()`.
- `logic_offset = 0` for `STORAGE_NOR`.

**Key consequence:** if `current_flash` is swapped to an NVMe `sunxi_flash_desc` with 512-byte sectors, the existing partition/AVB/boot-image code automatically reads the NVMe GPT. No changes to `sys_partition.c`, `sunxi_avb.c`, `android_ab.c` or `image-android.c` are needed for the normal read path.

### 4.2 GPT, AVB and A/B

- A standard GPT with protective MBR and exact partition names parses through `part_get_info()`.
- Allwinner MBR magic `"softw411"` is absent on a standard GPT; `gd->lockflag` stays 0 (not `SUNXI_UNLOCKED=0xA5`), so secure builds take the locked/green path unless another mechanism sets it.
- `sunxi_avb` reads `vbmeta`, `vbmeta_system`, `vbmeta_vendor` and boot partitions via `sunxi_flash_read`.
- `common/avb_verify.c` rollback read always returns 0; rollback is already unenforced. Moving to NVMe does not add a new rollback-storage dependency.
- `android_ab` reads `misc` through `sunxi_flash`; secure-storage override is optional and falls back to `misc` when SPI NOR returns `-1`.
- Android 13 `boot` / `init_boot` / `vendor_boot` / `dtbo` handling already exists in `common/image-android.c`.

### 4.3 Why the port is more than three files

`aw-u-boot-2018` builds with `CONFIG_BLK=n` (legacy block devices). NVMe is a driver-model block device. Radxa solves this with an `AW_BLK` compatibility layer. Without it, `CONFIG_NVME=y` cannot work.

Required port:

- `AW_BLK` legacy/DM block bridge (`blk_sunxi.c`, `blk_legacy.c`, `include/blk.h`, Kconfig/Makefile)
- NVMe cache/DMA fixes
- A527 PCIe RC + INNO combo PHY
- `sunxi_flash` NVMe backend/hook
- DTS `combophy@4f00000` / `pcie@4800000`
- PCIe quiesce before Linux
- bootargs/partition-name fixes
- new defconfig

### 4.4 Patch set and validation

**Files:**

- `patches/uboot/0001-cubie-a5e-uboot-nvme.patch` (125,898 bytes)
- `patches/uboot/0002-device-uboot-board-pcie.patch` (423 bytes)
- `patches/uboot/nvme_blk.c` (4,508 bytes)
- `scripts/apply_uboot_integration.py`

**Validation:**

- `git apply --check` passes on clean trees.
- WSL Debian build:
  - `sun55iw3p1_android_nor_nvme_defconfig` → success
  - full build with `KCFLAGS=-Wno-error` → **exit 0**
  - `u-boot.bin` = **507,618 bytes**
  - new objects compile cleanly
  - DTS reports `status = "okay"` for PCIe and combo PHY
  - required symbols present: `sunxi_nvme_desc`, `sunxi_flash_nvme_probe`, `sunxi_flash_is_nvme`, `sunxi_pcie_exit`, `aw_blk_dread`

`-Wno-error` is needed only because unrelated legacy code hits GCC 14 `-Werror=array-bounds`; the new files are clean.

### 4.5 U-Boot gaps / unverified items

1. GMA340 `PB6`/`PB7` polarity and necessity — source-level only; not run on hardware.
2. `PH11` PERST polarity — 5.15 DTS says active-high, 6.6 says active-low. Current U-Boot assumes active-high.
3. PMIC/rail sequencing — PL11 is driven by `CONFIG_PCIE_POWER_GPIO`; AXP2202 rails must already be up from boot0.
4. Runtime PCIe link training / NVMe enumeration — compiled, not exercised.
5. NVMe backend accepts only 512-byte LBA namespaces; 4Kn falls back to SPI NOR. 32-bit sector count limits to ~2 TiB.
6. `sunxi_flash_nvme_exit()` is a no-op; PCIe quiesce is done by `board_quiesce_devices()` → `sunxi_pcie_exit()`.
7. Fastboot/product mode (`WORK_MODE_PRODUCT`) is not covered by the NVMe swap.
8. NVMe partition erase returns `-1`; fastboot erase may fail.
9. AVB rollback remains unenforced; only the header field byteswap bug was fixed.
10. SPI NOR secure storage remains a stub.
11. `CONFIG_DM=y`, `CONFIG_PHY=y`, `CONFIG_AW_BLK=y` are mandatory; Radxa's minimal defconfig omits some.

---

## 5. SPI NOR image findings

### 5.1 Reference image layout

File: `cubie_a5e_spi_nor_raw_050624.img`  
Size: 16,777,216 bytes  
SHA-256: `79368c267e3dbdce4ed90c3b406af5be8d8fb2eafcf721770af3ebec699f5f54`

| Range | Content |
|---|---|
| `0x000000–0x00F000` | `boot0` eGON.BT0, 60 KiB |
| `0x010000–0x0F8000` | TOC1 `sunxi-package`, `valid_len = 0xE8000` (928 KiB) |
| `↳ 0x010800` | `u-boot` — U-Boot 2018.07, 496 KiB |
| `↳ 0x08C800` | `monitor` — TF-A BL31 v2.5 only, 80.9 KiB |
| `↳ 0x0A0C00` | `scp` — ~97 KiB payload |
| `↳ 0x0CD000` | `dtb` — `radxa,cubie-a5e`, 161 KiB |
| `0x0FC000` | GPT (LBA 0 at physical `0xFC000`, matching `CONFIG_SPINOR_LOGICAL_OFFSET=2016`) |
| `0x100000–0x120000` | `boot-resource`, erased |
| `0x120000–0x140000` | `env`, 128 KiB, CRC valid, 27 vars |
| `0x140000–0xDB3BE6` | Android boot.img v2, 12.45 MiB |
| `0xDB4000–0x1000000` | 2.30 MiB high-entropy unidentified blob |

### 5.2 Critical image findings

- **No OP-TEE OS in the image.** `monitor` is BL31 only. `secureos_exist = 0`. `boot_package_nor.cfg` lists only `u-boot`, `monitor`, `dtb`; only `dragon_toc_android.cfg` includes `optee`. A final no-SD build must **explicitly add OP-TEE** to the NOR package, or use the secure TOC1 path.
- **The on-flash GPT is inconsistent:** `boot` claims 23.44 MiB and `rootfs`/`UDISK` extend past 16 MiB. U-Boot still boots because it reads the boot-image header size, not the whole partition.
- **DT `boot_devices` is truncated** to `soc@3000000/4020000.sdmmc,soc@3000000/4022000.sdmmc,soc@3000000` — the PCIe/NVMe path is missing. This is a concrete patch item.
- **The image is effectively full:** only ~16 KiB + ~140 KiB erased, plus padding. Moving `boot.img` and the tail to NVMe frees ~14.5 MiB, enough for U-Boot + BL31 + SCP + OP-TEE + DTB.
- **Boot package budget:** TOC1 is 1,888 sectors = **966,656 bytes**. The reference package is 950,272 bytes, leaving only **16,384 bytes** of headroom. Any larger U-Boot/OP-TEE/SCP package must be measured; exceeding 966,656 bytes truncates/corrupts the package.
- **boot0 budget:** 124 sectors = 63,488 bytes; reference boot0 is 61,440 bytes, leaving 2,048 bytes.

### 5.3 Proposed SPI layout for Option A

| Range (suggested) | Content |
|---|---|
| `0x000000–0x010000` | boot0 + boot_param |
| `0x010000–0x200000` | TOC1: U-Boot + BL31 + SCP + **OP-TEE** + DTB |
| `0x200000–0x220000` | U-Boot env |
| `0x220000–0x230000` | GPT (adjust `CONFIG_SPINOR_LOGICAL_OFFSET` / DT `nor_map` if moved) |
| `0x230000–0x1000000` | optional recovery boot.img / spare |

The exact offsets are flexible; the important points are: reserve room for OP-TEE, keep GPT logical base consistent with `CONFIG_SPINOR_LOGICAL_OFFSET`, and never place a 23 MiB `boot` partition on a 16 MiB chip.

### 5.4 Rock3A comparison

The Rock3A SPI+NVMe Android image is an `SSFW/RKFW/RKAF` update container, not a raw GPT. Its loader `RKAF #1` contains a FIT with **ATF/OP-TEE/U-Boot/MCU**; Android images are in `RKAF #2`; NVMe GPT comes from `parameter.txt` with the first partition at 4 MiB. Lessons:

- Keep the SPI bootloader small; put Android partitions on NVMe.
- Include OP-TEE explicitly in the boot container.
- Add the PCIe controller to `androidboot.boot_devices` (Rockchip uses `3c0800000.pcie`).
- Leave a reserved gap at the front of the NVMe disk.
- Keep maskrom/FEL recovery.
- AVB/verity can be retained with NVMe.

---

## 6. Android 13 findings

### 6.1 `boot_devices` is mandatory

AOSP `GetBootDevices()` (`fs_mgr_fstab.cpp:874-917`) determines which block devices get global `/dev/block/by-name/*` links. Priority:

1. bootconfig `androidboot.boot_devices`
2. kernel cmdline `androidboot.boot_devices`
3. DT `/firmware/android/boot_devices`
4. singular `androidboot.boot_device`
5. fstab `<type>/<device>` fallback (does not handle `/dev/block/by-name/...`)

The repo fstab uses only `/dev/block/by-name/*`. Without `boot_devices`, no global by-name links are created and first-stage mount fails.

### 6.2 Exact NVMe platform path

For NVMe behind the A527 PCIe RC, the sysfs path is:

```text
/sys/devices/platform/soc@3000000/4800000.pcie/pci0000:00/0000:00:00.0/nvme/nvme0/nvme0n1/nvme0n1pN
```

`FindPlatformDevice()` walks to the platform ancestor `4800000.pcie`, strips `/devices/platform/`, and yields:

```text
soc@3000000/4800000.pcie
```

Do **not** use the PCI address (`pci0000:00/...`) — the platform path wins.

### 6.3 Required values

| Option | `androidboot.boot_devices` |
|---|---|
| Option A — no SD | `soc@3000000/4800000.pcie` |
| Option B1 — SD bootstrap + NVMe `/data` | `soc@3000000/4020000.sdmmc,soc@3000000/4800000.pcie` |

Add it in **one** place only:

- preferred: `BOARD_BOOTCONFIG += androidboot.boot_devices=...`
- alternative: U-Boot `env.cfg` `setargs_*`

Do **not** apply both. U-Boot moves `androidboot.*` cmdline keys into bootconfig; a duplicate key is rejected by Linux bootconfig (`Value is redefined`) and may discard the whole bootconfig.

### 6.4 Kernel PCIe/NVMe timing

Current `android13_arm64_defconfig` has:

- `CONFIG_AW_PCIE_RC=m`
- `CONFIG_AW_INNO_COMBOPHY=m`
- `CONFIG_PHY_SUNXI_PLAT=m`
- `CONFIG_BLK_DEV_NVME` absent

`init.secondmodules.rc` loads `sunxi-inno-combophy.ko` and `pcie_sunxi_host.ko` in **second-stage `on init`**, after first-stage mount. Option A requires PCIe/PHY/NVMe before first-stage mount.

Required:

```text
CONFIG_AW_PCIE_RC=y
CONFIG_AW_INNO_COMBOPHY=y
CONFIG_PHY_SUNXI_PLAT=y
CONFIG_BLK_DEV_NVME=y
```

Rebuild `bImage` and replace `$(PRODUCT_PREBUILT_PATH)/bImage`.

### 6.5 fstab / FBE

Repo `a527-radxa-a5e/device-common.mk` selects `for_Reserve0/fstab.sun55iw3p1`, which has ext4 `/data` with no FBE/inlinecrypt. `BOARD_HAS_FILE_ENCRYPT := true` has no effect because the selected fstab has no `fileencryption=`.

The new device-specific fstab uses:

- F2FS `/data`
- `inlinecrypt`
- `fileencryption=aes-256-xts:aes-256-cts`
- `keydirectory=/metadata/vold/metadata_encryption`
- `checkpoint=fs`

Fallback ladder:

1. keep inlinecrypt if `CONFIG_BLK_INLINE_ENCRYPTION_FALLBACK=y`
2. otherwise remove `inlinecrypt`
3. if metadata key handling fails, remove `keydirectory=`
4. if KeyMint/FBE is unusable, remove `fileencryption=` and use the ext4/no-FBE fallback

### 6.6 SELinux / ueventd

`aw-common/sepolicy/vendor/file_contexts` labels by-name links but has no `/dev/block/nvme*` rule. Add defensive labels:

```text
/dev/block/nvme[0-9]+n[0-9]+        u:object_r:block_device:s0
/dev/block/nvme[0-9]+n[0-9]+p[0-9]+ u:object_r:block_device:s0
```

By-name labels remain more specific and win for Android partitions. No `ueventd.rc` change is required for mounting. Do **not** add a broad `voldmanaged=pcie` rule for the same NVMe that holds `/data`/`super`; vold would treat the boot disk as removable storage.

### 6.7 Option A — no SD

1. `BOARD_BOOTCONFIG += androidboot.boot_devices=soc@3000000/4800000.pcie`
2. New F2FS/FBE fstab; remove SD `voldmanaged` line; point `CONFIG_AW_FSTAB_TEMPLATE` at it.
3. Build PCIe/PHY/NVMe into the kernel.
4. Add NVMe SELinux fallback labels.
5. Use U-Boot NVMe backend.
6. `UDISK` becomes GPT `userdata` via `CONFIG_LAST_PARTITION_NAME="userdata"`.
7. A/B, `misc`, `super`, `vbmeta*` all live on NVMe; update_engine and U-Boot slot logic both need NVMe.

### 6.8 Option B1 — SD bootstrap + NVMe `/data`

1. Dual `boot_devices` value.
2. New fstab; `/data` on NVMe, `/metadata` stays on SD.
3. Avoid duplicate `userdata`: rename SD `UDISK` → `sd_data`, or set U-Boot `CONFIG_LAST_PARTITION_NAME="sd_data"`.
4. Create NVMe GPT with one `userdata` partition.
5. Build PCIe/NVMe in (recommended for recovery); otherwise add modules to recovery.
6. OTA/A-B: boot slots, `misc`, `super`, `vbmeta*` stay on SD; `update_engine` uses NVMe `/data` for Virtual A/B COW. U-Boot `erase_userdata` targets SD `CONFIG_LAST_PARTITION_NAME`; Android fastboot HAL erases NVMe `userdata`.

### 6.9 Option B2 — super + data on NVMe, boot slots on SD

Documented but higher risk: first-stage and recovery need NVMe; U-Boot still boots from SD; `misc` stays on SD. Requires built-in PCIe/NVMe like Option A.

---

## 7. Alternatives comparison

| Option | Standalone | No SD | OP-TEE/AVB | Complexity | Verdict |
|---|---|---|---|---|---|
| **A. SPI NOR U-Boot → NVMe** | Yes | Yes | Keeps vendor OP-TEE (REE FS on NVMe), AVB | High | **Primary** |
| B. eMMC bootstrap + NVMe data | Yes | Yes (uses eMMC) | Native vendor eMMC/OP-TEE path | Medium | Fallback if eMMC populated; not SPI-only |
| C. Mainline U-Boot + vendor OP-TEE | Yes | Yes | Poor/risky; vendor AVB/OP-TEE flow must be recreated | High | Later cleanup only |
| D. USB boot / FEL every boot | No | Yes | N/A | Medium | Bring-up/recovery only |
| E. FEL host-assisted SPI flash | No | Yes | N/A | Low | Recommended recovery |

**Best standalone no-SD path: Option A.** It is the only true SPI+NVMe option, keeps the vendor Android/AVB flow, and has direct proof in Radxa A527 Linux and Rock3A Android.

---

## 8. Implementation artifacts

### 8.1 Research

- `research/02-uboot-source-audit.md`
- `research/03-optee-storage.md`
- `research/04-local-images-and-alternatives.md`
- `research/05-android-init-storage.md`
- `research/09-hardware-validation-plan.md` — live baseline, SSD requirements, PCIe bring-up, pre-SPI go/no-go gate
- `findings/00-session-log.md`
- `findings/01-host-environment.md`
- `findings/02-source-audit.md`

### 8.2 U-Boot patches

- `patches/uboot/0001-cubie-a5e-uboot-nvme.patch`
- `patches/uboot/0002-device-uboot-board-pcie.patch`
- `patches/uboot/nvme_blk.c`
- `patches/uboot/README.md`
- `scripts/apply_uboot_integration.py`

### 8.3 Android patches

- `patches/android/option-a/`
- `patches/android/option-b/`
- `patches/android/fallback/`
- `patches/android/README.md`
- `scripts/make_android_patches.py`

All 11 unified diffs pass `git apply --check -p4` against the local clones.

### 8.4 Images / tooling

- `scripts/analyze_images_final.py`
- `logs/image-cubie-spi-analysis.txt`
- `logs/image-rock3a-analysis.txt`
- `logs/image-local-tools-scan.txt`
- `logs/optee-a527-binary-evidence.txt`
- `logs/optee-ta-storage-strings.txt`
- `logs/optee-boot-and-sepolicy-evidence.txt`
- `logs/optee-live-probe-commands.txt`
- `logs/live-baseline-adb-01.txt`, `logs/live-baseline-adb-02-pcie.txt`,
  `logs/live-baseline-adb-03-pci2.txt`, `logs/live-baseline-adb-04-pci3.txt` —
  read-only live baseline, empty M.2 slot
- `logs/live-probe-readonly-final/probe.log` — automated read-only probe output
- `logs/pm991a-android-root-cause.txt`, `logs/live-baseline-ssd-pm991a-summary.txt`,
  `logs/live-baseline-ssd-pm991a-0*.txt` — PM991/PM991a 128 GB populated-slot
  failure on Android; root cause is the legacy `mac340` mux/OE DTS plus missing
  combophy reset/pcie1v8, not hardware (drive works on Armbian)

---

## 9. Remaining risks / unverified items

### 9.1 Hardware

- GMA340 `PB6`/`PB7` polarity and necessity.
- `PH11` PERST polarity: 5.15 DTS active-high vs 6.6 active-low.
- PL11 3.3 V rail / AXP2202 sequencing.
- NVMe 512-byte LBA requirement (4Kn unsupported by the current backend).
- PCIe link training, Gen2, and U-Boot→Linux handoff on real A527 hardware.

### 9.2 U-Boot

- Runtime `pci_init()` / `nvme_scan_namespace()` not exercised.
- Fastboot/product mode and NVMe erase not implemented.
- AVB rollback remains unenforced.
- SPI NOR secure storage remains a stub.
- Standard GPT leaves `gd->lockflag=0`; verify locked/green behavior.
- `CONFIG_DM=y`, `CONFIG_PHY=y`, `CONFIG_AW_BLK=y` must be present.

### 9.3 Android / live firmware

- Live firmware differs from repo config (OP-TEE/FBE/AVB/pcie voldmanaged).
- `/data` and `/metadata` must both be NVMe.
- `tee_supplicant` and KeyMint/Gatekeeper TAs must be packaged if `secure_os_exist=1`.
- Duplicate `androidboot.boot_devices` keys must be avoided.
- `voldmanaged=pcie` must not target the Android boot NVMe.
- Recovery must see NVMe or OTA/factory reset will fail.

### 9.4 SPI NOR

- boot_package budget is 966,656 bytes; reference package uses 950,272, leaving 16,384.
- OP-TEE is absent from the current NOR package and must be added.
- The reference GPT is inconsistent; the final GPT must be rebuilt.
- Keep a verified SPI NOR backup and FEL recovery before writing.

---

## 10. Live verification checklist (read-only)

Run only when `192.168.1.209` is reachable and explicitly approved. Do not mutate state.

```sh
getprop ro.boot.secure_os_exist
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
ps -A | grep -iE 'tee_supplicant|keymaster|keymint|gatekeeper'
ls -la /data/vendor/tee /data/tee 2>&1
cat /proc/config.gz | gunzip | grep -E 'BLK_INLINE|FS_ENCRYPTION|NVME|PCIE|AW_PCIE|INNO|OPTEE|DM_DEFAULT_KEY'
dmesg | grep -iE 'optee|tee|rpmb|keymaster|gatekeeper|pcie|nvme|combphy'
logcat -d -b all | grep -iE 'optee|tee_supplicant|keymaster|keymint|gatekeeper|rpmb' | tail -n 200
```

Interpretation:

- `secure_os_exist=1` + `tee_supplicant` + `/data/vendor/tee` on NVMe → REE FS confirmed; no-SD viable.
- `secure_os_exist=0` → software KeyMint/Gatekeeper; key persistence still works on `/data`, but no hardware backing.
- `/data/vendor/tee` on `mmcblk*` → move `/data` to NVMe.
- Any RPMB/eMMC activity → stop and re-evaluate.

Optional non-destructive persistence test: create a test key → reboot → confirm usable. Do not delete `/data/vendor/tee` or `/data/misc/keystore`.

---

## 11. Recommended next sequence

1. **Capture live read-only baseline** when the board is free:
   - bootconfig, cmdline, fstab, mounts, block devices, modules, kernel config, OP-TEE status.
2. **Confirm hardware details:**
   - eMMC population (optional fallback path)
   - GMA340/PH11/PL11 polarity and rail sequencing
   - NVMe namespace LBA size (must be 512)
3. **Rebase Android patches** on the live fstab/config; do not overwrite live files blindly.
4. **Build the full Android `boot_package_nor`** with OP-TEE included; measure against 966,656 bytes.
5. **Prepare recovery:**
   - full 16 MiB SPI NOR backup with SHA-256
   - verified microSD override
   - verified FEL / `sunxi-fel` path
6. **Bench-test U-Boot on microSD first** (if possible) to validate PCIe/NVMe and handoff before writing SPI.
7. **Flash SPI NOR only after all gates pass**, then boot with the SD slot empty.
8. **Run acceptance tests:** cold boots, warm reboots, FBE/Keymaster persistence, TFT/game load, thermal soak, power-cut tests.

---

## 12. Bottom line

**No-SD Android 13 on the Cubie A5E is feasible.** The previously feared OP-TEE/RPMB blocker is resolved: A527 OP-TEE is REE FS-only and stores under `/data/vendor/tee`, so NVMe-backed `/data` is sufficient. The U-Boot patch set now builds, and the Android-side edits are drafted and apply-checked.

The project is at the **hardware validation and packaging** stage. Nothing should be flashed until the live baseline is captured, the SPI NOR backup and FEL recovery are verified, and the final boot package (including OP-TEE) fits the 16 MiB layout.