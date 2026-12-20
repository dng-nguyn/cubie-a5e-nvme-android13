# Documentation Hub

Welcome to the documentation for **Radxa Cubie A5E (`sun55iw3p1` / Allwinner A527) SD-Free SPI NOR → NVMe Android 13**.

> **Current status (2026-12-20):** **R6** SD-free boot is verified on hardware with **automatic Ethernet ADB**, **automatic Wi-Fi HAL/driver**, and a **clean full 128 GB NVMe image** on [GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6). See [`releases/r6.md`](releases/r6.md) for release notes and [`TODO-AND-QUIRKS.md`](TODO-AND-QUIRKS.md) for known quirks and remaining work.

---

## Start here depending on your goal

| If you want to… | Start here |
|---|---|
| Understand the boot chain, memory map, and key fixes | [`guides/architecture.md`](guides/architecture.md) |
| Flash the R6 SPI NOR image and NVMe slot-A partitions | [`guides/flashing-and-installation.md`](guides/flashing-and-installation.md) |
| Work with the clean compressed 128 GB sparse NVMe image (`.simg.gz`) | [`guides/clean-nvme-image.md`](guides/clean-nvme-image.md) |
| Rebuild U-Boot, SPI image, wrapper, DTB, or `vbmeta_a` from source | [`guides/building-from-source.md`](guides/building-from-source.md) |
| Verify an SD-free boot, troubleshoot errors, or recover | [`guides/verification-and-recovery.md`](guides/verification-and-recovery.md) |
| Port these changes to newer Android or Linux kernel versions | [`guides/porting-to-newer-android.md`](guides/porting-to-newer-android.md) |
| Check open bugs, security state, and R6+ priorities | [`TODO-AND-QUIRKS.md`](TODO-AND-QUIRKS.md) |
| Read historical bring-up reports, handoffs, and PM9B1 CTO/CFS logs | [`research/README.md`](research/README.md) |

---

## Documentation map

### Guides (`docs/guides/`)

Actionable, current documentation for users, builders, and porters.

- [`guides/README.md`](guides/README.md) — Guide index and recommended reading order
- [`guides/architecture.md`](guides/architecture.md) — Boot chain, SPI NOR/NVMe layouts, R1–R5 fixes, and verified vs open status
- [`guides/flashing-and-installation.md`](guides/flashing-and-installation.md) — Step-by-step installation, safety guardrails, and SPI NOR flashing
- [`guides/clean-nvme-image.md`](guides/clean-nvme-image.md) — Downloading, restoring, flashing, resizing, inspecting, and repacking `android13-nvme-128g-r6-clean.simg.gz`
- [`guides/building-from-source.md`](guides/building-from-source.md) — Rebuilding U-Boot R5, packing/validating SPI images, Android boot images, and `a5e_mtd_tool`
- [`guides/verification-and-recovery.md`](guides/verification-and-recovery.md) — Cold/warm boot verification, runtime checks, troubleshooting table, and recovery
- [`guides/porting-to-newer-android.md`](guides/porting-to-newer-android.md) — What carries over, simplifies, or requires porting on newer kernels/Android

### Releases (`docs/releases/`)

- [`releases/README.md`](releases/README.md) — Release history index
- [`releases/r6.md`](releases/r6.md) — **R6** release notes *(latest)* (auto ADB/Wi-Fi + clean full NVMe image, 2026-12-20)
- [`releases/r5.md`](releases/r5.md) — R5 release notes (initial verified SD-free boot, 2026-12-20)

### Active tracking

- [`TODO-AND-QUIRKS.md`](TODO-AND-QUIRKS.md) — Known quirks, bring-up warnings, and prioritized TODO list

### Research archive (`docs/research/`)

Historical bring-up records preserved unmodified for traceability (deep dives, reports, chronological handoffs, early findings, and independent PCIe/AER audits).

- [`research/README.md`](research/README.md) — Full annotated index of all 32 archived documents

### Repository component indexes

- [`../release/README.md`](../release/README.md) — Production R5 images, SHA-256 checksums, and UART boot logs
- [`../patches/README.md`](../patches/README.md) — U-Boot (`R5`, `R4`, `historical`) and Android patch sets
- [`../scripts/README.md`](../scripts/README.md) — Build, pack, flash, capture, and recovery helper scripts
