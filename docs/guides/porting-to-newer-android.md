# How-To: Port to Newer Kernels & Android Versions

This guide summarizes what carries over cleanly, what simplifies in a full AOSP build, and what requires active porting when moving from this **Android 13 / Linux 5.15.119** bring-up to newer Linux kernels (6.1/6.6+) or newer Android releases. Everything below is grounded strictly in findings observed in this repository.

---

## 1. What carries over with minimal or no changes

- **SPI NOR → U-Boot R5 boot chain:** `boot0` + TOC1 (`u-boot`, `monitor`, `scp`, `dtb`) + `aw-prod` U-Boot R5 are largely independent of Android userspace version, provided the kernel image format matches `CONFIG_SUNXI_COMP_NONE=y` (raw arm64 `Image`) or `CONFIG_SUNXI_COMP_DETECT`.
- **Partition layout & boot property:** NVMe GPT slot layout (`p3 env_a`, `p5 boot_a`, `p7 vendor_boot_a`, `p9 init_boot_a`, `p11 super`, `p13 vbmeta_a`, `p21 metadata`, `p28 userdata`) and `androidboot.boot_devices=soc@3000000/4800000.pcie`.
- **Hardware power & pinmux facts (DT):**
  - `axp2202-cldo1` (1.8 V PCIe rail) must remain enabled (`regulator-always-on` or properly consumer-linked) or Linux turns it off at ~31.9 s.
  - GMA340 mux polarity (`PB7` active-low OE, `PB6` active-high PCIe select) and `num-lanes = <1>`, `max-link-speed = <2>`.
  - If using Allwinner's `aw-spi-ng` driver to access SPI NOR (`w25q128fw`), keep `sunxi,spi-bus-mode = <0x10>` (`SUNXI_SPI_BUS_NOR`), `sunxi,spi-cs-mode = <0x01>` (`SUNXI_SPI_CS_SOFT`), `PC15`/`PC16` pinctrl entries, and disable `sdmmc@4022000`.

---

## 2. What simplifies or disappears in a full source build

This R5 release is a bring-up over a stock vendor `super` / `vendor_dlkm` filesystem with a rebuilt stock-ABI kernel. In a full AOSP + matching-kernel build:

1. **Module ABI mismatch goes away:** On R5, only 59/72 ramdisk and 123/154 `vendor_dlkm` stock modules pass all imported-symbol CRC checks ([`../research/deep-dives/23-stock-kernel-abi.md`](../research/deep-dives/23-stock-kernel-abi.md)). Rebuilding kernel and all modules together eliminates those mismatches and removes the need for `preinit_waitdrive`'s custom 59-module loader.
2. **Built-in PCIe/NVMe eliminates early-boot module ordering:** Enabling `AW_PCIE_RC`, `AW_INNO_COMBOPHY`, `PHY_SUNXI_PLAT`, and `BLK_DEV_NVME` as built-in (`=y`) matches [`../../patches/android/kernel-android13_arm64_defconfig.patch`](../../patches/android/kernel-android13_arm64_defconfig.patch) and lets standard Android `first_stage_init` mount `super` directly.
3. **Android platform patches can be applied cleanly:** See [`../../patches/android/README.md`](../../patches/android/README.md) for the target repos and patches:
   - `fstab-avb-gen.patch` (decouple AVB flags from `BOARD_HAS_SECURE_OS`)
   - `sepolicy-file_contexts.patch` (NVMe block device labels)
   - `BoardConfig.mk.patch` (single source for `androidboot.boot_devices`)
   - `device-common.mk.patch` & `system-fstab.patch` (NVMe fstab)
   - `env-cfg-setargs-nor.patch` (`setargs_nor` with slot support)
4. **Bring-up leftovers can be fixed directly in source:**
   - Remove `sunxi_pd_test.ko` from `vendor_dlkm`.
   - Fix `up_eth0` SELinux domain transition / malformed `init.net.rc` and `sunxi-rfkill` `chip_en` GPIO / AIC8800 SDIO power sequencing natively — eliminating the need for R6's `post_boot_helper` inside `preinit_waitdrive`.
   - Sign `vbmeta` properly and move from `userdebug` + permissive SELinux (matching stock Radxa) toward enforcing SELinux (requires a full sepolicy rebuild including `/vendor_dlkm` labels and HAL/init rules).

> **Important caveat on PM9B1 CTO/CFS:** Even in a clean built-in kernel, the PM9B1 first-read PCIe Completion Timeout (`CSTS.CFS`) root cause is still unresolved. Until it is root-caused or fixed in PCIe/NVMe driver code, plan to carry forward either a verified mitigation (e.g., Phase 4C `prescan-ctrlreset`, tested 2/2 clean at 75–79 µs Identify latency in [`../research/handoffs/PHASE4-ROOTCAUSE-20261220.md`](../research/handoffs/PHASE4-ROOTCAUSE-20261220.md)) or a short boot-only timeout with verified `30` s / `30000` ms runtime restoration.

---

## 3. Areas requiring active porting on newer kernels (6.1 / 6.6+)

- **PCIe host controller driver:** This release uses Allwinner's `pcie-sunxi-rc` (5.15). Newer Allwinner/upstream-aligned trees move to `pcie-dw-sunxi` (see the alternative backport reference at `patches/android/pcie-dw-sunxi-515-backport.patch` and `patches/android/board-dts-pcie-dw.patch` / `kernel-android13_arm64_defconfig-dw.patch`).
- **PH11 `PERST#` polarity discrepancy:** As noted in [`../../patches/uboot/historical/README.md`](../../patches/uboot/historical/README.md), the 5.15 DTS describes `PH11` as active-high while the 6.6 DTS describes it as active-low. Verify polarity explicitly on your target kernel and oscilloscope before assuming link training behavior.
- **Inno combophy & `axp2202` bindings:** Port/verify combophy reset and regulator bindings (`patches/android/phy-inno-a527-0c94.patch` documents the 5.15 fix) so the 1.8 V / 3.3 V PCIe rails stay up continuously across kernel init.
- **BPF / Android 14+ kernel requirements:** Even on 5.15, R5 logs `bpfloader` failing `/system/etc/bpf/fuse_media.o` (`Operation not permitted`) and `Invalid name_offset` warnings; newer Android versions enforce stricter eBPF/BTF kernel configuration.
- **Out-of-tree Wi-Fi (`aic8800_fdrv` / `aic8800_bsp` / `aic8800_btlpm`):** Must be rebuilt against the target kernel and matched to its SDIO/rfkill power sequencing.
- **U-Boot image size & `CONFIG_CMD_GPT`:** On SPI NOR with the current TOC1 layout, `u-boot.bin` has a 524,288 B item limit (R5 uses 522,783 B, leaving 1,505 B spare). Switching to a newer U-Boot or adding features requires re-checking TOC1 sizing and keeping `CONFIG_SUNXI_COMP_NONE` (or `DETECT`) for raw arm64 `Image`.

---

## 4. Port validation checklist

1. Verify SPI NOR + NVMe boot cold and warm without microSD (`ro.boot.boot_devices=soc@3000000/4800000.pcie`, zero `mmcblk*`).
2. Confirm `axp2202-cldo1` stays on past 32 s and link stays Gen2 ×1 (`nvme0/state=live`).
3. Confirm runtime `nvme_core.io_timeout=30` (s) and `/sys/block/nvme0n1/queue/io_timeout=30000` (ms), including after any recovered CTO/reset.
4. Validate sustained NVMe read/write I/O and repeated power cycles.
5. Validate Android subsystems: `bpfloader`, `keystore2` / FBE, display/TFT, USB, Wi-Fi/BT, audio, thermal, recovery, and SELinux enforcing mode.
