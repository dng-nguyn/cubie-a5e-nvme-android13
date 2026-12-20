# Cubie A5E and PM9B1 • first-read failure investigation

20 December 2026 · Evidence through UART run `20261220-122956` · SD slot-B boot, PM9B1 128 GB, firmware HPS4NHBV, PCI 144d:a80b

**The strongest new lead is a PCIe error during the first NVMe I/O. Capture the SSD’s own Advanced Error Reporting (AER) registers before recovery.** The delay we can account for is Linux waiting for its I/O timeout before resetting a controller reporting fatal status. The underlying transaction or firmware failure is still unidentified.

## What changed in the diagnosis

The Allwinner driver prints `link=` from `PCIE_LINK_STAT`. In this BSP, `pcie-sunxi-rc.c` calls `sunxi_pcie_readl` at application offset `0xe0c`. The platform code places that window at DBI + `0x400000`. The A527 manual calls this register `SII_INT_1`. Bit 26 latches receipt of a PCIe **ERR_NONFATAL** message. It is write-one-to-clear. The low link bits can remain high. See [Allwinner A527 manual v0.97, §8.13.5.35, printed page 1595, PDF page 1596](https://gitlab.com/tina5.0_aiot/product/docs/-/raw/product-aiot-stable/A527/Hardware%E7%A1%AC%E4%BB%B6%E7%B1%BB%E6%96%87%E6%A1%A3/%E8%8A%AF%E7%89%87%E6%89%8B%E5%86%8C/A527_User_Manual_V0.97.pdf#page=1596).

I re-parsed slot B in the Dec 19–20 UART files, ending each sample before the next reboot. The [CSV](pm9b1-pcie.csv) records source hashes, raw line numbers and timestamps. Run [the parser](audit_pm9_pcie.py) with the project logs directory. Each row represents one capture with either PCIe diagnostic ticks or an explicit CFS reset warning. These are selected engineering tests sharing hardware and software. They cannot estimate field failure rates.

| Instrumented slot-B observations | Bit 26 seen before first reset warning or trace end | Bit 26 absent |
|---|---:|---:|
| CFS sampled, HMB off | 40 | 0 |
| CFS sampled, HMB allocated | 0 | 1 |
| Partitions discovered before reset, no CFS sampled | 0 | 3 |
| Other, insufficient first-I/O evidence | 0 | 1 |

The two clean Dec 20 diagnostic runs were `074423` and `074915`. The third comparator, Dec 19 `224505`, discovered partitions early and later lost the controller. All 41 CFS samples had MSI-X enabled and zero **root-port local** uncorrectable and correctable status in the first CFS sample. Bit 26 often persists after reset and successful reads. It cannot be used as a live health check or a reason to reset.

### The most informative sequence

In [the three-second hold test](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-bootstrap-nvme-20261220-091343.txt) the controller was already ready and twelve tracked admin commands had completed. Kernel-relative times are shown below.

| Seconds | Observation |
|---:|---|
| 33.397424 | Hold begins with CSTS 1 |
| 33.803641 to 35.851629 | Three PCIe ticks read 0x17 |
| 36.491637 | Hold ends with CSTS 1 |
| 36.497333 | Driver logs first LBA 0 Read, line 858 |
| 36.875654 | First PCIe sample with 0x04000017, line 859 |
| 37.063681 | First NVMe sample with CSTS 3, 13 submissions, 12 completions and no pending completion, line 861 |
| 66.747944 | Timeout warning, then reset and eventual partition discovery |

The doorbell trace is **printed later** by the periodic worker. The saved before/after CSTS reads around the write both returned 1. The two samplers run independently. In [105717](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-bootstrap-nvme-20261220-105717.txt), bit 26 was clear 1.06 ms before the logged Read, and the first CFS sample preceded the first bit-26 sample. Neither order establishes which event occurred first. Timing and UART overhead limit resolution.

[074915](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-bootstrap-nvme-20261220-074915.txt) and [092028](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-bootstrap-nvme-20261220-092028.txt) used the same bootstrap images, 30 s preinit delay, queue addresses and first Read CID 0x10c0. Read log times differed by only 7.054 ms. The former discovered partitions immediately. The latter showed bit 26 and CFS. The first data buffer addresses and some admin tags differed. A fixed readiness threshold is unsupported.

### The missing evidence

In the instrumented 5.15.119 source `drivers/nvme/host/pci.c`, lines 1244–1269, `aerU/aerC` and `aerU2/aerC2` both read the **upstream bridge**. The second pair surrounds an endpoint PCI status read on timeout. At normal ticks `epsts=0xffff` is an initialized placeholder. The trace omits the SSD's AER status and header log, and the root's Error Source ID and Root Error Status. A root port can receive a downstream error message even when its own local error registers are clear. [Linux AER guide](https://docs.kernel.org/PCI/pcieaer-howto.html)

PCIe ERR_NONFATAL and NVMe Controller Fatal Status describe different layers. The former alone does not identify a failing packet or prove electrical trouble. CFS means the controller reports a serious internal operating condition. A controller reset is the specified first recovery step. [NVMe 1.4c §10.5](https://www.nvmexpress.org/wp-content/uploads/NVM-Express-1_4c-2021.06.28-Ratified.pdf#page=405)

**Independent HMB observation.** Across the wider set of 43 explicit CSTS=3 reset warnings, 5 of 11 with 64 MiB HMB allocated showed PCI_STATUS=0x1010, as did 0 of 32 with HMB off. The extra bit is received target abort. Runs were Dec 19 `191336`, `200803` and Dec 20 `002752`, `071839`, `110212`. These are sticky status observations without a pre-I/O baseline. They do not identify the aborted access. The one instrumented CFS exception without bit 26 was `002752` with 0x1010. Keep the HMB investigation separate. [Linux PCI register definitions](https://github.com/torvalds/linux/blob/v6.18/include/uapi/linux/pci_regs.h#L49-L69)

## Why Armbian looks different

The [Armbian kernel capture](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/research/artifacts/armbian-ref-live-20261219/armbian-ref-live/raw/02-dmesg-filtered.txt) enumerated 12 partitions at 3.175 s on a Gen2 ×1 link. It recorded ten QID 1 polled completions from 33.775 to 314.351 s. The [interrupt table](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/research/artifacts/armbian-ref-live-20261219/armbian-ref-live/raw/12-interrupts-iomem.txt) shows a shared legacy INTx IRQ 480. The [endpoint configuration](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/research/artifacts/armbian-ref-live-20261219/armbian-ref-live/raw/05-pci-config.txt) shows MSI-X control 0x0042, disabled, and PCI Status 0x0018, interrupt asserted at that instant. Linux checks fatal status before attempting to poll the queue. The polled message means the request was no longer in flight after that poll. [Linux 6.18 timeout path](https://github.com/torvalds/linux/blob/v6.18/drivers/nvme/host/pci.c#L1531-L1551)

The [exact Armbian sunxi patch](https://github.com/armbian/build/blob/1ce67c25929fc5b0c4b51d4c051ed7d7e156e8fd/patch/kernel/archive/sunxi-6.18/patches.armbian/drv-pci-sunxi-enable-pcie-support.patch#L2002-L2005) omits MSI_FLAG_PCI_MSIX. Its INTx handler acts on assertions only. [Orange Pi PR 144](https://github.com/orangepi-xunlong/linux-orangepi/pull/144) and [Armbian's patch](https://github.com/armbian/build/commit/c7d76049fd7f5dd20b1d1d7d91586f3a673a345c) document and test the same failure pattern on another Allwinner SoC, A733, and a 512 GB PM9B1. Enabling MSI-X resolved those stalls there. This fits the A5E Armbian evidence well. Confirmation needs a matched A5E run. Android’s legacy host driver already advertises MSI-X and the diagnostic confirms it in use. The Android DT lacks Armbian's INTx mapping. The previous global nomsi run stopped with probe -22. One MSI-X vector still uses MSI-X.

No controlled comparison has isolated the operating system. Armbian used a different kernel, bootloader, PHY initialization, interrupt route, HMB, disk layout and microSD root. Only one comparable Armbian boot was captured and it lacks continuous CFS sampling. Android has had clean first reads too.

### Gen4 and other boards

* This PM9B1 advertises 16 GT/s ×4 and runs at 5 GT/s ×1 on A5E. Generation and width alone cannot account for clean and fatal boots at the same speed. Gen1 failures also exist. A controller-specific link, firmware or transaction quirk remains plausible.
* [A5E and 128 GB PM9B1](https://forum.radxa.com/t/a5e-nvme-doesnt-work-yet-lspci-shows-drive/29160) corroborates enumeration trouble. It lacks CFS telemetry. [Radxa A7A](https://forum.radxa.com/t/radxa-cubie-a7a-pcie-connector-nvme-not-working/28832?page=2) reports a change to INTx on another platform.
* [Pi CM4 issue 553](https://github.com/geerlingguy/raspberry-pi-pcie-devices/issues/553) has the same PCI ID and repeated polled completions on a 256 GB drive. [A separate Pi 5 test](https://ostrich.kyiv.ua/2025/08/04/review-of-samsung-nvme-ssd-for-raspberry-pi-5/) shows a different PM9B1 on Gen2 ×1 and Gen3 ×1. Neither demonstrates this exact failure or firmware.
* [Upstream NVMe quirks](https://github.com/torvalds/linux/blob/v6.18/drivers/nvme/host/pci.c#L3628-L3630) disable Write Zeroes and disregard unreliable namespace identifiers. Neither directly addresses a normal Read. A [SpacemiT-specific ASPM patch](https://github.com/armbian/build/blob/1ce67c25929fc5b0c4b51d4c051ed7d7e156e8fd/patch/kernel/archive/spacemit-6.18/014-Disable-ASPM-L0-for-Samsung-PM9B1-NVME.patch) gives reason to record actual Link Control on both ends. I found no verified HP firmware correction for this exact model and HPS4NHBV.

## Correction to the power-on timeline

Three pre-diagnostic card backups agree on the 1,671,168-byte TOC1 at sector 32800, SHA-256 `51b4b068054d` prefix. The [original backup](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/backups/mmcblk0-reserved-20MiB-20261219-140951.bin) has a U-Boot item at TOC1+0x800, size 0x138000. It matches the live UART banner g63500d6, lacks the sunxi PCIe driver strings and NVMe command strings found in the separate g5bc5060 diagnostic binary, and has a packaged DT compatible ending in v210 rather than v210-rc. The stock UART lacks link-training confirmation. A generic NVMe string and an enabled DT node are insufficient proof of driver execution.

So the 30 s and 50 s U-Boot delays establish that extra time **in that boot stage** did not reliably help. They do not establish elapsed time since PL11 rose or PERST# released. Confirm power and reset edges electrically, or instrument the actual boot chain. The Android DT has a boot-on PL11 regulator. The BSP defaults PH11 high without an explicit sequencing property, then pulses it low for 100 ms and high for 100 ms on the link-down branch. These are source-level observations. Avoid treating diagnostics built from another checkout as the stock binary.

## Next diagnostic for the sole board operator

1. Preserve the working boot chain and recovery route. Use a disposable copy of the instrumented v9 source for [the optional diagnostic patch](pm9b1-v9-aer-snapshot.patch). It adds config reads and logging only, defaults off, and requires `nvme.diag_pm9_aer=1`. Keep the original read-only diagnostic workload, HMB off, Gen2, timeout, power rails, queue settings and module list fixed. Include a control with the option off. Avoid concurrent board writers.
2. Save PM9AER lines for both RP and EP at pre-hmb, queues-up, first-cfs-tick, timeout, and reinitialization. The post-db-tick is the first subsequent healthy sample and can be after recovery. The tick is roughly one second. RP and EP share a start timestamp but reads are sequential. CS, DC, LC contain command/status, Device Control/Status, Link Control/Status in low/high halves. UE and CE are status, UM and CM masks, SEV severity, CAP includes first error pointer, HDR is four header words. RST and SRC are root-only. All ones means unavailable or unreadable. No status bits are cleared by this patch. Linux AER can clear them separately.
3. Compare deltas against the early baseline. Root RST bit 5 plus SRC upper 16 bits 0x0100 would identify 01:00.0 as an uncorrectable error reporter, when valid. A new endpoint completion timeout, completer abort, unsupported request or valid TLP header would prioritize host-memory transactions. Compare decoded addresses against the I/O submission queue, completion queue and PRP, and HMB descriptors only in a separate HMB experiment. Internal error status with clean bus evidence would raise the firmware hypothesis. Repeated correctable Bad DLLP, Bad TLP or replay errors would raise link quality and clocking. An empty snapshot is inconclusive. Instrument the AER handler before it acknowledges the event if necessary.
4. For the OS comparison, repeat Armbian using a non-mounting read-only test with the current disk layout and matching HMB, first with the recorded INTx path then with MSI-X enabled. Record first-read CFS separately from later polled timeouts. A second known-good SSD in the same A5E and this PM9B1 on another host would isolate model dependence. Defer boot-delay tuning until the event is characterized.

**Validation boundary.** I applied the patch to a temporary copy of `/home/dinhcap/cubie/stock/linux-5.15/drivers/nvme/host/pci.c` with SHA-256 `915950e20e9e8c9fa184b4d0619d25e1911a047215497ac2172d086ac75fa77e`. Clang r450784d compiled the patched translation unit using the existing out-stock arm64 flags including ThinLTO and warnings as errors. I checked the resulting bitcode symbols and rechecked the untouched original. No full kernel link, hardware validation, or write to the project or board. The patch assumes the single-target diagnostic environment and its existing workqueue instrumentation. Additional logging changes timing.

