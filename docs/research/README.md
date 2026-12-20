# Research Archive

Historical bring-up research, diagnostic reports, chronological handoffs, early findings, and independent audits from the **2026-12-18 → 2026-12-20** Radxa Cubie A5E NVMe / SD-free boot effort.

> **Looking for current instructions?** Use [`../guides/README.md`](../guides/README.md) instead. Documents in this folder are preserved unmodified as historical reference for traceability and root-cause research.

---

## Consolidated Reports (`reports/`)

| Document | Summary |
|---|---|
| [`reports/REPORT-20261220-NVME-BOOT-FINDINGS.md`](reports/REPORT-20261220-NVME-BOOT-FINDINGS.md) | Consolidated NVMe/CFS/AER/CLDO1 technical findings report (2026-12-20) |
| [`reports/ALL-FINDINGS.md`](reports/ALL-FINDINGS.md) | Early consolidated findings snapshot (2026-12-18) |
| [`reports/STATUS-UPDATE.md`](reports/STATUS-UPDATE.md) | Cumulative mid-bring-up status report (2026-12-19) |

---

## Chronological Handoffs & Phase Snapshots (`handoffs/`)

Ordered roughly oldest → newest.

| Document | Milestone |
|---|---|
| [`handoffs/HANDOFF-20261219-CURRENT.md`](handoffs/HANDOFF-20261219-CURRENT.md) | Earlier 2026-12-19 bring-up checkpoint before NVMe read-fatal isolation |
| [`handoffs/HANDOFF-20261219-NVME-READ-FATAL.md`](handoffs/HANDOFF-20261219-NVME-READ-FATAL.md) | Isolation of first NVMe read fatal / `CSTS.CFS` failure (2026-12-19) |
| [`handoffs/HANDOFF-20261220-CLDO1-CFS.md`](handoffs/HANDOFF-20261220-CLDO1-CFS.md) | `axp2202-cldo1` retention solved PCIe link drop; first NVM Read still tripped CFS |
| [`handoffs/HANDOFF-20261220-CFS-TIME-THRESHOLD.md`](handoffs/HANDOFF-20261220-CFS-TIME-THRESHOLD.md) | Time-threshold analysis; Android boots from NVMe with delayed probe |
| [`handoffs/HANDOFF-20261220-IMPLEMENTER-ORCHESTRATOR.md`](handoffs/HANDOFF-20261220-IMPLEMENTER-ORCHESTRATOR.md) | Implementer orchestrator handoff prior to Phase 1–5 |
| [`handoffs/PHASE1-3-SUMMARY-20261220.md`](handoffs/PHASE1-3-SUMMARY-20261220.md) | Phase 1 target safety, Phase 2 queue-fixed baseline (5/5), Phase 3 `v10-recov-trace` |
| [`handoffs/PHASE4-ROOTCAUSE-20261220.md`](handoffs/PHASE4-ROOTCAUSE-20261220.md) | Phase 4 `v11-rootcause` matrix (4A–4E: `ep-cto6`, `prescan-ctrlreset`, `retrain`, `flr`) |
| [`handoffs/PHASE5-SD-FREE-READY-20261220.md`](handoffs/PHASE5-SD-FREE-READY-20261220.md) | Phase 5 pre-cold-boot snapshot after initial SPI flash and NVMe slot-A update |
| [`handoffs/HANDOFF-20261220-SPI-UBOOT-DTB.md`](handoffs/HANDOFF-20261220-SPI-UBOOT-DTB.md) | Diagnosis of first SD-free halt (`board-min` DTB missing SPI0/pins/`twi6`) |
| [`handoffs/HANDOFF-20261220-SD-FREE-BOOT-SUCCESS.md`](handoffs/HANDOFF-20261220-SD-FREE-BOOT-SUCCESS.md) | Final handoff confirming R5 SD-free boot success (1 cold + 2 warm boots) |
| [`handoffs/HANDOFF-20261220-R6-CLEAN-FULL-IMAGE.md`](handoffs/HANDOFF-20261220-R6-CLEAN-FULL-IMAGE.md) | R6 handoff: auto Ethernet ADB, auto Wi-Fi HAL, and clean full 128 GB NVMe image |

---

## Topic Deep Dives (`deep-dives/`)

| Document | Topic |
|---|---|
| [`deep-dives/02-uboot-source-audit.md`](deep-dives/02-uboot-source-audit.md) | U-Boot 2018 source audit for SPI NOR boot + NVMe Android partitions |
| [`deep-dives/05-android-init-storage.md`](deep-dives/05-android-init-storage.md) | Android 13 init and storage mounting audit (`sun55iw3p1`) |
| [`deep-dives/06-android-avb-bootenv.md`](deep-dives/06-android-avb-bootenv.md) | Android AVB, boot environment, and fstab workstream (Option A v2) |
| [`deep-dives/07-uboot-build-package.md`](deep-dives/07-uboot-build-package.md) | U-Boot build, NVMe durability, and initial SPI candidate package |
| [`deep-dives/09-hardware-validation-plan.md`](deep-dives/09-hardware-validation-plan.md) | PCIe / NVMe hardware validation plan and pre-SPI gate |
| [`deep-dives/18-boot-policy.md`](deep-dives/18-boot-policy.md) | Stock U-Boot boot policy reassessment (secure bit 0) |
| [`deep-dives/20-bootdevices-spi-integration.md`](deep-dives/20-bootdevices-spi-integration.md) | `boot_devices` in compiled DTBs and NVMe env in SPI candidate |
| [`deep-dives/22-real-nvme-image.md`](deep-dives/22-real-nvme-image.md) | Offline construction of Android 13 NVMe GPT image from live microSD partitions |
| [`deep-dives/23-stock-kernel-abi.md`](deep-dives/23-stock-kernel-abi.md) | Stock kernel ABI reproduction (`5.15.119-aiot-t527-android13-v1.0`) and module CRC audit |
| [`deep-dives/24-nvme-image-integrated.md`](deep-dives/24-nvme-image-integrated.md) | Integrated NVMe 128 GB raw images (stock vendor ramdisk, AVB-complete) |
| [`deep-dives/35-nvme-env-android-audit.md`](deep-dives/35-nvme-env-android-audit.md) | NVMe env source, GPT geometry/validator, and Android boot integration audit |
| [`deep-dives/42-sd-assisted-nvme-boot.md`](deep-dives/42-sd-assisted-nvme-boot.md) | SD-assisted NVMe boot analysis (stock vs test U-Boot, slot-B vs slot-A) |
| [`deep-dives/44-sd-bootstrap-nvme-firststage-race.md`](deep-dives/44-sd-bootstrap-nvme-firststage-race.md) | SD-assisted bootstrap first-stage race, DT override, and NVMe flakiness |

---

## Early Findings Logs (`findings/`)

| Document | Topic |
|---|---|
| [`findings/00-session-log.md`](findings/00-session-log.md) | Initial 2026-12-18 session log, scope, and constraints |
| [`findings/01-host-environment.md`](findings/01-host-environment.md) | Windows/WSL host environment and build readiness |
| [`findings/02-source-audit.md`](findings/02-source-audit.md) | Initial source audit: verified facts and design implications |

---

## Independent Audits (`audits/`)

| Document | Topic |
|---|---|
| [`audits/A5E-queue-AER-handoff-20261220.md`](audits/A5E-queue-AER-handoff-20261220.md) | Live runtime queue-timeout audit and AER capture handoff |
| [`audits/PM9B1-Android-Armbian-PCIe-audit.md`](audits/PM9B1-Android-Armbian-PCIe-audit.md) | Cross-platform PM9B1 Android vs Armbian PCIe first-read failure audit |
