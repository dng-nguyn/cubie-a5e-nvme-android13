# Patches Index

Everything needed to reproduce the U-Boot and Android boot-chain modifications is here.

---

## `uboot/R5/` — PRODUCTION U-Boot (verified SD-free boot)

Source: `aw-u-boot-2018` at `bb3a8452e9af4e49c6acb1a8a3c04220acf85e05`, built with
`LICHEE_BOARD_CONFIG_DIR` containing `uboot-board.dts`.

| File | Purpose |
|---|---|
| [`uboot/R5/BUILD.md`](uboot/R5/BUILD.md) | Exact rebuild commands and result |
| `changes-from-aw-prod.patch` | C changes relative to `/home/dinhcap/cubie/aw-prod`: NVMe legacy lookup in `blk_legacy.c`; DMA-aligned bounce buffer in `drivers/nvme/nvme.c`; AVB SHA-256 prints in `sunxi_avb.c`; `sha1_hash[65]` NUL fix in `sunxi_android_boot.c` |
| `aw-prod-tracked.patch` | All tracked edits through this revision (for a clean checkout instead of `aw-prod` + `changes-from-aw-prod.patch`) |
| `aw-prod-additions.tar.gz` | 8 new untracked source files (for a clean checkout) |
| `extra-source-files.txt` | List of the added files |
| `aw-prod.config` | Final `.config` (post `olddefconfig`): CE 3.0, SHA-256, `CMD_GPT` off, `SUNXI_SPIF` off, **`CONFIG_SUNXI_COMP_NONE=y`** |
| `config.patch` | Delta vs R4 config (compression choice only: `SUNXI_COMP_GZ` → `SUNXI_COMP_NONE`) |
| `clock.patch` | Delta vs `board-radxa` DTS: SPI0 clock 100 MHz → 50 MHz |
| `uboot-board.dts` | Board control DTS (SPI0 + pins + `spi_board0` + `twi6` + PCIe/combophy + power rails) |
| `compiled.dts` | Decompiled compiled DTB (reference) |
| `u-boot.dtb` | Compiled control DTB, 40,363 B, `0ecc752b…` |
| `u-boot.bin` | Production U-Boot, 522,783 B, `490db114…` (≤ 524,288 B item; 1,505 B spare) |
| `u-boot-nodtb.bin` | Raw binary without appended DTB |
| `SHA256SUMS` | Hashes of the R5 artifacts |
| `validation.txt`, `manifest.json` | Packed SPI image validation and manifest (image is in `release/spi/`) |

Key production config points:
- `CONFIG_SUNXI_CE_30=y`, `CONFIG_SHA256=y`, `CONFIG_SUNXI_HASH_SOFTWARE` off (fixes CE 2.1 hang on vbmeta SHA-256);
- `CONFIG_CMD_GPT` off (size), GPT read/slot/AVB still compiled;
- `CONFIG_SUNXI_SPIF` off, SPI0 used (`spi@4025000`);
- **`CONFIG_SUNXI_COMP_NONE=y`** (R5 fix — the raw arm64 `Image` must not be gunzipped).

## `uboot/R4/` — previous revision (history)

R4 = R5 without the compression fix. Boots to `bootm` and fails with `Bad gzipped data`.
See [`uboot/R4/BUILD.md`](uboot/R4/BUILD.md). Contains `aw-prod.config`, `config.patch` (CE 3.0 / SHA-256 / CMD_GPT changes),
`clock.patch`, `changes-from-aw-prod.patch`, `validation.txt`, `SHA256SUMS`.

## `uboot/historical/` — earlier NVMe enablement patches

- `0001-cubie-a5e-uboot-nvme.patch`, `0002-device-uboot-board-pcie.patch` — original
  NVMe/GPT/AVB integration patches for `aw-u-boot-2018`.
- `0003-diagnostic-nvme-from-sd.patch` — diagnostic only (do not use in production).
- `0004-nvme-durability.patch` — NVMe Flush/durability additions.
- `nvme_blk.c`, [`uboot/historical/README.md`](uboot/historical/README.md), `uboot-board-min.dts` — supporting files and the earlier
  `board-min` DTS (superseded by `uboot/R5/uboot-board.dts`; `board-min` omitted SPI0 and
  caused the first SD-free cold-boot failure).

---

## `android/` — Android 13 option-a-v2 patch set

[`android/README.md`](android/README.md) (from the original project) describes the full Option A v2 design: software
KeyMint/Gatekeeper, FBE + metadata encryption, AVB retained, NVMe system/data.

Top-level patches and target repos:

| Patch | Target repo | Purpose |
|---|---|---|
| `fstab-avb-gen.patch` | `aw-common` | Keep AVB flags independent of OP-TEE; fix fstab generation |
| `sepolicy-file_contexts.patch` | `aw-common` | NVMe block device labels |
| `BoardConfig.mk.patch` | `aw-saturn` | `androidboot.boot_devices=soc@3000000/4800000.pcie` single source |
| `device-common.mk.patch` | `aw-saturn` | Select device-specific Option A fstab |
| `env-cfg-setargs-nor.patch` | `aw-saturn` | `setargs_nor` with slots / `force_normal_boot` |
| `system-fstab.patch` | `aw-saturn` | Device F2FS/FBE fstab (`Reserve0`, no SD vold entry) |
| `kernel-android13_arm64_defconfig.patch` | `aw-device-config-a527` | Built-in PCIe/NVMe (`AW_PCIE_RC`, `AW_INNO_COMBOPHY`, `PHY_SUNXI_PLAT`, `BLK_DEV_NVME`) |
| `kernel-android13_arm64_defconfig-dw.patch` | `aw-device-config-a527` | DW-host PCIe variant config |
| `board-dts-pcie.patch` | `aw-device-config-a527` | Cubie A5E PCIe DTS: GMA340 mux, 1.8 V, Gen2 ×1, combophy reset |
| `board-dts-pcie-dw.patch` | `aw-device-config-a527` | DW-host PCIe DTS variant |
| `pcie-dw-sunxi-515-backport.patch` | kernel | 6.6 `pcie-dw-sunxi` backport (alternative host driver) |
| `phy-inno-a527-0c94.patch` | kernel | Inno combophy PHY fix |
| `pm9b1-v10-recov-trace.patch` | kernel (diag only) | Recovery-time CFS trace instrumentation |
| `pm9b1-v11-rootcause.patch` | kernel (diag only) | Root-cause experiments (prescan reset/retrain/FLR/ep-cto6) |

### `android/stockabi-nvme-diag/` — production wrapper source

- `preinit_waitdrive.c` — **R6 production `/init` wrapper** (`1d60620a…`): sets boot-only 2 s
  NVMe timeout, loads 59 vendor modules (excludes `sunxi_pd_test.ko`), waits for `nvme0`
  live + `super`/`metadata`/`userdata` partitions + PM9B1 model, restores & readback-verifies
  both runtime timeouts (`nvme_core.io_timeout=30`, `nvme0n1/queue/io_timeout=30000`),
  unmounts `/wait-sys`, forks the **R6 `post_boot_helper`** (8 s delayed `/hproc` mount,
  legacy property-socket write for `persist.adb.tcp.port=5555` / `service.adb.tcp.port=5555`
  / `ctl.restart=adbd`, AIC8800 `power_state=1` + SDIO scan — **does not `insmod aic8800_fdrv.ko`**,
  Android's Wi-Fi HAL loads it), execs `/system/bin/init` then `/init.android`, and
  fatal-reboots on any failure.
- `preinit_waitdrive.aarch64` — static AArch64 binary (`cd43ba4a…`).
- `preinit_wait.c`, `preinit_wait.aarch64`, `preinit_delay.c`, `init.c`, `build.sh`,
  `hashes.txt` — earlier wrapper revisions and build helper for history (note: `hashes.txt`
  records the original `init.c` diag hashes; R5/R6 `preinit_waitdrive` hashes are tracked in
  `sd-bootstrap/slot-b-rev1/hashes.txt`).

### `android/sd-bootstrap/slot-b-rev1/`

- `dtb-slot-a-gen2-cldo1on.dts` — production DTB source: Gen2 ×1, `regulator-always-on` on
  `axp2202-cldo1` (+ dcdc4/cldo4/vmid), PCIe/PHY power.
- `hashes.txt` — full slot-B / NVMe / R6 image hash list.
- `modules.load-nommc`, `modules.load-trimmed` — module list variants used in development
  (production uses the 59-module list = stock minus `sunxi_pd_test.ko`).

### `android/kernel/` — additional kernel/wrapper patches

| File | Status | Purpose |
|---|---|---|
| `waitdrive-restore-queue-timeout.patch` | **applied in production** | Restore block queue `io_timeout` (30000 ms) after boot-time 2 s timeout, with readback verification and fatal-reboot on mismatch |
| `pm9b1-v9-aer-snapshot.patch` | diagnostic only | AER snapshot instrumentation for first-read CFS |
| `pm9b1-v9-aer-dc2-delta.patch` | diagnostic only | Adds Device Control 2 / DCAP2 capture |

The production kernel itself is prebuilt in `release/nvme-slot-a/boot_a.img`
(`boot_b-msiack.img`). Diagnostic kernels (v9 AER/DC2, v10 trace, v11 rootcause) were built
from `/home/dinhcap/cubie/stock/linux-5.15` with clang-r450784d; see
[`../docs/research/deep-dives/23-stock-kernel-abi.md`](../docs/research/deep-dives/23-stock-kernel-abi.md),
[`../docs/guides/building-from-source.md`](../docs/guides/building-from-source.md), and the build scripts in [`../scripts/README.md`](../scripts/README.md).
