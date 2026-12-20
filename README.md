# Radxa Cubie A5E — SD-Free SPI NOR → NVMe Android 13

Native **Android 13** boot from a Samsung PM9B1 NVMe SSD **with no microSD card installed** on the Radxa Cubie A5E (`sun55iw3p1` / Allwinner A527).

**Latest release:** **[R6](docs/releases/r6.md)** · **[GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6)**

## Highlights

- Verified SD-free cold & warm boot (~18–19 s, zero `mmcblk*`).
- Automatic Ethernet ADB (`5555`) and automatic Wi-Fi (`aic8800_fdrv` via HAL).
- Ready-to-flash clean 128 GB compressed sparse NVMe image (~1.91 GiB) on GitHub Releases.
- Safe microSD recovery preserved (`SDC0` boot priority over `SPI0`).

## Quick Start

1. **Flash the NVMe SSD:** Restore `android13-nvme-128g-r6-clean.simg.gz` from [Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6) ([clean image guide](docs/guides/clean-nvme-image.md)), or update the 5 slot-A partitions on an existing Android 13 SSD ([installation guide](docs/guides/flashing-and-installation.md)).
2. **Flash SPI NOR:** Write `release/spi/cubie-a5e-spinor-r6.img` to `/dev/mtd0` ([SPI flashing steps](docs/guides/flashing-and-installation.md#step-5-flash-cubie-a5e-spinor-r6img-to-devmtd0)).
3. **Boot & verify:** Remove the microSD card, power on, and check the live state ([verification guide](docs/guides/verification-and-recovery.md)).

## Documentation

| Document | Description |
|---|---|
| [`docs/guides/architecture.md`](docs/guides/architecture.md) | Boot chain, storage layouts, and R1–R6 fixes |
| [`docs/guides/flashing-and-installation.md`](docs/guides/flashing-and-installation.md) | Flashing NVMe slot A and SPI NOR |
| [`docs/guides/clean-nvme-image.md`](docs/guides/clean-nvme-image.md) | Restoring, flashing, inspecting, and repacking `.simg.gz` |
| [`docs/guides/verification-and-recovery.md`](docs/guides/verification-and-recovery.md) | Boot checks, troubleshooting, and recovery |
| [`docs/guides/building-from-source.md`](docs/guides/building-from-source.md) | Rebuilding U-Boot, SPI image, wrapper, and tools |
| [`docs/guides/porting-to-newer-android.md`](docs/guides/porting-to-newer-android.md) | Porting to newer kernels / Android |
| [`docs/releases/README.md`](docs/releases/README.md) | Release notes ([R6](docs/releases/r6.md) · [R5](docs/releases/r5.md)) |
| [`docs/TODO-AND-QUIRKS.md`](docs/TODO-AND-QUIRKS.md) | Known quirks and roadmap |
| [`docs/research/README.md`](docs/research/README.md) | Archived bring-up reports, handoffs, and audits |

## Repository Layout

- `release/` ([README](release/README.md) · [SHA256SUMS](release/SHA256SUMS)) — R6 SPI NOR & NVMe slot-A images, full-image metadata, and UART logs
- `patches/` ([README](patches/README.md)) — U-Boot (`R5`, `R4`, historical) and Android/kernel patches + `preinit_waitdrive`
- `scripts/` ([README](scripts/README.md)) — build, pack, flash, clean-image, and capture utilities + `a5e_mtd_tool`
- `docs/` ([Hub](docs/README.md)) — guides, release notes, quirks, and archived bring-up research

## Notes & Limitations

- Bring-up image: SELinux permissive (matching stock Radxa `userdebug`) and unsigned `vbmeta_a`.
- PM9B1 first-read PCIe Completion Timeout (`CFS`) is mitigated by a boot-only timeout with verified runtime restoration; root cause remains open.
- Never overwrite stock microSD `boot0` (`655a7d27…`); see [`docs/TODO-AND-QUIRKS.md`](docs/TODO-AND-QUIRKS.md) for full details and pending subsystem checks.

## License

Original scripts, tools, wrappers, and docs are **MIT** ([`LICENSE`](LICENSE)). Upstream U-Boot (`GPL-2.0-or-later`), Linux kernel (`GPL-2.0-only`), AOSP patches (`Apache-2.0`), static `glibc` (`LGPL-2.1`), and unmodified stock vendor binaries remain under their respective licenses — see [`NOTICE`](NOTICE) and [`LICENSES/`](LICENSES/).
