# 09 — Hardware validation plan: PCIe / NVMe bring-up and pre-SPI gate

Date: 2026-12-18  
Board: Radxa Cubie A5E, Allwinner A527 (`sun55iw3p1`), Android 13  
Scope: hardware validation only. No SPI/NVMe writes, no reboot, no flash, no
partition changes were performed for this plan.

Related documents:

- `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\Cubie-A5E-NVMe-review.md`
- `research/02-uboot-source-audit.md`
- `research/04-local-images-and-alternatives.md`
- `findings/02-source-audit.md`
- `research/05-android-init-storage.md`
- `logs/live-baseline-adb-01.txt`
- `logs/live-baseline-adb-02-pcie.txt`
- `logs/live-baseline-adb-03-pci2.txt`
- `logs/live-baseline-adb-04-pci3.txt`
- `logs/live-probe-readonly-final/probe.log`
- `scripts/live_probe_readonly.sh`
- `scripts/live_serial_baseline_commands.txt`, `scripts/live_adb_baseline_commands.txt`

> **Central rule (corrected 2026-12-18):** a Samsung PM991/PM991a-class
> 128 GB PCIe 3.0 x4 NVMe was installed **before boot**. Android still shows
> only root port `0000:00:00.0` and logs `PCIe link failure !`,
> `Speed change timeout`, and `PCIe speed of Gen1`; no endpoint or `nvme0n1`
> appears. The same drive works under Linux/Armbian on this board, so the SSD,
> M.2 power, seating and GMA340 hardware are proven good. This is an **Android
> 5.15 BSP DTS/driver issue**, not a hardware fault. The live DTB still has the
> legacy `reg_mac340` on `r_pio` with both GPIOs active-high, `usbc2`/`xhci2`/
> `u2phy` remain enabled and contend for the shared combophy, the combophy has
> no `resets`, and `pcie1v8-supply` is missing; Android also logs
> `get gma340-oe/gma340-sel is fail, 22`. See §1.10 and §9.

---

## 1. Live read-only baseline (2026-12-18)

Captured over ADB at `192.168.1.209:5555` and confirmed over UART COM7. The
shell is uid 2000; `su 0` works (`uid=0`, `context=u:r:su:s0`). No state was
changed.

### 1.1 Board and build

| Item | Observed |
|---|---|
| Product / device | `a527_radxa_a5_arm64` / `a527-radxa-a5` |
| Build fingerprint | `Radxa/a527_radxa_a5_arm64/a527-radxa-a5:13/TQ2A.230405.003.B2/eng.yw.20250124.150333:userdebug/test-keys` |
| Kernel | `5.15.119-aiot-t527-android13-v1.0 #2 SMP PREEMPT Tue Jan 14 11:12:44 CST 2025 aarch64` |
| U-Boot message | `2018.07-00005-g63500d6(10/14/2024-08:46:00)` |
| Verified boot | `ro.boot.verifiedbootstate` empty; `ro.boot.veritymode=enforcing`; `ro.boot.vbmeta.device_state=locked`; `ro.boot.slot_suffix=_a` |
| Crypto | `ro.crypto.state=encrypted`, `ro.crypto.type=file`, `ro.crypto.metadata.enabled=true` |
| Dynamic partitions | `true`, retrofit `true` |
| SELinux | kernel cmdline `androidboot.selinux=permissive`; bootconfig says `enforcing` |

### 1.2 Storage: microSD only; no eMMC block device

`/proc/partitions` shows one 14.4 GiB `mmcblk0` (SD, model `SA16G`, type `SD`)
with 27 partitions (`mmcblk0p1`..`p27`). All `/dev/block/by-name` links point
to `mmcblk0pN`. `mmcblk0p27` is `userdata`; `/data` is `dm-7` F2FS;
`/metadata` is `mmcblk0p21`.

There is **no `mmcblk1`/eMMC block device**. The eMMC host `mmc1`
(`4022000.sdmmc`, non-removable) repeatedly logs `cmd 1, RTO` and gives up at
about 7.3 s. `mmc2` (`4021000.sdmmc`) also has no card. This is consistent
with an unpopulated eMMC, but confirm against the schematic/BOM before ruling
out Option B permanently.

**Consequence:** Option B (eMMC bootstrap + NVMe data) is not available on this
unit as currently assembled. Option A (SPI NOR boot + NVMe data) remains the
target.

A Samsung PM991/PM991a-class 128 GB PCIe 3.0 x4 NVMe is installed in the M.2
slot. It is visible to Linux/Armbian but not enumerated by the current Android
boot; see §1.10. Its capacity is sufficient for bring-up (`super` 3.5 GB plus
userdata), and the board will link it at Gen2 x1, not the drive's Gen3 x4.

### 1.3 PCIe: root port only in the empty-slot baseline

| Item | Observed |
|---|---|
| PCI devices | only `0000:00:00.0` (root port) |
| Root port ID | `16c3:abcd`, class `0x060400`, driver `pcieport` |
| Current link | `2.5 GT/s PCIe`, width `1` |
| Max link | `5.0 GT/s PCIe`, width `1` |
| Bus range | secondary `1`, subordinate `255` |
| Endpoint on bus 1 | none |
| `/dev/block/nvme*` | none |
| `/sys/class/nvme` | present but empty |
| AER counters | all correctable/fatal/nonfatal = `0` |
| PCIe IRQs | `pcie-linkup`, DMA and MSI lines present; counts 0 at capture |
| PCIe power | `3v3-pcie` regulator 3300 mV, consumer `4800000.pcie-pcie3v3`; PL11 GPIO `gpio-363` `out hi` |

The `current_link_speed=2.5 GT/s` value on an empty slot must not be read as a
trained link. With no endpoint on bus 1, it is the root port's default/current
reported state. The meaningful populated-slot checks are:

1. an endpoint appears at `0000:01:00.0` (or the actual bus),
2. `current_link_speed` becomes `5.0 GT/s` and width `1`,
3. `nvme0n1` appears,
4. AER counters remain zero.

Kernel config from `/proc/config.gz` confirms the required built-ins:

```text
CONFIG_AW_PCIE_RC=y
CONFIG_AW_INNO_COMBOPHY=y
CONFIG_PHY_SUNXI_PLAT (module phy_sunxi_plat is loaded)
CONFIG_NVME_CORE=y
CONFIG_BLK_DEV_NVME=y
CONFIG_PCIEPORTBUS=y
CONFIG_PCIEAER=y
```

The Android image has a toybox `lspci` with only `-ekmn`; full `lspci -vv` /
`lspci -t` must be run from the Radxa OS microSD (pciutils) or a Linux host
image.

### 1.4 GPIO / rail state relevant to PCIe

Live kernel debugfs (`/sys/kernel/debug/gpio`):

```text
gpio-363  (3v3-pcie)   out hi
gpio-232  (PHY reset)  out hi ACTIVE LOW
gpio-304  (PHY reset)  out hi ACTIVE LOW
```

Live device tree for `pcie@4800000`:

- `status = "okay"`, `num-lanes = <1>`, `max-link-speed = <2>` (Gen2)
- `reset-gpios = <&pio 7 11 0>` → PH11, flags `0` = **active high**
- `wake-gpios = <&pio 7 12 0>` → PH12, flags `0` = **active high**
- `pcie3v3-supply` present; **no `pcie1v8-supply` property**
- `phys` points at combophy phandle; `phy-names = "pcie-phy"`
- combophy `phy@4f00000`: `status=okay`, `phy_use_sel=<0>` (PCIe, not USB3),
  `clk-freq-100M` present

`pinmux-pins` currently reports:

```text
PB6  (pin 38)  UNCLAIMED
PB7  (pin 39)  UNCLAIMED
PH11 (pin 235) UNCLAIMED
PH12 (pin 236) UNCLAIMED
PL11 (pin 363) GPIO 7022000.pinctrl:363
```

This does **not** prove the pin voltages. GPIO consumers do not necessarily
appear as pinctrl claims, and the PCIe driver may not request reset/wake GPIOs
at all in this build. The states must be measured at the pins/connector, not
inferred from `pinmux-pins` alone.

### 1.5 Interrupt / clock / PHY presence

- `pcie-linkup`, `pcie-dma-w/r*`, `pcie-msi` interrupt lines exist.
- Combophy clocks `combphy0`, `combphy1`, `pcie-aux` exist under debugfs/clk.
- PHY class devices `phy-4f00000.phy.0` and `phy-4e00000.phy.1` exist.
- Link is owned by `pcieport`; no NVMe/endpoint driver is bound.

### 1.6 Thermal / power baseline (idle, no SSD)

| Zone | Temperature |
|---|---:|
| `cpul_thermal_zone` | 39.4 °C |
| `cpub_thermal_zone` | 40.2 °C |
| `gpu_thermal_zone` | 38.1 °C |
| `npu_thermal_zone` | 38.1 °C |
| `ddr_thermal_zone` | 41.8 °C |
| `axp2202-battery` | 30.0 °C |
| `axp2202-usb` | 51.4 °C |

`3v3-pcie` is reported as 3300 mV fixed. This is a software/regulator
description, not a DMM measurement. Actual rail voltage, ripple and current
must be measured during the hardware checks.

### 1.7 OP-TEE baseline (important correction)

The current live build reports:

```text
androidboot.secure_os_exist = "0"
AW_keymint_2 : no optee, use software keymint
android.hardware.gatekeeper@1.0-service-aw: no optee, use soft gatekeeper
```

`tee_supplicant` is running, the `optee` and `tee` kernel modules are loaded,
and logcat shows `OPTEE_Open: TEEC error 0xffff0008` from Widevine. There is no
working TEE OS in this boot. `/data` is F2FS/FBE encrypted and `/metadata` is
on microSD, so FBE is working through software KeyMint, not OP-TEE.

The earlier assumption that the live build runs OP-TEE is **not supported by
this capture**. Re-check before relying on any OP-TEE/REE-FS or RPMB claim.

### 1.8 Android boot-device property is malformed

The live DT property is 64 bytes: comma-separated device paths, then a
truncated final entry and NUL:

```text
soc@3000000/4020000.sdmmc,soc@3000000/4022000.sdmmc,soc@3000000\0
```

`getprop ro.boot.boot_devices` renders the same value with dots between
entries, which is not the comma-separated form Android's `GetBootDevices()`
expects. For Option A the property must contain a single, correctly separated
value:

```text
soc@3000000/4800000.pcie
```

Do not add a duplicate `androidboot.boot_devices` in both BoardConfig and
U-Boot env; bootconfig rejects a redefined key.

`/proc/cmdline` also contains `mbr_offset=1032192` while booting from microSD.
The U-Boot patch suppresses this for the NVMe backend (`sunxi_flash_is_nvme()`);
verify the final packed environment actually does so.

### 1.9 Live fstab note

`/vendor/etc/fstab.sun55iw3p1` currently contains:

- F2FS `/data` with `fileencryption=...` and
  `keydirectory=/metadata/vold/metadata_encryption`; **no `inlinecrypt`** on
  this build.
- `voldmanaged=pcie:auto` for `/devices/platform/*/*.pcie*`.
- `boot`, `misc`, `super`, `frp` are `emmc` type entries using by-name.

Do not let `voldmanaged=pcie` claim the same NVMe that holds `/data`/`super`.
For Option A, remove the boot NVMe from `voldmanaged`; keep it only for a
genuinely separate data disk/namespace.

### 1.10 PM991/PM991a installed before boot — Android populated-slot failure

The SSD was installed **before** the current boot (the earlier hot-install
hypothesis was withdrawn). This is a genuine populated-slot failure in Android,
not an empty-slot log and not a hardware fault: the same PM991/PM991a 128 GB
drive works under Linux/Armbian on this Cubie A5E.

Observed on Android (read-only, `su 0`; logs in
`logs/live-baseline-ssd-pm991a-*.txt`, `logs/pm991a-android-root-cause.txt`):

| Item | Android observation |
|---|---|
| Drive | Samsung PM991/PM991a-class, PCIe 3.0 x4, 120/128 GB (user-confirmed) |
| PCI devices | only `0000:00:00.0` (root port `16c3:abcd`, class `060400`); no endpoint |
| Link | `current_link_speed=2.5 GT/s`, width 1; max `5.0 GT/s` x1; **PCIe Link Status register = 0x0000 (link down)** |
| AER | all counters 0 |
| NVMe | no `/dev/nvme*`, no `/sys/block/nvme0n1`, no `/sys/class/nvme/nvme0` |
| Kernel log | `inno-combphy 4f00000.phy: this is unknown version number`, `Sub System Version: 0x0`; `sunxi-pcie 4800000.pcie: PCIe link failure !`; `Speed change timeout`; `PCIe speed of Gen1` |
| Mux/OE log | repeated `get gma340-oe is fail, 22` and `get gma340-sel is fail, 22` from `sunxi:dwc3_sunxi_plat` |
| Power | `3v3-pcie` 3300 mV; PL11 `gpio-363 out hi`; PHY clocks `combphy0/1=1.188 GHz`, `pcie-aux=24 MHz` |
| Model/FW/LBA | not readable in Android because no namespace; cannot determine capacity/SMART/blank state until enumeration |
| Heat | drive runs hot with no enumeration: PL11 powers it, but without an NVMe driver there is no APST/ASPM or runtime power management; this is consistent with a powered, unenumerated drive, not proof of SSD failure |

The live Android DTB still has the pre-fix Jan-2025 `board.dts` shape:

- a single legacy `mac340` regulator under the root node, with
  `gpio = <&r_pio PB 6 GPIO_ACTIVE_HIGH>, <&r_pio PB 7 GPIO_ACTIVE_HIGH>`
  (both active-high, wrong pin controller `r_pio`; live DT confirms phandle
  matches `7022000.pinctrl`),
- no `gma340-oe` / `gma340-pcie` (or `gma340-sel`) regulator that drives main
  PIO `PB6`/`PB7` with the required polarity,
- combophy `phy@4f00000` with `phy_use_sel=<0>` but **no `resets` /
  `reset-names`**,
- `usbc2@12` and `xhci2-controller@4d00000` both `status="okay"` (xhci2 host,
  super-speed; `phys` includes `u2phy` and the same combophy phandle `0x89`),
  and `u2phy` (`phy@4e00000`) `status="okay"` — the USB3 path is enabled
  concurrently with PCIe instead of being disabled as in Armbian `USE_PCIE`,
- `pcie@4800000` with `pcie3v3-supply` but **no `pcie1v8-supply`**, and
  `reset-gpios` PH11 active-high.

The exact patch for this is `patches/android/option-a-v2/board-dts-pcie.patch`;
see §9 for the full comparison and rebuild instructions.

---

## 2. Minimum test-SSD requirements

The U-Boot NVMe backend accepts only a 512-byte logical-block namespace
(`sunxi_flash_nvme_probe()` rejects `blksz != 512`) and `sunxi_flash_nvme_size()`
caps at `0xffffffff` sectors (2 TiB). Treat these as hard constraints.

### 2.1 Hard requirements

| Requirement | Value / test | Why |
|---|---|---|
| Form factor | M.2 **2230**, M-key, **single-sided** | Cubie A5E M.2 2230 slot; single-sided avoids shield/backside clearance and thermal-pad pressure |
| Interface | PCIe NVMe (Gen3 or Gen4 x4 is fine; links at Gen2 x1) | SATA M.2 (B+M key) will not enumerate as NVMe |
| Protocol | NVMe 1.3/1.4, standard admin/IO queues | U-Boot DM NVMe and Linux 5.15 `nvme` driver |
| Logical block size | **512 bytes logical** (512e acceptable; physical 4096 okay) | U-Boot rejects 4Kn; Allwinner partition code is 512-byte-sector based |
| 4Kn-only drives | Reject | `LBA size 4096 != 512` → backend returns `-EINVAL`, falls back to SPI NOR |
| Capacity | 256 GB–1 TB recommended; **≤ 2 TiB hard** | `super` 3.5 GB + userdata; 32-bit sector count unless `CONFIG_SYS_64BIT_LBA` is enabled |
| Namespace | Single namespace 0 preferred | Backend uses `IF_TYPE_NVME` device 0 |
| Power | Low power: target ≤ ~3 W active, ≤ ~50 mW idle; APST supported | PL11/AXP2202 rail and thermal headroom; no brownout |
| Thermal | Single-sided, no tall components; accepts 0.5–1.0 mm pad | M.2 shield/clearance and sustained fio |
| Provenance | Known-good, genuine, tested on a PC first | Avoid counterfeit/refurbished/failing media |
| Firmware | Current stable vendor firmware; no known reset/timeout bugs | Avoid debug during bring-up |
| Data | Disposable; no production data | fio/DD tests destroy the namespace |

### 2.2 Recommended models (examples; verify exact part number and sidedness)

These are 2230-class candidates, not a guarantee of availability or firmware
quality. Verify the exact model, capacity, single-sided construction and
`nvme id-ns -H` LBA format before purchase/install.

| Model / family | Typical capacity | Notes |
|---|---:|---|
| WD PC SN740 (M.2 2230) | 512 GB / 1 TB | DRAM-less, low power, common 2230 OEM drive; good primary candidate |
| Kioxia BG5 (KBG50ZNV512G / 1T) | 512 GB / 1 TB | OEM, DRAM-less, low power; verify single-sided |
| Samsung PM991a (MZVLQ512HBLU) | 512 GB | OEM 2230; verify single-sided and 512e |
| Samsung PM991 / PM991a (128 GB, current test drive) | 128 GB | PCIe 3.0 x4 (board links Gen2 x1); works on Armbian, not yet enumerated on Android; runs hot, no APST/ASPM until enumerated; verify 512-byte LBA once visible |
| Micron 2450 (MTFDKBA512TFK) | 512 GB | OEM 2230; verify single-sided |
| Sabrent Rocket 2230 (SB-2130-512/1T) | 512 GB / 1 TB | Retail 2230; verify single-sided and 512e |
| Crucial P310 2230 | 1 TB / 2 TB | Retail; 1 TB likely single-sided; 2 TB may be double-sided — check |
| SK hynix BC711 / BC901 (2230 OEM) | 256–512 GB | OEM low-power; verify part/sidedness |

Avoid for the first bring-up:

- 2280/2242/22110 drives (mechanical fit),
- SATA M.2 B+M drives (not NVMe),
- 4Kn-only or 4Kn-default drives,
- high-power/enterprise/dual-port drives,
- 2 TB 2230 drives that are double-sided or exceed the 2 TiB sector cap,
- unknown/counterfeit “upgrade” drives.

Note on the current PM991/PM991a 128 GB test drive: it is a PCIe 3.0 x4
drive but the board only provides Gen2 x1, so it will not reach its rated
throughput. It runs hot while unenumerated because PL11 powers it and no NVMe
driver can apply APST/ASPM; this is expected until the Android DTS fix lands.
After enumeration, check its `nvme id-ctrl` APSTA/ASPM capabilities and keep a
thermal pad/airflow on it. Do not treat the heat alone as an SSD fault.

### 2.3 Pre-install validation on a PC (record in the test log)

```sh
lsblk -o NAME,SIZE,LOG-SEC,PHY-SEC,MODEL,SERIAL,TRAN
nvme id-ctrl /dev/nvmeXn1
nvme id-ns -H /dev/nvmeXn1        # LBA Format 0: 512 bytes; check NVME NSZE
nvme smart-log /dev/nvmeXn1       # health 100%, media errors 0, low hours
smartctl -a /dev/nvmeXn1
# 10-minute smoke test on the disposable drive only:
fio --name=precheck --filename=/dev/nvmeXn1 --rw=randrw --rwmixread=70 \
    --bs=128k --iodepth=32 --ioengine=libaio --direct=1 --time_based \
    --runtime=600 --group_reporting
```

Record: model, serial, firmware, capacity, LBA format, SMART before/after,
temperature, any resets/timeouts, and a photo of the label. Label the drive
“Cubie A5E test SSD — disposable”.

---

## 3. PCIe bring-up sequence

Each stage is incremental. Do not skip the empty-slot baseline, and do not
treat a microSD boot as validation of the SPI `STORAGE_NOR` automatic switch.

### Stage 0 — safe live baseline (already captured; repeat only read-only)

Medium: current Android microSD. M.2 slot empty. No writes/reboot/flash.

Commands (read-only; script automates these):

```sh
id; uname -a; cat /proc/cmdline; cat /proc/bootconfig
cat /proc/partitions; cat /proc/mtd
ls -l /dev/block/by-name; ls -l /sys/class/block
ls -l /sys/bus/pci/devices
for d in /sys/bus/pci/devices/*; do
  echo "== $d"
  cat "$d/vendor" "$d/device" "$d/class" \
      "$d/current_link_speed" "$d/current_link_width" \
      "$d/max_link_speed" "$d/max_link_width" 2>/dev/null
done
cat /sys/bus/pci/devices/0000:00:00.0/aer_dev_correctable
cat /sys/bus/pci/devices/0000:00:00.0/aer_dev_fatal
cat /sys/bus/pci/devices/0000:00:00.0/aer_dev_nonfatal
cat /sys/kernel/debug/gpio
cat /sys/kernel/debug/regulator/regulator_summary
for z in /sys/class/thermal/thermal_zone*; do
  printf '%s ' "$z"; cat "$z/type" "$z/temp" 2>/dev/null | tr '\n' ' '; echo
done
dmesg | grep -iE 'pcie|aer|nvme|combphy|link failure|speed change|ltssm'
```

Pass criteria: baseline recorded; no endpoint/nvme expected; no unexpected AER
growth; board stable; eMMC absence documented.

### Stage 1 — empty M.2 slot, Radxa OS microSD

Purpose: establish the empty-slot signature on a clean OS with full pciutils.

1. Use a **disposable** Radxa OS microSD. Keep the production Android card out.
2. Connect UART (115200 8N1), start capture before power.
3. Boot; at the prompt run:

```sh
lspci -t
lspci -nnvv
lsblk -o NAME,SIZE,TYPE,TRAN,MODEL,SERIAL,LOG-SEC,PHY-SEC
dmesg -T | grep -iE 'pcie|aer|nvme|phy|link|timeout|reset|ltssm'
cat /sys/bus/pci/devices/0000:00:00.0/current_link_speed
cat /sys/bus/pci/devices/0000:00:00.0/current_link_width
cat /sys/bus/pci/devices/0000:00:00.0/max_link_speed
cat /sys/bus/pci/devices/0000:00:00.0/max_link_width
for f in aer_dev_correctable aer_dev_fatal aer_dev_nonfatal; do
  echo "== $f"; cat "/sys/bus/pci/devices/0000:00:00.0/$f"
done
```

Expected empty-slot signature:

- root port only (`0000:00:00.0`, `16c3:abcd`, class `060400`),
- no endpoint on bus 1, no `/dev/nvme0n1`,
- `current_link_speed` may report `2.5 GT/s` even though no link is trained,
- `PCIe link failure !` and/or `Speed change timeout` in dmesg are expected,
- AER counters remain zero,
- no repeated resets, watchdog, or boot hang.

Pass criteria: all of the above; record the exact dmesg lines and link
attributes as the empty-slot reference. **Do not classify these messages as a
hardware fault.**

Also capture one cold boot and one warm reboot to show the signature is
repeatable. Do not run `nvme` commands with an empty slot except harmless
discovery.

### Stage 2 — known-good SSD installed, Radxa OS microSD

**Current status (Android, 2026-12-18):** FAIL on the Android 5.15 boot —
endpoint absent, Link Status `0x0000`, dmesg `PCIe link failure !` /
`Speed change timeout` / `Gen1`, no `nvme0n1`. This is a BSP DTS issue (§1.10,
§9), not a hardware failure: the same PM991/PM991a 128 GB SSD enumerates under
Linux/Armbian. The Radxa OS/Armbian Stage 2 capture should be rerun to record
the working endpoint/link/LBA numbers; the Android Stage 2/3 rerun is blocked
on applying the DTS patch and rebuilding `bImage`.

Purpose: prove link training, namespace discovery, sustained I/O and thermal
headroom with the exact drive that will be used.

Preparation:

- Power off and disconnect power.
- Install the validated 2230 single-sided SSD; fit the thermal pad per the
  mechanical check; do not force or bend the board.
- Confirm the drive is fully seated and the retention screw is snug.
- Start UART capture and, if available, a 4-channel scope on PL11, PERST#,
  REFCLK and 3.3 V (trigger on PL11 rising).

Boot and capture:

```sh
lspci -t
lspci -nnvv
lsblk -o NAME,SIZE,TYPE,TRAN,MODEL,SERIAL,LOG-SEC,PHY-SEC
nvme list
nvme id-ctrl /dev/nvme0n1
nvme id-ns -H /dev/nvme0n1
nvme smart-log /dev/nvme0n1
nvme error-log /dev/nvme0n1
dmesg -T | grep -iE 'pcie|aer|nvme|phy|link|timeout|reset|ltssm'
cat /sys/bus/pci/devices/0000:01:00.0/current_link_speed
cat /sys/bus/pci/devices/0000:01:00.0/current_link_width
for f in aer_dev_correctable aer_dev_fatal aer_dev_nonfatal; do
  echo "== $f"; cat "/sys/bus/pci/devices/0000:00:00.0/$f"
done
```

Acceptance for Stage 2:

| Check | Pass |
|---|---|
| Endpoint | NVMe controller visible on bus 1 (`0000:01:00.0`) |
| Link | `5.0 GT/s PCIe`, width `1` (Gen2 x1) |
| Namespace | `/dev/nvme0n1` exists; `nvme list` shows model/serial |
| LBA | `nvme id-ns -H` LBA Format 0 logical block size = **512 B** |
| Capacity | ≤ 2 TiB; fits the planned GPT |
| Kernel | NVMe probe succeeds, no `I/O timeout`, no controller reset loop |
| AER | correctable/fatal/nonfatal counters stay **0** during idle |
| Power | 3.3 V at M.2 stays within 3.14–3.47 V; no droop/reset |
| Thermal idle | SSD composite temperature reasonable (< 50 °C idle after 10 min) |

Sustained soak (disposable test SSD only; destroys data):

```sh
# 30-minute mixed I/O on the whole disposable namespace.
fio --name=cubie-nvme-soak --filename=/dev/nvme0n1 \
    --rw=randrw --rwmixread=70 --bs=128k --iodepth=32 \
    --ioengine=libaio --direct=1 --time_based --runtime=1800 \
    --group_reporting --output=/tmp/cubie-nvme-soak.txt

# Before/after:
nvme smart-log /dev/nvme0n1
smartctl -a /dev/nvme0n1
cat /sys/class/thermal/thermal_zone*/temp
```

Pass criteria after 30 minutes:

- no AER errors, no NVMe reset/timeout, no `blk_update_request: I/O error`,
- no link down/retrain or speed downgrade,
- SSD composite temperature < 70 °C sustained (warning < 80 °C, critical < 85 °C),
- CPU/DDR thermal zones < 85 °C,
- throughput consistent with Gen2 x1 (roughly hundreds of MB/s, not tens),
- SMART health 100%, media errors unchanged, no new critical warnings.

Then repeat one cold boot and one warm reboot with the SSD installed; confirm
the endpoint/link/namespace each time. A single successful boot is not enough.

### Stage 3 — existing Android with SSD installed (read-only)

Purpose: verify the current Android kernel/driver stack sees the SSD without
changing the Android card or partitions.

Boot the existing Android microSD (read-only). Do not remount, insmod,
setprop, or write. Capture:

```sh
dmesg | grep -iE 'pcie|aer|nvme|combphy|link|timeout|reset'
lspci
ls -l /dev/block/nvme*
ls -l /sys/class/nvme
ls -l /sys/bus/pci/devices
cat /sys/bus/pci/devices/0000:01:00.0/current_link_speed
cat /sys/bus/pci/devices/0000:01:00.0/current_link_width
for f in aer_dev_correctable aer_dev_fatal aer_dev_nonfatal; do
  echo "== $f"; cat "/sys/bus/pci/devices/0000:00:00.0/$f"
done
lsmod | grep -iE 'pcie|combphy|nvme|phy_sunxi'
```

Interpretation:

- endpoint + `/dev/block/nvme0n1` + link 5.0 GT/s x1 → good; Android storage
  changes can proceed.
- endpoint present, no `/dev/block/nvme0n1` → inspect kernel config/driver
  binding; this is a software/config gap, not automatically a hardware fault.
- no endpoint and link failure → treat as a populated-slot hardware/link
  failure (see §6).

Do not format or mount the test SSD from Android; no writes.

### Stage 4 — patched U-Boot diagnostic build from disposable microSD

Purpose: validate the actual PCIe RC/INNO PHY/NVMe stack used by the final
U-Boot, and manual reads, without touching SPI NOR.

Build/use the patched diagnostic U-Boot from `patches/uboot/` and boot it from
a disposable microSD (or FEL, if a safe load path is verified). Capture the
entire U-Boot console from power-on. At the U-Boot prompt run **only**:

```text
pci enum
pci
nvme scan
nvme info
nvme device 0
nvme part
nvme read 0x48000000 0x0 0x1
md.b 0x48000000 0x10
```

Record:

- `pci enum` output (RC, endpoint, bus numbers),
- link speed/width if printed; otherwise use Linux/lspci for the same boot,
- `nvme info` namespace size and LBA size (must be 512),
- `nvme part` GPT names/offsets,
- manual read result and the first bytes of LBA 0,
- U-Boot banner and full log.

Absolutely forbidden in Stage 4: `nvme write`, `sf`, `mmc write`, `fatwrite`,
`env save`, `reset`, `reboot`, or any flash/program command.

Important limitation: a microSD U-Boot boot validates enumeration and reads,
but **does not exercise the `STORAGE_NOR` automatic NVMe switch** (the switch
requires `STORAGE_NOR`; see review item 3). Do not count it as proof of that
switch. A separate diagnostic build or a recovery-backed NOR test is required
before the SPI write.

### Stage 5 — switch rehearsal (before SPI write, still non-destructive)

Only after Stages 0–4 pass:

- Use a recovery-backed NOR test or a separate diagnostic build that actually
  runs the `STORAGE_NOR` path with a verified backup and a known FEL/SD
  recovery method.
- Confirm `sunxi_flash: using NVMe for Android partitions` appears exactly
  once, `sunxi_flash_nvme_probe()` succeeds, GPT parses from NVMe, and
  partition names match the Android fstab.
- Compare read-only GPT/boot-image hashes between U-Boot and Linux.
- Verify `boot_package` size against the 966,656-byte TOC1 budget and boot0
  against 63,488 bytes before any SPI write.

Do not proceed to SPI flashing if Stage 5 is skipped.

---

## 4. Hardware checks

These are physical measurements; software debugfs values are only hints.

### 4.1 PL11 3.3 V rail

| Check | Method | Pass |
|---|---|---|
| Rail voltage | DMM at M.2 3.3 V pins/test point, board powered | 3.14–3.47 V (3.3 V ±5%) |
| Ripple/noise | Scope AC-coupled at M.2 3.3 V and bulk cap | < ~50 mV pp; no ringing |
| Load droop | Scope during boot and 30-min fio | No dip below 3.14 V; no reset |
| Enable | Probe PL11 / `3v3-pcie` enable; check `gpio-363` | High when PCIe active; low in power-off |
| Backfeed | Power off, check 3.3 V does not remain driven by SSD/SoC | 0 V (or intended standby); no backfeed |
| Current | Current probe or shunt on 3.3 V feed if accessible | Within AXP2202/load-switch and SSD budget |

Live software state: `3v3-pcie` fixed regulator 3300 mV, consumer
`4800000.pcie-pcie3v3`; PL11 `gpio-363` `out hi`. This is consistent but not a
substitute for a DMM/scope measurement.

### 4.2 PH11 PERST# polarity and timing

Facts to reconcile:

- Live 5.15 DT: `reset-gpios` PH11, flags `0` → **active high**.
- 6.6 DTS (per review): active-low.
- U-Boot defconfig assumes active-high (`CONFIG_PCIE_PERST_GPIO="PH11"`).
- Live `pinmux-pins`: PH11 UNCLAIMED; GPIO debug does not show PH11.

Procedure:

1. Scope PH11 at the SoC/test point and PERST# at the M.2 connector (per
   schematic; do not guess the pin).
2. Capture power-on: PL11 rising → PH11 state → PERST# at connector.
3. Verify PERST# is asserted (low at connector) during reset and released
   (high) after the required delay. If PH11 is active-high but drives an
   inverting level shifter, confirm the connector polarity, not just the SoC
   pin.
4. Capture a warm reboot and a cold boot; check no glitch on PERST# during
   NVMe enumeration.

Fail signature: PERST# never releases, releases before REFCLK/power is stable,
or is inverted. Result: no endpoint, `link failure`, `Speed change timeout`.

### 4.3 PH12 WAKE#

- Live DT: `wake-gpios` PH12, flags `0` active-high.
- M.2 `WAKE#` is typically open-drain active-low; confirm the board's
  level-shift/inversion.
- Measure PH12/WAKE# idle and when the SSD asserts wake. It must not be held
  asserted by the SoC.
- Check `pcie-linkup`/PME interrupt counts for spurious wake; no unexpected
  wake storms.

### 4.4 PB6 / PB7 GMA340 mux and output enable

Board wiring from the Radxa device DTS:

- `gma340_oe` = PB7, **active low** (OE enabled when low),
- `gma340_pcie` = PB6, **active high** (PCIe select when high).

Both are UNCLAIMED in live pinctrl. Measure at the pins/redriver:

1. At power-on and before PERST# release: PB7 should be low, PB6 high.
2. Confirm the redriver is powered and not in USB3 mode.
3. Confirm no glitch during boot/reset.
4. The U-Boot patch's optional `sunxi_pcie_gma340_setup()` (PB7 low, PB6 high,
   10 ms delay) is source-level only; verify the actual U-Boot build enables
   it and that it runs before `sunxi_pcie_plat_hw_init()`.

If PB6/PB7 are wrong, the link will not train even though the SoC RC and SSD
are good.

### 4.5 AXP2202 sequencing and 1.8 V

- PL11 is a GPIO enable for the 3.3 V PCIe rail/load switch; the AXP2202
  rails must already be up from boot0.
- The U-Boot PCIe driver only programs a rail voltage if DTS strings named
  `pcie3v3_supply`/`pcie1v8_supply` (underscores) exist. The U-Boot DTS has
  no such strings; PL11 is handled via `CONFIG_PCIE_POWER_GPIO`. Do not assume
  U-Boot sequences the AXP2202.
- Live DT has `pcie3v3-supply` but **no `pcie1v8-supply`**; identify the actual
  1.8 V PHY/IO rail from the schematic (AXP2202 ALDO/BLDO/DLDO candidates)
  and measure it.
- Capture 4-channel power-up: 3.3 V, 1.8 V, PL11, PERST#. Check monotonic
  rise, no brownout, no rail collapse when the SSD is installed.
- Check AXP2202 register/regulator summary before/after; no OCP/UVLO events.

### 4.6 Thermal pad and cooling

- Use a single-sided 2230 SSD; verify no component collision with the shield
  or chassis.
- Fit a 0.5–1.0 mm gap-filler thermal pad to the SSD controller/NAND area and
  the shield/heatsink; do not bridge exposed pads or short components.
- If the slot is under a shield, ensure the pad does not lift the board or
  bend the SSD.
- Idle baseline (current, no SSD): CPU ~39–40 °C, DDR ~42 °C, AXP USB ~51 °C.
- During 30-min fio: log `nvme smart-log` temperature sensors and all thermal
  zones every minute.
- Pass: SSD composite < 70 °C sustained; warning < 80 °C; critical < 85 °C;
  no thermal throttle/reset; CPU/DDR < 85 °C.
- If the SSD exceeds 70 °C, add a heatsink/airflow and repeat; do not accept a
  throttling or resetting drive.

### 4.7 Power headroom

- Measure 3.3 V at the M.2 connector during idle, boot, namespace scan, and
  30-min fio; record min/max and ripple.
- Budget the SSD's active/idle power plus the PCIe PHY/RC; confirm the
  AXP2202/load switch and input supply have margin.
- Check board input (USB-C/DC) current/voltage; no input collapse or reboot.
- Check PL11/regulator temperature; no OCP/thermal shutdown.
- Prefer a low-power drive; a Gen4 high-power drive can exceed the rail even
  when linked at Gen2 x1.

---

## 5. Acceptance criteria summary

| Stage | Hard pass criteria |
|---|---|
| 0 — live baseline | Captured, no writes; empty-slot root port only; no endpoint/nvme; AER zero; no eMMC block device documented |
| 0b — PM991/PM991a installed | Actual populated-slot result: root port only; link failure/speed timeout/Gen1; Link Status 0; no endpoint/nvme; **FAIL on Android, but same drive works on Armbian → BSP/DTS issue, not hardware** |
| 1 — empty slot, Radxa OS | Root port only; expected link failure/speed timeout; no endpoint; AER zero; stable cold/warm boot; full log saved |
| 2 — SSD + Radxa OS | Endpoint at `0000:01:00.0`; link 5.0 GT/s x1; `/dev/nvme0n1`; LBA 512 B; ≤2 TiB; 30-min fio clean; SMART healthy; SSD <70 °C; 3.3 V in range; AER zero; cold/warm boot repeat |
| 3 — Android + SSD (read-only) | Endpoint/link/namespace visible; no I/O errors; no writes to Android; if missing, classify as config vs link |
| 4 — patched U-Boot microSD | `pci enum`, `pci`, `nvme scan/info/part`, manual read all work; 512 B LBA; GPT names correct; no writes; full log saved |
| 5 — switch rehearsal | `STORAGE_NOR` path actually exercised; `sunxi_flash: using NVMe...`; GPT/boot hash matches; package/boot0 size within budget; recovery verified |

Current status: Stage 0b fails on Android (no endpoint/link), but the drive
works under Linux/Armbian; therefore the failure is assigned to the Android
BSP DTS/driver until the §9 fix is built and retested. Stages 3–5 remain
blocked; do not flash SPI.

Any failed hard criterion stops the sequence. Do not “work around” a failed
link by flashing SPI.

---

## 6. Expected failure signatures and triage

### 6.1 Empty slot vs populated slot

| Observation | Empty slot | Populated slot |
|---|---|---|
| Root port `0000:00:00.0` | expected | expected |
| Endpoint on bus 1 | absent | **must appear** |
| `current_link_speed` | may read 2.5 GT/s; not meaningful | must be 5.0 GT/s (Gen2 x1) |
| PCIe Link Status register | 0 (down) | must be active (DLLLA=1) |
| `PCIe link failure !` | expected | **failure** |
| `Speed change timeout` | expected | **failure** |
| `/dev/nvme0n1` | absent | **must appear** |
| AER counters | 0 | must stay 0 |
| Interpretation | normal empty slot | hardware/link/config issue |

### 6.2 Populated-slot signatures

| Signature | Likely cause | Next check |
|---|---|---|
| **Observed on Android PM991a:** `PCIe link failure !`, `Speed change timeout`, `Gen1`; `get gma340-oe/sel is fail, 22`; combophy version `0x0` | Android 5.15 BSP DTB: legacy `reg_mac340` on `r_pio` active-high; missing combophy `resets`; missing `pcie1v8-supply` | Apply `patches/android/option-a-v2/board-dts-pcie.patch`; rebuild `bImage`; retest on disposable microSD |
| No endpoint; `PCIe link failure` / `Speed change timeout` | PL11 rail, PERST#, REFCLK, PB6/PB7 mux, combophy, signal integrity | Measure rails/PERST/refclk; check GMA340; try another known-good SSD |
| `current_link_speed=2.5 GT/s` with endpoint | link downgrade | `lspci -vv` LnkSta; refclk/PHY/mux; try a different SSD; check `max-link-speed` DT |
| Endpoint present, no `nvme0n1` | kernel NVMe not bound/built, namespace issue, driver probe deferred | `lspci -k`, `dmesg | grep nvme`, `/proc/config.gz`, `nvme list` |
| `LBA size 4096 != 512` (U-Boot) | 4Kn namespace | Replace with 512e/512n drive; do not patch around it for the first prototype |
| `nvme ... I/O timeout`, `controller is down`, reset loop | power droop, thermal, firmware, signal integrity | Scope 3.3 V under load; SMART; error-log; reseat; try another SSD |
| AER correctable/fatal/nonfatal > 0 | signal integrity, power, riser/clearance, thermal | Check counters after idle and fio; inspect connector/SSD; reduce link speed only as diagnostic |
| `blk_update_request: I/O error`, filesystem errors | media or transport | SMART, `nvme error-log`, replace drive |
| Link up but boot hangs/watchdog | U-Boot PCIe init/handoff, `STORAGE_NOR` switch, GPT parse | UART log; compare with microSD diagnostic; do not flash |
| SSD hot (>70 °C) or throttling | insufficient pad/airflow, high-power drive | Improve cooling; use low-power drive |

---

## 7. Go/no-go gate before any SPI NOR flash

**Current status (2026-12-18): NO-GO / blocked on Android BSP DTS fix.** The
PM991/PM991a 128 GB SSD is installed before boot and works under Armbian, but
the Android 5.15 boot fails link training (`PCIe link failure`, `Speed change
timeout`, `Gen1`) because its DTB still has the legacy `mac340` wrong-controller
active-high mux, no combophy reset, and no `pcie1v8` supply. Apply §9 patch,
rebuild `bImage`, and repeat Stage 2/3 before any SPI consideration.

**GO only if all of the following are true. Otherwise NO-GO.**

1. Live read-only baseline is archived (`logs/live-baseline-adb-*`,
   `logs/live-probe-readonly-final/probe.log`); board state is understood.
2. Known-good test SSD passes PC pre-check: 512-byte logical LBA, SMART
   healthy, no media errors, 30-min fio clean, single-sided 2230.
3. Stage 1 empty-slot baseline passes and its expected failure signature is
   recorded; no unexpected AER/reset.
4. Stage 2 populated slot passes: endpoint, 5.0 GT/s x1, `/dev/nvme0n1`,
   30-min fio clean, SMART/temperature/power within limits, repeat cold/warm
   boot.
5. Stage 3 Android read-only sees the SSD (or the missing piece is proven to
   be a software/config gap, not link/power).
6. Stage 4 patched U-Boot diagnostic passes enumeration, `nvme info/part` and
   manual read; full log saved; no writes performed.
7. Stage 5 `STORAGE_NOR` switch rehearsal passes on a recovery-backed test;
   GPT and boot-image hashes match; Android `boot_devices` includes
   `soc@3000000/4800000.pcie`; `mbr_offset` is suppressed for NVMe.
8. SPI recovery is proven:
   - full 16 MiB SPI NOR backup with SHA-256,
   - verified `sunxi-fel` / `fel-spiflash` path or equivalent,
   - verified microSD override/recovery,
   - known procedure to restore the original image.
9. Packed size budgets are measured on the actual bytes:
   - `boot_package` ≤ 966,656 bytes (TOC1 1,888 sectors),
   - `boot0` ≤ 63,488 bytes (124 sectors),
   - no overlap; checksums/alignment valid.
10. Hardware checks pass: PL11 3.3 V, PH11 PERST polarity/timing, PH12 WAKE,
    PB6/PB7 GMA340 state, AXP2202 sequencing/1.8 V, thermal pad, power
    headroom.
11. Android-side changes are validated offline: fstab/FBE/AVB behavior,
    `boot_devices` single source, no duplicate `userdata`, no
    `voldmanaged=pcie` on the boot NVMe, built-in PCIe/NVMe.
12. A rollback plan and a maintenance window exist; the board is not needed
    for other work during the SPI write.

Explicit non-proofs:

- A microSD boot of patched U-Boot does **not** prove the `STORAGE_NOR`
  automatic switch.
- An empty-slot link failure does **not** prove a hardware fault.
- A 2.5 GT/s `current_link_speed` on an empty slot does **not** prove a
  trained link.
- A successful cold boot alone does **not** prove sustained power/thermal
  margin; the 30-min soak and repeated boots are required.

If any gate fails: stop, preserve logs, and fix the earliest failing stage.
Do not flash SPI NOR and do not modify the production microSD.

---

## 8. Current conclusions from the live baseline

1. **PCIe controller is alive, but Android link training fails**: root port
   `16c3:abcd` at `4800000.pcie`, combophy `4f00000`, PL11 `3v3-pcie` 3300 mV,
   AER zero. With the PM991/PM991a installed before boot, Android logs
   `PCIe link failure !`, `Speed change timeout`, `Gen1`; Link Status is
   `0x0000`; no endpoint appears. This is a populated-slot failure in Android,
   but the same drive works under Armbian, so it is an Android BSP DTS/driver
   issue (§9), not hardware.
2. **No eMMC block device**: `mmc1` (`4022000.sdmmc`) times out and no
   `mmcblk1` exists. Option B is not available on this unit as assembled;
   confirm schematic/BOM if it matters.
3. **No NVMe namespace in Android yet**: the PM991/PM991a is physically
   installed (128 GB, PCIe 3.0 x4) but not enumerated; model/firmware/LBA/
   SMART cannot be read until the link trains. The kernel already has
   `CONFIG_BLK_DEV_NVME=y`/`CONFIG_NVME_CORE=y`; the blocker is PCIe link
   training from the old Android DTB. The drive runs hot because PL11 powers
   it and no NVMe driver can apply APST/ASPM; this is expected until
   enumeration, not evidence of an SSD fault.
4. **GMA340 mux/OE is wrong in the live Android DT**: live DT has legacy
   `mac340` using `&r_pio PB6/PB7` with both active-high, while main PIO PB7
   must be active-low (OE) and PB6 active-high (PCIe select). Android also logs
   `get gma340-oe is fail, 22` and `get gma340-sel is fail, 22`. PL11 is on,
   but mux/OE is not correctly driven; this is the primary root cause. PH11
   reset active-high is what the Radxa 5.15 DTS uses; the Sep-2026 6.6 fix
   (active-low + DesignWare host driver) is a 6.6-specific change, so do not
   blindly invert polarity on 5.15 without scope verification.
5. **OP-TEE is not running in the current boot** despite `tee_supplicant`:
   `secure_os_exist=0`, software KeyMint, `TEEC error 0xffff0008`. FBE works
   via software KeyMint. This is an Android/security finding, not a PCIe
   blocker, but it invalidates the earlier “live OP-TEE” assumption.
6. **`boot_devices` is malformed/truncated** and lacks PCIe; this must be
   fixed once, in one source, before Option A. `mbr_offset` must be suppressed
   for NVMe.
7. **Next action (software, no SPI flash)**: apply
   `patches/android/option-a-v2/board-dts-pcie.patch` to the Android 5.15
   `board.dts`, rebuild `bImage`, deploy to a disposable microSD (not SPI),
   boot with the PM991/PM991a installed, and capture UART/logcat/lspci/sysfs.
   Expected after fix: endpoint `0000:01:00.0`, link 5.0 GT/s x1, `/dev/nvme0n1`,
   512-byte LBA, no gma340 errors, no link failure. Do not format the SSD and
   do not touch SPI until this passes and §7 is fully green.

---

## 9. Android vs Armbian PCIe comparison and root cause

We could not reboot the board into Armbian during this read-only pass, so the
Armbian live `lspci -vv`/`nvme id-ns` capture is still pending. The decisive
cross-check is the user's result: the **same PM991/PM991a 128 GB SSD works on
Linux/Armbian on this exact Cubie A5E**, while Android 5.15 fails with the
populated-slot log below. That rules out SSD, M.2 power, seating, and GMA340
hardware as the cause.

### 9.1 Evidence on Android (same drive, installed before boot)

Android kernel log (`logcat -b kernel`, boot 08:00):

```text
inno-combphy 4f00000.phy: this is unknown version number
inno-combphy 4f00000.phy: Sub System Version: 0x0
sunxi-pcie 4800000.pcie: PCIe link failure !
sunxi-pcie 4800000.pcie: Speed change timeout
sunxi-pcie 4800000.pcie: PCIe speed of Gen1
pcieport 0000:00:00.0: PME: Signaling with IRQ 470
pcieport 0000:00:00.0: AER: enabled with IRQ 470
...
get gma340-oe is fail, 22
get gma340-sel is fail, 22
```

Live state:

- only root port `0000:00:00.0`; no endpoint on bus 1,
- `current_link_speed=2.5 GT/s`, width 1; max `5.0 GT/s` x1;
  PCIe Link Status register `0x0000` (link down),
- AER counters all zero,
- no `/dev/nvme*`, no `/sys/block/nvme0n1`,
- PL11 `3v3-pcie` 3300 mV and `out hi`; PHY clocks present.

### 9.2 DTS comparison

| Item | Live Android 5.15 DTB | Working Radxa/Armbian DTS | Effect on Android |
|---|---|---|---|
| GMA340 OE | legacy `mac340` node: `gpio = <&r_pio PB 7 GPIO_ACTIVE_HIGH>` | `gma340_oe` on `&pio PB 7 GPIO_ACTIVE_LOW`, always-on/boot-on | Wrong controller and polarity; OE is not asserted (PB7 should be low) |
| GMA340 PCIe select | same legacy `mac340` node: `&r_pio PB 6 GPIO_ACTIVE_HIGH` | `gma340_pcie` on `&pio PB 6 GPIO_ACTIVE_HIGH`, always-on/boot-on | Wrong controller; real PB6 not driven to PCIe select |
| GMA340 consumer names | none | regulator names `gma340-oe`/`gma340-pcie` (or `gma340-sel` expected by USB3 driver) | Android logs `get gma340-oe/sel is fail, 22`; USB3 driver cannot switch mux either |
| Combophy reset | **no `resets` / `reset-names`** | `resets = <&ccu RST_BUS_PCIE_USB3>;` | PHY sub-system not explicitly reset/deasserted; log `unknown version number`, `Sub System Version: 0x0` |
| Combophy select | `phy_use_sel=<0>`, `clk-freq-100M`, `power-domains` | same | Correct |
| USB3 controller | `usbc2@12` **status=okay**, `xhci2` **status=okay**, `dr_mode=host`, `maximum-speed=super-speed`, `phys=<u2phy>,<combophy>` | Armbian `USE_PCIE` branch leaves `usbc2`/`xhci2`/`u2phy` disabled | USB3 driver contends for the shared combophy/mux and can keep the USB3 path active/reset |
| `u2phy` | `status=okay` | disabled in PCIe mode | Shared USB2 PHY not released to PCIe-only configuration |
| `pcie1v8-supply` | **absent** | dummy fixed always-on regulator `tmp_pcie_1v8` | Driver has no 1.8 V supply model; add for parity |
| `pcie3v3-supply` | present (`reg_3v3_pcie`, PL11) | present | Correct; PL11 on |
| `reset-gpios` | PH11 active-high | Radxa 5.15: active-high; Sep-2026 6.6 fix: active-low + `PCIE_DW_SUNXI_HOST` | 5.15 legacy driver uses active-high; do not blindly copy the 6.6 polarity change |
| `wake-gpios` | PH12 active-high | PH12 active-high | Same |
| `num-lanes` | 1 | 1 | Same |
| `max-link-speed` | 2 (Gen2 x1) | 2 / dtsi | Same; board max 5.0 GT/s x1 |
| `clk-freq-100M` | present | present | Same |
| `power-domains` | present | present | Same |
| `status` | okay | okay | Same |

Radxa's Sep-2026 commit `2c5b8d0` ("fix: cubie-a5e: fix PCIe SSD enumeration")
is real and relevant as history, but it is for the **Linux 6.6** kernel:

```text
- reset-gpios = <&pio PH 11 GPIO_ACTIVE_HIGH>;   -> GPIO_ACTIVE_LOW
- CONFIG_AW_PCIE_RC=y                             -> CONFIG_PCIE_DW_SUNXI_HOST=y
```

Commit message: "Select the DesignWare host driver to match the Linux 6.6 PCIe
binding, since the legacy driver does not bind to the controller. Set PERST#
active-low so the new driver releases the SSD from reset and allows link
training and enumeration."

Android here is Linux 5.15 with `CONFIG_AW_PCIE_RC=y`; its legacy `sunxi-pcie`
driver **does** bind (host bridge `4800000.pcie` appears), so the 6.6
DesignWare binding switch is not the immediate fix. The 5.15-equivalent bugs
are the legacy `mac340` mux/OE and the missing combophy reset/pcie1v8.

### 9.3 Likely root cause

**Primary:** the Android 5.15 DTB is the old Jan-2025 `board.dts` shape. Its
legacy `mac340` regulator puts the GMA340 OE/select GPIOs on the wrong pin
controller (`r_pio` instead of main `pio`) and models both as active-high, so
PB7 is not driven low (OE disabled) and PB6 is not driven high on the real
pins (USB3/PCIe mux not selected). The Android kernel even logs
`get gma340-oe is fail, 22` / `get gma340-sel is fail, 22`. PCIe link training
therefore fails (`PCIe link failure !`, `Speed change timeout`, `Gen1`) and
the PM991/PM991a never appears. In addition, the live Android DTB keeps
`usbc2`, `xhci2` and `u2phy` at `status=okay` (xhci2 host, super-speed) and
`xhci2.phys` references the **same combophy** (`phandle 0x89`) as PCIe. The
working Armbian `USE_PCIE` configuration leaves `usbc2`/`xhci2`/`u2phy`
disabled. This shared-PHY/USB3 contention is a co-primary cause: it can keep
the GMA340 mux/USB3 path selected or reset while PCIe tries to train.

**Contributing:** combophy `phy@4f00000` lacks
`resets = <&ccu RST_BUS_PCIE_USB3>`, so the PCIe/USB3 PHY sub-system reset is
not explicitly deasserted; the log's `this is unknown version number` /
`Sub System Version: 0x0` is consistent with an incompletely initialized PHY.
`pcie1v8-supply` is also missing compared with the working DTS, though the
driver treats that supply as optional.

**Not the cause:** SSD, M.2 3.3 V/PL11, seating, and GMA340 hardware are proven
by Linux/Armbian. `max-link-speed=2`, `num-lanes=1`, `phy_use_sel=0`,
`clk-freq-100M`, and `pcie3v3-supply` are already correct in the Android DTB.
PERST polarity is correct for the 5.15 legacy driver per the Radxa 5.15 DTS; do
not change it to active-low without scope evidence or unless switching to the
6.6 DesignWare host driver.

Heat is expected while PL11 powers the PM991/PM991a and Android has no NVMe
driver to apply APST/ASPM. The drive may sit in an active/retry state; this is
not an SSD fault and does not change the root cause.

### 9.4 Exact next fix

The patch file exists and passes `git apply --check -p4` against the clean
`research/src/aw-device-config-a527` tree:
`patches/android/option-a-v2/board-dts-pcie.patch`.

1. Apply `patches/android/option-a-v2/board-dts-pcie.patch` (with `-p4`) to the
   Android BSP kernel source
   `device/softwinner/a527/configs/radxa_a5e/linux-5.15/board.dts`.
   It:
   - replaces `reg_mac340` with `gma340_oe` on
     `<&pio PB 7 GPIO_ACTIVE_LOW>` and `gma340_pcie` on
     `<&pio PB 6 GPIO_ACTIVE_HIGH>`, both `regulator-always-on` /
     `regulator-boot-on`;
   - sets `usbc2`, `xhci2` and `u2phy` to `status = "disabled"` so USB3 does
     not contend for the shared combophy/mux (Armbian `USE_PCIE` behavior);
   - adds `tmp_pcie_1v8` fixed always-on regulator and
     `pcie1v8-supply = <&tmp_pcie_1v8>`;
   - uncomments `resets = <&ccu RST_BUS_PCIE_USB3>;` in `&combophy`;
   - adds `num-lanes = <1>` and `max-link-speed = <2>` to `&pcie`;
   - keeps `reset-gpios = PH11 GPIO_ACTIVE_HIGH` and `wake-gpios = PH12
     GPIO_ACTIVE_HIGH` for the 5.15 legacy driver.
2. If the kernel build expects the USB3 driver's `gma340-sel` name (the log
   shows `get gma340-sel is fail, 22`), verify after the DTS change whether
   those warnings disappear; if not, add/rename the PB6 regulator's
   `regulator-name` to `gma340-sel` or provide the expected supply name. The
   regulator-fixed nodes still drive the real PB6/PB7 GPIOs, which is the
   functional requirement.
3. Rebuild the kernel `bImage` with the updated DTB and update the disposable
   microSD boot image (`PRODUCT_PREBUILT_PATH/bImage` / boot image), **not**
   SPI NOR and **not** the SSD. Keep the production microSD untouched.
4. Boot with the PM991/PM991a installed and capture UART + Android logcat.
   Expected:
   - no `get gma340-oe/sel is fail`;
   - combophy initializes; no `PCIe link failure !` / `Speed change timeout`;
   - endpoint `0000:01:00.0` appears;
   - `current_link_speed=5.0 GT/s`, width 1 (Gen2 x1);
   - `/dev/nvme0n1` and `/sys/class/nvme/nvme0` exist;
   - `logical_block_size=512`, physical 512/4096; capacity ~120/128 GB;
   - `nvme id-ctrl` shows PM991/PM991a model/firmware;
   - AER counters stay zero.
5. Only after that, run the read-only baseline for model/firmware/LBA/GPT and
   decide on the 30-min fio/SMART/thermal soak. Do not format or flash.

If the patched Android still fails, then check in order: PB6/PB7/PERST/PL11
waveforms with a scope, combophy `resets` actually present in the packed DTB
(`/proc/device-tree`), and compare against the Armbian live `lspci -vv`/dmesg
on the same drive.

### 9.5 DTBO direct test results (2026-12-18)

The user explicitly authorized the direct test despite the recovery risk. The
test used a proper Android `dt_table` image (3 entries) padded to the 2 MiB
`dtbo_a` partition size; raw 72-byte `noop-overlay.dtbo` would not be a valid
dt_table. No SPI NOR, `vbmeta_a`, or SSD changes were made.

Hashes:

| Image | SHA-256 |
|---|---|
| original `dtbo_a` (2 MiB) | `6d4ab22f96f2a12eabc0650a781847601b1193082098b263d1d16cd906e78721` |
| original `dtbo_b` (2 MiB) | `5647f05ec18958947d32874eeb788fa396a05d0bab7c1b71f112ceb7e9b31eee` |
| Stage 1 3x-noop dt_table padded to 2 MiB | `ad2ac7849332bbab0bc2ee06e8ebe74c4e437f8e812a27f04319e5d868b20f40` |
| Stage 2 pcie-gma340 dt_table padded to 2 MiB | `31045c8ba3a1c6f7ba092d43b2637b3ae724c3ee17b4e4234ad2d7c3b120bd6a` |

**Stage 1 (noop dt_table on `dtbo_a`): PASS.**
- Written with `su 0 dd if=/sdcard/dtbo-noop-2m.img of=/dev/block/by-name/dtbo_a bs=4096 conv=fsync`.
- Cold reboot with full COM7 capture: `logs/uart-stage1-noop-20261218.txt`.
- Android booted normally; ADB online; `sys.boot_completed=1`; slot `_a`;
  `dtbo_a` hash remained `ad2ac784...`; no AVB/U-Boot rejection.
- PCIe still failed as expected (no-op overlay changes nothing).
- Check log: `logs/live-stage1-noop-check.txt`.

**Stage 2 (pcie-gma340 dt_table on `dtbo_a`): FAIL — no endpoint/NVMe.**
- Written with the same `dd` command from `/sdcard/dtbo-stage2-2m.img`.
- Cold reboot capture: `logs/uart-stage2-pcie-20261218.txt`.
- Overlay **was applied**: live DT now shows `mac340=disabled`; `gma340-oe`
  on `&pio PB7` active-low; `gma340-pcie` on `&pio PB6` active-high; GPIOs
  `gpio-39 out lo ACTIVE LOW`, `gpio-38 out hi`; `usbc2`/`xhci2`/`u2phy`
  `status=disabled`; combophy `resets=<&ccu 58>`, `phy_use_sel=0`;
  `pcie1v8-supply` present; `pcie3v3-supply` present; lanes=1, Gen2, PH11/PH12
  active-high.
- Despite that, dmesg still shows:
  `inno-combphy 4f00000.phy: this is unknown version number`,
  `Sub System Version: 0x0`, `sunxi-pcie 4800000.pcie: PCIe link failure !`,
  `Speed change timeout`, `PCIe speed of Gen1`.
  `/sys/bus/pci/devices` still has only `0000:00:00.0`; no `/dev/nvme0n1`;
  `current_link_speed=2.5 GT/s`, width 1; AER zero. The remaining
  `get gma340-oe is fail, 22` lines come from the USB3 driver path even though
  the actual PB6/PB7 GPIOs are now driven correctly.
- Diagnostic rebind of `4800000.pcie` **after** the mux was already set
  reproduced the same link failure/speed timeout/Gen1, so late mux setup is
  not the explanation.
- Android boot with the Stage 2 overlay did not complete (`sys.boot_completed`
  empty, network/ADB down, UART shell available, `sysrq` task dump/Kill All
  Tasks around 167 s); the exact cause of the incomplete boot was not isolated.
- Logs: `logs/uart-stage2-dt-check.txt`, `logs/uart-stage2-dt2-check.txt`,
  `logs/uart-stage2-rebind-check.txt`, `logs/uart-stage2-shell-check.txt`.

**Restore: PASS.** Because Android boot was incomplete, `/sdcard` FUSE was not
mounted and the device backup was FBE-encrypted in `/data/media/0`; the
original `dtbo_a` was restored over UART from the verified host backup
(gzip + base64, 3.7 KB) to `/dev/block/by-name/dtbo_a`, hash re-verified as
`6d4ab22f...`. `su 0 reboot` via UART brought Android back normally:
`sys.boot_completed=1`, ADB online, `dtbo_a` original hash, `dtbo_b` unchanged.
Logs: `logs/uart-restore-dtbo-uart.txt`, `logs/live-post-restore-check.txt`.

**Stage 3 — PH11 ACTIVE_LOW full overlay: BOOT PASS, PCIe FAIL.**
Image `cce176ad...`; Android boots normally (`sys.boot_completed=1`, ADB
online), but dmesg still shows combphy version `0x0`, `PCIe link failure !`,
`Speed change timeout`, `Gen1`; only root port; no endpoint/NVMe. PH11 polarity
is not the fix. Logs: `logs/uart-stage3-ph11-low-20261218.txt`,
`logs/live-stage3-ph11-low-check.txt`.

**Stage 4 — minimal mux+USB3-off overlay: BOOT PASS, PCIe FAIL.**
Image `e090fb89...`; leaves reset, combophy and pcie1v8 untouched. Android boots
normally; same link failure. This shows disabling USB3 is not the cause of the
Stage 2 boot hang (that hang was likely secondary/flaky), and mux+USB3-off
alone do not fix PCIe. Logs: `logs/uart-stage4-minimal-20261218.txt`,
`logs/live-stage4-minimal-check.txt`.

**Stage 5 — full overlay + combophy clocks + `reset-names`: BOOT PASS, PCIe
FAIL.** Image `0a0a74f9...`; adds
`clocks=<&ccu 181>,<&ccu 8>; clock-names="phyclk_ref","refclk_par";
resets=<&ccu 58>; reset-names="phy_rst"` to combophy. Android boots; live DT
shows the properties, but PCIe still fails with combphy `Sub System Version:
0x0`. `clk_summary`: `pcie-aux` 24 MHz enabled, `usb3-ref` 100 MHz enabled,
`combphy0/1` 1.188 GHz but enable count 0/state N. The legacy PHY/driver still
does not enable the combphy gates. Logs: `logs/uart-stage5-phyclk-20261218.txt`,
`logs/live-stage5-phyclk-check.txt`, `logs/live-stage5-phyclk-dt-check.txt`.

**Driver/config finding:** live kernel has `CONFIG_AW_PCIE_RC=y` (legacy
`sunxi-pcie` driver, which binds), `CONFIG_PCIE_DW=y`, `CONFIG_PCIE_DW_HOST=y`,
`CONFIG_PCIE_DW_PLAT=y`, but `# CONFIG_PCIE_DW_PLAT_HOST is not set` and no
`CONFIG_PCIE_DW_SUNXI_HOST` symbol. The Radxa Sep-2026 6.6 fix switches to
`CONFIG_PCIE_DW_SUNXI_HOST` + PH11 active-low. The Android 5.15 legacy
`AW_PCIE_RC` path binds but cannot train the link even with the full DTS fix.

**Final restore:** original `dtbo_a` restored from `/sdcard/dtbo_a-backup.img`
after Stage 5; hash `6d4ab22f...`; Android booted normally (`sys.boot_completed=1`),
ADB online, `dtbo_b` unchanged. Final capture:
`logs/uart-final-restore-20261218.txt`.

**Conclusion / next most likely fix:** U-Boot/AVB accepts changed `dtbo_a`
(Stage 1). DTS-only changes are **necessary but not sufficient**: mux/OE,
USB3-off, combophy resets/clocks/`reset-names`, `pcie1v8`, and PH11 polarity
were all tested; the legacy 5.15 `sunxi-pcie` driver still fails link training
with combphy version `0x0`. Next fix is to backport/port the DesignWare Sunxi
host PCIe driver path (`CONFIG_PCIE_DW_SUNXI_HOST` / matching DT binding and
PH11 active-low) used by the working Armbian/6.6 build, or obtain the exact
Radxa 5.15 PCIe driver fix if one exists. Do not change kernel config yet
without a build/test plan.

Full results: `logs/dtbo-test-results-20261218.txt` and
`logs/dtbo-test-matrix-20261218.txt`.

### 9.6 Runtime module test preflight (2026-12-18/19) — waiting for modules

Live 5.15 module support is present:

```text
CONFIG_MODULES=y
CONFIG_MODULE_UNLOAD=y
CONFIG_MODVERSIONS=y
CONFIG_MODULE_SCMVERSION=y
CONFIG_MODULE_SIG=y
# CONFIG_MODULE_SIG_FORCE is not set
vermagic: 5.15.119-aiot-t527-android13-v1.0 SMP preempt mod_unload modversions aarch64
```

`insmod/rmmod/modprobe/modinfo/lsmod/devmem` exist. `/dev/mem` and `/dev/kmem`
do **not** exist, so the `devmem` PHY workaround (`0x18` at `phy_clk+0x0c94`) is
not usable from userspace; a PHY-fix module is required.

Current state: legacy `sunxi-pcie` is bound to `4800000.pcie`, `inno-combphy`
is bound to `4f00000.phy`; original `dtbo_a` is in place; Android online.

`patches/android/option-a-v2/module-test/live/` currently contains only:

- `config.gz`, `config.txt`,
- `phy-sunxi-plat.ko` (vermagic matches; depends empty),
- `sunxi-sid.ko` (vermagic matches; depends `sunxi-smc`).

No `pcie-dw-sunxi.ko`, no `sunxi-phy-fix.ko`, and no DW test dtbo have arrived
yet. Both provided modules are already loaded by Android, so re-inserting them
would only return `EEXIST`; no module load was attempted.

Important runtime DT requirement: `pcie-dw-sunxi.c` matches only
`allwinner,sun55iw3-pcie`, `allwinner,sun60iw2-pcie`, `allwinner,sun65iw1-pcie`,
while the live node is `allwinner,sunxi-pcie-v210-rc` with one `dbi` reg and
legacy ranges/interrupts. Unbinding legacy and insmodding the DW module will
not bind without a DT overlay converting the pcie node to DW resources. A
prepared (not yet validated) overlay is
`patches/android/option-a-v2/dtbo-test/pcie-dw-runtime.dts` →
`dtbo-dw-runtime-2m.img` (`e70fceb3b1100fa5cdfe8af2b5b2c645eb9a3851287c6f7f183ffc20d9faf277`).
It combines the GMA340/USB3/combophy fix with DW-compatible `compatible`,
six reg/reg-names, ranges/interrupts, aux clock, PH11 active-low and
`pcie_intc`. It still needs offline `fdtoverlay`/U-Boot validation before
writing `dtbo_a`; prefer a source-worker-provided dtbo if one arrives.

**Modules arrived after the preflight, but they are NOT loadable on this
kernel.** `module-test/pcie-dw-sunxi.ko` (SHA-256 `b37602...`) and
`sunxi-phy-fix.ko` (`0a765a...`) were built with:

```text
vermagic: 5.15.119-aiot-t527-android13-v1.0+ SMP preempt mod_unload modversions aarch64
module_layout CRC: 0xc0bef431
```

The live kernel expects `module_layout` CRC `0x0222dd63` and vermagic without
the dirty `+`; with `CONFIG_MODVERSIONS=y` and `CONFIG_MODULE_FORCE_LOAD=n`,
`insmod` will fail with `disagrees about version of symbol module_layout`.
The live kernel also has `CONFIG_CFI_CLANG=y`, `CONFIG_SHADOW_CALL_STACK=y`
and thin LTO, while these modules were built without CFI/SCS, so even a
version-check bypass could fault. The module README explicitly marks them
diagnostic/not loadable.

Per the instruction "If module vermagic mismatches or init fails, stop and
report", **no insmod was attempted**. No crash/reboot occurred; no PCIe/NVMe
change. `/dev/mem` is absent and `CONFIG_DEVMEM` is not set, so the PHY
`0x0c94` devmem workaround is also unavailable at runtime.

The prepared DW runtime overlay
(`patches/android/option-a-v2/dtbo-test/pcie-dw-runtime.dts`, hash
`e70fceb...`) remains unvalidated; the module README recommends the
already-built bImage + DTBO path (`research/artifacts/bImage-*`,
`dtbo-dw.img`) instead of these runtime modules.

Full preflight: `logs/module-test-preflight-20261218.txt`.

### 9.7 Slot-B / A/B fallback assessment (2026-12-19, read-only)

Slot B is **empty**: all slot-B partitions are entirely zero. `boot_b`,
`init_boot_b`, `vendor_boot_b`, `dtbo_b`, `vbmeta_b` have no `ANDROID!`,
`VNDRBOOT`, `D7B7AB1E` or `AVB0` headers. Slot A still has valid images.
Hashes and sizes are recorded in `logs/slot-b-assessment-20261218.txt`.

`misc` A/B metadata at offset 2048 parses as:

```text
slot_suffix "a", magic 0x42414342, version 1, nb_slot 2
slot A: priority 15, tries 1, successful 1, verity 0
slot B: priority 15, tries 7, successful 0, verity 0
```

U-Boot `android_ab.c` ranks higher priority, then higher `successful_boot`,
then higher tries; it skips slots with zero tries/corruption, decrements tries
for a selected non-successful slot, and commits metadata. Current A wins because
both priorities are 15 and A is successful. Booting B requires a `misc` write
(B priority 15 / A priority 14, B tries small) plus B images.

Failure behavior in `sunxi_android_boot.c`: AVB/boot verification failure sets
`verifiedbootstate=red`, shows `red_warning.bmp`, waits 30 s and calls
`sunxi_board_shutdown()`. It does **not** immediately mark the slot unbootable
or silently fall back to A. The tries counter was already decremented; a manual
power-on is needed. With B `tries=1`, one failed boot then the next power-on
selects A (A successful). With `tries=7`, seven failed boots.

Risks: B is empty, custom `boot_b` needs a matching signed `vbmeta_b`; the
vendor key path `vendor/security/toc_keys/SCPFirmwareContentCertPK.pem` is not
present in this workspace. Copying `vbmeta_a` to `vbmeta_b` only validates an
identical copy of A, not a new kernel. A B-only write leaves A intact, but the
card is non-bootable until B succeeds or metadata is restored; the expected
failure is red warning + shutdown, not automatic fallback. Recovery relies on
a confirmed fastboot/FEL/UART path; currently host `fastboot devices` sees no
USB gadget and `/dev/mem` is absent.

Best no-write path: connect the board OTG USB data port to the host, enter
U-Boot fastboot (`adb reboot bootloader`), confirm `fastboot devices`, then
`fastboot boot <test-boot.img>`. U-Boot supports `FASTBOOT_COMMAND_BOOT` and
`fastboot_boot()` via `bootm`; it still goes through `sunxi_android_boot`/AVB,
but slot A is untouched. If USB fastboot cannot be made visible, do not write
empty slot B; only proceed with the vendor signing key and a signed
`boot_b`+`vbmeta_b`, or an exact A-copy plus a changed `dtbo_b`/matching
`vbmeta_b`, with B tries=1 and a ready misc restore. Do not write SPI, boot_a,
or the SSD.

No slot-B or misc writes were made; the board remains on `_a`.

### 9.8 Bootloader unlock capability (2026-12-19, no unlock attempted)

Live props: `ro.boot.flash.locked=1`, `ro.boot.vbmeta.device_state=locked`,
`ro.boot.verifiedbootstate` empty, `ro.boot.slot_suffix=_a`,
`ro.boot.secure_os_exist=0`.

**Fastboot gadget is not visible to this host.** Windows PnP shows no
Allwinner/Android fastboot USB device and `fastboot devices` is empty.
`adb reboot bootloader` reaches U-Boot's fastboot path on UART
(`sunxi_fastboot_init`, `usb init ok`, `sunxi_usb_fastboot_status=0`) but
without an OTG USB host connection it returns to normal boot after ~2 s. No
`fastboot getvar`/`oem device-info`/unlock command could be sent. Capture:
`logs/uart-unlock-probe-bootloader-20261219.txt`.

Source audit (`aw-u-boot-2018`):

- Only `fastboot oem unlock` is implemented. It requires secure mode
  (`gd->securemode != 0`); if secure mode is 0 it returns FAIL "invalid".
  It checks the FRP/unlock-ability byte, writes the fastboot/device_unlock
  flags to secure storage, and calls `sunxi_oem_op_lock()`.
- `fastboot flashing unlock` is broken: the dispatcher passes
  `rx_req_buffer + 4`, turning it into `"hing unlock"` (not matched).
- `fastboot oem device-info` and `fastboot getvar unlocked` are unsupported;
  `getvar` has no `secure`/`unlocked` entries.
- Unlock wipe targets `CONFIG_LAST_PARTITION_NAME` (UDISK/userdata) first
  16 MiB plus metadata, not necessarily the full Android userdata. Secure
  storage is microSD-backed; SPI NOR/NVMe secure-storage stubs cannot persist
  the unlock flag.
- `fastboot boot` exists but expects a legacy uImage `IH_MAGIC` at offset 2048
  after a 2 KiB header, not an Android `boot.img`; not directly useful for the
  test images.

Expected consequence of `fastboot oem unlock` (if ever accepted): data loss in
the UDISK/userdata wipe region + metadata, lockflag/verifiedbootstate change to
unlocked/orange, and possible non-persistence if boot storage/secure storage
changes. Do not run it until the OTG USB gadget is visible, `getvar`/`oem
device-info` are read, and the wipe is explicitly accepted. Never flash SPI/SSD
for this test. No writes/unlock performed; board remains on `_a`.

Full details: `logs/unlock-assessment-20261219.txt`.

### 9.8.1 OTG attached: Android USB gadget enumerates, then board shuts down on power/battery (2026-12-19 00:13–00:16)

After the user connected the board OTG USB port to the host, USB enumeration
succeeded in Android:

- Windows PnP: `USB\VID_1F3A&PID_4EE7\60D7596D71054831D56`, friendly name
  **Radxa A5**, class `USBDevice`, status OK, driver `WINUSB`
  (`winusb.inf`), parent `USB\ROOT_HUB30\4&11464b9&0&0`.
- `adb devices -l`: board present as USB serial `60d7596d71054831d56` and as
  TCP `192.168.1.209:5555`.
- On device: `sys.usb.config=adb`;
  `/sys/class/udc/4100000.udc-controller/state=configured` (previously
  `not attached` without OTG connected).
- This VID/PID (`1F3A:4EE7`) is the Android/Allwinner device gadget, not a
  fastboot gadget.

**Power symptom (board did not stay up):** at 00:14:08 Android reported:

```text
AC powered: false
USB powered: true
status: 3 (discharging)
present: false
level: 0
Max charging current: 0
voltage: 0
```

At 00:14:2x the device props showed `sys.powerctl=shutdown,battery`,
`sys.shutdown.requested=0battery`, `persist.sys.boot.reason=shutdown,battery`.
By 00:14:40 the board was gone from Windows PnP
(`USB\VID_1F3A&PID_4EE7` absent) and from the network (`adb` offline, ping
timed out), and COM7 UART produced no bytes (0 bytes in 4 s and in a 25 s
monitor). The shutdown was a graceful `shutdown,battery`, not a crash;
it is consistent with insufficient host-port power / battery-less Android
battery logic (gadget enumerated, but charging current was 0, status
discharging, level 0). Because the board shut down before the controlled
`adb reboot bootloader` could be issued with OTG connected, a fastboot gadget
with OTG attached has **not** yet been observed. `fastboot devices` remained
empty. No unlock command was sent; no flash/write was performed.

**STATUS: BLOCKED ON POWER (2026-12-19, user-confirmed).** The user confirmed
the board is OFF because host USB power is insufficient. Probing has stopped;
no further fastboot/ADB/UART attempts or recovery actions were taken. Resume
only after the user restores a proper 5 V/4 A (or PD 30 W) supply to the
board's power input with OTG data connected separately or via a powered hub.
Next attempt then: repeat `adb reboot bootloader` with COM7 capture and
`fastboot devices` polling and, only if a fastboot gadget appears, run
read-only `getvar`/`oem device-info` commands first. Evidence:
`logs/otg-usb-power-probe-20261219.txt`,
`logs/live-otg-power-monitor-20261219-0015.txt`,
`logs/unlock-usb-power-prestate-20261219.txt` (partial, quoting error),
`logs/otg-unlock-probe-20261219.txt`.

### 9.9 Slot-B v2 legacy-phy diagnostic boot (2026-12-19 12:04-12:20)

The rebuilt legacy-PHY diagnostic set was written to slot B and booted via
microSD slot A/B metadata; slot A images were never written, SPI/SSD untouched,
no unlock performed. Full evidence:
`logs/slot-b-v2-legacy-phy-test-20261219.txt`,
`logs/slot-b-v2-write-20261219.txt`, `logs/slot-b-backup-20261219/`.

**Backups.** Original `boot_b`, `vendor_boot_b`, `init_boot_b`, `dtbo_b`,
`vbmeta_b`, `misc`, `metadata`, `env_a`, and the original `env_b` first half
were saved to `logs/slot-b-backup-20261219/` with hashes verified against the
device. Slot A hashes were recorded
(`boot_a 002b3413...`, `vendor_boot_a e9686353...`, `init_boot_a c17135b8...`,
`dtbo_a 6d4ab22f...`, `vbmeta_a 75427b37...`) and were not written.

**Writes.** ADB root `dd` wrote to slot B only:
- `boot_b` <- `boot_b-legacy-phy.img` (`a53034fb...`)
- `vendor_boot_b` <- `vendor_boot_b-diag-legacy-phy.img` (`60a4d09f...`)
- `init_boot_b` <- `init_boot_b-diag.img` (`a2f36c4b...`)
- `dtbo_b` <- `dtbo_b-stock.img` (`6d4ab22f...`)
- `vbmeta_b` <- `vbmeta_b-unsigned-diag-legacy-phy.img` (`bff290b0...`)
- `misc` block at 0x800: suffix `b`, A=0x9e (prio14 tries1 succ1), B=0x1f
  (prio15 tries1 succ0), CRC `0x22fde4e3` (via `scripts/make_misc_slot_b.py`)
- `env_b` <- copy of `env_a` (256 KiB each, both `8eb6ef2d...`), needed because
  `sunxi_replace_android_ab_system()` includes `env` in `ab_partition_list`
  (`sys_partition.c:287`), so slot B maps `env` to `env_b`.

**First slot-B boot: env_b failure.** `logs/uart-slot-b-v2-legacy-phy-20261219.txt`
shows U-Boot selected slot B (`Attempting slot b, tries remaining 1`), then
`Loading Environment from SUNXI_FLASH... *** Warning - bad CRC, using default
environment`, `Failed (-5)`, missing `bootcmd`, dropping to the U-Boot `=>`
prompt. `env_b` was invalid/blank originally. Sending `reset` at the prompt
made U-Boot skip B (tries decremented to 0), select A, load `env_a` OK, and boot
Android slot A (`logs/uart-reset-from-prompt-after-slot-b-20261219.txt`).

**Second slot-B boot: kernel boots, no NVMe.** After populating `env_b` and
rewriting the same misc block, `logs/uart-slot-b-v2-legacy-phy-20261219-02.txt`
(857 lines) shows:
- `[00.638] secure enable bit: 0`
- `[03.009] ANDROID: Attempting slot b, tries remaining 1`
- `[03.250] Loading Environment from SUNXI_FLASH... OK`
- `[05.916] Starting kernel ...`
- `Linux version 5.15.119-gb88490fecda6 ... #3 SMP PREEMPT Fri Dec 18 23:29:21 +07 2026`
- `[2.175851] inno-combphy 4f00000.phy: Sub System Version: 0x10000`
- `[6.986321] sunxi-pcie 4800000.pcie: PCI host bridge to bus 0000:00`
- `[7.030572] pci 0000:00:00.0: [16c3:abcd] type 01 class 0x060400`
- `[7.084813] pcieport 0000:00:00.0: PME: Signaling with IRQ 472`
- `[18.125792] reboot: Power down`

No endpoint on bus 1 (`0000:01:00.0` absent), no `nvme`/`nvme0n1` messages or
devices, and no `PCIe link failure`/`Speed change timeout` lines. The
diagnostic `/init` ran (modules loaded, waited for nvme, powered off at 18.1 s),
but its formatted stdout (`[mod]`, `DIAG DONE`, LSPCI/NVME sections) was not
visible on UART; only kernel printk was captured. **legacy-phy still fails to
enumerate the PM991/PM991a.**

**Restore status (pending power cycle).** The diag init powered the board off,
so it is currently unreachable (no ADB/USB/ping). U-Boot decremented B tries to
0; current misc is suffix `b`, A=0x9e (prio14 tries1 succ1), B=0x0f (prio15
tries0 succ0). On next power-on U-Boot will skip B, select A, rewrite suffix
`a`, load valid `env_a`, and boot slot A automatically. `env_b` now also has a
valid copy of `env_a`; original `misc.img` backup is preserved for optional
canonical restore after power-on. dw-host variant not yet tested.

### 9.10 Slot-B v2b DW-host diagnostic boot (2026-12-19 13:4x-13:53)

Slot A Android was recovered by the parent (`sys.boot_completed=1`,
`slot_suffix=_a`, stock kernel) with slot A hashes unchanged. The v2b
DW-host images in `patches/android/option-a-v2/slot-b-v2b/` were verified
against `hashes.txt` and written to slot B via ADB root `dd`; `misc` was set
to select B with the same proven block as §9.9; `env_a == env_b`
(`8eb6ef2d...`) so U-Boot loaded the environment OK for slot B. Slot A was
not written. Write log: `logs/slot-b-v2b-dw-host-write-20261219.txt`.

**UART capture:** `logs/uart-slot-b-v2b-dw-host-20261219.txt` (2211 lines);
summary `logs/slot-b-v2b-dw-host-test-20261219.txt`.

Key boot flow and results:
- `[02.993] ANDROID: Attempting slot b, tries remaining 1`;
  `[03.234] Loading Environment from SUNXI_FLASH... OK`;
  `[05.897] Starting kernel ...`;
  `Linux version 5.15.119-gb88490fecda6 ... #4 SMP PREEMPT`.
- Revised v2b init logging worked via `/dev/kmsg` and `/dev/ttyAS0`:
  `[init] diag init starting`, `[mod] OK` for **31/31** modules,
  `[init] console opened: /dev/ttyAS0`, full DT/DEBUGFS/LSPCI/NVME sections.
- DT quick check: `pcie/status=okay`, `compatible=allwinner,sun55iw3-pcie`,
  `num-lanes=1`, `max-link-speed=2`, dual `boot_devices` includes
  `soc@3000000/4800000.pcie`. GPIOs: `gpio-38 gma340-pcie out hi`,
  `gpio-39 gma340-oe out lo ACTIVE LOW`, `gpio-363 3v3-pcie out hi`.
  Combphy clocks: `pcie-aux` 24 MHz on, `combphy0/1` 1.188 GHz but enable
  count `N`. `pcie-1v8` fixed regulator reports 3300 mV; driver uses dummy
  `pcie0v9`/`pcie12v` supplies.
- DW-host messages:
  `inno-combphy 4f00000.phy: get select3v3-supply fail`,
  `Sub System Version: 0x10000`,
  `sunxi-dw-pcie 4800000.pcie: host bridge ...`,
  `iATU unroll: enabled`, `Detected iATU regions: 8 outbound, 8 inbound`,
  **`sunxi-dw-pcie 4800000.pcie: Phy link never came up`** (4.237636),
  `PCI host bridge to bus 0000:00`, root port `0000:00:00.0 [16c3:abcd]`,
  `sunxi-dw-pcie 4800000.pcie: probe success (version: 0.1.1)`.
- LSPCI: only `0000:00:00.0 [16c3:abcd]`; link current=2.5 GT/s width=1,
  max=5.0 GT/s width=1; `LnkCap=0x00737c12`, `LnkCtl=0x0000`,
  `LnkSta=0x1011 (cur_speed=1 width=1 training=0 dllla=0)`,
  `LnkCap2=0x80000006 LnkCtl2=0x0002 LnkSta2=0x2001`.
- NVMe: no `/sys/class/nvme` controllers, no nvme block devices,
  `/dev/nvme0` and `/dev/nvme0n1` absent. No `0000:01:00.0` `[144d]`.
- `=== DIAG DONE modules_ok=31 modules_fail=0 pci_devices=1 nvme0=ABSENT ===`
  at ~19 s; `[27.983824] reboot: Power down`.

**Conclusion:** DW-host binds and probes the DesignWare host but link training
fails with `Phy link never came up`, `LnkSta dllla=0/training=0`; no endpoint
or NVMe appears. Both rebuilt legacy-PHY and DW-host kernels therefore fail
to enumerate the PM991/PM991a. Remaining suspects: combo PHY/clock/reset/
regulator configuration (`combphy` gates disabled, `select3v3-supply` fail,
dummy 0.9/12 V supplies, fixed `pcie-1v8` modeled at 3300 mV) or hardware
link/power.

**Board state:** powered OFF by diag init (ping timeout, no VID_1F3A PnP,
ADB offline); left off. B tries were decremented to 0; next power-on should
skip B, select A, rewrite suffix `a`, load valid `env_a`, and boot stock
Android slot A. Slot A partitions were never written; backups preserved in
`logs/slot-b-backup-20261219/`.

### 9.11 U-Boot NVMe diag auto2 live apply (2026-12-19 14:31-14:38) — FAILED TO RETURN

The safe fixed auto2 package (`images/test-uboot-nvme-diag-auto2/`, raw
`f83150b3...`, TOC1 `f30f82ff...`) was verified and `scripts/live_nvdiag_sd.py`
confirmed pointing only to it. `--self-test` passed on the real backup
geometry: boot0 len `0x11000` (136 sectors, stash 152), primary TOC1
`valid_len 0x198000` (3264 sectors), backup TOC1 all zero, stash 3521 sectors
at 28672..32192, stash sha256 `4a86cc21...`. `--backup-only` passed and created
`backups/mmcblk0-reserved-20MiB-20261219-143115.bin` plus stash/json.

**Apply** (`--apply --reboot`, log `logs/nvdiag-auto2-apply-20261219.txt`)
wrote and read-back verified:
- stash at sectors 28672..32192 (`4a86cc21...`)
- diagnostic primary TOC1 at 32800..34633 (`f30f82ff...`); backup TOC1 left zero
- diagnostic boot0 at 16..167 (`e9bc1796...`)
- backup kept: `backups/mmcblk0-reserved-20MiB-20261219-143203.bin`
  (sha256 `4a35e5c5b12928ba7b2b72ecb69f11dd3c7336078eafbb7b1c06f4c15f792d6d`).

**UART capture** (`logs/uart-uboot-nvme-diag-auto2-20261219.txt`, 180 s from
14:31:58) shows Android shutdown (`sys.powerctl='reboot,shell'`,
`reboot: Restarting system with command 'shell'`) and then **no output at all**
after reset: no `HELLO! BOOT0`, no U-Boot banner, no `NVME-DIAG` restore/PCIe/
NVMe markers, no register dump. After 240 s Android did not return: ping
timeout, ADB offline/absent, no `VID_1F3A` PnP, COM7 0 bytes. `--verify-restored`
was not run. The diagnostic boot did not reach console output/self-restore.

**Likely cause:** package `boot0_sdcard.bin` differs from the live stock boot0:
live original 152-sector range sha256 `655a7d27...`, length field `0x11000`
(69,632 B / 136 sectors, trailing 16 zero); package boot0 sha256 `e9bc1796...`,
length field `0x13000` (77,824 B / 152 sectors), with 65,197 differing bytes.
The package boot0 appears incompatible/hung before console/restore. The
original boot0 + primary TOC1 are still preserved in the CRC stash on the card
(sectors 28672..32192) and in the host 20 MiB backup; card currently has diag
boot0/TOC1 at 16..167 and 32800..34633. **Stopped per instruction; no further
writes, no power-cycle, no SPI/SSD access.** Full failure summary:
`logs/nvdiag-auto2-apply-FAILED-20261219.txt`.

---

## 10. Command appendix

Read-only automated probe (ADB; auto `su 0`):

```sh
CONFIRM_IDLE=YES scripts/live_probe_readonly.sh \
  --target 192.168.1.209:5555 \
  --out logs/live-probe-$(date +%Y%m%d-%H%M%S)
```

UART fallback (one process must own COM7):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\serial_exec.ps1 `
  -File scripts\live_serial_baseline_commands.txt `
  -TimeoutMs 8000 -Log logs\live-probe-serial-baseline.txt
```

Empty-slot / populated-slot classification:

```sh
# Empty slot: no endpoint, no nvme0n1; link failure/speed timeout expected.
ls /sys/bus/pci/devices
ls /dev/block/nvme* 2>&1

# Populated slot: endpoint must exist and link must be 5.0 GT/s x1.
cat /sys/bus/pci/devices/0000:01:00.0/current_link_speed
cat /sys/bus/pci/devices/0000:01:00.0/current_link_width
nvme id-ns -H /dev/nvme0n1 | grep -A4 'LBA Format'
```