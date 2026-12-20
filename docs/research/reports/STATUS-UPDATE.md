# Cubie A5E — NVMe Android 13 Boot: Status Update

**Date:** 2026-12-19
**Goal:** boot Android 13 on Radxa Cubie A5E (Allwinner A527 / sun55iw3p1) from NVMe.
**Status:** PAUSED for parent-planner consultation. No final NVMe boot yet. No SPI flash, no SSD format, slot A intact, Android can still boot from microSD. **P0 offline module compatibility is now resolved: matching modules + minimal diagnostic ramdisk/slot-B v2 images are built and verified (no hardware boot yet); see §13.**
**P2 pass (2026-12-19, offline/read-only):** image completeness verified; live `super` has empty logical B records, experimental `vbmeta_b` is missing both chains and all 5 hashtrees, complete unsigned `vbmeta_a` + NVMe manifest + boot_devices-fixed vendor_boot images were built. See §11 and `research/19-nvme-image-completeness.md`. No device writes/reboot/unlock were performed.

---

## 1. Executive summary

We are much closer than at the start, but **not booting from NVMe yet**. The path to the goal is now clear:

1. **Root cause of Android not enumerating the NVMe SSD was found and confirmed live.**
   Android's 5.15 device tree was missing the GMA340/USB3-mux fixes present in the working Armbian DT. We confirmed this from live `/proc/device-tree`.
2. **The DTS fix was tested live via a DTBO overlay.** The mux was correctly fixed, but NVMe still did not enumerate: the **legacy Allwinner 5.15 PCIe driver (`CONFIG_AW_PCIE_RC`) cannot train the A527 link**, even with the mux, reset, clocks, supplies, and USB3 disable all correct.
3. **A working newer driver exists and was built.** Radxa's 6.6 `PCIE_DW_SUNXI_HOST` driver was backported to 5.15 and produced a new `bImage` + DTB. A second `bImage` includes the 6.6 PHY register fix (`writel(0x18, phy_clk+0x0c94)`). These are **built but not yet booted** on hardware.
4. **The remaining gate is loading a test kernel — unlock is NOT required.** Offline boot-policy audit `research/18-boot-policy.md`: shipped U-Boot `2018.07-00005-g63500d6` reports `secure enable bit: 0`, so `gd->securemode == 0` and `sunxi_android_boot()` takes the non-secure branch. That branch only reads the three `vbmeta` headers to append `androidboot.vbmeta.*` / `veritymode` bootargs and **ignores the result**; it never calls `sunxi_verify_os()` / `verify_image_by_vbmeta()` and always returns 0. Unsigned/modified kernel, DTB and ramdisk images are therefore accepted by U-Boot; the earlier "unlock first" conclusion came from the secure-mode branch. `boot_b`/`vendor_boot_b`/`init_boot_b`/`dtbo_b`/`vbmeta_b` are still empty and must be populated on a disposable test medium. Runtime kernel modules are still blocked by vermagic/CFI/modversions and need a matched kernel+modules+diagnostic ramdisk. Android userspace dm-verity with the unsigned 4-descriptor `vbmeta_b` remains a separate gate.
5. **Fastboot gadget is now reachable only through a custom WinUSB client** (`VID_1F3A/PID_1010` "sunxi"); `fastboot.exe` does not see it. A minimal Python client (`scripts/fastboot_winusb.py`) was written at 00:56 and the board was put into fastboot at 00:59. **At pause time the board appears to still be sitting in the U-Boot fastboot gadget (`USB\VID_1F3A&PID_1010`) with ADB offline.** No unlock was sent — and `research/18-boot-policy.md` confirms unlock is not needed for kernel loading.

Everything flows into three remaining steps: **prepare disposable test slot images/ramdisk (no unlock required) → boot test kernel → confirm NVMe; then build & flash final SPI + NVMe image.**

---

## 2. What was achieved (with evidence)

### 2.1 Hardware baseline
- Board = Radxa Cubie A5E, A527, 16 MiB SPI NOR, 14.4 GiB microSD (`mmcblk0`, 27 partitions), **no eMMC populated** (`mmc1`/`4022000.sdmmc` times out -> Option B eMMC bootstrap is impossible on this unit).
- Target SSD: **Samsung PM991/PM991a-class, PCIe 3.0 x4 (board is x1), 128 GB (120/128 GB)**, runs hot with no power-management once powered (PL11 on) and not enumerated; works fine in **Armbian/Linux** on the same board.
- OTG/power: USB-C OTG data is VID `1F3A:4EE7` ("Radxa A5") in Android. Host-only USB power is insufficient (board shut down: `sys.powerctl=shutdown,battery`). The user has since connected adequate power and OTG.
- Serial console: **COM7 @ 115200 8N1** is a full Android shell + UART log. Helper: `scripts/serial_exec.ps1` (locks COM7). WSL has the toolchain and full longan tree at `~/cubie/longan`.

### 2.2 OP-TEE / encryption — FINAL CORRECTION
Contrary to the earlier report, the live firmware does **not** run OP-TEE:
- `ro.boot.secure_os_exist=0`; kernel: `AW_keymint_2 : no optee, use software keymint`; `android.hardware.gatekeeper@1.0-service-aw: no optee, use soft gatekeeper`; `TEEC error 0xffff0008`; `tee_supplicant` fails to find TEE.
- FBE + metadata encryption still work: `ro.crypto.state=encrypted`, `ro.crypto.type=file`, `metadata.enabled=true`, `/data` F2FS on `dm-7`, key dir `/metadata/vold/metadata_encryption`.
- A527 `optee_sun55iw3p1.bin` is REE-FS only (no RPMB FS) — even if OP-TEE were enabled later, no eMMC/RPMB dependency exists.
- **Decision:** first implementation targets the working **software KeyMint/Gatekeeper** baseline. OP-TEE / hardware-backed keymaster is a later optional milestone, not a boot requirement.

### 2.3 Android root cause of NVMe not enumerating — CONFIRMED
Live `/proc/device-tree` (logs: `logs/live-baseline-ssd-pm991a-09-dt-confirm.txt`, `-10-usb3.txt`, `logs/live-dt-pcie-verify.txt`):
- Legacy `mac340` regulator node (not `gma340_oe`/`gma340_pcie`).
- PB6/PB7 wired to **`r_pio`** (phandle 0x33), **both ACTIVE_HIGH** (PB7 OE must be ACTIVE_LOW, PB6 select must be main `pio` ACTIVE_HIGH).
- Kernel: `get gma340-oe is fail, 22`, `get gma340-sel is fail, 22`.
- `usbc2`, `xhci2`, `u2phy` all `okay`; `xhci2` shares `combophy` with PCIe.
- `combophy` missing `resets = <&ccu RST_BUS_PCIE_USB3>`; `pcie1v8-supply` missing.
- PH11/PH12 active-high, `num-lanes=1`, `max-link-speed=2` were already correct.
- With the empty slot this gave the earlier `PCIe link failure !` / `Speed change timeout` (expected with no SSD).

### 2.4 DTBO live tests (stage matrix)
DTBO test artifacts: `patches/android/option-a-v2/dtbo-test/` (noop + pcie-gma340 overlay, `dtbo-test.img`, `README.md`).
Backups: `dtbo_a` live SHA-256 `6d4ab22f96f2a12eabc0650a781847601b1193082098b263d1d16cd906e78721` (host + `/sdcard`, `dtbo_b` too).

| Stage | Change | Android boot | PCIe |
|---|---|---|---|
| 1 | noop dtbo_a | **PASS** | (no change) |
| 2 | full mux fix, PH11 active-high | incomplete/hang | FAIL: `inno-combphy: unknown version number, Sub System Version: 0x0`, `PCIe link failure`, `Speed change timeout`, Gen1 |
| 3 | full overlay + PH11 **active-low** | PASS | FAIL (same) |
| 4 | minimal mux + USB3-off only | PASS | FAIL (same) |
| 5 | full + combophy clocks + `reset-names` | PASS | FAIL (same); `combphy0/1` 1.188 GHz enable count 0 |

Key conclusions:
- **AVB/U-Boot does NOT reject modified `dtbo_a`** (Stage 1 passed). UART restore of `dtbo_a` works and was proven.
- GMA340/mux fix is **necessary but not sufficient**.
- `Sub System Version: 0x0` is **not** the real failure (6.6 prints it too). Real PHY delta in Radxa BSP v1.4.9 is `writel(0x18, phy_clk + 0x0c94)` + 5 ms delays in `combo_phy_mode_set()`, absent in 5.15.
- Legacy driver on 5.15: `CONFIG_AW_PCIE_RC=y` (binds, cannot train), `CONFIG_PCIE_DW=y`, `PCIE_DW_HOST=y`, `PCIE_DW_PLAT=y`, no `PCIE_DW_PLAT_HOST`, no `PCIE_DW_SUNXI_HOST`. Working Armbian/6.6 uses `CONFIG_PCIE_DW_SUNXI_HOST=y` and (6.6) PH11 active-low (5.15 legacy driver uses active-high).

### 2.5 Kernel builds — DONE (not yet booted)
Full longan components found publicly on GitLab `aw_android13`/`aw_android131`: kernel `lichee/linux-5.15` @ `b88490f` (5.15.119), BSP `f4a44e2`, build scripts `ac10c16`, device config `7f845e6`; assembled in WSL `~/cubie/longan`. Full AOSP single tree is not public; direct `make Image` works.
Artifacts in `research/artifacts/`:
- `bImage-a527-radxa-a5e-legacy-phy` — `ba45a93e…95ddcb` (PHY register fix only, legacy `AW_PCIE_RC`).
- `bImage-a527-radxa-a5e-dw-host` — `a81482c8…617804f` (6.6 `pcie-dw-sunxi.c` backport + active-low PH11 + 6-region DTS).
- matching `sunxi-dtb-legacy-phy.dtb`, `sunxi-dtb-dw-host.dtb`.
Patches in `patches/android/option-a-v2/`; reports `research/10-android-tree-availability.md`, `research/11-pcie-driver-backport.md`.

### 2.6 Boot image repack + slot-B test images — DONE (not flashed)
- Live layout: `boot_a` = boot header v4, raw ARM64 kernel 42,392,064 B, empty ramdisk; **DTB lives in `vendor_boot_a`**; generic ramdisk in `init_boot_a`; `dtbo_a` = 3-entry dt_table.
- Repacking stock `boot_a`/`vendor_boot_a` reproduced both live images **byte-for-byte**.
- Built in `patches/android/option-a-v2/slot-b-test/`:
  - `boot_b-legacy-phy.img`, `vendor_boot_b-legacy-phy.img`
  - `boot_b-dw-host.img`, `vendor_boot_b-dw-host.img`
  - `init_boot_b-stock.img`, `dtbo_b-stock.img`
  - unsigned `vbmeta_b-*` (untrusted; hash footers recomputed, Algorithm NONE, pass `avbtool verify_image`)
- **Slot B is NOT provisioned (and not all zero — P2 correction).** Headers are absent (first 4 MiB zero), but `boot_b`, `vendor_boot_b`, `init_boot_b` retain partial byte-identical remnants of stock slot-A images (including AVB0/AVBf fragments); `dtbo_b`, `vbmeta_b`, `vbmeta_system_b`, `vbmeta_vendor_b` are all zero. They are invalid boot images and must not be copied. `misc` A/B metadata decoded in P2: `bootloader_control` at 0x800, slot suffix `a`, slot bytes `9f 00 7f 00`, CRC `0x0296fd7c` valid → slot A prio 15/tries 1/successful 1; slot B prio 0/tries 0/successful 0; slot index 2 (unused) `0x7f` = prio 15/tries 7/successful 0 (earlier report misread this as slot B). To boot B, its partitions and `misc` metadata must be populated/selected on the test medium.
- `vbmeta_a` is signed with a non-AOSP vendor key (SHA-1 `4728165b…`); private key not available, so a trusted `vbmeta_b` cannot be created. **Correction (see `research/18-boot-policy.md`):** on this build `secure enable bit: 0` → `gd->securemode == 0`, so U-Boot runs the non-secure branch and does **not** AVB-check `boot_b`/`vendor_boot_b`/`dtbo_b`; the red-warning + 30 s + shutdown path at `sunxi_android_boot.c:194-204` applies only to secure-mode locked devices (`gd->securemode != 0`). Unlock is not needed for U-Boot to accept the unsigned slot-B test images. Android 13 userspace's own dm-verity/AVB handling with an unsigned 4-descriptor `vbmeta_b` is a separate matter.
- **Runtime kernel modules are not viable**: built `.ko` have vermagic `…v1.0+` vs live `…v1.0`, `module_layout` CRC mismatch (`0xc0bef431` vs `0x0222dd63`), `CONFIG_MODVERSIONS=y`, `CONFIG_CFI_CLANG=y`, `CONFIG_SHADOW_CALL_STACK=y`, no `/dev/mem`. No insmod attempted.

### 2.7 Bootloader unlock audit
Report `research/12-uboot-unlock-audit.md`:
- Active fastboot is `cmd/cmd_fastboot.c` → `drivers/sunxi_usb/usb_fastboot.c`.
- **Only `fastboot oem unlock` is implemented**, only in secure mode (`gd->securemode != 0`), no token/signature; checks FRP byte, writes `fastboot_status_flag="unlocked"` + `device_unlock="unlocked"` to **secure storage** (microSD reserved area), then `sunxi_oem_op_lock()`.
- `fastboot flashing unlock` is **broken** (dispatcher drops first 4 chars -> "hing unlock"). `oem device-info`, `getvar unlocked` unsupported.
- `fastboot boot` expects a legacy uImage (`IH_MAGIC` at offset 2048), not an Android `boot.img`.
- Unlock erase targets `CONFIG_LAST_PARTITION_NAME` (`UDISK`) first 16 MiB + `metadata` — not full Android `userdata`.
- Secure storage on microSD: reserved area sectors 12288–12799 (256 KiB, 31 slots); live card has valid map at `0x600000` with only `kRkpCsr:3176` item; **no** `fastboot_status_flag`/`device_unlock` yet. Item size is **3176 B**, not the public tool's 3996 B — public `unlock-bootloader.py` would write invalid entries. Exact offsets for new items are in `research/13-secure-storage-unlock.md` (map sector 12288/12296, flags at 12320/12328 and 12336/12344).
- **Corrected by `research/18-boot-policy.md`:** live `secure enable bit: 0` gives `gd->securemode == 0` from hardware at runtime (regardless of the compile-time `CONFIG_SUNXI_SECURE_BOOT` setting). In the non-secure branch the shipped U-Boot only appends vbmeta reporting bootargs and ignores verification, so a raw unlock flag would only change `androidboot.vbmeta.device_state=unlocked` and is **not required** to load a test kernel. `fastboot oem unlock` is a no-op failure in normal mode (`the system is normal` → `FAILthe requst is invalid`). Keep secure storage and lock flags untouched. The orange/red AVB warning paths would require a secure-mode device (`gd->securemode != 0`).

### 2.8 Fastboot gadget & current live state (IMPORTANT)
- `adb reboot bootloader` UART shows: `sunxi_fastboot_init … usb init ok … sunxi_usb_fastboot_status=0` and then fastboot USB enumeration.
- **Windows sees the fastboot gadget as `USB\VID_1F3A&PID_1010` ("sunxi"), class USBDevice.** `fastboot.exe` does **not** list it, even with WinUSB binding. A custom Python client `scripts/fastboot_winusb.py` was written to talk to the WinUSB handle directly (`getvar:product`, `getvar:secure`, `getvar:unlocked`, `oem ...`).
- Logs: `logs/uart-fastboot-fresh-20261219.txt` (00:59), `logs/live-fastboot-visibility-03-20261219-003458.txt` (shows new PnP `VID_1F3A&PID_1010` at 00:35:22, then no fastboot device for fastboot.exe), `logs/live-fastboot-otg-prestate-20261219.txt`.
- **At the moment work was paused:** PnP still shows `USB\VID_1F3A&PID_1010` (sunxi) present; ADB `192.168.1.209:5555` is **offline**, ping fails, COM7 exists. So the board is most likely **sitting in the U-Boot fastboot gadget right now** (or the PnP entry is stale from the 00:59 bootloader attempt). The `fastboot_winusb.py` client has not yet been run against it (no log shows getvar output). **Do not send `oem unlock`:** it fails in normal mode and is unnecessary for kernel loading. If fastboot transport is wanted later, use `getvar` only for diagnostics; `research/18-boot-policy.md` explains the non-secure policy.

### 2.9 U-Boot / SPI package status
- Patched U-Boot builds cleanly in WSL: production and diagnostic microSD-variant both **508,050 B** (SHA-256 `79efe2a1…da9b` and `34d0dd06…4424`). Prior 507,618 B was not reproduced (clean minimal board DTS 507,642 B pre-durability).
- Patch set `patches/uboot/`: `0001` (NVMe backend, AW_BLK, A527 PCIe/INNO PHY, DTS nodes, bootargs, quiesce), `0002` (device uboot-board pcie enable), `0003` (diagnostic NVMe from microSD), `0004` (NVMe flush/durability + bounded erase).
- SPI candidate (not final): `images/spinor-candidate/cubie-a5e-spinor-candidate.img` (16 MiB, `aacc2604…6873`), TOC1 955,392 B / limit 966,656 B (11,264 B headroom), boot0 61,440 B / 63,488 limit, original BL31/SCP/DTB, **no OP-TEE**, GPT cleaned to boot-resource+env. **Its env is still the old reference microSD/NAND env and is not NVMe-bootable yet.**
- New `images/nvme-boot/env-nvme.txt` + `env.fex` were just produced (00:58–00:59): `nor_root=/dev/nvme0n1`, `setargs_nor` with `force_normal_boot=1`, `slot_suffix=_a`, `bootcmd=run setargs_nor boot_normal`, `ab_partition_list=…init_boot`. Built by the cancelled U-Boot worker, not yet reviewed/validated.

### 2.10 Android NVMe disk image
- Generator `scripts/mk_android_nvme_img.py` + validators (`validate_android_gpt.py`, `validate_spi_image.py`) exist and pass dry-run/synthetic tests (128 GB profile: 250,000,000×512B, `userdata` 115.194 GiB last, 512e only, 4Kn rejected). Reports: `research/08-image-tooling.md`. P2 fixed `image_common.py`/`mk_android_nvme_img.py` AVB endianness; real dry-run now passes AVB footer/vbmeta/hash checks.
- **P2: source partitions verified and NVMe install manifest/artifacts built; real raw NVMe image still not built.** Pulled/verified `super` (3,758,096,384 B, SHA-256 `885c2e7b…ba9d`), `boot_a`, `init_boot_a`, `vendor_boot_a`, `dtbo_a`, `vbmeta_a`, `vbmeta_system_a/vendor_a`, `misc`, etc. under `research/artifacts/p2-live/`. Built `patches/android/option-a-v2/nvme-image/`: `boot_a-{dw-host,legacy-phy}.img`, `vendor_boot_a-*-nvme.img` (bootconfig adds `androidboot.boot_devices=soc@3000000/4800000.pcie`), complete replacement `vbmeta_a-complete-unsigned-{dw-host,legacy-phy}.img` (2 chains + 15 props + 4 hashes + 3 hashtrees, all verified against stock super/test images), stock signed `vbmeta_system_a/vbmeta_vendor_a`, `init_boot_a`, `dtbo_a`, fresh `misc-fresh-slot-a.img`, and `nvme-install-manifest.json`. Full report `research/19-nvme-image-completeness.md`.
- **P2 super/vbmeta findings:** logical `system_b/vendor_b/product_b/vendor_dlkm_b/system_dlkm_b` records exist in all 3 identical super metadata slots but have **0 extents/0 bytes**; no B data. Experimental `vbmeta_b-unsigned-*` has only 4 hash descriptors + 8 props; missing both chains (`vbmeta_system` loc 1, `vbmeta_vendor` loc 2) and all 5 hashtrees (`product`, `system_dlkm`, `vendor_dlkm`, `system`, `vendor`). Stock `vbmeta_a` flags=0 (hashtree_disabled=false, verification_disabled=false), vendor key SHA-1 `4728165b…c133`, private key unavailable → complete `vbmeta_a` is Algorithm NONE, usable only with unlocked/patched U-Boot. Cleanest path is single-slot A with stock trusted super/system/vendor + new A boot/vendor_boot + complete unsigned vbmeta_a + fresh metadata/userdata/misc.
- **P2 ADB pull caveat:** first 3.5 GiB super pull had 12/896 4 MiB chunks corrupted in transit; repaired against device-side per-chunk hashes (`device-super-4m-sha256.txt`), final local SHA-256 matches device. Always verify large pulls against device-computed hashes.

### 2.11 NVMe GPT / partition sizing
- 128 GB PM991a = ~119.2 GiB / ~250M sectors; do not reuse microSD userdata (~10.46 GiB). Layout fixed partitions ≈4.0 GiB + alignment; userdata ~115 GiB.
- 512e only. 4Kn would be rejected by U-Boot backend.

---

## 3. Current live board state at pause

- Slot `_a` active; `dtbo_a` restored to original (`6d4ab22f…`); Android was last known booting from microSD before the 00:59 fastboot attempt.
- **P2 observation (2026-12-19, read-only):** board was back in Android and online over ADB on both transports (`60d7596d71054831d56` USB and `192.168.1.209:5555`, same board): `ro.boot.slot_suffix=_a`, `ro.boot.veritymode=enforcing`, `ro.boot.vbmeta.device_state=locked`. No unlock/reboot/write was done; the earlier fastboot-gadget state had cleared before P2 started.
- No SPI flash, no SSD write/format, no `vbmeta_a` change, no boot_a change.
- The offline boot-policy audit is in `research/18-boot-policy.md`; P3/P4/P5 offline packages are in §9/§10 and `research/20`, `research/21`. If fastboot transport is ever wanted, use `getvar` only for diagnostics — do **not** send `oem unlock` (it fails in normal mode and is not needed).

---

## 4. Current trajectory (the plan toward "boot from NVMe")

| Step | What | Status / next |
|---|---|---|
| A | Optional fastboot transport diagnostic (`fastboot_winusb.py getvar:...`) | Not required for kernel loading; transport still unconfirmed; **do not send `oem unlock`** |
| B | `fastboot oem unlock` | **SUPERSEDED — do not run.** In normal mode (`securemode==0`) source returns `FAILthe requst is invalid`; unlock is not a boot gate for test kernels (`research/18-boot-policy.md`) |
| C | Raw microSD secure-storage unlock per `research/13` | **DO NOT DO.** Unnecessary for kernel loading; in this build it would only change `androidboot.vbmeta.device_state=` bootarg and adds card-write risk |
| D | Load test kernel **without unlock**: on a disposable known-good microSD clone (keep original card untouched) populate slot B (`boot_b`, `vendor_boot_b` with matching test DTB + vendor ramdisk + bootconfig, `init_boot_b` diagnostic ramdisk, `dtbo_b`, optional unsigned `vbmeta_b`) and set `misc` to select B. `fastboot boot` legacy-uImage is secondary only (expects `IH_MAGIC` at offset 2048, uses the active slot's DTB, cannot load slot-B vendor_boot/init_boot) | **Next step** (offline image assembly first; no unlock; use matched kernel+modules per parent review) |
| E | Confirm NVMe enumeration (`0000:01:00.0`, `5.0 GT/s x1`, `/dev/nvme0n1`, 512-byte LBA, no gma340/link/speed-timeout logs) | pending D |
| F | Build real Android NVMe GPT image from live partitions + `sdk`/super; validate | **P2 partial:** sources verified, complete unsigned `vbmeta_a` + boot_devices vendor_boot + fresh misc + `nvme-install-manifest.json` built (`nvme-image/`); real raw `.raw` image still not built/written |
| G | Write NVMe image to PM991a; boot Android from NVMe on **microSD bootloader** first (bootstrap-only test: kernel/DTB from new bImage, root from NVMe) | pending D–F |
| H | Final microSD-free path: update SPI NOR candidate with NVMe U-Boot + new `env-nvme` (`setargs_nor`, `nor_root=/dev/nvme0n1`), verify TOC1/boot0 sizes, flash SPI (after backup/recovery check), boot with SD empty | pending G |
| I | Validate: FBE + software KeyMint persistence across reboot, TFT load, dm-verity, thermal/SMART, A/B misc writes (flush patch) | pending H |

**Blocker hierarchy right now:** (1) assemble disposable slot-B test images with a matched kernel+modules+diagnostic ramdisk (no unlock required) → (2) boot a test kernel with working PCIe → (3) NVMe enumeration → (4) build/write real NVMe image → (5) move bootloader to SPI.

---

## 5. Key decisions / corrections to carry forward

1. **No OP-TEE for first boot.** Live is software KeyMint/Gatekeeper; FBE works. Do not add OP-TEE to SPI package (couldn't fit without re-layout anyway: TOC1 headroom is only 11 KiB).
2. **Keep slot A/original SD untouched** until test path proven. Slot B is empty and must be populated; on this `secure enable bit: 0` U-Boot, the non-secure branch does **not** reject unsigned `boot_b`/`vendor_boot_b`/`dtbo_b`/`init_boot_b` images, so unlock is not required. Use a disposable known-good microSD clone/test medium per parent review, not the original card.
3. **Use `PCIE_DW_SUNXI_HOST` (6.6 backport) with PH11 active-low** if legacy PHY fix (`writel(0x18, phy_clk+0x0c94)`) still fails. Test legacy first (cheaper), then DW.
4. **AVB/dm-verity:** in this build U-Boot does not verify the kernel/boot image (`sunxi_android_boot.c:207-225`, non-secure branch), so unlock is not the enabler for kernel tests. Android userspace dm-verity with an unsigned/incomplete 4-descriptor `vbmeta_b` is a separate gate; final production can keep signed images. Unlock would only matter if the device were put into secure mode (`gd->securemode != 0`, e.g. secure bit 1 or a secure U-Boot), where the locked branch enforces `sunxi_verify_os()`/`verify_image_by_vbmeta()`.
5. **Keep microSD as bootstrap** for first NVMe-root boot test; SPI flash only after NVMe root works.
6. **SPI candidate is NOT final** — env must be replaced with `images/nvme-boot/env-nvme.txt`/`env.fex` (verify CRC & that U-Boot reads it; check `setargs_nor` + `CONFIG_LAST_PARTITION_NAME="userdata"` + `nvme0n1pN` partition naming in bootargs).
7. **Fastboot on this host requires `scripts/fastboot_winusb.py`**, not `fastboot.exe`.
8. **Allwinner secure storage item size is 3176 B** for this U-Boot — public A523-root tool's 3996-B entries are wrong for this build.
9. **NVMe install path (P2):** single-slot A only; do not use partial `vbmeta_b` or copy slot-B remnants; keep stock signed `vbmeta_system_a`/`vbmeta_vendor_a` and stock `super` (hashtrees valid); replace `vbmeta_a` with complete unsigned image only under unlocked/patched U-Boot; fresh `misc`/`metadata`/`userdata`; boot_devices single source `androidboot.boot_devices=soc@3000000/4800000.pcie` (bootconfig).

---

## 6. Files / artifacts index

- `ALL-FINDINGS.md` — earlier consolidated findings (pre-DTBO; some corrected above: OP-TEE absent, empty-slot PCIe not a fault).
- `research/02…09` — U-Boot source audit, OP-TEE storage, local images/alternatives, Android init/storage, Android AVB/bootenv, U-Boot build/package, image tooling, hardware validation plan (68 KB, includes all live test sections 9.5–9.8).
- `research/10-android-tree-availability.md`, `11-pcie-driver-backport.md`, `12-uboot-unlock-audit.md`, `13-secure-storage-unlock.md`, `18-boot-policy.md` (offline stock boot-policy reassessment: non-secure branch reports vbmeta only, does not block unsigned kernel/DTB/ramdisk, unlock not required), `19-nvme-image-completeness.md` (P2: super logical B, vbmeta coverage, complete unsigned vbmeta_a, NVMe manifest).
- `patches/uboot/` — `0001-cubie-a5e-uboot-nvme.patch`, `0002-device-uboot-board-pcie.patch`, `0003-diagnostic-nvme-from-sd.patch`, `0004-nvme-durability.patch`, `nvme_blk.c`, `README.md`.
- `patches/android/option-a-v2/` — `fstab-avb-gen.patch`, `BoardConfig.mk.patch`, `device-common.mk.patch`, `env-cfg-setargs-nor.patch`, `system-fstab.patch`, `kernel-android13_arm64_defconfig.patch`, `sepolicy-file_contexts.patch`, `board-dts-pcie.patch`, `system/fstab.sun55iw3p1`, `fallback/`, `dtbo-test/`, `slot-b-test/`, `module-test/`, `nvme-image/` (P2 complete-chain slot-A images + `nvme-install-manifest.json`), `README.md`.
- `research/artifacts/p2-live/` — P2 verified pulls (`super.img`, `misc.img`, `metadata.img`, `vbmeta_system_a/b.img`, `vbmeta_vendor_a/b.img`, etc.), `super-metadata.json/.txt`, `avb-verification.txt/.json`, device hash lists, dry-run reports `nvme-dryrun-test.*`.
- `research/artifacts/` — `bImage-*`, `sunxi-dtb-*`, schematic PDFs/text (for power path; `research/14-power-otg.md` was NOT written — worker stopped).
- `scripts/` — `serial_exec.ps1`, `fastboot_winusb.py`, `live_probe_readonly.sh`, `mk_android_nvme_img.py` (P2 AVB endianness fix), `image_common.py` (P2 fix), `validate_spi_image.py`, `validate_android_gpt.py`, `apply_uboot_integration.py`, `analyze_images_final.py`, `test_android_fstab_gen.sh`, `probe_fastboot_visibility.ps1`, `lp_metadata_dump.py`, `verify_avb_chain.py`, `make_complete_vbmeta_a.py`, `build_nvme_manifest.py`.
- `images/spinor-candidate/` — 16 MiB candidate SPI (NOT final env), `manifest.json`.
- `images/nvme-boot/` — `env-nvme.txt`, `env.fex` (new, unreviewed).
- `logs/` — all UART captures (stage1–5, restore, fastboot, unlock probes), live baselines, dtbo backups `logs/dtbo-backup-20261218/`.

---

## 7. Questions / decisions for the parent planner

1. **Unlock path priority — RESOLVED OFFLINE:** unlock is **not required** for test kernel loading; do not use `fastboot oem unlock` (no-op failure in normal mode) or raw microSD secure-storage edit. See `research/18-boot-policy.md`. Secure storage/lock flags stay untouched.
2. **Kernel test vehicle:** populate slot B (`boot_b`, `vendor_boot_b`, `init_boot_b`, `dtbo_b`, optional unsigned `vbmeta_b`) on a disposable known-good microSD clone and select B in `misc` (U-Boot accepts unsigned images without unlock; original SD untouched). `fastboot boot` legacy-uImage is secondary only (rejects standard `boot.img`; expects `IH_MAGIC` at offset 2048; uses active slot's DTB; cannot load slot-B vendor_boot/init_boot; fastboot transport unconfirmed).
3. **Keep legacy-PHY first or go straight to DW-host?** Both bImages built; legacy is a smaller change but the test matrix strongly suggests the legacy `AW_PCIE_RC` cannot train. Suggest testing both in sequence on slot B (legacy first to confirm, then DW-host), with matched modules + diagnostic ramdisk.
4. **NVMe disk image contents:** pull all live `*_a` partitions + `super` (size/feasibility of pulling 3.5 GB over ADB — likely fine via `adb exec-out su 0 dd`), create fresh metadata/userdata, or image `metadata` too? Goal is "boot from NVMe" — minimal first test could keep `metadata`/`userdata` fresh and copy only boot/super/vbmeta. Need planner's call on scope.
5. **SPI timing:** do we flash the SPI candidate (with fixed env) before or after NVMe-root proof from microSD? Recommendation: after.
6. **If unlock fails / AVB behavior differs:** unlock failure in normal mode is expected and is **not** a blocker; a test U-Boot build (e.g. NVMe backend) remains useful only for the SPI/NVMe stage, not to bypass AVB for kernel tests. Keep original SD/SPI untouched until recovery is verified.

---

## 8. One-line state

Test kernel built and repacked; root cause confirmed; slot A intact; offline boot-policy audit (`research/18-boot-policy.md`) confirms U-Boot secure bit 0 enters the non-enforcing non-secure AVB branch, so unlock is NOT required for test kernel loading — next is disposable slot-B test images + matched modules/diagnostic ramdisk on a known-good microSD clone (legacy fastboot-uImage path secondary only); board last logged in fastboot gadget (`USB\VID_1F3A&PID_1010`) at pause; `fastboot_winusb.py` still unconfirmed; no NVMe boot yet; no SPI flash yet; no real NVMe image built yet.

---

## 9. Offline update — P3 boot_devices + P4 SPI env integration (2026-12-19, post-review)

All work below was offline file work only. No unlock, secure-storage edit, microSD write, SPI flash, NVMe write or reboot was performed. Report: `research/20-bootdevices-spi-integration.md`.

### 9.1 P3 — boot_devices

- **Shipped DTBs confirmed SD-only:** `research/artifacts/sunxi-dtb-legacy-phy.dtb` (`ec757a49...844cab`) and `sunxi-dtb-dw-host.dtb` (`bcd52c8c...37a8e1`) both have `boot_devices = "soc@3000000/4020000.sdmmc,soc@3000000/4022000.sdmmc,soc@3000000"`; both contain enabled `/soc@3000000/pcie@4800000` but lack the `soc@3000000/4800000.pcie` path. Stock `vendor_boot_a` DTB is the same.
- **Corrected DTBs** (decompile → one-line patch → `dtc` recompile with DTC 1.7.2; verified via `fdtget`, one-line DTS diff, old string absent) in `patches/android/option-a-v2/boot-devices-fix/`:
  - NVMe-only (`soc@3000000/4800000.pcie`): legacy-phy `45d48378eb47456f08563ca0047bb0e10e36b75e0e98e62e18cdd1c9820c24d3`, dw-host `898fb27d728b9d7503a4d5c95e57239c3eab86813bba4c34da2147058e4ee11d`.
  - Dual microSD-bootstrap (`soc@3000000/4020000.sdmmc,soc@3000000/4022000.sdmmc,soc@3000000/4800000.pcie`): legacy-phy `a370f4d9951bfda35d3ebf1ea89b31216cdec7f881104edf0d57046574e3e29d`, dw-host `85f25e0dd1ad6612d5b8735580fed215eb51ebdd8091c5dbe3321dbcc77dcca5`.
- **Rebuilt slot-B vendor_boot images** using the dual DTB and unchanged stock bootconfig (0 `boot_devices` keys in bootconfig, 1 DT property; ramdisk/cmdline identical): `vendor_boot_b-legacy-phy-bootdev-dual.img` `72f06b762bb2a1439e9cf7162bd7464e7c451b4293e4dd1d1f09c4abf2445787`, `vendor_boot_b-dw-host-bootdev-dual.img` `0829f2fea4f9000a70313cee8924b85af6cd84dcd868028b0a283e18e013455f`. Both pass `avbtool verify_image` (footer NONE + SHA-256); see `boot-devices-fix/README.md` and `hashes.txt`.
- **Bootconfig/env/BoardConfig:** stock `vendor_boot_a` bootconfig (`7fbd7cff...e60ea3d2`, same as `slot-b-test/out/bootconfig`) has no `boot_devices`; `images/nvme-boot/env-nvme.txt` and `env.fex` also have none. **Nothing was added to env** because U-Boot `android_image_cmdline_to_vendorbootconfig()` appends every `androidboot.*` from `bootargs` into vendor_boot bootconfig without dedupe; adding it to env alongside `BoardConfig.mk.patch` would create a rejected duplicate bootconfig key. `BoardConfig.mk.patch` adds exactly `BOARD_BOOTCONFIG += androidboot.boot_devices=soc@3000000/4800000.pcie` (matches live sysfs path `soc@3000000/4800000.pcie`; source BoardConfig has no such line and context matches). For slot-B tests the patched DTB is the single runtime source; for the full Option A build the BoardConfig bootconfig key is the single bootconfig source and matches the patched DT value.

### 9.2 P4 — SPI candidate with NVMe env

- Preserved original `images/spinor-candidate/` unchanged (image `aacc2604...bc236873`). New dir: `images/spinor-candidate-env-nvme/` (built by `scripts/integrate_spinor_env.py`).
- `images/nvme-boot/env.fex` (131,072 B, SHA-256 `75d75b1d...f707e20c`, CRC32 `0xf57c7047`, 31 entries) written verbatim at `0x120000..0x140000`; `env.bin` updated to match.
- Pre-existing TOC1 header end-magic bug in the preserved candidate (`0x3b454949` instead of reference `0x3b45494d`, from `build_spinor_candidate.py` using the item magic for the header) was corrected in the new candidate: header end magic `0x3b45494d`, header `add_sum` recomputed `0xdaa81b40` → `0xdaa81b44`. TOC1 item payloads/table, valid_len 955,392, boot0 (61,440 B, checksum `0x6128f4af`), GPT and U-Boot payload unchanged; `scripts/build_spinor_candidate.py` fixed for future builds.
- **New image:** `images/spinor-candidate-env-nvme/cubie-a5e-spinor-candidate.img`, size 16,777,216 B, SHA-256 `a1017e5a1dd653bb0b0ff51b764f9e6bb5998e4622b446c723e41c34b22ab435`; new `toc1.bin` SHA-256 `51ac131c58d9ab01bfa99d69d38b6d3562fd9852e51733f12a8c52473a318176`; manifest/README/validation/hashes in that dir.
- **Validation:** `scripts/validate_spi_image.py` exit 0, all checks PASS, only expected warning backup GPT absent: boot0 61,440 ≤ 63,488; TOC1 955,392 ≤ 966,656 with end magic `0x3b45494d` and add_sum `0xdaa81b44`; GPT header/entries CRC and partitions OK; env CRC stored=calculated=`0xf57c7047`, 31 entries; no structural overlap.
- SPI remains **not flashed**; per parent review, hardware SPI use stays deferred until microSD-bootstrap NVMe boot works and recovery is tested.

---

## 10. Offline update — disposable test U-Boot (AVB bypass) + microSD boot package (2026-12-19)

Offline file work only. No unlock, no raw secure-storage edit, no microSD write,
no SPI flash, no NVMe write, no board command or reboot. Report:
`research/21-test-uboot-avb-bypass.md`.

### 10.1 Test U-Boot AVB/secure-boot bypass

- Patch `patches/uboot/test-avb-bypass/0001-test-avb-bypass.patch` (apply on
  `0001`+`0004`, plus `0003` for the SD variant) + defconfig
  `patches/uboot/test-avb-bypass/sun55iw3p1_test_nor_nvme_defconfig`
  (`# CONFIG_SUNXI_AVB is not set`, `CONFIG_SUNXI_TEST_AVB_BYPASS=y`,
  `CONFIG_SUNXI_SECURE_BOOT` unset, Android boot/A-B and A527 PCIe/NVMe kept).
- Bypass: `sunxi_probe_securemode()` forces `gd->securemode = SUNXI_NORMAL_MODE`
  before the secure bit is read; `sunxi_android_boot()` sets
  `verifiedbootstate=orange`, logs `TEST-UBOOT: ...`, returns 0 without any
  vbmeta / signature check; bootargs get `androidboot.verifiedbootstate=orange
  androidboot.vbmeta.device_state=unlocked`.
- Clean WSL builds (`scripts/build_test_uboot_wsl.sh`, minimal board DTS):
  - `images/test-uboot/test-uboot-sd.bin` (diag, NVMe from microSD): 494,546 B,
    SHA-256 `d9d0bf141aa1a33309fd5a809626d4c548921be2e2aab180fd5c00d42fdd5d9e`.
  - `images/test-uboot/test-uboot-spi.bin` (prod): 494,530 B, SHA-256
    `62b50ec605a0ed683ae26262f3488ca538bc812797a0ba8f609b22249e22a83b`.
  - `test-uboot.dtb` 27,942 B, `bd2ca3a97b34dc792c9628eef60dc9191f2530b489f63be29b8053858c8f1d83`.
  - Symbols: `sunxi_avb_verify_*` / `verify_image_by_vbmeta` absent; NVMe/PCIe
    symbols present; build logs in `logs/test-uboot-*`.

### 10.2 Packages (`images/test-uboot/`)

- TOC1 `boot_package-sd.bin` `fda60342…2d2d317` and `boot_package-spi.bin`
  `be08e9c0…8bd47`: both 939,008 B (≤ 966,656, headroom 27,648), valid
  magic/end/add_sum; items `u-boot` (507,904 B, fits original 0x7C000),
  `monitor`, `scp`, `dtb` from the reference image; no OP-TEE.
- SPI test image `cubie-a5e-spi-test-uboot.img` (16 MiB, SHA-256
  `08ec5ecac359c4153a4953d76460102fee4786eee30821e56029db46d4341f72`):
  reference boot0 61,440 B (`0x6128f4af`), TOC1 spi, GPT, env `env-nvme.fex`
  (CRC `0xf57c7047`, 31 entries). `scripts/validate_spi_image.py` exit 0, all
  checks PASS (only the expected backup-GPT-absent warning). Not flashed.
- microSD package: `boot0_sdcard.bin` (Radxa vendor `boot0_sdcard_sun55iw3p1.bin`,
  77,824 B, length `0x13000`, checksum `0x762ab9ac` valid; >63,488 B because
  that limit is SPI-NOR-only — flagged in the report), `boot_package-sd.bin`,
  `env-sd.fex` (root `/dev/mmcblk0p4`, `setargs_mmc`, CRC `0xab7c5c3b`),
  `env-nvme.fex` (root `/dev/nvme0n1`, CRC `0xf57c7047`). TOC1/boot0/env
  checks in `sd-validation.txt`, all PASS.
- microSD write offsets (spare card only): boot0 sector 16 (`0x2000`); TOC1
  primary sector 32800 (`0x1004000`); TOC1 backup sector 24576 (`0xC00000`);
  env at GPT partition `env` (logical base sector 40960). Helper
  `scripts/write_test_uboot_sd.py` is dry-run by default and backs up first
  with `--apply`.
- `hashes.txt` / `manifest.json` list all hashes; scripts:
  `scripts/apply_test_avb_bypass.py`, `scripts/build_test_uboot_wsl.sh`,
  `scripts/build_test_uboot_package.py`, `scripts/write_test_uboot_sd.py`.

### 10.3 Status and risks

- No hardware test yet. The bypass works without bootloader unlock; the board's
  fuse/secure storage is untouched. Android-side AVB/dm-verity (fs_mgr,
  unsigned vbmeta) may still block mounts. With `0003`, a microSD-root test
  needs the SSD removed (or an NVMe GPT with boot partitions). The diagnostic
  U-Boot reads env from the NVMe GPT `env` partition once NVMe probes. Never
  flash the test U-Boot to production SPI NOR.

---

## 11. P2 update — Android image completeness (2026-12-19, offline/read-only)

Full report: `research/19-nvme-image-completeness.md`. Read-only ADB/su pulls
only; no unlock, raw secure-storage edit, microSD/SPI/NVMe write, or reboot.

### 11.1 Live `super` logical partitions

- `super` = 3,758,096,384 B, SHA-256 `885c2e7b…ba9d`; extended liblp v10.2, 3
  identical metadata slots (tables SHA-256 verified), 4 KiB logical block
  size, groups `sb_a`/`sb_b`.
- Allocated slot-A data: `system_a` 734,961,664 B, `vendor_a` 137,695,232 B,
  `product_a` 165,638,144 B, `vendor_dlkm_a` 18,841,600 B, `system_dlkm_a`
  348,160 B; max physical end 1,059,409,920 B (~2.5 GiB unallocated).
- **`system_b`, `vendor_b`, `product_b`, `vendor_dlkm_b`, `system_dlkm_b` exist
  only as metadata records with 0 extents / 0 bytes** (group `sb_b`); no
  `dm-*_b` devices and no B data. Slot B cannot boot from this super without
  rebuilding and re-signing the chain (vendor key unavailable).

### 11.2 AVB coverage / signing key

- Stock `vbmeta_a`: `flags=0` (`hashtree_disabled=false`,
  `verification_disabled=false`), `SHA256_RSA2048`, vendor key SHA-1
  `4728165b…c133`, rollback 0/loc 0; 2 chains (`vbmeta_system` loc 1,
  `vbmeta_vendor` loc 2), 4 hash descriptors (`boot`, `dtbo`, `init_boot`,
  `vendor_boot`), 3 hashtrees (`product`, `system_dlkm`, `vendor_dlkm`),
  15 props. `vbmeta_system_a` (`system` hashtree, rollback 1,691,193,600) and
  `vbmeta_vendor_a` (`vendor` hashtree, rollback 1,691,193,600) are signed by
  the same vendor key. All three RSA signatures verified under embedded key.
- Experimental `slot-b-test/vbmeta_b-unsigned-*.img` has only 4 hashes + 8
  props: **missing both chain descriptors and all 5 hashtrees**
  (`product`, `system_dlkm`, `vendor_dlkm`, `system`, `vendor`). Do not use as
  an install vbmeta.
- Stock super hashtree roots and tree bytes were regenerated and match all 5
  descriptors (evidence `research/artifacts/p2-live/avb-verification.txt`).
- Vendor private key unavailable → complete replacement
  `nvme-image/vbmeta_a-complete-unsigned-{dw-host,legacy-phy}.img` built by
  `scripts/make_complete_vbmeta_a.py` with Algorithm NONE, `flags=0`:
  2 chains + 15 props + 4 hashes + 3 hashtrees, hashes matching the new
  boot/vendor_boot images and roots matching stock super. This is accepted by
  the P5 test U-Boot AVB bypass (§10), not by stock secure-mode AVB; Android
  userspace libavb/dm-verity remains to be hardware-tested.

### 11.3 NVMe install path and new artifacts

- Recommended: single-slot A on the 28-partition GPT (`sys_partition.fex`,
  PM991a 128g profile = 128,000,000,000 B / 250,000,000×512 B; userdata last
  123,688,238,592 B). Stock verified `super`, `init_boot_a`, `dtbo_a`,
  `vbmeta_system_a`, `vbmeta_vendor_a`; new `boot_a-{dw-host,legacy-phy}.img`;
  `vendor_boot_a-*-nvme.img` (stock DTB/ramdisk + bootconfig
  `androidboot.boot_devices=soc@3000000/4800000.pcie`; single runtime source,
  supersedes stock SD-only DT); complete unsigned `vbmeta_a`; fresh
  `misc-fresh-slot-a.img` (slot A prio 15/tries 1/successful 1, B prio 0, CRC
  `0x0296fd7c`); fresh zero `metadata`, `userdata`, `treadahead`, `media_data`,
  `Reserve0`, `frp`, `empty`, `private`, all `*_b`, and zero/unused
  `bootloader_*`/`env_*` (SPI NOR owns boot0/U-Boot/env in Option A).
- Note: P3 `boot-devices-fix/` uses patched DT as the single source for dual
  microSD+NVMe slot-B tests; P2 `nvme-image/` uses bootconfig as the single
  source for the full NVMe install (matching BoardConfig.mk.patch). Both are
  single-source; do not combine both keys in one image.
- New `patches/android/option-a-v2/nvme-image/`: `boot_a-dw-host.img`
  `f8d7e209…b9ef`, `boot_a-legacy-phy.img` `a53034fb…1d51`,
  `vendor_boot_a-dw-host-nvme.img` `8e5758f2…5b74`,
  `vendor_boot_a-legacy-phy-nvme.img` `547d9b64…0f14e`,
  `vbmeta_a-complete-unsigned-dw-host.img` `d7ca2a6b…3a27`,
  `vbmeta_a-complete-unsigned-legacy-phy.img` `4cfdb803…82c5`,
  `misc-fresh-slot-a.img` `cf5fc9da…9df`, stock `init_boot_a`/`dtbo_a`/
  `vbmeta_system_a`/`vbmeta_vendor_a`, and `nvme-install-manifest.json`
  (28-partition layout, three profiles, fresh policy, hashes, boot_devices/AVB
  consistency).
- **Correction:** live slot-B `boot_b`, `vendor_boot_b`, `init_boot_b` are not
  all zero: first 4 MiB zero (no header) but partial byte-identical remnants of
  stock slot-A images remain; invalid and must not be copied. `dtbo_b`,
  `vbmeta_b`, `vbmeta_system_b`, `vbmeta_vendor_b` are all zero.
- Tooling: `image_common.py`/`mk_android_nvme_img.py` AVB parser/generator fixed
  to big-endian AVB; real dry-run passes AVB checks. First 3.5 GiB super pull
  had 12/896 4 MiB chunks corrupted in transit; repaired using device-side
  per-chunk hashes, final local SHA-256 matches device. No raw NVMe `.raw`
  image was built/written in P2.

## 12. Real NVMe raw image built from live microSD pulls (2026-12-19, offline/read-only)

Full detail: `research/22-real-nvme-image.md`.

- **Raw image:** `D:\Cubie-A5E-NVMe\images\android13-nvme-128g.raw` (workspace
  file symlink `images\android13-nvme-128g.raw` → D: path).
  - Logical size **128,000,000,000 B** (119.209 GiB, PM991a `128g` profile,
    250,000,000 × 512 B sectors); sparse NTFS file, **3,869,638,656 B
    (3.604 GiB) allocated**.
  - Full-file SHA-256 **`a973c921b9bc6cb9a451b88f60afb64107fe7f55f4624020df4670235f7b1d65`**
    (over full logical content; `images/android13-nvme-128g.sha256`).
- **Pulls (ADB USB `60d7596d71054831d56`, read-only):** 15 live partitions to
  `D:\Cubie-A5E-NVMe\pulled-live\` with device + local SHA-256 equal:
  `boot_a`, `vendor_boot_a`, `init_boot_a`, `dtbo_a`, `vbmeta_a`,
  `vbmeta_system_a`, `vbmeta_vendor_a`, `super` (used in image), plus
  `misc`, `metadata`, `frp`, `bootloader_a`, `env_a`, `media_data`, `empty`
  (analysis only; not copied). Manifest `pull-manifest.json`.
  - **Super pull corruption found and fixed:** our single 3.5 GiB stream had
    5 corrupted 4 MiB blocks (9, 273, 673, 737, 740; 6–16 byte runs),
    `dcd5a125…3dc58` vs device `885c2e7b…aba9d`; `scripts/repair_super_pull.py`
    re-pulled those blocks against on-device per-block SHA-256 and the final
    file matches device SHA-256 **`885c2e7b3e60b6d709f7751380b501dfbd27a3184641bdb8c1fd499b9d8aba9d`**.
    Same issue explains P2's earlier `7165e572…f3f7` copy / failing hashtrees:
    P2 re-pulled at 11:38 (now `885c2e7b…`, = device) and its refreshed
    `avb-verification.txt` is `OVERALL_OK=True`.
- **Build:** `mk_android_nvme_img.py --fex .../sys_partition.fex --input-dir
  D:\Cubie-A5E-NVMe\pulled-live --reference-ssd pm991a --capacity-profile 128g
  --allow-missing --verify-readback ...` → PASS, 28 partitions, 8 payloads,
  readback OK; 7 expected warnings for absent slot-B sources
  (`boot_b`, `vendor_boot_b`, `init_boot_b`, `vbmeta_b`, `vbmeta_system_b`,
  `vbmeta_vendor_b`, `dtbo_b` → zero). Artifacts:
  `images/android13-nvme-128g.manifest.json`, `.build.txt`, `.build.log`.
  - **Tooling fix:** `scripts/image_common.py:create_sparse_file()` on Windows
    marked sparse then `truncate(size)`, which allocated the whole range
    (first attempt filled D: with ENOSPC; discarded). It now extends sparse
    files by writing the final byte (hole stays unallocated); no other
    generator changes.
- **Image content:** exact live copies of `boot_a`, `vendor_boot_a`,
  `init_boot_a`, `dtbo_a`, `super`, `vbmeta_a`, `vbmeta_system_a`,
  `vbmeta_vendor_a`; all other partitions zero-filled by generator design
  (`bootloader_*`, `env_*`, `boot_b`/`vendor_boot_b`/`init_boot_b`,
  `vbmeta_b`/`vbmeta_system_b`/`vbmeta_vendor_b`, `misc`, `frp`, `empty`,
  `metadata`, `treadahead`, `private`, `dtbo_b`, `media_data`, `Reserve0`,
  `userdata` 123,688,238,592 B = 115.194 GiB). Live `metadata` (92,155
  non-zero bytes of key material), live `misc`, `env_a`, etc. are **not**
  copied. Zeroed `misc` → U-Boot `ab_control_default()` selects slot A.
- **Validation:**
  - `validate_android_gpt.py` → **OK, 0 warnings** (`validation.txt/.json`;
    28/28 match fex, 512e, primary+backup GPT/CRCs, alignment, no overlaps,
    userdata last/ends at last usable LBA).
  - `verify_nvme_image.py` → **ALL_OK=True**: every partition region re-hashed
    in the raw image (8 payloads = pulled/device SHA-256, 20 zero regions =
    zero SHA-256 incl. `userdata`); relocated AVB footers/hash descriptors
    (`boot_a`, `vendor_boot_a`, `init_boot_a`, `dtbo_a`) OK; 3 vbmeta headers
    AVB0 OK (`region-verify.txt/.json`).
  - `verify_avb_chain.py --super D:\...\pulled-live\super.img` →
    **OVERALL_OK=True** (`images/avb-verification-our-super.txt`): vendor key
    SHA-1 `4728165bce7c07e3e2df5f4d787a0bfedc5ac133`, all 5 super hashtrees
    root/tree/FEC/bounds OK, 4 boot-chain footers OK, chains consistent;
    live `ro.boot.vbmeta.digest` `a1d3f91a…b659c` recomputed from concatenated
    vbmeta blobs (9,216 B) matches.
- **Open gaps / blockers:**
  1. No `/dev/nvme*` on live 5.15 SD kernel → real PM991a namespace size/LBA
     unread; image uses conservative `128g` profile (backup GPT at 128,000,000,000 B).
  2. Not boot-tested from NVMe; hardware untouched (no SSD/SPI/microSD writes,
     no unlock/reboot, `192.168.1.8` untouched).
  3. Stock `vendor_boot_a` DTB has SD-only `boot_devices` and stock bootconfig/
     `images/nvme-boot/env-nvme.txt` lack `boot_devices`; this stock-partition
     image needs U-Boot/env `androidboot.boot_devices=soc@3000000/4800000.pcie`
     or a repacked `vendor_boot` with patched NVMe DTB before Android can find
     `by-name` on NVMe (see §9 / `research/20-bootdevices-spi-integration.md`).
  4. Slot B and A/B fallback absent (zero by design; live slot-B remnants
     invalid and excluded). Fresh metadata/userdata/misc require first-boot
     formatting; SPI NOR owns boot0/U-Boot/env in Option A.
  5. `verify_avb_chain.py --json-out` still fails on bytes JSON serialization
     (not modified; text used).

---

## 13. P0 offline kernel/module compatibility + diagnostic ramdisk (2026-12-19)

Offline file/build work only; no unlock, secure-storage edit, raw boot flag, microSD/SPI/SSD write, or board reboot. Full report: `research/17-kernel-module-compat.md`.

- **Mismatch reproduced from binaries** (`scripts/verify_module_layout.py`; `research/17-module-layout-check.{txt,json}`): both new `bImage`s (legacy-phy `__kcrctab` @ `0xffffffc00995ded0`, dw-host @ `0xffffffc00994b738`, index 3596/6248) expect `module_layout` CRC **`0xc0bef431`**; all **72** `.ko` files in stock `vendor_ramdisk00` (sha256 `32de174e…14f266`; 70 unique basenames = 60 `lib/modules` + 12 root, 2 root copies duplicate names) require **`0x0222dd63`**, vermagic `5.15.119-aiot-t527-android13-v1.0 SMP preempt mod_unload modversions aarch64`, all unsigned. Stock modules are unusable with either test kernel.
- **Audit of all 72 stock early modules** (`research/17-stock-vramdisk-modules.csv`, `17-stock-module-config-audit.csv`): 70 entries rebuild as `=m` (all 68 unique `=m` names + 2 duplicate root copies); 2 are now built-in `=y` (`sunxi-smc` `CONFIG_AW_SMC=y`, `sunxi-sid` `CONFIG_AW_SID=y`; stock had `=m`); **0 unmapped/missing**. Essential deps covered: MMC (`sunxi_mmc_host`, `mmc_hsq`, `cqhci`; root `sunxi-sid`/`sunxi-smc` built-in), I2C (`twi-sunxi`, `i2c-dev`, AXP/PMU-ext I2C), PMIC/regulators (`axp2101*`, `axp2202_*`, `pmu-ext-*`, `pm_domains`, `pck600_domains`), clocks/pinctrl/uart/dma (all `=m`), `phy-sunxi-plat` (not in early 72; live vendor_dlkm module, rebuilt `=m`), PCIe/combophy/NVMe built-in in both kernels. No stock early PCIe/NVMe modules exist.
- **Matching modules built for BOTH new kernels** (`scripts/build_modules_wsl.sh`, same tree/config/toolchain GCC 14.2.0; build-only BSP fixes `scripts/fix_bsp_gcc14_warnings.py` + generated `bsp/include/sunxi-autogen.h`): **138 `.ko` per variant (276 files, byte-identical sets)** under `patches/android/option-a-v2/diag-ramdisk/modules-{dw-host,legacy-phy}/` + `Module.symvers-*`. All 138 vermagic **`5.15.119-gb88490fecda6 SMP preempt mod_unload modversions aarch64`**, all `module_layout` CRC **`0xc0bef431`**. `depmod -F System.map -E Module.symvers -e -a 5.15.119-gb88490fecda6`: 138 deps, 0 warnings/unresolved. `scripts/verify_modules_against_kernel.py` checks every `__versions` symbol against the **actual artifact `bImage` + `System.map`** CRCs: legacy 14,872 exports / 138 modules / 7,679 symbols, **0 mismatches**; dw-host 14,854 exports / 138 modules / 7,679 symbols, **0 mismatches**, 0 unknown (`research/17-verify-modules-vs-artifact-kernels.{txt,json}`).
- **Stock Android ABI feasibility** (`research/17-config-diff-stock-vs-new.txt`): stock config saved at `patches/android/option-a-v2/module-test/live/config.txt`; stock compiler Clang/LLD 14.0.6 (Android 8490178/r450784d), `LTO_CLANG_THIN`, `CFI_CLANG`, `SHADOW_CALL_STACK`, `RELR`, BTF. New kernels are GCC 14.2 no-LTO/no-CFI/no-SCS (561/559 config diffs vs stock). No Clang/LLD/LLVM binaries in WSL or Windows, no Android NDK/LLVM offline; reproducing stock ABI is **not feasible offline** and would still require exact localversion suffix `-aiot-t527-android13-v1.0`. All 72 stock early modules are unsigned (`MODULE_SIG_FORCE` unset, `MODULE_SIG_PROTECT=y`), so signature is not the primary blocker; version CRC + CFI/SCS are. Stock `mali_kbase.ko` (vendor_dlkm, live lsmod 1,019,904 B, uses `sunxi_sid`) was not pulled locally and cannot load on the GCC test kernels; matching source exists at `bsp/modules/gpu/mali-valhall` for a later rebuild (needed for full Android/TFT, not for diag).
- **Minimal diagnostic ramdisk** (`patches/android/option-a-v2/diag-ramdisk/`, README + `ramdisk-hashes.txt`): static aarch64 `/init` (`init.c`/`init.aarch64`) loads 31 modules (`modules.load`: ccu/irq/pinctrl/sunxi-uart/sunxi-dma/I2C/AXP/PMU-ext/regulators/phy-sunxi-plat/MMC), opens `ttyAS0` console as soon as `sunxi-uart.ko` probes, prints version/cmdline/DT, full dmesg, sysfs `lspci`, NVMe identify/capacity/LBA size + two read-only LBA0 `pread`s, `DIAG DONE`, then powers off; no block writes. `initramfs-diag.cpio.gz` sha256 `ccc01389…8507`; `vendor_ramdisk_diag-legacy-phy.cpio.gz` `3d904cb8…f4a0`; `vendor_ramdisk_diag-dw-host.cpio.gz` `e8752675…e2e`.
- **Slot-B v2 images** (`patches/android/option-a-v2/slot-b-v2/`, README + `hashes.txt` + `verify_slot_b_v2.sh`): `boot_b-{legacy-phy,dw-host}.img`, `vendor_boot_b-diag-{legacy-phy,dw-host}.img`, `init_boot_b-diag.img`, `dtbo_b-stock.img`, unsigned `vbmeta_b-unsigned-diag-*.img`. All pass `avbtool verify_image`; unpacked kernels/DTBs/ramdisks byte-identical to artifact inputs (`research/17-slot-b-v2-verify.txt`). **Test legacy-phy first, then dw-host; nothing flashed/booted.** Diagnostic boot is not full Android; stock Android init/vendor_dlkm modules still need matching rebuilds for full Android boot (mali_kbase out-of-tree later).

---

## 14. Stock kernel ABI reproduction (2026-12-19, offline build/ELF checks only)

Full report: `research/23-stock-kernel-abi.md`. Artifacts: `research/artifacts/stock-abi/{baseline,legacy-phy,dw-host,tools}/` + `hashes.txt`. No unlock, secure-storage edit, microSD/SPI/NVMe write, or reboot. This supersedes the §13 statement that stock ABI reproduction is not feasible offline: the stock clang-r450784d toolchain was obtained, and `module_layout` + vermagic now match exactly.

- **Stock ABI reproduced at module_layout + vermagic level.** Built with live stock config (`patches/android/option-a-v2/module-test/live/config.txt`, sha256 `553015bd…40866461`), clean `lichee/linux-5.15` `b88490f` + `lichee/bsp` `f4a44e2`, and AOSP `clang-r450784d` (clang/LLD 14.0.6, `Android (8490178, based on r450784d)`). `.scmversion` = `-aiot-t527-android13-v1.0` gives `UTS_RELEASE="5.15.119-aiot-t527-android13-v1.0"` (no `+`). `vmlinux.symvers` and `Module.symvers`: `0x0222dd63 module_layout vmlinux EXPORT_SYMBOL`; all 158 modules built. `olddefconfig` deltas vs live config are non-ABI only (pahole 123→130, public-tree-only options; stock-only symbols missing from public source prove a private `aiot` snapshot was used for stock).
- **Baseline hashes:** `Image` 41,933,312 B `d75c2f4a…d039dda17b`; `vmlinux` 511,680,608 B `8053392a…b6c4d198`; `vmlinux.symvers` 899,541 B `8a972542…d9e19d3`; `Module.symvers` 972,079 B `0ef7088a…59cb6c6`; `System.map` `1e5cfa86…19a0a0f`; `.config` `a1d108b3…54cb82eb2`. Baseline artifacts in `research/artifacts/stock-abi/baseline/`.
- **Legacy-PHY variant** (existing `phy-inno-a527-0c94.patch` on `sunxi-inno-combophy.c`): UTS exact, `module_layout 0222dd63`, `vmlinux.symvers` byte-identical to baseline. `Image` `63515f7a…eab96f495d`, `vmlinux` `73da7d91…c4299794a`. DTBs with patched `boot_devices` reproduce P3 hashes byte-for-byte: dual `a370f4d9…574e3e29d`, nvme-only `45d48378…c9820c24d3` (reset-gpios PH11 active-high, GMA340 regulators, pcie okay).
- **DW-host variant** (`pcie-dw-sunxi-515-backport.patch` + PHY fix; `AW_PCIE_RC` off, `AW_PCIE_NONE=y`, `PCIE_DW_SUNXI_HOST=y`, `AW_INNO_COMBOPHY=y`, `PHY_SUNXI_PLAT=m`, `AW_SID=m`, `AW_SMC=m`): built; `pcie-dw-sunxi.o` compiled; `sunxi_pcie_probe/host_init/link_up` in `System.map`; `Image` `f1a6a427…9fcef8fb4`, `vmlinux` `6a046d22…0700397`; UTS exact, `module_layout 0222dd63`; vmlinux exports 14,958 vs 14,976 (18 legacy `sunxi_pcie_*` exports removed, 0 added, 0 CRC changes on common exports). DTBs reproduce P3 hashes: dual `85f25e0d…c77dcca5`, nvme-only `898fb27d…458e4ee11d` (reset-gpios PH11 active-low, 6-region pcie).
- **Stock module checks (`verify_abi.py`; 72 ramdisk `.ko` from P0, 154 vendor_dlkm `.ko` from `super.img` EROFS):** all 72+154 have exact vermagic and `module_layout 0222dd63`. All imported-symbol CRCs OK: **59/72** ramdisk and **123/154** vendor_dlkm. 13 ramdisk modules (47 symbols+2 missing: `ehci-sunxi`, `ohci-sunxi`, `ohci-hcd`, `ccu-sun55iw3*` ×5, `axp2101-i2c`, `pmu-ext-i2c`, `pinctrl-sun55iw3*` ×2, `edp2`) and 31 vendor_dlkm modules (62 symbols+12 missing; adds audio `snd_soc_sunxi_*`, cameras/`vin_v4l2`, `hdmi20`, `aic8800_fdrv`, `ohci-pci`) fail. **`mali_kbase.ko` is fully OK** (`ba80a4a7…7f822941`, depends `sunxi-sid`); `disp.ko`, `fb.ko`, `sunxi-sid.ko`, `sunxi_mmc_host.ko` are OK; `edp2.ko` is not. Result is identical with DW-host `combined.symvers`.
- **Verdict:** stock ABI is reproduced for vermagic + `module_layout` and for `mali_kbase.ko`/GPU display core, but **not** for all imported symbols. A stock-only ramdisk cannot boot Android on the rebuilt kernel because CCU/pinctrl/AXP-PMIC/PMU-ext modules are rejected by module CRC checking; rebuild those modules from public source (matches this kernel) or obtain the private `aiot` snapshot. No hardware load test was done (offline constraint).
- **New patches** `patches/android/option-a-v2/stock-abi/`: `0001-bsp-sid-reachable.patch` (`IS_ENABLED`→`IS_REACHABLE` in `bsp/include/sunxi-sid.h`), `0002-bsp-dtsi-boot-devices-dual.patch`, `0003-bsp-dtsi-boot-devices-nvme.patch`. Tools copied to `research/artifacts/stock-abi/tools/verify_abi.py`. Full 44-file manifest: `research/artifacts/stock-abi/hashes.txt`.

---

## 15. Slot-B v2 legacy-PHY diagnostic audit + v2b images (2026-12-19, offline only)

Full report: `research/25-legacy-diag-audit.md`; verify log: `research/25-slot-b-v2b-verify.txt`. No board/SPI/NVMe/microSD writes, no flash, no boot.

- **v2 legacy-phy DTB was NOT stock/wrong.** Extracted `vendor_boot_b-diag-legacy-phy.img` DTB is byte-identical to `research/artifacts/sunxi-dtb-legacy-phy.dtb` (`ec757a49…844cab`) and has all PCIe fixes: gma340-oe PB7 active-low on main pio (`<0x29 1 7 1>`), gma340-pcie PB6 active-high (`<0x29 1 6 0>`), usbc2/xhci2/u2phy disabled, combophy `resets=<0x1a 0x3b>` `phy_rst`, `pcie1v8-supply=<0xa2>`, PH11 active-high (`<0x29 7 b 0>`), PH12 active-high, `num-lanes=1`, `max-link-speed=2`. Only `boot_devices` was still SD-only (irrelevant to this raw diag kernel/PCIe link; P3 dual DTB adds `/4800000.pcie`).
- **PCIe driver DID probe and attempt link training.** UART log: combophy `Sub System Version: 0x10000` at 2.176 s (`select3v3-supply` optional warning); `sunxi-pcie` host bridge ranges at 4.838 s, then **2.149 s gap** to bus `0000:00` at 6.986 s = `sunxi_pcie_host_train_link()` 20×90–100 ms link wait; root port `0000:00:00.0` `16c3:abcd`, `pcieport`/AER, driver version 1.1.2 at 7.100 s; no endpoint, no nvme. No `PCIe link failure`/`Speed change timeout` because the artifact kernel's custom legacy driver has no such strings: timeout path is only `dev_dbg` and `CONFIG_DYNAMIC_DEBUG` is unset (`DYNAMIC_DEBUG_CORE=y` only), so it is compiled out; speed-change `dev_warn` only runs if link is up; late rescan work is only queued with `power-gpios`/`allwinner,slot-power-sequencing`, absent in this DTB. So link-down was silent by design; root cause of down link still needs next-boot GPIO/regulator/PHY evidence.
- **Init stdout invisible because tty open was not retried.** Module loading ended ~4.15 s, `ttyAS0` only appeared via async deferred probe at 4.774 s; v2 init checked `/sys/class/tty/ttyAS0` once before sleeping, stayed `console_fd=-1`, and buffered all `[mod]`/DIAG output in `early_buf` forever. Kernel printk was visible via earlycon uart8250 (from 0.0 s) and ttyAS0 console (4.79 s).
- **Fixed diagnostic init** (`patches/android/option-a-v2/diag-ramdisk/init.c`, `build_diag_ramdisk.sh` now reproducible): opens `/dev/kmsg` + sets `printk_devkmsg=on` and mirrors all structured output to kernel printk (visible via earlycon from ~1.8 s and ttyAS0 later); retries `/dev/ttyAS0` → `/dev/console` → `/dev/ttyS0` on every output and every 100 ms during sleeps; dumps DT quick check (pcie props/boot_devices/gma340 gpios), debugfs gpio/regulator_summary/pinmux-pins/clk_summary/devices_deferred, full 256-B PCI config + decoded PCIe LnkCap/LnkCtl/LnkSta/LnkCap2/LnkCtl2/LnkSta2 + sysfs link attrs, dmesg/lspci/NVMe. New hashes: `init.aarch64` `d5e3d1f9…be0cc6`, `initramfs-diag.cpio.gz` `3b272bfc…7cdaf5` (335,827 B), both vendor ramdisks `ca361651…c44653` (427,928 B, 31 modules identical).
- **New `patches/android/option-a-v2/slot-b-v2b/`** (originals in `slot-b-v2/` unchanged): uses P3 dual DTBs (`a370f4d9…3e29d` legacy, `85f25e0d…dcca5` dw) + new diag init; boots same artifacts kernels (`a53034fb…` legacy boot, `f8d7e209…` dw boot). New image hashes: vendor_boot legacy **`fdac949611257594ba43feca91d3f186595e92633aa0f96dd0567c82f88a0635`**, dw **`0662391a68284262e8d15c41f6c399187c6527ab4bd09e49b4e6552e169f8b18`**; init_boot **`cd464b9d1becd20f967d704976e1c6bf526486e48f37cdba4085f9871be92b7e`**; vbmeta legacy `62c1290c…678b`, dw `2011a090…09ab`; dtbo unchanged `6d4ab22f…8721`. All 8 sha256 + `avbtool verify_image` (footers, 4 descriptors each) + unpack comparisons PASS (`research/25-slot-b-v2b-verify.txt`). Ready for next slot-B legacy→dw hardware test; board untouched/off.
