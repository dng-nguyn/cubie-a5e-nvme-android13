# Cubie A5E — SD-Free SPI NOR → U-Boot → NVMe Android 13 Boot (SUCCESS)

Date: 2026-12-20 ~18:10 (+07)
Supersedes: `HANDOFF-20261220-SPI-UBOOT-DTB.md` (kept for history).
Audience: next implementer / orchestrator.

---

## 1. Status summary

**SD-free boot now works.** With the microSD physically removed, the board cold-boots:

`BROM → SPI NOR boot0 → TOC1 (u-boot/monitor/scp/dtb) → aw-prod U-Boot → NVMe (PM9B1) → Linux 5.15.119 → preinit_waitdrive → Android 13 (slot A)`.

Verified 3/3 SD-free boots: **1 cold boot + 2 warm reboots**, all clean, no CFS event
observed on any of them, `sys.boot_completed=1`, no `mmcblk` devices, runtime NVMe timeouts
restored to 30 s / 30000 ms.

The board is currently **running Android 13 from NVMe with the microSD removed**, reachable
on Ethernet `192.168.1.209` and serial console `COM7` (115200 8N1, `console:/ $`, root via `su 0`).
ADB-over-TCP is not enabled automatically (see §6); use COM7 or enable it with the documented
`setprop`.

---

## 2. Live hardware state

| Item | State |
|---|---|
| microSD | **Physically REMOVED**. Intact recovery card (stock slot A untouched, `boot0` `655a7d27…`). |
| SPI NOR | Winbond `w25q128fw` (`ef6018`, 16 MiB), contains **R5** image `a9811f14…` (full readback verified). |
| U-Boot | `U-Boot 2018.07-gbb3a845-dirty`, SPI0 50 MHz, NVMe lookup + aligned DMA + CE 3.0 + `SUNXI_COMP_NONE`. |
| NVMe | `SAMSUNG MZ9L4128HCHQ-00BH1` (`PM9B1`), 250,069,680 sectors × 512 B, Gen2 ×1, `live`. |
| Android | `sys.boot_completed=1`, `ro.boot.slot_suffix=_a`, `ro.boot.boot_devices=soc@3000000/4800000.pcie`. |
| Partitions | `super=/dev/block/nvme0n1p11`, `userdata=/dev/block/nvme0n1p28`, `/data` f2fs on `dm-6`, `/metadata` ext4, `/`, `/vendor`, `/product` erofs. |
| Timeouts | `nvme_core.io_timeout=30`, `/sys/block/nvme0n1/queue/io_timeout=30000`. |
| Services | `init.svc.zygote=running`, `init.svc.surfaceflinger=running`, `init.svc.bootanim=stopped`. |
| Ethernet | `eth0` `192.168.1.209/24`, ping OK. |

---

## 3. What happened after the previous handoff (R2 → R5)

All build/flash working files are under
`C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2\`.

| Rev | Change | Result |
|---|---|---|
| R1/R2 | SPI0 50 MHz + board-radxa DTB (`spi0`, pins, `spi_board0`, `twi6`); `SUNXI_SPIF` off; NVMe lookup branch in `blk_get_devnum_by_type()` | U-Boot detects `w25q128fw`, reads NVMe, computes vbmeta SHA-256; R3 adds automatic NVMe partition lookup |
| R3 | `drivers/block/blk_legacy.c` NVMe branch (already in `changes-from-aw-prod.patch`) | U-Boot reports `250069680 sectors`, `using NVMe for Android partitions`; `bootm` stalled in SHA-256 (CE 2.1 waits forever) |
| R4 | Switch to **CE 3.0** (`SUNXI_CE_30`), enable `CONFIG_SHA256`, software hash off, remove `CONFIG_CMD_GPT` to fit; aligned NVMe bounce buffer in `drivers/nvme/nvme.c`; fix `sha1_hash[65]` NUL overrun in `sunxi_android_boot.c` | vbmeta SHA-256 completes (`cafef04f…`), then `bootm` fails: `Error: Bad gzipped data` |
| **R5** | **Only change vs R4:** `CONFIG_SUNXI_COMP_NONE=y` (was `CONFIG_SUNXI_COMP_GZ=y`) | **SD-free boot to Android 13 succeeds** |

### R4 failure root cause (fixed in R5)

`common/bootm.c:bootm_find_os()` sets `images.os.comp` for Android boot images from
`CONFIG_SUNXI_COMP_*`. The vendor defconfig sets `CONFIG_SUNXI_COMP_GZ=y`, forcing
`IH_COMP_GZIP`; the arm64 kernel inside `boot_a` is a raw `Image` (starts `4d 5a 40 fa`,
not gzip), so `gunzip()` failed. The stock microSD U-Boot boots the same image without
decompression. Setting `CONFIG_SUNXI_COMP_NONE=y` matches the working behavior.

R4 → R5 `u-boot.bin` differs in **one instruction (4 bytes)** plus the TOC1/U-Boot
checksums; the packed 16 MiB image differs in **2 × 4 KiB blocks / 12 bytes**.

---

## 4. Verification (R5, microSD removed)

Logs in `C:\Users\Admin\Desktop\Cubie-A5E-NVMe\logs\`:

| Test | Log | Result |
|---|---|---|
| Cold boot (power cycle, SD removed) | `uart-sd-free-coldboot-r5-20261220.txt` | U-Boot `Starting kernel ...` at 13.724 s; preinit READY at 1.55 s; `BOOTEVENT OFF` 17.70 s; `boot_completed=1`; no CFS; `verified runtime nvme_core.io_timeout=30 s nvme0n1/queue/io_timeout=30000 ms` |
| Warm reboot #1 (`su 0 reboot`) | `uart-sd-free-warmreboot-r5-20261220.txt` | `Starting kernel` 13.611 s; READY 1.57 s; `BOOTEVENT OFF` 19.39 s; all live checks pass |
| Warm reboot #2 | `uart-sd-free-warmreboot2-r5-20261220.txt` | `Starting kernel` 15.205 s; READY 1.83 s; `BOOTEVENT OFF` 17.77 s; all live checks pass |
| Official `scripts/verify_sd_free_boot.py --seconds 2` | `uart-sd-free-20261220-180444.txt` (0-byte capture: console idle during 2 s window; check output printed to host) | `__CHECK__`: 1 / `_a` / `soc@3000000/4800000.pcie` / `nvme0n1p11` / `nvme0n1p28` / `ls: /sys/block/mmcblk*: No such file or directory` / `live` / `30` / `30000` |
| R4 failed cold boot (for reference) | `uart-sd-free-coldboot-r4-20261220.txt` | `A5E: vbmeta SHA-256 cafef04f…` then `Error: Bad gzipped data` / `gzip compressed: uncompress error -1` |

Live checks after the last warm reboot:

```
sys.boot_completed=1
ro.boot.boot_devices=soc@3000000/4800000.pcie
ro.boot.slot_suffix=_a
super -> /dev/block/nvme0n1p11
userdata -> /dev/block/nvme0n1p28
/sys/block: dm-* loop* ram* zram0 nvme0n1   (no mmcblk*)
/sys/class/nvme/nvme0/state=live
io_timeout=30 ; queue/io_timeout=30000
mounts: /metadata ext4, / erofs (dm-5), /vendor erofs (dm-1), /product erofs (dm-2), /data f2fs (dm-6)
init.svc.zygote=running ; surfaceflinger=running ; bootanim=stopped
eth0 192.168.1.209/24
dmesg: no "controller is down"/CSTS lines in these boots
```

Note: early boot logs one benign
`mount_with_alternatives(): skipping mount due to invalid magic ... rec[6].fs_type=f2fs`
for `/data`; `/data` is subsequently mounted F2FS on `dm-6` and Android boots normally.

---

## 5. R5 artifacts and hashes

Directory: `C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2\r5\`
(also `r4\`, `r3\`, `spi0\`, plus `spi-r*-before/after.bin` readback dumps in the parent dir).

| File | SHA-256 |
|---|---|
| `pack/cubie-a5e-spinor-candidate.img` (16 MiB, flashed) | `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93` |
| `u-boot.bin` (522,783 B; 1,505 B headroom in 524,288 B item) | `490db1141e1ebeb43bb837748c41bdffb2e22c739d38f0766374998bfeb2f037` |
| `u-boot.dtb` (identical to R4; embedded in u-boot.bin at 0x75c74) | `0ecc752b22d53462e44a15eb40ad72e367758268a575602b1d6c15a5d0a3f43e` |
| `u-boot-nodtb.bin` | `7f5f44baee97c9bb9814616170e3fd03ad92d92da031d2b2b9a0cbbaf0c851a7` |
| `aw-prod.config` (post olddefconfig) | `82c2338374630f4672da34ae49806285628ee0fa9eb726c182766f3ae139fcf1` |
| `uboot-board.dts` | `c2779ee76cdbe47938f039ee8f5d578d879f5b7d7baeebecd5129ce774a10fa3` |
| `changes-from-aw-prod.patch` | `0f1ac0e63a0f8bb62db5b3ae3dc763303639d335727276b54da8aef7b73fad3e` |
| `config.patch` (R4 → R5 config delta) | `3c9fdf7dea7eaae69aa067b4391874b176709ab012c9220b646ae62937a0e6cc` |
| `clock.patch` | `201bd23ded83470572c5a528f7b112e7774012ada4be2f60001a4f44378f8db0` |
| `pack/env.bin` (= `env-nvme-ll4-bd2.fex`, CRC32 `0xe2a032cd`) | `ab46f10a6efcca66215bbd274aab996d6f40f990027c38fbe53f539b023cfe94` |
| `pack/toc1.bin` (add_sum `0xf76540c8`, valid_len 955392) | `23f22ac187d9214de619737140e47d74556fa25cf2af30e5f64003fd86e8752d` |
| `pack/u-boot-item.bin` (check_sum `0x32c3f663`) | `9b0135dc7d2bd5254ecaaf81363e8e69a3dce715923d2c1c143f0905b8507c0b` |

`r5/SHA256SUMS` contains the full list. Build tree:
`/home/dinhcap/cubie/spi-r5.72th3k/aw-prod` (WSL), build script
`..\build_r5.sh`, notes in `r5\BUILD.md`. Packer parent was
`r4/pack/cubie-a5e-spinor-candidate.img` (`533eee13…`). `validate_spi_image.py`: OK
(1 expected warning: backup GPT absent). Boot0 `6128f4af` unchanged.

Readback evidence: `spi-r4-before.bin` (`533eee13…`), `spi-r5-after.bin` (`a9811f14…`);
flash result `unchanged=4094 written=2 verified=4096`.

Flash tooling: `tools\a5e_mtd_tool` `9b2ae59f…`; flash script
`outputs\a5e-spi-r2\spi_r5.py` (`--prepare` / `--apply`).

---

## 6. How to flash a future SPI image / recover

The recovery microSD is intact. When reinserted and powered on, the board boots stock
microSD **slot-A recovery** (`ro.boot.boot_devices=…sdmmc…`, `super=mmcblk0p11`,
Ethernet `192.168.1.209`). Verified cycle used for R4 and R5:

1. Power off, insert microSD, power on; wait for Android boot_completed on slot A.
2. On COM7 console (`console:/ $`), enable ADB TCP:
   `su 0 setprop service.adb.tcp.port 5555; su 0 setprop ctl.restart adbd`
   then `adb connect 192.168.1.209:5555`.
3. Switch to the one-shot slot-B flasher boot (only one 512-byte SD misc sector is
   changed; backup saved as `misc-before-<stamp>.img`):
   ```
   cd C:\Users\Admin\Documents\Codex\2026-12-18\r\outputs\a5e-spi-r2
   $env:CUBIE_ADB_TARGET='192.168.1.209:5555'
   python select_tool_once.py --select-and-reboot
   ```
   The slot-B images on SD are already the SPI flasher pair
   (`boot_b-spinor-tool.img` `81534b1b…`, `vendor_boot_b-…-spinor.img` `807b6b28…`).
   The board reboots into the flasher kernel (Android from NVMe, `/dev/mtd0` exposed).
4. Enable ADB TCP again on COM7 (`su 0 setprop service.adb.tcp.port 5555; su 0 setprop ctl.restart adbd`).
5. Adapt `spi_r5.py` for the new image hashes/expected block counts (it guards target,
   SPI geometry, chip ID, local/remote SHA-256, full readback). Run `--prepare` (verifies
   current chip, pushes tool+image, dry-run) then `--apply` (writes, full readback, removes
   staging). `a5e_mtd_tool` prints `unchanged=… written=… verified=…`.
6. On COM7: `su 0 sync; su 0 reboot -p`; then remove microSD and cold-boot.

After a successful flasher boot, the next power-on with the SD still inserted returns to
stock slot-A recovery; `misc-before-20261220-175921.img` is the SD misc state expected by
`select_tool_once.py` (`c3d5a574…`). Keep the SD `boot0` (`655a7d27…`) untouched.

If a build fails to boot, the board remains recoverable: reinsert the microSD and power-cycle
to reach stock slot-A recovery, or at the U-Boot prompt use the SPI flasher flow above.

---

## 7. Remaining work (not blocking SD-free boot)

1. **Reliability:** more cold boots (physical power cycles) and CFS-path boots on R5; confirm
   the preinit 2 s early-timeout path still recovers from first-read CFS under SD-free boot
   (no CFS was observed in the 3 R5 boots; it is still handled by the wrapper if it occurs).
2. **CFS root cause (unresolved):** endpoint PM9B1 reports PCIe Completion Timeout
   (`UE=0x4000`, FEP 14), RP `RST=0x24` / source `01:00.0`, DC2=0 both ends; recovery-time
   second CFS appears ~93 ms after admin Identify submission and stays latched while I/O
   works. See `REPORT-20261220-NVME-BOOT-FINDINGS.md` and
   `HANDOFF-20261220-CFS-TIME-THRESHOLD.md` for the experiment queue. Do **not** add
   unconditional CFS-triggered reset loops.
3. **Android cleanup/validation:** remove `sunxi_pd_test.ko` from SSD `vendor_dlkm`;
   metadata/media_data/userdata provisioning; vbmeta signing (currently unsigned,
   `algorithm NONE`, secure bit 0); display/TFT, FBE, recovery, USB/thermal/BT validation;
   Wi-Fi enable path (`aic8800_fdrv` not auto-loaded on fresh `/data`; antenna removed).
4. **Ethernet ADB by default:** `up_eth0` still fails the SELinux domain transition so
   `service.adb.tcp.port` is unset after boot; use the COM7 `setprop` command in §6.
5. Optional: re-enable `CONFIG_CMD_GPT` only if image size allows (removed in R4 to fit).

---

## 8. Constraints to preserve

- Never overwrite stock microSD `boot0` (`655a7d27…`, 136 sectors); keep slot A recoverable.
- Do not reflash the whole NVMe image; preserve `super` (p11), `misc` (p12), `metadata` (p21),
  `media_data` (p26), `userdata` (p28). Slot A p3/p5/p7/p9/p13 already updated and verified.
- Keep `nvme.max_host_mem_size_mb=0`, `regulator-always-on` on `axp2202-cldo1`
  (+ dcdc4/cldo4/vmid), and `preinit_waitdrive` runtime timeout restoration (30 s / 30000 ms)
  with readback verification and fatal-reboot on failure.
- Do not use `pci=nomsi`; do not add unconditional CFS-triggered reset loops.
- Only one owner of COM7/ADB at a time.
- SPI image must keep `CONFIG_SUNXI_COMP_NONE=y` (or DETECT) for the raw arm64 `Image`;
  `CONFIG_SUNXI_COMP_GZ=y` breaks `bootm` with `Bad gzipped data`.
