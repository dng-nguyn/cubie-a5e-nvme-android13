# Handoff for the Documenting Agent — R6 fixes + clean full NVMe image

Date: 2026-12-20 evening
Author: implementer session
Audience: documenting agent (to streamline/update repository documentation and release pages).
The repository was made public at https://github.com/dng-nguyn/cubie-a5e-nvme-android13.
I did **not** modify any existing documentation files or the `D:\Cubie-A5E-NVMe-Release-20261220`
working tree after that instruction; this handoff and the staged artifacts are the inputs for
the documentation update.

---

## 1. Summary of what happened after R5

R5 (SPI NOR image `a9811f14…`, slot-A set `ed28bffd… / c96ddaae… / e80bc59e… / 5fc54f96… / dc8d4d5b…`)
was verified SD-free (1 cold + 2 warm boots). After that:

1. **R6 wrapper fix** (`preinit_waitdrive.c`): automatic Ethernet ADB and Wi-Fi driver/HAL.
2. **Clean full NVMe image built** (`android13-nvme-128g-r6-clean.raw` / `.simg` / `.simg.gz`)
   with the final R6 slot-A set, stock `super`, and fresh zeroed `misc`/`metadata`/
   `media_data`/`userdata`/slot-B.
3. Board is currently running the R6 set **SD-free** (microSD removed), with ADB TCP auto-enabled
   and Wi-Fi HAL loaded/enabled.
4. GitHub release `r6` published with SPI + slot-A R6 images + compressed full NVMe image
   + restore script + checksums (see §5).

---

## 2. R6 wrapper changes (ADB + Wi-Fi)

Production source/binary:
- `C:\Users\Admin\Desktop\Cubie-A5E-NVMe\patches\android\option-a-v2\stockabi-nvme-diag\preinit_waitdrive.c`
  SHA-256 `1d60620a318d7e85f6f40bf7e6c444d5e3180172ab1a7cb5891fe9447380d71a`
- `preinit_waitdrive.aarch64` `cd43ba4a1e3896b77889073b6be44396167f9c7b8b7bd682bc173346453085c0`
- R5 originals preserved as `preinit_waitdrive-r5.c` / `preinit_waitdrive-r5.aarch64`;
  R5 images preserved as `init_boot_b-waitdrive-r5.img`,
  `vendor_boot_b-gen2-cldo1on-waitdrive-r5.img`, `vbmeta_a-nvme-ll4-bd2-r5.img`.

### Final helper design (what the wrapper does now)

After NVMe READY, timeout restore, and unmounting `/wait-sys`, the wrapper `fork()`s a
short-lived root helper (`post_boot_helper`) and then execs Android init as before.

Helper steps:
1. `setsid()`, `sleep(8)` — let Android first-stage init finish its early mount-relocation pass.
2. `mkdir("/hproc"); mount("proc", "/hproc", "proc", ...)` in the shared namespace, then
   use `/hproc/1/root/...` to reach Android's live root. This is required because Android init
   does `SwitchRoot()` after our fork; the helper's own root is the old initramfs root with only
   `first_stage_ramdisk`. Unmount `/hproc` before exit.
3. Wait for `/hproc/1/root/dev/socket/property_service`, then send the legacy Android
   property-service messages (`cmd=1` + `name[32]` + `value[92]`, 128 bytes, no reply) to set:
   - `persist.adb.tcp.port=5555`
   - `service.adb.tcp.port=5555`
   - `ctl.restart=adbd`
   then wait for `/hproc/1/root/apex/com.android.adbd/bin/adbd` and send `ctl.restart=adbd`
   again after ~1 s.
4. Wi-Fi: wait for `/hproc/1/root/vendor_dlkm/lib/modules/aic8800_fdrv.ko` (exists), then write
   `1` to `/hproc/1/root/sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/power_state`, wait 0.5 s,
   write `1` to `.../scan_device`, wait for an entry under
   `/hproc/1/root/sys/bus/sdio/devices`. **Do not `insmod` `aic8800_fdrv.ko`**: Android's
   `android.hardware.wifi@1.0-service-lazy` (vendor Wi-Fi HAL) loads
   `/vendor/lib/modules/aic8800_fdrv.ko` itself and fails if the module is already loaded
   (`finit_module return: -1: File exists` -> `Wifi HAL start failed` -> Wi-Fi disabled).
5. Unmount `/hproc`, `_exit(0)`.

### Failure modes found and avoided (important for docs)

- A `/hproc` procfs mount visible in the shared mount namespace at ~2.4 s makes Android init
  abort: `Unable to move mount at '/hproc' to '/system/hproc'` -> `InitFatalReboot: signal 6`
  -> reboot to U-Boot fastboot. Fixed by delaying the mount by 8 s (after init's early mount pass)
  and unmounting it before exit.
- `unshare(CLONE_NEWNS)` in the helper avoided the init crash but hid Android's later mounts
  (`/dev`, `/system`, `/vendor_dlkm`) from `/proc/1/root` path resolution, causing `ENOENT`
  on the property socket. Not used in the final helper.
- `chroot("/proc/1/root")` before Android's later `SwitchRoot` left the helper rooted at a
  detached empty directory. Not used in the final helper.
- Pre-loading `aic8800_fdrv.ko` in the helper makes the vendor Wi-Fi HAL fail with EEXIST;
  leave the module load to the HAL (power + SDIO scan only).

### R6 image hashes (rebuilt with `scripts/build_bootstrap_waitdrive.sh`)

| File | SHA-256 |
|---|---|
| `init_boot_b-waitdrive.img` | `fb7f099f4bd365e510e33b9f3c7c057e195708542421f832c5072874324681ec` |
| `vendor_boot_b-gen2-cldo1on-waitdrive.img` | `5299df576a4d07e4e5fb8558bf71946252b56e25efc879ad7f2ca965ba7255be` |
| `vbmeta_a-nvme-ll4-bd2.img` (regenerated via `build_vbmeta_a_nvme.ps1`) | `ffb7d8863800022e33fd05825396a5c5e4bffc3419ab4542e09c12cca2e9aec4` |
| `env_a-nvme-ll4-bd2.img` (unchanged) | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `boot_b-msiack.img` / `boot_a.img` (unchanged) | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| SPI image (unchanged) | `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` |

Staged artifact folder: `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2\r6\`
(R6 images, wrapper source/binary, `SHA256SUMS`, boot log).

### Verification log (R6 final, `r6f`)

`C:\Users\Admin\Desktop\Cubie-A5E-NVMe\logs\uart-sd-free-warmreboot-r6f-adbwifi-20261220.txt`
(also copied to `r6\uart-sd-free-warmreboot-r6f-adbwifi-20261220.txt`, SHA-256
`b640264bfd2fe336bef639abd5090438341eecbfadda1cd6bfdb67afc73c99fc`).

Key lines:
```
[2.126590] [preinit] started post-boot helper pid=125
[10.141759] post-boot helper: enabling ADB over TCP port 5555
[11.151630] post-boot helper: powering AIC8800 and rescanning SDIO
[11.873595] post-boot helper: AIC8800 SDIO enumerated; Wi-Fi HAL loads aic8800_fdrv
[18.979816] BOOTEVENT: OFF
```

Live checks after boot (no manual steps):
- `sys.boot_completed=1`, `ro.boot.boot_devices=soc@3000000/4800000.pcie`, `slot_suffix=_a`,
  `super=/dev/block/nvme0n1p11`, `userdata=/dev/block/nvme0n1p28`, no `mmcblk*`, NVMe `live`,
  `io_timeout=30` / queue `30000`.
- `service.adb.tcp.port=5555`, `persist.adb.tcp.port=5555`; `adb connect 192.168.1.209:5555`
  works directly.
- `/sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/power_state=1`;
  `/sys/bus/sdio/devices/mmc0:390b:1` and `mmc0:390b:2`;
  `lsmod` shows `aic8800_fdrv` loaded; `wlan0` is `UP` (`NO-CARRIER,...DORMANT`, android randomized
  MAC `c6:91:7b:87:9a:c5`); `cmd wifi status` -> `Wifi is enabled`; ClientModeManager on `wlan0`.
- No `/hproc` in `/proc/mounts`; helper exited. No CFS/`controller is down` in this boot.
- Wi-Fi antenna is physically removed; no network connection.

Note: `persist.adb.tcp.port=5555` is now stored in `/data/property` on the board, so ADB TCP
will stay enabled even if the helper fails on a future boot; the helper also sets
`service.adb.tcp.port` and restarts adbd each boot.

---

## 3. Clean full NVMe image

Built from the existing old full raw image
`D:\Cubie-A5E-NVMe\images\android13-nvme-128g-stockabi-legacy-phy-pm9b1-v2c-rev1.raw`
(128,035,676,160 B; old v2c-rev1 diag build; had old `env_a`/`boot_a`/`vendor_boot_a`/
`init_boot_a`/`vbmeta_a`, non-zero `misc` and `media_data`).

New outputs under `D:\Cubie-A5E-NVMe\images\`:

| File | Size (bytes) | SHA-256 |
|---|---:|---|
| `android13-nvme-128g-r6-clean.raw` (NTFS sparse, 128 GB logical, ~3.9 GB allocated) | 128,035,676,160 | `fae85e8aa5a81c3e573abd9ff48a1737c8e1738d20d164222a6cb0f894517d5f` |
| `android13-nvme-128g-r6-clean.simg` (Android sparse image) | 3,871,892,396 | `c92d2881dbd0d797ca2045f3f61a60d26fadc2e117943c96466ef99ebcc64e98` |
| `android13-nvme-128g-r6-clean.simg.gz` (gzip -6) | 2,055,633,560 | `a2acb255464d48f99c1e93f7b05d127d73742abfcb7a38b8a6ad047a57b681d7` |

Composition (GPT: 28 partitions, primary+backup unchanged from old raw):

| Partition | Content | SHA-256 |
|---|---|---|
| `env_a` p3 | R6 env_a image | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `boot_a` p5 | R6 production kernel | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `vendor_boot_a` p7 | R6 wrapper + Gen2/CLDO1on DTB | `5299df576a4d07e4e5fb8558bf71946252b56e25efc879ad7f2ca965ba7255be` |
| `init_boot_a` p9 | R6 wrapper `/init` | `fb7f099f4bd365e510e33b9f3c7c057e195708542421f832c5072874324681ec` |
| `vbmeta_a` p13 | R6 unsigned AVB (NONE) | `ffb7d8863800022e33fd05825396a5c5e4bffc3419ab4542e09c12cca2e9aec4` |
| `super` p11 | Stock Android 13 super (unchanged) | `c937ace63fc48a9626c024960c38455d97ae03f1fc33c50fd0ca064ea07475d8` |
| `dtbo_a` p24 | Stock | `6d4ab22f96f2a12eabc0650a781847601b1193082098b263d1d16cd906e78721` |
| `vbmeta_system_a` p15 | Stock | `f9201cae4296c7ffd9521efc9c21aa92e9d872978115c7577b11611164281d7f` |
| `vbmeta_vendor_a` p17 | Stock | `b98201b85fe1faea0defcf928ee9a449b020256891b363dbaab509496cb9c81c` |
| `misc` p12, `metadata` p21, `media_data` p26, `userdata` p28 | **fresh all-zero** (holes) | — |
| slot B (`boot_b`, `vendor_boot_b`, `init_boot_b`, `dtbo_b`, `vbmeta_b`, `vbmeta_system_b`, `vbmeta_vendor_b`), `bootloader_a/b`, `env_b`, `frp`, `empty`, `treadahead`, `private`, `Reserve0` | **fresh all-zero** (holes) | — |

Validation:
- `scripts/validate_android_gpt.py ... --min-userdata 1G` → `OK (0 warning(s))`
  (`r6\clean-gpt-validation.txt`, `.json`).
- Partition hashes re-read from the new raw (table above), zero checks passed.
- Android sparse conversion produced 76 chunks (RAW split 64 MiB, DONT_CARE for holes),
  945,286 raw blocks ≈ 3.87 GB data; `restore_sparse_image.py` round-trip decoded the
  real `.simg.gz` to a sparse raw and all slot-A + `super` hashes matched; test raw deleted.
- Build scripts (in `r6\`): `build_clean_nvme_image.py`, `make_sparse_simg.py`,
  `restore_sparse_image.py`.
- `super` still contains `vendor_dlkm/lib/modules/sunxi_pd_test.ko` (not loaded by wrapper;
  `sunxi_pd_test.ko` is Allwinner's power-domain **test** driver, excluded from the 59-module
  load list; removing the file requires vendor_dlkm/super rebuild + hashtree update in
  `vbmeta_a` — left as optional cleanup).
- SELinux is permissive because the stock Radxa image is permissive (pulled stock
  `vendor_boot_a` cmdline: `selinux=1 androidboot.selinux=permissive firmware_class.path=... userdebug`);
  our R6 cmdline keeps that and adds devkmsg/pcie_aspm/nvme/HMB parameters.

Restore / flash instructions:
- Windows: `python restore_sparse_image.py android13-nvme-128g-r6-clean.simg.gz disk.raw`
  (creates an NTFS sparse raw of 128,035,676,160 B, ~3.9 GB allocated); write `disk.raw` to the
  NVMe SSD whole-disk with Etcher/Win32DiskImager/dd.
- Linux: `gzip -dc android13-nvme-128g-r6-clean.simg.gz | simg2img - /dev/nvme0n1`.
- Then flash `cubie-a5e-spinor-r6.img` to SPI NOR through the microSD flasher flow
  (`select_tool_once.py` + `spi_r5.py --prepare/--apply`; note the release script still expects
  R4 as previous chip content — adapt hashes/prev or use current chip state; safer to document
  the generic `a5e_mtd_tool flash /dev/mtd0 <image>` with full readback).
- Whole-disk write erases the SSD; userdata/misc/metadata/media_data are fresh zero in this
  image (Android formats metadata/userdata on first boot).

---

## 4. Working tree / script changes not yet mirrored into the `D:\` repo

- `C:\Users\Admin\Desktop\Cubie-A5E-NVMe\scripts\run_sd_bootstrap_boot.py` line 40 changed
  `init_boot_b` to `("init_boot_b-waitdrive-r5.img", "5fc54f96...")` so `select_tool_once.py`
  local hash checks match the SD card's existing slot-B image. The `D:\` repo copy and docs
  were not changed.
- Project files updated in place: `preinit_waitdrive.c/.aarch64`,
  `init_boot_b-waitdrive.img`, `vendor_boot_b-gen2-cldo1on-waitdrive.img`,
  `images\spinor-candidate-ll4-bd2\vbmeta_a-nvme-ll4-bd2.img`, and R5 backups added
  (`*-r5.img`, `preinit_waitdrive-r5.*`).
- `r6\` staging contains copies + `SHA256SUMS` + validation + scripts.

---

## 5. Publication

Repository (public): https://github.com/dng-nguyn/cubie-a5e-nvme-android13

New release **r6**: https://github.com/dng-nguyn/cubie-a5e-nvme-android13/releases/tag/r6
assets:
- `cubie-a5e-spinor-r6.img` (`a9811f14…`)
- `env_a.img` (`ed28bffd…`)
- `boot_a.img` (`c96ddaae…`)
- `vendor_boot_a.img` (`5299df57…`)
- `init_boot_a.img` (`fb7f099f…`)
- `vbmeta_a.img` (`ffb7d886…`)
- `android13-nvme-128g-r6-clean.simg.gz` (`a2acb255…`, 2,055,633,560 B)
- `restore_sparse_image.py` (`e56ef428…`)
- `SHA256SUMS-r6.txt`

Existing `r5` release remains (SPI R5 + old slot-A images).

---

## 6. What the documenting agent should update in the repo

Repository working tree: `D:\Cubie-A5E-NVMe-Release-20261220` (docs untouched by me since the
"don't touch docs" instruction; repo HEAD before these changes is `70ba968` on `master`).

1. `README.md`:
   - Update status to R6: automatic Ethernet ADB, automatic Wi-Fi HAL/driver, clean full NVMe
     image available in GitHub release r6.
   - Update hash table: `boot_a`/`env_a` same; `vendor_boot_a` `5299df57…`, `init_boot_a`
     `fb7f099f…`, `vbmeta_a` `ffb7d886…`; add clean image asset hash.
   - Quirks section: remove/mark fixed "Ethernet ADB not enabled by default" and "Wi-Fi
     aic8800_fdrv not auto-loaded"; explain the helper behavior and that Wi-Fi HAL loads the
     module (don't preload); keep SELinux-permissive note (matches stock), CFS, `sunxi_pd_test.ko`,
     BPF/keystore warnings, pending validation; add clean full image usage pointer.
2. `docs/TODO-AND-QUIRKS.md`:
   - Mark ADB Ethernet and Wi-Fi auto-load as FIXED (R6), include verification details/hashes.
   - Update "Live state at release": R6 images, ADB `5555` + persist, Wi-Fi enabled/`wlan0` UP
     (NO-CARRIER, randomized MAC, antenna removed), `power_state=1`, helper exits, no `/hproc`.
   - Add explanation of `sunxi_pd_test.ko` (Allwinner power-domain test driver, not loaded,
     excluded from 59-module list; optional cleanup requires `vendor_dlkm`/`super` rebuild +
     vbmeta hashtree).
   - SELinux: state stock image is permissive too (`vendor_boot_a` stock cmdline); enforcing
     requires sepolicy rebuild (unlabeled `/vendor_dlkm`, HAL/init rules, helper domain,
     malformed `init.net.rc` `up_eth0`), not a one-line change.
   - Clean full image section: path, composition, validation, restore/flash instructions.
3. `docs/BUILD-AND-FLASH-GUIDE.md`:
   - §5/§7: describe the R6 helper behavior and constraints (8 s delayed procfs mount, magic
     `/hproc/1/root`, property socket protocol, power+scan SDIO, do NOT insmod fdrv—HAL loads it,
     unmount `/hproc`); note what fails (visible `/hproc` -> init abort, `unshare` -> hidden
     mounts, preload fdrv -> HAL EEXIST).
   - Update hashes table (R6 values) and add clean full-image section (restore tool, Linux
     `simg2img` command, whole-disk warning, SPI flash step).
4. `patches/`:
   - Replace `patches/android/stockabi-nvme-diag/preinit_waitdrive.c` and `.aarch64` with R6 files
     (hashes above), update `hashes.txt` mention.
   - Add R6 `preinit` description in `patches/README.md`; note `waitdrive-restore-queue-timeout.patch`
     still applied; diagnostic kernel patches unchanged.
   - `patches/android/sd-bootstrap/slot-b-rev1/hashes.txt`: add R6 image hashes (project file
     may not include them yet).
   - Add clean-image scripts under `scripts/`: `build_clean_nvme_image.py`,
     `make_sparse_simg.py`, `restore_sparse_image.py`; update `scripts/README.md`.
   - Mirror `run_sd_bootstrap_boot.py` `init_boot_b` -> r5 backup change if desired (or point
     to new R6 image with updated hash if SD card is updated).
5. `release/`:
   - Replace `release/nvme-slot-a/vendor_boot_a.img`, `init_boot_a.img`, `vbmeta_a.img` with R6
     files; `env_a.img`/`boot_a.img` unchanged; rename SPI asset/readme as appropriate
     (`cubie-a5e-spinor-r6.img` bytes = old `cubie-a5e-spinor-r5.img`).
   - Add `release/full/` or reference to GitHub release assets (can't add 2 GB file to git):
     `android13-nvme-128g-r6-clean.simg.gz`, `restore_sparse_image.py`, checksums, manifest.
   - Update `release/SHA256SUMS`, `release/README.md`, `release/logs/` (add R6 `r6f` log),
     `docs/RELEASE-NOTES-r5.md` -> add `RELEASE-NOTES-r6.md` (draft in
     `outputs\a5e-spi-r2\r6\publish\RELEASE-NOTES-r6.md`).
   - Copy R6 staging files from `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2\r6\`
     (`SHA256SUMS`, images, wrapper source/binary, log, validation, build scripts).
6. Commit/push to the public repo (docs agent). Do not rewrite the existing `r5` release; `r6`
   release is created separately with the assets above.

---

## 7. Board / environment state at handoff

- Board running Android 13 SD-free from NVMe on R6 (`vendor_boot_a` `5299df57…`, `init_boot_a`
  `fb7f099f…`, `vbmeta_a` `ffb7d886…`), microSD physically removed.
- ADB over TCP auto: `adb -s 192.168.1.209:5555 shell` works; `service.adb.tcp.port=5555`,
  `persist.adb.tcp.port=5555`.
- Wi-Fi enabled by HAL (antenna removed): `aic8800_fdrv` loaded, `wlan0` UP/NO-CARRIER,
  `cmd wifi status` -> `Wifi is enabled`.
- Runtime NVMe timeouts 30 s / 30000 ms; no CFS in the R6 verification boot.
- SPI NOR still R5 image `a9811f14…` (unchanged).
- `D:\Cubie-A5E-NVMe-Release-20261220` git working tree was not modified by this session after
  the docs freeze; release `r6` assets are on GitHub.
