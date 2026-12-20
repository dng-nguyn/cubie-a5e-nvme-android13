# Radxa Cubie A5E — SD-Free SPI NOR → NVMe Android 13

Complete, self-contained release package for booting **Android 13 from the Samsung PM9B1
NVMe SSD with no microSD card installed** on the Radxa Cubie A5E (Allwinner A527 /
`sun55iw3p1`).

Release date: 2026-12-20
Status: **SD-free boot verified** (1 cold boot + 2 warm reboots, `sys.boot_completed=1`,
no `mmcblk` devices). See "Known quirks / remaining work" below before treating this as a
fully finished product image.

---

## What works (verified on hardware)

- BROM → SPI NOR `boot0` → TOC1 (`u-boot`, `monitor`/BL31, `scp`, `dtb`) → `aw-prod` U-Boot → PM9B1 NVMe → Linux 5.15.119 → `preinit_waitdrive` → Android 13 (slot A).
- microSD physically removed; `/sys/block` contains only `nvme0n1`, `dm-*`, `loop*`, `ram*`, `zram0` (zero `mmcblk*`).
- `ro.boot.boot_devices=soc@3000000/4800000.pcie`, `ro.boot.slot_suffix=_a`, `sys.boot_completed=1`.
- `super` = `/dev/block/nvme0n1p11`, `userdata` = `/dev/block/nvme0n1p28`, `/data` F2FS on `dm-6`, `/metadata` ext4.
- NVMe live, `nvme_core.io_timeout=30` s and `/sys/block/nvme0n1/queue/io_timeout=30000` ms.
- Boot animation done in ~17.7–19.4 s; clean boots showed **no CFS** in the three R5 test boots.
- Boot-only 2 s NVMe timeout workaround remains in place if the PM9B1 first-read PCIe Completion Timeout (CFS) appears.

Verified logs: `release/logs/uart-sd-free-coldboot-r5-20261220.txt` (cold boot),
`release/logs/uart-sd-free-warmreboot-r5-20261220.txt`,
`release/logs/uart-sd-free-warmreboot2-r5-20261220.txt` (warm reboots),
`release/logs/uart-sd-free-coldboot-r4-20261220.txt` (R4 failure for reference).

---

## Release images

All in `release/`:

| Path | Size | SHA-256 |
|---|---:|---|
| `release/spi/cubie-a5e-spinor-r5.img` | 16,777,216 | `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` |
| `release/nvme-slot-a/env_a.img` | 262,144 | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `release/nvme-slot-a/boot_a.img` | 67,108,864 | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `release/nvme-slot-a/vendor_boot_a.img` | 33,554,432 | `e80bc59ec0ade55095fb2955a00f0d6a4c6cb4297af7bdf802ce5e46269b30a4` |
| `release/nvme-slot-a/init_boot_a.img` | 8,388,608 | `5fc54f96cecf7a1a39ff7688bf6b090acbdd39cc58ed99a3ba18c7e9e1ee3562` |
| `release/nvme-slot-a/vbmeta_a.img` | 131,072 | `dc8d4d5b56abdc9a242971ea13ca8b1b6b7cafc127d24c3783a9143de21e2c54` |

`release/SHA256SUMS` lists all release files. `release/README.md` explains installation.

The SPI image is the **R5** build: R4 (SPI0 50 MHz + board-radxa DTB + NVMe lookup + CE 3.0
+ aligned DMA + vbmeta buffer fix) plus `CONFIG_SUNXI_COMP_NONE=y` so U-Boot boots the raw
ARM64 `Image` instead of trying to gunzip it.

**Not included in release/**: the Android `super` (system/vendor/product/vendor_dlkm) and
userdata partitions — they live on the NVMe SSD and must be preserved; the SD flasher images
for the recovery card are described in `docs/BUILD-AND-FLASH-GUIDE.md`.

---

## Folder layout

```
README.md                          this file
docs/
  BUILD-AND-FLASH-GUIDE.md         complete step-by-step build, pack, flash and verify guide
  TODO-AND-QUIRKS.md               remaining work and all current quirks
  HANDOFF-20261220-SD-FREE-BOOT-SUCCESS.md   latest implementer handoff
  REPORT-20261220-NVME-BOOT-FINDINGS.md      full NVMe/CFS/AER findings report
  HANDOFF-*.md, ALL-FINDINGS.md, STATUS-UPDATE.md, PHASE*.md, research/, findings/, codex-audit/
patches/
  README.md                        patch index
  uboot/R5/                        production U-Boot source patch set, config, DTS, binaries, hashes
  uboot/R4/                        previous revision (for history)
  uboot/historical/                earlier U-Boot NVMe patches and README
  android/                         Android option-a-v2 patches, preinit wrapper source, kernel diag patches
scripts/                           build, pack, flash, verify and recovery scripts + a5e_mtd_tool
release/
  spi/                             production 16 MiB SPI NOR image (R5) + manifest/validation
  nvme-slot-a/                     production NVMe slot-A boot/env/vbmeta images
  logs/                            key UART boot logs
```

---

## Quick start

If the board already has Android 13 on the PM9B1 NVMe and you only need to flash the
production SPI NOR image, follow `docs/BUILD-AND-FLASH-GUIDE.md` §5 (microSD flasher flow)
using `release/spi/cubie-a5e-spinor-r5.img` (`a9811f14…`), then remove the microSD and
power-cycle. If you are starting from a fresh NVMe, see §4 for writing the five slot-A
partitions with `scripts/nvme_slot_a_writer.py` (preserve `super`, `metadata`, `media_data`,
`userdata`; never reflash the whole disk).

---

## Known quirks / remaining work

Full detail and priorities are in `docs/TODO-AND-QUIRKS.md`. Summary:

- **CFS workaround still present**: PM9B1 first-read PCIe Completion Timeout can occur; the
  wrapper sets a boot-only 2 s NVMe timeout and restores 30 s / 30000 ms after READY. Root
  cause is unresolved (endpoint Completion Timeout, recovery-time CFS ~93 ms after admin
  Identify, DC2=0). Do not add unconditional CFS-triggered resets.
- **Ethernet ADB is not enabled by default**: eth0 gets `192.168.1.209`, but `up_eth0` fails
  the SELinux domain transition; enable on COM7 with
  `su 0 setprop service.adb.tcp.port 5555; su 0 setprop ctl.restart adbd`.
- **SELinux is Permissive**, build is `userdebug` (`ro.debuggable=1`), `verifiedbootstate=orange`,
  vbmeta is unsigned (`algorithm NONE`) relying on secure bit 0.
- **Wi-Fi (`aic8800_fdrv`) is not auto-loaded**: the SDIO probe runs before the chip is
  powered; `wireless_hwinfo` runs once at early-boot and finds no SDIO ID. Manual enable:
  ```
  su 0 sh -c 'echo 1 > /sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/power_state'
  su 0 sh -c 'echo 1 > /sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/scan_device'
  su 0 insmod /vendor_dlkm/lib/modules/aic8800_fdrv.ko
  ```
  (Verified creates `wlan0`, MAC `20:f7:59:9b:56:48`; antenna is physically removed.)
- **`sunxi_pd_test.ko` still exists** on the SSD `/vendor_dlkm` (excluded from the 59 modules
  the wrapper loads, but not cleaned from the partition).
- **Android boot warnings**: `bpfloader` fails `/system/etc/bpf/fuse_media.o` (`Operation
  not permitted`), `keystore2 earlyBootEnded` error `-68`, missing
  `IDisplayConfig/default`, missing sensor calibration/HDMI DDC/imx219; `/data` logs a benign
  `mount_with_alternatives` skip before mounting F2FS on `dm-6`.
- **Pending validation**: display/TFT, FBE, recovery, USB, thermal, Bluetooth, metadata/
  media_data/userdata provisioning, vbmeta signing.
- **U-Boot `CONFIG_CMD_GPT` is disabled** to fit the 524,288-byte item (1,505 bytes spare);
  GPT read/slot selection/AVB stay compiled.

---

## Provenance / build environment

- Original working tree: `C:\Users\Admin\Desktop\Cubie-A5E-NVMe` (not included in full; selected
  docs/patches/scripts are copied here).
- Build outputs: `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2\` (`r2`…`r5`).
- WSL Debian build tree for R5: `/home/dinhcap/cubie/spi-r5.72th3k/aw-prod`.
- U-Boot source: `aw-u-boot-2018` at `bb3a8452e9af4e49c6acb1a8a3c04220acf85e05`.
- Toolchain: `arm-linux-gnueabi-gcc` 14.2.0-19, binutils 2.44.
- Kernel: stock-ABI 5.15.119 rebuild (see `docs/research/23-stock-kernel-abi.md`); the
  production kernel image is inside `boot_a.img` (`boot_b-msiack.img`).
- Do not treat the diag kernel patches (`pm9b1-v9/10/11`) as production; the production
  `vendor_boot_b`/`boot_b` pair is the `*-waitdrive.img` / `boot_b-msiack.img` above.

---

## Safety constraints (preserve)

- Never overwrite the stock microSD `boot0` (`655a7d27…`, 136 sectors).
- Do not reflash the whole NVMe SSD or touch `super` (p11), `misc` (p12), `metadata` (p21),
  `media_data` (p26), `userdata` (p28).
- Keep `nvme.max_host_mem_size_mb=0`, `regulator-always-on` on `axp2202-cldo1` (+ dcdc4/cldo4/vmid),
  and runtime timeout restoration (30 s / 30000 ms) with readback verification.
- Do not use `pci=nomsi`; do not add unconditional CFS-triggered reset loops.
- Keep `CONFIG_SUNXI_COMP_NONE=y` (or DETECT) in U-Boot for the raw arm64 `Image`.
- Only one owner of COM7 / ADB at a time.
