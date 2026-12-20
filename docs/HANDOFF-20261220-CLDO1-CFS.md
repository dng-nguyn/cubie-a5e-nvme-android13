# Cubie A5E NVMe Handoff — 2026-12-20 ~00:35
## CLDO1 retained = working reads; first NVM Read still triggers CFS

Supersedes `HANDOFF-20261219-NVME-READ-FATAL.md` and incorporates the independent
Codex audit (`C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\AUDIT-HANDOFF-NVME-READ-FATAL-20261219.md`).

---

## 0. Board state right now

- Board is on **stock Android slot A**, `sys.boot_completed=1`, ADB `192.168.1.209:5555`,
  root via `su 0`. No hardware action in progress.
- The SSD has **not been written** since the original image write:
  `D:\Cubie-A5E-NVMe\images\android13-nvme-128g-stockabi-legacy-phy-pm9b1-v2c-rev1.raw`
  SHA-256 `131736c2bb76ce4c6592324d067d10e91af16383405f4e3c354e06b3c01fdf9d`.
- microSD slot A is intact and is the recovery path. Do not remove the microSD.
- **Runner currently selects the HMB-enabled v9 vendor_boot** (`vendor_boot_b-diag-v9-hmb-nommc.img`,
  hash `1b4cb832…`). Change it before any new experiment.

---

## 1. Audit corrections: verified and accepted

Independently re-checked against the raw logs; all of these are correct:

| Audit finding | Verification |
|---|---|
| Run `234129` already had **1 active I/O queue** | Log has `nvme nvme0: 1/0/0 default/read/poll queues`, `vecs=1 online=2`, first read `qid=1` |
| Armbian comparator used **legacy INTx**, not MSI-X | `12-interrupts-iomem.txt`: IRQ 480 `SUNXI-PCIe-SII-INTx` shared by `nvme0q0, nvme0q1`; endpoint MSI-X control `0x0042` = enable clear |
| `231057`, not `230635`, was the 32-bit DMA run | `231057` has `dmamask=0xffffffff`, PRP1 `0xfb80e000`; `230635` has 64-bit mask |
| CLDO1 (not CLDO4/DCDC4/VMID) disables at ~31.88 s | `axp2202-cldo1: disabling` at 31.883 s in every no-MMC run; DTS `cldo1` node has **no** `regulator-always-on` |
| Diagnostic init can report false success | Confirmed in source: buffered fallback on `O_DIRECT` open failure, `r=0` not counted as failure, stale `errno`, `return 0` after failed rounds |
| "120 reads" was not 120 NVM reads | Confirmed: counter includes admin completions |
| Pre-submit CSTS is printed **before** `nvme_submit_cmd` | Confirmed in `pci.c`: `pre_csts` read, then long `pr_info`, then `blk_mq_start_request`, `nvme_submit_cmd` |

Also verified: the compiled v8/v9 MSI acknowledgement fix is present, and every artifact hash in
the previous handoff matched.

---

## 2. New experimental results (this session)

### 2.1 Gen2 ×1 does not change the failure (controlled test)

`dtb-slot-a-gen2-regon.dtb` = previous `gen1-regon` DTS with **only** `max-link-speed` 1→2.
Same v8 kernel, same single-vector/no-MMC/no-HMB vendor ramdisk.

- Kernel log: `pci 0000:01:00.0: 4.000 Gb/s available PCIe bandwidth, limited by 5.0 GT/s x1`
  (`lnk=0xb012`), i.e. real Gen2 ×1.
- Result: **identical** — first NVM Read, then `csts=0x3` at tick 1, CLDO1 disable at 31.883 s,
  all-ones at 32.37 s.
- Conclusion: link generation is not the trigger. Gen1 vs Gen2 can be treated as a config choice,
  not a root cause. Gen2 is fine to keep for the target configuration.

### 2.2 CLDO1 retained (the important result)

New DTB `dtb-slot-a-gen2-cldo1on.dtb` = Gen2 DTS plus `regulator-always-on;` in the
`axp2202-cldo1` node, nothing else. Same v8 kernel and ramdisk.

Sequence observed:

```text
4.3436  first NVM Read submit (qid=1, slba=0, nlb=7, precsts=0x1)
4.84    tick 1: csts=0x3            <-- early CFS still happens
...      first read never completes; driver waits
31.88   (no cldo1 disable this time)
36.03   nvme nvme0: controller is down; will reset: CSTS=0x3
36.10   admin queue re-created, Identify, Create CQ/SQ
36.39   nvme nvme0: 1/0/0 default/read/poll queues
36.81   nvme0n1: p1 ... p28        <-- all partitions found
37.0+   child O_DIRECT reads return 4096 bytes with MATCH hashes
157     [child] completed 60 rounds, [parent] child exited status=0x0
```

Verified read pass: rounds 21–59 (39 rounds × 4 LBAs = **156 reads**) in
`logs/uart-sd-cldo1on-tail-20261220.txt` all `r=4096 ... MATCH`. Rounds 0–20 fell in an
unlogged gap (see §5), but the child completed all 60 rounds and exited 0.

**Interpretation:** CLDO1 (VCC18-PCIE per Radxa schematic) being disabled at ~31.88 s is what
turned a recoverable controller fatal into a permanent loss of the endpoint. With the rail
retained, the driver's own timeout/reset recovers the controller and I/O works.

### 2.3 The first Read is the trigger, not elapsed time (hold test)

Kernel v9 adds `nvme.diag_io_delay_ms`. Run with `nvme.diag_io_delay_ms=3000`:

```text
4.356854  NVMEDIAG hold begin 3000ms qid=1 csts=0x00000001
4.811524  tick 1: csts=0x1     (during hold, no I/O submitted)
5.867524  tick 2: csts=0x1
6.923518  tick 3: csts=0x1
7.563498  NVMEDIAG hold end csts=0x00000001
7.569194  NVMEDIAG submit #13 ... precsts=0x1
7.979514  NVMEDIAG doorbell ... pre_csts=0x1 post_csts=0x1
8.007545  tick 4: csts=0x3     <-- CFS only after the doorbell
```

So: ~3.2 s of extra controller uptime with no I/O does **not** produce CFS; the CFS appears
within ~28 ms of the first I/O doorbell. The failure is command-triggered, not a timeout/uptime
effect.

### 2.4 Doorbell, SQE and admin queue fields are all valid

v9 captures the exact SQ slot, doorbell value/offset and the 64-byte SQE in memory and prints
them from the 1 s work (no printk on the submission path):

```text
NVMEDIAG doorbell qid=1 slot=0 tail=1 dboff=0x1008
  pre_csts=0x00000001 post_csts=0x00000001 wr_ns=291
  sqe=11400002 00000001 00000000 00000000
      00000000 00000000 0785d000 00000001
      00000000 00000000 00000000 00000000
      00000007 00000000 00000000 00000000
```

Decoded: opcode 0x02 Read, CID 0x1140, NSID 1, PRP1 4 KiB-aligned, NLB 7 (4 KiB).
Create commands decoded from `cdw10/cdw11`:

| Command | cdw10 | cdw11 | Meaning |
|---|---|---|---|
| Create CQ | `0x01ff0001` | `0x00000003` | qid 1, qsize 512, PC=1, IEN=1, IV=0 |
| Create SQ | `0x01ff0001` | `0x00010001` | qid 1, qsize 512, PC=1, CQID=1 |

So host-side queue setup, SQE contents and doorbell offset match the NVMe spec. Whatever the
controller objects to is not visible in the host-built command.

### 2.5 Post-reset state (what actually changes)

From the 115 s capture (`logs/uart-sd-bootstrap-nvme-20261220-002308.txt`):

- Before reset: I/O SQ `0xff908000`, CQ `0xff900000`, admin at `>4 GB`.
- After reset: **I/O SQ/CQ are re-allocated at the same addresses** (`0xff908000/0xff900000`);
  admin queue moves. Yet reads work.
- All post-reset submits log `precsts=0x00000003` (CSTS still reads RDY+CFS) while commands
  complete normally. The fatal bit appears to be latched but no longer blocking after re-init.
- Partition scan then succeeds (`p1 … p28`), and child reads pass.

This rules out "the I/O queue landed in a bad DMA region" as the explanation: same addresses,
different outcome after a controller reset.

### 2.6 HMB is not the differentiator

Same v9 kernel/DTB with `nvme.max_host_mem_size_mb=0` removed:

```text
nvme nvme0: allocated 64 MiB host memory buffer.
4.81  doorbell ... pre/post csts=0x1
4.84  tick 1: csts=0x3       <-- still CFS
```

So HMB on/off does not prevent the first-read CFS. (It may still affect recovery/throughput.)

### 2.7 Non-determinism is real

Run `224505` (older v2 kernel, 8 queues, 9 vectors, HMB **off**, full Android ramdisk) completed
partition discovery with **no CFS** (`csts=0x1` at ticks 1–2, many reads). Later runs with the
same nominal config CFS'd on the first read. So the first-read fault is not 100% deterministic;
drive state across warm reboots, link training, or load order may matter.

---

## 3. Current model

```text
Fault A (still open): first NVM Read on a freshly initialized controller
  -> CSTS.CFS=1, command never completes
  -> only on the first I/O after driver probe; a controller reset/re-init clears the
     blocking condition and subsequent reads work
```

```text
Fault B (identified, fixable): axp2202-cldo1 (VCC18-PCIE) is released at ~31.88 s
  by late unused-regulator cleanup (or earlier by the MMC host's power-off path)
  -> PCIe DL active drops, AER completion timeout 0x4000, NVMe BAR reads all-ones
  -> makes Fault A look permanent and kills the recovery reset
  Fix under test: regulator-always-on on cldo1 -> endpoint survives, reset succeeds
```

Practical consequence: with CLDO1 retained, NVMe I/O is usable. The remaining cost is a
~30 s stall at the first read (NVMe timeout) before the reset recovers the controller.

### Open questions / leading hypotheses for Fault A

1. **Firmware/drive state**: the first I/O after the very first init trips a PM9B1 firmware
   condition that only a controller reset clears. Check cold-boot vs warm-boot rates
   (power-cycle the M.2 rail) and whether a deliberate post-probe reset avoids it.
2. **Init sequence difference**: post-reset re-init issues fewer admin commands than the first
   probe. Compare the two admin sequences; something in first-probe initialization may leave
   the controller in a state where the first I/O SQ fetch faults.
3. **PCIe transport**: even though the SQE/doorbell are correct, the controller's fetch of the
   first I/O SQE may be the first read from that address range after link-up. A link-level or
   inbound-ATU issue that a reset re-trains away is still possible (but same queue addresses
   after reset argue against a pure address problem).
4. **Timing/race**: 224505 succeeded, so some ordering/timing window can avoid it. The hold test
   shows it is not simply "how long since CC.EN".

---

## 4. What to try next (ordered, one variable per run)

1. **Cold-boot determinism test** (no rebuild): power-cycle the M.2 rail / whole board between
   runs and compare first-read CFS rates cold vs warm. `PL11` is the M.2 power enable; toggling it
   from slot-A Android (NVMe unused there) is the cleanest drive power-cycle. This tells us
   whether the drive carries a bad state across warm reboots.
2. **Deliberate post-probe reset (practical workaround)**: after NVMe probe, before namespace
   scan, force a controller reset — e.g. `nvme_core.io_timeout=5` to shorten the stall, or a
   small module/param that resets once after probe. If this reliably yields working I/O with a
   short delay, Android can boot from NVMe while Fault A is investigated.
3. **Compare first-probe vs post-reset admin sequences** from the captures (v9 logs already
   contain `submit #1..#13` and `#14..#20` with cdw10/cdw11). Look for a missing/different
   command or ordering in first probe.
4. **Multi-vector + 8 queues with CLDO1 retained** (match the `224505` configuration that
   succeeded): drop `nvme.diag_single_vector=1`, keep HMB as in that run, Gen2 + cldo1on.
   If this avoids Fault A, the vector/queue sharing matters more than expected.
5. **Rebuild the strict diagnostic init** (see §6) into both the vendor ramdisk and init_boot,
   then re-run the working config to get a machine-checked 240/240 read verdict.
6. Only after a repeatable clean read pass: Android bootstrap with the `gen2-cldo1on` DTB
   (full module ramdisk, Android init), fix metadata/media_data/userdata, remove
   `sunxi_pd_test.ko`, restore display/WiFi, then SPI NOR.

### Do not

- Do not remove the microSD or touch SPI NOR yet.
- Do not use `pci=nomsi` (probe fails -22).
- Do not treat a single run as evidence; report the denominator.
- Do not change several knobs in one run (link speed, HMB, vector count, queue count, DT
  regulators).

---

## 5. Logs from this session

| Log | What it shows |
|---|---|
| `logs/uart-sd-bootstrap-nvme-20261220-000020.txt` | Gen2, no CLDO1 fix: CFS, CLDO1 disable 31.88 s, all-ones 32.37 s |
| `logs/uart-sd-bootstrap-nvme-20261220-000503.txt` | Gen2 + CLDO1 always-on: CFS at 4.8 s, first 29 s only |
| `logs/uart-sd-cldo1on-tail-20261220.txt` | same run, ~79–179 s: rounds 21–59 all MATCH, 60 rounds complete, exit 0 |
| `logs/uart-sd-bootstrap-nvme-20261220-001442.txt` | v9 control: doorbell/SQE capture, CFS at first read |
| `logs/uart-sd-bootstrap-nvme-20261220-001850.txt` | v9 hold 3 s: CSTS 0x1 during hold, CFS after doorbell |
| `logs/uart-sd-bootstrap-nvme-20261220-002308.txt` | v9 + CLDO1, 115 s: reset at 36.03 s, same queue addresses, 28 partitions, reads work |
| `logs/uart-sd-bootstrap-nvme-20261220-002752.txt` | v9 + HMB on: CFS still, then reset and partitions |

Note: the `000503` + `uart-sd-cldo1on-tail` pair covers one run with a gap (~29–79 s) because
the runner capture was stopped early and the tail was read live. The next strict-init run
should be one continuous capture.

---

## 6. Artifacts and scripts

### DTBs (in `patches/android/option-a-v2/sd-bootstrap/slot-b-rev1/`)

| File | SHA-256 |
|---|---|
| `dtb-slot-a-gen2-regon.dtb` | `aac372923208ffa0db6f59c971a02004bceb1eaee07d8570185888bfa48f731c` |
| `dtb-slot-a-gen2-cldo1on.dtb` | `6134ac2f249e84ffd5424a03dcba4d80ed83baf5186ad92793000cfcb0c2ed38` |
| `dtb-slot-a-gen1-regon.dtb` (previous) | `abec703e4112c2d434504ec7a849bd51e8ebc48f2660850e78b067264970c388` |

### Kernel

| Item | SHA-256 |
|---|---|
| v9 Image `research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack-diag-v9/...` | `da22fe8681c45424460f0a4629e591930fb35bd59c3ccf393a85f20faff76666` |
| `boot_b-msiack-diag-v9.img` | `de286f9dd7aa0d521dc6c3ed87cec22c0958b8faa1591645a8eb6eab7a6539c6` |
| `vmlinux.symvers` | `8a9725422cc3f122a2192d67af188d145d599206ddf8f26ccf58ae5dcd9e19d3` (ABI unchanged) |
| v8 Image (previous) | `9bdc348f2318e26cefd3eb1622d521be26972f54010c7f04451b2edb1b264a79` |

### Vendor boots (same ramdisk = no-MMC diag, `/init` = old diag init)

| File | SHA-256 | Cmdline differences |
|---|---|---|
| `vendor_boot_b-diag-gen2-singlevec-nommc.img` | `c75cb68afe1b6d66179d32c2859589146306b548bd5839b3e6c40c936d0fb21e` | Gen2, HMB off, single vector |
| `vendor_boot_b-diag-gen2-cldo1on-nommc.img` | `8fdb28bd9a1ebf2822b84f06fabd4473e255a3706676ce10f841f70d18451bbd` | Gen2 + cldo1 always-on, HMB off, single vector |
| `vendor_boot_b-diag-v9-hold3s-nommc.img` | `f370d6f0bba41f078b3ce6c09e1a52ae3ed8eddd1994d01fc4c37a6b3d7d0fa0` | same + `nvme.diag_io_delay_ms=3000` |
| `vendor_boot_b-diag-v9-hmb-nommc.img` | `1b4cb8320f2483317192a781e00d428161838049b8871b00e7f0fe06e171f12b` | Gen2 + cldo1, HMB **enabled**, single vector (**currently selected in runner**) |

### Scripts

- `scripts/build_diag_gen2_vendor.sh` — Gen2 DTB vendor_boot.
- `scripts/build_diag_gen2_cldo1on_vendor.sh` — Gen2 + CLDO1 always-on vendor_boot.
- `scripts/build_diag_v9_hold_vendor.sh` — adds `nvme.diag_io_delay_ms=3000`.
- `scripts/build_diag_v9_hmb_vendor.sh` — HMB enabled (drops `nvme.max_host_mem_size_mb=0`).
- `scripts/make_cldo1on_dts.py` — generates the cldo1on DTS from the Gen2 DTS.
- `scripts/patch_nvme_doorbell_hold.py` + `scripts/fix_doorbell_hold_build.py` — v9 instrumentation
  (`diag_io_delay_ms`, doorbell/SQE capture, cdw10/cdw11).
- `scripts/build_diag_nohmb_set.sh` — currently builds `v9` kernel + `boot_b-msiack-diag-v9.img`.
- `scripts/run_sd_bootstrap_boot.py` — slot-B writer/UART runner. **Currently selects
  `vendor_boot_b-diag-v9-hmb-nommc.img` (1b4cb832…), `boot_b-msiack-diag-v9.img` (de286f9d…),
  `init_boot_b-stockabi-diag.img` (3c22c4ae…).**

### Kernel source state (WSL `/home/dinhcap/cubie/stock/linux-5.15`)

clean rev1 + MSI ack fix + diagnostic instrumentation +:
`diag_dma32`, `diag_no_dbbuf`, `diag_single_vector`, **`diag_io_delay_ms`**, doorbell/SQE capture,
cdw10/cdw11 in the submit line. Backups unchanged in `/home/dinhcap/cubie/stock/backup-diag-instr/`.

---

## 7. Diagnostic init status (IMPORTANT)

`patches/android/option-a-v2/stockabi-nvme-diag/init.c` has been **edited in source** to fix the
false-pass problem:

- `O_DIRECT` is now mandatory (no buffered fallback),
- any `r != 4096` is a failure; `errno` printed only when `r < 0`; short reads reported,
- hash mismatch counted as failure,
- prints `[child] VERDICT PASS/FAIL ok=<n> fail=<n> expected=240`,
- parent reports the child's real status.

**Not yet rebuilt.** All images used in this session still contain the old init that could pass
after zero-byte reads. Rebuild with
`patches/android/option-a-v2/stockabi-nvme-diag/build.sh`, then rebuild the vendor ramdisk
(`scripts/build_diag_nommc_vendor.sh` flow) so `/init` in **both** the vendor ramdisk and
`init_boot` is the strict version (U-Boot concatenates them; the vendor-ramdisk init wins).

---

## 8. Recovery

- COM7 115200 8N1 gives the Android serial shell with `su 0`.
- Manual eth0 ADB: `su 0 ip link set eth0 up`; `su 0 ip addr add 192.168.1.251/24 dev eth0`;
  `su 0 ip rule add pref 30000 lookup main`; `su 0 setprop service.adb.tcp.port 5555`;
  `su 0 setprop ctl.restart adbd`.
- U-Boot fastboot: COM7 `\r\n`, `\x03`, `\r\n`, then `reset\r`.
- Cold boot (unplug ~10 s) restores slot A and gives the best link-probe odds.
- The diag parent still reboots to slot A after ~160 s if the child does not exit.