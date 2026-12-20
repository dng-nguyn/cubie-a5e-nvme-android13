# How-To: Verify, Troubleshoot & Recover

Use this guide to confirm an SD-free **SPI NOR → NVMe Android 13** boot is healthy, apply day-to-day R5 workarounds, diagnose boot failures, and recover using the microSD card.

---

## 1. Capture and verify an SD-free cold boot

Start a passive UART capture **before** applying power (115200 8N1 on `COM7`):

```powershell
python scripts\capture_coldboot.py .\uart-coldboot.txt 90
```

Reconnect power with the **microSD card physically removed** and the PM9B1 SSD installed. Verify these milestones appear in the captured log (reference log: [`../../release/logs/uart-sd-free-coldboot-r5-20261220.txt`](../../release/logs/uart-sd-free-coldboot-r5-20261220.txt)):

- `spinor id is: ef 60 18`
- `U-Boot 2018.07-gbb3a845-dirty`
- `pcie link up success` / `PCIe speed of Gen2` / `250069680 sectors x 512 B`
- `sunxi_flash: using NVMe for Android partitions`
- `A5E: vbmeta SHA-256 cafef04f…`
- `Starting kernel ...` (~13–15 s after power-on)
- `[preinit] … READY state=live parts=28 found=[super,metadata,userdata]`
- `[preinit] verified runtime nvme_core.io_timeout=30 s nvme0n1/queue/io_timeout=30000 ms`
- *(R6)* `[preinit] started post-boot helper pid=…` → `post-boot helper: enabling ADB over TCP port 5555` → `post-boot helper: powering AIC8800 and rescanning SDIO` → `post-boot helper: AIC8800 SDIO enumerated; Wi-Fi HAL loads aic8800_fdrv`
- `BOOTEVENT: … OFF` (~17.7–19.4 s; R6 reference log: [`../../release/logs/uart-sd-free-warmreboot-r6f-adbwifi-20261220.txt`](../../release/logs/uart-sd-free-warmreboot-r6f-adbwifi-20261220.txt) reached `OFF` at 18.98 s)

---

## 2. Run live post-boot checks over UART

Once at the `console:/ $` prompt, run this check block:

```sh
getprop sys.boot_completed
getprop ro.boot.slot_suffix
getprop ro.boot.boot_devices
su 0 readlink -f /dev/block/by-name/super
su 0 readlink -f /dev/block/by-name/userdata
ls /sys/block/mmcblk* 2>&1
su 0 cat /sys/class/nvme/nvme0/state
su 0 cat /sys/module/nvme_core/parameters/io_timeout
su 0 cat /sys/block/nvme0n1/queue/io_timeout
getprop init.svc.zygote
getprop init.svc.surfaceflinger
getprop init.svc.bootanim
getprop service.adb.tcp.port
getprop persist.adb.tcp.port
su 0 cat /sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/power_state
ls /sys/bus/sdio/devices
su 0 lsmod | grep aic8800_fdrv
cmd wifi status
grep hproc /proc/mounts || echo no-hproc
mount | grep -E ' / | /metadata | /data | /vendor | /product '
```

Expected **R6** results:

| Check | Expected value |
|---|---|
| `sys.boot_completed` | `1` |
| `ro.boot.slot_suffix` | `_a` |
| `ro.boot.boot_devices` | `soc@3000000/4800000.pcie` |
| `/dev/block/by-name/super` | `/dev/block/nvme0n1p11` |
| `/dev/block/by-name/userdata` | `/dev/block/nvme0n1p28` |
| `ls /sys/block/mmcblk*` | `No such file or directory` (zero `mmcblk*`) |
| `nvme0/state` | `live` |
| `nvme_core/parameters/io_timeout` | `30` (seconds) |
| `nvme0n1/queue/io_timeout` | `30000` (milliseconds) |
| `zygote` / `surfaceflinger` / `bootanim` | `running` / `running` / `stopped` |
| `service.adb.tcp.port` / `persist.adb.tcp.port` | `5555` / `5555` (`adb connect 192.168.1.209:5555` works directly) |
| `power_state` / SDIO devices | `1` / `mmc0:390b:1`, `mmc0:390b:2` |
| `lsmod` / `cmd wifi status` | `aic8800_fdrv` loaded by HAL / `Wifi is enabled` (`wlan0` UP; `NO-CARRIER` if antenna removed) |
| `grep hproc /proc/mounts` | `no-hproc` (helper unmounted and exited) |
| Key mounts | `/` erofs (`dm-5`), `/vendor` erofs (`dm-1`), `/product` erofs (`dm-2`), `/metadata` ext4, `/data` f2fs (`dm-6`) |

---

## 3. Warm reboot verification

Issue a warm reboot and capture UART for ~70 s (reference logs: [`../../release/logs/uart-sd-free-warmreboot-r5-20261220.txt`](../../release/logs/uart-sd-free-warmreboot-r5-20261220.txt), [`../../release/logs/uart-sd-free-warmreboot2-r5-20261220.txt`](../../release/logs/uart-sd-free-warmreboot2-r5-20261220.txt)):

```powershell
python scripts\warm_reboot_capture.py .\uart-warmreboot.txt 70
```

Or run `su 0 sync; su 0 reboot` directly on UART. Re-run the Section 2 live checks after boot completes. Both verified R5 warm reboots reached `BOOTEVENT OFF` at **19.39 s** and **17.77 s**.

If a boot encounters a PM9B1 first-read Completion Timeout (`CSTS.CFS`), verify that:
- `preinit_waitdrive` recovers via the 2 s boot-only timeout and reaches `READY`, **and**
- runtime readbacks still show `io_timeout=30` s and `queue/io_timeout=30000` ms.

---

## 4. Operational notes & workarounds (R5 vs R6)

On **R6**, both **Ethernet ADB** (`5555`) and **Wi-Fi (`aic8800_fdrv`)** come up automatically via `post_boot_helper`. **Do not** manually run `insmod aic8800_fdrv.ko` on R6 — the vendor Wi-Fi HAL loads the module itself and fails with `EEXIST` if it is already loaded.

The manual commands below are only needed on **R5** or **stock microSD slot-A recovery**:

### Enable Ethernet ADB (R5 / stock microSD recovery only)

```sh
su 0 setprop service.adb.tcp.port 5555
su 0 setprop ctl.restart adbd
```

### Enable Wi-Fi (R5 / stock microSD recovery only)

```sh
su 0 sh -c 'echo 1 > /sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/power_state'
su 0 sh -c 'echo 1 > /sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/scan_device'
su 0 insmod /vendor_dlkm/lib/modules/aic8800_fdrv.ko
```

---

## 5. Troubleshooting

| Symptom | Cause | Fix / Action |
|---|---|---|
| U-Boot: `FDT ERROR: fdt_get_all_pin: get property handle pinctrl-0 error` and `unrecognized JEDEC id bytes: 00, 00, 00` | Built with minimal `board-min` DTS omitting `&spi0`, `spi_board0`, pinmux, and `&twi6` | Flash R5 (`release/spi/cubie-a5e-spinor-r5.img`) or rebuild with `patches/uboot/R5/uboot-board.dts` |
| Linux flasher kernel: `spi-nor spi0.0: unrecognized JEDEC id bytes: ff ff ff ff ff ff` | Missing `sunxi,spi-bus-mode=<0x10>` / `sunxi,spi-cs-mode=<0x01>` or `sdmmc@4022000` claiming `PC15`/`PC16` | Use the fixed flasher DTB generated by `scripts/build_spinor_and_nvme_dtbs.sh` (`ae80dad8…`) |
| U-Boot: `nvme 0 block device not found` on automatic `boot_normal` | Missing NVMe case in `blk_get_devnum_by_type()` | Use R5 U-Boot (includes `drivers/block/blk_legacy.c` patch) |
| U-Boot stalls after `vbmeta SHA-256 start` | `CONFIG_SUNXI_CE_21` driver hangs on A527 CE 3.0 hardware | Use R5 config (`CONFIG_SUNXI_CE_30=y`, `CONFIG_SHA256=y`, `CONFIG_SUNXI_HASH_SOFTWARE=n`) |
| U-Boot `bootm`: `Error: Bad gzipped data` / `uncompress error -1` | `CONFIG_SUNXI_COMP_GZ=y` forces gunzip on the raw arm64 `Image` | Use R5 config (`CONFIG_SUNXI_COMP_NONE=y`) |
| PCIe link drops at ~31.9 s (`LnkSta 0x3011 → 0x1011`, `0xffffffff` BAR reads) | `regulator_init_complete_work` turns off unused `axp2202-cldo1` (1.8 V PCIe rail) | Keep `regulator-always-on` on `axp2202-cldo1` (+ `dcdc4`/`cldo4`/`vmid`) in the Linux DTB |
| PM9B1 first-read `CSTS.CFS` / controller reset at ~7–8 s | Unresolved endpoint PCIe Completion Timeout (`UE=0x4000`) | Expected mitigation: `preinit_waitdrive` uses boot-only 2 s timeout, then restores `30` s / `30000` ms. **Do not** add unconditional CFS-triggered reset loops (CFS can stay latched while I/O succeeds). |
| `adb connect <ip>:5555` refused after boot | On R5/stock microSD, `up_eth0` fails SELinux domain transition | Fixed in **R6** (`post_boot_helper`); on R5/stock microSD run `su 0 setprop service.adb.tcp.port 5555; su 0 setprop ctl.restart adbd` |
| `wlan0` missing or `Wifi HAL start failed` (`finit_module return: -1: File exists`) | On R5/stock, AIC8800 unpowered at early SDIO probe. On R6, someone preloaded `aic8800_fdrv.ko` before the HAL | On **R6**, do not `insmod aic8800_fdrv.ko` — only power + scan SDIO and let the HAL load it |
| `InitFatalReboot: signal 6` (`Unable to move mount at '/hproc' to '/system/hproc'`) | Custom helper mounted `/hproc` too early (~2.4 s) in the shared mount namespace | Keep the R6 `sleep(8)` delay before mounting `/hproc`, and unmount `/hproc` before exiting |
| Early log: `mount_with_alternatives(): skipping mount due to invalid magic ... rec[6].fs_type=f2fs` for `/data` | Benign retry before `/data` mounts F2FS on `dm-6` | Ignore unless `/data` fails to mount; verify via `mount \| grep /data` |
| `bpfloader` `fuse_media.o` EPERM, `keystore2` error `-68`, missing `IDisplayConfig/default` | Known bring-up warnings documented in [`../TODO-AND-QUIRKS.md`](../TODO-AND-QUIRKS.md) | Tracked under P1 Android bring-up completion |

---

## 6. Recovery procedures

### Recovering from a bad SPI NOR image or boot failure

Because the `sun55iw3p1` BootROM prioritizes **`SDC0` (microSD)** over **`SPI0` (SPI NOR)**:

1. Power off the board.
2. Insert the intact stock recovery microSD card (`boot0` `655a7d27…`).
3. Power on — the board boots stock microSD slot-A Android (`ro.boot.boot_devices=…sdmmc…`, `super=mmcblk0p11`).
4. Enable Ethernet ADB over UART and follow [`flashing-and-installation.md`](flashing-and-installation.md) Steps 4–5 to reflash SPI NOR.

### Recovering from a stuck U-Boot `=>` prompt

- Type `reset` at the U-Boot prompt to reboot, or power off, reinsert the recovery microSD, and power on.

### Recovering from a wrapper `FATAL:` reboot

- If `preinit_waitdrive` encounters a fatal error (e.g., missing partitions or runtime timeout restore mismatch), it logs `FATAL: <reason>`, syncs, and reboots. On a one-shot microSD slot-B boot, the board automatically returns to stock slot-A recovery.

### Restoring microSD `misc`

- If the recovery microSD `misc` partition (`mmcblk0p12`) needs to be restored to its clean slot-A state, write back the `misc-before-<stamp>.img` backup saved by `select_tool_once.py` (starting state hash `c3d5a574…`) after verifying the target is `/dev/block/mmcblk0p12` (never `nvme0n1p12`).
