# Scripts Index

These are the build, pack, flash, verify and recovery scripts used for the verified R5
release. Most were written for the original project paths
(`C:\Users\Admin\Desktop\Cubie-A5E-NVMe`, `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2`,
`/home/dinhcap/cubie/...`); update the absolute paths if you run them from this folder.

Python on the host: `C:\Users\Admin\AppData\Local\Programs\Python\Python312\python.exe` with
`pyserial`. ADB: `C:\Users\Admin\Downloads\platform-tools\adb.exe`.

## Build / pack

| Script | Purpose |
|---|---|
| `build_r5.sh` | Rebuilds R5 U-Boot in an isolated WSL working copy from `/home/dinhcap/cubie/aw-prod`, packs and validates the SPI image, checks DTB/embedded DTB |
| `build_spinor_candidate.py` | Repacks a 16 MiB SPI NOR image around a new `u-boot.bin` (keeps boot0/TOC1 monitor/scp/dtb, GPT, env) |
| `validate_spi_image.py` | Validates SPI image layout, boot0/TOC1 checksums, GPT, env CRC32, overlap/free ranges |
| `build_spinor_and_nvme_dtbs.sh` | Builds the SPI-capable Linux DTBs (`dtb-slot-a-gen2-cldo1on-spinor.dtb` etc.) |
| `build_spinor_tool_images.sh` | Builds the SD flasher pair `boot_b-spinor-tool.img` and `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` |
| `build_bootstrap_waitdrive.sh` | Compiles `preinit_waitdrive.c` and builds production `init_boot_b-waitdrive.img` + `vendor_boot_b-gen2-cldo1on-waitdrive.img` |
| `build_bootstrap_preinit_initboot.sh` | Earlier preinit init_boot builder (history) |
| `_mk_env_loglevel4.py` | Builds the `loglevel=4` env variant |
| `build_kernel_v9_aer.sh` | Diagnostic kernel rebuild helper (AER instrumentation; **not production**) |
| `build_diag_v9_aer_dc2_images.sh` | Diagnostic AER+DC2 boot/vendor_boot image builder (**not production**) |
| `build_vbmeta_a_nvme.ps1` | Generates the unsigned `vbmeta_a` image for the slot-A boot/vendor_boot/init_boot set |
| `nvme_slot_a_writer.py` | Strict allowlisted writer for NVMe `p3/p5/p7/p9/p13`: backups, preflight, write, readback verify |
| `test_nvme_slot_a_writer.py` | Unit tests for the slot-A writer safety logic |
| `a5e_mtd_tool.c` / `a5e_mtd_tool` | Static AArch64 SPI NOR tool (`info`, `read`, `flash [--dry-run]`), binary SHA-256 `9b2ae59f…` |

## Flash (microSD flasher flow)

| Script | Purpose |
|---|---|
| `select_tool_once.py` | From stock microSD slot-A recovery: verifies SD partitions/boot0, backs up `misc`, writes one 512-byte sector for the one-shot slot-B flasher boot, reboots, captures UART |
| `spi_check.py` | Read-only guard for the flasher boot: target/model/slot/NVMe/MTD/SPI chip checks; common helpers |
| `spi_r5.py` | R4→R5 production flash: full previous-image readback, push tool+image, dry-run, flash, full 16 MiB readback, cleanup |
| `run_slot_b_autoreboot_test.py` | Helpers (`adb`, `sh`, serial capture, target) used by the SD bootstrap runner |
| `run_sd_bootstrap_boot.py` | Writes slot-B SD bootstrap files and boots; hardened target preflight; currently points at the production baseline |
| `set_runner_files.py` | Updates `run_sd_bootstrap_boot.py` `FILES` hashes |
| `ensure_slot_a_adb.py` | Serial/ADB recovery helper (handles U-Boot fastboot exit, brings up Ethernet ADB) |

## Verification / capture

| Script | Purpose |
|---|---|
| `capture_coldboot.py` | Passive COM7 capture across a manual power cycle (used for the R4/R5 cold-boot logs) |
| `warm_reboot_capture.py` | Sends `su 0 sync; su 0 reboot` on COM7 and captures UART for N seconds |
| `verify_sd_free_boot.py` | Opens COM7, captures boot, then runs the live SD-free post-boot check commands |
| `uart_cmd.py` | Send a serial command over COM7 and print the output |

## Typical sequence

```powershell
# 1) SD-free verify
python scripts\verify_sd_free_boot.py --seconds 2

# 2) Flasher flow from stock slot-A recovery (after enabling ADB TCP on COM7)
$env:CUBIE_ADB_TARGET='192.168.1.209:5555'
python scripts\select_tool_once.py --select-and-reboot
# after the flasher boot is up, enable ADB TCP again on COM7, then:
python scripts\spi_r5.py --prepare
python scripts\spi_r5.py --apply
```

See `../docs/BUILD-AND-FLASH-GUIDE.md` for full context, preconditions and expected outputs.
