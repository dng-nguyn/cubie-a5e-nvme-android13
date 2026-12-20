# Findings Log

## 2026-12-18 — Session start

### Scope / constraints
- User requests starting implementation with findings logged to files.
- User wants the **no-microSD** implementation (Option A), and asks whether that is possible.
- Target board at `192.168.1.209` is busy; all interaction on that board must be **read-only probe only**.

### Initial host reconnaissance
- Host Windows, working root `C:\Users\Admin\Desktop\Cubie-A5E-NVMe` created for this project.
- Available host tools: `adb`, `fastboot`, `git`, `python`, `curl`, `ssh`, WSL (Debian, currently stopped).
- Missing on host PATH: `repo`, `docker`, `nvme-cli`, `sunxi-fel`, `xfel`, `picocom`.
- Unrelated ADB device present at `192.168.1.8:5555` = Samsung SM-A520F (`lineage_a5y17lte`). Do not touch.
- `192.168.1.209` did not respond to ICMP at first probe and was not in ARP cache; network/ADB reachability still to be confirmed (read-only).
- Local artifacts observed:
  - `C:\Users\Admin\Downloads\cubie_a5e_spi_nor_raw_050624.img` (16 MiB) — likely community SPI NOR reference image. Treat as read-only reference.
  - `C:\Users\Admin\Desktop\Rock3A-Android11-r12-spi_nvme-20240808-update\Rock3A-Android11-r12-spi_nvme-20240808-update.img` (~1.8 GB) — comparable Rockchip RK3568 SPI+NVMe Android image; reference only.

### Feasibility position
- SD-free path is Option A and is technically plausible because Radxa OS already proves A527 SPI NOR -> U-Boot 2018.07 -> NVMe.
- The hard part is not the PCIe/NVMe driver port itself; it is:
  1. OP-TEE persistent secure storage (Keymaster/Gatekeeper/FBE keys) without SD/eMMC.
  2. AVB / rollback / `sunxi_avb` secure-storage behavior under `STORAGE_NOR`.
  3. Allwinner GPT/partition parsing compatibility and exact LBA offset semantics.
  4. Fitting the custom Android `boot_package_nor.fex` inside 16 MiB SPI NOR layout.
  5. PCIe handoff from U-Boot to Linux (known Allwinner `pcie-sunxi-rc` speed-change timeout class of bug).
- No SD card is required in the final architecture; it is only the recommended recovery medium during bring-up.

### Delegated investigations launched
- Earlier subagent runs on the default provider failed at the billing check (dev.meta.ai billing). They still left partial clones/logs under `research\src\` and `logs\`, which are being reused.
- Relaunched on explicit `opencode/deepseek-v4.1-flash-free` model:
  - `ses_d7799e3e3ffeciZ8kf6btvnhSz` — OP-TEE secure storage / Keymaster / FBE without SD/eMMC (`research\03-optee-storage.md`).
  - `ses_d7799e3e0ffeH6GlPTlIHe6dWK` — U-Boot source audit + patch drafts (`research\02-uboot-source-audit.md`).
  - `ses_d7799e3d4ffeeG3L19CtQb0bua` — Android init/storage audit + patch drafts (`research\05-android-init-storage.md`).
  - `ses_d7799e3d1ffeUHMn5vrRtHFJJi` — Local SPI/Rock3A image analysis + SD-free alternatives (`research\04-local-images-and-alternatives.md`).
  - `ses_d7799e3ceffeqNVp7JO368GR0f` — Read-only reachability/live probe (`research\01-live-probe.md`).

### Board reachability (initial)
- `192.168.1.209` did not answer ICMP, TCP 5555 timed out, and `adb connect 192.168.1.209:5555` timed out. No ARP entry at probe.
- Host is `192.168.1.16/24` on Ethernet; Tailscale is up (`100.86.143.11`) with no obvious Cubie node online. Do not wake/power-cycle while tasks run.

### Source trees already acquired (from partial subagent run)
- `research\src\aw-u-boot-2018` @ `bb3a845` (Allwinner Android 13 U-Boot)
- `research\src\radxa-u-boot` @ `4c7078c` (branch `cubie-aiot-v1.4.6`)
- `research\src\radxa-pkg-u-boot-aw2501` @ `8c9fcff`
- `research\src\orangepi-u-boot` @ `cf5885b` (`Support nvme ssd boot`)
- `research\src\aw-device-config-a527` @ `7f845e6` (`add radxa a5e`)
- `research\src\radxa-allwinner-device` @ `acf01fa` (`device-a527-v1.5.0`)
- `research\src\aw-saturn`, `aw-common`, `aw-system-core`, `aosp-system-core`, `aosp-avb`, manifests.

Early code observation: `aw-u-boot-2018` already contains generic `drivers/nvme/` and a `sunxi_flash_ufs.c` backend, while `radxa-u-boot` has the A527 `pcie_sunxi_rc.c` / `pcie-sunxi-plat.c` / `sunxi-inno-combophy.c` drivers. Detailed audit delegated.

### 2026-12-18 — Local image analysis complete (no board contact)
- Corrected Cubie 16 MiB SPI layout (`research/04-local-images-and-alternatives.md`,
  `logs/image-cubie-spi-analysis.txt`):
  - boot0 0x0..0xF000; TOC1 `sunxi-package` 0x10000, 0x40-byte header, 4 items, `valid_len=0xE8000` -> ends 0xF8000.
  - u-boot 0x10800/0x7C000; monitor (BL31 only, TF-A 2.5) 0x8C800/0x143B9; scp 0xA0C00/0x2C004; dtb 0xCD000/0x283E6.
  - GPT at 0xFC000 (logical offset 2016 blocks = 0xFC000 from `CONFIG_SPINOR_LOGICAL_OFFSET`), 5 entries; boot/rootfs/UDISK bounds are stale and exceed 16 MiB.
  - env 0x120000..0x140000 (CRC32 valid); boot.img v2 0x140000..0xDB3BE6 (12.45 MiB); high-entropy 2.30 MiB blob 0xDB4000..0x1000000 (unidentified).
  - No OP-TEE OS in the image (only BL31 opteed SPD strings); `boot_package_nor.cfg` omits `optee`. DT `boot_devices` string is truncated and lacks the PCIe path.
- Rock3A update image is an SSFW/RKFW/RKAF container, not a raw GPT; NVMe GPT comes from `parameter.txt` (boot/security/misc/.../super/userdata). U-Boot 2017.09 + FIT with ATF/OP-TEE/U-Boot; boots NVMe via DTBO `androidboot.boot_devices=...pcie`.
- Local tools: `sunxi-tools` supports A523 and `fel-spiflash` (SPI write via FEL), but `sunxi-fel` is a Linux ELF (needs WSL/USB passthrough); PhoenixCard is SD-only; no xfel.
- Recommendation: Option A (patched vendor U-Boot SPI->NVMe) as primary; eMMC bootstrap as the lower-risk no-SD fallback **if** eMMC is populated and OP-TEE RPMB is in use. See `research/04-local-images-and-alternatives.md` for the decision gate.

Update this file after each probe or subagent report.

## 2026-12-18 — Android init/storage audit report

- `research/05-android-init-storage.md` completed; patch drafts under `patches/android/` for
  Option A (SPI-NOR/no SD) and Option B (SD bootstrap / NVMe data).
- Key code fact: AOSP init only creates global `/dev/block/by-name/*` links for devices listed
  in `androidboot.boot_devices`; the repo config has no such key.  For NVMe behind the A527 RC
  the required value is `soc@3000000/4800000.pcie` (platform-device path, not the PCI address).
- `aw-saturn/for_Reserve0/fstab.sun55iw3p1` has ext4 `/data` with no FBE/inlinecrypt despite
  `BOARD_HAS_FILE_ENCRYPT := true`; `aw-saturn/common/storage/fstab.template` (not selected)
  has F2FS+FBE+inlinecrypt.  Live firmware reportedly differs (OP-TEE/FBE/AVB/pcie vold), so
  patches must be rebased on live dumps.
- `init.secondmodules.rc` loads PCIe/combophy modules on second-stage `init`, too late for
  first-stage mount in Option A.  Kernel config patch builds `AW_PCIE_RC`, `AW_INNO_COMBOPHY`,
  `PHY_SUNXI_PLAT`, `BLK_DEV_NVME` in.
- Patch files were `git apply --check`-validated against the local clones; no board interaction.

## 2026-12-18 — OP-TEE storage report complete

- `research/03-optee-storage.md` written; excerpts under `logs/optee-*.txt`.
- A527 `optee_sun55iw3p1.bin` (both device-config copies) contains REE FS (`tee_ree_fs.c`, `fs_dirfile.c`, `dirf.db`) and **no RPMB FS** (`tee_rpmb_fs.c`/`rpmb_fs*` absent; string `rpmb fs support not enable`).
- Allwinner Android sepolicy labels the TEE store as `/data/vendor/tee` (not `/data/tee`), i.e. on the Android `userdata` filesystem.
- KeyMint TA derives a keyblob master key internally (`AwWrapper.cpp`, `chipid`, `GENERATE KEY AS KEYBLOB MASTER KEY...`); app key blobs live in `/data/misc/keystore`. Gatekeeper TA uses TEE persistent object `gatekeeper_password_storage_object`.
- RPMB ruled out for this build: no RPMB FS, no `rpmb_key` in `env-5.15.cfg` (`keybox_list=hdcpkey,widevine`), and no eMMC requirement met on an SD-only board.
- P0: no OP-TEE storage blocker for SPI NOR + NVMe Android, provided live `/data` and `/metadata` are NVMe. P1: live-confirm `ro.boot.secure_os_exist=1`, `tee_supplicant`, `/data/vendor/tee` on NVMe, live fstab FBE keydirectory, and no RPMB activity.
- Repo A5E config (`BOARD_HAS_SECURE_OS=false`, no-FBE fstab) still differs from the reported live firmware; live dumps remain authoritative.

## 2026-12-18 — U-Boot NVMe audit/patch completion
- Wrote `research/02-uboot-source-audit.md` (dispatch, GPT/AVB/AB/boot images, SPI NOR layout, radxa/orangepi delta, patch status).
- `patches/uboot/0001-cubie-a5e-uboot-nvme.patch` (aw-u-boot-2018 integration; `git apply --check` passes; WSL full build exit 0, `u-boot.bin` 507,618 bytes).
- `patches/uboot/0002-device-uboot-board-pcie.patch` (aw-device-config-a527 `uboot-board.dts`; apply check passes).
- `patches/uboot/nvme_blk.c` standalone backend; `scripts/apply_uboot_integration.py` updated.
- Key added deltas: AW_BLK legacy/DM block bridge, NVMe cache/DMA fixes, PCIe RC/INNO PHY, A527 DTS nodes, GMA340 PB6/PB7 optional mux/OE, bootargs `mbr_offset` suppression, `setargs_nor`, nvme0n1pN partinfo, AVB rollback field bugfix.
- Unverified on hardware: GMA340 mux/OE, PH11 polarity, PL11/PMIC rail sequencing, link training/NVMe enumeration, 512-byte LBA assumption, fastboot/product-mode NVMe swap.
