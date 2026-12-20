# Build, Pack, Flash and Verify Guide — Cubie A5E SD-Free NVMe Android 13

This guide documents every step that produced the verified R5 SD-free boot. It is written
for the original working layout (WSL Debian + Windows host + COM7 + Ethernet ADB). If you
run the scripts from this release folder, adjust the absolute paths inside them
(`C:\Users\Admin\Desktop\Cubie-A5E-NVMe`, `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2`,
`/home/dinhcap/cubie/...`).

---

## 0. Boot chain and storage layout

```
BROM (boot0 from SPI NOR)
  -> TOC1: u-boot | monitor (BL31) | scp | dtb
  -> aw-prod U-Boot 2018.07 (SPI0 50 MHz, w25q128fw, NVMe Gen2 x1)
  -> reads NVMe GPT, vbmeta_a (CE 3.0 SHA-256), boot_a (raw arm64 Image) + vendor_boot_a + init_boot_a
  -> bootm: CONFIG_SUNXI_COMP_NONE=y -> copy kernel to 0x40080000, ramdisk from init_boot
  -> Linux 5.15.119 (stock ABI) + preinit_waitdrive (initramfs /init)
  -> loads 59 vendor modules, waits for nvme0 live + partitions super/metadata/userdata,
     restores runtime NVMe timeouts to 30 s / 30000 ms, execs /system/bin/init
  -> Android 13 slot A from NVMe (super nvme0n1p11, userdata nvme0n1p28)
```

SPI NOR (`w25q128fw`, 16 MiB, 4 KiB erase) layout:

| Offset | Size | Content |
|---|---:|---|
| `0x000000` | 60 KiB (0x10000 area) | `boot0` (factory boot0, SHA-256 `655a7d27…`-equivalent content preserved from reference; checksum `0x6128f4af`) |
| `0x010000` | 955,392 B (`0xe9400`) | TOC1 (`u-boot`, `monitor`, `scp`, `dtb`; add_sum `0xf76540c8`) |
| `0x0fc000` | 16 KiB | SPI GPT (`boot-resource`, `env`) |
| `0x120000` | 128 KiB | U-Boot env `env-nvme-ll4-bd2.fex` (CRC32 `0xe2a032cd`) |
| `0x140000`–`0x1000000` | — | erased (`0xff`) |

NVMe slot A partitions touched by this bring-up (GPT pidx):

| Partition | pidx | Size | Image |
|---|---:|---:|---|
| `env_a` | 3 | 256 KiB | `env_a.img` (LL4/BD2 env copy) |
| `boot_a` | 5 | 64 MiB | `boot_a.img` (`boot_b-msiack.img`, production kernel) |
| `vendor_boot_a` | 7 | 32 MiB | `vendor_boot_a.img` (waitdrive wrapper ramdisk + Gen2/CLDO1on DTB) |
| `init_boot_a` | 9 | 8 MiB | `init_boot_a.img` (wrapper `/init` + Android `/init.android`) |
| `vbmeta_a` | 13 | 128 KiB | `vbmeta_a.img` (unsigned AVB NONE, descriptors for boot/vendor_boot/init_boot) |

Untouched: `super` p11, `misc` p12, `metadata` p21, `media_data` p26, `userdata` p28,
`dtbo_a` p24, `vbmeta_system_a` p15, `vbmeta_vendor_a` p17.

---

## 1. Prerequisites

- Radxa Cubie A5E (A527 / `sun55iw3p1`), Samsung PM9B1 128 GB NVMe
  (`SAMSUNG MZ9L4128HCHQ-00BH1`, fw `HPS4NHBV`, PCI `144d:a80b`), 4 GiB DRAM.
- Intact recovery microSD card (stock slot A; `boot0` must remain `655a7d27…`; slot B has
  the nine-bootstrap partitions and optionally the SPI flasher pair).
- Serial console on `COM7` (115200 8N1, `console:/ $`, root via `su 0`), Ethernet
  (`192.168.1.209` in this setup), Windows `adb` at `C:\Users\Admin\Downloads\platform-tools\adb.exe`.
- WSL Debian with:
  - U-Boot source tree `/home/dinhcap/cubie/aw-prod` at commit
    `bb3a8452e9af4e49c6acb1a8a3c04220acf85e05` (the pre-R4 modified tree);
  - `arm-linux-gnueabi-gcc` 14.2.0 / binutils 2.44;
  - `dtc`, `python3`;
  - `mkbootimg.py`, `avbtool.py` paths expected by the build scripts
    (`Cubie-A5E-NVMe\patches\android\option-a-v2\slot-b-test\mkbootimg.py`,
    `Cubie-A5E-NVMe\research\src\aosp-avb\avbtool.py`);
  - kernel source `/home/dinhcap/cubie/stock/linux-5.15` + toolchain
    `/home/dinhcap/cubie/toolchain/clang-r450784d` for kernel rebuilds (see
    `docs/research/23-stock-kernel-abi.md`).

Release inputs are under `patches/uboot/R5/` (U-Boot source delta, config, DTS, binaries),
`patches/android/` (Android patches + `preinit_waitdrive.c`), and `scripts/`.

---

## 2. Build U-Boot R5 (isolated copy)

R5 = R4 (SPI0 50 MHz + board-radxa DTB, NVMe legacy lookup, aligned NVMe DMA bounce buffer,
CE 3.0, SHA-256, `sha1_hash[65]` fix, `CMD_GPT` removed) + `CONFIG_SUNXI_COMP_NONE=y`.

`patches/uboot/R5/changes-from-aw-prod.patch` contains the C changes relative to
`/home/dinhcap/cubie/aw-prod`:

- `drivers/block/blk_legacy.c`: `blk_get_devnum_by_type()` NVMe branch via
  `aw_blk_get_devnum_by_type()` (fixes automatic `boot_normal` lookup, R3).
- `drivers/nvme/nvme.c`: `nvme_blk_rw()` bounce buffer for non-DMA-aligned caller buffers.
- `board/sunxi/android/sunxi_avb.c`: prints `A5E: vbmeta SHA-256 start/…` via `printf`.
- `board/sunxi/android/sunxi_android_boot.c`: `sha1_hash[65]` NUL fix.

Config delta vs the vendor config (`patches/uboot/R4/config.patch` then
`patches/uboot/R5/config.patch`):

```
CONFIG_SUNXI_CE_21=n  -> CONFIG_SUNXI_CE_30=y
CONFIG_SHA256=y, CONFIG_SUNXI_HASH_SOFTWARE=n
CONFIG_CMD_GPT=n            (removed to fit 524,288 B item)
CONFIG_SUNXI_SPIF=n         (SPI0, not SPIF)
CONFIG_SUNXI_COMP_GZ=n      -> CONFIG_SUNXI_COMP_NONE=y   (R5 fix)
```

Build commands (run in WSL Debian; `patches/uboot/R5/BUILD.md` has the same):

```bash
set -eu
export R5=/mnt/d/Cubie-A5E-NVMe-Release-20261220/patches/uboot/R5
work=$(mktemp -d /home/dinhcap/cubie/spi-r5.XXXXXX)
cp -a /home/dinhcap/cubie/aw-prod "$work/aw-prod"
mkdir "$work/board"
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

Expected: `u-boot.bin` 522,783 B, SHA-256
`490db1141e1ebeb43bb837748c41bdffb2e22c739d38f0766374998bfeb2f037` (must be ≤ 524,288 B);
`u-boot.dtb` 40,363 B, `0ecc752b22d53462e44a15eb40ad72e367758268a575602b1d6c15a5d0a3f43e`.
The control DTB is also embedded in `u-boot.bin` at offset `0x75c74` (verify with a search
for the DTB header / `cmp`). `patches/uboot/R5/u-boot.dtb` is the prebuilt copy.

If you start from a clean `aw-u-boot-2018` checkout instead of the modified tree, apply
`patches/uboot/R5/aw-prod-tracked.patch` (tracked edits) and unpack
`patches/uboot/R5/aw-prod-additions.tar.gz` (8 new source files), then use the saved
`aw-prod.config` and `uboot-board.dts`. See `patches/uboot/R5/BUILD.md`.

---

## 3. Pack and validate the 16 MiB SPI NOR image

The packer rebuilds TOC1 around the new U-Boot, keeps `boot0`, `monitor`, `scp`, `dtb`,
GPT and environment from the parent image:

```bash
cd /mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe
python3 scripts/build_spinor_candidate.py \
  <parent-image-16MiB> /path/to/u-boot.bin /path/to/out-dir
python3 scripts/validate_spi_image.py /path/to/out-dir/cubie-a5e-spinor-candidate.img
```

For R5 the parent was R4 `cubie-a5e-spinor-candidate.img` (`533eee13…`); for a fresh run
use R3/R4 or the release R5 image as the parent if you want to keep the env. The packer
preserves the parent `env` bytes; confirm:

```bash
cmp out-dir/env.bin patches/.../env-nvme-ll4-bd2.fex
# CRC32 must be 0xe2a032cd; image sha256 a9811f14...
```

R5 expected validation: `OK (1 warning(s))` — the only warning is the expected absent backup
GPT. Outputs: `cubie-a5e-spinor-candidate.img` (16 MiB), `manifest.json`, `validation.txt`.
The release copies are `release/spi/cubie-a5e-spinor-r5.img`, `manifest.json`,
`validation.txt`.

---

## 4. NVMe slot-A images (only if slot A is not already updated)

The verified slot A already contains these five images (written 2026-12-20 16:12 with
full readback SHA-256 verification). If you must write them on another SSD or after a
restore, use `scripts/nvme_slot_a_writer.py` with the files in `release/nvme-slot-a/`:

```
env_a.img          -> /dev/block/nvme0n1p3   (262,144 B)
boot_a.img         -> /dev/block/nvme0n1p5   (67,108,864 B)
vendor_boot_a.img  -> /dev/block/nvme0n1p7   (33,554,432 B)
init_boot_a.img    -> /dev/block/nvme0n1p9   (8,388,608 B)
vbmeta_a.img       -> /dev/block/nvme0n1p13  (131,072 B)
```

The writer is strict:

- refuses `mmcblk*`, `super`, `misc`, `metadata`, `media_data`, `userdata` and any partition
  outside the 5-partition allowlist;
- verifies board identity, NVMe model/size, per-partition `PARTNAME`/size, local file hash;
- backs up every target partition before writing;
- zero-pads partial-size files, writes with `dd conv=fsync`, and verifies readback
  (prefix SHA-256 + trailing zeros, or full SHA-256 for exact-size partitions).

Run from a boot where ADB is up (either SD slot-A recovery or Android from NVMe):

```powershell
$env:CUBIE_ADB_TARGET='192.168.1.209:5555'
python scripts\nvme_slot_a_writer.py --preflight-only
python scripts\nvme_slot_a_writer.py --write
```

To use the release folder files, pass `--env-a ... --boot-a ... --vendor-boot-a ...
--init-boot-a ... --vbmeta-a ...` (or edit `DEFAULT_IMAGES`).

Kernel/build notes:

- `boot_a.img` is the stock-ABI 5.15.119 production kernel image (`boot_b-msiack.img`); the
  clean kernel artifact is preserved in the original project
  `research/artifacts/stock-abi/legacy-phy-v2c-rev1-msiack/`. Diagnostic kernels
  (`pm9b1-v9/v10/v11`) are **not** production.
- `vendor_boot_a.img` / `init_boot_a.img` come from `scripts/build_bootstrap_waitdrive.sh`,
  which compiles `preinit_waitdrive.c` and repacks the stock ramdisk with the wrapper as
  `/init` (and Android `/init.android`), 59 modules (stock minus `sunxi_pd_test.ko`),
  Gen2/CLDO1-on DTB (`dtb-slot-a-gen2-cldo1on.dtb`), cmdline
  `pcie_aspm=off nvme_core.default_ps_max_latency_us=0 nvme.max_host_mem_size_mb=0
  selinux=1 androidboot.selinux=permissive …`.
- `vbmeta_a.img` was generated with `scripts/build_vbmeta_a_nvme.ps1` (AVB header,
  `algorithm NONE`, descriptors for boot/vendor_boot/init_boot; secure bit 0 discards
  verification in U-Boot). If you change boot/vendor_boot/init_boot, regenerate vbmeta_a or
  the Android `vbmeta` digest in the boot flow changes.

Never reflash the whole SSD image: `super`/`metadata`/`media_data`/`userdata` contain the
live Android installation and must be preserved.

---

## 5. Flash SPI NOR via the microSD flasher flow

The recovery microSD boots stock slot-A Android when inserted. The slot-B flasher boot uses
`boot_b-spinor-tool.img` (kernel with SPI/MTD support `out-spinor-tool`) and
`vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` (SPI0 DTB `ae80dad8…`) on the SD card;
Android system data still comes from NVMe.

### 5.1 Enter the flasher boot

1. Power off, insert the recovery microSD, power on. Wait for stock slot-A Android
   (`192.168.1.209` reachable, series console `console:/ $`).
2. Enable ADB over TCP on COM7:

   ```sh
   su 0 setprop service.adb.tcp.port 5555
   su 0 setprop ctl.restart adbd
   ```

   Host: `adb connect 192.168.1.209:5555`.

3. Verify the SD target and switch `misc` one-shot to slot B (only one 512-byte sector is
   changed; full 16 MiB misc backup is saved first):

   ```powershell
   cd C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2
   $env:CUBIE_ADB_TARGET='192.168.1.209:5555'
   python select_tool_once.py --select-and-reboot
   ```

   `select_tool_once.py` verifies all nine SD partitions byte-for-byte against the flasher
   set, verifies the stock microSD `boot0` hash, backs up `misc` to
   `misc-before-<stamp>.img`, writes the slot-B control sector, reads it back, reboots, and
   captures 42 s of COM7. The board comes up in the flasher Android from NVMe with
   `/dev/mtd0` (`spi0.0`, `w25q128fw`, `ef6018`) exposed.
4. On COM7 enable ADB TCP again (`su 0 setprop service.adb.tcp.port 5555; su 0 setprop
   ctl.restart adbd`) and connect from the host.

If the SD card is already in the flasher boot (`ro.boot.boot_devices=…pcie…`), skip to 5.2.

### 5.2 Verify chip, stage, dry-run, apply

`spi_r5.py` (in `scripts/`) is the production flash script. It:

- asserts target device `a527-radxa-a5`, root, `boot_completed=1`, slot `_a`, pcie boot,
  `super=/dev/block/nvme0n1p11`, `userdata=/dev/block/nvme0n1p28`, PM9B1 live,
  MTD `nor` 16 MiB, erasesize 4096, `4025000.spi/spi0.0`, `w25q128fw`/`ef6018`;
- checks local `a5e_mtd_tool` (`9b2ae59f…`) and image (`a9811f14…`) hashes;
- reads the full chip through `/dev/mtd0ro` and requires it to equal the previous R4 image
  (`533eee13…`);
- pushes the static AArch64 `a5e_mtd_tool` and image to `/data/local/tmp/…`;
- checks remote hashes, MTD geometry, and `--dry-run`.

```powershell
$env:CUBIE_ADB_TARGET='192.168.1.209:5555'   # spi_check.py uses the fixed target
python spi_r5.py --prepare    # full R4 readback + push + dry-run
python spi_r5.py --apply      # flash + full readback + cleanup
```

Expected output: dry-run `unchanged=4094 would_write=2 written=0 verified=0` (R4→R5 differs
in 2 × 4 KiB blocks: TOC1 checksum block `0x10000` and U-Boot instruction block `0x20000`);
apply `unchanged=4094 written=2 verified=4096`, then a full `/dev/mtd0ro` SHA-256 equal to
`a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93`, and staging removed.

If flashing a different image, copy `spi_r5.py` to a new revision file and update the
`img`, `old`, `prev`, `wanted`, and expected dry-run/apply counts. The tool prints
`unchanged=… written=… verified=…`; a full readback match is mandatory.

### 5.3 Power down

On COM7: `su 0 sync; su 0 reboot -p` (or clean Android shutdown via ADB). Then remove power
and the microSD card.

---

## 6. SD-free cold-boot verification

1. Start a passive COM7 capture on the host **before** power-on
   (`scripts/capture_coldboot.py <log-path> 240`), or equivalent.
2. With microSD removed and SSD installed, reconnect power. The capture should show:
   - `spinor id is: ef 60 18`
   - `U-Boot 2018.07-gbb3a845-dirty`
   - `pcie link up success` / `PCIe speed of Gen2` / `250069680 sectors x 512 B`
   - `sunxi_flash: using NVMe for Android partitions`
   - `A5E: vbmeta SHA-256 cafef04f…`
   - `Starting kernel ...` (~13–15 s U-Boot time)
   - `[preinit] … READY state=live parts=28 found=[super,metadata,userdata]`
   - `[preinit] verified runtime nvme_core.io_timeout=30 s nvme0n1/queue/io_timeout=30000 ms`
   - `BOOTEVENT: … OFF` (~17.7–19.4 s)
3. Run the live verifier:

   ```powershell
   python scripts\verify_sd_free_boot.py --seconds 2
   ```

   Expected live checks (all observed):
   `sys.boot_completed=1`, `ro.boot.slot_suffix=_a`,
   `ro.boot.boot_devices=soc@3000000/4800000.pcie`,
   `super -> /dev/block/nvme0n1p11`, `userdata -> /dev/block/nvme0n1p28`,
   `ls /sys/block/mmcblk*: No such file or directory`,
   `nvme0/state=live`, `io_timeout=30`, `queue/io_timeout=30000`.

Warm reboot check: `su 0 reboot` from the console (or `adb reboot`), capture COM7 for ~70 s,
then repeat the live checks. Both warm reboots on R5 took `BOOTEVENT OFF` at 19.39 s and
17.77 s.

---

## 7. Rebuilding Android boot images / kernel (if needed)

- Wrapper `/init`: edit `patches/android/stockabi-nvme-diag/preinit_waitdrive.c`, then in WSL:

  ```bash
  wsl.exe -d Debian -- bash -lc "cd /mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe/scripts && bash build_bootstrap_waitdrive.sh"
  ```

  This rebuilds `init_boot_b-waitdrive.img` (`5fc54f96…`) and
  `vendor_boot_b-gen2-cldo1on-waitdrive.img` (`e80bc59e…`) and prints the hashes.
  The wrapper logic is documented in
  `docs/HANDOFF-20261220-IMPLEMENTER-ORCHESTRATOR.md` §2.
- SPI flasher images (`boot_b-spinor-tool.img` `81534b1b…`,
  `vendor_boot_b-gen2-cldo1on-waitdrive-spinor.img` `807b6b28…`): built by
  `scripts/build_spinor_tool_images.sh` from the `out-spinor-tool` kernel (`Image` `2c814282…`)
  and the SPI DTB `dtb-slot-a-gen2-cldo1on-spinor.dtb` (`ae80dad8…`).
- Kernel: stock-ABI 5.15.119 rebuild with clang-r450784d in WSL — exact commands, source
  commits, config, ABI checks and artifacts are in `docs/research/23-stock-kernel-abi.md`.
  Production kernel = `boot_b-msiack.img` (`c96ddaae…`); diagnostic AER/DC2/trace kernels
  (`pm9b1-v9…` patches, `build_kernel_v9_aer.sh`, `build_diag_v9_aer_dc2_images.sh`) are
  investigation-only and must not be flashed as production.
- `vbmeta_a`: regenerate with `scripts/build_vbmeta_a_nvme.ps1` after changing boot images;
  keep `algorithm NONE` for now (secure bit 0 discards verification).

---

## 8. Recovery

- **Boot failure with microSD inserted:** BROM boots the stock microSD slot-A recovery
  (SD has boot priority over SPI). From there, enable ADB TCP via COM7 and run the flasher
  flow in §5 again. If the SD itself was modified, restore `misc` from
  `misc-before-<stamp>.img` (starting state hash `c3d5a574…`) or reflash the SD bootstrap
  images with `scripts/run_sd_bootstrap_boot.py`.
- **Board stuck at U-Boot `=>` prompt:** reinsert the recovery microSD and power-cycle;
  or use U-Boot `reset`.
- **Failed Android boot (e.g., wrapper FATAL):** the wrapper logs `FATAL: <reason>`, syncs,
  and reboots; slot-B misc try is one-shot so it returns to slot A/recovery.
- **Never** overwrite stock microSD `boot0` (`655a7d27…`); keep slot A recoverable.

---

## 9. Known issue history

| Rev | Symptom / change | Resolution |
|---|---|---|
| R1/R2 | `FDT ERROR: fdt_get_all_pin … pinctrl-0`, `unrecognized JEDEC id 00,00,00` | build with `board-radxa` DTB containing `spi0`/pins/`spi_board0`/`twi6`; 50 MHz SPI0 |
| R2/R3 | automatic boot "nvme 0 block device not found" though `nvme` command works | `blk_legacy.c` NVMe branch in `blk_get_devnum_by_type()` |
| R3/R4 | `bootm` stalled after `vbmeta SHA-256 start` | CE 2.1 driver waits forever → switch to CE 3.0, enable SHA-256, fix `sha1_hash[65]` |
| R4 | `Error: Bad gzipped data` / `gzip compressed: uncompress error -1` | `CONFIG_SUNXI_COMP_GZ=y` forced gunzip on raw arm64 Image → R5 `CONFIG_SUNXI_COMP_NONE=y` |
| R4/R5 | kernel `panic`/crash on unaligned NVMe buffers | bounce buffer in `nvme_blk_rw()` (already in R4) |
| all | first-read CFS on PM9B1 | boot-only 2 s timeout in preinit; runtime 30 s / 30000 ms restored and verified; root cause open |
| all | CLDO1 rail drops at ~31.9 s | `regulator-always-on` on `axp2202-cldo1` (+ dcdc4/cldo4/vmid) in DTB |
| all | slow boot at loglevel=8 | `loglevel=4` in env (`env_b-full-loglevel4.img`, `env-nvme-ll4-bd2.fex`) |

---

## 10. Verified hashes (R5)

| Artifact | SHA-256 |
|---|---|
| `release/spi/cubie-a5e-spinor-r5.img` | `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` |
| `patches/uboot/R5/u-boot.bin` | `490db1141e1ebeb43bb837748c41bdffb2e22c739d38f0766374998bfeb2f037` |
| `patches/uboot/R5/u-boot.dtb` | `0ecc752b22d53462e44a15eb40ad72e367758268a575602b1d6c15a5d0a3f43e` |
| `patches/uboot/R5/pack/env.bin` equivalent | `ab46f10a6efcca66215bbd274aab996d6f40f990027c38fbe53f539b023cfe94` |
| `release/nvme-slot-a/env_a.img` | `ed28bffd64df28f7f3288a3e7c84605a1560f372a5cf2eb0e53c04817e3086a1` |
| `release/nvme-slot-a/boot_a.img` | `c96ddaae35002507710ba02069d73ff07a9fd4b5ad1a2122ef8b6033fd0b7673` |
| `release/nvme-slot-a/vendor_boot_a.img` | `e80bc59ec0ade55095fb2955a00f0d6a4c6cb4297af7bdf802ce5e46269b30a4` |
| `release/nvme-slot-a/init_boot_a.img` | `5fc54f96cecf7a1a39ff7688bf6b090acbdd39cc58ed99a3ba18c7e9e1ee3562` |
| `release/nvme-slot-a/vbmeta_a.img` | `dc8d4d5b56abdc9a242971ea13ca8b1b6b7cafc127d24c3783a9143de21e2c54` |
| `scripts/a5e_mtd_tool` | `9b2ae59f1c137d0e43ec4833cc5273a7fa2886770eee0ce1919268c6d3cc4161` |

Original diagnostics artifacts and all intermediate R1–R4 images remain in
`C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2\`.
