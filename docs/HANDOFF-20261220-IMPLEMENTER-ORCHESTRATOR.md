# Cubie A5E · NVMe Android — Implementer Orchestrator Handoff (2026-12-20)

Audience: next implementer/orchestrator continuing the Allwinner A527 (`sun55iw3p1`) Cubie A5E
NVMe Android bring-up and root-cause investigation. This supersedes earlier handoffs for
current state, while the audit history remains in:

- `REPORT-20261220-NVME-BOOT-FINDINGS.md` (main consolidated report; §4.3 queue fix, §9 AER/DC2)
- `HANDOFF-20261220-CFS-TIME-THRESHOLD.md` (§11–13 latest updates)
- `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\A5E-queue-AER-handoff-20261220.md` (Codex audit)
- `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\PM9B1-Android-Armbian-PCIe-audit.md` (AER lead)

---

## 1. One-paragraph state

Android 13 runs from the Samsung PM9B1 128 GB NVMe (`SAMSUNG MZ9L4128HCHQ-00BH1`, fw `HPS4NHBV`,
PCI `144d:a80b`) on the Radxa Cubie A5E at PCIe **Gen2 ×1**, with system/vendor/product/
vendor_dlkm on `nvme0n1p11` and userdata on `nvme0n1p28`, using the **microSD slot-B bootstrap**
(`boot_b`, `vendor_boot_b`, `init_boot_b`, `env_b`) and `preinit_waitdrive` as `/init`.
**It is still microSD-dependent** (SPI NOR → U-Boot → NVMe is not done). The SSD's first NVM
Read can trigger a PCIe **endpoint Completion Timeout** (`CSTS.CFS`); we now tolerate it with a
boot-only 2 s NVMe timeout then restore runtime timeouts to 30 s. Clean `loglevel=4` boots take
~16–17 s; CFS-assisted boots are much faster than before (~52 s at loglevel8 with early reset,
expected ~20–25 s at loglevel4).

**Board at handoff:** restored to microSD **slot-A recovery** (`SLOT_A_ADB_OK`), runner defaults
point at the production baseline. No diag images are selected. microSD slot A is untouched;
live SSD userdata must be preserved (do not reimage/reflash whole SSD).

---

## 2. Current production baseline (use these)

Slot-B files in `patches/android/option-a-v2/sd-bootstrap/slot-b-rev1/`:

| Part | File | SHA-256 |
|---|---|---|
| boot_b | `boot_b-msiack.img` (clean production kernel) | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| vendor_boot_b | `vendor_boot_b-gen2-cldo1on-waitdrive.img` | `e80bc59ec0ade55095fb2955a00f0d6a4c6cb4297af7bdf802ce5e46269b30a4` |
| init_boot_b | `init_boot_b-waitdrive.img` | `5fc54f96cecf7a1a39ff7688bf6b090acbdd39cc58ed99a3ba18c7e9e1ee3562` |
| env_b | `env_b-full-loglevel4.img` | `47b96f520c2656ba89e4ffd54c17cd1861ef346fb48c5a8c08fd17eca7fe5453` |
| env_b verbose fallback | `env_b-full.img` | `8ec6e73e5e0a3580254fed7618fc58aaed51df2f637dac0dc30f85a79263e88c` |

Wrapper source/binary:
- `preinit_waitdrive.c` `8b9dc3f7110ea918f8c25a6c808b72b861fb227e683afa7823d0684276cca52c`
- `preinit_waitdrive.aarch64` `0741c76adecf360b02bc716d208838e37e6e38c6940095180954ebb5bb73a011`
- DTB embedded: `dtb-slot-a-gen2-cldo1on.dtb` `6134ac2f249e84ffd5424a03dcba4d80ed83baf5186ad92793000cfcb0c2ed38`
  (Gen2 ×1, `regulator-always-on` on `axp2202-cldo1` + DCDC4/CLDO4/VMID)
- `scripts/run_sd_bootstrap_boot.py` FILES now points at the production baseline above.

Wrapper behavior (final):
1. mounts sysfs at `/wait-sys` **before** module load;
2. reads `/sys/module/nvme_core/parameters/io_timeout` (30), writes **2**, logs
   `boot-only nvme_core.io_timeout 30 -> 2 s`;
3. loads 59 vendor modules (stock list minus `sunxi_pd_test.ko`);
4. waits up to 150 s for `nvme0.state == live`, drive model `SAMSUNG MZ9L4128HCHQ-00BH1`
   (only checked while live; 5 consecutive mismatches = fatal), and named partitions
   `super`, `metadata`, `userdata` via sysfs `PARTNAME=`;
5. after READY restores **and readback-verifies BOTH** `nvme_core.io_timeout=30 s` and
   `/sys/block/nvme0n1/queue/io_timeout=30000 ms` (retries ~2 s for delayed queue attr);
   **fatal-reboots if verification fails**;
6. execs `/system/bin/init` then `/init.android` (never `/init`, no self-recursion);
7. any fatal (setup, wrong model, timeout/incomplete partitions, exec failure, timeout restore
   failure) logs `FATAL: <reason>`, refuses Android, syncs, sleeps 3 s, reboots; slot-B misc
   try is one-shot so this lands on stock slot-A recovery.

All wrapper logs are KERN_ERR (`<3>`) so they remain visible at `loglevel=4`.

---

## 3. Key findings (already established)

### 3.1 Fault B — CLDO1 rail (solved)
`axp2202-cldo1` (VCC18-PCIE) was disabled by regulator late-cleanup at 31.883 s; fixed with
`regulator-always-on`. Verified strict diag 240/240 PASS. Keep the DTB change.

### 3.2 Fault A — first-read CFS: endpoint PCIe Completion Timeout
AER diagnostic captured two failing runs (`131101`, `131510`) and one clean control (`132038`):

Failing runs at first CFS (~4.84–4.87 s), T=0, HMB off, Gen2, single MSI-X vector:
- **EP (SSD 01:00.0):** AER uncorrectable `UE=0x4000` (**Completion Timeout**), CAP
  `0x1ee` First Error Pointer **14** (Completion Timeout), `DC=0x0002001f` (Device Status
  non-fatal error detected), `CE=0`, `CS=0x00100406`, `LC=0x10120000` (LinkCtl 0,
  LinkSta 0x1012), header log all zero.
- **RP (upstream root port):** local `UE=0`, `CE=0`; `CS=0x40100507` (status 0x4010, SERR
  signaled + cap list); `RST=0x24` (`UNCOR_RCV|NONFATAL_RCV`), `SRC=0x01000000` (source
  01:00.0), `RCMD=7`.
- At Linux timeout snapshot unchanged. After reinit: RP `RST=0x2c` (adds MULTI_UNCOR),
  EP `DC=0x0003001f` (CED+NFED), `CE=0x8000` (Header Log Overflow).
- `131510` completed strict test after reset: `VERDICT PASS ok=240 fail=0`; `131101` capture
  ended at round 34 with all matches.

Clean control (`132038`, T=45 s): `pre-hmb`, `queues-up`, `post-db-tick` after first Read all
`UE=0`, `CE=0`, `RST=0`, `SRC=0`, `DC=0x…001f`; no CFS; 28 partitions at 49.997 s; 240/240 PASS.

**Interpretation:** The SSD logged a non-posted PCIe Completion Timeout and sent ERR_NONFATAL;
root local AER clean; source identifies the SSD. Not UR/CA/ECRC/malformed TLP/replay/bad DLLP,
and no target abort in HMB-off runs. Completion Timeout has no received TLP header, so the
**exact timed-out request is not identified** (SQ fetch vs admin/other outbound read; note
first Read is 4 KiB aligned, PRP2=0, HMB off → no separate PRP list fetch needed).

### 3.3 Extended AER + Device Control 2 (`142736`)
Applied `pm9b1-v9-aer-dc2-delta.patch` on top of AER (`pci.c` now `4ff0b178…`, `Image 0a5717e1…`):
- **DCAP2:** RP `0x80000410`, EP `0x8001081f`; **DC2 `0x00000000` on both ends at every phase**
  (completion timeout enabled at default encoding, ASPM disabled both ends, MPS 128B, EP MRRS
  128B).
- **Second CFS during recovery:** `reset-pre-id` 8.000/8.030 s shows `csts=1`; admin Identify
  #14 submitted 8.059 s `precsts=1`; admin Set Features #15 submitted 8.152 s `precsts=3`
  — only **~93 ms after Identify submission**, far too fast to be Linux's 2 s I/O timeout.
  At `pre-hmb` 8.224 s: RP `RST=0x2c`, EP `DC=0x0003001f`, `CE=0x8000`. Controller still
  completes subsequent admin/I/O commands: 28 partitions at 8.863 s, reads succeed.
- **CFS stays latched while I/O works** after reset. Do **not** add unconditional CFS-triggered
  reset loops without understanding this.

### 3.4 Boot latency — `loglevel=4` (validated)
Changing only `loglevel=8`→`4` cut clean boot from 50.28 s `boot_completed=1` (zygote 33.8 s)
to ~16–17 s boot animation done (zygote 7.2 s). Cause: ~157 KB / 1,692 LibBpfLoader lines
during the synchronous 15.8 s `bpfloader` wait (~13.66 s at 115200 baud). Console shell and
KERN_ERR logs remain; `env_b-full-loglevel4.img` is default. `loglevel=4` clean boots observed
3/3 (133551, 135828, 142034 before queue-fix) — CFS appears less often with reduced logging but
is still handled.

### 3.5 Boot-only 2 s NVMe timeout (validated)
- Diagnostic HMB-off: `io_timeout=5` (`132713`) reset 10.74 s, partitions 11.63 s;
  `io_timeout=2` (`133054`) timeout 7.82 s, reset 7.94 s, partitions 8.80 s. Earlier failed 5 s
  test `072252` was HMB-allocated.
- Wrapper `134021` CFS loglevel8: reset 8.075 s, partitions 8.207 s, READY 8.289 s, restore
  30 s 8.305 s, `boot_completed=1` 52.26 s (was 80.0 s).
- Wrapper `133551`/`135828`/`142034` clean loglevel4: READY ~2.1–2.2 s, restore verified,
  ~16–17 s boot.

### 3.6 Runtime queue timeout bug (found by Codex audit; fixed)
After the 2 s early timeout, the existing NVMe block queue kept `q->rq_timeout = 2000 ms` even
though `nvme_core.io_timeout` returned to 30. Live check before fix:
`/sys/block/nvme0n1/queue/io_timeout = 2000`. Fixed with
`waitdrive-restore-queue-timeout.patch` (restore + readback verify both values; fatal-reboot if
unverified). Live test `142034`:
- log: `verified runtime nvme_core.io_timeout=30 s nvme0n1/queue/io_timeout=30000 ms`
- live: module **30**, queue **30000**, `boot_completed=1`, super p11, nvme `live`.

### 3.7 Other confirmed facts
- HMB off baseline: 31/31 HMB-off vs 3/7 HMB-allocated recovered after logged `CSTS=3` reset
  (mixed configs; causality unproven). Keep `nvme.max_host_mem_size_mb=0`.
- HMB target abort: `PCI_STATUS=0x1010` in 5/11 HMB-allocated vs 0/32 HMB-off reset warnings
  (sticky, no baseline). Separate experiment.
- SPI NOR not exposed: `# CONFIG_MTD is not set`, `# CONFIG_AW_MTD is not set`, `CONFIG_SPI=y`,
  DT `spi@4025000` disabled. Separate diagnostic kernel needed.
- NVMe `boot_a`/`vendor_boot_a`/`init_boot_a` = p5/p7/p9 (64/32/8 MiB), match bootstrap files.
- Stock U-Boot power/PERST#/training claim not established (stock TOC1 U-Boot `g63500d6`
  lacks PCIe/NVMe driver strings; diagnostic U-Boot is a different build).
- Armbian repeated polled completions are explained by missing `MSI_FLAG_PCI_MSIX` in its
  sunxi driver (Armbian commit `c7d76049…`, Orange Pi PR #144); Android already uses MSI-X.

---

## 4. What was tested and ruled out / not ruled out

Ruled out for early CFS: link Gen1 vs Gen2; 32-bit DMA mask (older diag run had sqdma
`0xff920000`, PRP `0xfb80e000` <4 GB and still CFS); shadow doorbells; MSI-X vector/queue
count; DMA queue address reuse (post-reset same SQ/CQ/PRP addresses work); host command
contents; wall-clock/bootdelay 30/50; hold-first-I/O to 37 s; full module list alone; previous
boot state; PRP-list fetch for this aligned 4 KiB command (PRP2=0); simple fixed delay.

Not ruled out: drive-internal/firmware first-command state; Allwinner inbound PCIe→DRAM
handling/initial host-link state; completion loss/delivery; recovery-time admin Identify
interaction; HMB interaction with reset (separate); power/PERST#/refclk sequencing (needs real
measurement).

---

## 5. Recommended next experiments (priority order)

1. **Understand the recovery-time CFS after reset.** New `reset-pre-id` shows csts=1 then CFS
   within ~93 ms of admin Identify #14. Instrument the interval between Identify submission and
   the next admin command; check whether the first SQE fetch after reset is the timed-out
   request and whether CFS clears on its own or stays latched. Do not add unconditional
   CFS-triggered resets.
2. **Controller-only reset before initial namespace scan.** Test whether reinitializing the
   controller before the first block read avoids CFS. Important nuance from Codex: success
   shows an initialization dependency but does **not** by itself separate host link state from
   SSD firmware state.
3. **PCIe link retrain only, with matched delay control.** Separate link/PHY effects from
   controller reset.
4. **Targeted submission-queue DMA placement experiment** (address/region changes) and
   controller outbound/admin reads; keep PRP fetch low priority for aligned 4 KiB.
5. **AER handler before acknowledgement** if status registers can be cleared before sampling;
   add any useful extended capability/status registers.
6. **Matched HMB experiments** (0/16/32/64 MiB) under identical conditions; track recovery
   separately from performance; baseline PCI status before I/O. Keep HMB off baseline.
7. **Physical PL11, PERST#, reference-clock measurements** across BootROM/U-Boot/kernel.
8. **Repeat CFS-path boots** with the queue-timeout-fixed wrapper; consider 1 s early timeout
   only later (do not rush; 2 s validated; runtime must stay 30 s).
9. **Wi-Fi enable path** (`aic8800_fdrv` load after SDIO enumerate), antenna removed.
10. **SPI NOR / SD-free**: separate diagnostic kernel with MTD/SPI support, enable spi@4025000,
    identify/backup chip, validate SPI U-Boot → NVMe boot images (p5/p7/p9), only then write
    boot partitions / SPI NOR and test with microSD removed. Preserve slot-A recovery until
    proven.
11. Final cleanup: remove `sunxi_pd_test.ko` from SSD vendor_dlkm, repair metadata/media_data/
    userdata, vbmeta signing, display/TFT, FBE, recovery, USB/thermal/BT validation.

---

## 6. How to operate / rebuild

### Host / serial / ADB
- Serial: **COM7 115200 8N1**. Board recovery shell on Android: `console:/ $`, root via `su 0`.
- Recovery helper: `scripts/ensure_slot_a_adb.py` (waits/polls serial, handles U-Boot fastboot
  CR/Ctrl-C/CR/`reset`, sets eth0 ADB as needed). Ethernet ADB target `192.168.1.251:5555`.
- Boot slot-B runner: `scripts/run_sd_bootstrap_boot.py` (writes slot B via ADB, verifies hashes,
  reboots, captures UART; `BOOT_CAPTURE_SECONDS` env controls capture; default 260).
- Update runner file hashes: `scripts/set_runner_files.py key=file:sha …`.
- Serial command helper: `scripts/uart_cmd.py COM7 'cmd1; cmd2' [wait]`.

### Rebuild production wrapper/images (WSL Debian)
```bash
wsl.exe -d Debian -- bash -lc "cd /mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe/scripts && bash build_bootstrap_waitdrive.sh"
```
This compiles `preinit_waitdrive.c` → `.aarch64` and builds `init_boot_b-waitdrive.img`
(gzip ramdisk) and `vendor_boot_b-gen2-cldo1on-waitdrive.img` (lz4 vendor ramdisk, strict 59
modules, Gen2+CLDO1on DTB, cmdline HMB off/aspm off). Always update runner FILES with new
hashes afterward.

### Kernel build environment (WSL)
- Source: `/home/dinhcap/cubie/stock/linux-5.15`; out: `/home/dinhcap/cubie/stock/out-stock`
- Toolchain: `/home/dinhcap/cubie/toolchain/clang-r450784d`
- **IMPORTANT:** source `drivers/nvme/host/pci.c` currently has **v9 instrumentation + AER +
  DC2 diagnostic patches** (`4ff0b178…`); `out-stock` currently contains the **DC2 diagnostic
  kernel** (`Image 0a5717e1…`), **not** the clean production kernel. Clean production kernel is
  preserved in `research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack/` and
  `boot_b-msiack.img`. Backups in WSL: `/home/dinhcap/cubie/stock/backup-v9-aer-prep/`
  (`pci.c.v9-orig` `915950e2…`, `pci.c.aer-orig` `febdd5ec…`).
- Build scripts:
  - `scripts/build_kernel_v9_aer.sh` — builds current source (skips patch if `diag_pm9_aer`
    present) to out-stock; log `build-image-v9-aer.log`.
  - `scripts/build_diag_v9_aer_images.sh` — AER-only images/artifacts.
  - `scripts/build_diag_v9_aer_dc2_images.sh` — AER+DC2 images/artifacts.
  - `scripts/build_diag_v9_aer_delay45.sh`, `build_diag_v9_aer_to5.sh`, `build_diag_v9_aer_to2.sh`
    — AER diag vendor variants.
  - `scripts/build_waitdrive_failtest.sh` — wrong-EXPECTED_MODEL fail-path test builder.
- Kernel exact make command in `research/23-stock-kernel-abi.md` §2.2 (LLVM=1, clang-r450784d,
  `WERROR=0`, BSP_TOP=bsp/). ABI (`vmlinux.symvers` `8a972542…`) preserved across diag builds.

### Diagnostic image hashes
- AER-only: `boot_b-msiack-diag-v9-aer.img` `99f102c3…`;
  `vendor_boot_b-diag-v9-aer.img` `0561acf7…`; delay45 `440bf4b4…`; to5 `9132de9a…`; to2 `8bcc3254…`
- AER+DC2: `boot_b-msiack-diag-v9-aer-dc2.img` `b57411be…`;
  `vendor_boot_b-diag-v9-aer-dc2-to2.img` `8bcc3254…`
- Strict diag init_boot: `init_boot_b-stockabi-strict.img` `f9c76386…`
- `hashes.txt` in `slot-b-rev1/` includes full list.

### Useful serial recovery facts
- Failed Android init reboots to **U-Boot fastboot**, not slot A; serial sequence CR, Ctrl-C,
  CR, `reset` exits (helper automates).
- `su 0 reboot` from NVMe Android returns to slot A (slot-B misc try is one-shot).
- To restore board to baseline after diag runs: ensure slot A, confirm runner FILES production,
  run `run_sd_bootstrap_boot.py`; or just leave on slot A recovery.

---

## 7. Key logs (in `logs/` unless noted)

- `uart-sd-bootstrap-nvme-20261220-142034.txt` — production baseline with queue-timeout fix
  (30 s / 30000 ms verified live).
- `...-142736.txt` — AER+DC2 diagnostic: DC2=0, reset-pre-id, recovery CFS within ~93 ms.
- `...-131101.txt`, `...-131510.txt` — AER failing runs (EP UE=0x4000, FEP 14, RP RST=0x24,
  SRC 01:00.0); `131510` 240/240 PASS after reset.
- `...-132038.txt` — AER clean control (T=45 s), no AER event, 240/240 PASS.
- `...-132713.txt` — AER `io_timeout=5` HMB-off: reset 10.74 s, partitions 11.63 s.
- `...-133054.txt` — AER `io_timeout=2`: partitions 8.80 s.
- `...-134021.txt` — wrapper CFS loglevel8 with 2 s timeout: reset 8.075 s, boot_completed 52.26 s.
- `...-133551.txt`, `...-135828.txt` — wrapper clean loglevel4 baseline (~16–17 s boots).
- `...-122428.txt` — timeout FATAL path; `...-123835.txt` — wrong-model FATAL path.
- `...-091343.txt` — old 3 s hold test showing `link=0x40000017`/CSC etc (legacy PCIe lead).
- `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\A5E-runtime-queue-20261220.txt` — Codex
  live inspection of queue-timeout bug.

---

## 8. Hard constraints / warnings for the next implementer

- **Do not remove the microSD** until SPI NOR U-Boot → NVMe boot images are independently
  validated and a recovery path is demonstrated. Keep slot A untouched/recoverable.
- **Never overwrite stock microSD boot0** (`655a7d27…`, 136 sectors). Never use obsolete
  `test-uboot-nvme-diag-auto*` packages.
- **Do not reflash the SSD whole image / write NVMe boot partitions** while userdata is live;
  preserve current userdata. SSD is not identical to the host raw image anymore.
- **Do not use `pci=nomsi`** (probe fails `-22`). Android uses MSI-X; Armbian's INTx issue is
  separate.
- Keep `nvme.max_host_mem_size_mb=0` unless a matched HMB experiment proves otherwise.
- Keep `regulator-always-on` on CLDO1 (and DCDC4/CLDO4/VMID).
- Keep the wrapper's timeout restoration verification; do not remove the block-queue
  `io_timeout=30000` restore or the fatal-on-unverified behavior.
- Do not add unconditional CFS-triggered resets: CFS appears during recovery and stays latched
  while subsequent I/O succeeds.
- Current kernel source/out-stock is diagnostic-patched; do not accidentally build a production
  kernel from it without reverting `pci.c` to the clean/production artifact.
- Board may be on slot-A recovery now; use runner/hashes from §2 to boot baseline.
