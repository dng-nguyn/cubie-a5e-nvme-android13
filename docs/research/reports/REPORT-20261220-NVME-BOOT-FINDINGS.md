# Cubie A5E · NVMe Android boot: consolidated findings (2026-12-20)

Companion/audit document for the handoff series:
- `HANDOFF-20261219-NVME-READ-FATAL.md`
- `HANDOFF-20261220-CLDO1-CFS.md`
- `HANDOFF-20261220-CFS-TIME-THRESHOLD.md` (sections 9–10 hold the latest state)

This report states what is **confirmed**, what was **tested and ruled out**, and what remains
**unresolved**, with the exact log files for independent checking. It deliberately separates
observations from hypotheses.

---

## 1. Hardware / software identity

| Item | Value |
|---|---|
| SoC | Allwinner A527 (`sun55iw3p1`), Radxa Cubie A5E |
| SSD | SAMSUNG **MZ9L4128HCHQ-00BH1** (PM9B1 128 GB), PCI `144d:a80b` |
| SSD firmware | `HPS4NHBV` (serial `S774NF0X151298`) |
| SSD type | Marvell-based controller, DRAM-less, HMB-capable (per public reports on the PM9B1 family) |
| Link | Gen1 ×1 or Gen2 ×1 both work; Gen2 negotiated `4.000 Gb/s` |
| U-Boot | `2018.07-00005-g63500d6` (10/14/2024-08:46), Allwinner BSP with `CONFIG_PCIE_ALLWINNER_RC=1`, `CONFIG_NVME=1` |
| Kernel | rebuilt `5.15.119-aiot-t527-android13-v1.0`, stock module ABI preserved (`vmlinux.symvers` `8a972542…`) |
| Android | 13 (TQ2A.230405.003.B2, userdebug, permissive) |
| Boot layout | microSD slot A = stock Android (recovery); microSD slot B = bootstrap kernel/ramdisk/DTB; Android system/data on NVMe slot `_a` |

U-Boot behaviour found in its source and confirmed by logs:
- `board_late_init()` calls `pci_init()` (`CONFIG_PCIE_ALLWINNER_RC`), which drives **PL11**
  (M.2 3.3 V enable) low 100 ms → high, pulses **PERST# (PH11)** low 100 ms → high, and trains
  the link, at ~4 s after U-Boot start.
- `board_quiesce_devices()` calls `sunxi_pcie_exit()`, which stops LTSSM / de-inits PHY/clocks but
  **keeps PL11 on**; this happens at kernel handoff (~7 s after U-Boot start).
- `bootdelay` from the env partition is honoured (tested with 30 s and 50 s).

---

## 2. The two faults

### Fault B — PCIe 1.8 V rail (CLDO1) dropped at ~31.88 s (solved)

Linux regulator core runs `regulator_init_complete_work` **30 s after `late_initcall_sync`**
(`drivers/regulator/core.c` line 6217, `msecs_to_jiffies(30000)`) and disables unused regulators.

- Before the fix, `axp2202-cldo1` (VCC18-PCIE per the Radxa schematic) was disabled at
  **31.883 s** in every no-MMC run: PCIe Data Link Layer Active dropped (`LnkSta 0x3011 →
  0x1011`), root AER uncorrectable showed **`0x4000` (Completion Timeout)**, and NVMe BAR reads
  returned `0xffffffff`.
- Marking `axp2202-cldo1` `regulator-always-on` in the DTB (plus DCDC4/CLDO4/VMID from earlier)
  removed that event. The endpoint then stays alive through the NVMe timeout/reset.
- Verified effect: strict diagnostic init (mandatory O_DIRECT, 4 KiB reads at 4 LBAs, SHA-256
  compared with host-image digests, all 60 rounds required) reported
  **`[child] VERDICT PASS ok=240 fail=0 expected=240`**. **Audit correction:** run `071343`
  passed **after** a controller reset — the reset warning is at 36.028 s and the full partition
  scan at 36.801 s, followed by the 240 matched reads. The reset-free strict diagnostic
  examples are `074423` (T=45) and `074915` (T=30). The independent audit reconstructed all
  48 new captures and found **25 complete strict passes** (23 after a logged `CSTS=3` reset,
  2 without), covering **6,000 verified 4 KiB sample records** at the four repeated offsets.

### Fault A — first NVM Read can trip `CSTS.CFS` (mitigated, root cause unresolved)

- The controller is healthy (`CSTS=0x1`, `CC=0x00460001`) immediately before the first NVM Read.
- The first Read SQE is valid: `op=0x02`, `nsid=1`, `slba=0`, `nlb=7`, 4 KiB-aligned PRP1,
  `prp2=0`, `control=0`, `dsmgmt=0`; doorbell offset `0x1008`, tail 1.
- Yet the controller can set **CSTS.CFS** on that read and never complete it. With the default
  `nvme_core.io_timeout=30`, the driver waits ~30 s, resets the controller, and I/O works after
  the reset.
- It is **probabilistic**: the same config and a ~5 s probe gave CFS in two waitdrive runs and a
  clean read in a third.

Confirmed host/driver facts (from instrumentation):
- Create CQ: `cdw10=0x01ff0001`, `cdw11=0x00000003` → qid 1, qsize 512, PC=1, IEN=1, IV=0,
  CQ `0xff900000`.
- Create SQ: `cdw10=0x01ff0001`, `cdw11=0x00010001` → qid 1, qsize 512, PC=1, CQID=1,
  SQ `0xff908000`.
- Doorbell capture (`pre_csts`/`post_csts` read around the `writel`):
  `pre_csts=0x00000001`, `post_csts=0x00000001`, `wr_ns≈250–375`.
- After a successful reset, the I/O queues are re-allocated at the **same DMA addresses**
  (`0xff908000`/`0xff900000`) and work — a bad queue address range is ruled out.
- Post-reset submissions can log `precsts=0x00000003` (CFS latched) while completing normally.

---

## 3. Experiments and outcomes (all with logs)

### 3.1 Time / delay sweeps (strict diag: 36 modules, Gen2 + CLDO1-on, HMB off, single MSI-X vector, v9 instrumented kernel)

| Delay T | Probe/queues (kernel s) | Result |
|---:|---:|---|
| 0 | 4.1–4.6 | CFS (many runs) |
| 15 s | 19.17 | CFS |
| 22.5 s | 26.68 | CFS |
| 26 s | 30.18 | CFS |
| 28 s | 32.18 | CFS |
| 29 s | 33.18 | CFS (×2) |
| 29 s + 3 s hold before first I/O | 33.15 (read at 37.04) | **CFS** |
| 30 s | 34.20 / 34.24 | **clean once** (`074915`, first read 34.4445 s), CFS once (`092028`, first read 34.4375 s; reset 64.700 s); identical runner hashes |
| 31 s | 35.22 | CFS |
| 32 s | 36.25 | CFS |
| 33 s | 37.18 | CFS |
| 34 s | 38.21 | CFS |
| 35 s | 39.19 | CFS |
| 36 s | 40.19 | CFS |
| 37 s | 41.26 | CFS |
| 38 s | 42.24 | CFS |
| 39 s | 43.20 | CFS |
| 40 s | 44.23 | CFS |
| 42 s | 46.19 | CFS |
| 44 s | 48.27 | CFS |
| 45 s | 49.20 | **clean** (`074423`) |
| ~75 s wrapper run | ~79.7 | clean (`073521`) |

Conclusion: **no reliable fixed delay**. T=30 and T=45 were clean while many adjacent values
CFS'd; the hold test shows delaying only the first I/O (read at 37 s) does not help. The audit
sharpened this: `074915` and `092028` had identical runner hashes and first logged NVM Reads at
34.4445 s and 34.4375 s, yet the former completed without a logged reset and the latter sampled
CFS and reset at 64.700 s. That refutes a reliable fixed delay at 30 s, but it does **not** prove
randomness, identify kernel time as the cause, or exclude effects of prior state, power
sequencing, signaling, firmware or DMA. A host command dump cannot establish what the SSD
fetched; a controller-internal silicon attribution is unverified absent device-specific source.

### 3.2 Wall-clock / drive power-on tests

| Test | Timing | Result |
|---|---|---|
| `bootdelay=30` env, T=0 | kernel starts 36.98 s after U-Boot start; probe at kernel 4.2 s (~40 s after U-Boot powered PL11) | **CFS** |
| `bootdelay=50` env, T=0 | kernel starts 56.97 s; probe at kernel 4.1 s (~57 s after PL11 power-on) | **CFS** |
| Normal T=40 full bootstrap | probe at kernel 44.5/45.7 s | clean 2/2 |

Conclusion: outcome is **not** determined solely by wall-clock time since U-Boot powered the
drive (bootdelay 30/50 with early probe at kernel ~4 s still CFS'd). The outcome tracks
kernel-relative/Kernel-state behaviour and remains non-deterministic in the observed cohort.

### 3.3 Config variations that did **not** change the early CFS

- Gen1 vs Gen2 (`max-link-speed` 1/2): CFS in both.
- Single MSI-X vector vs 8 vectors/8 queues: CFS in both.
- 32-bit DMA mask (`diag_dma32`, PRP1 < 4 GB): CFS.
- Shadow doorbell disable (`dbbuf=0`): CFS.
- HMB on (64 MiB) vs off: CFS at early probe in both.
- Full module list (59 modules) + diag init at T=0: CFS (`105717`).
- Clean (non-instrumented) kernel + diag config at T=40: CFS (`105111`).
- `nvme_core.io_timeout=5`: reset attempt at 10.6 s fails
  (`Device not ready; aborting reset, CSTS=0x3`), controller returns only ~41 s, Android init
  already dead.

### 3.4 Reset reliability depends on HMB

- HMB **off** (all diag configs): the 30 s timeout reset at ~36 s succeeded in all observed runs
  (20+), partitions `p1…p28` appear ~80 ms later.
- HMB **on**, waitdrive run: reset at 36 s failed (`resetting → deleting → (missing)`), device
  removed; Android init later failed.
- HMB **on**, full-d50 run: reset at 87 s (82 s after CFS) succeeded quickly.
  Single observation; do not over-generalise, but HMB-off is the reliable configuration.
- **Audit quantification (conditional on a logged `controller is down; will reset: CSTS=0x3`):**
  HMB **off** 31/31 runs subsequently exposed all 28 partitions; HMB **allocated** 3/7 did.
  These cohorts mix kernels, wrappers, timeouts, delays and module sets — this is **not** a
  matched controlled experiment and does not establish HMB as the cause or prove the drive can
  never work with HMB. Run `002752` recovered with HMB allocated. Keep `max_host_mem_size_mb=0`
  as the baseline; HMB remains a separate controlled experiment (0/16/32/64 MiB).

### 3.5 Clean full-Android boots (all with the full module list)

- `224505` (2026-12-19): Gen1, HMB off, v2 kernel, Android first-stage reached — **not a
  completed Android boot**: partition discovery was followed by failed access/read error.
  (Audit correction; do not count it as a successful boot.)
- `073521`: wrapper with ~75 s sleep, HMB on — clean at ~79.7 s.
- `082752`, `083508`: fixed 40 s sleep wrapper, HMB on — clean at 45.7 / 44.5 s.
- `114657`: waitdrive wrapper, HMB off — **clean at 4.93 s**, `sys.boot_completed=1` at 50.3 s.

These show a clean first read is possible at ~5 s with the right configuration/luck, and that the
CFS is a property of the controller/first-I/O interaction, not a simple "too early" rule.

---

## 4. Working solution: `preinit_waitdrive` (hardened revision)

Source `patches/android/option-a-v2/stockabi-nvme-diag/preinit_waitdrive.c`
(`8b9dc3f7…`, static binary `0741c76a…`). It replaces Android's `/init` in both the vendor
ramdisk and init_boot. The original 3/3-validated revision (`3430f45e…` / `221b0e43…`) was
hardened after the audit found two weaknesses (silent timeout → exec Android, and an `/init`
self-exec fallback). The hardened revision:

1. loads the vendor-ramdisk modules from `/lib/modules/modules.load` (59 modules = stock list
   minus `sunxi_pd_test.ko`) with `finit_module`; missing module list or sysfs mount failure is
   an explicit `SETUP_FAIL` fatal path; per-module failures are logged (`SETUP_WARN`) and
   readiness is still verified;
2. mounts sysfs privately at `/wait-sys` and polls for up to 150 s until **all** of:
   - `nvme0/state == live`,
   - `nvme0/model == SAMSUNG MZ9L4128HCHQ-00BH1` (unexpected model is fatal),
   - the required named partitions exist, verified by scanning `PARTNAME=` in each
     `nvme0n1p*/uevent`: **`super`, `metadata`, `userdata`**;
   - it logs `found=[...] missing=[...]` and the total partition count, distinguishing a
     missing controller, a model mismatch, a recovery timeout with incomplete partitions, and
     setup errors;
3. only on READY does it exec `/system/bin/init` (then `/init.android`) as PID 1. `/init` is
   **never** an exec candidate, so the wrapper cannot recursively restart itself.
4. on any fatal condition (setup error, unexpected drive, timeout/incomplete partitions, exec
   failure) it logs `FATAL: <reason>`, refuses to start Android, syncs, waits 3 s, and calls
   `reboot(RB_AUTOBOOT)` — on the slot-B bootstrap the one-shot misc try returns the board to
   the stock microSD slot-A recovery path. It does not loop.

Working images (slot-B bootstrap, hardened revision):

| Part | File | SHA-256 |
|---|---|---|
| boot_b | `boot_b-msiack.img` (clean rev1 + MSI ack fix) | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| vendor_boot_b | `vendor_boot_b-gen2-cldo1on-waitdrive.img` | `e80bc59ec0ade55095fb2955a00f0d6a4c6cb4297af7bdf802ce5e46269b30a4` |
| init_boot_b | `init_boot_b-waitdrive.img` | `5fc54f96cecf7a1a39ff7688bf6b090acbdd39cc58ed99a3ba18c7e9e1ee3562` |
| env_b (new baseline) | `env_b-full-loglevel4.img` (only `loglevel=8`→`4`) | `47b96f520c2656ba89e4ffd54c17cd1861ef346fb48c5a8c08fd17eca7fe5453` |
| env_b (verbose fallback) | `env_b-full.img` | `8ec6e73e5e0a3580254fed7618fc58aaed51df2f637dac0dc30f85a79263e88c` |

Wrapper messages are emitted at KERN_ERR (`<3>`) so `[preinit]` state/READY/FATAL lines remain
visible on the console with `loglevel=4`; kernel log buffering is unchanged.

Results of the original revision (3/3 boots; same boot_b/env_b, older vendor/init hashes
`be820f73…` / `b55ecd7a…`):

| Log | First read | Wrapper | Android |
|---|---|---|---|
| `113001` | CFS ~5 s | reset 36.05 s, parts 36.11 s, exec 36.17 s | `sys.boot_completed=1`, `pcie`, `_a`, sf+zygote running |
| `113951` | CFS ~5 s | reset 36.1 s, exec 36.2 s | `sys.boot_completed=1`, `pcie`, `_a`, sf+zygote running |
| `114657` | **clean** 4.93 s | exec 4.98 s | `sys.boot_completed=1` at 50.3 s |

### 4.1 Hardened-revision live validation and boot-latency result

| Log | Build / env | Outcome |
|---|---|---|
| `122428` | intermediate hardened build, loglevel8 | **Timeout FATAL path tested live** (a prefix bug in this intermediate build made the partition scan return 0): `FATAL: readiness timeout` at 155.764 s, refused Android init, reboot at 159.034 s, next boot was stock slot-A kernel (`yw@mrs-avril`). Proves timeout cannot silently launch Android and the bounded reboot returns to slot A. |
| `122956` | hardened build, loglevel8 | CFS warning 35.979 s → reset → 28 partitions 36.111 s → found `super,metadata,userdata` → READY 36.175 s → Android `boot_completed=1` at 80.0 s; live `pcie`, `_a`, userdata `nvme0n1p28`, super `nvme0n1p11`, zero `mmcblk` devices. |
| `123835` | fail-path test (wrong `EXPECTED_MODEL`), loglevel8 | `state=live` 4.998 s → `FATAL: unexpected NVMe model [SAMSUNG MZ9L4128HCHQ-00BH1], expected [NO-SUCH-DRIVE-FAILTEST]` at 5.430 s → refused Android init → reboot 39.236 s (~31 s delay while the NVMe was still stalling) → stock slot-A kernel. Model-mismatch fatal path proven. Fail-path builder: `scripts/build_waitdrive_failtest.sh`. |
| `124040` | model-gated wrapper, loglevel4 | Wrapper messages were `<6>` so hidden at loglevel 4; Android booted (`boot_completed=1`), event log boot animation done 17.16 s. |
| `125420` | **final `<3>` wrapper, loglevel4** | preinit start 0.542 s; modules ok=59 at 1.881 s; `nvme0.state=live parts=28 found=[super,metadata,userdata] missing=[]` at 2.111 s (**clean first read, no CFS**); READY 2.122 s; Android `boot_completed=1`, `pcie`, `_a`, userdata p28, super p11; event log: zygote `boot_progress_start` 7.216 s, `enable_screen` 15.649 s, boot animation done **17.033 s**. |

**Boot-latency result:** changing only `loglevel=8` → `4` (same kernel, DTB, wrapper, HMB-off,
Gen2, CLDO1-on) cut Android startup from **50.28 s `boot_completed=1`** (clean `114657`,
loglevel8) to **~17 s boot animation done** (`125420`, loglevel4), with zygote at 7.2 s vs
33.8 s. Previously `bpfloader` synchronously waited 15.8 s while ~157 KB (1,692 LibBpfLoader
lines) went out at 115200 baud; the event-log zygote start shows that wait collapsed. The
console recovery shell (`console:/ $`) and KERN_ERR-level messages remain available. Two
loglevel4 boots completed Android; both had clean NVMe reads. A CFS-assisted loglevel4 boot
(expected ~30 s timeout + fast boot) has not yet been recorded. The runner's default `env_b`
now points at `env_b-full-loglevel4.img`; `env_b-full.img` is retained as the verbose fallback.

### 4.2 Boot-only 2 s NVMe I/O timeout — CFS recovery cut to ~8 s

Diagnostic tests with HMB off, CLDO1 always-on, Gen2 ×1, single MSI-X vector:

| Log | `nvme_core.io_timeout` | CFS / timeout | Reset warning | 28 partitions |
|---|---:|---:|---:|---:|
| `132713` | 5 s | first CFS 4.87 s, timeout sample 10.63 s | 10.74 s | **11.63 s** |
| `133054` | 2 s | timeout sample 7.82 s | 7.94 s | **8.80 s** |

The earlier failed 5 s experiment (`072252`) used HMB allocated; with the HMB-off baseline
the reset succeeds reliably. The wrapper now mounts sysfs **before** loading modules, reads
`/sys/module/nvme_core/parameters/io_timeout` (30), writes **2**, logs
`boot-only nvme_core.io_timeout 30 -> 2 s`, and after READY writes the original value back
before exec'ing Android init. If the parameter is unavailable/unwritable it logs
`SETUP_WARN` and continues with the built-in 30 s value.

Live wrapper results (source `1f16eabf…`, binary `1e0c24e6…`):

| Log | Path | Timeline |
|---|---|---|
| `133551` | clean, loglevel4 | set 30→2 at 0.565 s; modules ok=59 at 1.757 s; live parts=28 at 2.082 s; READY 2.099 s; restored 30 at 2.099 s |
| `134021` | CFS, loglevel8 | set 30→2 at 1.897 s; live 5.092 s; reset warning **8.075 s**; 28 partitions **8.207 s**; READY **8.289 s**; restored 30 at 8.305 s; `boot_completed=1` **52.26 s** (was 80.0 s with 30 s timeout) |
| `135828` | clean, loglevel4 (final baseline) | set 30→2 at 0.561 s; modules ok=59 at 1.801 s; live parts=28 at 2.140 s; READY 2.157 s; restored 30 s; `boot_completed=1`, pcie, `_a`, p28/p11, nvme `live`; boot animation done **16.179 s** |

This preserves the normal 30 s runtime I/O timeout and removes ~28 s from CFS-assisted boots.
It needs repeated CFS-path validation; a 1 s value may be tested later but 2 s is the current
safe baseline.

### 4.3 Runtime queue-timeout restoration bug (found by Codex audit, fixed)

Restoring only `/sys/module/nvme_core/parameters/io_timeout` left the already-created block
queue at the boot-time shortened timeout:

```
/sys/module/nvme_core/parameters/io_timeout = 30
/sys/block/nvme0n1/queue/io_timeout        = 2000   (bug; expected 30000 ms)
```

The NVMe tag set copies `NVME_IO_TIMEOUT` into `q->rq_timeout` when the queue is created, so
the block queue keeps 2 s unless updated directly. The Codex
`waitdrive-restore-queue-timeout.patch` was applied: after READY, the wrapper restores **both**
`nvme_core.io_timeout` (30 s) and `nvme0n1/queue/io_timeout` (30000 ms), verifies both by
readback (retrying up to ~2 s if the queue attribute lags), and takes the fatal-reboot path
if verification fails instead of starting Android with an unverified timeout.

Live validation `142034` (final images `e80bc59e…` / `5fc54f96…`):

- boot log: `verified runtime nvme_core.io_timeout=30 s nvme0n1/queue/io_timeout=30000 ms`
- live after boot: module parameter **30**, queue io_timeout **30000**, `boot_completed=1`,
  super p11, nvme `live`.

Notes:
- `nvme.max_host_mem_size_mb=0` (HMB off) is the working baseline (see 3.4).
- Earlier fixed-delay bootstrap (`full-d40`, HMB on) also booted 2/2 but failed at 50 s sleep;
  it is superseded by the waitdrive design.
- Gen2 + `regulator-always-on` on CLDO1 is part of the DTB (`dtb-slot-a-gen2-cldo1on.dtb`,
  `6134ac2f…`).

---

## 5. Wi-Fi / AIC8800 findings (NVMe boot)

- `sunxi_rfkill`, `aic8800_bsp`, `aic8800_btlpm`, `cfg80211`, `mac80211` load.
- The SDIO host (`4021000.sdmmc`) probes before the chip is powered and fails
  (`cmd 52/5 RE`, then powers off); this also happens on the stock slot-A boot.
- After `echo 1 > /sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/power_state` and
  `.../scan_device`, the card enumerates: `/sys/bus/sdio/devices/mmc0:390b:1`, `mmc0:390b:2`.
- `aic8800_fdrv` is never loaded automatically on the fresh `/data` (the early-boot
  `wireless_hwinfo` ran before the card existed). Manual
  `insmod /vendor_dlkm/lib/modules/aic8800_fdrv.ko` creates **`wlan0`**
  (MAC `20:f7:59:9b:56:48`).
- Conclusion: Wi-Fi hardware/driver are functional; only the enable/module-load path needs work
  (or a persistent rule). The user removed the antenna, so Wi-Fi is not in use.

---

## 6. Automation / recovery built this session

- `scripts/ensure_slot_a_adb.py`
  - waits passively on COM7, elicits `console:/` with a bare CR once userspace markers are seen;
  - sends short unquoted `su 0 …` commands (a long quoted `sh -c` line previously left the shell
    at a `>` continuation prompt, breaking sweeps);
  - detects U-Boot **fastboot** (`sunxi_fastboot`, `=>`) or prolonged serial silence and sends
    the documented exit sequence CR / Ctrl-C / CR / `reset`. It recovered the board from fastboot
    twice unattended.
- `scripts/set_runner_files.py` — updates runner FILES entries by filename (hash auto-computed).
- `scripts/run_delay_sweep2.py` — unattended delay sweep with the above recovery; `WORKING_FILES`
  now points at the waitdrive config.
- `scripts/uart_cmd.py`, `scripts/uart_reboot_capture.py` — serial command/reboot capture helpers.
- `scripts/build_bootstrap_waitdrive.sh` — builds the waitdrive init_boot + vendor_boot.
- `scripts/build_bootstrap_full_all.sh <sec>` — fixed-delay full bootstrap (for reference).
- `scripts/build_diag_delay_vendor.sh <ms>` / `build_diag_delay_hold_vendor.sh <ms>` — strict diag
  delay/hold variants.

Recovery facts:
- Android serial console uses `console:/ $`; root via `su 0`.
- A failed Android init reboots to **U-Boot fastboot**, not slot A; the fastboot serial sequence
  recovers it.
- `su 0 reboot` from the NVMe Android goes back to slot A (the slot-B misc try is one-shot).

---

## 7. Ruled out (strong evidence) / not ruled out

Ruled out for the early CFS:
- PCIe link generation (Gen1 vs Gen2), 32-bit DMA, shadow doorbells, MSI-X vector count,
  queue count, DMA addresses above 4 GB, queue DMA address reuse, host-built command contents.
- Wall-clock time since U-Boot powered PL11 (bootdelay 30/50 with early probe still CFS).
- "First read must be late": holding the first I/O to 37 s still CFS'd.
- Missing modules alone: full 59-module list at T=0 still CFS'd once.
- Previous boot state: an early probe right after a clean full NVMe Android session still CFS'd.

Not ruled out / open:
- Drive-internal state/initialisation influenced by the exact power/reset sequence (U-Boot PL11
  off/on + PERST# pulses + Linux PERST# pulse) and/or by earlier I/O history.
- A host-side race in the BSP PCIe/NVMe path that is sensitive to memory/config/initialization
  ordering (probabilistic; influenced by HMB and module set).
- Memory mapping/visibility or initialization-order problems; queue DMA address reuse after
  reset weakens a permanently inaccessible-range hypothesis but does not eliminate these.
- HMB interaction with controller reset (31/31 HMB-off vs 3/7 HMB-on recoveries conditional on a
  logged `CSTS=0x3` reset warning; mixed configurations, causality unproven).
- **SSD live state vs host image:** the host raw image file is unchanged since the original
  provisioning, but the physical SSD is **not** unchanged — live Android has written to
  `userdata` (audit saw 1,871 completed write I/Os, 70,552 sectors, later 71,040 sectors). The
  accurate statement is "no subsequent whole-image reflash"; **preserve the live userdata** and
  do not reimage over current data.
- **SPI NOR access:** the live kernel config has `# CONFIG_MTD is not set` and
  `# CONFIG_AW_MTD is not set` (SPI core `CONFIG_SPI=y` is present), and the live DT disables
  `spi@4025000` (`status = "disabled"`). This explains the missing `/proc/mtd` and MTD class; it
  does not establish that the physical flash chip is absent. Enabling the DT node alone is
  insufficient; SPI/MTD bring-up needs a separate diagnostic kernel build while keeping the
  working NVMe kernel intact. The existing SPI packaging work
  (`research/20-bootdevices-spi-integration.md`) remains an offline candidate to validate.
- **NVMe boot partition sizing:** live links resolve `boot_a`→`nvme0n1p5` (64 MiB),
  `vendor_boot_a`→`nvme0n1p7` (32 MiB), `init_boot_a`→`nvme0n1p9` (8 MiB); capacities match
  the 64/32/8 MiB bootstrap files. Size compatibility does not prove the SPI-loaded U-Boot
  selects/loads those images from NVMe; that must be validated before committing SPI NOR.
- **Boot-latency update:** `loglevel=4` was tested live and reduced boot to ~17 s (see §4.1);
  `bpfloader` wait collapsed (zygote at 7.2 s vs 33.8 s). Still to record: a CFS-assisted
  loglevel4 boot, exact `bpfloader` wait via event/logcat, and first usable display time.
  HMB experiment remains separate: compare 0/16/32/64 MiB under matched conditions (controller
  reports 16 MiB minimum, normally 64 MiB) and measure recovery reliability and storage
  performance separately.
- **New lead — PCIe ERR_NONFATAL (from independent Codex research):** the instrumented
  Allwinner PCIe status `PCIEDIAG link=` reads application offset `0xE0C` (`SII_INT_1`); bit 26
  is `RADM_NONFATAL_ERR` (receipt of a PCIe ERR_NONFATAL message, write-1-to-clear, sticky).
  Across archived instrumented runs, bit 26 was present in **40/40** sampled-CFS HMB-off runs
  and absent in 3/3 clean initial partition-discovery runs (selected configs, not a controlled
  trial). In the 3 s hold test `091343`: first Read submitted 36.497 s, `link=0x04000017` at
  36.876 s, `CSTS=0x3` at 37.064 s. The existing diagnostic AER fields read the root port
  twice and never captured endpoint AER/header log or Root Error Source ID, so "no AER errors"
  is not established. Armbian's separate repeated polled-completion failures match a known
  missing `MSI_FLAG_PCI_MSIX` in its sunxi PCIe driver (Armbian commit `c7d76049…`, Orange Pi
  PR #144); Android already advertises MSI-X, so that is an Armbian-specific explanation, not
  the Android CFS root cause.
  **AER capture completed (see §9):** the SSD endpoint logs `UE=0x4000` (Completion Timeout,
  First Error Pointer 14) and sends ERR_NONFATAL (`RST=0x24`, source `01:00.0`) at first CFS;
  root-port local AER is clear; header log is empty. A clean first Read with the same patch
  shows no AER event at all. The exact timed-out request address is still unknown.
- **U-Boot power/reset claim correction:** the original stock microSD TOC1 U-Boot binary
  (`g63500d6`, 2024-10-14) lacks the PCIe/NVMe driver strings present in the separate
  diagnostic U-Boot (`g5bc5060`, 2026-12-19). The earlier statement that stock U-Boot powers
  PL11, pulses PERST# and trains PCIe is **not established** by the binary/UART evidence.
  The `bootdelay=30/50` tests only show extra U-Boot wait did not reliably help; they do not
  eliminate SSD power-on/reset sequencing as a cause. Verify actual PL11/PH11/reference-clock
  edges before ruling that out.
- **HMB target abort observation:** across 43 explicit `CSTS=3` reset warnings, endpoint
  `PCI_STATUS=0x1010` (received target abort, `0x1000`, plus `0x10`) appeared in 5/11
  HMB-allocated runs vs 0/32 HMB-off runs. Sticky status without pre-I/O baseline; does not
  establish causality. Keep HMB separate.

---

## 8. Next steps

1. **Preserve the working baseline and recovery.** Keep the hardened wrapper images
   (`e80bc59e…` / `5fc54f96…`), `boot_b-msiack.img`, `env_b-full-loglevel4.img` and the
   verbose fallback `env_b-full.img`; keep microSD slot A untouched and preserve live userdata.
   Wrapper READY, timeout-FATAL, model-mismatch-FATAL, clean loglevel4 and CFS+2 s-recovery
   paths are now validated live; still repeat matched warm/cold boots (including a
   CFS-assisted loglevel4 boot) counting clean vs reset-assisted separately.
2. **AER capture is complete (see §9); follow up on the Completion Timeout.**
   The endpoint logs a PCIe Completion Timeout and ERR_NONFATAL on the first Read, with no
   root-port local error and no TLP header. Next:
   - capture **Device Control 2** (Completion Timeout Value/Enable) and the AER mask/severity
     decode on both ends, before and after first I/O;
   - instrument the AER handler before it acknowledges/clears status if registers can disappear;
   - correlate the timeout with the initial host link/ATU state, and test a host-initiated
     controller reset/retrain *before* the first namespace scan (if that always works, the
     problem is initial host-link state rather than drive firmware);
   - if a valid TLP header ever appears, map it to SQ/CQ/PRP; completion timeout alone does not
     identify the address.
   Early recovery is now handled by the wrapper's boot-only 2 s timeout (§4.2). A 1 s value is a
   possible later experiment; do not change the normal 30 s runtime timeout.
3. **Verify the real power/reset sequence.** Instrument or measure PL11, PH11/PERST# and the
   reference clock across BootROM/U-Boot/kernel; do not assume the stock U-Boot powers and
   trains PCIe (its binary lacks the diagnostic driver strings). This reopens SSD power-on
   sequencing as a testable hypothesis alongside the AER lead.
4. **Boot latency follow-up.** `loglevel=4` is now the working env baseline (~17 s clean boot
   animation done); CFS + 2 s timeout + loglevel8 boot_completed was 52.26 s. Record a
   CFS-assisted loglevel4 boot, exact `bpfloader` duration via event/logcat, and first usable
   display time. Keep BPF and serial console available; no need to disable BPF.
5. **HMB controlled experiment (separate from boot timing):** freeze working kernel, DT,
   loader options, queue topology, logging and wrapper; compare `max_host_mem_size_mb` 0, 16,
   32, 64 under matched conditions. Verify actual allocation/enablement each boot, recovery
   outcomes (link failures, CFS, recovery, partitions, Android completion), and only on stable
   boots compare non-writing direct reads across a broad immutable range (fixed seed, queue
   depth, thermal state; median/p99 latency, IOPS, errors, resets). Keep HMB off unless a
   setting shows comparable recovery and repeatable performance benefit.
6. **Wi-Fi:** load `aic8800_fdrv` in the enable path (vendor HAL or init rule) if needed;
   association/throughput untested, antenna removed.
7. **SD-free / SPI NOR:** only after independent SPI loader validation and recovery path are
   demonstrated. Bring up SPI/MTD in a separate diagnostic build (current kernel lacks
   `CONFIG_MTD`/`CONFIG_AW_MTD`, DT `spi@4025000` disabled); establish a recoverable access
   path, identify the actual device, back up its contents, then validate the candidate loader
   reading NVMe `boot_a`/`vendor_boot_a`/`init_boot_a` (p5/p7/p9, 64/32/8 MiB) before writing
   SPI NOR or boot partitions. Preserve live userdata; do not reflash the whole image.

---

## 9. AER snapshot results (2026-12-20)

The Codex AER patch (`nvme.diag_pm9_aer=1`, read-only config snapshots) was applied to a
disposable copy of the v9 instrumented source (`pci.c` patched hash `febdd5ec…`; original
`915950e2…`), rebuilt without ABI change (`Image ed046b3c…`, `vmlinux.symvers`
`8a972542…` unchanged, `diag_pm9_aer` in `System.map`).

Artifacts: `boot_b-msiack-diag-v9-aer.img` `99f102c3…`,
`vendor_boot_b-diag-v9-aer.img` `0561acf7…` (T=0),
`vendor_boot_b-diag-v9-aer-delay45.img` `440bf4b4…` (clean control),
`vendor_boot_b-diag-v9-aer-to5.img` `9132de9a…`,
`vendor_boot_b-diag-v9-aer-to2.img` `8bcc3254…`.

### Failing first read (two runs: `131101`, `131510`)

Both used HMB off, Gen2 ×1, single MSI-X vector, T=0, and reproduced the same event:

| Field | Root port (upstream) | SSD endpoint (01:00.0) |
|---|---|---|
| PCI CS | `0x40100507` — status `0x4010` (SERR signaled + cap list) | `0x00100406` — status `0x0010` (cap list only) |
| DevCtl/DevSta | `DC=0x0000201f` | `0x0000001f` → **`0x0002001f`** (DEVSTA non-fatal error detected) |
| Link Ctl/Sta | `LC=0xb0120000` (LinkCtl 0, LinkSta `0xb012`) | `LC=0x10120000` (LinkCtl 0, LinkSta `0x1012`) |
| AER uncorrectable | `UE=0x00000000` | **`UE=0x00004000` = Completion Timeout** |
| AER correctable | `CE=0` | `CE=0` |
| AER cap / first error | `CAP=0x000000a0` | `CAP=0x000001ee`, **First Error Pointer `0x0e` (14) = Completion Timeout** |
| Header log | all zero | all zero |
| Root error status/source | **`RST=0x24`** (`UNCOR_RCV|NONFATAL_RCV`), **`SRC=0x01000000`** (source `01:00.0`) | n/a |

Sequence (run `131510`): first CFS sample 4.844/4.871 s; timeout sample 35.980/36.006 s with
the same EP `UE=0x4000`; reset warning 36.081 s; after reinit (`pre-hmb` 36.32 s) RP
`RST=0x2c` (adds `MULTI_UNCOR_RCV`), EP `DC=0x0003001f` (correctable+non-fatal detected),
EP `CE=0x8000` (Header Log Overflow); 28 partitions 36.961 s; **`VERDICT PASS ok=240
fail=0`**. The other failing run `131101` captured rounds 1–34, all MATCH, before the capture
ended. These are selected engineering runs, not a failure-rate measurement.

### Clean control (`132038`, T=45 s delay)

`pre-hmb`, `queues-up` and **`post-db-tick` after the first Read** all showed RP/EP:
`UE=0`, `CE=0`, `RST=0`, `SRC=0`, `DC=0x…001f`; no CFS; 28 partitions at 49.997 s;
**`VERDICT PASS ok=240 fail=0`**. So a successful first Read produced no AER event at all.

### What it means / what is still unknown

- The SSD logged a **Completion Timeout for a non-posted request** and sent ERR_NONFATAL to
  the root port; the root's local uncorrectable/correctable status was clear and the error
  source identifies the SSD (`01:00.0`). This is not an unsupported request, completer abort,
  ECRC/malformed TLP, replay/bad-DLLP, or (in these HMB-off runs) a target abort.
- Completion Timeout has no received TLP header to log (`HDR` all zero), so the **exact
  timed-out request address is not identified**. It could be the I/O SQ fetch, a PRP data
  read, or another SSD outbound read. After reset the same PRP address (`0x107c66000` in
  `131101`) works, so it is not a permanently bad buffer.
- A >4 GB address problem is not sufficient: the earlier `dma32` run (`231057`, older v4
  config) had `sqdma=0xff920000`, `prdma=0xfb80e000` (both <4 GB) and still hit CFS. (That
  run later lost the link before the CLDO1 fix, but the early CFS was real.)
- Next useful experiment: capture **Device Control 2** (Completion Timeout value/enable) and
  the endpoint's completion-timeout configuration; instrument the AER handler before it
  acknowledges/clears status if needed; and test a host-initiated controller reset/retrain
  before the first namespace scan to distinguish an initial host-link state problem from a
  drive-internal first-command issue.

### Extended AER + Device Control 2 capture (run `142736`)

Applied `pm9b1-v9-aer-dc2-delta.patch` on top of the AER patch (`pci.c` `4ff0b178…`), rebuilt
`Image 0a5717e1…` (ABI unchanged). Images: `boot_b-msiack-diag-v9-aer-dc2.img` `b57411be…`,
`vendor_boot_b-diag-v9-aer-dc2-to2.img` `8bcc3254…` (T=0, `io_timeout=2`).

- **Device Capabilities/Control 2** (same at pre-hmb, queues-up, first-cfs, timeout,
  reset-pre-id and reinit): RP `DCAP2=0x80000410`, EP `DCAP2=0x8001081f`; **`DC2=0x00000000`
  on both ends** (completion timeout enabled at default encoding, ASPM off, MPS 128B, EP MRRS
  128B).
- **Second CFS during recovery:** `reset-pre-id` at 8.000/8.030 s shows `csts=1`; admin
  Identify #14 submitted 8.059 s with `precsts=1`; admin Set Features #15 submitted 8.152 s
  with `precsts=3` — the second CFS appears **~93 ms after Identify submission**, far too fast
  to be Linux's 2 s I/O timeout. At `pre-hmb` 8.224 s: RP `RST=0x2c` (multiple uncorrectable
  reports), EP `DC=0x0003001f` (correctable+non-fatal detected), `CE=0x8000` (Header Log
  Overflow). The controller still completes subsequent admin and I/O commands: 28 partitions
  appear at 8.863 s and reads succeed. CFS remains latched while I/O works — do **not** add
  unconditional CFS-triggered reset loops.

## 10. Log index (selection)

- `logs/uart-sd-bootstrap-nvme-20261220-071343.txt` — strict 240/240 PASS **after** controller
  reset warning at 36.028 s (partitions 36.801 s), CLDO1 fix.
- `logs/uart-sd-bootstrap-nvme-20261220-074423.txt`, `074915.txt` — reset-free strict passes
  (T=45 and T=30).
- `logs/uart-sd-bootstrap-nvme-20261220-092028.txt` — T=30 matched-hash run: first read 34.437 s,
  CFS, reset 64.700 s (contrast with reset-free 074915 at 34.444 s).
- `logs/uart-sd-bootstrap-nvme-20261220-001442.txt`, `001850.txt` — doorbell/SQE capture, 3 s hold.
- `logs/uart-sd-bootstrap-nvme-20261220-002308.txt` — reset at 36 s, same queue addresses, 28 partitions.
- `logs/uart-sd-bootstrap-nvme-20261220-074423.txt` — T=45 diag clean.
- `logs/uart-sd-bootstrap-nvme-20261220-075820.txt` … `104518.txt` — delay sweep T=22.5–44 (CFS).
- `logs/uart-sd-bootstrap-nvme-20261220-090652.txt` — bootdelay=30, CFS.
- `logs/uart-sd-bootstrap-nvme-20261220-100817.txt` — bootdelay=50, CFS.
- `logs/uart-sd-bootstrap-nvme-20261220-105111.txt` — clean kernel + diag config T=40, CFS.
- `logs/uart-sd-bootstrap-nvme-20261220-105717.txt` — full 59-module diag at T=0, CFS.
- `logs/uart-sd-bootstrap-nvme-20261220-110212.txt` — full-d50, CFS + Android init failure.
- `logs/uart-sd-bootstrap-nvme-20261220-113001.txt`, `113951.txt`, `114657.txt` — original waitdrive boots.
- `logs/uart-sd-bootstrap-nvme-20261220-122428.txt` — hardened wrapper timeout FATAL path,
  refused Android, reboot to slot A.
- `logs/uart-sd-bootstrap-nvme-20261220-122956.txt` — hardened wrapper CFS→reset→READY→
  Android boot_completed at 80.0 s (loglevel8).
- `logs/uart-sd-bootstrap-nvme-20261220-123835.txt` — fail-path wrong-model test: FATAL
  unexpected model, refused Android, reboot to stock slot A.
- `logs/uart-sd-bootstrap-nvme-20261220-124040.txt` — first loglevel4 boot (wrapper logs hidden
  at `<6>`), Android boot animation done 17.16 s.
- `logs/uart-sd-bootstrap-nvme-20261220-125420.txt` — final `<3>` wrapper + loglevel4: READY at
  2.122 s, clean NVMe, boot animation done 17.033 s.
- `logs/uart-sd-bootstrap-nvme-20261220-091343.txt` — 3 s hold test with PCIe `link=0x04000017`
  at 36.876 s and `CSTS=0x3` at 37.064 s (Codex ERR_NONFATAL lead).- `logs/uart-sd-bootstrap-nvme-20261220-131101.txt`, `131510.txt` - AER diag, T=0, two failing
  runs: EP AER Completion Timeout (`UE=0x4000`, first error 14), RP `RST=0x24`, `SRC=01:00.0`;
  reset, then 240/240 PASS (`131510`).
- `logs/uart-sd-bootstrap-nvme-20261220-132038.txt` - AER diag, T=45 s, clean control: no AER
  event before or after first Read, no CFS, 240/240 PASS.
- `logs/uart-sd-bootstrap-nvme-20261220-132713.txt` - AER diag, `nvme_core.io_timeout=5`:
  reset 10.74 s, partitions 11.63 s (HMB off).
- `logs/uart-sd-bootstrap-nvme-20261220-133054.txt` - AER diag, `nvme_core.io_timeout=2`:
  timeout 7.82 s, reset 7.94 s, partitions 8.80 s.
- `logs/uart-sd-bootstrap-nvme-20261220-133551.txt` - final wrapper, loglevel4, clean: timeout
  30→2 s at 0.565 s, READY 2.099 s, restored 30 s.
- `logs/uart-sd-bootstrap-nvme-20261220-134021.txt` - final wrapper, loglevel8, CFS: reset
  8.075 s, partitions 8.207 s, READY 8.289 s, restored 30 s, boot_completed 52.26 s.
- `logs/uart-sd-bootstrap-nvme-20261220-135828.txt` - final baseline clean loglevel4 boot with
  the 2 s early-timeout wrapper; READY 2.157 s, timeout restored 30 s, boot animation done
  16.179 s; live pcie, `_a`, p11/p28.
- `logs/uart-sd-bootstrap-nvme-20261220-142034.txt` - final wrapper with queue-timeout restore:
  `verified runtime nvme_core.io_timeout=30 s nvme0n1/queue/io_timeout=30000 ms`; live values
  30 / 30000 confirmed; boot_completed=1.
- `logs/uart-sd-bootstrap-nvme-20261220-142736.txt` - AER+DC2 diagnostic, T=0, io_timeout=2:
  DC2=0 both ends; recovery CFS within ~93 ms of Identify submission, RST=0x24->0x2c,
  CE=0x8000; partitions at 8.863 s, reads succeed.

## 11. SD-free SPI NOR -> NVMe boot (2026-12-20 evening)

Full details and hashes: `HANDOFF-20261220-SD-FREE-BOOT-SUCCESS.md`.

- SPI NOR (`w25q128fw`, `ef6018`) boot chain works end to end with the microSD removed:
  BROM -> SPI `boot0` -> TOC1 (`u-boot`, `monitor`, `scp`, `dtb`) -> `aw-prod` U-Boot ->
  PM9B1 NVMe -> Linux 5.15.119 -> `preinit_waitdrive` -> Android 13 slot A.
- Progression: R2 (SPI0 50 MHz + board-radxa DTB + `spi_board0`) -> R3 (NVMe legacy block
  lookup for automatic boot) -> R4 (CE 3.0 + `CONFIG_SHA256` + aligned NVMe bounce buffer +
  `sha1_hash[65]` fix, `CMD_GPT` removed to fit 524,288 B) -> R5 (R4 + `CONFIG_SUNXI_COMP_NONE=y`).
- R4 reached `A5E: vbmeta SHA-256 cafef04f...` but `bootm` failed with
  `Error: Bad gzipped data` / `gzip compressed: uncompress error -1`: the vendor config
  `CONFIG_SUNXI_COMP_GZ=y` forced gzip decompression of the raw arm64 `Image`. R5 switches
  the compression choice to NONE (one instruction / 4 bytes in `u-boot.bin`; 2 blocks / 12
  bytes in the packed SPI image) and matches the working stock microSD U-Boot behavior.
- R5 image `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` flashed and
  full 16 MiB readback verified (`unchanged=4094 written=2 verified=4096`).
- Verification (microSD removed): 1 cold boot (`uart-sd-free-coldboot-r5-20261220.txt`;
  `BOOTEVENT OFF` 17.70 s) + 2 warm reboots (`uart-sd-free-warmreboot-r5-20261220.txt` 19.39 s,
  `uart-sd-free-warmreboot2-r5-20261220.txt` 17.77 s), all `boot_completed=1`,
  `boot_devices=soc@3000000/4800000.pcie`, slot `_a`, super `nvme0n1p11`, userdata
  `nvme0n1p28`, no `mmcblk*`, NVMe `live`, `io_timeout=30` / queue `30000` ms, `/data` f2fs
  on `dm-6`, zygote/surfaceflinger running. No CFS occurred in these three boots.
