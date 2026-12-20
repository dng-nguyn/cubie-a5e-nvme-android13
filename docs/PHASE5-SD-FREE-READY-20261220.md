# Phase 5 SD-Free Ready Snapshot (2026-12-20)

Status: **READY FOR PHYSICAL microSD REMOVAL & COLD BOOT TEST.**

## 1. SPI NOR (`winbond,w25q128fw`, JEDEC `ef6018`, `16,777,216` B, 4 KiB erase)
- Probed cleanly via fixed `dtb-slot-a-gen2-cldo1on-spinor.dtb` (`ae80dad8d328e9f049dcfccbe442ea26d0bbac140ff59f0a00d5dcffecf62914`) and `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` (`807b6b28372bcb77af86862ba0ebbb56e5e81fc5cf74f9e83a42a1bf9cae3206`).
  - Root cause fixed: added `sunxi,spi-bus-mode=<0x10>`, `sunxi,spi-cs-mode=<0x01>`, `sunxi,spi-num-cs=<1>`, `clock-frequency=<50000000>`, `PC15`/`PC16` in `spi0@1`/`spi0@2`, 1-bit rx/tx widths, and disabled `sdmmc@4022000`.
- **Backup** (2× matched `a5e_mtd_tool read` + `/dev/mtd0ro`): `backups/spinor-live-backup-20261220.bin`
  - Size: `16,777,216` B, SHA-256: `dffab0dd410657cb30c7b2fd7f2586a4792e8472e58882b3532581f8111a646d` (factory-erased `0xFF`).
- **Flashed** via `tools/a5e_mtd_tool` (`9b2ae59f…`): `images/spinor-candidate-ll4-bd2/cubie-a5e-spinor-ll4-bd2.img`
  - Result: `unchanged=3844 written=252 verified=4096`.
  - Independent readback (`spi_verify.bin` & `/dev/mtd0ro`): `1cce4af9ba6a76d7844204c4de0b381e2f9c018cd1a017b535192b0743730f07`.
- Verified internal headers:
  - `boot0`: `eGON.BT0`, len `61440`, checksum `0x6128f4af` (OK)
  - `toc1`: `sunxi-package` at `0x010000`
  - `gpt`: `EFI PART` at `0x0FC200`
  - `env` (`0x120000..0x140000`): CRC32 `0xe2a032cd` (OK), `loglevel=4`, `bootdelay=2`, `nor_root=/dev/nvme0n1`, `bootcmd=run setargs_nor boot_normal`

## 2. NVMe Slot A (`SAMSUNG MZ9L4128HCHQ-00BH1`, `128,035,676,160` B)
Backups saved in `backups/nvme-slot-a-pre-20261220/`.
- `nvme0n1p3 (env_a)`: `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` (CRC32 `0xe2a032cd`)
- `nvme0n1p5 (boot_a)`: `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673`
- `nvme0n1p7 (vendor_boot_a)`: `e80bc59ec0ade55095fb2955a00f0d6a4c6cb4297af7bdf802ce5e46269b30a4`
- `nvme0n1p9 (init_boot_a)`: `5fc54f96cecf7a1a39ff7688bf6b090acbdd39cc58ed99a3ba18c7e9e1ee3562`
- `nvme0n1p13 (vbmeta_a)`: `dc8d4d5b56abdc9a242971ea13ca8b1b6b7cafc127d24c3783a9143de21e2c54` (`Algorithm: NONE`, `Flags=0`, no-FEC `vendor_dlkm` root `e4727b55…`)
- Untouched: `p11 (super)`, `p12 (misc, ab_suffix='a')`, `p21 (metadata)`, `p26 (media_data)`, `p28 (userdata)`, `p24 (dtbo_a)`, `p15 (vbmeta_system_a)`, `p17 (vbmeta_vendor_a)`.

## 3. Baseline Recovery Verification
- All 9 files in `patches/android/option-a-v2/sd-bootstrap/slot-b-rev1/` match `A5E-transfer-baseline-20261220.sha256`.
- `scripts/run_sd_bootstrap_boot.py` `FILES` matches the 9-file baseline verbatim.

## 4. Next Step (Physical Action Required)
Allwinner `sun55iw3p1` BROM prioritizes `SDC0` (microSD) over `SPI0` (SPI NOR), and stock microSD `boot0` (`655a7d27…`) must stay intact for recovery.
Once the user **physically removes the microSD card and power-cycles**, run:
```powershell
python C:\Users\Admin\Desktop\Cubie-A5E-NVMe\scripts\verify_sd_free_boot.py --reboot --seconds 70
```
(or without `--reboot` if capturing the cold boot directly).

## 5. Reserve Plan if SD-Free Cold Boot Fails in U-Boot or Linux
- U-Boot PCIe handoff patch (`aw-prod`): add 50 ms settle between `PL11=1` and `PH11=0` (`drivers/pci/pcie_sunxi_rc.c:416-423`), avoid duplicate `pci_init()` (`board/sunxi/board_common.c:826`), and disable LTSSM cleanly in `sunxi_pcie_exit()` (`drivers/pci/pcie-sunxi-plat.c:379-388`).
- Linux CTO fallback: clean non-diag `prescan-ctrlreset` kernel (tested 2/2 clean at 75–79 µs Identify latency in Phase 4C).
