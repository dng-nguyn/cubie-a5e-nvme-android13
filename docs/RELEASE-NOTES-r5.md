# Cubie A5E — R5 SD-free boot release

Verified SD-free SPI NOR → U-Boot → NVMe Android 13 boot (2026-12-20).

## Assets

- `cubie-a5e-spinor-r5.img` — 16 MiB SPI NOR image
  (SHA-256 `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93`)
  - R5 U-Boot: SPI0 50 MHz, w25q128fw, PM9B1 NVMe Gen2 x1, CE 3.0 SHA-256,
    NVMe legacy lookup, aligned DMA bounce buffer, vbmeta SHA-256 buffer fix,
    `CONFIG_SUNXI_COMP_NONE=y` (raw arm64 Image).
  - TOC1 add_sum `0xf76540c8`, env CRC32 `0xe2a032cd` (loglevel=4 NVMe env).
- `nvme-slot-a/*.img` — five NVMe slot-A boot partitions:
  - `env_a.img` -> p3 (256 KiB) `ed28bffd…`
  - `boot_a.img` -> p5 (64 MiB) `c96ddaae…`
  - `vendor_boot_a.img` -> p7 (32 MiB) `e80bc59e…`
  - `init_boot_a.img` -> p9 (8 MiB) `5fc54f96…`
  - `vbmeta_a.img` -> p13 (128 KiB) `dc8d4d5b…`
- `SHA256SUMS` — checksums for all release assets.

## Verified

With the microSD physically removed:

- cold boot: `BOOTEVENT OFF` 17.70 s, `sys.boot_completed=1`
- warm reboot #1: `BOOTEVENT OFF` 19.39 s
- warm reboot #2: `BOOTEVENT OFF` 17.77 s
- all: pcie boot, slot `_a`, super `nvme0n1p11`, userdata `nvme0n1p28`,
  no `mmcblk*`, NVMe live, `io_timeout=30` / queue `30000` ms, `/data` f2fs.

## Use

See `docs/BUILD-AND-FLASH-GUIDE.md` in the repository. Summary:

1. Flash `cubie-a5e-spinor-r5.img` to `/dev/mtd0` via the microSD slot-B flasher boot
   (`scripts/spi_r5.py --prepare` / `--apply`, full-chip readback required).
   Do not overwrite the stock microSD `boot0` (`655a7d27…`).
2. If the NVMe slot A needs updating, write the five images only with
   `scripts/nvme_slot_a_writer.py --write` (allowlist + backups + readback verify).
   Never touch `super` p11, `misc` p12, `metadata` p21, `media_data` p26, `userdata` p28.
3. Remove microSD, power on, verify with `scripts/verify_sd_free_boot.py`.

## Known limitations (this is a bring-up release, not a fully production-secure image)

- SELinux permissive, userdebug, `verifiedbootstate=orange`, vbmeta unsigned
  (`algorithm NONE`, secure bit 0 discards verification).
- Ethernet ADB not enabled by default (`up_eth0` SELinux domain transition);
  enable on COM7:
  `su 0 setprop service.adb.tcp.port 5555; su 0 setprop ctl.restart adbd`.
- Wi-Fi `aic8800_fdrv` not auto-loaded (SDIO probed before chip power; `wireless_hwinfo`
  runs once at early-boot). Manual:
  `echo 1 > .../sunxi-wlan/rf-ctrl/power_state`, `echo 1 > .../scan_device`,
  `insmod /vendor_dlkm/lib/modules/aic8800_fdrv.ko` (antenna removed).
- CFS (PM9B1 PCIe Completion Timeout) root cause unresolved; boot-only 2 s timeout
  workaround + runtime 30 s / 30000 ms restore in `preinit_waitdrive`.
- `sunxi_pd_test.ko` still present in SSD `vendor_dlkm`.
- Display/TFT, FBE, recovery, USB, thermal, BT validation pending.

Full details: `docs/TODO-AND-QUIRKS.md`, `docs/HANDOFF-20261220-SD-FREE-BOOT-SUCCESS.md`,
`docs/REPORT-20261220-NVME-BOOT-FINDINGS.md`.
