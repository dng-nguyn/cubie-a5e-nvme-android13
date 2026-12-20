# How-To Guides

Current, task-oriented documentation for the **Radxa Cubie A5E SD-Free SPI NOR → NVMe Android 13** release (**R5**).

## Recommended reading order

| Guide | Purpose |
|---|---|
| 1. [`architecture.md`](architecture.md) | System overview: boot chain, SPI NOR/NVMe partition maps, key fixes (R1–R5), and what is confirmed vs open |
| 2. [`flashing-and-installation.md`](flashing-and-installation.md) | Flash `cubie-a5e-spinor-r6.img` and (if needed) the 5 NVMe slot-A images safely with full readback verification |
| 3. [`clean-nvme-image.md`](clean-nvme-image.md) | Download, verify, restore, flash, resize, inspect, and repack `android13-nvme-128g-r6-clean.simg.gz` |
| 4. [`verification-and-recovery.md`](verification-and-recovery.md) | Verify SD-free cold/warm boots over UART, troubleshoot errors, and recover |
| 5. [`building-from-source.md`](building-from-source.md) | Rebuild U-Boot R5/R6, pack/validate SPI images, rebuild `preinit_waitdrive`, DTBs, `vbmeta_a`, kernel, and `a5e_mtd_tool` |
| 6. [`porting-to-newer-android.md`](porting-to-newer-android.md) | Plan a port to newer Linux kernels (6.1/6.6+) or full AOSP / newer Android releases |

> Historical bring-up notes, diagnostic logs, and handoffs live separately in [`../research/README.md`](../research/README.md).
