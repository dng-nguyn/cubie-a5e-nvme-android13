# TODO & Current Quirks — Cubie A5E SD-Free Android 13 (2026-12-20)

Status: SD-free boot is **verified working** on **[R6](releases/r6.md)** (microSD removed;
auto Ethernet ADB + auto Wi-Fi HAL/driver + clean full 128 GB NVMe image published on
[GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6)).
See [`guides/verification-and-recovery.md`](guides/verification-and-recovery.md) for verification checks and troubleshooting.
The list below is everything still open, in priority order, plus every resolved/known quirk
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
  discards verification). **Matches the original stock Radxa image** (`vendor_boot_a` stock
  cmdline: `selinux=1 androidboot.selinux=permissive ... userdebug`). Moving to enforcing
  requires a full sepolicy rebuild (unlabeled `/vendor_dlkm`, HAL/init rules, helper domain,
  malformed `init.net.rc` `up_eth0`), not a single cmdline flag.
- [x] **Ethernet ADB is enabled automatically — FIXED in R6.** `preinit_waitdrive` forks a
  short-lived `post_boot_helper` that waits 8 s (past Android init's early mount pass),
  mounts `/hproc`, connects to `/hproc/1/root/dev/socket/property_service` using the legacy
  128-byte protocol, sets `persist.adb.tcp.port=5555` and `service.adb.tcp.port=5555`,
  restarts `adbd` (and restarts again after `/apex/com.android.adbd/bin/adbd` appears),
  unmounts `/hproc`, and exits. Verified in `uart-sd-free-warmreboot-r6f-adbwifi-20261220.txt`
  (`b640264b…`): `adb connect 192.168.1.209:5555` works directly with no manual commands.
- [x] **Wi-Fi (`aic8800_fdrv`) auto-load — FIXED in R6.** The same `post_boot_helper` waits
  for `/hproc/1/root/vendor_dlkm/lib/modules/aic8800_fdrv.ko`, writes `1` to
  `sunxi-wlan/rf-ctrl/power_state`, waits 0.5 s, writes `1` to `.../scan_device`, and waits
  for SDIO enumeration (`mmc0:390b:1` and `mmc0:390b:2`). **Do NOT `insmod aic8800_fdrv.ko`
  in the helper** — Android's `android.hardware.wifi@1.0-service-lazy` (vendor Wi-Fi HAL)
  loads the module itself; preloading causes `finit_module return: -1: File exists` →
  `Wifi HAL start failed` → Wi-Fi disabled. Verified in `r6f`: `aic8800_fdrv` loaded,
  `wlan0` `UP` (`NO-CARRIER`, randomized MAC; antenna is physically removed),
  `cmd wifi status` → `Wifi is enabled`, `ClientModeManager` on `wlan0`.
- [ ] **`/vendor_dlkm/lib/modules/sunxi_pd_test.ko` still present** inside `super` /
  `vendor_dlkm`. This is Allwinner's power-domain **test** driver; it is excluded from the
  wrapper's 59-module load list and is never loaded. Optional removal requires rebuilding
  `vendor_dlkm`/`super` and updating the hashtree in `vbmeta_a`.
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
- [x] Fix **Ethernet ADB by default** — done in **R6** via `preinit_waitdrive` `post_boot_helper`.
- [x] Make **Wi-Fi auto-load** work — done in **R6** (power + SDIO scan; Wi-Fi HAL loads `aic8800_fdrv.ko`; antenna removed).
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

## 3. Clean full NVMe image (R6)

A clean 128 GB NVMe disk image is published on [GitHub Release `r6`](https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6)
(metadata/validation in [`../release/full/`](../release/full/README.md)):

- `android13-nvme-128g-r6-clean.simg.gz` — `2,055,633,560` B, SHA-256 `a2acb255464d48f99c1e93f7b05d127d73742abfcb7a38b8a6ad047a57b681d7`
- Logical raw (`android13-nvme-128g-r6-clean.raw`): `128,035,676,160` B (NTFS sparse, ~3.9 GB allocated), SHA-256 `fae85e8aa5a81c3e573abd9ff48a1737c8e1738d20d164222a6cb0f894517d5f`
- Composition: R6 slot A (`env_a`, `boot_a`, `vendor_boot_a`, `init_boot_a`, `vbmeta_a`) + stock `super`, `dtbo_a`, `vbmeta_system_a`, `vbmeta_vendor_a`, GPT + fresh all-zero `misc`, `metadata`, `media_data`, `userdata`, slot B, and bootloader partitions.
- Validation: `validate_android_gpt.py --min-userdata 1G` → `OK (0 warning(s))`; restore round-trip verified on slot-A and `super` hashes.
- Restore: `python scripts/restore_sparse_image.py android13-nvme-128g-r6-clean.simg.gz disk.raw` (Windows) or `gzip -dc android13-nvme-128g-r6-clean.simg.gz | simg2img - /dev/nvme0n1` (Linux).

---

## 4. Live state at release (2026-12-20, R6)

- microSD physically removed; board running Android 13 from NVMe, SD-free, on **R6**:
  - SPI NOR: `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` (same bytes as R5)
  - `vendor_boot_a`: `5299df576a4d07e4e5fb8558bf71946252b56e25efc879ad7f2ca965ba7255be`
  - `init_boot_a`: `fb7f099f4bd365e510e33b9f3c7c057e195708542421f832c5072874324681ec`
  - `vbmeta_a`: `ffb7d8863800022e33fd05825396a5c5e4bffc3419ab4542e09c12cca2e9aec4`
  - `env_a`: `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1`, `boot_a`: `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673`
- `sys.boot_completed=1`; pcie boot; slot `_a`; super `nvme0n1p11`; userdata `nvme0n1p28`;
  no `mmcblk*`; NVMe `live`; `io_timeout=30` / queue `30000` ms; `/data` f2fs on `dm-6`.
- **ADB over TCP auto-enabled:** `service.adb.tcp.port=5555`, `persist.adb.tcp.port=5555`;
  `adb connect 192.168.1.209:5555` works directly.
- **Wi-Fi auto-enabled by HAL:** `power_state=1`, `mmc0:390b:1/2` enumerated, `aic8800_fdrv`
  loaded by HAL, `wlan0` UP (`NO-CARRIER`, randomized MAC; antenna removed),
  `cmd wifi status` → `Wifi is enabled`.
- Helper exited cleanly; no `/hproc` in `/proc/mounts`; no CFS / `controller is down` in `r6f`.
- Android command line (production): `loglevel=4 root=/dev/nvme0n1 init=/init ...
  androidboot.verifiedbootstate=orange pcie_aspm=off nvme_core.default_ps_max_latency_us=0
  nvme.max_host_mem_size_mb=0 selinux=1 androidboot.selinux=permissive ... buildvariant=userdebug`.
