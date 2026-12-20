# Release Images — R5 (verified SD-free boot, 2026-12-20)

This directory contains the drop-in production images for the verified SD-free SPI NOR →
NVMe Android 13 boot. See [`../docs/releases/r5.md`](../docs/releases/r5.md) for release notes.

## Contents and hashes

See `SHA256SUMS` (all paths relative to this `release/` folder).

### `spi/cubie-a5e-spinor-r5.img` — 16 MiB SPI NOR image

SHA-256 `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93`

- Layout: `boot0` (factory, checksum `0x6128f4af`), TOC1 (`add_sum 0xf76540c8`, valid_len
  955,392; items `u-boot`, `monitor`, `scp`, `dtb`), SPI GPT (`boot-resource`, `env`), env at
  `0x120000` (CRC32 `0xe2a032cd`, identical to `env-nvme-ll4-bd2.fex`), rest erased `0xff`.
- U-Boot: `u-boot.bin` 522,783 B (`490db114…`), control DTB `0ecc752b…`, CE 3.0, SHA-256,
  SPI0 50 MHz, `CONFIG_SUNXI_COMP_NONE=y`, `CMD_GPT` off.
- Validation: `validation.txt` → `OK (1 warning(s))` (expected: backup GPT absent).
- Manifest: `manifest.json` (original R5 pack manifest; image path name inside it is
  `cubie-a5e-spinor-candidate.img` — this file is the same bytes).

Flashing: see [`../docs/guides/flashing-and-installation.md`](../docs/guides/flashing-and-installation.md#step-5-flash-cubie-a5e-spinor-r5img-to-devmtd0) (`a5e_mtd_tool` for any starting chip state, or `spi_r5.py --prepare` / `--apply` for R4 → R5).
Verification: see [`../docs/guides/verification-and-recovery.md`](../docs/guides/verification-and-recovery.md).
Do not write it blindly with `dd`; the flasher boot checks the chip geometry and does a
full-chip readback.

### `nvme-slot-a/` — five NVMe slot-A partitions

| File | NVMe partition | Partition size | SHA-256 |
|---|---|---:|---|
| `env_a.img` | `/dev/block/nvme0n1p3` (`env_a`) | 262,144 | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `boot_a.img` | `/dev/block/nvme0n1p5` (`boot_a`) | 67,108,864 | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `vendor_boot_a.img` | `/dev/block/nvme0n1p7` (`vendor_boot_a`) | 33,554,432 | `e80bc59ec0ade55095fb2955a00f0d6a4c6cb4297af7bdf802ce5e46269b30a4` |
| `init_boot_a.img` | `/dev/block/nvme0n1p9` (`init_boot_a`) | 8,388,608 | `5fc54f96cecf7a1a39ff7688bf6b090acbdd39cc58ed99a3ba18c7e9e1ee3562` |
| `vbmeta_a.img` | `/dev/block/nvme0n1p13` (`vbmeta_a`) | 131,072 | `dc8d4d5b56abdc9a242971ea13ca8b1b6b7cafc127d24c3783a9143de21e2c54` |

`boot_a.img` is the production stock-ABI 5.15.119 kernel image; `vendor_boot_a.img` and
`init_boot_a.img` contain the `preinit_waitdrive` wrapper; `vbmeta_a.img` is the unsigned AVB
(`algorithm NONE`) header matching these three boot images. These exact bytes are already
written and readback-verified on the target SSD (2026-12-20 16:12).

Write them only with `../scripts/nvme_slot_a_writer.py` (allowlist + backups + readback
verification). Never touch `super` p11, `misc` p12, `metadata` p21, `media_data` p26,
`userdata` p28.

### `logs/` — UART evidence from the verified run

| Log | Content |
|---|---|
| `uart-sd-free-coldboot-r5-20261220.txt` | **Verified SD-free cold boot** (R5): U-Boot → Linux → Android, `BOOTEVENT OFF` 17.70 s |
| `uart-sd-free-warmreboot-r5-20261220.txt` | Verified SD-free warm reboot #1 (`BOOTEVENT OFF` 19.39 s) |
| `uart-sd-free-warmreboot2-r5-20261220.txt` | Verified SD-free warm reboot #2 (`BOOTEVENT OFF` 17.77 s) |
| `uart-sd-free-coldboot-r4-20261220.txt` | R4 failure reference: `Bad gzipped data` / `uncompress error -1` |
| `uart-sd-free-coldboot-20261220.txt` | Earlier first SD-free attempt (board-min DTB failure) for history |
| `uart-sd-bootstrap-nvme-20261220-142034.txt` | Production baseline boot with queue-timeout restoration verified |

## Not included here

- Android `super` (p11) and `userdata` (p28) contents — large, live on the SSD, must be
  preserved.
- SD flasher card images (`boot_b-spinor-tool.img` `81534b1b…`,
  `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` `807b6b28…`, slot-B bootstrap set) — see
  [`../docs/guides/flashing-and-installation.md`](../docs/guides/flashing-and-installation.md#step-4-boot-into-the-microsd-slot-b-spi-flasher-environment) and `../scripts/build_spinor_tool_images.sh`.
- Original SPI/NVMe backups (`spinor-live-backup-20261220.bin` factory erased,
  `nvme-slot-a-pre-20261220/` pre-write backups) — kept in the original project tree.
