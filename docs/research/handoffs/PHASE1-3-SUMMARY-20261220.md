# Cubie A5E · Phases 1–3 Summary (2026-12-20)

## Phase 1 — Target Safety & Source Isolation

- **Hardened [run_sd_bootstrap_boot.py](file:///C:/Users/Admin/Desktop/Cubie-A5E-NVMe/scripts/run_sd_bootstrap_boot.py):**
  - Integrated `SD_PARTS` and `verify_sd_recovery_targets()` checking `ro.product.device`, `sys.boot_completed=1`, `ro.boot.slot_suffix=_a`, `ro.boot.boot_devices` (`4020000.sdmmc`, no `pcie`), `id -u == 0`, `mmcblk0` type `SD`, `super -> mmcblk0p11`, `userdata -> mmcblk0p27`, `dm-0`/`dm-6` slaves, local file sizes/hashes, and every destination partition's symlink, byte size, and `uevent` `PARTNAME`/`DEVTYPE`.
  - Added `--preflight-only`. Uses direct `/dev/block/mmcblk0p*` paths for `misc` backup, writes, and readback checks, re-verifying each symlink immediately before `dd`.
- **Hardened [ensure_slot_a_adb.py](file:///C:/Users/Admin/Desktop/Cubie-A5E-NVMe/scripts/ensure_slot_a_adb.py):**
  - Honors `CUBIE_ADB_TARGET` (else auto-detects online `a527-radxa-a5`, fallback `.251`).
  - Requires `sys.boot_completed=1`, `slot_suffix=_a`, `4020000.sdmmc`, and no `pcie` in `adb_ready()`.
- **Verification:**
  - Offline unit tests ([test_sd_target_preflight.py](file:///C:/Users/Admin/Desktop/Cubie-A5E-NVMe/scripts/test_sd_target_preflight.py)): **6/6 PASS** (accept valid SD; reject NVMe boot, wrong symlink, wrong size, wrong `PARTNAME`, oversized image).
  - Live read-only `--preflight-only` on `192.168.1.209:5555`: **PASS**.
  - All 9 staging files matched [A5E-transfer-baseline-20261220.sha256](file:///C:/Users/Admin/Documents/Codex/2026-12-18/r/outputs/A5E-transfer-baseline-20261220.sha256).
  - WSL backups in `/home/dinhcap/cubie/stock/backup-transfer-20261220/` (`pci.c.dc2` `4ff0b178…`, `pcie-sunxi-rc.c.diag` `fdb020b0…`, `pcie-sunxi-plat.c.diag` `122e3580…`).
  - Isolated build output cloned: `out-stock` → `/home/dinhcap/cubie/stock/out-exp-diag` (`vmlinux.symvers` `8a9725422cc3f122a2192d67af188d145d599206ddf8f26ccf58ae5dcd9e19d3`).

## Phase 2 — Final Queue-Fixed Baseline Acceptance

All runs used the exact final queue-fixed `boot_b-msiack.img` (`c96ddaae…`), `vendor_boot_b-gen2-cldo1on-waitdrive.img` (`e80bc59e…`), `init_boot_b-waitdrive.img` (`5fc54f96…`). Live readbacks confirmed on every run: `sys.boot_completed=1`, `ro.boot.boot_devices=soc@3000000/4800000.pcie`, `slot_suffix=_a`, `super=/dev/block/nvme0n1p11`, `userdata=/dev/block/nvme0n1p28`, `nvme0/state=live`, `nvme_core/parameters/io_timeout=30`, `nvme0n1/queue/io_timeout=30000`.

| Run Log | `env_b` | Result | Reset Event | `READY` | `boot_progress_start` | `enable_screen` | `sf_stop_bootanim` | `BOOTEVENT OFF` | Live `io_timeout` / `queue` |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| `uart-sd-bootstrap-nvme-20261220-144311.txt` | `loglevel4` | `NO_CFS_CLEAN` | none | 2.071 s | 7365 ms | 15881 ms | 17274 ms | 18.804 s | `30` / `30000` |
| `uart-sd-bootstrap-nvme-20261220-144621.txt` | `loglevel4` | `NO_CFS_CLEAN` | none | 2.113 s | 7453 ms | 16029 ms | 17405 ms | 18.893 s | `30` / `30000` |
| `uart-sd-bootstrap-nvme-20261220-144923.txt` | `loglevel4` | `NO_CFS_CLEAN` | none | 2.096 s | 7319 ms | 15357 ms | 16175 ms | 17.721 s | `30` / `30000` |
| `uart-sd-bootstrap-nvme-20261220-145159.txt` | `loglevel4` | `NO_CFS_CLEAN` | none | 2.101 s | 7295 ms | 15345 ms | 16187 ms | 17.653 s | `30` / `30000` |
| `uart-sd-bootstrap-nvme-20261220-145435.txt` | `loglevel8` | **`CFS_RESET_OBSERVED`** | 8.075 s (`CSTS=0x3, PCI_STATUS=0x10`) | 8.312 s | 36029 ms | 50895 ms | 52290 ms | 53.822 s | `30` / `30000` |

Note: `loglevel=4` was 4/4 clean here (7/7 clean across recent sessions), whereas `loglevel=8` hit CFS on attempt #1.

## Phase 3 — `v10-recov-trace` Recovery-Time CFS & Idle Control

### Artifacts
- Patch: `patches/android/option-a-v2/pm9b1-v10-recov-trace.patch` (`apply_v10_recov_trace.py`)
- Archive: `research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack-diag-v10-trace/`
- `Image`: `793f09aa73be1e69dbae37791485b68c4a5ee8eef1f6b59e9b7b9965086534f5`
- `vmlinux.symvers`: `8a9725422cc3f122a2192d67af188d145d599206ddf8f26ccf58ae5dcd9e19d3` (unchanged)
- `boot_b-msiack-diag-v10-trace.img`: `8a72f24193054faec01d3436565c2d303580087c4177746b75171b26f5688d7c`
- `init_boot_b-stockabi-strict.img`: `f9c76386474ffcfdbf05eac6914b4c8145c3ce27328ec812c73cc079aaf80dc0`
- `env_b-full.img`: `8ec6e73e5e0a3580254fed7618fc58aaed51df2f637dac0dc30f85a79263e88c`
- `vendor_boot_b-diag-v10-trace-idle0.img`: `8428b9b41034c438c7f058c65d6ca1ef96048521314faa032642ff624aa5d2bf`
- `vendor_boot_b-diag-v10-trace-idle100.img`: `8b3b82b7667eb3fcb1a5fb09c932fa7a19d3323d99fa4e9779e39ed59e1026a6`
- `vendor_boot_b-diag-v10-trace-idle250.img`: `705e58e73a230c2490af5a6b6573a32e00e470c9dd4e0c422fabdbb0ad15424b`
- `vendor_boot_b-diag-v10-trace-idle500.img`: `d92f2b4c5c93e2dd8e66831fe3f60349bf656fa35b15b97e9d9be3a7195794eb`

All runs used `diag_quiet_submit=1 diag_recov_trace=1 diag_recov_clear_aer=1 diag_pm9_aer=1 diag_single_vector=1 nvme.max_host_mem_size_mb=0 pcie_aspm=off nvme_core.io_timeout=2`.

### Results

| Variant | Log | Initial CFS | Idle Window (`csts=1`, no `IDLE_CFS`) | Identify `DB_WR` (`op=0x06`, `pre=1`, `post=1`) | Identify `CQE` (`val=0x0001`, `csts=3`) | Identify Latency | Next Admin (`op=0x09`) | `POST_ID` / `FINAL` AER (cleared at `71 µs`) | Strict Verdict |
|---|---|---|---:|---:|---:|---:|---:|---|---|
| **A #1 (`idle0`)** | `145814` | No (`NO_CFS_CLEAN`) | n/a | n/a | n/a | n/a | n/a | `UE=0`, `CE=0`, `RST=0`, `SRC=0` | `PASS ok=240 fail=0` |
| **A #2 (`idle0`)** | `150153` | Yes (`UE=0x4000`, `RST=0x24`) | none | `105 µs` | `44,488 µs` | **44.38 ms** | `195 µs` | `UE=0x4000`, `CE=0`, `CAP=0x1ee`, `RST=0x24`, `SRC=0x1000000` | `PASS ok=240 fail=0` |
| **B (`idle100`)** | `150534` | Yes (`UE=0x4000`, `RST=0x24`) | `74` → `106,611 µs` | `106,645 µs` | `151,574 µs` | **44.93 ms** | `193 µs` | `UE=0x4000`, `CE=0`, `CAP=0x1ee`, `RST=0x24`, `SRC=0x1000000` | `PASS ok=240 fail=0` |
| **C (`idle250`)** | `150915` | Yes (`UE=0x4000`, `RST=0x24`) | `73` → `267,228 µs` | `267,301 µs` | `318,537 µs` | **51.24 ms** | `192 µs` | `UE=0x4000`, `CE=0`, `CAP=0x1ee`, `RST=0x24`, `SRC=0x1000000` | `PASS ok=240 fail=0` |
| **D (`idle500`)** | `151254` | Yes (`UE=0x4000`, `RST=0x24`) | `74` → `534,936 µs` | `535,013 µs` | `580,033 µs` | **45.02 ms** | `520 µs` | `UE=0x4000`, `CE=0`, `CAP=0x1ee`, `RST=0x24`, `SRC=0x1000000` | `PASS ok=240 fail=0` |

### Key Conclusions (Observed Evidence)
1. **The second CFS/CTO is unambiguously triggered by the first outbound NVMe command after controller reset (Admin Identify `op=0x06`), NOT by elapsed time post-reset.** Across 0, 106.5, 267.2, and 534.9 ms of idle polling after reset and AER clear, `CSTS` remained `0x1` with zero `IDLE_CFS` events.
2. **Clearing RW1C AER before Identify isolates the second error cleanly:** it is a **brand-new Completion Timeout** (`UE=0x4000`, `FEP=14`, `RST=0x24`, `CE=0`, `SRC=0x01000000`, `HDR=0/0/0/0`), explaining why earlier uncleared captures saw `RST=0x2c` (`MULTI_UNCOR`) and `CE=0x8000` (Header Log Overflow).
3. **Identify `op=0x06` completes with `val=0x0001` (SUCCESS) after 44.38–51.24 ms with `CSTS.CFS=1` already latched**, consistent with the PM9B1 hitting its default Completion Timeout once (~44–51 ms), latching `CFS`, then succeeding on retry/subsequent completion. All subsequent admin and I/O commands complete in ~57–520 µs with zero additional AER events (`RST=0x24`, `CE=0` unchanged at `FINAL`) and `240/240` hash-matched reads.
4. **Open question for Phase 4:** Why did the **very first** command after controller reset (`op=0x06` Identify) incur a ~44–51 ms Completion Timeout in **4/4** recovered runs, and why is the **initial** first I/O Read (`op=0x02`) CTO correlated with `loglevel=8` / UART activity rather than occurring every time at `loglevel=4`? Compare controller-only reset, PCIe link retrain, and UART/console-activity/DMA-address controls next.
