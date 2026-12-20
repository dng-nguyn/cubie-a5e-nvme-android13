# How-To: Flash NVMe Slot A & SPI NOR (R5)

This guide walks through installing the verified **R5** release images to enable SD-free **SPI NOR → NVMe Android 13** boot on the Radxa Cubie A5E.

> **Do not skip safety checks.**
> - **Never overwrite** the stock microSD `boot0` (`655a7d27e315d7ba403a0995cd53b0d21c92e6c2d174777ff2d15a53c1e02beb`).
> - **Never reflash the entire NVMe SSD** or touch `super` (`p11`), `misc` (`p12`), `metadata` (`p21`), `media_data` (`p26`), or `userdata` (`p28`).
> - **Never use blind `/dev/block/by-name/*` writes.** Both microSD Android and NVMe Android report slot `_a` and grant root.
> - **Only one process/session** may control UART (`COM7`) or ADB at a time.

---

## Prerequisites

- **Board:** Radxa Cubie A5E (`a527-radxa-a5`, Allwinner A527 / `sun55iw3p1`, 4 GiB DRAM).
- **NVMe SSD:** Samsung PM9B1 128 GB (`SAMSUNG MZ9L4128HCHQ-00BH1`, PCI `144d:a80b`, fw `HPS4NHBV`, `250,069,680` × 512 B sectors) with existing Android 13 `super`/`userdata`.
- **Recovery microSD card:** Intact stock slot-A Android with untouched `boot0` (`655a7d27…`). For SPI flashing (Steps 4–5), slot B must contain the SPI flasher pair (`boot_b-spinor-tool.img` `81534b1b…` + `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` `807b6b28…`).
- **Host access:**
  - UART console at 115200 8N1 (e.g., `COM7`, root via `su 0`).
  - Ethernet ADB (example board IP: `192.168.1.209:5555`).
  - Python 3 (with `pyserial`) and Android `adb`.

---

## Step 1: Verify release checksums

Before touching hardware, verify all release images against [`../../release/SHA256SUMS`](../../release/SHA256SUMS).

| Path | Size (bytes) | SHA-256 |
|---|---:|---|
| `release/spi/cubie-a5e-spinor-r5.img` | 16,777,216 | `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` |
| `release/nvme-slot-a/env_a.img` | 262,144 | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `release/nvme-slot-a/boot_a.img` | 67,108,864 | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `release/nvme-slot-a/vendor_boot_a.img` | 33,554,432 | `e80bc59ec0ade55095fb2955a00f0d6a4c6cb4297af7bdf802ce5e46269b30a4` |
| `release/nvme-slot-a/init_boot_a.img` | 8,388,608 | `5fc54f96cecf7a1a39ff7688bf6b090acbdd39cc58ed99a3ba18c7e9e1ee3562` |
| `release/nvme-slot-a/vbmeta_a.img` | 131,072 | `dc8d4d5b56abdc9a242971ea13ca8b1b6b7cafc127d24c3783a9143de21e2c54` |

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

## Step 2: Enable Ethernet ADB over UART

Ethernet ADB is **not** enabled automatically at boot (`up_eth0` fails the SELinux domain transition). After booting stock microSD slot A (or NVMe Android), enable it from the UART console (`console:/ $`):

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

## Step 3: Write the 5 NVMe slot-A partitions (only if needed)

If your PM9B1 SSD already has the R5 slot-A images installed and verified, **skip to Step 4**.

Use [`../../scripts/nvme_slot_a_writer.py`](../../scripts/nvme_slot_a_writer.py), which:

- enforces a strict 5-partition allowlist (`env_a` `p3`, `boot_a` `p5`, `vendor_boot_a` `p7`, `init_boot_a` `p9`, `vbmeta_a` `p13`);
- refuses `mmcblk*`, `super`, `misc`, `metadata`, `media_data`, `userdata`, and any other partition;
- checks board identity (`a527-radxa-a5`), NVMe model (`SAMSUNG` / `PM9B1`), exact disk size (`250,069,680` × 512 B sectors), per-partition `PARTNAME`/size, and local file hashes;
- backs up every target partition before writing any partition;
- zero-pads partial images, writes with `dd conv=fsync`, and performs readback SHA-256 verification.

> **Portability note:** `DEFAULT_IMAGES`, `DEFAULT_BACKUP_DIR`, and `ADB` in `scripts/nvme_slot_a_writer.py` point to the original maintainer workspace. Pass explicit image and backup paths from this repository (and update the `ADB` path if `adb.exe` is elsewhere):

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

Wait for `WRITE_AND_VERIFY PASS (5 partitions)`.

---

## Step 4: Boot into the microSD slot-B SPI flasher environment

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

## Step 5: Flash `cubie-a5e-spinor-r5.img` to `/dev/mtd0`

Never flash SPI NOR blindly with `dd`. Always verify MTD geometry, back up the existing chip, run `--dry-run`, write with [`../../scripts/a5e_mtd_tool`](../../scripts/a5e_mtd_tool) (`9b2ae59f…`), and confirm an independent full 16 MiB readback SHA-256 on `/dev/mtd0ro`.

### Option A — General `a5e_mtd_tool` flow (recommended for any starting SPI state)

Use this option when flashing a factory-erased chip (`0xFF`), a stock image, or any prior revision other than R4.

1. Confirm the target is the flasher boot and stage `a5e_mtd_tool` + R5 image:

   ```powershell
   $target = '192.168.1.209:5555'
   $remote = '/data/local/tmp/cubie-spi-r5'
   adb -s $target shell "su 0 getprop ro.product.device; su 0 getprop ro.boot.boot_devices; su 0 cat /sys/class/mtd/mtd0/name"
   adb -s $target shell "mkdir -p $remote"
   adb -s $target push .\scripts\a5e_mtd_tool "$remote/a5e_mtd_tool"
   adb -s $target push .\release\spi\cubie-a5e-spinor-r5.img "$remote/flash.img"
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
   adb -s $target pull "$remote/spi-backup.bin" .\spi-backup-before-r5.bin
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

### Option B — Automated R4 → R5 delta script (maintainer workspace only)

[`../../scripts/spi_r5.py`](../../scripts/spi_r5.py) automates the R4 → R5 upgrade specifically. It requires the existing SPI chip to match **R4** (`533eee13fd568ffef44cfe819584ca7b7123c53be7af3c017c73ba1338d669d1`), uses the paths from `scripts/spi_check.py`, and expects `unchanged=4094 written=2 verified=4096` (the 2 × 4 KiB blocks covering the TOC1 checksum and the single changed U-Boot instruction):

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

Remove power, physically remove the microSD card, and follow [`verification-and-recovery.md`](verification-and-recovery.md) to capture and verify your first SD-free cold boot.
