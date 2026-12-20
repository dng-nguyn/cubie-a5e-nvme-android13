# How-To: Flash NVMe & SPI NOR (R6)

This guide walks through installing the verified **R6** release images to enable SD-free **SPI NOR → NVMe Android 13** boot (with automatic Ethernet ADB and Wi-Fi HAL/driver) on the Radxa Cubie A5E.

> **Do not skip safety checks.**
> - **Never overwrite** the stock microSD `boot0` (`655a7d27e315d7ba403a0995cd53b0d21c92e6c2d174777ff2d15a53c1e02beb`).
> - On an **existing** Android 13 SSD, **never reflash the entire NVMe SSD** or touch `super` (`p11`), `misc` (`p12`), `metadata` (`p21`), `media_data` (`p26`), or `userdata` (`p28`).
> - **Never use blind `/dev/block/by-name/*` writes.** Both microSD Android and NVMe Android report slot `_a` and grant root.
> - **Only one process/session** may control UART (`COM7`) or ADB at a time.

---

## Prerequisites

- **Board:** Radxa Cubie A5E (`a527-radxa-a5`, Allwinner A527 / `sun55iw3p1`, 4 GiB DRAM).
- **NVMe SSD:** Samsung PM9B1 128 GB (`SAMSUNG MZ9L4128HCHQ-00BH1`, PCI `144d:a80b`, fw `HPS4NHBV`, `250,069,680` × 512 B sectors).
- **Recovery microSD card:** Intact stock slot-A Android with untouched `boot0` (`655a7d27…`). For SPI flashing (Steps 4–5), slot B must contain the SPI flasher pair (`boot_b-spinor-tool.img` `81534b1b…` + `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` `807b6b28…`).
- **Host access:**
  - UART console at 115200 8N1 (e.g., `COM7`, root via `su 0`).
  - Ethernet ADB (example board IP: `192.168.1.209:5555`).
  - Python 3 (with `pyserial`) and Android `adb`.

---

## Step 1: Verify release checksums

Before touching hardware, verify the boot-chain images against [`../../release/SHA256SUMS`](../../release/SHA256SUMS) (and GitHub Release `r6` assets against [`../../release/full/SHA256SUMS-r6.txt`](../../release/full/SHA256SUMS-r6.txt)).

| Path | Size (bytes) | SHA-256 |
|---|---:|---|
| `release/spi/cubie-a5e-spinor-r6.img` *(same bytes as R5)* | 16,777,216 | `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` |
| `release/nvme-slot-a/env_a.img` | 262,144 | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `release/nvme-slot-a/boot_a.img` | 67,108,864 | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `release/nvme-slot-a/vendor_boot_a.img` *(R6)* | 33,554,432 | `5299df576a4d07e4e5fb8558bf71946252b56e25efc879ad7f2ca965ba7255be` |
| `release/nvme-slot-a/init_boot_a.img` *(R6)* | 8,388,608 | `fb7f099f4bd365e510e33b9f3c7c057e195708542421f832c5072874324681ec` |
| `release/nvme-slot-a/vbmeta_a.img` *(R6)* | 131,072 | `ffb7d8863800022e33fd05825396a5c5e4bffc3419ab4542e09c12cca2e9aec4` |

On Windows PowerShell:

```powershell
Get-Content .\release\SHA256SUMS | ForEach-Object {
  if ($_ -match '^([0-9a-f]{64})\s+(.+)$') {
    $expected = $Matches[1]; $file = Join-Path .\release $Matches[2].Trim()
    $actual = (Get-FileHash -Algorithm SHA256 -Path $file).Hash.ToLower()
    "{0}  {1}" -f ($(if ($actual -eq $expected) {'OK'} else {'FAIL'}), $Matches[2].Trim())
  }
}
```

On Linux / WSL:

```bash
(cd release && sha256sum -c SHA256SUMS)
```

---

## Step 2: Enable Ethernet ADB over UART (only on stock microSD / R5)

On **R6 NVMe Android**, Ethernet ADB comes up automatically (`service.adb.tcp.port=5555`, `persist.adb.tcp.port=5555`). When booted from **stock microSD slot A** (or R5), enable it from the UART console (`console:/ $`):

```sh
su 0 setprop service.adb.tcp.port 5555
su 0 setprop ctl.restart adbd
```

Check `eth0` IP if needed (`ip -4 addr show eth0`), then connect from your host:

```powershell
adb connect 192.168.1.209:5555
$env:CUBIE_ADB_TARGET = '192.168.1.209:5555'
```

---

## Step 3: Prepare the NVMe SSD (choose Option A or Option B)

### Option A — Fresh 128 GB SSD (Clean Full NVMe Image — R6)

> **Warning: whole-disk overwrite.** Writing the full image erases the entire target NVMe SSD. `misc`, `metadata`, `media_data`, and `userdata` are fresh all-zero (Android formats `metadata` and `userdata` on first boot).

1. Download from **[GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6)**:
   - `android13-nvme-128g-r6-clean.simg.gz` (`2,055,633,560` B, SHA-256 `a2acb255464d48f99c1e93f7b05d127d73742abfcb7a38b8a6ad047a57b681d7`)
   - `restore_sparse_image.py` (`4,276` B, SHA-256 `e56ef4285064f1afecdb2c0547e7718d2927e0d48eca31eac724c3e43b4102d3`)
2. Composition (validated `validate_android_gpt.py --min-userdata 1G` → `OK (0 warning(s))`):
   - **Slot A (R6):** `env_a`, `boot_a`, `vendor_boot_a`, `init_boot_a`, `vbmeta_a` (hashes above)
   - **Kept stock:** `super` (`c937ace6…`), `dtbo_a` (`6d4ab22f…`), `vbmeta_system_a` (`f9201cae…`), `vbmeta_vendor_a` (`b98201b8…`), 28-partition GPT
   - **Fresh all-zero:** `misc`, `metadata`, `media_data`, `userdata`, all slot-B partitions, `bootloader_a/b`, `env_b`, `frp`, `empty`, `treadahead`, `private`, `Reserve0`
3. Restore/write to the SSD:
   - **Windows** (creates a `128,035,676,160` B NTFS sparse file, ~3.9 GB allocated):
     ```powershell
     python scripts\restore_sparse_image.py android13-nvme-128g-r6-clean.simg.gz disk.raw
     ```
     Write `disk.raw` whole-disk to the NVMe SSD using Etcher, Win32DiskImager, or `dd`.
   - **Linux** (direct whole-disk write):
     ```bash
     gzip -dc android13-nvme-128g-r6-clean.simg.gz | simg2img - /dev/nvme0n1
     ```
4. For full sparse-image details (NTFS sparse requirements, `simg2img` stdin fallback, SSD capacity/resizing, loopback inspection, repacking, and troubleshooting), see [`clean-nvme-image.md`](clean-nvme-image.md).
5. Proceed to Step 4 to flash `cubie-a5e-spinor-r6.img` to SPI NOR.

### Option B — Existing Android 13 SSD (5 slot-A partitions)

If your PM9B1 SSD already has Android 13 `super`/`userdata`, update only the 5 slot-A partitions with [`../../scripts/nvme_slot_a_writer.py`](../../scripts/nvme_slot_a_writer.py), which enforces a strict allowlist, refuses `mmcblk*`/`super`/`misc`/`metadata`/`media_data`/`userdata`, backs up every target partition, zero-pads partial files, writes with `dd conv=fsync`, and verifies readback SHA-256.

> **Portability note:** `DEFAULT_IMAGES`, `DEFAULT_BACKUP_DIR`, and `ADB` in `scripts/nvme_slot_a_writer.py` point to the original maintainer workspace. Pass explicit paths from this repository (and update `ADB` if `adb.exe` is elsewhere):

```powershell
$env:CUBIE_ADB_TARGET = '192.168.1.209:5555'

# 1) Read-only preflight check (zero writes)
python scripts\nvme_slot_a_writer.py --preflight-only `
  --backup-dir .\nvme-slot-a-backups `
  --env-a .\release\nvme-slot-a\env_a.img `
  --boot-a .\release\nvme-slot-a\boot_a.img `
  --vendor-boot-a .\release\nvme-slot-a\vendor_boot_a.img `
  --init-boot-a .\release\nvme-slot-a\init_boot_a.img `
  --vbmeta-a .\release\nvme-slot-a\vbmeta_a.img

# 2) Backup, write, and verify readback
python scripts\nvme_slot_a_writer.py --write `
  --backup-dir .\nvme-slot-a-backups `
  --env-a .\release\nvme-slot-a\env_a.img `
  --boot-a .\release\nvme-slot-a\boot_a.img `
  --vendor-boot-a .\release\nvme-slot-a\vendor_boot_a.img `
  --init-boot-a .\release\nvme-slot-a\init_boot_a.img `
  --vbmeta-a .\release\nvme-slot-a\vbmeta_a.img
```

Wait for `WRITE_AND_VERIFY PASS (5 partitions)`. If upgrading from **R5 → R6** on an already-working SD-free board, SPI NOR bytes are unchanged (`a9811f14…`) — skip directly to Step 6!

---

## Step 4: Boot into the microSD slot-B SPI flasher environment

Skip Steps 4–5 if your SPI NOR already contains R5/R6 (`a9811f14…`).

To access `/dev/mtd0` (`w25q128fw`, JEDEC `ef6018`), boot the slot-B SPI flasher kernel on the recovery microSD (`boot_b-spinor-tool.img` `81534b1b…` + `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` `807b6b28…`). That environment runs Android from NVMe while exposing SPI NOR at `/dev/mtd0`.

If the flasher pair is not already written to microSD slot B, build it via [`building-from-source.md`](building-from-source.md#4-production-kernel-and-spi-flasher-images) and install it using `scripts/run_sd_bootstrap_boot.py`.

1. Power off, insert the recovery microSD card, power on, and wait for stock slot-A Android (`sys.boot_completed=1`).
2. Enable Ethernet ADB on UART (Step 2).
3. Switch `misc` one-shot to slot B (only one 512-byte sector is modified after saving a full 16 MiB `misc` backup):

   ```powershell
   $env:CUBIE_ADB_TARGET = '192.168.1.209:5555'
   python scripts\select_tool_once.py --select-and-reboot
   ```

   > **Note:** `scripts/select_tool_once.py` imports `run_sd_bootstrap_boot` from the original maintainer path (`C:\Users\Admin\Desktop\Cubie-A5E-NVMe\scripts`) and checks that all 9 microSD slot-B partitions match the flasher set and that `misc` matches `c3d5a574…`. Update the path constants in the script if running outside the original workspace.

4. Once the flasher Android finishes booting (`ro.boot.boot_devices=soc@3000000/4800000.pcie`), enable Ethernet ADB on UART again (Step 2) and reconnect `adb connect 192.168.1.209:5555`.

---

## Step 5: Flash `cubie-a5e-spinor-r6.img` to `/dev/mtd0`

Never flash SPI NOR blindly with `dd`. Always verify MTD geometry, back up the existing chip, run `--dry-run`, write with [`../../scripts/a5e_mtd_tool`](../../scripts/a5e_mtd_tool) (`9b2ae59f…`), and confirm an independent full 16 MiB readback SHA-256 on `/dev/mtd0ro`.

### Option A — General `a5e_mtd_tool` flow (recommended for any starting SPI state)

Use this option when flashing a factory-erased chip (`0xFF`), a stock image, or any prior revision other than R4.

1. Confirm the target is the flasher boot and stage `a5e_mtd_tool` + R6 image:

   ```powershell
   $target = '192.168.1.209:5555'
   $remote = '/data/local/tmp/cubie-spi-r6'
   adb -s $target shell "su 0 getprop ro.product.device; su 0 getprop ro.boot.boot_devices; su 0 cat /sys/class/mtd/mtd0/name"
   adb -s $target shell "mkdir -p $remote"
   adb -s $target push .\scripts\a5e_mtd_tool "$remote/a5e_mtd_tool"
   adb -s $target push .\release\spi\cubie-a5e-spinor-r6.img "$remote/flash.img"
   adb -s $target shell "chmod 700 $remote/a5e_mtd_tool"
   adb -s $target shell "su 0 sha256sum $remote/a5e_mtd_tool $remote/flash.img"
   ```

   Confirm remote hashes match:
   - `a5e_mtd_tool`: `9b2ae59f1c137d0e43ec4833cc5273a7fa2886770eee0ce1919268c6d3cc4161`
   - `flash.img`: `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93`

2. Check MTD geometry and back up the existing chip contents:

   ```powershell
   adb -s $target shell "su 0 $remote/a5e_mtd_tool info /dev/mtd0"
   # Must report: MTD_NORFLASH, size: 16777216 (0x1000000), erasesize: 4096 (0x1000)

   adb -s $target shell "su 0 $remote/a5e_mtd_tool read /dev/mtd0 $remote/spi-backup.bin"
   adb -s $target pull "$remote/spi-backup.bin" .\spi-backup-before-r6.bin
   adb -s $target shell "su 0 sha256sum /dev/mtd0ro $remote/spi-backup.bin"
   # Confirm both hashes match (and match the pulled host file).
   ```

3. Dry-run, flash, verify full readback, and clean up staging:

   ```powershell
   # Dry run (zero writes)
   adb -s $target shell "su 0 $remote/a5e_mtd_tool flash /dev/mtd0 $remote/flash.img --dry-run"

   # Live flash
   adb -s $target shell "su 0 $remote/a5e_mtd_tool flash /dev/mtd0 $remote/flash.img"

   # Mandatory independent full 16 MiB readback verification
   adb -s $target shell "su 0 sha256sum /dev/mtd0ro"
   # Must equal: a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93

   # Remove temporary staging files
   adb -s $target shell "rm -rf $remote && sync"
   ```

### Option B — Automated R4 → R5/R6 delta script (maintainer workspace only)

[`../../scripts/spi_r5.py`](../../scripts/spi_r5.py) automates the R4 → `a9811f14…` upgrade specifically (requires existing SPI chip = R4 `533eee13…`, expects `unchanged=4094 written=2 verified=4096`).

```powershell
$env:CUBIE_ADB_TARGET = '192.168.1.209:5555'
python scripts\spi_r5.py --prepare    # full R4 readback + push + dry-run
python scripts\spi_r5.py --apply      # flash + full readback + cleanup
```

---

## Step 6: Power down, remove microSD, and verify

On the UART console:

```sh
su 0 sync
su 0 reboot -p
```

Remove power, physically remove the microSD card, and follow [`verification-and-recovery.md`](verification-and-recovery.md) to verify your SD-free boot (ADB and Wi-Fi come up automatically on R6).
