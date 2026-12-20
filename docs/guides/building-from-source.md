# How-To: Build from Source (R6)

This guide covers reproducing the verified **R6** binaries from source: U-Boot (same bytes as R5), the 16 MiB SPI NOR image, the R6 `preinit_waitdrive` wrapper and Android slot-A boot images, the clean full 128 GB NVMe image, the SPI flasher images, `vbmeta_a`, and `a5e_mtd_tool`.

> **Portability note:** Several helper scripts in [`../../scripts/`](../../scripts/README.md) embed the original maintainer paths (`C:\Users\Admin\Desktop\Cubie-A5E-NVMe`, `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2`, `/home/dinhcap/cubie/...`). Update those paths if running them directly from this repository.

---

## Prerequisites

- **WSL / Linux Debian** with:
  - `arm-linux-gnueabi-gcc` 14.2.0 / binutils 2.44 (U-Boot cross-compiler)
  - `aarch64-linux-gnu-gcc` (static AArch64 builds for `a5e_mtd_tool` / `preinit_waitdrive`)
  - `dtc`, `python3`, `git`, `patch`, `tar`
- **U-Boot source:** `aw-u-boot-2018` at commit `bb3a8452e9af4e49c6acb1a8a3c04220acf85e05`
- **Kernel source & toolchain** (only for rebuilding `boot_a.img` or flasher kernel):
  - `linux-5.15` (5.15.119 stock-ABI tree) + `clang-r450784d` — see [`../research/deep-dives/23-stock-kernel-abi.md`](../research/deep-dives/23-stock-kernel-abi.md)
- **Android image tools:** `mkbootimg.py` and `avbtool.py`

All U-Boot R5 source patches, config, DTS, and reference binaries live in [`../../patches/uboot/R5/`](../../patches/uboot/R5/BUILD.md).

---

## 1. Build U-Boot R5

R5 = R4 (SPI0 50 MHz, `board-radxa` DTS, `blk_legacy.c` NVMe lookup, aligned NVMe DMA bounce buffer, CE 3.0 SHA-256, `sha1_hash[65]` NUL fix, `CONFIG_CMD_GPT=n`) + **`CONFIG_SUNXI_COMP_NONE=y`**.

### Key Kconfig deltas vs vendor config

```text
CONFIG_SUNXI_CE_21=n        -> CONFIG_SUNXI_CE_30=y
CONFIG_SHA256=y             -> (enabled; CONFIG_SUNXI_HASH_SOFTWARE=n)
CONFIG_CMD_GPT=n            -> (disabled to fit 524,288 B TOC1 item; 1,505 B spare)
CONFIG_SUNXI_SPIF=n         -> (SPI0 spi@4025000, not SPIF)
CONFIG_SUNXI_COMP_GZ=n      -> CONFIG_SUNXI_COMP_NONE=y   (R5 fix for raw arm64 Image)
```

### Path A — From a clean `aw-u-boot-2018` checkout

```bash
set -euo pipefail
export R5=/path/to/cubie-a5e-nvme-android13/patches/uboot/R5
work=$(mktemp -d)

# 1) Clone or copy clean aw-u-boot-2018 at bb3a8452e9af4e49c6acb1a8a3c04220acf85e05
cp -a /path/to/clean/aw-u-boot-2018 "$work/aw-prod"
mkdir -p "$work/board"
cp "$R5/uboot-board.dts" "$work/board/"

# 2) Apply tracked changes + 8 added source files
cd "$work/aw-prod"
git apply "$R5/aw-prod-tracked.patch"
tar -xzf "$R5/aw-prod-additions.tar.gz"
cp "$R5/aw-prod.config" .config

# 3) Build deterministically
export SOURCE_DATE_EPOCH=1753755395
make ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error \
     LICHEE_BOARD_CONFIG_DIR="$work/board" olddefconfig
make -j8 ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error \
     LICHEE_BOARD_CONFIG_DIR="$work/board" u-boot.bin u-boot.dtb

# 4) Verify byte-for-byte match against reference R5 outputs
cmp dts/dt.dtb "$R5/u-boot.dtb"
cmp u-boot.bin "$R5/u-boot.bin"
```

### Path B — From the maintainer `aw-prod` tree

This matches [`../../scripts/build_r5.sh`](../../scripts/build_r5.sh) and [`../../patches/uboot/R5/BUILD.md`](../../patches/uboot/R5/BUILD.md):

```bash
set -euo pipefail
export R5=/mnt/d/Cubie-A5E-NVMe-Release-20261220/patches/uboot/R5
work=$(mktemp -d /home/dinhcap/cubie/spi-r5.XXXXXX)
cp -a /home/dinhcap/cubie/aw-prod "$work/aw-prod"
mkdir -p "$work/board"
cp "$R5/uboot-board.dts" "$work/board/"
cd "$work/aw-prod"
patch -p1 < "$R5/changes-from-aw-prod.patch"
cp "$R5/aw-prod.config" .config
export SOURCE_DATE_EPOCH=1753755395
make ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error \
     LICHEE_BOARD_CONFIG_DIR="$work/board" olddefconfig
make -j8 ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error \
     LICHEE_BOARD_CONFIG_DIR="$work/board" u-boot.bin u-boot.dtb
cmp dts/dt.dtb "$R5/u-boot.dtb"
cmp u-boot.bin "$R5/u-boot.bin"
```

> `KCFLAGS=-Wno-error` is required only because the vendor tree has pre-existing GCC 14 `-Werror=array-bounds` warnings in unrelated legacy code.

**Expected outputs:**
- `u-boot.bin`: **522,783 B** (must be ≤ 524,288 B), SHA-256 `490db1141e1ebeb43bb837748c41bdffb2e22c739d38f0766374998bfeb2f037`
- `u-boot.dtb`: **40,363 B**, SHA-256 `0ecc752b22d53462e44a15eb40ad72e367758268a575602b1d6c15a5d0a3f43e` (also embedded inside `u-boot.bin` at offset `0x75c74`)

---

## 2. Pack and validate the 16 MiB SPI NOR image

[`../../scripts/build_spinor_candidate.py`](../../scripts/build_spinor_candidate.py) rebuilds TOC1 around a new `u-boot.bin` while keeping `boot0`, `monitor` (BL31), `scp`, `dtb`, SPI GPT, and `env` from the parent 16 MiB image.

```bash
python3 scripts/build_spinor_candidate.py \
  <parent-16MiB-image> \
  /path/to/u-boot.bin \
  /path/to/out-dir

python3 scripts/validate_spi_image.py \
  /path/to/out-dir/cubie-a5e-spinor-candidate.img
```

Using `release/spi/cubie-a5e-spinor-r5.img` (or R4 `533eee13…`) as the parent preserves the `loglevel=4`, `bootdelay=2` environment (`env.bin` CRC32 `0xe2a032cd`).

**Expected validation result:** `OK (1 warning(s))` — the single expected warning is the absent backup GPT. Output SHA-256 for R5 is `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93`.

---

## 3. Rebuild `preinit_waitdrive`, `init_boot_a`, and `vendor_boot_a`

The production `/init` wrapper source is [`../../patches/android/stockabi-nvme-diag/preinit_waitdrive.c`](../../patches/android/stockabi-nvme-diag/preinit_waitdrive.c) (`1d60620a…`, binary `cd43ba4a…`; with the runtime queue timeout restoration patch also archived at [`../../patches/android/kernel/waitdrive-restore-queue-timeout.patch`](../../patches/android/kernel/waitdrive-restore-queue-timeout.patch)).

`preinit_waitdrive` performs:
1. Sets boot-only 2 s `nvme_core.io_timeout`.
2. Loads 59 vendor modules (stock list minus `sunxi_pd_test.ko`).
3. Waits for `nvme0` `live`, PM9B1 model, and `super` / `metadata` / `userdata` partitions.
4. Restores and readback-verifies `nvme_core.io_timeout=30` (s) and `/sys/block/nvme0n1/queue/io_timeout=30000` (ms); fatal-reboots on mismatch.
5. Unmounts `/wait-sys`, forks the **R6 `post_boot_helper`**, and execs `/system/bin/init` → `/init.android`:
   - `setsid()`, `sleep(8)` (past Android init's early mount-relocation pass).
   - Mounts `/hproc` (`proc`) in the shared namespace to reach `/hproc/1/root/...` after `SwitchRoot()`.
   - Sends legacy 128-byte property-service messages to `/hproc/1/root/dev/socket/property_service` (`persist.adb.tcp.port=5555`, `service.adb.tcp.port=5555`, `ctl.restart=adbd`), then restarts `adbd` once `/apex/com.android.adbd/bin/adbd` appears.
   - Powers AIC8800 (`power_state=1` → 0.5 s → `scan_device=1`), waits for SDIO enumeration, and **leaves `aic8800_fdrv.ko` loading to the Android Wi-Fi HAL**.
   - Unmounts `/hproc` and calls `_exit(0)`.

**Constraints if modifying `post_boot_helper`:** do not mount `/hproc` before ~8 s (causes Android init `Unable to move mount` `InitFatalReboot`), do not `unshare(CLONE_NEWNS)` (hides later `/dev`/`/system`/`/vendor_dlkm` mounts), do not `chroot` before `SwitchRoot`, and do not `insmod aic8800_fdrv.ko` (Wi-Fi HAL fails with `EEXIST`).

After adjusting paths in [`../../scripts/build_bootstrap_waitdrive.sh`](../../scripts/build_bootstrap_waitdrive.sh), run in WSL:

```bash
bash scripts/build_bootstrap_waitdrive.sh
```

Required `vendor_boot` cmdline options include:

```text
pcie_aspm=off nvme_core.default_ps_max_latency_us=0 nvme.max_host_mem_size_mb=0 selinux=1 androidboot.selinux=permissive
```

DTB source: [`../../patches/android/sd-bootstrap/slot-b-rev1/dtb-slot-a-gen2-cldo1on.dts`](../../patches/android/sd-bootstrap/slot-b-rev1/dtb-slot-a-gen2-cldo1on.dts) (Gen2 ×1, `regulator-always-on` on `axp2202-cldo1` + `dcdc4`/`cldo4`/`vmid`).

---

## 4. Production kernel and SPI flasher images

- **Production kernel (`boot_a.img`):** Rebuilt stock-ABI Linux 5.15.119 (`module_layout` CRC `0x0222dd63`, `vmlinux.symvers` `8a972542…`) using `clang-r450784d`. Full commands, config, and module CRC audit are in [`../research/deep-dives/23-stock-kernel-abi.md`](../research/deep-dives/23-stock-kernel-abi.md).
- **Do NOT ship diagnostic kernels as production.** The patches `pm9b1-v9-*`, `pm9b1-v10-*`, `pm9b1-v11-*`, and scripts `build_kernel_v9_aer.sh` / `build_diag_v9_aer_dc2_images.sh` are strictly for PM9B1 CTO/AER investigation.
- **MicroSD SPI flasher pair** (`boot_b-spinor-tool.img` `81534b1b…` + `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` `807b6b28…`):
  1. Build the SPI-enabled Linux DTBs with [`../../scripts/build_spinor_and_nvme_dtbs.sh`](../../scripts/build_spinor_and_nvme_dtbs.sh) (adds `sunxi,spi-bus-mode=<0x10>`, `sunxi,spi-cs-mode=<0x01>`, `sunxi,spi-num-cs=<1>`, `clock-frequency=<50000000>`, `PC15`/`PC16`, 1-bit rx/tx widths, and disables `sdmmc@4022000`).
  2. Pack the flasher boot/vendor_boot pair with [`../../scripts/build_spinor_tool_images.sh`](../../scripts/build_spinor_tool_images.sh) from the `out-spinor-tool` kernel (`Image` `2c814282…`).

---

## 5. Regenerate `vbmeta_a.img` and `env_a.img`

- **`vbmeta_a.img`:** Whenever you change `boot_a`, `vendor_boot_a`, or `init_boot_a`, regenerate `vbmeta_a.img` using [`../../scripts/build_vbmeta_a_nvme.ps1`](../../scripts/build_vbmeta_a_nvme.ps1) (adjusting local paths). R5 uses unsigned `Algorithm: NONE`, `Flags=0` (secure bit 0 discards verification in U-Boot).
- **`env_a.img`:** Environment generation helper for `loglevel=4` is [`../../scripts/_mk_env_loglevel4.py`](../../scripts/_mk_env_loglevel4.py). Verify CRC32 equals `0xe2a032cd`.

---

## 6. Build and validate the clean full 128 GB NVMe image (R6)

Three scripts in [`../../scripts/`](../../scripts/README.md) produce the clean sparse raw image and compressed Android sparse asset hosted on GitHub Release `r6`:

- `scripts/build_clean_nvme_image.py` — copies GPT + stock `super` / `dtbo_a` / `vbmeta_system_a` / `vbmeta_vendor_a`, writes the 5 R6 slot-A images, and leaves `misc`, `metadata`, `media_data`, `userdata`, slot B, and bootloader partitions as sparse all-zero holes.
- `scripts/make_sparse_simg.py` — converts the 128 GB NTFS sparse raw image into an Android sparse image (`.simg`, 76 chunks, ~3.87 GB payload) before gzip compression (`.simg.gz`, ~1.91 GiB).
- `scripts/restore_sparse_image.py` — self-contained cross-platform decoder (`.simg.gz` → sparse raw disk image).

Validate the generated raw image with `validate_android_gpt.py --min-userdata 1G` (expected `OK (0 warning(s))`, reference log in [`../../release/full/clean-gpt-validation.txt`](../../release/full/clean-gpt-validation.txt)) and verify round-trip decode hashes for slot A and `super`.

---

## 7. Build `a5e_mtd_tool`

The prebuilt static AArch64 binary is committed at [`../../scripts/a5e_mtd_tool`](../../scripts/a5e_mtd_tool) (`9b2ae59f…`). To rebuild from [`../../scripts/a5e_mtd_tool.c`](../../scripts/a5e_mtd_tool.c):

```bash
aarch64-linux-gnu-gcc -O2 -Wall -Wextra -static -o a5e_mtd_tool scripts/a5e_mtd_tool.c
```

---

## Verified R6 artifact hashes

| Artifact | SHA-256 |
|---|---|
| `release/spi/cubie-a5e-spinor-r6.img` *(same bytes as R5)* | `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` |
| `patches/uboot/R5/u-boot.bin` | `490db1141e1ebeb43bb837748c41bdffb2e22c739d38f0766374998bfeb2f037` |
| `patches/uboot/R5/u-boot.dtb` | `0ecc752b22d53462e44a15eb40ad72e367758268a575602b1d6c15a5d0a3f43e` |
| `pack/env.bin` (`env-nvme-ll4-bd2.fex`) | `ab46f10a6efcca66215bbd274aab996d6f40f990027c38fbe53f539b023cfe94` |
| `release/nvme-slot-a/env_a.img` | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `release/nvme-slot-a/boot_a.img` | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `release/nvme-slot-a/vendor_boot_a.img` *(R6)* | `5299df576a4d07e4e5fb8558bf71946252b56e25efc879ad7f2ca965ba7255be` |
| `release/nvme-slot-a/init_boot_a.img` *(R6)* | `fb7f099f4bd365e510e33b9f3c7c057e195708542421f832c5072874324681ec` |
| `release/nvme-slot-a/vbmeta_a.img` *(R6)* | `ffb7d8863800022e33fd05825396a5c5e4bffc3419ab4542e09c12cca2e9aec4` |
| `patches/android/stockabi-nvme-diag/preinit_waitdrive.c` *(R6)* | `1d60620a318d7e85f6f40bf7e6c444d5e3180172ab1a7cb5891fe9447380d71a` |
| `patches/android/stockabi-nvme-diag/preinit_waitdrive.aarch64` *(R6)* | `cd43ba4a1e3896b77889073b6be44396167f9c7b8b7bd682bc173346453085c0` |
| `scripts/a5e_mtd_tool` | `9b2ae59f1c137d0e43ec4833cc5273a7fa2886770eee0ce1919268c6d3cc4161` |
| `scripts/restore_sparse_image.py` | `e56ef4285064f1afecdb2c0547e7718d2927e0d48eca31eac724c3e43b4102d3` |
| `android13-nvme-128g-r6-clean.simg.gz` *(GitHub `r6`)* | `a2acb255464d48f99c1e93f7b05d127d73742abfcb7a38b8a6ad047a57b681d7` |
| `android13-nvme-128g-r6-clean.simg` *(not uploaded)* | `c92d2881dbd0d797ca2045f3f61a60d26fadc2e117943c96466ef99ebcc64e98` |
| `android13-nvme-128g-r6-clean.raw` *(logical, not uploaded)* | `fae85e8aa5a81c3e573abd9ff48a1737c8e1738d20d164222a6cb0f894517d5f` |
