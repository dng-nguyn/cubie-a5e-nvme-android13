# 44 — SD-assisted NVMe bootstrap: first-stage race, DT override, and NVMe flakiness (2026-12-19)

## Confirmed first-stage failure (devkmsg run)
`logs/uart-sd-bootstrap-nvme-20261219-191336.txt` (vendor_boot trimmed + DT `slot_suffix="_a"`,
`printk.devkmsg=on`) showed the real failure that ratelimiting had hidden:

```
[ 2.987] init: partition(s) not found in /sys, waiting for their uevent(s): boot_a, init_boot_a, media_data, metadata, super, treadahead, vbmeta_a, vbmeta_system_a, vbmeta_vendor_a
[ 6.271] init: realpath failed: /dev/block/by-name/super: No such file or directory
[ 6.281] init: Failed to mount required partitions early ...
```

The microSD partition uevent for `super` satisfies/removes the pending `super` entry in
`BlockDevInitializer::HandleUevent`, but `DeviceHandler::GetPartitionNameForDevice` only creates
the global `/dev/block/by-name/super` symlink when the device is in `boot_devices_` (NVMe only).
So `super` is consumed by microSD without a global symlink, and `realpath` fails. This confirms
the audit's duplicate-partition race hypothesis.

## U-Boot re-enables microSD via DT alias
`sunxi_update_fdt_para_for_kernel()` in `bsp`/`board/sunxi/board_helper.c` calls
`fdt_enable_node("sunxi-mmc0", 1)` for `STORAGE_SD`. `fdt_enable_node()` uses
`fdt_path_offset(working_fdt, name)`, which resolves the `sunxi-mmc0` alias. Therefore simply
setting `sdmmc@4020000 { status = "disabled"; }` is overwritten by U-Boot. Removing the
`sunxi-mmc0` alias (and using `status="disabled"`) prevents U-Boot from re-enabling it; tested
with `dtb-slot-a-noalias.dtb` — kernel probe no longer created `mmcblk0`.

## NVMe behavior after microSD is hidden
NVMe link/administration is intermittent on the Android 5.15 legacy-PHY stack:
- `logs/uart-sd-bootstrap-nvme-20261219-192727.txt` and `...193621.txt`: original stock-ABI rev1
  kernel, microSD still visible, NVMe enumerated p1..p28 at ~5.39-5.42 s; first-stage still failed
  at 5.8 s (microSD `super` race).
- `logs/uart-sd-bootstrap-nvme-20261219-194014.txt` / `...194248.txt`: noalias DT (microSD
  disabled), original rev1 kernel; one run failed link training (no endpoint), another reached
  NVMe queues but no namespace scan (admin command hung until cleanup).
- `logs/uart-sd-bootstrap-nvme-20261219-195734.txt`: rebuilt rev1 kernel with `msleep(2500)` in
  `sunxi_pcie_plat_hw_init`; endpoint + queues still reached, namespace scan hung.
- `logs/uart-sd-bootstrap-nvme-20261219-200509.txt` / `...200803.txt`: controller/vendor timing
  varied; immediate successful enumeration happened only when PCIe/NVMe probe occurred later in
  boot; with microSD hidden, success did not reliably reproduce.
- `pcie_aspm=off`, `nvme_core.default_ps_max_latency_us=0` in vendor cmdline did not fix it
  (`...201228.txt`: link failed, no endpoint). `pci=nomsi` made probe fail immediately with -22.
- Forcing Gen1 (`max-link-speed = <1>`) gave one very good run: NVMe enumerated all 28 partitions
  at 4.18 s (`logs/uart-sd-bootstrap-nvme-20261219-201527.txt`, endpoint 144d:a80b at 3.90 s),
  but init still called `reboot('bootloader')` at 7.29 s; that run had default ratelimiting, so
  the init error was not captured. Subsequent Gen1 runs (including with devkmsg) again had no
  namespace enumeration (admin command hung before `nvme0n1`).

Implication: the drive sometimes succeeds at PCIe link + Identify, but the legacy stack is
marginal. Power-cycle / rail stability / CPU power / MSI vs INTx (with working Gen1) remain
candidates. Also, we still need one devkmsg capture on a run where NVMe DOES enumerate under the
noalias DT to see whether init fails at `realpath(super)` (wrong `boot_devices` match) or later
(e.g., metadata/logical partitions/AVB).

## New build artifacts (in addition to earlier ones)
- `patches/.../sd-bootstrap/slot-b-rev1/boot_b-pcie-delay.img`:
  rev1 kernel + `msleep(2500)` after PCIe power-on; Image sha `c75aeed2…`; boot img sha
  `f334e8accfacb5e66fca6a1fd5e7b94294f49bb41e97d00a9b749003c85f6ccc`.
  (Earlier accidental rev2+delay Image/boot was overwritten by the rev1+delay rebuild.)
- `dtb-slot-a-noalias.dtb` / `.dts`: `slot_suffix="_a"`, NVMe-only boot_devices, `sdmmc@4020000`
  disabled, `sunxi-mmc0` alias removed, model `sun55iw3-cubie-nvme`.
- `dtb-slot-a-gen1.dtb` / `.dts`: noalias + PCIe `max-link-speed = <1>`.
- `vendor_boot_b-gen1.img` sha `7ef85587cd85db4c727d3c92738a5f43d99eb28b949804415f422f3c4ad03d92`.
- `vendor_boot_b-gen1-trim-devgmsg.img` sha `672ae7b9ac7dc7d7ed2697306e92b78fd198e417662826b7f5ac8b1ece9b131a`.
- `vendor_boot_b-gen1-nommc-devgmsg.img` sha `6e9f1f75dbe31f86f309e7a448fb8fc59bbc68688f6d0e247152ddd37728ebd5`.
- `vendor_boot_b-slot-a-dttest.img` sha `8c61e0283b486f2a5f0126da479a0da2989e3ab624ee46ed10986d95b6db22df`
  (model `sun55iw3-cubie-dttest`; confirmed vendor_boot DT is actually used).

## Runner fixes
- `scripts/run_sd_bootstrap_boot.py` misc backup now downloads the full 16 MiB partition with
  one remote shell argument (`su 0 dd ... 2>/dev/null`) and validates length + SHA against the
  device before overwriting. Earlier 24-byte `dd: bad arg` backups remain in
  `logs/sd-bootstrap-backups/` but are not used.
- Runner deletes `/data/local/tmp/sd-bootstrap-*` after writing/verifying partitions to avoid
  filling slot-A `/data` (previous runs had filled it to 96%).
- `run_slot_b_autoreboot_test.py` backup command fixed similarly (512-byte backup with size check).

## Storage cleanup
Deleted obsolete `D:\Cubie-A5E-NVMe\images\*.raw` except active
`android13-nvme-128g-stockabi-legacy-phy-pm9b1-v2c-rev1.raw` (SHA `131736c2…fdf9d`), and
deleted `D:\Cubie-A5E-NVMe\tmp` staging contents. D: free space increased ~9.5 GB → ~56 GB.
Kept `pulled-live`, `logs`, active raw, and its boot-swap backup.
