# System Architecture & Key Fixes

This document explains how the Radxa Cubie A5E (`sun55iw3p1` / Allwinner A527) boots **Android 13 from the Samsung PM9B1 NVMe SSD with no microSD card installed**, documents the SPI NOR and NVMe layouts, and summarizes every major fix across R1–R5.

---

## 1. Boot chain

```text
Allwinner sun55iw3p1 BootROM (BROM)
  │  (Hardware boot order: SDC0 microSD -> SPI0 SPI NOR)
  ▼
SPI NOR boot0 (factory eGON.BT0, 60 KiB, checksum 0x6128f4af)
  │  DRAM training (4 GiB LPDDR4) + loads TOC1 from 0x010000
  ▼
TOC1 (u-boot | monitor / BL31 | scp | dtb)
  ▼
aw-prod U-Boot 2018.07 (SPI0 50 MHz, w25q128fw, PM9B1 NVMe Gen2 ×1)
  │  - swaps storage backend to NVMe (sunxi_flash_nvme_desc)
  │  - reads NVMe GPT + env_a (p3, loglevel=4, bootdelay=2)
  │  - verifies vbmeta_a (p13) via CE 3.0 SHA-256 (unsigned NONE)
  │  - loads boot_a (p5), vendor_boot_a (p7), init_boot_a (p9)
  │  - bootm copies raw arm64 Image (CONFIG_SUNXI_COMP_NONE=y)
  ▼
Linux 5.15.119 (stock-ABI rebuild) + preinit_waitdrive (/init)
  │  - sets boot-only 2 s NVMe I/O timeout before module load
  │  - loads 59 vendor modules (excludes sunxi_pd_test.ko)
  │  - waits for nvme0 live + super / metadata / userdata
  │  - restores & readback-verifies 30 s / 30000 ms runtime timeouts
  │  - (R6) forks short-lived post_boot_helper (auto ADB TCP 5555 + AIC8800 power/SDIO scan)
  │  - execs Android /system/bin/init -> /init.android
  ▼
Android 13 slot A from NVMe
  - ro.boot.boot_devices=soc@3000000/4800000.pcie
  - ro.boot.slot_suffix=_a
  - super=/dev/block/nvme0n1p11, userdata=/dev/block/nvme0n1p28
  - /data F2FS on dm-6, /metadata ext4, zero mmcblk* devices
```

### BROM hardware boot priority

The `sun55iw3p1` BootROM always checks **`SDC0` (microSD)** before **`SPI0` (SPI NOR)**:

- Remove the microSD card for normal SD-free NVMe boot.
- Reinsert the intact stock recovery microSD card anytime to override SPI NOR and recover the board.

---

## 2. Storage layouts

### 2.1 SPI NOR (`w25q128fw`, JEDEC `ef6018`, 16 MiB, 4 KiB erase)

| Offset | Size | Content |
|---|---:|---|
| `0x000000` | 60 KiB (`0x10000` area) | `boot0` (factory `boot0` preserved from reference; checksum `0x6128f4af`) |
| `0x010000` | 955,392 B (`0xe9400`) | TOC1 (`u-boot`, `monitor`, `scp`, `dtb`; `add_sum` `0xf76540c8`) |
| `0x0fc000` | 16 KiB | SPI GPT (`boot-resource`, `env`) |
| `0x120000` | 128 KiB | U-Boot env `env-nvme-ll4-bd2.fex` (CRC32 `0xe2a032cd`, `loglevel=4`, `bootdelay=2`) |
| `0x140000`–`0x1000000` | — | Erased (`0xff`) |

> Note: When U-Boot swaps `current_flash` to NVMe (`sunxi_nvme_desc`), it reads `env_a` from NVMe `p3` rather than SPI `0x120000`. Both copies carry the same `loglevel=4`, `bootdelay=2` environment (CRC32 `0xe2a032cd`).

### 2.2 NVMe slot A (`SAMSUNG MZ9L4128HCHQ-00BH1`, PM9B1 128 GB)

Only these 5 slot-A partitions are written by this release:

| Partition | GPT `pidx` | Size | Release image | Role |
|---|---:|---:|---|---|
| `env_a` | 3 | 262,144 B (256 KiB) | `release/nvme-slot-a/env_a.img` | U-Boot env (`loglevel=4`, `bootdelay=2`, `nor_root=/dev/nvme0n1`) |
| `boot_a` | 5 | 67,108,864 B (64 MiB) | `release/nvme-slot-a/boot_a.img` | Production stock-ABI Linux 5.15.119 kernel (`boot_b-msiack.img`) |
| `vendor_boot_a` | 7 | 33,554,432 B (32 MiB) | `release/nvme-slot-a/vendor_boot_a.img` | Ramdisk + Gen2/CLDO1-on DTB (`dtb-slot-a-gen2-cldo1on.dtb`) |
| `init_boot_a` | 9 | 8,388,608 B (8 MiB) | `release/nvme-slot-a/init_boot_a.img` | `preinit_waitdrive` wrapper `/init` + Android `/init.android` |
| `vbmeta_a` | 13 | 131,072 B (128 KiB) | `release/nvme-slot-a/vbmeta_a.img` | Unsigned AVB (`Algorithm: NONE`, `Flags=0`) for slot-A boot chain |

**Must remain untouched:** `super` (`p11`), `misc` (`p12`), `vbmeta_system_a` (`p15`), `vbmeta_vendor_a` (`p17`), `metadata` (`p21`), `dtbo_a` (`p24`), `media_data` (`p26`), and `userdata` (`p28`).

> **Why blind `/dev/block/by-name/*` writes are dangerous:** Both stock microSD Android and NVMe Android report `ro.boot.slot_suffix=_a` and have root access. On microSD boot, `/dev/block/by-name/super` points to `mmcblk0p11`; on NVMe boot, it points to `nvme0n1p11`. All host writer tools (`scripts/nvme_slot_a_writer.py`, `scripts/run_sd_bootstrap_boot.py`) validate physical device identity, `PARTNAME`, and exact byte sizes before writing.

---

## 3. Summary of key fixes (U-Boot R1–R5)

| Revision | Symptom encountered | Root cause | Fix |
|---|---|---|---|
| **R1 → R2** | `FDT ERROR: fdt_get_all_pin: get property handle pinctrl-0 error` and `unrecognized JEDEC id bytes: 00, 00, 00` | Built with minimal `board-min` DTS omitting `&spi0`, `spi_board0`, pinmux, and `&twi6` | Switched to `board-radxa` `uboot-board.dts`, SPI0 clock 100 → 50 MHz, `CONFIG_SUNXI_SPIF=n` |
| **R2 → R3** | Automatic `boot_normal` reported `nvme 0 block device not found` even though manual `nvme` command worked | `blk_get_devnum_by_type()` lacked an NVMe branch | Added NVMe branch via `aw_blk_get_devnum_by_type()` in `drivers/block/blk_legacy.c` |
| **R3 → R4** | `bootm` stalled indefinitely after `vbmeta SHA-256 start` | `CONFIG_SUNXI_CE_21` driver waited forever on A527 CE 3.0 hardware | Switched to `CONFIG_SUNXI_CE_30=y`, `CONFIG_SHA256=y`, `CONFIG_SUNXI_HASH_SOFTWARE=n`, disabled `CONFIG_CMD_GPT` to fit 524,288 B item (1,505 B spare), fixed `sha1_hash[65]` NUL overrun |
| **R4 → R5** | `Error: Bad gzipped data` / `gzip compressed: uncompress error -1` in `bootm` | `CONFIG_SUNXI_COMP_GZ=y` forced gunzip on the raw arm64 `Image` (`4d 5a 40 fa`) | Set **`CONFIG_SUNXI_COMP_NONE=y`** (differs from R4 by 1 instruction / 4 B in `u-boot.bin`, 2 × 4 KiB blocks in SPI image) |
| **R5 → R6** | Manual ADB TCP setup & Wi-Fi `aic8800_fdrv` not auto-loaded | `up_eth0` SELinux transition failure; early SDIO probe before AIC8800 power | Added `post_boot_helper` in `preinit_waitdrive.c` (auto Ethernet ADB 5555 + AIC8800 power/SDIO scan; HAL loads `aic8800_fdrv`); published clean full 128 GB NVMe image |
| **R4–R6** | Kernel crash/panic on unaligned NVMe read buffers | U-Boot NVMe DMA required aligned buffers | Bounce buffer in `nvme_blk_rw()` (`drivers/nvme/nvme.c`, included in R4, R5, and R6) |

---

## 4. Linux kernel, DTB, and wrapper fixes

| Area | Status | Detail |
|---|---|---|
| **PCIe 1.8 V rail (`axp2202-cldo1`)** | **Confirmed fix** | `regulator_init_complete_work` disabled unused `cldo1` at ~31.88 s, dropping the PCIe link. Fixed by setting `regulator-always-on` on `axp2202-cldo1` (+ `dcdc4`/`cldo4`/`vmid`) in `dtb-slot-a-gen2-cldo1on.dts`. |
| **Linux `spi-ng` flash probing (flasher kernel)** | **Confirmed fix** | Without `sunxi,spi-bus-mode = <0x10>` (`SUNXI_SPI_BUS_NOR`) and `sunxi,spi-cs-mode = <0x01>` (`SUNXI_SPI_CS_SOFT`), `spi-sunxi.c` deasserted CS between TX `0x9f` and RX (returning `ff ff ff ff ff ff`). Adding those + `PC15`/`PC16` + disabling `sdmmc@4022000` enabled `/dev/mtd0` (`w25q128fw`, `ef6018`). |
| **Boot-time NVMe timeout & runtime restore** | **Mitigation** | `preinit_waitdrive.c` sets a boot-only 2 s `nvme_core.io_timeout` before loading the 59 vendor modules, waits for `nvme0` live + `super`/`metadata`/`userdata`, then restores and readback-verifies `nvme_core.io_timeout=30` (s) and `/sys/block/nvme0n1/queue/io_timeout=30000` (ms). |
| **R6 `post_boot_helper` (auto ADB + Wi-Fi)** | **Confirmed fix (R6)** | After unmounting `/wait-sys`, `preinit_waitdrive` forks a helper (`setsid()`, `sleep(8)` past Android init's early mount relocation pass), mounts `/hproc`, writes legacy 128-byte messages to `/hproc/1/root/dev/socket/property_service` (`persist.adb.tcp.port=5555`, `service.adb.tcp.port=5555`, `ctl.restart=adbd`, plus second restart after `/apex/com.android.adbd/bin/adbd` appears), powers AIC8800 (`power_state=1` → 0.5 s → `scan_device=1`), waits for SDIO enumeration, unmounts `/hproc`, and exits. **Does not `insmod aic8800_fdrv.ko`** — Android's Wi-Fi HAL loads it. |
| **HMB disabled** | **Mitigation** | `nvme.max_host_mem_size_mb=0` kept in cmdline. HMB-allocated runs saw `PCI_STATUS=0x1010` target aborts (5/11) vs 0/32 with HMB off; HMB reliability remains a separate investigation. |
| **ASPM / APST disabled** | **Bring-up setting** | `pcie_aspm=off nvme_core.default_ps_max_latency_us=0` kept intentionally until matched re-tests are run. |
| **`loglevel=4`** | **Confirmed tuning** | Reduces verbose UART output during boot; clean boots complete in ~17.7–19.4 s (`BOOTEVENT OFF`). |
| **PM9B1 first-read `CSTS.CFS` / CTO** | **Unresolved root cause** | Not observed in the 3 R5 SD-free test boots, but not eliminated. Endpoint reports Completion Timeout (`UE=0x4000`, FEP 14, RP `RST=0x24`, `DC2=0`). Phase 4 proved shifting EP `DC2` shifts recovery Identify CTO from ~44–51 ms to ~137.9 ms, and Phase 4C `prescan-ctrlreset` eliminated both CTOs (2/2, 75–79 µs). Kept in reserve if needed. |

### Failure modes avoided in the R6 `post_boot_helper`

- **Early `/hproc` mount (~2.4 s):** Android init aborts with `Unable to move mount at '/hproc' to '/system/hproc'` → `InitFatalReboot: signal 6` → reboot to U-Boot fastboot. Fixed by sleeping 8 s before mounting and unmounting `/hproc` before exit.
- **`unshare(CLONE_NEWNS)`:** Avoids the init crash but hides Android's later mounts (`/dev`, `/system`, `/vendor_dlkm`) from `/proc/1/root`, causing `ENOENT` on `property_service`. Not used.
- **`chroot("/proc/1/root")` before `SwitchRoot`:** Leaves the helper rooted at a detached empty directory. Not used.
- **Preloading `aic8800_fdrv.ko` via `insmod`:** Makes `android.hardware.wifi@1.0-service-lazy` fail with `finit_module return: -1: File exists` → `Wifi HAL start failed` → Wi-Fi disabled. Power + SDIO scan only; let the HAL load the module.

See the historical reports for full evidence:

- [`../research/reports/REPORT-20261220-NVME-BOOT-FINDINGS.md`](../research/reports/REPORT-20261220-NVME-BOOT-FINDINGS.md)
- [`../research/handoffs/PHASE1-3-SUMMARY-20261220.md`](../research/handoffs/PHASE1-3-SUMMARY-20261220.md)
- [`../research/handoffs/PHASE4-ROOTCAUSE-20261220.md`](../research/handoffs/PHASE4-ROOTCAUSE-20261220.md)
- [`../research/handoffs/HANDOFF-20261220-SD-FREE-BOOT-SUCCESS.md`](../research/handoffs/HANDOFF-20261220-SD-FREE-BOOT-SUCCESS.md)
- [`../research/handoffs/HANDOFF-20261220-R6-CLEAN-FULL-IMAGE.md`](../research/handoffs/HANDOFF-20261220-R6-CLEAN-FULL-IMAGE.md)
