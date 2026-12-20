# U-Boot 2018 A527 NVMe patches

Target: `aw-u-boot-2018` @ `bb3a845`, SPI-NOR boot on Cubie A5E, Android GPT
on NVMe namespace 0.

## Apply

```sh
git -C <aw-u-boot-2018> apply --check /path/to/0001-cubie-a5e-uboot-nvme.patch
git -C <aw-u-boot-2018> apply         /path/to/0001-cubie-a5e-uboot-nvme.patch

git -C <aw-device-config-a527> apply --check /path/to/0002-device-uboot-board-pcie.patch
git -C <aw-device-config-a527> apply         /path/to/0002-device-uboot-board-pcie.patch
```

`0002` is only needed for the Allwinner device repo. The Radxa
`radxa-allwinner-device/configs/cubie_a5e/uboot-board.dts` already enables
`&pcie` and `&combophy`.

The same changes can be applied with:

```sh
python3 apply_uboot_integration.py <aw-u-boot-2018> <radxa-u-boot> [device-config-tree]
```

## Build

```sh
make ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- \
     sun55iw3p1_android_nor_nvme_defconfig
make -j4 ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error
```

Do not pass `LICHEE_BOARD_CONFIG_DIR` unless the board `uboot-board.dts`
actually contains the `&pcie`/`&combophy` enable.

Validated in WSL Debian on 2026-12-18: config, full build (`u-boot.bin`
507,618 bytes), DTS with the device board file, and `git apply --check` all
pass. The new objects compile without warnings; the build needs
`KCFLAGS=-Wno-error` only because the vendor tree has pre-existing GCC 14
`-Werror=array-bounds` failures in unrelated legacy code.

## Important unverified items

- GMA340 mux: PB7 OE active-low, PB6 PCIe select active-high. The Linux DTS
  supports this, but it has not been run on the A5E.
- PH11 PERST polarity: 5.15 DTS says active-high, 6.6 DTS says active-low.
  The defconfig follows the active-high fact supplied for this task.
- PL11 rail: driven by `CONFIG_PCIE_POWER_GPIO`; the AXP2202 3.3V/1.8V rails
  must already be up from boot0. The U-Boot PCIe driver's `pcie3v3_supply` /
  `pcie1v8_supply` names do not match the Linux hyphenated properties.
- NVMe must expose 512-byte LBA. 4Kn falls back to SPI NOR.
- `CONFIG_PHYS_64BIT`/`CONFIG_SYS_64BIT_LBA` are not enabled, so the legacy
  block path is limited to a 32-bit sector count (2 TiB at 512 B).
- AVB rollback remains unenforced (`common/avb_verify.c` stubs); only the
  `sunxi_avb.c` header byteswap bug is fixed.
- SPI NOR secure storage is still a stub (`spinor.c` returns -1); A/B falls
  back to `misc`, but fastboot lock state and HDCP/Widevine items are not
  persistent.
- Fastboot/product mode (`WORK_MODE_PRODUCT`) does not install the NVMe
  backend; only normal boot and sprite recovery do.

## Additional patches (2026-12-18)

- `0003-diagnostic-nvme-from-sd.patch`: diagnostic-only change allowing the
  NVMe swap when booted from `STORAGE_SD` as well as `STORAGE_NOR`. Apply on
  top of `0001` only to a separate diagnostic tree; production remains
  NOR-only. Built `u-boot.bin`: 508,050 bytes, sha256
  `34d0dd060ae3f6962b37ee0b1982624277fa71ab8506fe5c89f0ba5039954424`.
- `0004-nvme-durability.patch`: adds NVMe Flush (VWC-gated), block-layer
  `blk_dflush`, bounded zero-fill `erase_area` + flush, `write_end` flush,
  A/B misc flush, and recovery misc flush. Apply on top of `0001` for both
  production and diagnostic builds.
- `uboot-board-min.dts`: minimal PCIe/combophy-enabled board DTS derived from
  `sun55iw3p1-common-board.dts`. Pass a directory containing it as
  `uboot-board.dts` in `LICHEE_BOARD_CONFIG_DIR` to keep the U-Boot control
  DTB small enough for the TOC1 budget.

See `research/07-uboot-build-package.md` for final build hashes, layout, and
candidate SPI artifacts.

Hardware target update: a Samsung PM991a M.2 2230 NVMe SSD is now installed;
the confirmed target is the **128 GB variant**. The running microSD Android
stack does not enumerate it yet (root port `16c3:abcd`, current link
2.5 GT/s x1, no `/dev/nvme0`), so firmware/LBA remain unread. The diagnostic
microSD build is now the real endpoint test for the PM991a. The 128 GB
capacity only affects NVMe Android GPT/userdata sizing (~100+ GiB userdata
expected, not the microSD 10.97 GiB value); the SPI candidate and its
955,392 B TOC1 / 11,264 B headroom are unchanged. SPI flashing/reboot still
requires a verified backup and recovery path.