# Radxa Cubie A5E — SD-Free SPI NOR → NVMe Android 13

Complete, self-contained release package for booting **Android 13 from the Samsung PM9B1
NVMe SSD with no microSD card installed** on the Radxa Cubie A5E (Allwinner A527 /
`sun55iw3p1`).

**Release:** **R5** (2026-12-20) — **SD-free boot verified on hardware** (1 cold boot + 2 warm reboots, `sys.boot_completed=1`, zero `mmcblk*`). See [`docs/TODO-AND-QUIRKS.md`](docs/TODO-AND-QUIRKS.md) before treating this as a production-hardened image.

---

## Documentation

Start at the **[Documentation Hub](docs/README.md)**, or jump straight to what you need:

| Guide / Index | What it covers |
|---|---|
| [`docs/guides/architecture.md`](docs/guides/architecture.md) | Boot chain, SPI NOR & NVMe layouts, R1–R5 fixes, and verified vs open status |
| [`docs/guides/flashing-and-installation.md`](docs/guides/flashing-and-installation.md) | Step-by-step installation, safety guardrails, and SPI NOR flashing |
| [`docs/guides/verification-and-recovery.md`](docs/guides/verification-and-recovery.md) | Cold/warm boot checks, R5 workarounds, troubleshooting table, and recovery |
| [`docs/guides/building-from-source.md`](docs/guides/building-from-source.md) | Rebuilding U-Boot R5, SPI image, `preinit_waitdrive`, DTBs, `vbmeta_a`, and `a5e_mtd_tool` |
| [`docs/guides/porting-to-newer-android.md`](docs/guides/porting-to-newer-android.md) | What carries over, simplifies, or requires porting on newer kernels/Android |
| [`docs/releases/r5.md`](docs/releases/r5.md) | R5 release notes ([release index](docs/releases/README.md)) |
| [`docs/TODO-AND-QUIRKS.md`](docs/TODO-AND-QUIRKS.md) | Known quirks, bring-up warnings, and prioritized TODO roadmap |
| [`docs/research/README.md`](docs/research/README.md) | Research archive: bring-up reports, handoffs, deep dives, findings, and audits |

---

## What works (verified on hardware)

- BROM → SPI NOR `boot0` → TOC1 (`u-boot`, `monitor`/BL31, `scp`, `dtb`) → `aw-prod` U-Boot → PM9B1 NVMe → Linux 5.15.119 → `preinit_waitdrive` → Android 13 (slot A).
- microSD physically removed; `/sys/block` contains only `nvme0n1`, `dm-*`, `loop*`, `ram*`, `zram0` (zero `mmcblk*`).
- `ro.boot.boot_devices=soc@3000000/4800000.pcie`, `ro.boot.slot_suffix=_a`, `sys.boot_completed=1`.
- `super` = `/dev/block/nvme0n1p11`, `userdata` = `/dev/block/nvme0n1p28`, `/data` F2FS on `dm-6`, `/metadata` ext4.
- NVMe live, `nvme_core.io_timeout=30` s and `/sys/block/nvme0n1/queue/io_timeout=30000` ms.
- Boot animation done in ~17.7–19.4 s; clean boots showed **no CFS** in the three R5 test boots.
- Boot-only 2 s NVMe timeout workaround remains in place if the PM9B1 first-read PCIe Completion Timeout (CFS) appears.

Verified logs: [`release/logs/uart-sd-free-coldboot-r5-20261220.txt`](release/logs/uart-sd-free-coldboot-r5-20261220.txt) (cold boot), [`release/logs/uart-sd-free-warmreboot-r5-20261220.txt`](release/logs/uart-sd-free-warmreboot-r5-20261220.txt), [`release/logs/uart-sd-free-warmreboot2-r5-20261220.txt`](release/logs/uart-sd-free-warmreboot2-r5-20261220.txt) (warm reboots), and [`release/logs/uart-sd-free-coldboot-r4-20261220.txt`](release/logs/uart-sd-free-coldboot-r4-20261220.txt) (R4 failure reference).

---

## Quick start

1. Verify the release checksums in [`release/SHA256SUMS`](release/SHA256SUMS).
2. If starting from a fresh or un-updated NVMe slot A, write the 5 slot-A images using [`scripts/nvme_slot_a_writer.py`](scripts/nvme_slot_a_writer.py) (preserves `super`, `metadata`, `media_data`, `userdata`) — see [`docs/guides/flashing-and-installation.md`](docs/guides/flashing-and-installation.md#step-3-write-the-5-nvme-slot-a-partitions-only-if-needed).
3. Flash `release/spi/cubie-a5e-spinor-r5.img` (`a9811f14…`) via the microSD slot-B flasher boot — see [`docs/guides/flashing-and-installation.md`](docs/guides/flashing-and-installation.md#step-5-flash-cubie-a5e-spinor-r5img-to-devmtd0).
4. Power off, physically remove the microSD card, power on, and verify using [`docs/guides/verification-and-recovery.md`](docs/guides/verification-and-recovery.md).

---

## Verified R5 release images

All files are in [`release/`](release/README.md) (checksums in [`release/SHA256SUMS`](release/SHA256SUMS)):

| Path | Size | SHA-256 |
|---|---:|---|
| `release/spi/cubie-a5e-spinor-r5.img` | 16,777,216 | `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` |
| `release/nvme-slot-a/env_a.img` | 262,144 | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `release/nvme-slot-a/boot_a.img` | 67,108,864 | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `release/nvme-slot-a/vendor_boot_a.img` | 33,554,432 | `e80bc59ec0ade55095fb2955a00f0d6a4c6cb4297af7bdf802ce5e46269b30a4` |
| `release/nvme-slot-a/init_boot_a.img` | 8,388,608 | `5fc54f96cecf7a1a39ff7688bf6b090acbdd39cc58ed99a3ba18c7e9e1ee3562` |
| `release/nvme-slot-a/vbmeta_a.img` | 131,072 | `dc8d4d5b56abdc9a242971ea13ca8b1b6b7cafc127d24c3783a9143de21e2c54` |

The SPI image is the **R5** build: R4 (SPI0 50 MHz + `board-radxa` DTB + NVMe lookup + CE 3.0 + aligned DMA + `vbmeta` buffer fix) plus `CONFIG_SUNXI_COMP_NONE=y` so U-Boot boots the raw arm64 `Image` instead of trying to gunzip it.

**Not included in `release/`:** Android `super` (`system`/`vendor`/`product`/`vendor_dlkm`) and `userdata` live on the NVMe SSD and must be preserved.

---

## Repository layout

```text
README.md                 Project overview and quick links
docs/
  README.md               Documentation hub
  TODO-AND-QUIRKS.md      Known quirks and prioritized roadmap
  guides/                 How-to guides (architecture, flashing, building, verifying, porting)
  releases/               Release notes (R5)
  research/               Archived bring-up research (reports, handoffs, deep-dives, findings, audits)
patches/
  README.md               Patch index
  uboot/R5/               Production U-Boot source delta, config, DTS, binaries, hashes
  uboot/R4/               Previous revision (history)
  uboot/historical/       Earlier U-Boot NVMe patches
  android/                Android option-a-v2 patches, preinit wrapper source, kernel diag patches
scripts/
  README.md               Build, pack, flash, capture, and recovery scripts + a5e_mtd_tool
release/
  README.md               Release asset overview
  SHA256SUMS              SHA-256 manifest for all release/ files
  spi/                    Production 16 MiB SPI NOR image (R5) + manifest/validation
  nvme-slot-a/            Production NVMe slot-A boot/env/vbmeta images
  logs/                   Key UART boot logs
```

---

## Known quirks & safety constraints

Full detail and priorities are in [`docs/TODO-AND-QUIRKS.md`](docs/TODO-AND-QUIRKS.md).

- **PM9B1 CFS root cause unresolved:** boot-only 2 s NVMe timeout workaround + verified 30 s / 30000 ms runtime restore stay active in `preinit_waitdrive`. Do not add unconditional CFS-triggered reset loops.
- **Ethernet ADB not enabled by default:** enable over UART via `su 0 setprop service.adb.tcp.port 5555; su 0 setprop ctl.restart adbd`.
- **Wi-Fi (`aic8800_fdrv`) not auto-loaded:** see manual enable steps in [`docs/guides/verification-and-recovery.md`](docs/guides/verification-and-recovery.md#enable-wi-fi-aic8800_fdrv-not-auto-loaded-on-r5).
- **Bring-up security state:** SELinux permissive, `userdebug`, `verifiedbootstate=orange`, unsigned `vbmeta_a` (`Algorithm: NONE`).
- **U-Boot `CONFIG_CMD_GPT` disabled** to fit the 524,288 B TOC1 item (1,505 B spare).
- **Preserve:** stock microSD `boot0` (`655a7d27…`), NVMe `super` (`p11`), `misc` (`p12`), `metadata` (`p21`), `media_data` (`p26`), `userdata` (`p28`), `nvme.max_host_mem_size_mb=0`, `regulator-always-on` on `axp2202-cldo1` (+ `dcdc4`/`cldo4`/`vmid`), `CONFIG_SUNXI_COMP_NONE=y`, and single owner of `COM7`/ADB at a time.

---

## Provenance / build environment

- **U-Boot source:** `aw-u-boot-2018` at `bb3a8452e9af4e49c6acb1a8a3c04220acf85e05`
- **Toolchain (U-Boot):** `arm-linux-gnueabi-gcc` 14.2.0-19, binutils 2.44
- **Kernel:** stock-ABI 5.15.119 rebuild (see [`docs/research/deep-dives/23-stock-kernel-abi.md`](docs/research/deep-dives/23-stock-kernel-abi.md)); diagnostic kernel patches (`pm9b1-v9`/`v10`/`v11`) are **not** production.
- **Maintainer build tree:** WSL Debian (`/home/dinhcap/cubie/spi-r5.72th3k/aw-prod`) and Windows host workspace.
