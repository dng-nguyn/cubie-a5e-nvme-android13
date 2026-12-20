# Release Images — R6 (verified SD-free + auto ADB/Wi-Fi, 2026-12-20)

This directory contains the drop-in production boot-chain images and clean full-image metadata for the verified **R6** SD-free SPI NOR → NVMe Android 13 release. See [`../docs/releases/r6.md`](../docs/releases/r6.md) for release notes and [GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6) for the compressed 128 GB full NVMe image.

## Contents and hashes

See [`SHA256SUMS`](SHA256SUMS) (covers every file inside this `release/` directory).

### `spi/cubie-a5e-spinor-r6.img` — 16 MiB SPI NOR image

SHA-256 `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` *(identical bytes to R5)*

- Layout: `boot0` (factory, checksum `0x6128f4af`), TOC1 (`add_sum 0xf76540c8`, valid_len 955,392; items `u-boot`, `monitor`, `scp`, `dtb`), SPI GPT (`boot-resource`, `env`), env at `0x120000` (CRC32 `0xe2a032cd`, identical to `env-nvme-ll4-bd2.fex`), rest erased `0xff`.
- U-Boot: `u-boot.bin` 522,783 B (`490db114…`), control DTB `0ecc752b…`, CE 3.0, SHA-256, SPI0 50 MHz, `CONFIG_SUNXI_COMP_NONE=y`, `CMD_GPT` off.
- Validation: `validation.txt` → `OK (1 warning(s))` (expected: backup GPT absent).
- Manifest: `manifest.json` (original pack manifest; image path name inside it is `cubie-a5e-spinor-candidate.img` — same bytes).

Flashing: see [`../docs/guides/flashing-and-installation.md`](../docs/guides/flashing-and-installation.md#step-5-flash-cubie-a5e-spinor-r6img-to-devmtd0) (`a5e_mtd_tool` for any starting chip state, or `spi_r5.py --prepare` / `--apply` for R4 → R5/R6).
Verification: see [`../docs/guides/verification-and-recovery.md`](../docs/guides/verification-and-recovery.md).
Do not write it blindly with `dd`; the flasher boot checks the chip geometry and does a full-chip readback.

### `nvme-slot-a/` — five NVMe slot-A partitions (R6)

| File | NVMe partition | Partition size | SHA-256 |
|---|---|---:|---|
| `env_a.img` | `/dev/block/nvme0n1p3` (`env_a`) | 262,144 | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `boot_a.img` | `/dev/block/nvme0n1p5` (`boot_a`) | 67,108,864 | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `vendor_boot_a.img` *(R6)* | `/dev/block/nvme0n1p7` (`vendor_boot_a`) | 33,554,432 | `5299df576a4d07e4e5fb8558bf71946252b56e25efc879ad7f2ca965ba7255be` |
| `init_boot_a.img` *(R6)* | `/dev/block/nvme0n1p9` (`init_boot_a`) | 8,388,608 | `fb7f099f4bd365e510e33b9f3c7c057e195708542421f832c5072874324681ec` |
| `vbmeta_a.img` *(R6)* | `/dev/block/nvme0n1p13` (`vbmeta_a`) | 131,072 | `ffb7d8863800022e33fd05825396a5c5e4bffc3419ab4542e09c12cca2e9aec4` |

`boot_a.img` is the production stock-ABI 5.15.119 kernel image; `vendor_boot_a.img` and `init_boot_a.img` contain the R6 `preinit_waitdrive` wrapper with `post_boot_helper` (auto Ethernet ADB TCP 5555 + AIC8800 power/SDIO scan); `vbmeta_a.img` is the unsigned AVB (`Algorithm: NONE`) header matching these three boot images.

On an existing Android 13 SSD, write them only with [`../scripts/nvme_slot_a_writer.py`](../scripts/nvme_slot_a_writer.py) (allowlist + backups + readback verification). Never touch `super` p11, `misc` p12, `metadata` p21, `media_data` p26, or `userdata` p28.

### `full/` — clean full 128 GB NVMe image metadata

Because the compressed disk image (`android13-nvme-128g-r6-clean.simg.gz`, 2,055,633,560 B, SHA-256 `a2acb255464d48f99c1e93f7b05d127d73742abfcb7a38b8a6ad047a57b681d7`) is too large for Git, it is hosted on [GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6). See [`full/README.md`](full/README.md) for composition, restore commands, manifest (`clean-image-manifest.json`), checksums (`SHA256SUMS-r6.txt`), and GPT validation (`clean-gpt-validation.txt`).

### `logs/` — UART evidence from verified runs

| Log | Content |
|---|---|
| `uart-sd-free-warmreboot-r6f-adbwifi-20261220.txt` | **Verified R6 SD-free boot** (auto Ethernet ADB + auto Wi-Fi HAL, `BOOTEVENT OFF` 18.98 s) |
| `uart-sd-free-coldboot-r5-20261220.txt` | Verified R5 SD-free cold boot (`BOOTEVENT OFF` 17.70 s) |
| `uart-sd-free-warmreboot-r5-20261220.txt` | Verified R5 SD-free warm reboot #1 (`BOOTEVENT OFF` 19.39 s) |
| `uart-sd-free-warmreboot2-r5-20261220.txt` | Verified R5 SD-free warm reboot #2 (`BOOTEVENT OFF` 17.77 s) |
| `uart-sd-free-coldboot-r4-20261220.txt` | R4 failure reference: `Bad gzipped data` / `uncompress error -1` |
| `uart-sd-free-coldboot-20261220.txt` | Earlier first SD-free attempt (`board-min` DTB failure) for history |
| `uart-sd-bootstrap-nvme-20261220-142034.txt` | Production baseline boot with queue-timeout restoration verified |

## Not included in Git

- `android13-nvme-128g-r6-clean.simg.gz` (hosted on GitHub Release `r6`) and uncompressed `.simg`/`.raw` images.
- Live Android `super` (p11) and `userdata` (p28) contents on existing boards (must be preserved during 5-partition updates).
- SD flasher card images (`boot_b-spinor-tool.img` `81534b1b…`, `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` `807b6b28…`, slot-B bootstrap set) — see [`../docs/guides/flashing-and-installation.md`](../docs/guides/flashing-and-installation.md#step-4-boot-into-the-microsd-slot-b-spi-flasher-environment) and `../scripts/build_spinor_tool_images.sh`.
- Original SPI/NVMe pre-write backups (`spinor-live-backup-20261220.bin`, `nvme-slot-a-pre-20261220/`) — kept in the maintainer archive.
