> **STATUS UPDATE (2026-12-20 ~18:10):** This handoff is historical. The DTB/NVMe/CE/compression work is complete and SD-free SPI NOR -> NVMe Android 13 boot is now verified (R5 image `a9811f14...`). See `HANDOFF-20261220-SD-FREE-BOOT-SUCCESS.md` for current state, artifacts and next steps.

# Handoff — Cubie A5E SD-Free SPI NOR + NVMe Android 13 (2026-12-20)

**Status:** SPI NOR and NVMe slot A are flashed and readback-verified. The **first SD-free cold boot succeeded all the way through SPI NOR `boot0` → 4 GiB DRAM → TOC1 → BL31 → `aw-prod` U-Boot**, then halted cleanly because the embedded U-Boot control FDT (`board-min`) omitted `&spi0` / `&spi0_pins_*` / `spi_board0`. The fix (`/home/dinhcap/cubie/board-radxa/uboot-board.dts`) is already on disk in WSL.

---

## 1. Current Live Hardware State (verified ~17:15 +07, 2026-12-20)

| Item | Actual State |
|---|---|
| microSD card | **Physically REMOVED** |
| Live board | Halted in SPI NOR `aw-prod` U-Boot (`### ERROR ### Please RESET the board ###`, see [uart-sd-free-coldboot-20261220.txt](file:///C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-free-coldboot-20261220.txt)) |
| Ethernet / ADB | `192.168.1.209` offline (not booted to Linux) |
| UART | `COM7`, 115200 8N1 (`Prolific USB-to-Serial`). **Only one process/worker may access `COM7` or ADB at a time.** |
| SPI NOR (`/dev/mtd0`) | Winbond `w25q128fw` (`ef6018`, 16 MiB, 4 KiB erase). Contains `cubie-a5e-spinor-ll4-bd2.img` (`1cce4af9…`, full readback verified). |
| NVMe SSD (`nvme0n1`) | `SAMSUNG MZ9L4128HCHQ-00BH1` (`128,035,676,160` B). Slot A (`p3/p5/p7/p9/p13`) already updated & readback-verified (Section 4). |
| Recovery microSD | **Intact.** Slot A untouched; `boot0` (`655a7d27…`) untouched; `scripts/run_sd_bootstrap_boot.py` restored to exact 9-file production baseline; `misc` has slot B `tries=1` so reinserting microSD boots straight into stock slot-A recovery on `192.168.1.209:5555`. |

---

## 2. Exact Blocker Diagnosed on First SD-Free Cold Boot

**Log:** [uart-sd-free-coldboot-20261220.txt](file:///C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/uart-sd-free-coldboot-20261220.txt)

### What worked on the very first SD-free cold boot
- BROM → SPI NOR `boot0` (`33d8db429a-dirty`)
- DRAM training: `4096 MBytes`, LPDDR4 1200 MHz, soft training memtest pass
- SPI NOR `boot0` read: `spinor id is: ef 60 18, read cmd: 0b` (`w25q128fw`)
- TOC1 loaded: `u-boot`, `monitor` (BL31 `v2.5(debug):a6e1826c1`), `scp`, `dtb`
- `aw-prod` U-Boot started: `U-Boot 2018.07-gbb3a845-dirty (Jul 29 2025 - 02:16:35 +0000)`

### Exact failure (lines 97–102)
```text
[10.301]flash init start
[10.303]workmode = 0,storage type = 3
FDT ERROR:fdt_get_all_pin:get property handle pinctrl-0 error:FDT_ERR_INTERNAL
[10.314]unrecognized JEDEC id bytes: 00, 00, 00
initcall sequence bffab284 failed at call 4a00fda5 (err=-1)
### ERROR ### Please RESET the board ###
```
*(Note: lines 82 and 88 also showed non-fatal `FDT ERROR:fdt_get_all_pin:get property handle pinctrl-0` on `I2C` and `twi-supply` because `board-min` omitted `&twi6` too.)*

### Confirmed root cause
`images/spinor-candidate-env-nvme/cubie-a5e-spinor-candidate.img` (and therefore `images/spinor-candidate-ll4-bd2/cubie-a5e-spinor-ll4-bd2.img`) built `aw-prod` with `LICHEE_BOARD_CONFIG_DIR=/home/dinhcap/cubie/board-min` (`patches/uboot/uboot-board-min.dts`, `u-boot.dtb = 27,942` B). That minimal DTS **omitted**:
- `&spi0_pins_a`, `&spi0_pins_b`, `&spi0_pins_c` (empty nodes in embedded `u-boot.dtb` at `0x85b6c`)
- `&spi0` (`pinctrl-0`, `pinctrl-1`, `clock-frequency`, `spi_slave_mode`, `spi0_cs_number`)
- `spi_board0` (`compatible = "spi-nor"`)
- `&twi6` (`axp2202`, `twi-supply = <&reg_aldo3>`)

### Ready fix already on disk in WSL
`/home/dinhcap/cubie/board-radxa/uboot-board.dts` (`26,614` B) already contains:
- `&spi0` (`status = "okay"`, `clock-frequency = <100000000>`, `pinctrl-0 = <&spi0_pins_a &spi0_pins_b>`, `pinctrl-1 = <&spi0_pins_c>`, `spi0_cs_number = <1>`) + `spi_board0` (`compatible = "spi-nor"`, `spi-max-frequency = <50000000>`, 1-bit rx/tx)
- `&spi0_pins_a`: `PC12`, `PC2`, `PC4` (`muxsel = <4>`, `function = "spi0"`, `drive = <1>`, `pull = <1>`)
- `&spi0_pins_b`: `PC3`, `PC15`, `PC16` (`muxsel = <4>`, `function = "spi0"`, `drive = <1>`, `pull = <1>`)
- `&spi0_pins_c`: `PC12`, `PC2`, `PC4`, `PC3`, `PC15`, `PC16` (`io_disabled`, `muxsel = <15>`)
- `&pcie { status = "okay"; }` and `&combophy { status = "okay"; }`
- `&twi6` (`status = "okay"`, `twi-supply = <&reg_aldo3>`, `pmu0: pmu@34` `axp2202`)
- `&power_sply` (`cldo1_vol = <1001800>`, `cldo4_vol = <1003300>`, `cldo3_vol = <1003300>`, `aldo3_vol = <1003300>`, etc.)
- Size check (per `research/07-uboot-build-package.md`): `board-radxa` `u-boot.dtb` is ~`40,363` B → `u-boot.bin` is ~`520,471` B (`<= 524,288` B = `0x080000`), so it fits inside the existing `0x080000` TOC1 slot with zero overflow.

---

## 3. Exact Next Steps

1. **Rebuild `aw-prod` U-Boot in WSL with `board-radxa`:**
   - Source tree: `/home/dinhcap/cubie/aw-prod` (`sun55iw3p1_android_nor_nvme_defconfig`, preserve existing `.config`).
   - Run with `LICHEE_BOARD_CONFIG_DIR=/home/dinhcap/cubie/board-radxa` and `KCFLAGS=-Wno-error`.
   - Before building, double-check whether `board-radxa/uboot-board.dts` needs any adjustment for `pcie3v3`/`pcie1v8`, `boot_clock`, or `storage_type`, and verify `u-boot.bin <= 524288` B.
   - Decompile the new `u-boot.dtb` (`dtc -I dtb -O dts`) and confirm: `spi@4025000` has `pinctrl-0`, `pinctrl-1`, `spi_board0`; `spi0@0/1/2` have `PC2/PC3/PC4/PC12/PC15/PC16`; `pcie@4800000` and `combophy` are `okay`; `twi6` is `okay`.
   - Also keep note of the earlier `aw-prod` PCIe handoff audit (in reserve if Linux hits CTO or U-Boot fails to train PM9B1):
     - No 50 ms settle between `PL11=1` and `PH11=0` (`drivers/pci/pcie_sunxi_rc.c:416-423`).
     - `pci_init()` called twice overall (`drivers/sunxi_flash/nvme_blk.c:32` and `board/sunxi/board_common.c:826`).
     - `sunxi_pcie_exit()` (`drivers/pci/pcie-sunxi-plat.c:379-388`) does not call `sunxi_pcie_plat_ltssm_disable()`.

2. **Repack a new 16 MiB SPI NOR image:**
   - Use `scripts/build_spinor_candidate.py` against the reference image (`images/spinor-candidate/cubie-a5e-spinor-candidate.img`, SHA-256 `a1017e5a…` — or `images/spinor-candidate-env-nvme/cubie-a5e-spinor-candidate.img`, check `manifest.json`!) with the new `board-radxa` `u-boot.bin`.
   - Ensure `env` at `0x120000..0x140000` uses `images/spinor-candidate-ll4-bd2/env-nvme-ll4-bd2.fex` (`ab46f10a…`, CRC32 `0xe2a032cd`, `loglevel=4`, `bootdelay=2`).
   - Run `scripts/validate_spi_image.py` (expect exit `0`, only expected backup-GPT warning).
   - Verify `boot0` checksum, TOC1 header end magic `0x3b45494d`, and embedded `u-boot.dtb` contents inside the packed image.

3. **Flash the new SPI NOR image (requires temporary microSD reinsertion):**
   - Ask the user to reinsert the stock microSD card and power-cycle → wait for `ensure_slot_a_adb.py 180` (`CUBIE_ADB_TARGET=192.168.1.209:5555`).
   - Temporarily point `run_sd_bootstrap_boot.py` `FILES` at `boot_b-spinor-tool.img` (`81534b1b…`) + `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` (`807b6b28…`), boot with `BOOT_CAPTURE_SECONDS=75`, and **immediately restore `run_sd_bootstrap_boot.py` to the 9-file production baseline**.
   - Enable TCP ADB over `COM7` (`su 0 setprop service.adb.tcp.port 5555; su 0 stop adbd; su 0 start adbd`).
   - Push `tools/a5e_mtd_tool` (`9b2ae59f…`) and the new 16 MiB SPI image; run `--dry-run`, live `flash`, and independent full 16 MiB readback SHA-256 verification on `/dev/mtd0ro`. Remove temp files in `/data/local/tmp/`.

4. **Test SD-free cold boot:**
   - Do **not** rewrite NVMe slot A (already updated & verified, Section 4) unless changing kernel/env.
   - Ask the user to physically remove the microSD card and power-cycle while capturing `COM7` (e.g., passive capture or `scripts/verify_sd_free_boot.py`).
   - Confirm: `aw-prod` U-Boot → `sunxi_flash: using NVMe for Android partitions` → `env_a` (`loglevel=4`, `bootdelay=2`) → Android 13 boot complete (`sys.boot_completed=1`, `ro.boot.boot_devices=soc@3000000/4800000.pcie`, `ro.boot.slot_suffix=_a`, `super=/dev/block/nvme0n1p11`, `userdata=/dev/block/nvme0n1p28`, zero `mmcblk*`, `nvme0/state=live`, `io_timeout=30` s / `30000` ms).
   - Then run repeated cold/warm reboot reliability checks.

---

## 4. Verified Artifacts, Backups & Prior Phase Summary

### Completed Phases
- **Phase 1 (Target Safety & Isolation):** Hardened `scripts/run_sd_bootstrap_boot.py` (`--preflight-only`, `SD_PARTS`, direct `/dev/block/mmcblk0p*` writes), `scripts/ensure_slot_a_adb.py` (`CUBIE_ADB_TARGET`, `sys.boot_completed=1`, `4020000.sdmmc`, no `pcie`), `scripts/test_sd_target_preflight.py` (6/6 PASS). WSL backups at `/home/dinhcap/cubie/stock/backup-transfer-20261220/`.
- **Phase 2 (Baseline Acceptance):** 5/5 verified (4/4 `loglevel=4` clean at 17.6–18.9 s; 1/1 `loglevel=8` CFS-recovered at 53.8 s; all verified `30 s / 30000 ms`).
- **Phase 3 (`v10-recov-trace`):** Recovery CTO is triggered by post-reset Admin Identify (0/4 `IDLE_CFS` across 0–535 ms idle) and is a brand-new CTO (`UE=0x4000`, `CE=0`, `CAP=0x1ee`, `RST=0x24`). See [PHASE1-3-SUMMARY-20261220.md](file:///C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/PHASE1-3-SUMMARY-20261220.md).
- **Phase 4 (`v11-rootcause` 4A–4E):** 4B `ep-cto6` shifted Identify CTO to `137.944 / 137.947 ms` (genuinely lost completion). 4C `prescan-ctrlreset` was 2/2 clean at `75 / 79 µs`, zero AER (**keep in reserve** if SD-free Linux boot hits CTO). 4D link retrain (0/2) and 4E delay200 (0/1) still hit initial + ~44.3 ms CTO. 4A direct `pcie_flr` left RP `PCI_COMMAND=0x0000`/`LC=3011` and removed `nvme0`. See [PHASE4-ROOTCAUSE-20261220.md](file:///C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/PHASE4-ROOTCAUSE-20261220.md).
- **Phase 5.1 (SPI NOR Tool & Backup):** Built `out-spinor-tool` (100% stock-ABI compatible: `missing=0 changed=0 added=74`). Fixed `scripts/build_spinor_and_nvme_dtbs.sh` (`sunxi,spi-bus-mode=<0x10>`, `sunxi,spi-cs-mode=<0x01>`, `sunxi,spi-num-cs=<1>`, `clock-frequency=<50000000>`, `PC15`/`PC16` in `spi0@1`/`spi0@2`, 1-bit rx/tx widths, `sdmmc@4022000` disabled). Probed `w25q128fw` (`ef6018`) and dumped 2×-verified backup.
- **Phase 5.2 (NVMe Slot-A Update — DONE & VERIFIED):** Pre-write backups in `backups/nvme-slot-a-pre-20261220/`. Written & full SHA-256 readback verified with `scripts/nvme_slot_a_writer.py` (all unit tests in `scripts/test_nvme_slot_a_writer.py` pass).
- **Phase 5.3 (Initial SPI NOR Flash — needs reflash with `board-radxa` U-Boot FDT fix):** See [PHASE5-SD-FREE-READY-20261220.md](file:///C:/Users/Admin/Desktop/Cubie-A5E-NVMe/logs/PHASE5-SD-FREE-READY-20261220.md).

### Key File Hashes (SHA-256)
| Artifact | Size | SHA-256 |
|---|---:|---|
| `backups/spinor-live-backup-20261220.bin` (factory-erased `0xFF`) | 16,777,216 | `dffab0dd410657cb30c7b2fd7f2586a4792e8472e58882b3532581f8111a646d` |
| `images/spinor-candidate-ll4-bd2/cubie-a5e-spinor-ll4-bd2.img` (currently flashed, `board-min`) | 16,777,216 | `1cce4af9ba6a76d7844204c4de0b381e2f9c018cd1a017b535192b0743730f07` |
| `images/spinor-candidate-ll4-bd2/env-nvme-ll4-bd2.fex` (CRC32 `0xe2a032cd`) | 131,072 | `ab46f10a…` *(verify full hash before pack)* |
| `images/spinor-candidate-ll4-bd2/env_a-nvme-ll4-bd2.img` (on NVMe `p3`) | 262,144 | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `slot-b-rev1/boot_b-msiack.img` (on NVMe `p5`) | 67,108,864 | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `slot-b-rev1/vendor_boot_b-gen2-cldo1on-waitdrive.img` (on NVMe `p7`) | 33,554,432 | `e80bc59ec0ade55095fb2955a00f0d6a4c6cb4297af7bdf802ce5e46269b30a4` |
| `slot-b-rev1/init_boot_b-waitdrive.img` (on NVMe `p9`) | 8,388,608 | `5fc54f96cecf7a1a39ff7688bf6b090acbdd39cc58ed99a3ba18c7e9e1ee3562` |
| `images/spinor-candidate-ll4-bd2/vbmeta_a-nvme-ll4-bd2.img` (on NVMe `p13`, `NONE`, no-FEC `vendor_dlkm` `e4727b55…`) | 131,072 | `dc8d4d5b56abdc9a242971ea13ca8b1b6b7cafc127d24c3783a9143de21e2c54` |
| `slot-b-rev1/boot_b-spinor-tool.img` (SPI flasher kernel) | 67,108,864 | `81534b1b821c50b810953ef0f3ee1f2a5c677dcd892d168b32feab6d2482157f` |
| `slot-b-rev1/vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` (working SPI0 DTB) | 33,554,432 | `807b6b28372bcb77af86862ba0ebbb56e5e81fc5cf74f9e83a42a1bf9cae3206` |
| `slot-b-rev1/dtb-slot-a-gen2-cldo1on-spinor.dtb` | 140,157 | `ae80dad8d328e9f049dcfccbe442ea26d0bbac140ff59f0a00d5dcffecf62914` |
| `tools/a5e_mtd_tool` (static AArch64 ELF) | 705,936 | `9b2ae59f1c137d0e43ec4833cc5273a7fa2886770eee0ce1919268c6d3cc4161` |
| `slot-b-rev1/env_b-full-loglevel4.img` (runner baseline) | 262,144 | `47b96f520c2656ba89e4ffd54c17cd1861ef346fb48c5a8c08fd17eca7fe5453` |

*(Untouched on NVMe: `p11 super`, `p12 misc` [`ab_suffix='a'`, `ab_magic=0x42434142`], `p21 metadata`, `p26 media_data`, `p28 userdata`, `p24 dtbo_a` [`6d4ab22f…`], `p15 vbmeta_system_a` [`f9201cae…`], `p17 vbmeta_vendor_a` [`b98201b8…`].)*

### Useful Scripts & Tools
- `scripts/build_spinor_candidate.py` — repacks 16 MiB SPI image from reference + `u-boot.bin`.
- `scripts/validate_spi_image.py` — validates SPI NOR image layout/checksums (expect exit `0`, only expected backup-GPT warning).
- `scripts/build_spinor_and_nvme_dtbs.sh` / `scripts/build_spinor_tool_images.sh` — rebuild Linux SPI NOR tool pair.
- `scripts/build_vbmeta_a_nvme.ps1` — regenerate unsigned `vbmeta_a` if `boot_a`/`vendor_boot_a`/`init_boot_a` changes.
- `scripts/nvme_slot_a_writer.py` — strict allowlist writer for NVMe `p3/p5/p7/p9/p13`.
- `scripts/run_sd_bootstrap_boot.py` — hardened SD slot-A → slot-B NVMe bootstrap runner (currently restored to 9-file production baseline).
- `scripts/verify_sd_free_boot.py` — captures & verifies SD-free cold/warm boot over `COM7`.
- `tools/a5e_mtd_tool` — static AArch64 `info` / `read` / `flash [--dry-run]` for `/dev/mtd0`.

### Operational Notes
- In NVMe Android, `service.adb.tcp.port` defaults to unset (`up_eth0` hits a SELinux domain transition warning, though `eth0` still obtains `192.168.1.209`). Enable TCP ADB anytime via `COM7`:
  ```sh
  su 0 setprop service.adb.tcp.port 5555; su 0 stop adbd; su 0 start adbd
  ```
- `/dev/mem` does not exist in this kernel.
- In PowerShell 5.1, do not use `&&`/`||` or `>` for binary `adb exec-out` (PowerShell encodes `>` as UTF-16LE — use `su 0 dd ... /data/local/tmp/...` + `adb pull`).

---

## 5. Strict Constraints to Preserve
- Never overwrite stock microSD `boot0` (`655a7d27…`).
- Never reimage/reflash whole NVMe SSD or touch `p11 (super)`, `p21 (metadata)`, `p26 (media_data)`, `p28 (userdata)`.
- Keep `nvme.max_host_mem_size_mb=0`, `regulator-always-on` on `axp2202-cldo1` (plus `dcdc4`/`cldo4`/`vmid`), and `preinit_waitdrive` runtime timeout restoration (`30` s / `30000` ms).
- Do not use `pci=nomsi`. Do not add unconditional CFS-triggered reset loops.
- Keep a single owner of `COM7` and ADB at a time.

