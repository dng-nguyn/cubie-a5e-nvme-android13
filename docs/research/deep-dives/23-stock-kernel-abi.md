# Stock Kernel ABI Reproduction — Cubie A5E (A527 / sun55iw3p1), 5.15.119-aiot-t527-android13-v1.0

Date: 2026-12-19
Scope: offline build and binary verification only. No bootloader unlock, no raw secure-storage edit, no microSD/SPI/NVMe write, no board reboot, and no contact with `192.168.1.8`.

Artifacts: `research/artifacts/stock-abi/` (`baseline/`, `legacy-phy/`, `dw-host/`, `tools/`, `hashes.txt`, `toolchain.txt`, `source-files-used.sha256`).
New patches: `patches/android/option-a-v2/stock-abi/`.
Existing patches reused: `patches/android/option-a-v2/phy-inno-a527-0c94.patch`, `pcie-dw-sunxi-515-backport.patch`, `board-dts-pcie.patch`, `board-dts-pcie-dw.patch`.

## 1. Answer in one page

**Is the stock ABI reproduced?**

| Level | Result | Evidence |
|---|---|---|
| Vermagic / UTS release | **YES, exact** | `include/generated/utsrelease.h` = `"5.15.119-aiot-t527-android13-v1.0"` (no `+`); all 72 ramdisk and 154 vendor_dlkm stock modules report vermagic `5.15.119-aiot-t527-android13-v1.0 SMP preempt mod_unload modversions aarch64` |
| `module_layout` CRC | **YES, exact** | `0x0222dd63` in `vmlinux.symvers` and `Module.symvers` for baseline, legacy-PHY and DW-host kernels; all 72 + 154 stock modules require `0222dd63` |
| All imported-symbol CRCs | **PARTIAL** | 59/72 ramdisk modules and 123/154 vendor_dlkm modules have every imported symbol CRC equal. 13 ramdisk modules (47 symbols) and 31 vendor_dlkm modules (62 symbols + 12 missing) fail. `mali_kbase.ko` passes completely. |
| Hardware load of stock modules | **NOT TESTED** | Offline constraint; no board boot was performed. |

**Does the final Android + GPU/TFT load the stock vendor modules? Not with the stock module files alone.**
- `mali_kbase.ko` (GPU/TFT) is fully ABI-clean: exact vermagic, `module_layout 0222dd63`, every imported symbol CRC matches, no missing symbol.
- Also clean: `disp.ko` (display core/panels), `fb.ko`, `sunxi_mmc_host.ko`, `sunxi-sid.ko`, `sunxi-smc.ko`, `phy-sunxi-plat.ko`, `axp2101*.ko` (regulator side), `tee.ko`/`optee.ko`, storage/MMC/etc.
- Not clean: `ccu-sun55iw3*.ko` (5 clock-controller modules), `pinctrl-sun55iw3*.ko`, `axp2101-i2c.ko`, `pmu-ext-i2c.ko`, `edp2.ko`, USB HCD family (`ehci-sunxi`, `ohci-hcd`, `ohci-sunxi`, `ohci-pci`), HDMI/audio/camera modules, `aic8800_fdrv.ko`. Because `CONFIG_MODVERSIONS=y`, the loader rejects these modules on a CRC mismatch. The early ramdisk chain includes CCU, pinctrl, AXP PMIC and PMU-ext, so a stock-only ramdisk cannot bring up Android on a rebuilt kernel.
- The clean fix is to rebuild the failing modules from the public `lichee/linux-5.15` + `bsp` source with the stock config and clang-r450784d. Those rebuilt modules then match this kernel's CRCs (not the old stock CRCs). Keeping stock modules unmodified additionally requires the missing private Allwinner `aiot` source snapshot (see §5).

## 2. Stock baseline (authoritative config, source, toolchain)

- Source: clean GitLab `lichee/linux-5.15` @ `b88490fecda6cde571e56453d5806c3a3b6eadd7` and `lichee/bsp` @ `f4a44e2c7f3c0cf8d7811c3cda9137ffbdf50911`, with `linux-5.15/bsp -> ../bsp` and `.git` dirs removed. Tree: WSL `/home/dinhcap/cubie/stock/{linux-5.15,bsp}`; out dir `/home/dinhcap/cubie/stock/out-stock` (WSL ext4; do not use `/mnt/d` because NTFS case collisions break the build).
- Stock config: live `/proc/config.gz`, saved as `patches/android/option-a-v2/module-test/live/config.txt` (214,544 B, sha256 `553015bd6ac48efc18ad861fc848e187d7bef10fd9b3109f2d10b62b14066461`), copy in `baseline/config-live-stock` and `out-stock/.config.stock`.
- Compiler string in live config: `Android (8490178, based on r450784d) clang version 14.0.6 (https://android.googlesource.com/toolchain/llvm-project 4c603efb0cca074e9238af8b4106c30add4418f6)`.
- Toolchain: AOSP `clang-r450784d` from `https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86/+archive/refs/tags/android-13.0.0_r83/clang-r450784d.tar.gz`, extracted to WSL `/home/dinhcap/cubie/toolchain/clang-r450784d`. `bin/clang` sha256 `41131b03d674645836c23635a7e2ae478bd869b3b3da98204365c06610ec5438`; `manifest_8490178.xml` sha256 `c2708b26c640ad7e32fc2b974d7e75148d2fefd5ea2a47e8a81e78bb89ac3b08` (see `toolchain.txt`).
- Exact UTS release without `+`: `.scmversion` in the kernel source root contains `-aiot-t527-android13-v1.0` (25 bytes, no newline). Stock config keeps `CONFIG_LOCALVERSION=""` and `CONFIG_LOCALVERSION_AUTO=y` unchanged.

### 2.1 Source fixes required to build under the stock config

1. `bsp/include/sunxi-sid.h`: `#if IS_ENABLED(CONFIG_AW_SID)` -> `#if IS_REACHABLE(CONFIG_AW_SID)` (avoids undefined `sunxi_sid_get_ecc_status` from built-in `pcie-sunxi-plat.c` when `CONFIG_AW_SID=m`). Does not change config or exported CRCs (`module_layout` unchanged). Saved as `patches/android/option-a-v2/stock-abi/0001-bsp-sid-reachable.patch` (sha256 `3b2e42593fe8bd2f844e32e3f1372baabdadadd01fcb5f03c3c581e2b710e2a6`).
2. Generate `bsp/include/sunxi-autogen.h` (`#define AW_BSP_VERSION "f4a44e2, <date>"`), normally produced by `mkkernel.sh`; required for module builds.

### 2.2 Exact build commands (run in WSL Debian)

```
TC=/home/dinhcap/cubie/toolchain/clang-r450784d
export PATH=$TC/bin:$PATH
export LD_LIBRARY_PATH=$TC/lib64:$LD_LIBRARY_PATH
export HOSTLDFLAGS=-fuse-ld=lld
SRC=/home/dinhcap/cubie/stock/linux-5.15
OUT=/home/dinhcap/cubie/stock/out-stock
MK="make -C $SRC O=$OUT ARCH=arm64 LLVM=1 LLVM_IAS=1 \
  CROSS_COMPILE=aarch64-linux-gnu- CC=clang HOSTCC=clang LD=ld.lld HOSTLD=ld.lld \
  NM=llvm-nm OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump READELF=llvm-readelf \
  STRIP=llvm-strip CLANG_TRIPLE=aarch64-linux-gnu- BSP_TOP=bsp/ \
  KERNEL_SRC_DIR=$SRC KERNEL_OUT_DIR=$OUT WERROR=0"
cd $SRC
./scripts/config --file $OUT/.config --file $OUT/.config -e ...   # only for DW variant, see §3.2
$MK olddefconfig
$MK -j8 Image     > $OUT/build-image.log 2>&1     # produces vmlinux.symvers
$MK -j8 modules   > $OUT/build-modules.log 2>&1   # produces full Module.symvers (158 .ko)
```

`olddefconfig` against the live config changed only non-ABI symbols (`config-olddefconfig.diff`): e.g. `CONFIG_PAHOLE_VERSION` 123 -> 130 and public-tree-only options (`CONFIG_AW_KERNEL_AOSP`, `CONFIG_NNA_VIP1`, `CONFIG_STMMAC_ETH`, `CONFIG_AW_DWMAC_SUNXI`, dynamic-debug options) that do not exist in the stock private config. Stock-only symbols absent from public source: `CONFIG_AIC_INTF_SDIO`, `CONFIG_AIC8800_BTLPM_SUPPORT`, `CONFIG_VIN_LOG`, `CONFIG_SND_SOC_SUNXI_JACK*`, `CONFIG_SND_SOC_SUNXI_PCM_HDMI`, `CONFIG_SND_SOC_SUNXI_RXSYNC`.

Build log notes: benign `WARN: resolve_btfids: unresolved symbol ...` lines; BTF/pahole 1.30 succeeded (stock used pahole 1.23).

## 3. Three kernels built (all with the exact stock ABI)

### 3.1 Baseline (stock source + stock config)
- `out-stock`: `Image` 41,933,312 B sha256 `d75c2f4aa2f5488501b7ec8cc52c733f91e23b0912dd37e3722df4f039dda17b`; `vmlinux` 511,680,608 B sha256 `8053392ae3a36bc51e00c828634daa6921492121c635ae46d3cbbdc8b6c4d198`; `System.map` sha256 `1e5cfa86182f86aa693e5d5a484ed63a2b8a7a7100a42879eb39ba66019a0a0f`; `vmlinux.symvers` 899,541 B sha256 `8a9725422cc3f122a2192d67af188d145d599206ddf8f26ccf58ae5dcd9e19d3`; `Module.symvers` 972,079 B sha256 `0ef7088af5783db7d2847ad7226ea564bedcd34fc22896ef4591f3dbe59cb6c6`; `.config` sha256 `a1d108b39d0049af68f9579f60b1f4b7659ec4ab9f89b7457db6a0c54cb82eb2`.
- 158 module `.ko` files built; `Module.symvers` contains `0x0222dd63 module_layout vmlinux EXPORT_SYMBOL`.
- Saved in `research/artifacts/stock-abi/baseline/` (Image, vmlinux.symvers, Module.symvers, System.map, config files, both logs, `abi-verify-stock-modules.txt`, `abi-verify-vendor-dlkm.txt`).

### 3.2 Legacy-PHY variant (patched `sunxi-inno-combophy.c`)
- Applied existing `patches/android/option-a-v2/phy-inno-a527-0c94.patch` (`0x0c94` present, `bsp/drivers/phy/sunxi-inno-combophy.o` compiled); same stock config and `.scmversion`; rebuilt `Image` + `modules`.
- Result: UTS exact, `module_layout` `0x0222dd63`, `vmlinux.symvers` **byte-identical** to baseline (sha256 `8a972542...9e19d3`, `diff` empty).
- `Image` sha256 `63515f7a3b573c582f82747b8473f44aabb21a4d955e7cc8a09a96eab96f495d`; `vmlinux` 511,680,736 B sha256 `73da7d91dca469d8a58cf5ec21007098e72841c367b2cedbd74d59dc4299794a`; `System.map` sha256 `5c30f82bf15bad79173f51a83d464078e9cfe4b4af333424d0b3ae95bdcd36a9`; `.config` sha256 unchanged `a1d108b3...82eb2`.
- Saved in `research/artifacts/stock-abi/legacy-phy/` (Image, vmlinux.symvers, System.map, config, build log, two DTBs + decompiled DTS, dtc logs; `vmlinux` hash in `hashes.txt` + here).

#### Legacy DTBs
- DTS tree `/home/dinhcap/cubie/stock/dts/`: `device/softwinner/a527` = copy of `device-clean` (`7f845e6`), `bsp-dts` = copy of `bsp/configs/linux-5.15`; existing `board-dts-pcie.patch` applied with `patch -p1` from the dts root (GMA340 regulators at lines 61/71).
- Boot devices: `boot_devices` is in `bsp/configs/linux-5.15/sun55iw3p1.dtsi` line 96 inside `/firmware/android`. New patches: `stock-abi/0002-bsp-dtsi-boot-devices-dual.patch` (sha256 `c35a629fb8923493cc77cfa36902d1b342b6a78c6ef783e9ff158a010f607884`) and `stock-abi/0003-bsp-dtsi-boot-devices-nvme.patch` (sha256 `f68dac6db32ec3a6d27346637bd0856b20a5e9fd200893ac9fb57c033472e6ec`).
- Compile command (per variant, after setting the desired `boot_devices` line):
```
cpp -nostdinc -I $SRC/include -I $SRC/bsp/include -I dts/bsp-dts \
  -I dts/device/softwinner/a527/configs/default \
  -I dts/device/softwinner/a527/configs/default/linux-5.15 \
  -undef -D__DTS__ -x assembler-with-cpp -o /tmp/board.dts.tmp \
  dts/device/softwinner/a527/configs/radxa_a5e/linux-5.15/board.dts
dtc -O dtb -o <out>.dtb -W no-unit_address_vs_reg -W no-unit_address_format \
  -W no-unique_unit_address -W no-graph_child_address -W no-simple_bus_reg -b 0 -@ \
  -i dts/device/softwinner/a527/configs/default/linux-5.15 /tmp/board.dts.tmp
```
- Legacy-PHY DTBs (`legacy-phy/`), dtc 1.7.2, no dtc warnings:
  - `sunxi-dtb-legacy-phy-dual.dtb`: 139,510 B, sha256 `a370f4d9951bfda35d3ebf1ea89b31216cdec7f881104edf0d57046574e3e29d`; `fdtget /firmware/android boot_devices` = `soc@3000000/4020000.sdmmc,soc@3000000/4022000.sdmmc,soc@3000000/4800000.pcie`.
  - `sunxi-dtb-legacy-phy-nvme.dtb`: 139,458 B, sha256 `45d48378eb47456f08563ca0047bb0e10e36b75e0e98e62e18cdd1c9820c24d3`; `boot_devices` = `soc@3000000/4800000.pcie`.
  - Both: `/soc@3000000/pcie@4800000` status `okay`, reset-gpios `<0x29 0x07 0x0b 0x00>` (PH11 active-high for legacy), `gma340-oe`/`gma340-pcie` regulator nodes present, combophy link present. Both DTB hashes are byte-identical to P3's `boot-devices-fix/` DTBs.

### 3.3 DW-host variant (6.6 `pcie-dw-sunxi` backport + PHY fix)
- Applied existing `pcie-dw-sunxi-515-backport.patch` to `bsp` (`drivers/Kconfig`, `drivers/Makefile`, `drivers/pci/...`, adds `drivers/pci/controller/dwc/pcie-dw-sunxi.c/.h`, sha256 source `b1542bedf74decd77e0f8f23797846ce7adc69a8ee6b68d5588a96e455a81bfd`). Kept the legacy PHY patch.
- Config changes on top of stock:
```
./scripts/config --file $OUT/.config -d AW_PCIE_RC -e AW_PCIE_NONE \
  -e PCIE_DW_SUNXI_HOST -e PHY_SUNXI_PLAT -e AW_INNO_COMBOPHY
$MK olddefconfig
```
  Result: `AW_PCIE_RC` absent, `AW_PCIE_NONE=y`, `PCIE_DW_SUNXI_HOST=y`, `AW_INNO_COMBOPHY=y`, `PHY_SUNXI_PLAT=m`, `AW_SID=m`, `AW_SMC=m` (SID/SMC/PHY platform stay modules, so the stock module set stays valid).
- Build: `$MK -j8 Image` completed. `CC bsp/drivers/pci/controller/dwc/pcie-dw-sunxi.o` in log; symbols `sunxi_pcie_probe`, `sunxi_pcie_link_up`, `sunxi_pcie_start_link`, `sunxi_pcie_host_init` in `System.map`.
- ABI: UTS exact; `module_layout` `0x0222dd63`. `vmlinux.symvers` 14,958 exports vs baseline 14,976: 18 `sunxi_pcie_*` legacy-driver exports removed, 0 added, **0 CRC changes on the 14,958 common exports** (`dw-host/exports-compare.txt`). No stock module imports those 18 symbols. `combined.symvers` = DW vmlinux exports + baseline module-only exports; verification with it gives identical results to baseline (59/72, 123/154).
- Hashes: `Image` 41,933,312 B sha256 `f1a6a427391a84da786dd8d96b8fefb3a1721021c857e024fbed2bb9fcef8fb4`; `vmlinux` 511,066,656 B sha256 `6a046d220f5d881aa8d6469607fb1819bef235928804d63592425e6650700397`; `System.map` sha256 `fe160a6fda339056c400fbe2a1456b74e601810bd5acc5cccbfad76b371cee18`; `vmlinux.symvers` sha256 `6f87eb95cce862d5b093a9a4bce8eb1d532396cdca08662e8213025c6479c63c`; `.config` sha256 `c9cd6664e301fb8e155fc16a848b0e0b220f685727138ac5aca60bcf6b8528fc`; `config-diff-vs-stock.txt` (olddefconfig deltas + the PCIe switch).
- Saved in `research/artifacts/stock-abi/dw-host/` (Image, vmlinux.symvers, combined.symvers, System.map, config, build/olddefconfig logs, exports-compare, abi verify files, two DTBs + DTS + dtc logs).

#### DW DTBs
- Reset `dts/device/softwinner/a527` from `device-clean`; applied existing `board-dts-pcie-dw.patch` with `patch -p1` (6-region `reg-names = "dbi","dbi2","atu","dma","app","config"`; `reset-gpios = <&pio PH 11 GPIO_ACTIVE_LOW>`).
- Same cpp/dtc command as §3.2 with the DW board DTS and §3.2 & 3.3 boot_devices patches:
  - `sunxi-dtb-dw-host-dual.dtb`: 139,864 B, sha256 `85f25e0dd1ad6612d5b8735580fed215eb51ebdd8091c5dbe3321dbcc77dcca5`; `boot_devices` = dual string; pcie status `okay`; reset-gpios `<0x29 0x07 0x0b 0x01>` (active-low).
  - `sunxi-dtb-dw-host-nvme.dtb`: 139,812 B, sha256 `898fb27d728b9d7503a4d5c95e57239c3eab86813bba4c34da2147058e4ee11d`; `boot_devices` = `soc@3000000/4800000.pcie`.
  - Both DTB hashes are byte-identical to P3's `boot-devices-fix/` DTBs.

## 4. CRC comparison table (`tools/verify_abi.py`)

`tools/verify_abi.py` reads each stock `.ko` ELF: `.modinfo` vermagic, `__versions` imported-symbol CRCs, and checks `module_layout` plus every imported symbol against a `symvers` file. Inputs: 72 `.ko` from stock `vendor_ramdisk00` (P0 extraction, `/home/dinhcap/cubie/audit/vramdisk`), 154 `.ko` from stock `vendor_dlkm_a` (EROFS from `super.img`, `/tmp/vendor_dlkm_root/lib/modules`, incl. `mali_kbase.ko`).

| Item | Stock modules require | Baseline kernel | Legacy-PHY kernel | DW-host kernel |
|---|---|---|---|---|
| Vermagic | `5.15.119-aiot-t527-android13-v1.0 SMP preempt mod_unload modversions aarch64` | exact | exact | exact |
| `module_layout` | `0x0222dd63` | `0x0222dd63` | `0x0222dd63` | `0x0222dd63` |
| Ramdisk modules: all symbol CRCs OK | 72/72 required | 59 OK / 13 BAD | 59 OK / 13 BAD (same `vmlinux.symvers`) | 59 OK / 13 BAD |
| Vendor_dlkm modules: all symbol CRCs OK | 154/154 required | 123 OK / 31 BAD | 123 OK / 31 BAD | 123 OK / 31 BAD |
| `mali_kbase.ko` (GPU/TFT) | all OK | **OK** | **OK** | **OK** |
| `disp.ko`, `fb.ko`, `sunxi-sid.ko`, `sunxi-mm` family | all OK | **OK** | **OK** | **OK** |
| Ramdisk mismatched symbol CRCs / missing | — | 47 / 2 | 47 / 2 | 47 / 2 |
| Vendor_dlkm mismatched symbol CRCs / missing | — | 62 / 12 | 62 / 12 | 62 / 12 |

`mali_kbase.ko`: sha256 `ba80a4a76b3c591ee02edbb710680f33136bc12a903ac99b589fd9117f822941`, depends `sunxi-sid`, vermagic exact, `module_layout 0222dd63`, 0 mismatches in both baseline and DW-host verification.

### 4.1 Failing stock modules

Ramdisk (13):
- USB HCD/standby family: `ehci-sunxi.ko`, `ohci-sunxi.ko` (missing `hci_thread_suspend_flag`, `sunxi_hci_set_vbus`; CRC mismatch `ehci_resume/suspend`, `ohci_resume/suspend`, `enter_usb_standby`, `exit_usb_standby`, `exit_sunxi_hci`); `ohci-hcd.ko` (`usb_hcd_*` 6 symbols CRC mismatch; same in `ohci-pci.ko` in vendor_dlkm).
- Clock: `ccu-sun55iw3.ko`, `ccu-sun55iw3-displl.ko`, `ccu-sun55iw3-mcu.ko`, `ccu-sun55iw3-r.ko`, `ccu-sun55iw3-rtc.ko` (`ccu_mux_ops`, `ccu_gate_ops`, `ccu_div_ops`, `ccu_mp_ops`, `ccu_nm_ops`, `ccu_mult_ops`, `sunxi_ccu_probe`, `sunxi_ccu_sleep_init`, `ccu_pll_notifier_register`, `ccu_helper_wait_for_clear`).
- PMIC/pinctrl: `axp2101-i2c.ko` (`axp20x_device_probe/remove/shutdown`, `axp20x_match_device`); `pmu-ext-i2c.ko` (`pmu_ext_*`); `pinctrl-sun55iw3.ko` (`sunxi_bsp_pinctrl_init_with_variant`, `sunxi_pinctrl_hw_info`); `pinctrl-sun55iw3-r.ko`.
- Display bridge: `edp2.ko` (`sunxi_disp_get_edp_ops`, `disp_set_edp_func`).

Vendor_dlkm (31): same 13 (present in both sets) plus `aic8800_fdrv.ko` (missing `aicbsp_*` 4 symbols), camera sensors (`gc02m2_mipi`, `gc05a2_mipi`, `imx219`, `imx319_mipi`, `lt7911d_mipi`, `ov5648_mipi`, `s5k5e8`, `vin_v4l2`: `to_state`, `sd_to_modules`), `hdmi20.ko` (`disp_set_hdmi_func`), audio (`snd_soc_sunxi_aaudio/codec_hdmi/i2s/internal_codec/machine/owa/pcm_hdmi`: missing `snd_sunxi_dump_register/unregister` and CRC mismatches `snd_sunxi_dma_platform_*`, `snd_sunxi_hdmi_*`, `snd_sunxi_pa_pin_*`, `snd_sunxi_echo_reg`, `snd_sunxi_save_reg`), `ohci-pci.ko`.

## 5. Why exact all-symbol reproduction fails (blocker detail)

- The only public ref in both repos is `a733-radxa-v1.0` at commit `b88490f` / `f4a44e2` (public branch tip dated 2026-12-08). The stock kernel was built 2025-01-14 (`yw@mrs-avril #2`); no public `aiot` branch or matching commit exists.
- The stock live config references Kconfig symbols that are absent from the public source (`CONFIG_AIC_INTF_SDIO`, `CONFIG_AIC8800_BTLPM_SUPPORT`, `CONFIG_VIN_LOG`, `CONFIG_SND_SOC_SUNXI_JACK*`, `CONFIG_SND_SOC_SUNXI_PCM_HDMI`, `CONFIG_SND_SOC_SUNXI_RXSYNC`), while the public source adds newer symbols (`CONFIG_AW_KERNEL_AOSP`, `CONFIG_NNA_VIP1`, `CONFIG_STMMAC_ETH`, `CONFIG_AW_DWMAC_SUNXI`, dynamic-debug options). This proves the stock kernel was built from a different, private Allwinner `aiot` source snapshot.
- The CRC differences are confined to specific struct/type changes in exported APIs (USB HCD/standby, CCU ops, AXP20x core, PMU-ext, pinctrl, disp/eDP/HDMI, audio, V4L2 sensor ops). `module_layout` and 14,958+ core exports are identical, including all of `mali_kbase.ko`'s imports.
- Not available offline: the private stock source snapshot, its git commit/key, or the private build recipe. `CONFIG_ANDROID_KABI_RESERVE=y` matches in both configs and does not explain the deltas. A genksyms/KABI-off experiment was inconclusive and is not used as evidence.
- Hardware load verification was not possible under the offline constraint. All checks above are ELF/CRC/vermagic-based.

## 6. Artifacts and hashes

Full file manifest: `research/artifacts/stock-abi/hashes.txt` (44 files, sha256). Key entries:

| File | Size (B) | SHA-256 |
|---|---|---|
| `baseline/Image-5.15.119-aiot-t527-android13-v1.0` | 41,933,312 | `d75c2f4aa2f5488501b7ec8cc52c733f91e23b0912dd37e3722df4f039dda17b` |
| `baseline/vmlinux.symvers` | 899,541 | `8a9725422cc3f122a2192d67af188d145d599206ddf8f26ccf58ae5dcd9e19d3` |
| `baseline/Module.symvers` | 972,079 | `0ef7088af5783db7d2847ad7226ea564bedcd34fc22896ef4591f3dbe59cb6c6` |
| `baseline/System.map` | 11,064,005 | `1e5cfa86182f86aa693e5d5a484ed63a2b8a7a7100a42879eb39ba66019a0a0f` |
| `baseline/config` | 217,677 | `a1d108b39d0049af68f9579f60b1f4b7659ec4ab9f89b7457db6a0c54cb82eb2` |
| `baseline/config-live-stock` | 214,544 | `553015bd6ac48efc18ad861fc848e187d7bef10fd9b3109f2d10b62b14066461` |
| `legacy-phy/Image-...-legacy-phy` | 41,933,312 | `63515f7a3b573c582f82747b8473f44aabb21a4d955e7cc8a09a96eab96f495d` |
| `legacy-phy/vmlinux.symvers` | 899,541 | `8a9725422cc3f122a2192d67af188d145d599206ddf8f26ccf58ae5dcd9e19d3` |
| `legacy-phy/sunxi-dtb-legacy-phy-dual.dtb` | 139,510 | `a370f4d9951bfda35d3ebf1ea89b31216cdec7f881104edf0d57046574e3e29d` |
| `legacy-phy/sunxi-dtb-legacy-phy-nvme.dtb` | 139,458 | `45d48378eb47456f08563ca0047bb0e10e36b75e0e98e62e18cdd1c9820c24d3` |
| `dw-host/Image-...-dw-host` | 41,933,312 | `f1a6a427391a84da786dd8d96b8fefb3a1721021c857e024fbed2bb9fcef8fb4` |
| `dw-host/vmlinux.symvers` | 898,404 | `6f87eb95cce862d5b093a9a4bce8eb1d532396cdca08662e8213025c6479c63c` |
| `dw-host/sunxi-dtb-dw-host-dual.dtb` | 139,864 | `85f25e0dd1ad6612d5b8735580fed215eb51ebdd8091c5dbe3321dbcc77dcca5` |
| `dw-host/sunxi-dtb-dw-host-nvme.dtb` | 139,812 | `898fb27d728b9d7503a4d5c95e57239c3eab86813bba4c34da2147058e4ee11d` |

vmlinux hashes (not copied to artifacts due to size): baseline 511,680,608 B `8053392ae3a36bc51e00c828634daa6921492121c635ae46d3cbbdc8b6c4d198`; legacy-PHY 511,680,736 B `73da7d91dca469d8a58cf5ec21007098e72841c367b2cedbd74d59dc4299794a`; DW-host 511,066,656 B `6a046d220f5d881aa8d6469607fb1819bef235928804d63592425e6650700397`.

Patches in `patches/android/option-a-v2/stock-abi/`:
- `0001-bsp-sid-reachable.patch` `3b2e42593fe8bd2f844e32e3f1372baabdadadd01fcb5f03c3c581e2b710e2a6`
- `0002-bsp-dtsi-boot-devices-dual.patch` `c35a629fb8923493cc77cfa36902d1b342b6a78c6ef783e9ff158a010f607884`
- `0003-bsp-dtsi-boot-devices-nvme.patch` `f68dac6db32ec3a6d27346637bd0856b20a5e9fd200893ac9fb57c033472e6ec`

## 7. Next steps

1. On a disposable test medium with the stock-ABI DW-host (or legacy-PHY) kernel + DTB, load the stock `vendor_dlkm` `mali_kbase.ko` and check `dmesg` — this is the hardware confirmation that was not possible offline.
2. For a full Android boot, rebuild the 13 ramdisk and 31 vendor_dlkm failing modules from the public source with this stock config + clang-r450784d (they will then match this kernel's CRCs), or obtain the private `aiot` source snapshot to reproduce the remaining stock CRCs exactly.
3. Keep `research/17-*` and `diag-ramdisk` artifacts unchanged (different toolchain/vermagic `5.15.119-gb88490fecda6`, GCC 14). Those diagnostic images are separate from these stock-ABI artifacts.
