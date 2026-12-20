# U-Boot build, NVMe durability, and SPI candidate package

Date: 2026-12-18
Scope: host-side clean rebuild and packaging. The board at `192.168.1.209`
was only inspected read-only over ADB; no SPI/NVMe writes and no reboot were
performed.

## 1. Inputs and clean-tree validation

Source trees (clean clones under WSL Debian):

* `aw-u-boot-2018` @ `bb3a8452e9af4e49c6acb1a8a3c04220acf85e05`
* `aw-device-config-a527` @ `7f845e6169bac0126a5e63b0e82922e8e38ef8f9`
* reference SPI image: `C:\Users\Admin\Downloads\cubie_a5e_spi_nor_raw_050624.img`
  (16 MiB, sha256 `79368c267e3dbdce4ed90c3b406af5be8d8fb2eafcf721770af3ebec699f5f54`)

Patch checks against clean trees:

| check | result |
|---|---|
| `git apply --check patches/uboot/0001-cubie-a5e-uboot-nvme.patch` on clean `aw-u-boot-2018` | pass (RC=0) |
| `git apply --check patches/uboot/0002-device-uboot-board-pcie.patch` on clean `aw-device-config-a527` | pass (RC=0) |
| `git apply --check patches/uboot/0003-diagnostic-nvme-from-sd.patch` on 0001-patched tree | pass (RC=0) |
| `git apply --check patches/uboot/0004-nvme-durability.patch` on 0001-patched tree | pass (RC=0) |

`0001` and `0002` were applied directly with `git apply`; `0004` was added to
the production tree and `0003` only to the diagnostic tree.

## 2. Toolchain and build

WSL Debian:

* `arm-linux-gnueabi-gcc` 14.2.0-19 (Debian 14.2.0-19)
* GNU make, `dtc`, host gcc from Debian
* 8 build jobs

Defconfig: `sun55iw3p1_android_nor_nvme_defconfig`.

Build commands (from the clean patched tree):

```sh
make ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- \
     sun55iw3p1_android_nor_nvme_defconfig
make -j8 ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- \
     KCFLAGS=-Wno-error \
     LICHEE_BOARD_CONFIG_DIR=<path-containing-uboot-board.dts>
```

`KCFLAGS=-Wno-error` is still required for the vendor tree's pre-existing GCC 14
warnings/errors in unrelated legacy code.

### Board DTS size issue

The full Cubie A5E `uboot-board.dts` variants are much larger than the minimal
U-Boot control DTB used by the original package:

| board DTS | `u-boot.dtb` | `u-boot.bin` (before durability) |
|---|---:|---:|
| none (`sun55iw3p1-common-board.dts`) | 27,209 | 506,909 |
| minimal common board + `&pcie`/`&combophy` enable (`patches/uboot/uboot-board-min.dts`) | 27,942 | 507,642 |
| `radxa-allwinner-device/configs/cubie_a5e/uboot-board.dts` | 40,363 | 520,063 |
| `aw-device-config-a527/configs/radxa_a5e/uboot-board.dts` (with 0002) | 46,228 | 525,928 |

The production build therefore uses `patches/uboot/uboot-board-min.dts`, which
is the vendor `sun55iw3p1-common-board.dts` plus only:

```dts
&pcie { status = "okay"; };
&combophy { status = "okay"; };
```

This keeps the U-Boot control DTB small while still enabling the PCIe RC and
INNO combo PHY in the U-Boot device tree.

The prior audit reported 507,618 bytes. That exact byte count was not
reproduced; the clean build with the minimal PCIe-enabled board DTS produced
507,642 bytes before durability changes (a 24-byte delta, likely DTS/build
metadata differences). The final production build with durability changes is
508,050 bytes.

### Final build results

| variant | raw `u-boot.bin` size | sha256 | notes |
|---|---:|---|---|
| production (`0001` + `0004`) | 508,050 B | `79efe2a17be896fcce4909fdafb609aa8a94837d75caed9fbf1ee034d81ada9b` | board-min DTS, PCIe enabled |
| diagnostic (`0001` + `0003` + `0004`) | 508,050 B | `34d0dd060ae3f6962b37ee0b1982624277fa71ab8506fe5c89f0ba5039954424` | allows NVMe switch from microSD |

The build emitted 46 warnings in the production log. They are pre-existing
vendor-tree warnings (GCC 14 `log2.h` `noreturn`/`const` attribute, legacy
`array-bounds`, `keybox` array bounds, SPI-NOR `lock_len` maybe-uninitialized,
`cmd_process` enum mismatch, packed GPT member address, and DTS
`interrupts_property` warnings). The new NVMe/PCIe/durability files compiled
without new warnings.

Linked symbols verified in production `u-boot`:

* `sunxi_flash_nvme_probe`
* `sunxi_flash_nvme_flush`, `sunxi_flash_nvme_erase_area`,
  `sunxi_flash_nvme_write_end`
* `nvme_blk_flush`, `aw_blk_dflush`, `sunxi_block_flush`
* `sunxi_pcie_exit`, `sunxi_nvme_desc`

Key `.config` values:

```
CONFIG_DM=y
CONFIG_AW_BLK=y
CONFIG_BLOCK_CACHE=y
CONFIG_NVME=y
CONFIG_PCIE_ALLWINNER_RC=y
CONFIG_PHY=y
CONFIG_AW_INNO_COMBOPHY=y
CONFIG_SUNXI_FLASH_NVME=y
CONFIG_SPINOR_UBOOT_OFFSET=128
CONFIG_SPINOR_LOGICAL_OFFSET=2016
CONFIG_PHYS_64BIT=y
# CONFIG_SYS_64BIT_LBA is not set
```

## 3. Diagnostic microSD build

`patches/uboot/0003-diagnostic-nvme-from-sd.patch` is applied only to the
diagnostic tree. It changes the automatic NVMe swap condition from
`storage_type == STORAGE_NOR` to:

```c
if (!state && (storage_type == STORAGE_NOR ||
               storage_type == STORAGE_SD) &&
    sunxi_flash_nvme_probe() == 0) {
```

This lets a microSD boot enumerate PCIe/NVMe and use NVMe for Android
partitions while keeping `sprite_flash` on the SD card. The production tree is
unchanged and still requires `STORAGE_NOR` for the swap. The diagnostic binary
is packaged as `images/spinor-candidate/u-boot-diagnostic.bin` for a
microSD/recovery-backed test; it is not intended for SPI flashing as-is.

## 4. NVMe durability changes (`0004-nvme-durability.patch`)

The draft `nvme_blk.c` returned success for `flush`/`erase_area` without
issuing commands. The new patch implements the following:

* **NVMe Flush**: `drivers/nvme/nvme.c` adds `nvme_blk_flush()`. If Identify
  Controller reports a volatile write cache (`VWC bit 0`), it submits the NVMe
  NVM Flush command (`nvme_cmd_flush`, opcode `0x00`) on the namespace's I/O
  queue and waits for completion. If VWC is absent, writes are already
  non-volatile and it returns 0.
* **Block-layer flush**: `struct blk_ops` gains optional `.flush`;
  `aw_blk_dflush()` calls it. `struct blk_desc` (legacy path) gains
  `block_flush`, and `blk_dflush()` dispatches to NVMe or the active legacy
  `sunxi_flash` backend.
* **sunxi_flash NVMe backend**:
  * `sunxi_flash_nvme_flush()` now calls `blk_dflush(nvme_desc)`.
  * `sunxi_flash_nvme_write_end()` now flushes, covering fastboot/sprite
    bootloader writes that end with `write_end()`.
  * `sunxi_flash_nvme_erase_area()` performs a deterministic zero-fill in
    64 KiB chunks and then flushes. This is slower than TRIM/DSM, but does not
    depend on thin-provisioning support or on deallocated reads returning
    zeros.
  * Full-device `sunxi_flash_nvme_erase()` and `force_erase()` remain `-1`
    deliberately: an NVMe full-device erase would destroy the GPT and all
    Android data.
* **A/B misc writes**: `common/android_ab.c` calls `blk_dflush()` after
  `ab_control_store()` writes the bootloader control block, so slot
  metadata/priority changes survive reset. `sunxi_block_flush` routes the
  legacy `sunxi_flash` descriptor to the active backend.
* **Recovery misc writes**: `board/sunxi/board_helper.c`
  `write_recovery_msg_to_misc()` now flushes after writing the misc message.
  The existing `sunxi_get_bootcmd_from_misc()` path already flushed.

Remaining durability caveats:

* Flush is skipped when the controller does not advertise VWC. This follows the
  NVMe specification but has not been exercised on the target SSD.
* No per-write FUA bit is used; callers must reach a flush point. Bootloader
  writes through `cmd/sunxi_flash` already flush, and `write_end()` now does.
* `erase_area()` is a zero-fill, not an SSD TRIM/DSM deallocate.
* Fastboot/product-mode paths still need the NVMe backend installed; the
  existing limitation from `02-uboot-source-audit.md` remains.

## 5. SPI candidate image

Build script: `scripts/build_spinor_candidate.py`.

The script reads the reference image, keeps boot0/boot_param, reuses the
original BL31 `monitor`, `scp`, and board `dtb` blobs, inserts the patched
production U-Boot, keeps the original env, and builds a cleaned primary GPT.

Because the final U-Boot is 508,050 bytes, it is 146 bytes larger than the
reference U-Boot item allocation (`0x7c000` = 507,904 bytes). The item is
therefore padded/aligned to `0x80000` (524,288 bytes), and the later TOC1 items
are shifted. This still fits the 944 KiB TOC1 budget with 11,264 bytes to spare.

### Layout and checksums

| region | offset | size | notes |
|---|---:|---:|---|
| boot0 | `0x000000` | 61,440 B | original `eGON.BT0`, length field `0xF000`; checksum `0x6128f4af` valid; limit 63,488 B |
| boot_param / pad | `0x00F800` | 2,048 B | preserved from reference (zero padding) |
| TOC1 header/items | `0x010000` | 955,392 B | `valid_len = 0xE9400`; limit 966,656 B; headroom 11,264 B; `add_sum = 0xdaa81b40` valid |
| free gap | `0x0F9400` | 11,264 B | erased `0xFF` |
| GPT | `0x0FC000` | 16 KiB | primary GPT; only `boot-resource` and `env` entries; main header/entries CRC valid |
| boot-resource | `0x100000` | 128 KiB | erased `0xFF` |
| env | `0x120000` | 128 KiB | byte-identical reference env; CRC32 `0x190691d1` valid |
| free | `0x140000` | 15,466,496 B | erased `0xFF`; no Android boot.img/rootfs |

TOC1 items:

| item | relative offset | length | absolute offset | notes |
|---|---:|---:|---:|---|
| `u-boot` | `0x000800` | `0x080000` | `0x010800` | patched production U-Boot item; `check_sum=0xa46563a1` valid; `dtb_offset=0x7536c` |
| `monitor` | `0x080800` | `0x0143b9` | `0x090800` | original BL31-only monitor; byte-identical to reference |
| `scp` | `0x094c00` | `0x02c004` | `0x0a4c00` | original SCP; byte-identical to reference |
| `dtb` | `0x0c1000` | `0x0283e6` | `0x0d1000` | original board DTB; byte-identical to reference |

No `optee` item exists in the reference or candidate. No Android `boot.img`,
rootfs, or other Android partition is present.

The GPT retains the reference header geometry and first two entries
(`boot-resource` `0x20..0x11f`, `env` `0x120..0x21f`). The stale reference
`boot`, `rootfs`, and invalid `UDISK` entries were zeroed. As with Allwinner's
NOR GPT convention, no backup GPT is written; `sgdisk` reports the primary
header/entries as valid and the backup as absent/overlapping.

### Artifacts

`images/spinor-candidate/`:

| file | size | sha256 |
|---|---:|---|
| `cubie-a5e-spinor-candidate.img` | 16,777,216 | `aacc26048adfdedbf25a8762d1750aa5a906e8642b19e4f865f1b283bc236873` |
| `toc1.bin` | 955,392 | `99055d9ebea74851cea1631bd9246863e18e50ac08463d9311add6113f6b067f` |
| `u-boot-raw.bin` | 508,050 | `79efe2a17be896fcce4909fdafb609aa8a94837d75caed9fbf1ee034d81ada9b` |
| `u-boot-item.bin` | 524,288 | `36a4bff72e19c90bf409718a65fae235782301f9aa33cab8fb3c14009cd25ccb` |
| `u-boot-diagnostic.bin` | 508,050 | `34d0dd060ae3f6962b37ee0b1982624277fa71ab8506fe5c89f0ba5039954424` |
| `boot0.bin` | 61,440 | `9b4c61941e698683fff07bfe2c1e94fee2596023b942674b26dfa2269e1a4963` |
| `boot0-padded.bin` | 65,536 | `1db861bde8753df3d1f9d9125b12059dfe341a805b4eab3067bf26c0585a3730` |
| `env.bin` | 131,072 | `88376f2fa89387bbcc3e1fa17689e7a384ddb1e510e05ec66cb042335bd63aec` |
| `gpt.bin` | 16,384 | `9e356e4c004c27c15d921230bdb57ce55734f89ac5682e0a60b894528823088a` |
| `manifest.json` | 3,569 | `f51ba3cfa8a305a82139d72fe419ab8d659f404939e7a66a07991575aa285188` |
| `README.md` | 733 | `c7d163d321ac3a2bae317b63c932a7cc38bd301ef1b7f71cd48b2c15da11d9d7` |

Added patches:

* `patches/uboot/0003-diagnostic-nvme-from-sd.patch` (diagnostic only)
* `patches/uboot/0004-nvme-durability.patch` (production + diagnostic)
* `patches/uboot/uboot-board-min.dts` (minimal PCIe-enabled build board DTS)

Build logs saved under `research/logs_save/`.

## 6. Live board observations (read-only)

ADB at `192.168.1.209:5555` was reachable and used only for read-only
inspection. The running system is still the older microSD Android build:

* `/proc/cmdline`: `root=/dev/mmcblk0p4`, U-Boot banner
  `2018.07-00005-g63500d6 (10/14/2024-08:46:00)`, `gpt=1`,
  `mbr_offset=1032192`, `selinux=1 ... permissive`.
* `/dev/block/by-name` contains only `mmcblk0p*` Android A/B partitions.
* No `/dev/nvme0` exists; `/sys/bus/pci/devices` shows only the root port
  `0000:00:00.0`; dmesg has no NVMe enumeration.
* `/proc/mtd` does not exist in the Android kernel, so the SPI NOR contents are
  not exposed for live env/GPT verification from Linux.

This confirms the current board is not yet booting from the candidate SPI
layout and still needs a known-good SSD plus the diagnostic microSD build for
PCIe/NVMe validation.

## 7. Blockers and unverified items

1. The exact prior 507,618-byte U-Boot build was not reproduced; clean minimal
   build is 507,642 bytes before durability and 508,050 bytes final.
2. Full board DTS builds (520,063 or 525,928 bytes) exceed the original
   507,904-byte U-Boot item allocation; the candidate re-layouts TOC1 and uses
   the minimal board DTS.
3. The reference environment is preserved verbatim (`bootcmd=run setargs_nand
   boot_normal`, `nor_root=/dev/mtdblock4`, no Android slot/forced-normal
   args). It must be regenerated for NVMe boot before flashing.
4. GPT has only `boot-resource` + `env`; the NVMe Android partition table and
   boot.img/rootfs are separate deliverables.
5. PCIe link training, NVMe enumeration, 512-byte LBA requirement, and the
   new flush/erase behavior are unverified on hardware.
6. No SPI backup/restore procedure or verified recovery path was established in
   this phase. Do not flash the candidate image yet.
7. `CONFIG_SYS_64BIT_LBA` is not enabled, so the legacy block path is limited
   to a 32-bit sector count (2 TiB at 512 B). 4Kn namespaces still fall back to
   SPI NOR.
8. `sunxi_flash_nvme_erase()`/`force_erase()` intentionally remain unsupported;
   only bounded `erase_area()` is implemented (zero-fill + flush).
9. OP-TEE is intentionally excluded for the software KeyMint/Gatekeeper
   baseline; hardware-backed key storage remains a separate milestone.
10. `git apply --check` passed for all patches on clean/appropriate trees, but
    the device board patch `0002` is not used by the minimal board DTS build.

## 8. PM991a hardware update (read-only, 2026-12-18)

A Samsung PM991a M.2 2230 NVMe SSD is now installed and is the reference
target. The confirmed target is the **128 GB variant**. The board was
inspected read-only over ADB; no SPI/NVMe writes and no reboot were performed.

Live state:

* `/dev/nvme0` and `/dev/nvme0n1` do **not** exist.
* `/sys/class/nvme` is absent; `/proc/partitions` contains only `mmcblk0*`,
  zram and device-mapper nodes.
* `lspci -nn` lists only the A527 PCIe root port:
  `00:00.0 [0604]: [16c3:abcd] (rev 01)`.
* Root-port sysfs reports:
  * `current_link_speed = 2.5 GT/s PCIe`
  * `current_link_width = 1`
  * `max_link_speed = 5.0 GT/s PCIe`
  * `max_link_width = 1`
  * `secondary_bus_number = 1`, `subordinate_bus_number = 255`
  * `power_state = D0`, AER fatal/nonfatal counters all zero
* `4800000.pcie` is bound to the `sunxi-pcie` platform driver and the root
  port uses `pcieport`, but no downstream endpoint is enumerated. The kernel
  log contains no NVMe probe and no endpoint vendor/device ID.

Consequences:

* The PM991a **model, firmware revision, serial, capacity and LBA size could
  not be read from the running OS** because the SSD is not enumerated. These
  must be captured after the diagnostic microSD U-Boot brings the link up, or
  from the drive label.
* The current microSD Android/U-Boot stack still leaves the link at Gen1 x1
  (2.5 GT/s) with no endpoint. This is exactly the case the diagnostic
  microSD U-Boot variant (`0003`) is intended to test; the PM991a can now be
  used as the real endpoint for that test.
* The A527 U-Boot DTS uses one lane and `max-link-speed = <2>` (5 GT/s), so a
  working PM991a link will be x1 even though the SSD itself is a Gen3 x4
  device. Capacity and LBA behavior are unaffected by the lane reduction.

### Package/env assumptions

* **512e / LBA size**: PM991a is expected to expose 512-byte logical blocks
  (512e is acceptable). The U-Boot NVMe backend already requires
  `desc->blksz == 512` and falls back to SPI NOR for 4Kn namespaces. LBA size
  must still be confirmed after enumeration; no package change is needed if
  logical block size is 512.
* **Capacity <= 2 TiB**: the confirmed 128 GB PM991a is roughly 119.2 GiB
  (decimal 128 GB, typically about 250 million 512-byte sectors), far below
  the 2 TiB sector-count limit of the current 32-bit legacy block path
  (`CONFIG_SYS_64BIT_LBA` is not enabled). No change to the SPI package is
  required. If a >2 TiB drive is ever used, `CONFIG_SYS_64BIT_LBA` must be
  enabled first.
* **userdata sizing**: the existing microSD layout has a fixed
  `userdata` of 10,967,552 KiB (about 10.46 GiB). The 128 GB PM991a must get a
  new Android GPT; `userdata` should consume the remaining space after
  `super`, `metadata`, `misc`, `vbmeta*`, etc. Expect roughly 100+ GiB of
  userdata depending on the final `super`/vendor layout, not the microSD
  value. Do not reuse the microSD `userdata` size or the stale reference SPI
  boot/rootfs entries. Exact usable capacity and sector count must still be
  read from the namespace after PCIe enumeration.
* **env**: the preserved reference env still has
  `bootcmd=run setargs_nand boot_normal`, `nor_root=/dev/mtdblock4`, and no
  Android slot/forced-normal arguments. It must be rewritten for NVMe
  (`setargs_nor`, NVMe root device/partition, slot suffix) before the
  candidate can boot Android from the PM991a. The SPI TOC1/boot0 layout and
  the 16 MiB candidate image itself do not change because the SSD capacity is
  a data-partition property, not a boot-package property.
* The 128 GB PM991a capacity does **not** change the SPI candidate. The
  candidate TOC1 remains 955,392 B (`0xE9400`) with 11,264 B (`0x2C00`)
  headroom, the boot0 limit is unchanged, and the 16 MiB image sha256 remains
  `aacc26048adfdedbf25a8762d1750aa5a906e8642b19e4f865f1b283bc236873`.
  SSD capacity affects only the NVMe Android GPT/userdata sizing, not the SPI
  boot package.
