# Cubie A5E NVMe Handoff — 2026-12-20 ~08:00
## First-read CFS is time-dependent; Android boots from NVMe when NVMe probe is delayed

Supersedes `HANDOFF-20261220-CLDO1-CFS.md` (which superseded the 2026-12-19 handoff).

---

## 0. TL;DR / state right now

**FULL ANDROID BOOT FROM NVMe WORKS (2/2 runs).**

- Working config = `boot_b-msiack.img` (clean rev1 + MSI fix) +
  `vendor_boot_b-gen2-cldo1on-full-d40.img` (Gen2 + CLDO1 always-on DTB, full module list,
  preinit delay wrapper sleeping 40 s) + `init_boot_b-delaywrap.img`.
- Result (runs `082752` and `083508`): wrapper sleeps 40 s → Android init loads modules →
  NVMe probe at ~44.5–45.7 s → **NO CFS**, 28 partitions appear immediately → zygote,
  surfaceflinger, bootanim start → **`sys.boot_completed=1`** at ~90–104 s.
- Verified on-device: `ro.boot.slot_suffix=_a`, `ro.boot.boot_devices=soc@3000000/4800000.pcie`,
  `/metadata` and `/treadahead` on `nvme0n1p21/p22`, `/data` f2fs on `dm-6` (NVMe),
  surfaceflinger/zygote/vold/wificond running, `console:/ $` + `su 0` work, no crash buffer.
- One-shot slot-B: after a successful boot, a normal reboot goes back to slot A (microSD
  Android) because Android marks slot A successful; the runner has to rewrite slot B + misc
  for each bootstrap test.
- **Current board state at handoff time**: running the NVMe-booted Android from the second
  full-d40 run (`083508`), `boot_completed=1`, serial console `console:/ $` (`su 0` works),
  `vendor.hwcomposer-aidl` running, `bootanim` stopped, `/sys/class/backlight` present.
  No `wlan0`: `lsmod` shows no aic8800 modules loaded (the modules
  `aic8800_bsp/fdrv/btlpm.ko` exist in `/vendor/lib/modules`, vendor_dlkm mounted; an audit
  line shows `wireless_hwinfo` trying to open `/vendor_dlkm/lib/modules/aic8800_bsp.ko`).
  Eth0/eth1 exist but no IPv4; adbd TCP not enabled. Reboot from here returns to slot A.

### Earlier in the session (still valid)

- **CLDO1 fix validated**: with `regulator-always-on` on `axp2202-cldo1` (Gen2 DTB), the NVMe
  timeout/reset recovers and the strict diagnostic init reports
  **`[child] VERDICT PASS ok=240 fail=0 expected=240`**.
- **Fault A (first-read CFS) is time-dependent**: if module load (→ PCIe/NVMe probe) is delayed
  before it, the first NVM Read does **not** trigger CFS at all.
  - A 3 s hold after probe does not help (CFS still happens).
  - `nvme_core.io_timeout=5` failed: reset attempted at 10.6 s gives
    `Device not ready; aborting reset, CSTS=0x3`; controller only recovers at ~41 s.
  - Bisection sweep (`logs/delay-sweep-20261220-075816.log`, `run_delay_sweep.py`):
    delay 22.5 / 26 / 28 / 29 s → **CFS** on first read (csts=3 at ~27.4 / 30.9 / 32.9 / 33.9 s),
    reset ~31 s later, then VERDICT PASS; delay 30 and 45 s → **no CFS**, PASS.
    Boundary is between first-read at ~33.4 s (CFS) and ~34.3 s (clean) since kernel boot.
    (Sweep note: `run_delay_sweep.py`'s `first_io_read_s` sometimes matches a post-reset line;
    use `first_csts3_s` / `reset_s` from the JSONL. The last `wait_slot_a` failed only because
    the host adb server had the device "offline"; `adb kill-server; adb start-server` fixed it.)
  - Leading hypothesis: the PM9B1 is not ready to serve its first NVM Read until ~32–34 s after
    kernel boot / M.2 power-on; probes before that trip CFS, later probes are clean.
    The 3v3-pcie fixed regulator (PL11) is `regulator-boot-on`, so the drive is powered early;
    reset before ~34 s fails with "Device not ready", consistent with a drive readiness delay.

---

## 1. Findings from the audit corrections (confirmed)

- Run `234129` already had **1 active I/O queue** (`1/0/0`, `vecs=1`, `online=2`).
- Armbian reference used **legacy INTx** (IRQ 480 shared by nvme0q0/nvme0q1); MSI-X enable clear.
- `231057` was the DMA32 run; `230635` was 64-bit.
- `axp2202-cldo1` (not CLDO4) disables at ~31.88 s; DTS `cldo1` had no `regulator-always-on`.
- Diagnostic init could false-pass (buffered fallback, `r=0` not failure, stale errno) — fixed.
- Pre-submit CSTS is logged before actual `nvme_submit_cmd`.

---

## 2. Experiments and results (2026-12-20)

| # | Config (v9 kernel + gen2-cldo1on DTB unless noted) | Result |
|---|---|---|
| 1 | Gen2 DTB, no CLDO1 fix (v8) | CFS at first read; CLDO1 disable 31.883 s; all-ones 32.37 s → Gen2 is not the trigger |
| 2 | CLDO1 always-on (v8, Gen2) | CFS at 4.8 s → reset 36.03 s → 28 partitions → reads MATCH; no late all-ones |
| 3 | v9 control (delay 0) | Doorbell/SQE captured: Create CQ qid1 depth512 PC=1 IEN=1 IV=0; Create SQ qid1 depth512 PC=1 CQID=1; SQE Read nsid1 PRP1 aligned NLB=7; pre/post CSTS=1; CFS next sample |
| 4 | v9 hold 3 s before first I/O (`diag_io_delay_ms=3000`) | CSTS=1 during hold (ticks 1–3); CFS only after doorbell → command-triggered, not elapsed time at fixed probe time |
| 5 | v9 + CLDO1, 115 s | reset at 36.03 s; post-reset queues at **same** DMA addresses (`0xff908000/0xff900000`); partitions; reads work |
| 6 | v9 + HMB on (64 MiB) | still CFS at first read, reset recovers |
| 7 | **Cold boot** (user power-cycle), v9 + CLDO1 | same CFS → reset → PASS (cold vs warm same) |
| 8 | Strict init, v9 + CLDO1 | **VERDICT PASS ok=240 fail=0 expected=240** (single continuous capture) |
| 9 | Android bootstrap (stock init_boot, no wrapper) | CFS; Android init partition wait 10 s expires at 13.5 s (`InitFatalReboot`); reboot to bootloader → slot A |
| 10 | Same + `nvme_core.io_timeout=5` | reset attempted at 10.6 s → `Device not ready; aborting reset, CSTS=0x3`; controller only came back at ~41 s; init already dead. **The drive needs ~30 s after CFS before reset succeeds** |
| 11 | Pre-init wrapper in init_boot only | Android init still ran (wrapper not effective; vendor ramdisk /init wins/merges) |
| 12 | Pre-init wrapper in vendor ramdisk only | Android init ran (stock init_boot /init overwrote/won) |
| 13 | **Pre-init wrapper in BOTH archives**, polling sysfs | Wrapper ran, but `nvme0` missing (modules not loaded until Android init); after 75 s wrapper exec'd Android init → **module load at 77 s → NVMe probe 79.5 s → NO CFS** → partitions 20 ms later → `/metadata`, `/treadahead`, `/data` on NVMe, zygote started; surfaceflinger crash loop (trimmed ramdisk lacks fb/disp/edp2) |
| 14 | Diag init with `diag.preinit_delay_ms=45000` | **no CFS**, partitions 49.8 s, VERDICT PASS 240/240, no reset |
| 15 | `diag.preinit_delay_ms=30000` | **no CFS**, partitions 34.8 s, VERDICT PASS 240/240, no reset |
| 16 | `diag.preinit_delay_ms=15000` | **CFS** at first read ~19.4 s, reset 50.4 s, partitions 51.1 s, VERDICT PASS 240/240 |

### Interpretation

- Fault B (CLDO1 off at 31.88 s) is fixed by `regulator-always-on`; keep it.
- Fault A: when NVMe probe + first read happen early (≤ ~19 s), the first NVM Read trips CFS;
  when they happen late (≥ ~30 s), the first read succeeds with no CFS at all.
- The reset path only succeeds ~30 s after CFS (`Device not ready` if attempted earlier).
- So the delay must happen **before module load / probe**; delaying the first I/O *after* probe
  (hold test #4) does not help.

---

## 3. Key log files (this session)

| Log | Content |
|---|---|
| `logs/uart-sd-bootstrap-nvme-20261220-000020.txt` | Gen2 no-CLDO1: CFS + late all-ones |
| `logs/uart-sd-bootstrap-nvme-20261220-000503.txt` + `logs/uart-sd-cldo1on-tail-20261220.txt` | CLDO1 on: CFS → reset → reads MATCH |
| `logs/uart-sd-bootstrap-nvme-20261220-001442.txt` | v9 control doorbell/SQE capture |
| `logs/uart-sd-bootstrap-nvme-20261220-001850.txt` | v9 hold 3 s: CSTS=1 during hold, CFS after doorbell |
| `logs/uart-sd-bootstrap-nvme-20261220-002308.txt` | 115 s: reset at 36.03 s, same queue addresses, 28 partitions |
| `logs/uart-sd-bootstrap-nvme-20261220-002752.txt` | HMB on: still CFS |
| `logs/uart-sd-bootstrap-nvme-20261220-070358.txt` | cold boot v9+CLDO1: CFS → reset → reads MATCH |
| `logs/uart-sd-bootstrap-nvme-20261220-071343.txt` | strict init: VERDICT PASS 240/240 |
| `logs/uart-sd-bootstrap-nvme-20261220-071839.txt` | Android bootstrap: init dies at 13.5 s, reset at 36 s, fallback slot A |
| `logs/uart-sd-bootstrap-nvme-20261220-072252.txt` | io_timeout=5: reset at 10.6 s fails `Device not ready`, returns at 41.2 s |
| `logs/uart-sd-bootstrap-nvme-20261220-073521.txt` | wrapper 75 s → **no CFS**, Android on NVMe (zygote), surfaceflinger loop |
| `logs/uart-sd-bootstrap-nvme-20261220-074423.txt` | preinit_delay 45000: no CFS, PASS 240/240 |
| `logs/uart-sd-bootstrap-nvme-20261220-074915.txt` | preinit_delay 30000: no CFS, PASS 240/240 |
| `logs/uart-sd-bootstrap-nvme-20261220-075338.txt` | preinit_delay 15000: CFS, reset, PASS 240/240 |
| `logs/delay-sweep-*.jsonl` / `.log` | bisection sweep (running at time of writing) |

---

## 4. Artifacts and hashes

### Kernel
- v9 Image `research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack-diag-v9/` SHA `da22fe86…`
- `boot_b-msiack-diag-v9.img` `de286f9d…`; `vmlinux.symvers` `8a972542…` (unchanged)
- `boot_b-msiack.img` (clean rev1 + MSI fix, no instrumentation) `c96ddaae…`

### DTBs (`patches/android/option-a-v2/sd-bootstrap/slot-b-rev1/`)
- `dtb-slot-a-gen2-regon.dtb` `aac37292…`
- `dtb-slot-a-gen2-cldo1on.dtb` `6134ac2f…`

### Diagnostic init (strict, with `diag.preinit_delay_ms` cmdline parsing)
- `stockabi-nvme-diag/init.c`, `init.aarch64` `80d30faa…`
- `init_boot_b-stockabi-strict.img` `f9c76386…`
- delay vendor boots: `vendor_boot_b-diag-delay45000.img` `442daabb…`,
  `vendor_boot_b-diag-delay30000.img` `a12074ee…`, `vendor_boot_b-diag-delay15000.img` `adf5b7cd…`
- (older strict no-delay vendor_boot `1d8ae3e6…`; older strict init_boot `b669d6e4…`)

### Android bootstrap
- plain bootstrap vendor_boot (gen2-cldo1on DTB, trimmed ramdisk) `c3f5bd47…`
- `io_timeout=5` variant `e823d08f…`
- pre-init poll wrapper (both archives) `f1c2ce16…` + `init_boot_b-preinit.img` `4f38a52d…`
  (wrapper source `stockabi-nvme-diag/preinit_wait.c`)
- **full-module delay wrapper (WORKING CONFIG, 2/2 boots):**
  - source `stockabi-nvme-diag/preinit_delay.c` `b505dd66…`, binary `a3038579…`
  - `init_boot_b-delaywrap.img` `8b91c522…`
  - `vendor_boot_b-gen2-cldo1on-full-d40.img` `2c620d7d…` ← use this (40 s delay)
  - `vendor_boot_b-gen2-cldo1on-full-d30.img` `728d63c2…` (30 s, borderline: worked once,
    threshold is just below; d40 has margin)
  - build: `scripts/build_bootstrap_full_all.sh <sec>` (regenerates init_boot + vendor_boot)
  - full-boot logs: `uart-sd-bootstrap-nvme-20261220-082752.txt` (boot_completed at 103.5 s),
    `uart-sd-bootstrap-nvme-20261220-083508.txt` (boot_completed at 89.9 s)

### Scripts
- `scripts/build_diag_delay_vendor.sh <ms>` — strict diag vendor_boot with preinit delay
- `scripts/build_bootstrap_full_all.sh <sec>` — full-module delay wrapper bootstrap
  (init_boot + vendor_boot)
- `scripts/build_bootstrap_preinit_vendor.sh`, `build_bootstrap_preinit_initboot.sh` — poll wrapper
- `scripts/run_delay_sweep.py` — unattended bisection (updates runner `vendor_boot_b` line)
- `scripts/uart_cmd.py` — send command to COM7 serial console and print response
- `scripts/run_sd_bootstrap_boot.py` — runner; **its FILES block is rewritten by the sweep**,
  check current values before using it manually.

---

## 5. Next steps

1. **Done**: sweep + full-module delayed bootstrap → full Android boot from NVMe 2/2
   (`boot_b-msiack.img` + `vendor_boot_b-gen2-cldo1on-full-d40.img` +
   `init_boot_b-delaywrap.img`).
2. **Wi-Fi**: no `wlan0` interface after boot (eth0/eth1 exist, wificond running). The Wi-Fi
   kernel module/firmware is not loaded from the vendor ramdisk; vendor init loads modules
   from `/vendor/lib/modules` (vendor_dlkm on NVMe) later — check `dmesg | grep -i wlan`,
   `lsmod`, `/vendor/lib/modules`, and `dmesg | grep -i -E "wlan|wifi|aic|sdiodev"` via the
   serial console. Same for BT.
3. **Display/TFT**: surfaceflinger is running with the full module set (fb/disp/edp2 loaded)
   and bootanim started/stopped; visual check on the panel when back.
4. **Delay root-cause (optional)**: drive readiness vs absolute time. Test whether toggling
   PL11 or power-cycling the drive resets the ~34 s clock; check PM9B1 Identify/APST or any
   firmware-ready timing. If a real fix is found the 40 s sleep can shrink.
5. **Move toward SD-free**: the working kernel/ramdisk/DTB still boot from microSD slot B.
   To boot without microSD, write these images into NVMe `boot_a`/`vendor_boot_a`/`init_boot_a`
   (slot A) and prove U-Boot (eventually from SPI NOR) can load them from NVMe. SPI NOR backup
   first; do not remove microSD until SPI + NVMe-only boot is validated.
6. **Android-on-NVMe cleanup**: slot-A boot images on NVMe are stock; metadata/treadahead were
   auto-formatted ext4 on first NVMe boot (good); verify vold/FBE/userdata/OTA state,
   `sunxi_pd_test.ko` already absent from the vendor ramdisk full list, vendor_dlkm on NVMe
   still contains it (remove for final image), vbmeta still unsigned/orange.

---

## 6. Recovery

- COM7 115200: Android serial console `console:/ $`; `su 0 sh -c "..."` works (use
  `echo 4 4 1 7 > /proc/sys/kernel/printk` to quiet kernel flood on the console).
- `su 0 reboot` from the console returns to U-Boot; slot-B misc has priority 15/tries 1, so an
  unfinished slot-B boot falls back to slot A.
- Manual eth0 ADB (slot A): `su 0 ip link set eth0 up`; `su 0 ip addr add 192.168.1.251/24 dev eth0`;
  `su 0 ip rule add pref 30000 lookup main`; `su 0 setprop service.adb.tcp.port 5555`;
  `su 0 setprop ctl.restart adbd`.
- U-Boot fastboot: COM7 `\r\n`, `\x03`, `\r\n`, then `reset\r`.
- `/data/local/tmp` on slot A had ~516 MB free and staging dirs from earlier runs; old
  `slot-b-v2*` dirs were removed (730 MB free after). If `adb push` fails with "No space left",
  clean `/data/local/tmp/sd-bootstrap-*` again.

---

## 9. Research update (2026-12-20 ~09:30): what the ~34 s window is and isn't

### New experiments
| Log | Test | Result |
|---|---|---|
| `uart-sd-bootstrap-nvme-20261220-085947.txt` | T=0 early probe right after a clean full NVMe Android session | CFS → previous good drive state does not help |
| `uart-sd-bootstrap-nvme-20261220-090652.txt` | `bootdelay=30` in env_b (`env_b-full-bootdelay30.img`): U-Boot waits 30 s, kernel starts at 36.98 s wall, early probe at kernel 4.2 s (~40 s wall after U-Boot PL11 power-on) | **still CFS** → not wall-clock time since drive power-on; tied to kernel time |
| `uart-sd-bootstrap-nvme-20261220-091343.txt` | T=29 s module load + `nvme.diag_io_delay_ms=3000` hold before first I/O (probe ~33.2 s, first read 37.0 s) | **still CFS** → it is not the first-read time; the state at probe/queue time matters |
| `uart-sd-bootstrap-nvme-20261220-092028.txt` | T=30 s repeat (first T=30 run 074915 was clean; timing identical: sleep done 31.93 vs 31.95 s) | **CFS** → transition near 34 s kernel time is borderline/probabilistic, not razor-sharp |

### Current model of the window
- U-Boot (`board_late_init` → `pci_init`) powers PL11 (100 ms off/on), pulses PERST# (PH100), trains
  the link at ~4 s wall; `sunxi_pcie_exit()` at handoff stops LTSSM/de-inits PHY but keeps PL11 on.
- Linux pcie probe (after module load) pulses PERST# again and probes NVMe. Relative timing from
  module load → probe → queues → first read is constant (~2.5 s) in every run.
- Outcome depends on **kernel time when the NVMe probe/queues are created**:
  - probe ≤ ~33.2 s: CFS (T≤29, incl. hold test)
  - probe ~34.2 s: borderline — clean once (074915), CFS once (092028)
  - probe ≥ ~40 s: clean (T=40 ×2 full Android boots, T=45, T=77)
- No printk event occurs in the 28–36 s window (no regulator disabling; only kernel 30 s delayed work
  is `regulator_init_complete_work` at ~31.75 s from `drivers/regulator/core.c`, and it disables
  nothing here since all relevant rails are always-on). Mechanism still unidentified.
- Web research: PM9B1 is a Marvell-based DRAM-less controller (HMB), firmware HPS4NHBV here; known
  for boot I/O timeouts / ASPM sensitivity on Raspberry Pi (geerlingguy/raspberry-pi-pcie-devices#553,
  MZAL4/MZ9L4 family). No public erratum matches the ~34 s kernel-time window.

### Next research steps (if pursued)
1. Repeat T=30/31/32 to map the probabilistic edge; T=35, T=40 to confirm the safe margin.
2. Test whether the 31.8 s regulator delayed work is involved (e.g., make all PMIC rails always-on
   so late_cleanup is a no-op, or instrument it), or whether it is another kernel-time state.
3. Dump PM9B1 Identify Controller / SMART (unsafe shutdowns, power state) from a helper in the diag
   ramdisk to see if the drive reports anything unusual.
4. Keep T=40 s for the working bootstrap until a real fix is found.

### Note for scripts
- Wi-Fi antenna is removed: use Ethernet ADB at `192.168.1.251:5555` (eth0 configured via serial:
  `ip link set eth0 up; ip addr add 192.168.1.251/24 dev eth0; ip rule add pref 30000 lookup main;
  setprop service.adb.tcp.port 5555; setprop ctl.restart adbd`).
  `run_slot_b_autoreboot_test.py` now defaults `TARGET` to `192.168.1.251:5555` (env override
  `CUBIE_ADB_TARGET`); the runner no longer requires slot A `sys.boot_completed=1`.
- Slot A (microSD) Android currently crash-loops in system_server
  (`privapp-permissions ... VelvetTitan: MODIFY_AUDIO_ROUTING`); ADB + root over eth0 still work.
- Runner FILES restored to the working full-d40 config (boot_b-msiack.img, full-d40 vendor_boot,
  init_boot_b-delaywrap.img, env_b-full.img).
- `env_b-full-bootdelay30.img` (SHA `77c49d4f…`) is a test-only env with bootdelay=30.

---

## 10. UPDATE 2026-12-20 ~11:45 — wait-for-partitions wrapper (new working config)

### What changed
The fixed 40 s sleep was **not reliable**: after the T sweep, the outcome turned out to be
non-monotonic/non-deterministic:
- T=31..44 s diag (queues 35.2..48.3 s) → **all CFS**
- T=45 diag (queues 49.2 s) → clean (one run)
- full-d40 (sleep 40, full modules, HMB on, clean kernel) → clean 2/2 (queues 44.5/45.7)
- full-d50 (same but sleep 50) → **CFS** (queues 55.2), Android init failed at 64 s
- bootdelay=50 + T=0 (probe at kernel 4.2 s, ~57 s after U-Boot powered PL11) → **CFS**
- full module list + diag init at T=0 (59 modules) → **CFS**
So neither wall-clock since drive power-on, nor first-read time, nor the module list alone
explains it; the trigger is the **kernel state at NVMe probe time**, and it is partially random.
The reset after CFS also failed once with **HMB on** (state resetting→deleting→missing at 36 s)
but succeeded with **HMB off** (diag configs and the waitdrive boot).

### New design (working, 2/2 boots)
`preinit_waitdrive.c` (source `3430f45e…`, aarch64 `221b0e43…`) runs as `/init` in both the
vendor ramdisk and init_boot:
1. loads the vendor ramdisk modules itself (`/lib/modules/modules.load`, 59 modules, full list
   minus sunxi_pd_test.ko) — same modules Android init would load (its later re-loads just fail
   with EEXIST, non-fatal);
2. polls `/sys/class/nvme/nvme0/state` and `/sys/class/block/nvme0n1p1` (sysfs mounted privately
   at /wait-sys) for up to 150 s — covers the clean case (~2 s) **and** the CFS case
   (30 s nvme timeout + reset, partitions then appear);
3. execs `/system/bin/init` (real Android init) once state=live and partitions exist.

Observed on both boots (logs `113001`, `113951`):
- modules ok=59 at ~2.2 s → NVMe probe ~4.9 s → first read CFS
- `controller is down; will reset` at 35.98 s, reset at 36.05 s, `nvme0n1: p1…p28` at 36.12 s
- wrapper: `state=live parts=1` at 36.2 s → exec Android init
- no "Failed to mount required partitions"; surfaceflinger/zygote start; **`sys.boot_completed=1`**
- `ro.boot.boot_devices=soc@3000000/4800000.pcie`, slot `_a`

**HMB must be off for this config** (`nvme.max_host_mem_size_mb=0`); with HMB on one CFS reset
failed (controller removed).

### Working artifacts (slot-B bootstrap)
| Part | File | SHA-256 |
|---|---|---|
| boot_b | `boot_b-msiack.img` | `c96ddaae…` |
| vendor_boot_b | `vendor_boot_b-gen2-cldo1on-waitdrive.img` (HMB-off rebuild) | `be820f731309186c7081c2b333752e536cfe0b6d799d224e95f8a7aed29200be` |
| init_boot_b | `init_boot_b-waitdrive.img` | `b55ecd7a771738355960b42fb18839063ea8530676b06bb1ebb832fdddcde3e8` |
| env_b | `env_b-full.img` | `8ec6e73e…` |

Build: `scripts/build_bootstrap_waitdrive.sh` (now includes `nvme.max_host_mem_size_mb=0`).
The runner currently selects exactly this config.

### Wi-Fi / AIC8800 status (probed on the waitdrive boot)
- `aic8800_bsp` + `aic8800_btlpm` + `sunxi_rfkill` load; `cfg80211`/`mac80211` load.
- SDIO host (4021000) fails its early probe before WiFi is powered; after
  `echo 1 > /sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/power_state` and
  `.../scan_device`, the card enumerates (`/sys/bus/sdio/devices/mmc0:390b:1,2`).
- `aic8800_fdrv` is never loaded (fresh `/data`; the early-boot `wireless_hwinfo` ran before the
  card existed). Manual `insmod /vendor_dlkm/lib/modules/aic8800_fdrv.ko` creates **wlan0**
  (MAC `20:f7:59:9b:56:48`). So WiFi hardware/driver is fine; it needs the enable/HAL path
  (or a persistent module-load rule) on first boot. Antenna is removed, so not used now.

### Automation / recovery improvements
- `scripts/ensure_slot_a_adb.py` now:
  - elicits `console:/` with a bare CR after userspace markers,
  - uses short unquoted `su 0 ...` commands (a long quoted `sh -c` line previously left the
    shell stuck at a `>` continuation prompt and broke the sweep),
  - detects U-Boot **fastboot** (after a failed Android init reboot to 'bootloader') or serial
    silence and sends the documented exit sequence: CR, Ctrl-C, CR, `reset` — this recovered the
    board unattended twice.
- `scripts/set_runner_files.py` updates runner FILES entries by name (hash auto-computed).
- `scripts/run_delay_sweep2.py` sweeps delays with the above recovery; its `WORKING_FILES`
  should be updated to the waitdrive config when reusing it.

### Next steps
1. Re-run the waitdrive config once more later; if 3/3, adopt it as the standard bootstrap.
2. Optional boot-time trim: wrapper waits ~31 s on the (frequent) CFS path; a shorter
   `nvme_core.io_timeout` was tried earlier and reset failed before ~36 s, so leave at 30 s.
3. Wi-Fi: make `aic8800_fdrv` load on the WiFi-enable path (vendor HAL or an init rule), if Wi-Fi
   is needed later.
4. Proceed toward SD-free: put this kernel/ramdisk/DTB on NVMe boot_a/vendor_boot_a/init_boot_a and
   validate SPI NOR U-Boot -> NVMe before removing microSD.

### Waitdrive verification — 3/3 successful boots
| Run | First read | Wrapper | Android |
|---|---|---|---|
| `113001` | CFS at ~5 s | waited, reset at 36.05 s, parts at 36.11 s, exec at 36.17 s | boot_completed=1, pcie, _a, sf/zygote running |
| `113951` | CFS at ~5 s | reset at 36.1 s, exec at 36.2 s | boot_completed=1, pcie, _a, sf/zygote running |
| `114657` | **clean** (parts at 4.93 s) | exec at 4.98 s (no wait) | boot_completed=1 at 50.3 s |

Important: the third run had the same kernel/DTB/module set and a ~5 s probe but the first read was
**clean with no CFS** — direct evidence that the CFS is probabilistic at probe time (config
influences the probability: full module list + clean kernel + HMB off produced a clean read here,
while ~20 trimmed-diag runs at early probe nearly always CFS'd). The wrapper makes the outcome
irrelevant: clean → fast boot (~50 s kernel), CFS → ~36 s wait then boot (~80–100 s).

---

## 11. UPDATE 2026-12-20 ~13:00 — audit corrections, hardened wrapper, loglevel=4, PCIe lead

### Audit corrections (now applied in REPORT-20261220-NVME-BOOT-FINDINGS.md)
- `071343` passed **after** a controller reset (warning 36.028 s, partitions 36.801 s). Reset-free
  strict passes: `074423`, `074915`. Audit reconstructed 25 complete passes (23 reset, 2 clean),
  6,000 matched 4 KiB records.
- HMB conditional on logged `CSTS=3` reset warning: 31/31 HMB-off vs 3/7 HMB-allocated recovered;
  mixed builds/configs, causality unproven. Keep HMB off baseline.
- Host raw image unchanged does not mean SSD unchanged: live `userdata` has writes; preserve it.
- Timing: `074915`/`092028` identical hashes, first reads 34.4445/34.4375 s, one clean one CFS
  (reset 64.700 s). Refutes a reliable fixed delay; does not prove randomness or rule out
  power/signaling/firmware/DMA.
- `224505` not a completed Android boot.
- SPI NOR: `# CONFIG_MTD is not set`, `# CONFIG_AW_MTD is not set`, `CONFIG_SPI=y`; live DT
  `spi@4025000` disabled. Separate diagnostic kernel needed.
- NVMe `boot_a`/`vendor_boot_a`/`init_boot_a` = p5/p7/p9, 64/32/8 MiB, match bootstrap images.
- Stock U-Boot power/PERST#/training claim is not established (stock TOC1 binary lacks PCIe/NVMe
  driver strings; diagnostic U-Boot is a different build).

### Hardened `preinit_waitdrive` (final)
- Source `a6214e28…`, binary `dc15f978…`; logs emitted at KERN_ERR (`<3>`) so visible at loglevel4.
- Loads modules; sysfs mount failure/missing module list = `SETUP_FAIL` fatal; model validated
  only when `state=live` (requires 5 consecutive mismatches); requires named partitions
  `super`, `metadata`, `userdata` via PARTNAME scan; `/init` self-exec fallback removed.
- Any fatal (setup, wrong model, timeout/incomplete parts, exec failure) logs `FATAL: <reason>`,
  refuses to exec Android, syncs, sleeps 3 s, `reboot(RB_AUTOBOOT)` (slot-B misc one-shot → slot A).
- Final slot-B images: `init_boot_b-waitdrive.img` `52f750c2…`,
  `vendor_boot_b-gen2-cldo1on-waitdrive.img` `bf5f5a11…`, `boot_b-msiack.img` `c96ddaae…`,
  `env_b-full-loglevel4.img` `47b96f52…` (new runner default), `env_b-full.img` `8ec6e73e…`
  (verbose fallback).

### Live validation
| Log | Outcome |
|---|---|
| `122428` | timeout FATAL path (intermediate build): FATAL 155.764 s, refused Android, reboot 159.034 s → stock slot A |
| `122956` | CFS 35.979 → reset → 28 parts 36.111 → READY 36.175 → `boot_completed=1` 80.0 s (loglevel8) |
| `123835` | failtest wrong model: `FATAL: unexpected NVMe model` 5.430 s → refused Android → reboot 39.236 s → stock slot A |
| `124040` | loglevel4 boot (wrapper logs hidden at `<6>`), `boot_completed=1`, boot animation done 17.16 s |
| `125420` | final `<3>` + loglevel4: preinit 0.542 s, modules ok=59 1.881 s, live parts=28 found all 2.111 s (clean read), READY 2.122 s; `boot_completed=1`, pcie, `_a`, p28/p11; events zygote 7.216 s, enable_screen 15.649 s, boot animation done 17.033 s |

### Boot latency
`loglevel=4` (same kernel/DTB/wrapper/HMB-off/Gen2/CLDO1-on) cut startup from 50.28 s
`boot_completed=1` (clean `114657`, loglevel8) to ~17 s boot animation done (`125420`). Cause:
~157 KB / 1,692 LibBpfLoader lines during the synchronous 15.8 s `bpfloader` wait (~13.66 s
wire time at 115200). Console shell and KERN_ERR logs remain. Need a CFS-assisted loglevel4 boot.

### PCIe ERR_NONFATAL lead (Codex)
- `SII_INT_1` app offset `0xE0C` bit 26 `RADM_NONFATAL_ERR`: 40/40 sampled-CFS HMB-off vs 0/3
  clean discovery. Verified in `091343`: `link=0x4000017` at 36.875654 s, `csts=3` at 37.063681 s.
- Existing diag AER reads root port twice; endpoint AER/header log/Root Error Source not captured.
- Patch: `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\pm9b1-v9-aer-snapshot.patch`
  (`nvme.diag_pm9_aer=1`). Next: disposable v9 kernel build, same config, multiple failing/clean
  + option-off control, compare EP/RP AER before/after first I/O.
- Armbian INTx/MSI-X issue is separate; Android already uses MSI-X.
- HMB target abort (`PCI_STATUS=0x1010`): 5/11 HMB-allocated vs 0/32 HMB-off; sticky, no baseline.
- Pause arbitrary delay sweeps until AER event characterized; revert/reopen power/PERST# timing.

### Current board
Running NVMe Android from `125420` (final wrapper + loglevel4 env): `sys.boot_completed=1`,
`ro.boot.boot_devices=soc@3000000/4800000.pcie`, slot `_a`, userdata p28, super p11, nvme live.
Runner default points at final images + loglevel4 env. microSD slot A untouched; userdata preserved.

---

## 12. UPDATE 2026-12-20 ~13:40 — AER captured: endpoint Completion Timeout; 2 s boot-only timeout

### AER diagnostic build
- Applied `pm9b1-v9-aer-snapshot.patch` to disposable v9 source (orig pci.c `915950e2…`,
  patched `febdd5ec…`); built `Image ed046b3c…`, `vmlinux.symvars` unchanged `8a972542…`,
  `diag_pm9_aer` present.
- Images: `boot_b-msiack-diag-v9-aer.img` `99f102c3…`;
  `vendor_boot_b-diag-v9-aer.img` `0561acf7…` (T=0, HMB off, Gen2+CLDO1on, single vector,
  `nvme.diag_pm9_aer=1`); clean control `...-delay45.img` `440bf4b4…`;
  `...-to5.img` `9132de9a…`; `...-to2.img` `8bcc3254…`.

### Failing AER samples (`131101`, `131510`)
At first CFS (~4.84–4.87 s):
- EP: `UE=0x4000` **Completion Timeout**, `CAP=0x1ee` First Error Pointer **14**,
  `DC=0x0002001f` (DEVSTA non-fatal error), `CE=0`, `CS=0x00100406`, `LC=0x10120000`
  (LinkCtl 0, LinkSta 0x1012), header log all zero.
- RP: local `UE=0`, `CE=0`; `CS=0x40100507` (status `0x4010`, SERR signaled + cap list);
  `RST=0x24` (`UNCOR_RCV|NONFATAL_RCV`), `SRC=0x01000000` (source 01:00.0), `RCMD=7`.
- At timeout (35.98/36.006 s) unchanged. After reinit: RP `RST=0x2c` (adds MULTI_UNCOR),
  EP `DC=0x0003001f`, `CE=0x8000` (Header Log Overflow).
- `131510` completed strict test after reset: `VERDICT PASS ok=240 fail=0`; `131101` capture
  ended at round 34, all matches.

### Clean AER control (`132038`, T=45 s)
`pre-hmb`, `queues-up`, `post-db-tick` after first Read: RP/EP `UE=0`, `CE=0`, `RST=0`,
`SRC=0`, `DC=0x…001f`; no CFS; partitions 49.997 s; `VERDICT PASS 240/240`.

**Interpretation:** the SSD logged a non-posted **Completion Timeout** and sent ERR_NONFATAL;
root local AER clean; source identifies the SSD. Not UR/CA/ECRC/malformed TLP/replay/bad DLLP,
and no target abort in these HMB-off runs. Header log is empty (no received TLP), so the exact
timed-out request (SQ fetch vs PRP read vs other outbound read) is not identified. Same PRP
address works after reset; >4 GB address issue alone ruled out by older `dma32` run
(`231057`: sq `0xff920000`, PRP `0xfb80e000` <4 GB, still CFS).

### Boot-only 2 s NVMe timeout (major latency fix)
- `132713` (`io_timeout=5`, HMB off): reset 10.74 s, partitions 11.63 s.
- `133054` (`io_timeout=2`, HMB off): timeout 7.82 s, reset 7.94 s, partitions 8.80 s.
- Earlier failed 5 s test `072252` was HMB-allocated, not applicable to HMB-off baseline.

Wrapper final (`preinit_waitdrive.c` `1f16eabf…`, binary `1e0c24e6…`,
`init_boot_b-waitdrive.img` `63627817…`, `vendor_boot_b-gen2-cldo1on-waitdrive.img`
`5b42c3e1…`) now:
1. mounts sysfs before loading modules;
2. reads `/sys/module/nvme_core/parameters/io_timeout` (30), writes **2**, logs it;
3. loads modules/waits for READY;
4. restores the original 30 s before exec Android init (logs restore); falls back with warning
   if sysfs write fails.

Live validation:
- `133551` clean loglevel4: 30→2 at 0.565 s; modules ok 1.757 s; live parts=28 2.082 s;
  READY 2.099 s; restored 30 s. Boot ~17 s.
- `134021` CFS loglevel8: 30→2 at 1.897 s; live 5.092 s; reset warning 8.075 s; partitions
  8.207 s; READY 8.289 s; restored 30 s; `boot_completed=1` **52.26 s** (was 80.0 s).

Runner default: `boot_b-msiack.img`, new vendor/init waitdrive images, `env_b-full-loglevel4.img`.
Board currently running NVMe Android with the new wrapper (CFS boot `134021`, loglevel8);
microSD slot A untouched.

### Next diagnostic steps
1. Extend AER snapshot with **Device Control 2** (Completion Timeout Value/Enable) and decode
   masks/severity; instrument AER handler before ack if needed.
2. Test host-initiated controller reset/retrain **before first namespace scan**; if it always
   avoids CFS, the issue is initial host-link state rather than drive firmware.
3. Try to identify the timed-out request (SQ fetch vs PRP read) via targeted layout/DMA
   experiments; completion timeout alone gives no TLP header/address.
4. Repeat CFS-path boots with the 2 s wrapper; consider 1 s later but keep runtime 30 s.
5. Keep HMB experiment separate; power/PERST# sequence still needs verification.
- `135828` final baseline clean loglevel4 boot: 30→2 s at 0.561 s, modules 1.801 s, live parts=28 2.140 s, READY 2.157 s, restored 30 s; `boot_completed=1`, pcie, `_a`, p28/p11, nvme live; boot animation done 16.179 s.
  Board left running this build; runner default points at it.

---

## 13. UPDATE 2026-12-20 ~14:40 — queue-timeout fix + extended AER/DC2 + recovery CFS

### Priority 1 fix deployed (Codex audit)
- Confirmed live bug: module `io_timeout=30` but `/sys/block/nvme0n1/queue/io_timeout=2000`.
- Applied `waitdrive-restore-queue-timeout.patch`; wrapper now restores and readback-verifies
  BOTH `nvme_core.io_timeout=30 s` and `nvme0n1/queue/io_timeout=30000 ms` after READY
  (retries ~2 s for delayed queue attr; fatal-reboots if verification fails).
- Final wrapper source `8b9dc3f7…`, binary `0741c76a…`, `init_boot_b-waitdrive.img`
  `5fc54f96…`, `vendor_boot_b-gen2-cldo1on-waitdrive.img` `e80bc59e…`.
- Live `142034`: log `verified runtime nvme_core.io_timeout=30 s nvme0n1/queue/io_timeout=30000 ms`;
  live values 30 and 30000, boot_completed=1, super p11, nvme live.
- Runner defaults restored to production images + `env_b-full-loglevel4.img`.

### Extended AER + DC2 (`142736`)
- `pci.c` now `4ff0b178…` (v9 + AER + DC2); `Image 0a5717e1…`;
  `boot_b-msiack-diag-v9-aer-dc2.img` `b57411be…`;
  `vendor_boot_b-diag-v9-aer-dc2-to2.img` `8bcc3254…`.
- DCAP2: RP `0x80000410`, EP `0x8001081f`; DC2=`0x00000000` both ends at all stages.
- Recovery: reset-pre-id 8.000 s csts=1; Identify #14 8.059 precsts=1; Set Features #15 8.152
  precsts=3 (~93 ms after Identify submission); pre-hmb 8.224 RP RST=0x2c, EP DC=0x0003001f,
  CE=0x8000; partitions 8.863 s; reads succeed. Second CFS is too fast for Linux 2 s timeout.
- CFS stays latched while I/O works; avoid unconditional CFS-triggered resets.

### Board state at wrap
Board returned to microSD slot A recovery (SLOT_A_ADB_OK); runner defaults point at production
baseline. Next boot: run `scripts/run_sd_bootstrap_boot.py` (writes slot B and boots).
