# Cubie A5E Android-NVMe Handoff — 2026-12-19 (latest, paused for compaction)

## 0. Mission / constraints
- Goal: reliable **microSD-free SPI NOR → U-Boot → NVMe → Android 13** on Radxa Cubie A5E
  (Allwinner A527 / `sun55iw3p1`), with working graphics/TFT, networking, encryption, recovery.
- User grants full permissions and explicitly authorized wiping the NVMe SSD (no backup needed).
  Unlock/raw secure-storage edits are NOT needed and should not be done (`research/18-boot-policy.md`).
- Never touch unrelated phone **192.168.1.8**. Host PC LAN is `192.168.1.16/24`.
- Keep microSD **slot A** recoverable. Never overwrite stock microSD boot0
  (`655a7d27…`, 136 sectors) with the old diagnostic boot0 (`e9bc1796…`, 152 sectors).
- Old `test-uboot-nvme-diag-auto` / `auto2` packages are unsafe/deprecated; do not use.
- Do **not** remove the microSD yet. SPI NOR candidate is not flashed/validated; U-Boot currently
  still lives on microSD. User asked when to remove it for SSD-only; answer: only after
  SD-assisted NVMe boot is proven AND SPI candidate is backed up/flashed/validated.
- User prefers small/simple subtasks on `nvidia/qwen/qwen4-35b-a3b`;
  `opencode/deepseek-v4.1-flash-free` hit a free limit; `tokenharbor/deepseek-v4.1-flash:free` works.

## 1. Current state at pause (2026-12-19 ~21:25 local)
- **Paused per user request.** The last hardware run was
  `logs/uart-sd-bootstrap-nvme-20261219-212244.txt` (21:22): slot-B failed NVMe probe
  (`controller is down` at 36.1 s; no partitions), rebooted to bootloader at 38.6 s,
  and began slot-A fallback. We did not verify the final ADB state after that run.
- Before next hardware action: verify board state via ADB `192.168.1.209:5555` and/or COM7.
  If slot A is not fully up, a **cold boot** (unplug power ~10 s, plug back in) is known to
  restore it and gives the PM9B1 the most reliable probe.
- Board current storage: microSD slot A is intact; SSD was wiped/written earlier and not
  written since. Slot A stock Android is the fallback; it has booted fully
  (`sys.boot_completed=1`, root `su 0`) many times. One fallback boot transiently had
  `system_server` crash with a VelvetTitan privapp-permission allowlist error; later boots
  went back to `boot_completed=1`, so treat that as intermittent unless it recurs.

### Serial console discovery (important)
COM7 (115200 8N1) has an Android **serial shell** when userspace is running:
`console:/ $`. From it, `su 0` works, even if ADB/WiFi is unavailable. Example use:
- Read/write COM7 with pyserial; wait for `console:/ $`; send `cmd\r\n`.
- If ADB/WiFi is down, configure eth0 + ADB TCP manually from root serial shell:
  ```
  su 0 ip link set eth0 up
  su 0 ip addr add 192.168.1.251/24 dev eth0
  su 0 ip rule add pref 30000 lookup main
  su 0 setprop service.adb.tcp.port 5555
  su 0 setprop ctl.restart adbd
  ```
  Without the `ip rule ... lookup main`, Android policy routing (`32000 from all unreachable`)
  drops replies and `ping`/ADB from the host fail even though adbd listens on `[::]:5555`.
  Host ADB can then `adb connect 192.168.1.251:5555`. This manual config is lost on reboot.
- Normal slot-A WiFi ADB is `192.168.1.209:5555`; it can take ~30 s after boot or be absent if
  WiFi is slow. Serial shell remains the most reliable recovery/observation path.
- The serial shell also reveals first-stage/second-stage logs live if UART capture is unavailable.

## 2. Hardware / SSD image
- SSD: Samsung PM9B1 `SAMSUNG MZ9L4128HCHQ-00BH1`, serial `S774NF0X151298`, firmware `HPS4NHBV`;
  250,069,680 × 512 B = 128,035,676,160 B; links at Gen2 x1 normally (and succeeds at forced Gen1).
- Active exact SSD image:
  `D:\Cubie-A5E-NVMe\images\android13-nvme-128g-stockabi-legacy-phy-pm9b1-v2c-rev1.raw`
  SHA-256 `131736c2bb76ce4c6592324d067d10e91af16383405f4e3c354e06b3c01fdf9d`.
  It was written to the SSD via the network writer at 18:03 and AFTER CRCs matched source
  (LBA0 `0x00d52c82`, GPT header `0x79f968ac`, entries `0x623727ee`, last LBA `0x873a30fa`).
  No SSD writes happened after that.
- Source raw image has 28 partitions:
  `bootloader_a/b, env_a/b, boot_a/b, vendor_boot_a/b, init_boot_a/b, super, misc,
  vbmeta_a/b, vbmeta_system_a/b, vbmeta_vendor_a/b, frp, empty, metadata, treadahead,
  private, dtbo_a/b, media_data, Reserve0, userdata`.
- **Known image/data holes:**
  - `metadata` (offset `0xf3c00000`) is **all zeros** in the source raw image → first-stage logs
    `Invalid ext4 superblock on '/dev/block/by-name/metadata'`. It continues, but this should
    be fixed/formatted for a proper boot (metadata is used for FBE/DSU/AVB state).
  - `treadahead` logs invalid ext4 and is skipped as formattable.
  - `media_data` is invalid FAT (`newfs_msdos` missing in first stage) and skipped as formattable.
  - `userdata` was written sparsely; first 128 MiB + last 16 MiB zeroed, middle retains old
    data. First boot runs `fsck.f2fs`/recovery and mounts F2FS; verify data encryption/FBE.
- Storage cleanup already done: deleted all obsolete `D:\Cubie-A5E-NVMe\images\*.raw` except
  active rev1 image, and deleted `D:\Cubie-A5E-NVMe\tmp` staging. D: free is now ~55.9 GB
  (was ~9.5 GB). Kept `pulled-live`, logs, active raw, and its boot-swap backup.
  C: free ~15 GB.

## 3. Major root-cause findings (chronological, with evidence)

### 3.1 misc backup bug fixed
`run_sd_bootstrap_boot.py` and `run_slot_b_autoreboot_test.py` had
`adb exec-out su 0 dd ... 2>/dev/null` split as separate argv, so the remote shell never
redirected stderr and `dd` failed with `dd: bad arg 2>/dev/null`, creating 24-byte backups.
Fixed: remote command is one shell argument; full 16 MiB misc is downloaded, length checked
(16777216), SHA compared to live `sha256sum /dev/block/by-name/misc`, `.sha256` sidecar written.
Runner also deletes `/data/local/tmp/sd-bootstrap-*` after writing to avoid filling slot-A
`/data` (earlier runs filled it to 96%).

### 3.2 First-stage failure was duplicate microSD partition race (confirmed with devkmsg)
`logs/uart-sd-bootstrap-nvme-20261219-191336.txt` (`printk.devkmsg=on`):
```
[ 2.987] init: partition(s) not found in /sys, waiting for their uevent(s): boot_a, init_boot_a, media_data, metadata, super, treadahead, vbmeta_a, vbmeta_system_a, vbmeta_vendor_a
[ 6.271] init: realpath failed: /dev/block/by-name/super: No such file or directory
[ 6.281] init: Failed to mount required partitions early ...
```
`BlockDevInitializer::HandleUevent` erases `super` from the pending set on the microSD
`super` uevent, but `DeviceHandler` only creates global `/dev/block/by-name/super` for a
device in `boot_devices_` (NVMe-only). So microSD consumed `super` without creating the global
symlink.

### 3.3 U-Boot re-enables microSD even if DT says disabled
`sunxi_update_fdt_para_for_kernel()` in `board/sunxi/board_helper.c` calls
`fdt_enable_node("sunxi-mmc0", 1)` for `STORAGE_SD`; `fdt_enable_node()` resolves the
`sunxi-mmc0` alias and writes `status = "okay"` back. Therefore simply setting
`sdmmc@4020000 { status = "disabled"; }` is overwritten by U-Boot.
- Removing the `sunxi-mmc0` alias from the vendor_boot DTB (plus `status="disabled"`) makes
  `fdt_enable_node` fail, leaving microSD disabled in Linux. Verified: no `mmcblk0` in
  `logs/uart-sd-bootstrap-nvme-20261219-194014.txt` etc.
- `Machine model` test (`sun55iw3-cubie-dttest` in DT) appeared in kernel logs, proving
  U-Boot really uses the vendor_boot DTB (`dtb-slot-a-dttest` test).
- U-Boot's `sunxi_replace_fdt_v2` uses vendor_boot's embedded DTB; no `dtb` partition exists
  on microSD, so the Android vendor_boot DTB is the active one.

### 3.4 AVB/unsigned vbmeta failure and `verifiedbootstate=orange` fix
With a successful NVMe mount and slot suffix `_a`, first-stage originally failed:
```
init: [libfs_avb]ERROR_VERIFICATION / PUBLIC_KEY_REJECTED isn't allowed
init: Failed to open AvbHandle: No such file or directory
init: Failed to setup verity for '/system': No such file or directory
init: Failed to mount /system: No such file or directory
```
Cause: rebuilt `vbmeta_a` is **Algorithm NONE (unsigned)** and `IsAvbPermissive()` is false
unless `androidboot.verifiedbootstate=orange`. (The combined error text is also used for
top-level `ERROR_VERIFICATION` from unsigned vbmeta, not necessarily a key mismatch.)
Fix used in tests: add `androidboot.verifiedbootstate=orange` to vendor cmdline. Then:
```
[libfs_avb]Returning avb_handle with status: VerificationError
[libfs_avb]Built verity table: '1 /dev/block/dm-0 ... FEC ...'
[libfs_mgr]__mount(source=/dev/block/dm-5,target=/system,type=erofs)=0: Success
init: Switching root to '/system'
```
It also mounted `/system_dlkm`, `/vendor`, `/vendor_dlkm`, `/product` from NVMe logical
partitions (`dm-1..dm-5` on NVMe super). This worked in logs 205506, 210900, 211756.
Alternative production fixes: sign all vbmeta chain with our own key, or set
`AVB_VBMETA_IMAGE_FLAGS_VERIFICATION_DISABLED` on vbmeta; not required for debugging.

### 3.5 First-stage succeeded, then NVMe controller died at ~38 s
Best evidence: `logs/uart-sd-bootstrap-nvme-20261219-210900.txt`:
- NVMe enumerated all 28 partitions at 4.80 s.
- First-stage mounted `/system` at 6.16 s, logged `Switching root to '/system'` at 6.17 s.
- `axp2202-dcdc4: disabling`, `axp2202-cldo4: disabling`, `axp2202-vmid: disabling`
  at **31.883–31.893 s** (kernel regulator late cleanup).
- `nvme nvme0: controller is down; will reset: CSTS=0xffffffff, PCI_STATUS=0xffff`
  at **38.164 s**; `Removing after probe failure status: -19` at 40.968 s.
- dm-verity FEC reads failed; `init: Unable to move mount at '/dev' to '/system/dev': I/O error`;
  init fatal reboot at 41.2 s.

Hypothesis: one of those disabled PMIC rails (or a downstream 5V/3V3 rail) is needed for
the M.2 SSD (schematic: `3V3_PCIE` is U15 from `VBUS_5V`; `VCC18-PCIE` = AXP2202 CLDO1,
`VDD_0V9` = AXP2202 DCDC2; hardware summary says PL11 controls U15 EN; `vmid` feeds
drivevbus/USB and may feed VBUS_5V path). Even if indirect, disabling them correlates
exactly with NVMe death.
- We first patched only `vmid` with `regulator-always-on` due a bug in the DTS patch
  (`118f1b…` vendor_boot); that still showed dcdc4/cldo4 disabled.
- Then fixed `dtb-slot-a-gen1-regon.dtb` adds `regulator-always-on` to **all three**:
  `axp2202-dcdc4`, `axp2202-cldo4`, `axp2202-vmid`; DTB SHA
  `abec703e4112c2d434504ec7a849bd51e8ebc48f2660850e78b067264970c388`.
- Built `vendor_boot_b-gen1-orange-regon.img` SHA
  `72dcaad0a35b2244af3b65f8d6d712e4f99db59654944c3e629d256f4f3b5786`.
- **Not yet validated with NVMe enumeration**: both runs using this fixed image
  (`212049`, `212244`) failed NVMe probe before reaching first stage, so we have not yet
  observed whether keeping those rails on prevents the 38 s controller-down failure.

### 3.6 NVMe probe intermittency / cold boot / experiments
PM9B1 probe is intermittent on the Android 5.15 legacy-PHY stack:
- Warm boots often fail at link training or NVMe admin commands (`CSTS=0xffffffff` after
  ~30 s admin timeout), or no `nvme0n1` partitions before first-stage timeout.
- Cold power cycle (20:43) produced reliable NVMe enumeration on the next slot-B run.
- Successful NVMe enumerate + mount runs: `205506` (orange+Gen1, mounted system, log ended
  at 6.2 s before NVMe death), `210900` (orange+Gen1, mounted system then NVMe died at 38 s),
  `211756` (orange+Gen1, mounted system; old regon only vmid). Many other attempts failed probe.
- Experiments with no effect:
  - `pcie_aspm=off` + `nvme_core.default_ps_max_latency_us=0`: still link/probe failures.
  - `pci=nomsi`: immediate NVMe probe failure `-22`; do not use.
  - Gen1 `max-link-speed = <1>`: one run enumerated all 28 at 4.18 s; still admin hangs in
    other runs; not a complete fix, but currently kept in test DTB.
  - rebuilding rev1 kernel with `msleep(2500)` in `sunxi_pcie_plat_hw_init` did not fix
    admin timeouts. Source `/home/dinhcap/cubie/stock/bsp` currently contains **rev1 +
    msleep(2500)**, not pristine; `build_rev1_stock_abi.sh` would rebuild that variant unless
    you reset source from `backup-stock-abi-orig` and reapply rev1 patch
    (`scripts/rebuild_rev1_delay_source.sh` reconstructs rev1+delay; do not accidentally
    build rev2 parity — that happened once and was corrected).
  - Earlier attempted DT disable of sdc0 alone only works once `sunxi-mmc0` alias is removed.
  - Removing `sunxi_mmc_host.ko` entirely (`nommc`) removes microSD but also timed poorly and
    made NVMe admin failures worse; keep trimmed modules with mmc host + alias removal.
- `pcie-delay` artifact: Image SHA `c75aeed2…`, boot img `f334e8ac…`; not currently used by
  runner (runner uses original `boot_b.img`).

### 3.7 DTB / boot config currently in use
Runner currently points to:
- `boot_b.img` SHA `418a340019a446dbf97a6db94b955c77b2046eb9e90ab44598e462c6a99f2940`
  (stock-ABI rev1 kernel, no PCIe delay).
- `vendor_boot_b-gen1-orange-regon.img` SHA
  `72dcaad0a35b2244af3b65f8d6d712e4f99db59654944c3e629d256f4f3b5786`.
This vendor_boot contains:
- DTB `dtb-slot-a-gen1-regon.dtb` (`abec703e…`): model `sun55iw3-cubie-nvme`,
  `slot_suffix="_a"`, NVMe-only `boot_devices = "soc@3000000/4800000.pcie"`,
  `sdmmc@4020000 status="disabled"`, **no `sunxi-mmc0` alias**, PCIe `max-link-speed = <1>`,
  and `regulator-always-on` on axp2202-dcdc4/cldo4/vmid.
- Trimmed vendor ramdisk `vendor_ramdisk_trimmed.cpio.gz` (`ed206823…`): 39 early modules,
  no `sunxi_pd_test.ko`, no display/WiFi/tee modules. **Important:** final image needs
  display/WiFi modules restored later; bootstrap trimmed them for first-stage speed.
- Vendor cmdline:
  `printk.devkmsg=on androidboot.verifiedbootstate=orange pcie_aspm=off nvme_core.default_ps_max_latency_us=0 selinux=1 androidboot.selinux=permissive firmware_class.path=/vendor/etc/firmware bootconfig buildvariant=userdebug`
- `androidboot.slot_suffix=_a` comes from env_b + DT slot_suffix.

Other staged artifacts in `patches/android/option-a-v2/sd-bootstrap/slot-b-rev1/`:
- `dtb-slot-a-gen1.dtb` `eb039150…` (no regon)
- `vendor_boot_b-gen1-orange.img` `1876b723…` (orange, no regon)
- `vendor_boot_b-gen1-orange-regon.img` first version `118f1b31…` (only vmid always-on)
- `vendor_boot_b-gen1.img` `7ef85587…` (Gen1, no orange/devkmsg)
- `vendor_boot_b-gen1-trim-devgmsg.img` `672ae7b9…`
- `vendor_boot_b-gen1-nommc-devgmsg.img` `6e9f1f75…`
- `vendor_boot_b-slot-a-nosdmmc0.img` `27aec5f1…` (sdc0 disabled but alias present; U-Boot
  re-enables microSD)
- `vendor_boot_b-slot-a-noalias.img` `a679f2d8…`
- `vendor_boot_b-slot-a-nommc.img` `0d11c129…`
- `vendor_boot_b-slot-a.img` `d3873dc5…` (DT slot_suffix=_a, untested standalone)
- `vendor_boot_b-trim.img` `e583286d…`.
- `modules.load-trimmed`, `vendor_ramdisk_trimmed.cpio.gz`, `dtb-slot-a-gen1*.dts/dtb`,
  build scripts.

## 4. Recovery / control procedures
- **U-Boot fastboot loop**: if board boots to `sunxi_fastboot_init` / fastboot logo, COM7
  115200 send `\r\n`, wait ~0.5 s, send `\x03`, wait, send `\r\n`; expect
  `exit usb`, `sunxi_fastboot_exit`, `=>`. Then send `reset\r`.
- **Kernel hang SysRq over COM7**: generate long break via 300-baud NUL:
  open COM7 at 300 baud, write `b'\x00'`, flush/close, reopen 115200, send `s` or `b`
  (repeat break for each). Worked previously; note Android may set `kernel.sysrq=0`, so
  sometimes it does not trigger (if serial shell alive, `su 0 reboot` or `su 0 reboot -p`
  from serial shell is safer; serial shell has root `su 0`).
- **Cold boot**: user can unplug power ~10 s and plug back in; known to restore slot A and
  give PM9B1 its best chance. After cold boot, slot A boot log shows stock kernel #2 and
  `bootreason=usb`.
- **Slot A serial shell**: COM7; sometimes `console:/ $`; `su 0` works. If ADB missing, use
  serial root to configure eth0 `.251` + `ip rule` + adbd (commands above).
- **ADB**: host tool `C:\Users\Admin\Downloads\platform-tools\adb.exe`; normal target
  `192.168.1.209:5555` (WiFi), manual fallback `192.168.1.251:5555` (eth0). `adb devices`
  also lists unrelated phone `192.168.1.8:5555` — never touch it.
- **Runner target**: `run_slot_b_autoreboot_test.py` currently `TARGET = "192.168.1.209:5555"`.
  `run_sd_bootstrap_boot.py` accepts `BOOT_CAPTURE_SECONDS=NN` env override; precondition now
  only requires slot `_a` + root (allows boot_completed blank/0, because slot A sometimes has
  system_server issues while root shell is still usable). It still pushes to `/data/local/tmp`
  and deletes staging after verified writes.
- **Backups**: misc full backups in `logs/sd-bootstrap-backups/`; full original misc in
  `logs/slot-b-backup-20261219/misc.img` (`cb5236b6…`); modified slot-B misc in same dir
  (`6c09afbf…`); original slot-A pull in `D:\Cubie-A5E-NVMe\pulled-live` (203 MB allocated).
  Do not delete `pulled-live` or slot-A backups.

## 5. Key files/reports
- `research/42-sd-assisted-nvme-boot.md` — SD-assisted design, slot suffix/boot_devices.
- `research/41-stockabi-v2c-pm9b1.md` — stock-ABI rev1/rev2 kernels/images/validation.
- `research/43-network-nvme-writer.md` — writer protocol/hashes/runbook.
- `research/44-sd-bootstrap-nvme-firststage-race.md` — this round's first-stage/start of
  DTB/Gen1 findings (older than this handoff; regon/PMIC findings are here).
- `research/PM9B1-LIVE-DIAG-SUCCESS-20261219.md` — earlier successful PM9B1 diagnostic.
- `logs/uart-sd-bootstrap-nvme-20261219-205506.txt` — orange AVB fix + NVMe system mount.
- `logs/uart-sd-bootstrap-nvme-20261219-210900.txt` — NVMe mounts then controller dies at 38 s;
  PMIC rail disables at 31.88 s.
- `logs/uart-sd-bootstrap-nvme-20261219-211756.txt` — NVMe mounts with first (incomplete)
  regon DTB; used to spot bug.
- `logs/uart-sd-bootstrap-nvme-20261219-212049.txt` / `...212244.txt` — fixed regon image
  runs where NVMe probe failed before enumeration; **not** a test of the regon fix.
- `logs/uart-coldboot-20261219-204313.txt` — slot-A cold boot UART.
- Scripts:
  - `scripts/run_sd_bootstrap_boot.py` — live slot-B test/writer/UART capture.
  - `scripts/run_slot_b_autoreboot_test.py` — shared ADB/serial helpers; target .209.
  - `scripts/build_vendor_boot_b_gen1_orange_regon.sh` — builds current vendor_boot.
  - `scripts/build_vendor_boot_b_gen1_orange.sh`, `..._gen1.sh`, `..._gen1_trim_devkmsg.sh`,
    `..._gen1_nommc_devkmsg.sh`, etc.
  - `scripts/rebuild_rev1_delay_source.sh`, `scripts/build_pcie_delay_boot.sh` — kernel
    rev1+2.5 s delay artifact.
  - `scripts/uart_capture_once.py` — bounded COM7 capture utility.

## 6. Exact next steps after resume
1. **Verify board state** (ADB .209 / COM7). If not healthy or NVMe probe has been failing,
   ask user for a **cold boot**, wait for slot A `boot_completed=1`/root.
2. **Retest the fixed regon image with NVMe enumeration** — this is the highest priority.
   Runner already selects `boot_b.img` (418a) + `vendor_boot_b-gen1-orange-regon.img` (`72dca…`).
   Run `run_sd_bootstrap_boot.py` with `BOOT_CAPTURE_SECONDS=90` or more. Success criteria:
   - NVMe enumerates all 28 partitions early;
   - no `axp2202-dcdc4/cldo4/vmid disabling` at ~31.88 s, or if disabled, NVMe stays alive;
   - first-stage finishes `SwitchRoot('/system')` and reaches `init second stage started!`;
   - F2FS `/data` mounts, keymint starts, eventually `sys.boot_completed=1`.
   If NVMe probe fails, retry/cold-boot; if NVMe enumerates but controller still dies at ~38 s,
   inspect which rails disable and consider marking **all** PMIC regulators always-on in the
   test DTB (or add a real consumer for CLDO1/DCDC2/VMID) as a diagnostic.
3. Once Android boots from NVMe, verify via serial shell/ADB from NVMe (note userdata may be
   fresh so WiFi/adb TCP may not be configured; serial shell on COM7 gives root `su 0`, and
   can configure eth0/.251 as above):
   - `/dev/block/by-name/super`, `userdata`, `metadata` resolve to `nvme0n1p*`; dm-0..dm-7
     underlying devices are NVMe; `sys.boot_completed=1`.
   - Check FBE/KeyMint/Gatekeeper, display/TFT (trimmed ramdisk currently drops display modules;
     Android second stage loads vendor_dlkm ones, but verify GPU/TFT), WiFi/BT/USB, thermal.
4. Fix final image/data issues:
   - `metadata` all-zero in raw → preformat ext4 or let Android format; `treadahead`,
     `media_data` formattable failures; verify userdata F2FS/FBE.
   - Remove `sunxi_pd_test.ko` from final `vendor_dlkm`/`super` AND final vendor ramdisk
     (currently removed only from bootstrap trimmed ramdisk; SSD image still contains it in
     vendor_dlkm; `pdtest runtime_suspend disable clock` appears in fallback Android at 25 s).
   - Restore display/WiFi/tee/other modules needed for TFT/networking in final vendor ramdisk
     while keeping NVMe enumerated before first-stage mount (or mark needed rails always-on).
   - Rebuild `vbmeta_a` (signed or verification-disabled flag for production), validate
     GPT/AVB/providers/region, write changed partitions/image to SSD via network writer or
     Armbian SSH method, revalidate CRCs.
   - Then (only after SD-assisted NVMe boot is solid and backed up) evaluate/back up/flash
     `images/spinor-candidate-env-nvme/cubie-a5e-spinor-candidate.img` (`a1017e5a…`,
     env CRC `0xf57c7047`) for microSD-free SPI → NVMe boot; **only then** tell user to
     remove microSD for SSD-only test.
5. Production/open items remain: vold `pcie:auto` false-removable handling, vendor_dlkm FEC,
   signed vbmeta / trust chain, slot-B/OTA fallback, recovery, SPI validation.

## 7. Quick hash reference (this round)
| Item | SHA-256 |
|---|---|
| Active SSD image `D:\...pm9b1-v2c-rev1.raw` | `131736c2bb76ce4c6592324d067d10e91af16383405f4e3c354e06b3c01fdf9d` |
| `boot_b.img` (stock-ABI rev1) | `418a340019a446dbf97a6db94b955c77b2046eb9e90ab44598e462c6a99f2940` |
| `boot_b-pcie-delay.img` (rev1 + 2.5 s) | `f334e8accfacb5e66fca6a1fd5e7b94294f49bb41e97d00a9b749003c85f6ccc` |
| `dtb-slot-a-gen1-regon.dtb` | `abec703e4112c2d434504ec7a849bd51e8ebc48f2660850e78b067264970c388` |
| `vendor_boot_b-gen1-orange-regon.img` (current) | `72dcaad0a35b2244af3b65f8d6d712e4f99db59654944c3e629d256f4f3b5786` |
| `vendor_boot_b-gen1-orange.img` | `1876b72364ebc9690b9739ff366e2d87f796e14cd6a58a46ee2a21fcdd3d2f69` |
| `vendor_boot_b-gen1-trim-devgmsg.img` | `672ae7b9ac7dc7d7ed2697306e92b78fd198e417662826b7f5ac8b1ece9b131a` |
| `vendor_boot_b-gen1-nommc-devgmsg.img` | `6e9f1f75dbe31f86f309e7a448fb8fc59bbc68688f6d0e247152ddd37728ebd5` |
| `vendor_boot_b-gen1-nommc-debug-nomsi.img` | `b7c28822371135b9c0320ffa4c39875971d1d7f9a1a8571358cddf75107b86a7` |
| `vendor_boot_b-slot-a-noalias.img` | `a679f2d8dfa76631ba799ff6e1ff759fe5592716cefae19e03f5d3e1249bc645` |
| `vendor_boot_b-slot-a-nosdmmc0.img` | `27aec5f1325d61052dc3f80d92377cb4293da93b3c7c76385f2edc064343b77c` |
| `vendor_boot_b-slot-a-nommc.img` | `0d11c129fc6c2c7162da0eb21cf8b6ca9e4b04f064844383008bf16e989a4ec0` |
| `vendor_boot_b-slot-a-dttest.img` | `8c61e0283b486f2a5f0126da479a0da2989e3ab624ee46ed10986d95b6db22df` |
| `vendor_boot_b-gen1.img` | `7ef85587cd85db4c727d3c92738a5f43d99eb28b949804415f422f3c4ad03d92` |
| rev1+delay Image | `c75aeed27ba46cf437b7cc2d57dc034dccfa45ac107e9e7337c5a4ee51d33cce` |
| stage `dtb-slot-a-gen1.dtb` | `eb039150294b3ec46a032c45518b8182dc7a6bb2f550f311d93f7b01d022a623` |
| stock `init_boot_b` | `c17135b812d68765fcbd809f33d293ad2d1d1a409fee56338b9626a89e6ba811` |
| stock `dtbo_b` | `6d4ab22f96f2a12eabc0650a781847601b1193082098b263d1d16cd906e78721` |
| staged `vbmeta_b` (=NVMe vbmeta_a) | `5706d1e00742cd79c448976da4f0276b0ccfbf236cdab2adcba126b572d384a7` |
| staged `vbmeta_system_b` | `f9201cae4296c7ffd9521efc9c21aa92e9d872978115c7577b11611164281d7f` |
| staged `vbmeta_vendor_b` | `b98201b85fe1faea0defcf928ee9a449b020256891b363dbaab509496cb9c81c` |
| env_b-full | `8ec6e73e5e0a3580254fed7618fc58aaed51df2f637dac0dc30f85a79263e88c` |
| misc slot-B | `6c09afbf63653114dab3e8d0fb7153151807a70c155c61f1dea63c8ab9a05959` |

## 8. Bullet-proof “do not repeat” notes
- Do **not** write SSD or modify microSD slot-A boot partitions while paused/without backup.
- Do **not** use `pci=nomsi` (fails NVMe probe -22).
- Do **not** trust `regulator-always-on` patch unless DTB actually contains it; verify by
  decompiling/checking `dtb-slot-a-gen1-regon.dts` (the first patch accidentally only added
  vmid because of a lookahead bug; fixed file has all three).
- Do **not** assume NVMe works every boot; watch for `nvme0n1: p1..p28` and controller-down.
- Do **not** remove microSD until SPI NOR is flashed and validated.
- Do **not** touch `192.168.1.8` (unrelated phone).
