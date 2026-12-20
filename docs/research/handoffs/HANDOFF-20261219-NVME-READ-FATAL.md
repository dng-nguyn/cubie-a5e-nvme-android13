# Cubie A5E Android/NVMe Handoff — 2026-12-19 ~23:45 (latest, supersedes earlier CURRENT handoff)

## 0. Mission / constraints
- Goal: reliable **microSD-free SPI NOR → U-Boot → NVMe → Android 13** on Radxa Cubie A5E
  (Allwinner A527 / `sun55iw3p1`), with graphics/TFT, networking, encryption, recovery.
- User grants full permissions and explicitly authorized wiping the NVMe SSD (no backup needed).
- Never touch unrelated phone `192.168.1.8`. Keep microSD slot A recoverable.
- Do **not** remove microSD yet; SPI NOR candidate is not flashed/validated; U-Boot still on microSD.
- Preserve radio/hardware wiring (PL7 Wi-Fi, PM1/PM2 BT, PL11 M.2 power, PB6/PB7 GMA340,
  PH11 PERST#, RU12 VCC-3V3).
- Do not use old `test-uboot-nvme-diag-auto*` packages or overwrite stock microSD boot0.
- Board is currently **running stock Android slot A** (`sys.boot_completed=1`, root via `su 0`,
  ADB `192.168.1.209:5555` works). No hardware action is in progress. The SSD was **not written**
  after the original 18:03 write; active SSD image remains
  `D:\Cubie-A5E-NVMe\images\android13-nvme-128g-stockabi-legacy-phy-pm9b1-v2c-rev1.raw`
  SHA-256 `131736c2bb76ce4c6592324d067d10e91af16383405f4e3c354e06b3c01fdf9d`.

## 1. Main new finding (this round)
We can now reproduce the core failure as an **NVMe controller fatal status (CSTS.CFS=1) triggered
by the very first NVM Read I/O command**, with detailed live instrumentation. It is **not**:
- the PMIC regulator shutdown at ~31.9 s,
- a lost MSI interrupt alone,
- the microSD MMC retry storm,
- the 64 MiB host memory buffer (HMB),
- the 4 GB DMA address limit,
- shadow doorbells (DBBUF),
- multi-vector MSI-X.

The controller is healthy (`CSTS=0x1`, CC=`0x00460001`) immediately **before** the first NVM Read.
The Read SQE is valid-looking (`op=0x02`, `nsid=1`, `slba=0`, `nlb=7`, PRP1 4 KiB-aligned,
`prp2=0`, `control=0`, `dsmgmt=0`, command ID `0x1040`). Right after it is submitted, the next
poll shows `CSTS=0x3` (RDY + Controller Fatal Status). The controller stays config-accessible for
~30 s with CFS=1; the first namespace read never completes, so Android/our init blocks on the
partition scan/first block open. At ~32–36 s BAR/config reads become `0xffffffff` and timeout
handling reports "controller is down". That late inaccessibility is a **secondary symptom**, not
the start of the failure.

### Evidence chain
| Test | Change | Result |
|---|---|---|
| MSI ack fix only | `boot_b-msiack.img` (no instrumentation), clean rev1 + MSI hierarchy fix | Still failed first I/O; run `220318` enumerated 8 queues then first LBA0 read stuck, controller down at 36 s |
| HMB disabled | `nvme.max_host_mem_size_mb=0` | Probe and partition scan went further (120 reads in Android run `224505`), then endpoint died; custom-instrumented runs reached first NVM Read and CFS=1 |
| MMC disabled | removed `cqhci/mmc_hsq/sunxi_mmc_host` from `modules.load` | Removed MMC retry storm; controller stayed alive with CFS=1 and read hung; confirms MMC storm is not root cause |
| Force 32-bit DMA | `nvme.diag_dma32=1` | `dmamask=0xffffffff`, first Read `prp1=0xfb80e000` (<4 GB); **still CFS=1 on first read** |
| Disable DBBUF | `nvme.diag_no_dbbuf=1` | `dbbuf=0`; first Read still CFS=1 |
| Single MSI-X vector | `nvme.diag_single_vector=1` | `vecs=1`, qid=1 vec=0; still CFS=1 on first read |
| Admin queue above 4 GB | observed `aqsq=0x102c4d000`, `aqcq=0x102c4c000`; Identify data PRPs >4 GB | Admin commands and Identify DMA work fine >4 GB, so 4 GB addressability is not the issue |
| Pre-submit CSTS | `precsts` logged immediately before first Read | **`precsts=0x00000001`**, then next tick `csts=0x00000003` → the Read triggers CFS |

### Exact first-Read log (single-vector run, `uart-sd-bootstrap-nvme-20261219-234129.txt`)
```text
NVMEDIAG submit #13 qid=1 tag=64 vec=0 op=0x02 slba=0 nlb=7 cqh=0 ph=1 sqt=0
  prp1=0x107c83000 ... dlen=4096 nseg=1 sqdma=0xff908000 cqdma=0xff900000
  cmdcid=0x1040 nsid=1 cmdprp1=0x107c83000 cmdprp2=0x0 ctl=0x0 dsmgmt=0x0
  dbstride=1 qdboff=0x1008 dbbuf=0 precsts=0x00000001 precc=0x00460001
...
NVMEDIAG tick tick=1 ... csts=0x00000003 cc=0x00460001 vecs=1 online=2 sub=13 comp=12 ...
  aqsq=0x100c40000 aqcq=0x100c3f000 cap=0x303c0301ff
```
`cap=0x303c0301ff` → MQES=0x1ff (512 entries), DSTRD=0 (4-byte doorbell stride), so qid=1
SQ-tail doorbell offset `0x1008` is correct by the spec.

## 2. Important clues / likely next directions
1. **Queue count is the highest-priority next test.** Armbian reference dmesg
   (`research/artifacts/armbian-ref-live-20261219/.../02-dmesg-filtered.txt`) shows:
   - `nvme nvme0: allocated 64 MiB host memory buffer (16 segments).`
   - **`nvme nvme0: 1/0/0 default/read/poll queues`**
   - all 12 partitions appear, then repeated `I/O ... timeout, completion polled` every ~30 s,
     but **no controller fatal / no disappearing endpoint**.
   Our BSP boot uses **8 I/O queues + 9 MSI-X vectors**. Test a single I/O queue first:
   - easiest: add **`nr_cpus=1`** to the vendor cmdline (limits `num_possible_cpus()`, so
     `nvme_max_io_queues()` → 1 I/O queue) on kernel v8, no rebuild needed;
   - or add a `diag_max_io_queues` module parameter and clamp `nr_io_queues` in
     `nvme_setup_io_queues()` before `nvme_set_queue_count()`.
   Also try `nvme.io_queue_depth=32` or `64` (current v8 supports this module parameter) to rule
   out a 512-depth queue/firmware issue.
2. **Verify the actual I/O SQE and queue setup fields.** Current logs prove the command fields
   the driver *thinks* it built, but not what the controller fetched. Add:
   - dump first 64 bytes of `nvmeq->sq_cmds` (and read back through `sq_dma_addr` if possible)
     just before ringing the doorbell;
   - log `cdw10/cdw11` of the admin Create CQ/SQ commands (verify qid/qsize/vector/CQID);
   - log the doorbell value written and confirm no other code touches `q_db`.
3. **Compare against Armbian PCIe driver 1.2.4 / `PCIE_DW_SUNXI_HOST` path.**
   Armbian runs Gen2 x1 and has I/O timeouts but no fatal CFS, and only 1 I/O queue. The BSP
   driver is version 1.1.2. Compare `research/fetch-armbian/armbian-pcie-sunxi-rc.c` (and source
   for 1.2.4 plat code if obtainable) against BSP `pcie-sunxi-rc.c` / `pcie-sunxi-plat.c` for
   inbound DMA, ATU, coherency, reset/power, and MSI differences. Our MSI ack fix mirrors
   upstream/Armbian's clear-before-dispatch order; it is compiled and confirmed in disassembly
   (top ack → `irq_chip_ack_parent`, bottom ack writes status, outer handler no longer clears
   after dispatch).
4. **Test data-buffer type / cache coherency.**
   The failing read buffer is a normal page-cache page mapped via `dma_map_page`; admin Identify
   buffers (`kzalloc`/admin path) work. If a custom kernel test submits an NVM Read using a
   `dma_alloc_coherent` data buffer (or uses `dma_map_single` with explicit cache flush), and it
   succeeds, focus on PCIe DMA coherency / page mapping rather than controller firmware/queue.
   Check whether the PCIe DT node should/shouldn't be `dma-coherent` (currently no `dma-coherent`
   property and no `iommus` property on `pcie@4800000`).
5. **Dump endpoint MSI-X table** from the diag init via BAR0/config and verify all table entries
   contain the expected MSI address/data. Single-vector still failed, so lower priority, but useful.
6. Lower-priority: compare Gen2 DTB (`max-link-speed=<2>`) with the fixed MSI ack + instrumentation
   (Gen1 currently kept); try `nvme.poll_queues=1`; inspect `resource0` CAP/MSI-X; check if
   `nvme.cmd_sgl_threshold` or `use_cmb_sqes` matters (CMB appears absent).

## 3. What was built / changed this round
### Kernel source state (WSL)
- Working tree: `/home/dinhcap/cubie/stock/linux-5.15` + BSP symlink
  `/home/dinhcap/cubie/stock/bsp` → `../bsp`.
- Current source is **clean rev1 + MSI ack fix + diagnostic instrumentation + diag params**
  (`diag_dma32`, `diag_no_dbbuf`, `diag_single_vector`) in:
  - `bsp/drivers/pcie/pcie-sunxi-rc.c`
  - `linux-5.15/drivers/nvme/host/pci.c`
- Backups:
  - `/home/dinhcap/cubie/stock/backup-diag-instr/pcie-sunxi-rc.c` = clean rev1 + MSI ack fix,
    **no instrumentation**.
  - `/home/dinhcap/cubie/stock/backup-diag-instr/nvme-pci.c` = pristine 5.15 NVMe pci.c.
  - `/home/dinhcap/cubie/stock/backup-rev1-delay/` = rev1 + `msleep(2500)` variant files.
  - `/home/dinhcap/cubie/rev1-msi-build/` = clean rev1 + MSI fix tree files.
- `vmlinux.symvers` remains stock-ABI-compatible:
  `8a9725422cc3f122a2192d67af188d145d599206ddf8f26ccf58ae5dcd9e19d3`.
- Kernel build command (current source):
  `wsl.exe -d Debian -- bash /mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe/patches/android/option-a-v2/stock-abi-v2c/build_rev1_stock_abi.sh`

### MSI ack fix (verified in vmlinux disassembly)
Applied by `scripts/apply_msi_ack_fix.py` (and included in current source):
- `sunxi_msi_top_irq_ack()` → `irq_chip_ack_parent(d)`
- new `sunxi_msi_bottom_irq_ack()` writes the per-vector `PCIE_MSI_INTR_STATUS` bit
- `sunxi_pcie_host_msi_irq_handler()` no longer clears status after
  `generic_handle_domain_irq()` returns.
Disassembly confirmed top ack calls `irq_chip_ack_parent`, bottom ack writes DBI status, handler
no longer does the late DBI write.

### Instrumentation (current kernel, v8)
- PCIe: prints `PCIEDIAG tick ... calls/events/acks/link/st0/st1/v0..8` every 1 s for 75 s; no
  IRQ-path printk. `v0..8` only covers hwirq 0..8; 9-vector allocations may use hwirq 16+ and are
  not shown.
- NVMe: logs first 64 `NVMEDIAG submit` lines (all queues, including admin), including:
  qid/tag/vec/op/slba/nlb/cq head/phase/sq tail, `prp1`, `sg0`, `dlen`, `nseg`, `sqdma`, `cqdma`,
  command ID, nsid, `cmdprp1`, `cmdprp2`, control, dsmgmt, `dbstride`, `qdbf_off`, `dbbuf`,
  `precsts`, `precc`.
- Periodic `NVMEDIAG tick` every 1 s: CSTS/CC, vecs/online, submit/completion/IRQ counters,
  monitored queue CQ head/phase/tail, pending flag, CQE status/CID, last completion,
  endpoint PCI status (only at timeout), root LnkSta/DevSta, root AER U/C status before/after
  endpoint read, msix/msi flags, DMA mask, queue DMA addresses, CAP.
- `NVMEDIAG TIMEOUT` dumps the actual timed-out queue before the 30 s reset path.
- Params: `nvme.diag_dma32=1`, `nvme.diag_no_dbbuf=1`, `nvme.diag_single_vector=1`.
- **Ignore `lastlba/lastnlb/lcomp` fields** — they are garbage from `iod->cmd` after/at completion;
  instrumentation bug, not a finding. `last` CID/status is valid.

### Custom read-only diagnostic init (working)
- Source/build: `patches/android/option-a-v2/stockabi-nvme-diag/init.c` + `build.sh`.
- What it does: mounts proc/sys/tmpfs; loads 36/39 stock-ABI early modules from
  `/lib/modules/modules.load`; creates `/dev/nvme0n1` via sysfs major:minor (DEVTMPFS is off);
  prints state/interrupts; forks a child that does aligned `O_RDONLY|O_DIRECT` 4 KiB reads of
  LBAs `0, 571392, 571400, 250069672` with SHA-256 comparison (expected hashes from the offline
  verifier) and never writes any block device; parent monitors for ~80 s and `reboot(RB_AUTOBOOT)`.
- **Gotcha:** U-Boot concatenates vendor ramdisk + init_boot ramdisk. With `init_boot_b` only
  replaced, Android init from the vendor ramdisk still ran and our `/init` did not. Putting the
  same static `/init` into **both** the vendor ramdisk fragment and `init_boot` made our init run.
  Current no-MMC vendor ramdisk (`vendor_ramdisk_diag-nohmb-nommc.cpio.lz4`, SHA `eb589526…`)
  has our `/init` and removed `cqhci/mmc_hsq/sunxi_mmc_host`.
- `init_boot_b-stockabi-diag.img` SHA `3c22c4ae1f00dc1807f47213282b2f90f95a0aa82201ea2a2148932e1a11d091`.

## 4. Current runner / artifact hashes
`scripts/run_sd_bootstrap_boot.py` currently selects (all in
`patches/android/option-a-v2/sd-bootstrap/slot-b-rev1/`):
| Part | File | SHA-256 |
|---|---|---|
| `boot_b` | `boot_b-msiack-diag-v8.img` | `99cc19d2e656877c3824420a9ba7f427bc2b32480ef76e3740f2c5b38adf4b16` |
| `vendor_boot_b` | `vendor_boot_b-diag-singlevec-nommc.img` | `303dfe29ea58696139be0654ad114c0b26fa6082c3b12292e0cf3d1abf3d6aae` |
| `init_boot_b` | `init_boot_b-stockabi-diag.img` | `3c22c4ae1f00dc1807f47213282b2f90f95a0aa82201ea2a2148932e1a11d091` |
| `vbmeta_b` | `vbmeta_b.img` | `5706d1e00742cd79c448976da4f0276b0ccfbf236cdab2adcba126b572d384a7` |
| `vbmeta_system_b` | `vbmeta_system_b.img` | `f9201cae4296c7ffd9521efc9c21aa92e9d872978115c7577b11611164281d7f` |
| `vbmeta_vendor_b` | `vbmeta_vendor_b.img` | `b98201b85fe1faea0defcf928ee9a449b020256891b363dbaab509496cb9c81c` |
| `env_b` | `env_b-full.img` | `8ec6e73e5e0a3580254fed7618fc58aaed51df2f637dac0dc30f85a79263e88c` |
| `misc` | `misc.img` | `6c09afbf63653114dab3e8d0fb7153151807a70c155c61f1dea63c8ab9a05959` |

Other useful artifacts:
| Item | SHA-256 |
|---|---|
| kernel v8 Image `research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack-diag-v8/...` | `9bdc348f2318e26cefd3eb1622d521be26972f54010c7f04451b2edb1b264a79` |
| `boot_b-msiack.img` (MSI fix only, no instrumentation) | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `vendor_boot_b-diag-nohmb-nommc.img` (baseline no-MMC/no-HMB, multi-vector) | `e0e1361ee614e385fc111ae46c09385659007624082095a446747ba2c3601058` |
| `vendor_boot_b-diag-nodbbuf-nommc.img` | `3e8baa362a6fb503a78331b52bbd0e1f893839305b3cdbe878869f5dea5daf07` |
| `vendor_boot_b-diag-dma32-nommc.img` | `812de111e56b46f32f160807e3711dbb05aff2247ba9d071ffa0a7828025afee` |
| `vendor_boot_b-gen1-orange-regon.img` (Android bootstrap) | `72dcaad0a35b2244af3b65f8d6d712e4f99db59654944c3e629d256f4f3b5786` |
| `dtb-slot-a-gen1-regon.dtb` | `abec703e4112c2d434504ec7a849bd51e8ebc48f2660850e78b067264970c388` |
| stock rev1 `boot_b.img` | `418a340019a446dbf97a6db94b955c77b2046eb9e90ab44598e462c6a99f2940` |
| `init.c` / `init.aarch64` / `initramfs-diag.cpio.gz` | `4ee8e418…` / `0016b70d…` / `60cd7f8e…` |
| active SSD raw image (unchanged) | `131736c2bb76ce4c6592324d067d10e91af16383405f4e3c354e06b3c01fdf9d` |

Build scripts:
- `scripts/build_diag_nohmb_set.sh` — builds current kernel into
  `research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack-diag-vN/`,
  `boot_b-msiack-diag-vN.img`, and non-noMMC `vendor_boot_b-diag-nohmb.img` (with our init in
  vendor ramdisk). It currently says `v8` inside; update the `vN` suffix when rebuilding.
- `scripts/build_diag_nommc_vendor.sh` — extracts `vendor_ramdisk_trimmed.cpio.gz`, replaces
  `/init` with diag init, removes MMC modules from `lib/modules/modules.load`, repacks LZ4,
  builds `vendor_boot_b-diag-nohmb-nommc.img`.
- `scripts/build_diag_dma32_vendor.sh`, `build_diag_nodbbuf_vendor.sh`,
  `build_diag_singlevec_vendor.sh` — same but with extra `nvme.diag_*=1` cmdline.
  (All use `/home/dinhcap/cubie/stockabi-diag-vram-nommc/vendor_ramdisk_diag-nohmb-nommc.cpio.lz4`.)
- `patches/android/option-a-v2/stockabi-nvme-diag/build.sh` — rebuilds `init.aarch64`,
  `initramfs-diag.cpio.gz`, `init_boot_b-stockabi-diag.img`; then copy the image into
  `sd-bootstrap/slot-b-rev1/init_boot_b-stockabi-diag.img` and update the runner hash.

Runner usage:
```powershell
$env:BOOT_CAPTURE_SECONDS='100'
& 'C:\Users\Admin\AppData\Local\Programs\Python\Python312\python.exe' `
  'C:\Users\Admin\Desktop\Cubie-A5E-NVMe\scripts\run_sd_bootstrap_boot.py'
Remove-Item Env:BOOT_CAPTURE_SECONDS
```
- Precondition: slot `_a` + root ADB; full 16 MiB misc backup and hash verification; staging
  removed after writes. It reboots into slot B, captures COM7, then our diag init auto-reboots to
  slot A after ~80 s. `BOOT_CAPTURE_SECONDS=100` covers the whole cycle; `45` is enough to see
  first-read CFS if you don't need auto-reboot before inspecting.
- After a run, wait for slot A ADB to return before next run; if ADB connect races, wait a few
  seconds. `run_sd_bootstrap_boot.py` does not wait for slot A; check `getprop sys.boot_completed`.

## 5. Key logs (in `C:\Users\Admin\Desktop\Cubie-A5E-NVMe\logs\`)
- `uart-sd-bootstrap-nvme-20261219-224505.txt` — HMB disabled Android first-stage run; 120 NVMe
  reads completed then endpoint became inaccessible; MMC retry storm still present.
- `uart-sd-bootstrap-nvme-20261219-225757.txt` — custom diag init + no-MMC; NVMe probe succeeds,
  first read submitted, controller stays alive with CFS=1, child open blocks.
- `uart-sd-bootstrap-nvme-20261219-230635.txt` — dma32 run: `dmamask=0xffffffff`,
  `prp1=0xfb80e000` (<4 GB), still CFS=1 on first read.
- `uart-sd-bootstrap-nvme-20261219-232109.txt` — no-dbbuf run: `dbbuf=0`, still CFS=1.
- `uart-sd-bootstrap-nvme-20261219-232851.txt` — all admin submits logged; admin queue at
  `0x106f4c000/0x106f4b000` (>4 GB) and >4 GB Identify buffers work; first I/O Read pre-csts
  healthy, then CFS.
- `uart-sd-bootstrap-nvme-20261219-233519.txt` — pre-submit CSTS instrumentation: `precsts=0x1`
  immediately before read, then CFS.
- `uart-sd-bootstrap-nvme-20261219-234129.txt` — single-vector test: `vecs=1`, qid=1 vec=0,
  `precsts=0x1`, then `csts=0x3`; still fails on first read.

## 6. Recovery / quirks
- Serial COM7 115200 8N1: Android serial shell `console:/ $` with `su 0`; used when ADB/WiFi down.
- Manual eth0 ADB from COM7 root shell:
  `su 0 ip link set eth0 up`; `su 0 ip addr add 192.168.1.251/24 dev eth0`;
  `su 0 ip rule add pref 30000 lookup main`; `su 0 setprop service.adb.tcp.port 5555`;
  `su 0 setprop ctl.restart adbd`; then `adb connect 192.168.1.251:5555`.
  The `ip rule` is required or replies are dropped by Android policy routing.
- U-Boot fastboot recovery: COM7 send `\r\n`, `\x03`, `\r\n` to get `=>`, then `reset\r`.
- Cold boot (unplug power ~10 s, replug) restores slot A and gives best NVMe link-probe odds;
  warm boots often fail endpoint link/probe.
- Do not use `pci=nomsi` (NVMe probe fails -22).
- Do not assume the fixed 3-rail `regulator-always-on` DTB explains the read failure; the
  controller dies/fatals at ~5 s, long before late regulator cleanup.
- MMC retry storm is an artifact of the microSD host stack; removing it did not fix NVMe.
- Kernel source is not pristine: `rebuild_rev1_delay_source.sh` reconstructs rev1+2500 ms;
  `backup-diag-instr/` has clean rev1+MSI fix (rc) and pristine nvme pci.c.

## 7. Exact next experiments (ordered)
1. **Single I/O queue test (no rebuild):** add `nr_cpus=1` to the vendor cmdline of the current
   v8 kernel (and/or `nvme.io_queue_depth=32`), rebuild `vendor_boot_b` with no-MMC ramdisk,
   run. Compare to Armbian's `1/0/0 queues` successful-ish behavior.
   Alternative if `nr_cpus=1` does not reduce `num_possible_cpus`: add `diag_max_io_queues` param
   and clamp in `nvme_setup_io_queues()`.
2. **Log raw SQE + Create-queue fields:** before ringing the doorbell, print first 64 bytes of
   `nvmeq->sq_cmds`; print `cdw10/cdw11` for Create CQ/SQ admin commands; verify queue id, qsize,
   vector/CQID.
3. **Data-buffer-type test:** custom kernel/module or ioctl that submits an NVM Read using a
   `dma_alloc_coherent` buffer vs normal page; also try a read through a different block I/O path.
   If coherent buffer succeeds, investigate DMA cache coherency / `dma-coherent` DT / `dma_map_page`
   handling rather than controller firmware.
4. **Compare BSP 1.1.2 vs Armbian 1.2.4 PCIe source** for differences around inbound DMA,
   cache/ATU, reset/power, and MSI. Armbian runs Gen2 and uses HMB + 1 I/O queue without CFS.
5. Dump/decode MSI-X table entries from diag init (BAR0/config) to confirm vector programming.
6. Only after repeatable clean NVM reads: resume Android first-stage/second-stage, then fix
   metadata/media_data/userdata, remove `sunxi_pd_test.ko` from final vendor_dlkm/ramdisk, restore
   display/WiFi/tee modules, sign/disable vbmeta verification, and only then evaluate SPI NOR.
