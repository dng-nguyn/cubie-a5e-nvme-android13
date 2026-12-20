# How-To: Work with the Clean Compressed Sparse NVMe Image (R6)

This guide covers downloading, verifying, restoring, flashing, resizing, inspecting, and repacking **`android13-nvme-128g-r6-clean.simg.gz`** — the clean full 128 GB NVMe Android 13 disk image for the Radxa Cubie A5E (**R6**).

> **Already published:** `android13-nvme-128g-r6-clean.simg.gz` (~1.91 GiB) and all companion R6 files are live on **[GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6)**.

---

## 1. Downloads & reference hashes

Download these assets from [GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6):

| Asset | Size (bytes) | SHA-256 |
|---|---:|---|
| [`android13-nvme-128g-r6-clean.simg.gz`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/download/r6/android13-nvme-128g-r6-clean.simg.gz) | 2,055,633,560 (~1.91 GiB) | `a2acb255464d48f99c1e93f7b05d127d73742abfcb7a38b8a6ad047a57b681d7` |
| [`restore_sparse_image.py`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/download/r6/restore_sparse_image.py) | 4,276 | `e56ef4285064f1afecdb2c0547e7718d2927e0d48eca31eac724c3e43b4102d3` |
| [`SHA256SUMS-r6.txt`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/download/r6/SHA256SUMS-r6.txt) | 790 | (also in [`../../release/full/SHA256SUMS-r6.txt`](../../release/full/SHA256SUMS-r6.txt)) |
| [`clean-image-manifest.json`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/download/r6/clean-image-manifest.json) | 2,558 | (also in [`../../release/full/clean-image-manifest.json`](../../release/full/clean-image-manifest.json)) |
| [`cubie-a5e-spinor-r6.img`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/download/r6/cubie-a5e-spinor-r6.img) | 16,777,216 | `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` |

Uncompressed reference hashes (not uploaded individually):

| File | Size (bytes) | SHA-256 |
|---|---:|---|
| `android13-nvme-128g-r6-clean.simg` (Android sparse) | 3,871,892,396 | `c92d2881dbd0d797ca2045f3f61a60d26fadc2e117943c96466ef99ebcc64e98` |
| `android13-nvme-128g-r6-clean.raw` (logical disk image) | 128,035,676,160 | `fae85e8aa5a81c3e573abd9ff48a1737c8e1738d20d164222a6cb0f894517d5f` |

---

## 2. What is inside the image

The `.simg.gz` file is a **gzip-compressed (`-6`) Android sparse image** representing a full 128 GB (`250,069,680` × 512 B sectors) GPT disk:

- **Sparse format:** 4,096-byte blocks, **76 chunks**, **945,286 raw blocks** (~3.87 GB real payload), with `DONT_CARE` chunks standing in for all empty/zero regions.
- **Validation:** `validate_android_gpt.py --min-userdata 1G` → **`OK (0 warning(s))`** (see [`../../release/full/clean-gpt-validation.txt`](../../release/full/clean-gpt-validation.txt)); restore round-trip verified on all slot-A and `super` hashes.

| Partitions | Content | SHA-256 |
|---|---|---|
| `env_a` (`p3`) | R6 U-Boot environment (`loglevel=4`, `bootdelay=2`) | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `boot_a` (`p5`) | R6 production stock-ABI Linux 5.15.119 kernel | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `vendor_boot_a` (`p7`) | R6 `preinit_waitdrive` ramdisk + Gen2/CLDO1-on DTB | `5299df576a4d07e4e5fb8558bf71946252b56e25efc879ad7f2ca965ba7255be` |
| `init_boot_a` (`p9`) | R6 `preinit_waitdrive` `/init` + `post_boot_helper` | `fb7f099f4bd365e510e33b9f3c7c057e195708542421f832c5072874324681ec` |
| `vbmeta_a` (`p13`) | R6 unsigned AVB (`Algorithm: NONE`, `Flags=0`) | `ffb7d8863800022e33fd05825396a5c5e4bffc3419ab4542e09c12cca2e9aec4` |
| `super` (`p11`) | Stock Android 13 `super` (`system`, `vendor`, `product`, `vendor_dlkm`) | `c937ace63fc48a9626c024960c38455d97ae03f1fc33c50fd0ca064ea07475d8` |
| `dtbo_a` (`p24`) | Stock | `6d4ab22f96f2a12eabc0650a781847601b1193082098b263d1d16cd906e78721` |
| `vbmeta_system_a` (`p15`) | Stock | `f9201cae4296c7ffd9521efc9c21aa92e9d872978115c7577b11611164281d7f` |
| `vbmeta_vendor_a` (`p17`) | Stock | `b98201b85fe1faea0defcf928ee9a449b020256891b363dbaab509496cb9c81c` |
| `misc` (`p12`), `metadata` (`p21`), `media_data` (`p26`), `userdata` (`p28`) | Fresh all-zero (`DONT_CARE` holes) | — |
| Slot B (`boot_b`, `vendor_boot_b`, `init_boot_b`, `dtbo_b`, `vbmeta*_b`), `bootloader_a/b`, `env_b`, `frp`, `empty`, `treadahead`, `private`, `Reserve0` | Fresh all-zero (`DONT_CARE` holes) | — |

Android initializes and formats `metadata` and `userdata` automatically on first boot.

---

## 3. Verify your download

Always check SHA-256 before restoring or flashing.

**Windows PowerShell:**

```powershell
Get-FileHash -Algorithm SHA256 .\android13-nvme-128g-r6-clean.simg.gz
# Expected: A2ACB255464D48F99C1E93F7B05D127D73742ABFCB7A38B8A6AD047A57B681D7
```

**Linux / WSL:**

```bash
sha256sum android13-nvme-128g-r6-clean.simg.gz
# Expected: a2acb255464d48f99c1e93f7b05d127d73742abfcb7a38b8a6ad047a57b681d7
```

---

## 4. Restore & flash on Windows

> **Warning:** Flashing a full disk image **erases everything** on the target NVMe SSD. Double-check the drive letter/model in your imaging tool before writing.

### Requirements

- Python 3 (no extra packages required — `restore_sparse_image.py` uses only the standard library).
- An **NTFS** destination drive for `disk.raw` (**do not** use FAT32 or exFAT: FAT32 hits a 4 GiB limit, and neither supports NTFS sparse files, so you would need 128 GB of free space).
- A USB-to-NVMe enclosure (or secondary M.2 slot) and a raw disk writer (Balena Etcher, Win32DiskImager, or Rufus in DD mode).

### Restore to a sparse raw image

```powershell
python .\scripts\restore_sparse_image.py .\android13-nvme-128g-r6-clean.simg.gz .\disk.raw
```

`restore_sparse_image.py` works on both `.simg.gz` and uncompressed `.simg`. It creates a `128,035,676,160`-byte **NTFS sparse file** that only occupies **~3.9 GB on disk**.

Confirm the file is actually sparse:

```powershell
fsutil sparse queryflag .\disk.raw
fsutil file layout .\disk.raw
```

You can also check **Properties → General** in File Explorer: **Size** should be `128,035,676,160 bytes` while **Size on disk** is ~`3.9 GB`.

### Write `disk.raw` to the NVMe SSD

Open Balena Etcher, Win32DiskImager, or Rufus (**DD image mode**), select `disk.raw` as the source and your **128 GB NVMe SSD** as the target, and flash.

---

## 5. Restore & flash on Linux

> **Warning:** `dd` and `simg2img` overwrite the entire target block device immediately without confirmation. Check `lsblk` first and replace `/dev/nvmeXn1` with your actual NVMe SSD (e.g., `/dev/nvme1n1` or `/dev/sdX` via USB-NVMe adapter).

### Method 1 — Direct `simg2img` (fastest)

```bash
lsblk -o NAME,SIZE,MODEL,TRAN
gzip -dc android13-nvme-128g-r6-clean.simg.gz | sudo simg2img - /dev/nvmeXn1
sudo sync
```

> **If your distro's `simg2img` rejects `-` (stdin):** Some builds of `android-sdk-libsparse-utils` / `android-tools` require a seekable input file. Decompress the `.simg` first (~3.9 GB) and then write:
> ```bash
> gzip -dk android13-nvme-128g-r6-clean.simg.gz
> sudo simg2img android13-nvme-128g-r6-clean.simg /dev/nvmeXn1
> sudo sync
> ```

### Method 2 — Pure Python (`restore_sparse_image.py`, no `simg2img` needed)

```bash
python3 scripts/restore_sparse_image.py android13-nvme-128g-r6-clean.simg.gz disk.raw
sudo dd if=disk.raw of=/dev/nvmeXn1 bs=4M conv=sparse status=progress oflag=direct
sudo sync
```

---

## 6. SSD capacity compatibility

| SSD size | Behavior |
|---|---|
| **128 GB PM9B1** (`250,069,680` × 512 B sectors) | **Exact match.** Primary and backup GPT align to the end of the disk (`OK (0 warning(s))`). |
| **Larger SSD** (> 128 GB, e.g., 256 / 512 GB) | Boots directly as-is. Before first boot on Linux, you can relocate the backup GPT to the end of the disk with `sudo sgdisk -e /dev/nvmeXn1` (and optionally grow `userdata` `p28` before Android formats it). |
| **Smaller SSD** (< `128,035,676,160` B) | **Will not fit** without manually shrinking `userdata` and rewriting the GPT. |

---

## 7. SPI NOR requirement & first boot

This NVMe image **does not boot by itself** unless the board's SPI NOR chip (`/dev/mtd0`) contains **`cubie-a5e-spinor-r6.img`** (`a9811f14…`, identical bytes to R5).

1. Flash `cubie-a5e-spinor-r6.img` to SPI NOR using the microSD slot-B flasher flow in [`flashing-and-installation.md`](flashing-and-installation.md#step-5-flash-cubie-a5e-spinor-r6img-to-devmtd0).
2. Power off, install the flashed NVMe SSD, **remove the microSD card**, and power on.
3. First boot may take slightly longer while Android formats the zeroed `metadata` and `userdata` partitions.
4. Once booted, **Ethernet ADB** (`<board-ip>:5555`) and **Wi-Fi** (`aic8800_fdrv` via HAL) come up automatically — follow [`verification-and-recovery.md`](verification-and-recovery.md) to verify.

---

## 8. Inspecting, modifying & repacking offline

### Inspect or modify partitions on Linux via loopback

```bash
# Restore to a sparse raw file first
python3 scripts/restore_sparse_image.py android13-nvme-128g-r6-clean.simg.gz disk.raw

# Attach with partition scanning
LOOP=$(sudo losetup -fP --show disk.raw)
lsblk "$LOOP"
sudo gdisk -l "$LOOP"

# Example: verify or replace a single slot-A partition (e.g., vendor_boot_a = p7)
sha256sum "${LOOP}p7"
# sudo dd if=custom-vendor_boot_a.img of="${LOOP}p7" bs=1M conv=fsync

# Always detach when finished
sudo losetup -d "$LOOP"
```

### Repack back into `.simg.gz`

**On Linux** (using `img2simg` from `android-sdk-libsparse-utils` / `android-tools`):

```bash
img2simg disk.raw custom.simg
gzip -6 custom.simg
sha256sum custom.simg.gz
```

**On Windows** (repository helper scripts — update the hardcoded maintainer paths inside them if running standalone):

- [`../../scripts/build_clean_nvme_image.py`](../../scripts/build_clean_nvme_image.py) — assembles a clean NTFS-sparse 128 GB raw image from a source raw + R6 slot-A binaries.
- [`../../scripts/make_sparse_simg.py`](../../scripts/make_sparse_simg.py) — converts an NTFS-sparse raw image into `.simg` without reading holes (uses `clone_sparse_file.query_ranges`).

### Round-trip verification

After creating a custom `.simg.gz`, decode it into a temporary sparse raw file with `restore_sparse_image.py` and confirm the SHA-256 of modified slot-A partitions and `super` match your inputs before distributing or flashing.

---

## 9. Common pitfalls & troubleshooting

| Issue | Cause | Fix |
|---|---|---|
| `restore_sparse_image.py` fills up the disk | Extracting onto FAT32/exFAT or a volume that doesn't support sparse files | Extract onto an **NTFS** volume (Windows) or a sparse-capable filesystem like ext4/XFS/Btrfs (Linux). |
| Copying `disk.raw` balloons to 128 GB | Standard Windows Explorer copy expands sparse holes | Move/keep the `.simg.gz` archive instead; regenerate `disk.raw` locally when flashing. |
| `simg2img: Invalid sparse file` or stdin error | Distro `simg2img` cannot seek on piped stdin (`-`) | Run `gzip -dk android13-nvme-128g-r6-clean.simg.gz` first, or use `restore_sparse_image.py`. |
| Board ignores NVMe SSD and boots stock or fails | SPI NOR does not have `cubie-a5e-spinor-r6.img` flashed, or microSD is still inserted | Remove microSD; flash `cubie-a5e-spinor-r6.img` per [`flashing-and-installation.md`](flashing-and-installation.md). |
| First boot slower than ~19 s | Android initializing and formatting fresh zeroed `metadata`/`userdata` | Wait up to ~1–2 minutes on first boot; watch UART (`COM7`) for progress. |
| `dd` / `simg2img` fails with `No space left on device` | Target SSD is smaller than `128,035,676,160` bytes | Use a ≥ 128 GB SSD (`250,069,680`+ sectors) or shrink `userdata` and rewrite GPT. |
