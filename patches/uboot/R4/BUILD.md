# Cubie A5E SPI0 with NVMe, aligned DMA and CE 3.0

This build uses the existing modified aw-prod vendor tree at bb3a8452e9af4e49c6acb1a8a3c04220acf85e05. The original WSL directory stays unchanged. The working copy is /home/dinhcap/cubie/spi-r2.w5Cque/aw-prod. The compiler is Debian arm-linux-gnueabi-gcc 14.2.0-19 with binutils 2.44.

## Rebuild from the original modified tree

Set R4 to the absolute Linux path of this directory. Use the supplied uboot-board.dts directly. It already contains the SPI0 50 MHz adjustment. The saved aw-prod.config has CONFIG_SUNXI_SPIF disabled. The C changes relative to the original modified aw-prod tree are in changes-from-aw-prod.patch. The saved config also uses CE 3.0, enables the standard SHA-256 implementation and omits the interactive GPT command. EFI partition reading stays enabled.

```sh
set -eu
export R4=/mnt/c/Users/Admin/Documents/Codex/2026-12-18/r/outputs/a5e-spi-r2/r4
work=$(mktemp -d /home/dinhcap/cubie/rebuild-spi.XXXXXX)
cp -a /home/dinhcap/cubie/aw-prod "$work/aw-prod"
mkdir "$work/board"
cp "$R4/uboot-board.dts" "$work/board/"
cd "$work/aw-prod"
patch -p1 < "$R4/changes-from-aw-prod.patch"
cp "$R4/aw-prod.config" .config
export SOURCE_DATE_EPOCH=1753755395
make ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error LICHEE_BOARD_CONFIG_DIR="$work/board" olddefconfig
make -j8 ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error LICHEE_BOARD_CONFIG_DIR="$work/board" u-boot.bin u-boot.dtb
cmp dts/dt.dtb "$R4/u-boot.dtb"
cmp u-boot.bin "$R4/u-boot.bin"
```

For a clean vendor checkout of the same commit, aw-prod-tracked.patch includes the tracked edits through this revision. The eight additional source files are in aw-prod-additions.tar.gz. Apply those together instead of reapplying changes-from-aw-prod.patch. Use the saved .config and board file. config.patch documents the change from the original .config. clock.patch documents the delta from board-radxa.

## Repack offline

The parent image is the verified R3 build in ../r3/pack/. The packer preserves its NVMe environment exactly. Ignore the packer's generic suggestion to replace the environment. Verify the actual env bytes with cmp.

```sh
proj=/mnt/c/Users/Admin/Desktop/Cubie-A5E-NVMe
python3 "$proj/scripts/build_spinor_candidate.py" "$R4/../r3/pack/cubie-a5e-spinor-candidate.img" u-boot.bin "$work/out"
cmp "$work/out/env.bin" "$proj/images/spinor-candidate-ll4-bd2/env-nvme-ll4-bd2.fex"
cmp "$work/out/cubie-a5e-spinor-candidate.img" "$R4/pack/cubie-a5e-spinor-candidate.img"
python3 "$proj/scripts/validate_spi_image.py" "$work/out/cubie-a5e-spinor-candidate.img"
```

The WSL paths above refer to the original output directory. Use a new work tree if repeating the build. Confirm the actual device tree inside u-boot.bin against dts/dt.dtb because a standalone u-boot.dtb may be stale when only the binary target is built.

