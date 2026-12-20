# Cubie A5E • live runtime timeout audit and next AER capture

20 Dec 2026, 14:06 local, following bootstrap 135828. Read-only COM7 inspection on the booted A5E. No board writes, reboot or edits to the live worker’s checkout.

## Correct the runtime queue before promoting the baseline

[Raw live evidence](A5E-runtime-queue-20261220.txt) at 458.82 seconds uptime shows Android boot complete, PCIe boot device, expected PM9B1 model and live controller. The module parameter is 30 **seconds**. The actual namespace queue is still 2000 **milliseconds**. Ordinary I/O using the queue default remains subject to the shortened timer. This does not by itself show lost data.

| Attribute | Measured | Intended |
|---|---:|---:|
| /sys/module/nvme_core/parameters/io_timeout | 30 | 30 |
| /sys/block/nvme0n1/queue/io_timeout | 2000 | 30000 |

In the local Linux 5.15 tree, drivers/nvme/host/pci.c:2813 copies the timeout into the tag set when first allocated. block/blk-mq.c:3306 seeds the request queue. block/blk-timeout.c:137–138 uses that value for requests with no explicit override. block/blk-sysfs.c:457–475 exposes the active queue setting in milliseconds. Some driver commands set their own timeout. [Upstream tag set](https://github.com/torvalds/linux/blob/v5.15/drivers/nvme/host/pci.c#L2280-L2287) · [Queue creation](https://github.com/torvalds/linux/blob/v5.15/block/blk-mq.c#L3100-L3103) · [Timer](https://github.com/torvalds/linux/blob/v5.15/block/blk-timeout.c#L128-L134) · [Queue attribute](https://github.com/torvalds/linux/blob/v5.15/block/blk-sysfs.c#L430-L448)

For the authorized board operator, the current boot needs the existing queue set to 30000 ms and read back alongside the module parameter. Do this only after rechecking the model and current values. This corrects future queue-default requests and does not update in-flight deadlines. The short boot setting recurs on reboot with the current images.

[Wrapper patch](waitdrive-restore-queue-timeout.patch) targets project-relative patches/android/option-a-v2/stockabi-nvme-diag/preinit_waitdrive.c with SHA-256 1f16eabfc63d0b2878d487c2218e6ea4eb1ad1050147549c3d226f78c9c907d5. It validates the saved seconds, restores the module and existing namespace queue, and verifies both after READY. I chose a bounded retry of about two seconds followed by the existing failure/recovery path if restoration cannot be verified. Review that policy before testing with slot B. This targets the one expected PM9B1 namespace. A new namespace queue created later from a retained tag set may inherit the old short value. Recheck after any namespace teardown/recreation. For a durable kernel solution keep the tag set at its normal value and scope any accelerated recovery to the initial boot request or a confirmed stalled CFS condition.

Built a temporary patched copy with static aarch64-linux-gnu-gcc -O2 -Wall. Compiler warnings concerned module-name/path truncation in unchanged code. Native ASan/UBSan tests with mock files passed for 5, 30 and 45 s, malformed input, overflow, missing queue, delayed appearance and readback mismatch. The mock tests cover helper behavior. They do not emulate a kernel or a full PID 1 boot. Rebuild both ramdisks in a separate candidate and test clean and reset-assisted boots. Require both readbacks before Android and again after boot. Avoid the 1 s experiment meanwhile.

## PCIe and NVMe findings

The raw UART runs [131101](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-bootstrap-nvme-20261220-131101.txt), [131510](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-bootstrap-nvme-20261220-131510.txt), [132713](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-bootstrap-nvme-20261220-132713.txt) and [133054](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-bootstrap-nvme-20261220-133054.txt) agree on the first fatal sample. Endpoint UE=0x4000, FEP=14, root RST=0x24 and SRC=0x01000000 identify a Completion Timeout reported by 01:00.0. [132038](C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-bootstrap-nvme-20261220-132038.txt) has clear captured AER fields and 240/240 reads. A zero header log leaves the exact request unknown. AER identifies the reporter and error class. It cannot tell us which component lost, delayed or mishandled the completion.

**Recovery has a second event worth tracing.** In all four failed starts, after reset, submission #14 (admin Identify) records pre-CSTS=1, #15 (admin Set Features) records pre-CSTS=3, and #20 (retried LBA 0 Read) still records 3. Check raw lines 970/972/984, 965/967/979, 827/829/849 and 828/830/842 respectively. By the recovery pre-HMB sample, root RST has changed to 0x2c, indicating multiple uncorrectable reports. This does not establish the second event's cause or exact time. Run 131510 still reaches 240/240, so avoid unconditional reset on every CFS observation. Track queue progress and the duration of CFS after successful recovery.

The live healthy endpoint at PCIe cap offset 0x70 had Device Capabilities 2 at 0x94 = 0x8001081f and Device Control 2 at 0x98 = 0x0000. The root also had Device Control 2 = 0. The completion timeout disable bit is clear and the default timeout encoding selected. Both Link Control registers had ASPM bits clear. This is a runtime sample. [DC2 diagnostic delta](pm9b1-v9-aer-dc2-delta.patch) applies on top of the already AER-patched kernel pci.c SHA-256 febdd5ec6c5a7805e78a4484ebaa5274e680606b6d1e284f10a4b8c9f3bf1bbe. It records DCAP2 and DC2 at each existing phase plus reset-pre-id when a tag set already exists. It adds no PCIe configuration writes. Compile-checked that translation unit in a temporary copy with the Android Clang flags. No hardware or full link test. The extra UART output can affect timing.

The first Read is aligned 4 KiB with PRP1 and no PRP list. The SSD normally writes the payload to host memory. A submission queue fetch is a better initial candidate for a non-posted memory read than a PRP-list fetch. Capture outstanding admin traffic as well. [NVMe PRP rules](https://nvmexpress.org/wp-content/uploads/NVM-Express-Base-Specification-2.0e-2024.07.29-Ratified.pdf#page=107)

Compare controller-only reset, PCIe retrain only, and equal-delay control as separate experiments. A beneficial controller reset alters controller state and queue setup too. It cannot distinguish host link state from SSD firmware by itself. Keep HMB disabled for this comparison.

