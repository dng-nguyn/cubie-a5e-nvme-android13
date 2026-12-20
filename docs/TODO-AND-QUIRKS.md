# TODO & Current Quirks — Cubie A5E SD-Free Android 13 (2026-12-20)

Status: SD-free boot is **verified working** (1 cold + 2 warm boots on [R5](releases/r5.md), microSD removed).
See [`guides/verification-and-recovery.md`](guides/verification-and-recovery.md) for day-to-day workarounds and troubleshooting.
The list below is everything still open, in priority order, plus every known quirk/leftover
in the current image.

---

## 1. Current quirks (observed live on R5)

### Boot / NVMe
- [ ] **CFS hardware quirk remains** (not seen in the 3 R5 SD-free boots, but not eliminated).
  PM9B1 can report a PCIe **Completion Timeout** on first read: endpoint AER `UE=0x4000`,
  First Error Pointer 14, RP `RST=0x24`, source `01:00.0`; Device Control 2 = `0` at both ends.
  The wrapper sets a boot-only 2 s NVMe I/O timeout before module load; the kernel resets the
  controller (~8 s to partitions) and the wrapper restores and readback-verifies
  `nvme_core.io_timeout=30` and `/sys/block/nvme0n1/queue/io_timeout=30000` before Android
  init. **Do not add unconditional CFS-triggered reset loops** — CFS can appear during
  recovery and stay latched while I/O succeeds.
- [ ] **CFS root cause unresolved**: exact timed-out request is unknown (header log empty).
  Known: recovery-time CFS appears within ~93 ms of admin Identify submission after reset
  (`reset-pre-id` csts=1 → Identify #14 precsts=1 → Set Features #15 precsts=3); `CAP=0x1ee`;
  RP `RST=0x24→0x2c`, EP `CE=0x8000` (header log overflow).
- [ ] **HMB stays off** (`nvme.max_host_mem_size_mb=0`); HMB interaction with reset is
  unproven (HMB-allocated runs showed `PCI_STATUS=0x1010` target abort in 5/11 vs 0/32
  HMB-off; earlier 5 s timeout failure was HMB-allocated).
- [ ] **ASPM/APST disabled via cmdline**: `pcie_aspm=off`, `nvme_core.default_ps_max_latency_us=0`.
  Kept intentionally for bring-up; revisit only with a matched experiment.
- [ ] **U-Boot `CONFIG_CMD_GPT` is disabled** to fit the 524,288 B TOC1 item (1,505 B spare).
  GPT read, slot selection and AVB logic are still compiled; re-enable only if the image
  shrinks or budget allows.
- [ ] **Boot time** ~13–15 s U-Boot to `Starting kernel` (BROM/DRAM training ~8 s, 2 s
  `bootdelay`, 64 MiB `boot_a` read + vbmeta SHA-256) and ~17.7–19.4 s Android boot animation
  done. Optional tuning: reduce/remove `bootdelay` in the NOR env, avoid reading unnecessary
  bytes, measure cold-boot variance.
- [ ] **Kernel module CRC compatibility is partial**: `boot_a.img` is the stock-ABI
  5.15.119 rebuild (`module_layout` CRC `0x0222dd63` exact, `vmlinux.symvers` `8a972542…`),
  but against stock modules only 59/72 ramdisk and 123/154 vendor_dlkm modules pass all
  imported-symbol CRC checks (see [`research/deep-dives/23-stock-kernel-abi.md`](research/deep-dives/23-stock-kernel-abi.md) §4). Failing sets
  include USB HCD, clock (`ccu-sun55iw3*`), PMIC/pinctrl, `edp2`, camera sensors, HDMI/audio,
  and `aic8800_fdrv` (missing `aicbsp_*` symbols — manual `insmod` still matched
  `aic8800d80` and created `wlan0`). Rebuild the failing modules from public source with the
  stock config + clang-r450784d if those features are needed; keep the 59-module load list
  consistent with the wrapper.
- [ ] **Recovery dependency on microSD**: the recovery card is intact and still needed for
  reflashing SPI / recovery; boot order prefers microSD over SPI NOR, so leave the card out
  for normal SD-free operation.

### Android / policy
- [ ] **SELinux is Permissive** (`androidboot.selinux=permissive` in vendor_boot cmdline);
  build is **userdebug** (`ro.debuggable=1`, `ro.build.type=userdebug`);
  `verifiedbootstate=orange`; `vbmeta_a` is **unsigned** (`algorithm NONE`, secure bit 0
  discards verification). This is a bring-up image, not a production-secure build.
- [ ] **Ethernet ADB is not enabled by default**: `up_eth0` / `up_eth1` fail the SELinux
  domain transition (`File /system/bin ... has incorrect label or no domain transition from
  u:r:init:s0`), so `service.adb.tcp.port` is unset. eth0 still gets `192.168.1.209/24`.
  Workaround over COM7:
  `su 0 setprop service.adb.tcp.port 5555; su 0 setprop ctl.restart adbd`.
  Proper fix: fix the SELinux label/domain transition or add a small init service that sets
  ADB TCP port (or use USB/ADB properly).
- [ ] **Wi-Fi (`aic8800_fdrv`) is not auto-loaded.** Root cause:
  1. at boot the AIC8800 chip is unpowered (`sunxi-wlan/rf-ctrl/power_state=0`);
  2. SDIO host `4021000.sdmmc` probes at ~1.5 s, gets `cmd 52` / `cmd 5` errors, then powers
     the slot off; `/sys/bus/sdio/devices` stays empty;
  3. `sunxi-rfkill` logs `get gpio chip_en failed` at ~3.6 s;
  4. `wireless_hwinfo` (`wl_info` service, `on early-boot` ~7.1 s) runs once, loads
     `aic8800_bsp` + `aic8800_btlpm` from `/vendor/etc/hwinfo.xml` preload, scans
     `/sys/bus/sdio/devices` for known IDs (`0xc8a10182` etc.), finds none, exits 0;
  5. nothing retries later, so `aic8800_fdrv` (which creates `wlan0`) is never loaded.
  Manual enable verified (creates `wlan0`, MAC `20:f7:59:9b:56:48`, matched `aic8800d80`):
  ```sh
  su 0 sh -c 'echo 1 > /sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/power_state'
  su 0 sh -c 'echo 1 > /sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/scan_device'
  su 0 insmod /vendor_dlkm/lib/modules/aic8800_fdrv.ko
  ```
  Note: Wi-Fi **antenna is physically removed** on this board. Same early SDIO failure occurs
  on stock slot-A boot, so not NVMe-specific.
  TODO: add a late-start init service (power_state → scan_device → wait for SDIO ID →
  insmod `aic8800_fdrv.ko` → `ip link set wlan0 up`) and/or fix the `sunxi-rfkill` `chip_en`
  GPIO/DT power sequencing so the SDIO card is present when `wireless_hwinfo` runs.
- [ ] **`/vendor_dlkm/lib/modules/sunxi_pd_test.ko` still present** on the SSD. The wrapper
  loads 59 modules excluding it, but the file is still in the partition; remove it from
  `vendor_dlkm` (and rebuild AVB/vbmeta) during cleanup.
- [ ] **`bpfloader` failure**: `LibBpfLoader: non-optional program failed to load`,
  `bpfloader: Failed to load object: /system/etc/bpf/fuse_media.o, ret: Operation not
  permitted` (plus BPF `Invalid name_offset` spam). Investigate kernel BPF permissions /
  SELinux policy / missing BTF or config.
- [ ] **Keystore/display service warnings**: `vold: keystore2 Keystore earlyBootEnded
  returned service specific error: -68`; `Could not find
  aidl/android.system.keystore2.IKeystoreService/default`; missing
  `vendor.display.config@1.0::IDisplayConfig/default`. Some appear to be lazy HAL /
  software KeyMint bring-up leftovers — verify keystore, FBE and display work end to end.
- [ ] **Benign but noisy `/data` mount line**: `init: [libfs_mgr]mount_with_alternatives():
  skipping mount due to invalid magic, mountpoint=/data blk_dev=/dev/block/nvme0n1p28
  rec[6].fs_type=f2fs` — `/data` then mounts F2FS on `/dev/block/dm-6` and boots fine.
  Investigate only if it hides a real mount retry issue.
- [ ] **Sensor / peripheral log noise**: missing calibration for `gsensor`, `mag`, `hall`,
  `ctp` (`get ..._para failed`), HDMI DDC pinctrl error, G2D mbus clock error, missing
  `imx219` (camera), `get gpio chip_en failed` etc. Validate which are expected for the
  board vs need DT/calibration fixes.

---

## 2. TODO — prioritized

### P0 — keep the verified SD-free path safe
- [ ] Preserve working artifacts and hashes (this release folder + `release/SHA256SUMS`).
- [ ] Do more **cold boots** (physical power cycles) and **warm reboots** on R5; at least
  one more cold boot to reach 2/2 cold + 2/2 warm. Capture COM7 for each.
- [ ] Actively try to catch a **CFS-path** boot with R5 (several power cycles) and confirm
  the wrapper still recovers and restores 30 s / 30000 ms.
- [ ] Keep microSD `boot0` untouched (`655a7d27…`); keep SD slot-A recovery intact; never
  reflash whole NVMe or touch `super`/`misc`/`metadata`/`media_data`/`userdata`.

### P1 — Android bring-up completion
- [ ] Remove `sunxi_pd_test.ko` from SSD `vendor_dlkm`; verify module list and AVB.
- [ ] Validate **display/TFT** panel, **FBE** (file-based encryption), **recovery**,
  **USB**, **thermal**, **Bluetooth**, audio and camera as applicable.
- [ ] Provision/verify `metadata`, `media_data`, `userdata`; run factory/reset tests.
- [ ] Fix **Ethernet ADB by default** (SELinux `up_eth0` domain transition or init service).
- [ ] Make **Wi-Fi auto-load** work (power + rescan + `aic8800_fdrv`), or document it as
  manual-only while the antenna is removed.
- [ ] Investigate `bpfloader` `fuse_media.o` EPERM and BPF name_offset messages.
- [ ] Investigate `keystore2` `-68` / missing `IDisplayConfig` service; verify keymint,
  gatekeeper and FBE behavior.
- [ ] Move from `userdebug` + SELinux permissive + unsigned vbmeta to a proper policy:
  enforce SELinux, sign vbmeta (or document why secure bit 0 is acceptable for this board),
  decide `user` vs `userdebug`.

### P2 — CFS root-cause investigation (not blocking boot)
- [ ] Instrument the interval between recovery admin Identify #14 and Set Features #15
  (~93 ms) to identify what transaction times out during recovery.
- [ ] Test controller-only reset before initial namespace scan; PCIe link retrain with
  matched delay control; targeted SQ DMA placement / controller outbound admin reads.
- [ ] AER handler instrumentation before acknowledgement; matched HMB experiments
  (0/16/32/64 MiB) tracking recovery separately from performance.
- [ ] Physical measurement of PL11, PH11/PERST#, and reference clock across
  BootROM/U-Boot/kernel.
- [ ] Consider 1 s early timeout only after repeated CFS-path validation; runtime must stay
  30 s / 30000 ms.

### P3 — polish / optional
- [ ] Re-enable `CONFIG_CMD_GPT` in U-Boot if image size allows.
- [ ] Reduce boot time (bootdelay, read sizes) and document measured variance.
- [ ] Document/automate the build environment in a reproducible script (WSL paths,
  toolchain checksums, kernel source commits, mkbootimg/avbtool versions).
- [ ] Clean up git history / docs as bring-up items close.

---

## 3. Live state at release (2026-12-20 ~18:10, later ADB/Wi-Fi test)

- microSD physically removed; board running Android 13 from NVMe, SD-free.
- SPI NOR: R5 `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93`.
- `sys.boot_completed=1`; pcie boot; slot `_a`; super `nvme0n1p11`; userdata `nvme0n1p28`;
  no `mmcblk*`; NVMe `live`; `io_timeout=30` / queue `30000` ms; `/data` f2fs on `dm-6`.
- ADB over TCP was enabled manually during testing (`adb -s 192.168.1.209:5555 shell` works
  while `service.adb.tcp.port=5555` is set).
- Wi-Fi was manually enabled during testing (`power_state=1`, `scan_device=1`,
  `insmod aic8800_fdrv.ko` → `wlan0` exists, DOWN; MAC `20:f7:59:9b:56:48`). On next boot
  this returns to the default not-loaded state.
- Android command line (production): `loglevel=4 root=/dev/nvme0n1 init=/init ...
  androidboot.verifiedbootstate=orange pcie_aspm=off nvme_core.default_ps_max_latency_us=0
  nvme.max_host_mem_size_mb=0 selinux=1 androidboot.selinux=permissive ... buildvariant=userdebug`.
