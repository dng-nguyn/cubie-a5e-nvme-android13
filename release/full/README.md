# Clean Full 128 GB NVMe Image (R6)

The full compressed NVMe disk image is **too large for Git** (~1.91 GiB compressed) and is hosted on GitHub Release **`r6`**:

- **Download:** <https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6>

This folder stores its checksums, manifest, and GPT validation log.

## Files on GitHub Release `r6`

| Asset | Size (bytes) | SHA-256 |
|---|---:|---|
| `android13-nvme-128g-r6-clean.simg.gz` | 2,055,633,560 | `a2acb255464d48f99c1e93f7b05d127d73742abfcb7a38b8a6ad047a57b681d7` |
| `restore_sparse_image.py` | 4,276 | `e56ef4285064f1afecdb2c0547e7718d2927e0d48eca31eac724c3e43b4102d3` |
| `clean-image-manifest.json` | 2,558 | (copy in this folder) |
| `SHA256SUMS-r6.txt` | 790 | (copy in this folder) |

Logical uncompressed sizes (not uploaded individually):
- `android13-nvme-128g-r6-clean.raw`: `128,035,676,160` B (NTFS sparse, ~3.9 GB allocated), SHA-256 `fae85e8aa5a81c3e573abd9ff48a1737c8e1738d20d164222a6cb0f894517d5f`
- `android13-nvme-128g-r6-clean.simg`: `3,871,892,396` B (Android sparse), SHA-256 `c92d2881dbd0d797ca2045f3f61a60d26fadc2e117943c96466ef99ebcc64e98`

## Composition

- **Slot A (R6):** `env_a` (`ed28bffd…`), `boot_a` (`c96ddaae…`), `vendor_boot_a` (`5299df57…`), `init_boot_a` (`fb7f099f…`), `vbmeta_a` (`ffb7d886…`)
- **Kept stock:** `super` (`c937ace6…`), `dtbo_a` (`6d4ab22f…`), `vbmeta_system_a` (`f9201cae…`), `vbmeta_vendor_a` (`b98201b8…`), 28-partition GPT
- **Fresh all-zero:** `misc`, `metadata`, `media_data`, `userdata`, all slot-B partitions, `bootloader_a/b`, `env_b`, `frp`, `empty`, `treadahead`, `private`, `Reserve0`
- **Validation:** `validate_android_gpt.py --min-userdata 1G` → `OK (0 warning(s))` (see [`clean-gpt-validation.txt`](clean-gpt-validation.txt)); restore round-trip verified on slot-A and `super` hashes.

## Restore & Flash

> **Warning:** Writing the full image erases the entire target NVMe SSD. Android formats `metadata` and `userdata` on first boot.

- **Windows** (creates a 128 GB logical NTFS sparse file, ~3.9 GB allocated):
  ```powershell
  python ..\..\scripts\restore_sparse_image.py android13-nvme-128g-r6-clean.simg.gz disk.raw
  ```
  Then write `disk.raw` to the SSD with Etcher, Win32DiskImager, or `dd`.
- **Linux** (direct write to NVMe):
  ```bash
  gzip -dc android13-nvme-128g-r6-clean.simg.gz | simg2img - /dev/nvme0n1
  ```
- Next, flash `cubie-a5e-spinor-r6.img` to SPI NOR `/dev/mtd0` — see [`../../docs/guides/flashing-and-installation.md`](../../docs/guides/flashing-and-installation.md).
- For the complete guide (NTFS sparse, `simg2img` fallback, SSD sizing, loopback inspection, repacking, and troubleshooting), see [`../../docs/guides/clean-nvme-image.md`](../../docs/guides/clean-nvme-image.md).
