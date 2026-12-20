# Radxa Cubie A5E — SD-Free SPI NOR → NVMe Android 13

Complete, self-contained release package for booting **Android 13 from the Samsung PM9B1
NVMe SSD with no microSD card installed** on the Radxa Cubie A5E (Allwinner A527 /
`sun55iw3p1`).

**Current release:** **[R6](docs/releases/r6.md)** (2026-12-20) — **SD-free boot verified on hardware** with **automatic Ethernet ADB**, **automatic Wi-Fi HAL/driver**, and a **[clean full 128 GB NVMe image](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6)**. See [`docs/TODO-AND-QUIRKS.md`](docs/TODO-AND-QUIRKS.md) before treating this as a production-hardened image.

---

## Documentation

Start at the **[Documentation Hub](docs/README.md)**, or jump straight to what you need:

| Guide / Index | What it covers |
|---|---|
| [`docs/guides/architecture.md`](docs/guides/architecture.md) | Boot chain, SPI NOR & NVMe layouts, R1–R6 fixes, and verified vs open status |
| [`docs/guides/flashing-and-installation.md`](docs/guides/flashing-and-installation.md) | Fresh SSD full-image restore, 5-partition update, safety guardrails, and SPI NOR flashing |
| [`docs/guides/clean-nvme-image.md`](docs/guides/clean-nvme-image.md) | Working with `android13-nvme-128g-r6-clean.simg.gz` (verify, restore, flash, resize, inspect, repack) |
| [`docs/guides/verification-and-recovery.md`](docs/guides/verification-and-recovery.md) | Cold/warm boot checks, troubleshooting table, and microSD recovery |
| [`docs/guides/building-from-source.md`](docs/guides/building-from-source.md) | Rebuilding U-Boot R5/R6, SPI image, `preinit_waitdrive`, clean NVMe image, `vbmeta_a`, and `a5e_mtd_tool` |
| [`docs/guides/porting-to-newer-android.md`](docs/guides/porting-to-newer-android.md) | What carries over, simplifies, or requires porting on newer kernels/Android |
| [`docs/releases/r6.md`](docs/releases/r6.md) | **R6** release notes ([release index](docs/releases/README.md) · [R5](docs/releases/r5.md)) |
| [`docs/TODO-AND-QUIRKS.md`](docs/TODO-AND-QUIRKS.md) | Known quirks, bring-up warnings, and prioritized TODO roadmap |
| [`docs/research/README.md`](docs/research/README.md) | Research archive: bring-up reports, handoffs, deep dives, findings, and audits |

---

## What works (verified on hardware)

- BROM → SPI NOR `boot0` → TOC1 (`u-boot`, `monitor`/BL31, `scp`, `dtb`) → `aw-prod` U-Boot → PM9B1 NVMe → Linux 5.15.119 → `preinit_waitdrive` → Android 13 (slot A).
- microSD physically removed; `/sys/block` contains only `nvme0n1`, `dm-*`, `loop*`, `ram*`, `zram0` (zero `mmcblk*`).
- `ro.boot.boot_devices=soc@3000000/4800000.pcie`, `ro.boot.slot_suffix=_a`, `sys.boot_completed=1`.
- `super` = `/dev/block/nvme0n1p11`, `userdata` = `/dev/block/nvme0n1p28`, `/data` F2FS on `dm-6`, `/metadata` ext4.
- NVMe live, `nvme_core.io_timeout=30` s and `/sys/block/nvme0n1/queue/io_timeout=30000` ms.
- **Automatic Ethernet ADB (R6):** `service.adb.tcp.port=5555` and `persist.adb.tcp.port=5555` are enabled automatically by the `preinit_waitdrive` post-boot helper (`adb connect 192.168.1.209:5555` works directly).
- **Automatic Wi-Fi driver/HAL (R6):** the post-boot helper powers the AIC8800 and triggers SDIO enumeration; Android's Wi-Fi HAL loads `aic8800_fdrv.ko` itself (`wlan0` UP, `cmd wifi status` → `Wifi is enabled`; antenna is physically removed on the test board).
- **Clean full 128 GB NVMe image (R6):** validated (`OK (0 warning(s))`) and round-trip restore tested; hosted on [GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6).
- Boot animation done in ~17.7–19.4 s (R5: 1 cold + 2 warm; R6: 18.98 s); no CFS observed in these boots.

Verified logs: [`release/logs/uart-sd-free-warmreboot-r6f-adbwifi-20261220.txt`](release/logs/uart-sd-free-warmreboot-r6f-adbwifi-20261220.txt) (R6 auto ADB/Wi-Fi), [`release/logs/uart-sd-free-coldboot-r5-20261220.txt`](release/logs/uart-sd-free-coldboot-r5-20261220.txt) (R5 cold boot), [`release/logs/uart-sd-free-warmreboot-r5-20261220.txt`](release/logs/uart-sd-free-warmreboot-r5-20261220.txt), [`release/logs/uart-sd-free-warmreboot2-r5-20261220.txt`](release/logs/uart-sd-free-warmreboot2-r5-20261220.txt).

---

## Quick start

### Option A — Fresh 128 GB SSD (recommended)

1. Download `android13-nvme-128g-r6-clean.simg.gz` and `restore_sparse_image.py` from **[GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6)**.
2. Restore/flash to the 128 GB NVMe SSD (erases the whole SSD; Android formats `metadata`/`userdata` on first boot):
   - Windows: `python scripts\restore_sparse_image.py android13-nvme-128g-r6-clean.simg.gz disk.raw`, then write `disk.raw` with Etcher / Win32DiskImager / `dd`.
   - Linux: `gzip -dc android13-nvme-128g-r6-clean.simg.gz | simg2img - /dev/nvme0n1`.
   - Full guide (NTFS sparse, `simg2img` fallback, SSD sizing, loopback inspection, repacking): [`docs/guides/clean-nvme-image.md`](docs/guides/clean-nvme-image.md).
3. Flash `release/spi/cubie-a5e-spinor-r6.img` (`a9811f14…`) to SPI NOR `/dev/mtd0` via the microSD slot-B flasher flow — see [`docs/guides/flashing-and-installation.md`](docs/guides/flashing-and-installation.md#step-5-flash-cubie-a5e-spinor-r6img-to-devmtd0).
4. Power off, remove the microSD card, power on, and verify using [`docs/guides/verification-and-recovery.md`](docs/guides/verification-and-recovery.md).

### Option B — Existing Android 13 SSD

1. Verify checksums in [`release/SHA256SUMS`](release/SHA256SUMS).
2. Update the 5 slot-A partitions with [`scripts/nvme_slot_a_writer.py`](scripts/nvme_slot_a_writer.py) (preserves `super`, `metadata`, `media_data`, `userdata`) — see [`docs/guides/flashing-and-installation.md`](docs/guides/flashing-and-installation.md#option-b--existing-android-13-ssd-5-slot-a-partitions).
3. Flash `release/spi/cubie-a5e-spinor-r6.img` if not already on R5/R6 SPI NOR, remove microSD, and verify.

---

## Verified R6 release images

Boot-chain files are in [`release/`](release/README.md) (checksums in [`release/SHA256SUMS`](release/SHA256SUMS)):

| Path | Size (bytes) | SHA-256 |
|---|---:|---|
| `release/spi/cubie-a5e-spinor-r6.img` *(same bytes as R5)* | 16,777,216 | `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` |
| `release/nvme-slot-a/env_a.img` *(unchanged)* | 262,144 | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `release/nvme-slot-a/boot_a.img` *(unchanged)* | 67,108,864 | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `release/nvme-slot-a/vendor_boot_a.img` *(R6)* | 33,554,432 | `5299df576a4d07e4e5fb8558bf71946252b56e25efc879ad7f2ca965ba7255be` |
| `release/nvme-slot-a/init_boot_a.img` *(R6)* | 8,388,608 | `fb7f099f4bd365e510e33b9f3c7c057e195708542421f832c5072874324681ec` |
| `release/nvme-slot-a/vbmeta_a.img` *(R6)* | 131,072 | `ffb7d8863800022e33fd05825396a5c5e4bffc3419ab4542e09c12cca2e9aec4` |

Clean full 128 GB NVMe image (hosted on [GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6); metadata in [`release/full/`](release/full/README.md)):

| Asset | Size (bytes) | SHA-256 |
|---|---:|---|
| `android13-nvme-128g-r6-clean.simg.gz` | 2,055,633,560 | `a2acb255464d48f99c1e93f7b05d127d73742abfcb7a38b8a6ad047a57b681d7` |
| `restore_sparse_image.py` | 4,276 | `e56ef4285064f1afecdb2c0547e7718d2927e0d48eca31eac724c3e43b4102d3` |
| Uncompressed logical raw (reference) | 128,035,676,160 | `fae85e8aa5a81c3e573abd9ff48a1737c8e1738d20d164222a6cb0f894517d5f` |

---

## Repository layout

```text
README.md                 Project overview and quick links
LICENSE                   MIT License (original scripts, tools, wrappers, and docs)
NOTICE                    Component-scoped license attribution and third-party exclusions
LICENSES/                 Upstream license texts (GPL-2.0, Apache-2.0, LGPL-2.1)
docs/
  README.md               Documentation hub
  TODO-AND-QUIRKS.md      Known quirks and prioritized roadmap
  guides/                 How-to guides (architecture, flashing, building, verifying, porting)
  releases/               Release notes (R6, R5)
  research/               Archived bring-up research (reports, handoffs, deep-dives, findings, audits)
patches/
  README.md               Patch index
  uboot/R5/               Production U-Boot source delta, config, DTS, binaries, hashes
  uboot/R4/               Previous revision (history)
  uboot/historical/       Earlier U-Boot NVMe patches
  android/                Android option-a-v2 patches, R6 preinit wrapper source, kernel diag patches
scripts/
  README.md               Build, pack, flash, clean-image, capture, and recovery scripts + a5e_mtd_tool
release/
  README.md               Release asset overview
  SHA256SUMS              SHA-256 manifest for all release/ files
  spi/                    Production 16 MiB SPI NOR image (R6) + manifest/validation
  nvme-slot-a/            Production NVMe slot-A boot/env/vbmeta images (R6)
  full/                   Clean full 128 GB NVMe image manifest, checksums, and GPT validation
  logs/                   Key UART boot logs (R6, R5, R4, baseline)
```

---

## Known quirks & safety constraints

Full detail and priorities are in [`docs/TODO-AND-QUIRKS.md`](docs/TODO-AND-QUIRKS.md).

- **PM9B1 CFS root cause unresolved:** boot-only 2 s NVMe timeout workaround + verified 30 s / 30000 ms runtime restore stay active in `preinit_waitdrive`. Do not add unconditional CFS-triggered reset loops.
- **Wi-Fi HAL note (R6):** do **not** manually `insmod aic8800_fdrv.ko` — the post-boot helper powers AIC8800 and scans SDIO, and Android's Wi-Fi HAL loads the module itself (preloading causes HAL `EEXIST`).
- **Bring-up security state:** SELinux is permissive (`androidboot.selinux=permissive`), matching the original stock Radxa `userdebug` image; `vbmeta_a` is unsigned (`Algorithm: NONE`). Enforcing requires a full sepolicy rebuild.
- **`sunxi_pd_test.ko`:** Allwinner power-domain test driver still present in `vendor_dlkm` (excluded from the 59-module load list; removal requires rebuilding `vendor_dlkm`/`super` + `vbmeta_a` hashtree).
- **U-Boot `CONFIG_CMD_GPT` disabled** to fit the 524,288 B TOC1 item (1,505 B spare).
- **Preserve:** stock microSD `boot0` (`655a7d27…`), NVMe `super` (`p11`), `misc` (`p12`), `metadata` (`p21`), `media_data` (`p26`), `userdata` (`p28`), `nvme.max_host_mem_size_mb=0`, `regulator-always-on` on `axp2202-cldo1` (+ `dcdc4`/`cldo4`/`vmid`), `CONFIG_SUNXI_COMP_NONE=y`, and single owner of `COM7`/ADB at a time.

---

## Provenance / build environment

- **U-Boot source:** `aw-u-boot-2018` at `bb3a8452e9af4e49c6acb1a8a3c04220acf85e05`
- **Toolchain (U-Boot):** `arm-linux-gnueabi-gcc` 14.2.0-19, binutils 2.44
- **Kernel:** stock-ABI 5.15.119 rebuild (see [`docs/research/deep-dives/23-stock-kernel-abi.md`](docs/research/deep-dives/23-stock-kernel-abi.md)); diagnostic kernel patches (`pm9b1-v9`/`v10`/`v11`) are **not** production.
- **Maintainer build tree:** WSL Debian (`/home/dinhcap/cubie/spi-r5.72th3k/aw-prod`) and Windows host workspace.

---

## License

This repository uses **component-scoped licensing** — see [`NOTICE`](NOTICE) for full path-level details and [`LICENSES/`](LICENSES/) for upstream license texts:

| Component | License |
|---|---|
| Original scripts, tools, wrappers, and documentation (`scripts/`, `docs/`, `preinit_waitdrive.c`, `a5e_mtd_tool.c`) | **MIT** ([`LICENSE`](LICENSE)) |
| U-Boot patches and prebuilt binaries (`patches/uboot/**`, U-Boot in `cubie-a5e-spinor-r6.img`) | **GPL-2.0-or-later** ([`LICENSES/GPL-2.0-only.txt`](LICENSES/GPL-2.0-only.txt)) |
| Linux kernel, DTS, PCIe/PHY patches, and kernel in `boot_a.img` | **GPL-2.0-only** ([`LICENSES/GPL-2.0-only.txt`](LICENSES/GPL-2.0-only.txt)) |
| Android platform patches (`BoardConfig.mk`, `fstab`, `sepolicy`, `env.cfg`) | **Apache-2.0** ([`LICENSES/Apache-2.0.txt`](LICENSES/Apache-2.0.txt)) |
| Statically linked AArch64 utilities (`a5e_mtd_tool`, `preinit_waitdrive.aarch64`) | **MIT** source + **LGPL-2.1-or-later** `glibc` ([`LICENSES/LGPL-2.1-or-later.txt`](LICENSES/LGPL-2.1-or-later.txt)) |
| Stock vendor/firmware binaries (`boot0`, `scp`, BL31, stock `super`/firmware in `r6` full image) | Original third-party/vendor terms (not relicensed; see [`NOTICE`](NOTICE)) |
