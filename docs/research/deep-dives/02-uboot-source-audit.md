# U-Boot 2018 source audit — SPI NOR boot + NVMe Android partitions

Date: 2026-12-18
Scope: host-side source audit and patch validation. No interaction with
`192.168.1.209`; the board was not probed for this audit.

Trees inspected (existing clones, no re-clone):
- `research/src/aw-u-boot-2018` @ `bb3a845`
- `research/src/radxa-u-boot` @ `4c7078c` (`cubie-aiot-v1.4.6`)
- `research/src/orangepi-u-boot` @ `cf5885b` (`Support nvme ssd boot`)
- `research/src/radxa-allwinner-device` @ `acf01fa`
- `research/src/aw-device-config-a527` @ `7f845e6`
- `research/src/radxa-pkg-u-boot-aw2501` @ `8c9fcff`
- `research/src/aw-saturn`, `aw-device-config-a527/configs/radxa_a5e`

Patch status is summarized in section 5. The validated build used a temporary
worktree at `C:\Users\Admin\AppData\Local\Temp\opencode\aw-uboot-patchtest`.

---

## 1. `sunxi_flash` dispatch and the NVMe backend design

### 1.1 Storage enum and boot dispatch

`include/spare_head.h:132-150`:

```
STORAGE_NAND=0, STORAGE_SD=1, STORAGE_EMMC=2, STORAGE_NOR=3,
STORAGE_EMMC3=4, STORAGE_SPI_NAND=5, STORAGE_SD1=6,
STORAGE_EMMC0=7, STORAGE_UFS=8
```

There is **no STORAGE_NVME**. This is deliberate for the Cubie A5E: the ROM
boot source is SPI NOR, so the boot storage remains `STORAGE_NOR`; NVMe is a
*data* backend. `sunxi_flash_boot_init()` in
`drivers/sunxi_flash/sunxi_flash.c:272-358` selects the backend:

- `STORAGE_NOR` at lines 335-340 binds `current_flash = &sunxi_spinor_desc`
  and calls `sunxi_spinor_desc.init(workmode, 0)`.
- After a successful init, lines 351-356 set `sprite_flash = current_flash`
  and call `update_backup_boot0()` if present.

The public wrappers at `drivers/sunxi_flash/sunxi_flash.c:31-69` are direct
pointers into `current_flash`:

- `sunxi_flash_read/write` -> `current_flash->read/write` (logical access)
- `sunxi_flash_phyread/phywrite` -> `current_flash->phyread/phywrite`
  (physical access; bypasses the SPI NOR logical offset)
- `sunxi_flash_size` -> `current_flash->size()`

`sprite_flash` is a second pointer used by sprite/fastboot update paths via
`sunxi_sprite_*` (`sunxi_flash.c:152-256`).

### 1.2 SPI NOR backend and logical offsets

`drivers/sunxi_flash/spinor/spinor.c`:

- `_sunxi_flash_spinor_read()` lines 163-185: start block is converted to
  `start_block * 512`, length to `nblock * 512`; reads past `flash->size` fail.
- `sunxi_flash_spinor_read()` lines 194-196 (non-RTOS): adds
  `sunxi_flashmap_logical_offset(FLASHMAP_SPI_NOR, LINUX_LOGIC_OFFSET)`.
- `sunxi_flash_spinor_write()` lines 307-309: same logical offset add.
- `sunxi_flash_spinor_phyread/phywrite()` lines 200-203 and 316-318: **no**
  logical offset.
- `sunxi_flash_spinor_size()` lines 375-378: `flash->size / 512` (sector
  count, 512-byte units).
- `spinor_secure_storage_read/write()` lines 642-648: stubs returning `-1`.
- `sunxi_spinor_desc` lines 651-670 wires those functions. The secure-storage
  stubs are important for AVB/A/B behavior (section 2).

`drivers/sunxi_flash/sunxi_flashmap.c:136-164` sets the defaults:
`LINUX_LOGIC_OFFSET = CONFIG_SPINOR_LOGICAL_OFFSET` (2016),
`TOC1` start = `CONFIG_SPINOR_UBOOT_OFFSET` (128), `TOC1` size = 1888,
`BOOT_PARAM` start = `128 - (2048/512)` = 124, size = 4. `sunxi_flashmap_logical_offset()`
is at lines 321-326.

### 1.3 Legacy block device: the pivot for partition parsing

`drivers/sunxi_flash/sunxi_flash.c:898-967` builds a legacy
`IF_TYPE_SUNXI_FLASH` block descriptor:

- `blksz = 512`, `part_type = PART_TYPE_EFI` (lines 933-940)
- `block_read = sunxi_block_read`, `block_write = sunxi_block_write`
  (lines 943-944)
- `sunxi_flash_get_dev()` lines 951-958 sets `lba = sunxi_flash_size()`.
- `U_BOOT_LEGACY_BLK(sunxi_flash)` lines 961-967 registers the
  `"sunxi_flash"` typename.

`sunxi_block_read()` lines 900-913:
- for SD/EMMC/EMMC0/UFS or card-product mode -> `sunxi_flash_phyread`
- otherwise (including `STORAGE_NOR`) -> `sunxi_flash_read`

This means **the entire existing partition/AVB/boot-image code becomes an
NVMe consumer automatically if `current_flash` becomes an NVMe descriptor**
whose `read/write` accept 512-byte LBNs. No changes are required in
`sys_partition.c`, `sunxi_avb.c`, `android_ab.c`, or `image-android.c` for the
normal read path.

### 1.4 Exact NVMe binding sequence

The draft backend is `patches/uboot/nvme_blk.c` (also copied to
`drivers/sunxi_flash/nvme_blk.c` by the integration script). It uses:

1. `pci_init()` — `drivers/pci/pci-uclass.c:1368-1381` enumerates
   `UCLASS_PCI`, which probes the Allwinner RC and binds the NVMe PCI device.
2. `nvme_scan_namespace()` — `drivers/nvme/nvme.c:616-633` probes every
   `UCLASS_NVME` device. `drivers/nvme/nvme-uclass.c:13-35` creates one
   `nvme-blk` child per namespace via `blk_create_devicef(..., IF_TYPE_NVME,
   -1, 512, 0, ...)`.
3. `blk_get_devnum_by_type(IF_TYPE_NVME, 0)` — returns the `blk_desc` for
   namespace 0. With `CONFIG_AW_BLK=y`, `drivers/block/blk_sunxi.c:65-77`
   implements this; `blk_get_device()` probes the child, so
   `nvme_blk_probe()` fills `desc->lba`, `desc->blksz`, `desc->log2blksz`,
   `desc->bdev`, and calls `part_init(desc)` (`drivers/nvme/nvme.c:635-669`).
4. `blk_dread/blk_dwrite(desc, start, count, buf)` — `include/blk.h` with
   `CONFIG_AW_BLK` dispatches `IF_TYPE_NVME` to
   `drivers/block/blk_sunxi.c:404-431`, which calls the NVMe block ops.

The draft `sunxi_flash_nvme_read/write()` rejects a namespace whose
`desc->blksz != 512`. This is a hard requirement because the Allwinner
partition/AVB code is written in 512-byte sectors. A 4Kn namespace currently
falls back to SPI NOR instead of translating.

### 1.5 The hook: keep SPI NOR for boot media, route data to NVMe

The draft patch does **not** change `STORAGE_NOR` binding inside
`sunxi_flash_boot_init()` before `sprite_flash` is set. Instead it adds a
second descriptor pointer and swaps after the boot init:

- `drivers/sunxi_flash/sunxi_flash.c:24-30` gains
  `boot_flash` (under `CONFIG_SUNXI_FLASH_NVME`) next to `current_flash`
  and `sprite_flash`.
- `sunxi_flash_boot_init()` lines 351-356 save `boot_flash = current_flash`
  after `sprite_flash = current_flash`, before returning.
- `sunxi_flash_init_ext()` (`sunxi_flash.c:529-563`) calls
  `sunxi_flash_boot_init()` at line 544. The patch inserts, immediately
  after it:

```
if (!state && storage_type == STORAGE_NOR &&
    sunxi_flash_nvme_probe() == 0) {
        current_flash = &sunxi_nvme_desc;
        printf("sunxi_flash: using NVMe for Android partitions\n");
}
```

  `sprite_flash` deliberately **stays** `&sunxi_spinor_desc`.
- `sunxi_flash_phyread/phywrite` (`sunxi_flash.c:56-64`) are redirected to
  `boot_flash` when `current_flash == &sunxi_nvme_desc`. This keeps
  `read_boot_package()` and boot_package/TOC1 physical accesses on SPI NOR.
- `sunxi_flash_download_spl/boot_param/toc` (`sunxi_flash.c:108-121`) also
  route to `boot_flash` when NVMe is active, so sprite/update paths do not
  dereference NULL NVMe callbacks.
- `sunxi_flash_exit()` (`sunxi_flash.c:129-141`) calls the active backend and
  then `boot_flash->exit(force)`, so the SPI NOR device is reset on the final
  exit.
- `sunxi_flash_is_nvme()` is exported through `include/sunxi_flash.h` for
  bootargs/partinfo decisions.

`sunxi_flash_init_blk()` is called after the swap
(`sunxi_flash.c:561`). `sunxi_flash_get_dev()` therefore sets the block
descriptor `lba` from the NVMe namespace size. `sunxi_probe_partition_map()`
is called later from `common/board_r.c:636`, after `sunxi_flash_init_ext()` at
line 561, so it parses the NVMe GPT.

### 1.6 Runtime order and why it matters

`common/board_r.c:533-637` (`initr_sunxi_plat`):

- line 551 `sunxi_flashmap_init()`
- line 561 `sunxi_flash_init_ext()` (SPI NOR init, then NVMe probe/swap)
- line 636 `sunxi_probe_partition_map()` (NVMe GPT parse)

`pci_init()` must run **before** `sunxi_probe_partition_map()`. The draft does
this inside `sunxi_flash_nvme_probe()`; radxa's `board_late_init()`
`pci_init()` runs too late for boot GPT parsing and is only retained as a
secondary enumeration for later paths.

`sunxi_probe_partition_map()` ->
`part_init_info_map(desc)` (`disk/part.c:371-385`) caches
`part_get_info()` results, which calls `blk_dread` on the NVMe descriptor.

---

## 2. GPT, AVB, A/B, boot images, and quiesce under `STORAGE_NOR`

### 2.1 Standard GPT versus Allwinner MBR

`board/sunxi/sys_partition.c`:

- `sunxi_partition_init()` lines 235-258 reads `SUNXI_MBR_SIZE` (16 KiB,
  `include/sunxi_mbr.h:31`) from sector 0 through `sunxi_flash_read()`.
  It checks `SUNXI_MBR_MAGIC` (`"softw411"`) and, if present, validates CRC and
  assigns `gd->lockflag = mbr->lockflag` (lines 250-257). With a standard GPT
  protective MBR this magic is absent; the function returns success without
  touching `lockflag`.
- `sunxi_probe_partition_map()` lines 264-278 gets the `"sunxi_flash"` blk
  descriptor and calls `part_init_info_map()`.
- `sunxi_flash_try_partition()` lines 377-423 uses `part_get_info()` (U-Boot
  generic GPT/MBR parser), so exact GPT partition names are used. The
  `#if 0` block at lines 382-404 shows that the historical manual GPT check is
  disabled.
- `sunxi_partition_get_info()` lines 427-465 sets `logic_offset` from
  `sunxi_flashmap_logical_offset(FLASHMAP_SDMMC, ...)` only for SD/EMMC,
  from `FLASHMAP_UFS` for UFS, and **0 otherwise (including NOR)**. It then
  subtracts `logic_offset` from `info->start`. For NOR this is correct because
  `sunxi_flash_spinor_read/write()` adds 2016 later; for the NVMe backend
  there is no implicit offset, so `logic_offset = 0` is also correct.

Implications:

- A standard GPT with a protective MBR and exact names (`boot_a`, `boot_b`,
  `init_boot_a`, `vendor_boot_a`, `dtbo_a`, `vbmeta_a`, `misc`, ...) parses.
- `gd->lockflag` remains 0 (not `SUNXI_UNLOCKED = 0xA5`,
  `include/sunxi_mbr.h:39-40`). On a secure build this makes the boot flow
  take the locked/green path unless another mechanism sets `lockflag`
  (`sunxi_fastboot_status_read()`, `drivers/sunxi_usb/usb_fastboot.c:1857-1880`,
  uses secure storage; on SPI NOR that storage is a stub returning -1, so it
  sets `SUNXI_LOCKED`). This is a policy/compatibility issue, not a GPT
  parsing failure.
- `sunxi_partition_get_offset_byname()` returning 0 means "not found"; a
  valid partition cannot start at LBA 0 after the GPT, so this is safe.

### 2.2 AVB and rollback

`board/sunxi/android/sunxi_avb.c` is a **custom lightweight AVB reader**, not
the libavb `AvbOps` path:

- `sunxi_avb_read_vbmeta_head()` lines 18-30
- `sunxi_avb_verify_all_vbmeta()` lines 118-220 reads `vbmeta`,
  `vbmeta_system`, `vbmeta_vendor` via `sunxi_partition_get_offset_byname()`
  and `sunxi_flash_read()` (lines 164-186), hashes with `sunxi_sha_calc()`,
  and sets the verify-boot blob.
- `sunxi_avb_read_vbmeta_data()` lines 546-585 and
  `sunxi_avb_read_vbmeta_in_partition()` lines 587-632 also use
  `sunxi_flash_read()` and AVB footers.
- `sunxi_avb_slot_vbmeta_head()` lines 87-116 byteswaps the header, but line
  114 assigns `rollback_index = descriptors_size` instead of
  `be64_to_cpu(vbmeta_hdr->rollback_index)`. This audit draft fixes that
  latent bug (patch hunk in `sunxi_avb.c`).
- `common/avb_verify.c:607-639`: `read_rollback_index()` always returns 0 and
  `write_rollback_index()` is a no-op. Rollback protection is therefore
  effectively absent, independent of SPI NOR vs NVMe.
- `sunxi_android_boot()` `board/sunxi/android/sunxi_android_boot.c:81-225`
  uses `gd->securemode`, `gd->lockflag`, and `sunxi_flash_read()`-based AVB.
  On a non-secure build (`gd->securemode == 0`) the custom AVB path is only
  used if a `vbmeta` partition exists (lines 207-223).

Conclusion: moving Android partitions to NVMe does not introduce a new AVB
rollback-storage dependency because rollback is already stubbed out. It does
make the existing signature/hash verification read from NVMe through the
`sunxi_flash` abstraction.

### 2.3 A/B metadata and misc

`common/android_ab.c`:

- `ab_control_create_from_disk()` lines 85-120 computes
  `abc_offset = offsetof(struct bootloader_message_ab, slot_suffix)`
  (`include/android_bootloader_message.h:115-130`; this is 2048 bytes into
  misc), aligns it to the block size, and reads one 32-byte
  `struct bootloader_control`.
- `ab_control_store()` lines 135-153 writes it back to the same block.
- `ab_select_slot()` lines 183-335 optionally uses
  `sunxi_secure_storage_write_or_read("set-active-boot-slot", ...)` at lines
  201-230. If secure storage fails (SPI NOR stubs return -1), the check
  `if ((ret >= 0) && (boot_slot > 0))` is false and the normal misc path is
  used.
- `ab_select_slot_from_partname("misc")` lines 337-366 uses
  `blk_get_devnum_by_typename("sunxi_flash", 0)` and `part_get_info()`, so it
  reads misc from NVMe after the swap.

The A527 Android partition table (`aw-saturn/a527-radxa-a5e/system/sys_partition.fex`)
has `misc = 16M`, far above the 2 KiB BCB + 32-byte bootloader control
requirement.

### 2.4 Android boot images: boot / init_boot / vendor_boot / dtbo

`cmd/sunxi_flash.c`:

- `read` sets `env_set("boot_from_partion", part_name)` at line 232.
- The read path gets the `"sunxi_flash"` descriptor and calls
  `sunxi_flash_read_part()` at lines 300-309; that uses `blk_dread()`.

`board/sunxi/sunxi_bootargs.c` / env config:
`boot_normal=sunxi_flash read 45000000 boot;bootm 45000000` (see
`radxa-allwinner-device/configs/cubie_a5e/debian/env.cfg:26`). The `boot`
partition is only the initial container; `do_bootm()` calls
`sunxi_android_boot()` at `cmd/bootm.c:245-248`.

`common/image-android.c` already implements the Android 13 layout:

- `get_vendor_hdr_addr()` lines 92-121 reads the `vendor_boot` partition into
  `CONFIG_SUNXI_VENDOR_BOOT_ADDR` (default 0x49000000,
  `arch/arm/mach-sunxi/Kconfig:446-450`) and computes its end.
- `android_image_get_ramdisk()` lines 438-482 loads the generic ramdisk from
  `init_boot` via `get_init_boot_hdr_addr()` when `init_boot` exists.
- `get_init_boot_hdr_addr()` lines 484-521 reads `init_boot` after the vendor
  boot image and places it at the aligned end of vendor boot.
- `android_image_get_dtb()` lines 581-621 extracts the vendor_boot DTB into
  `load_dtb_addr`; `CONFIG_SUNXI_ANDROID_OVERLAY` handles `dtbo_idx` in
  `get_andriod_dtbo_idx()` lines 135-190.
- `android_image_get_end_by_avbfooter()` lines 376-401 reads the AVB footer
  from the last sector of `boot_from_partion`; all reads go through
  `sunxi_flash_read()`.

`board/sunxi/android/sunxi_android_boot.c` sets `verifiedbootstate`,
`androidboot.vbmeta.*`, and `androidboot.veritymode`; it does not need changes
for NVMe, only the storage backend.

### 2.5 Quiesce / handoff

`arch/arm/lib/bootm.c:89-118` `announce_and_cleanup()` calls
`board_quiesce_devices()` at line 108 before `dm_remove_devices_flags()` and
`cleanup_before_linux()`. This is the real Linux handoff hook (the weak
definition in `common/bootm.c:74` is only a fallback).

`board/sunxi/board_common.c:893-901` `board_quiesce_devices()` currently:

```
sunxi_flash_flush();
sunxi_flash_exit(2);          /* force == 2 resets SPI NOR */
#ifdef CONFIG_SUNXI_DMA
sunxi_dma_exit();
#endif
```

The patch adds, under `CONFIG_PCI`:

```
extern void sunxi_pcie_exit(void);
sunxi_pcie_exit();
```

`sunxi_pcie_exit()` is defined in `drivers/pci/pcie_sunxi_rc.c` (radxa lines
444-448): it calls `sunxi_pcie_plat_hw_deinit()`, which exits the PHY,
powers off the rails only if DTS supply strings were found, and disables the
PCIe clocks. It does **not** drive PL11 low, so the external rail remains on
for Linux. This matches Radxa's board quiesce and addresses the known
"already link up / speed change timeout" handoff class.

Because `sunxi_flash_exit(2)` now also exits `boot_flash` (SPI NOR), the NOR
device is reset even while `current_flash` is NVMe.

### 2.6 Bootargs/partinfo issues found and patched

- `board/sunxi/sunxi_bootargs.c:381-404` unconditionally appends
  `mbr_offset=1032192` whenever `CONFIG_SPINOR_LOGICAL_OFFSET` is defined.
  That is only correct when the GPT is physically on SPI NOR. With NVMe GPT
  at LBA 0 Linux must not receive it. Patch wraps the block in
  `if (!sunxi_flash_is_nvme())`.
- `sunxi_bootargs.c:280-284` recognizes `setargs_mmc`, `setargs_ufs`, and
  `setargs_nand`, but not `setargs_nor`; `androidboot.mode=normal` was not
  appended on NOR. Patch adds `setargs_nor`.
- `sunxi_bootargs.c:36-45` `check_user_data()` uses `setargs_nand` for NOR.
  Patch selects `setargs_nor` when storage is `STORAGE_NOR`.
- `board/sunxi/board_helper.c:1451-1482` maps all `STORAGE_NOR` partitions to
  `/dev/mtdblockN`. With NVMe data storage they must be `/dev/nvme0n1pN`.
  Patch adds that mapping; `nor_root` then receives the NVMe path.

---

## 3. Exact delta from radxa-u-boot and orangepi `cf5885b`

### 3.1 Why the delta is larger than "copy three PCIe files"

`aw-u-boot-2018` builds with legacy block devices (`CONFIG_BLK` is not set;
`sunxi_flash` uses `U_BOOT_LEGACY_BLK`). NVMe is a driver-model block device.
Radxa solves this with a dedicated `CONFIG_AW_BLK` compatibility layer:

- `drivers/block/blk_sunxi.c` (new, 628 lines): local copies of
  `blk_get_device`, `blk_create_device`, `blk_create_devicef`, `blk_dread`,
  `blk_dwrite`, `blk_derase`, `UCLASS_DRIVER(blk)`, and helpers, used only
  when `CONFIG_BLK=n`.
- `drivers/block/blk_legacy.c`: every public `blk_*` function gets an
  `IF_TYPE_NVME` branch that calls `aw_blk_*`.
- `include/blk.h`: adds `struct blk_ops`, `struct udevice *bdev`, the
  `aw_blk_*` prototypes, and `blk_dread/dwrite/derase` dispatch.
- `drivers/block/Kconfig`: adds `AW_BLK` (radxa has the stanza twice; the
  patch keeps one), and changes `BLOCK_CACHE` from `depends on BLK` to
  `default n` so it can be enabled with `AW_BLK`.
- `drivers/block/Makefile`: builds `blk_sunxi.o`.
- `drivers/nvme/Kconfig`: changes `depends on BLK && PCI` to
  `depends on PCI` + `select AW_BLK`.

Without this port, `CONFIG_NVME=y` cannot be satisfied and the NVMe driver's
`blk_create_devicef()` / `blk_dread()` calls are either missing or inline
stubs.

### 3.2 NVMe driver fixes

`drivers/nvme/nvme.c` in Radxa differs by 64 insertions/25 deletions. The
important fixes are cache/DMA correctness:

- `NVME_CQ_ALLOCATION` aligns completion queues to `ARCH_DMA_MINALIGN` and
  invalidates the whole allocation (`nvme.c:19-21`, 139-151, 242-246).
- `nvme_setup_prps()` allocates PRP pools with `memalign(page_size, ...)`,
  flushes the PRP pool, and grows in page increments
  (`nvme.c:75-128`).
- `nvme_identify()` invalidates the destination before submission
  (`nvme.c:467-475`).
- `nvme_get_info_from_identify()` and `nvme_blk_probe()` allocate
  `nvme_id_ctrl`/`nvme_id_ns` with `memalign(dev->page_size, ...)` instead of
  stack `ALLOC_CACHE_ALIGN_BUFFER` (`nvme.c:593-636`, 665-700).
- `nvme_blk_rw()` always flushes the buffer, including reads, before DMA
  (`nvme.c:718-721`).
- The PRP pool is allocated after `nvme_configure_admin_queue()` so
  `dev->page_size` is known (`nvme.c:827-838`).

Radxa's copy accidentally duplicates the PRP allocation block; the patch
keeps a single copy.

`drivers/phy/phy-uclass.c` gets a 7-line fallback: if
`uclass_get_device_by_ofnode(UCLASS_PHY, args.node, ...)` fails, retry with
`ofnode_get_parent(args.node)`. This is needed because the PHY node is under
the `soc` simple-bus and the PHY device may be bound to the parent.

### 3.3 PCIe / combo PHY files and Kconfig

Files to port from `radxa-u-boot`:

| file | radxa lines | notes |
|---|---:|---|
| `drivers/pci/pcie_sunxi_rc.c` | 1-487 | RC host driver; `sunxi_pcie_exit()` at 444-448 |
| `drivers/pci/pcie-sunxi-plat.c` | 1-439 | clock/power/PHY/ATU helpers; `plat_init()` 417-439 |
| `drivers/pci/pcie-sunxi.h` | 1-482 | register map; `SUNXI_PCIE_BASE` at 25 |
| `drivers/phy/allwinner/sunxi-inno-combophy.c` | 1-700 | INNO PHY; hard-coded bases at 25-26, sub-system init 600-627 |
| `board/sunxi/cubie_board.h` | 1-23 | only needed for `CONFIG_RADXA_UNIFIED_IMAGE`; include is now guarded |

Kconfig/Makefile deltas:

- `drivers/pci/Kconfig`: add `PCIE_ALLWINNER_RC` before `menuconfig PCI`
  (radxa lines 115-121), `depends on ARCH_SUNXI`, `select DM`.
- `drivers/pci/Makefile`: add
  `obj-$(CONFIG_PCIE_ALLWINNER_RC) += pcie-sunxi-plat.o pcie_sunxi_rc.o`.
- `drivers/phy/allwinner/Kconfig`: add `AW_INNO_COMBOPHY` (radxa lines
  15-25). Radxa's stanza lacks `select PHY` and Radxa's minimal
  `radxa-cubie-a5e_defconfig` also omits `CONFIG_PHY=y`; the patch adds
  `select PHY` and an explicit `CONFIG_PHY=y` to the defconfig.
- `drivers/phy/allwinner/Makefile`: add `sunxi-inno-combophy.o`.
- `arch/arm/mach-sunxi/Kconfig`: add `PCIE_PERST_GPIO`,
  `PCIE_WAKE_GPIO`, `PCIE_POWER_GPIO` (radxa lines 660-681), plus optional
  `PCIE_GMA340_OE_GPIO` and `PCIE_GMA340_PCIE_GPIO`.
- `arch/arm/include/asm/arch-sunxi/plat-sun55iw3p1/clock_sun55iw3.h`:
  add `PCIE_AUX_CLK_GATING_BIT`, `PCIE_BRG_REG_RST`,
  `PCIE_BRG_REG_PWRUP_RST`, `PCIE_REF_CLK_GATING` (radxa lines 114-118).
  The `sunxi_ccm_reg` fields `pcie_aux_clk_reg` and `pcie_bgr_reg` already
  exist in aw's `clock_autogen.h:3161-3164`.
- `arch/arm/include/asm/arch-sunxi/plat-sun55iw3p1/cpu_sun55iw3.h`:
  add `SUNXI_PCIE_BASE (SUNXI_PCIE_SYS_BASE)` (radxa line 14).
- `board/sunxi/board_common.c`: add `pci_init()` in `board_late_init()`
  (radxa lines 823-825) and `sunxi_pcie_exit()` in
  `board_quiesce_devices()` (radxa lines 907-910).

### 3.4 DTS delta

Radxa's `arch/arm/dts/sun55iw3p1-soc-system.dts:1214-1248` contains the
`combophy@4f00000` and `pcie@4800000` nodes; aw's corresponding file ends its
`soc` node at `sun55iw3p1-soc-system.dts:1212` and has only the DSI combo PHY
nodes at 913 and 949. The exact nodes to add are:

```
combophy: phy@4f00000 {
    compatible = "allwinner,inno-combphy";
    reg = <0x0 0x04f00000 0x0 0x80000>, <0x0 0x04f80000 0x0 0x80000>;
    reg-names = "phy-ctl", "phy-clk";
    #phy-cells = <1>;
    status = "disabled";
};

pcie: pcie@4800000 {
    compatible = "allwinner,sunxi-pcie-v210-rc";
    ...
    num-lanes = <1>;
    phys = <&combophy PHY_TYPE_PCIE>;
    phy-names = "pcie-phy";
    max-link-speed = <2>;
    ...
    status = "disabled";
};
```

`sun55iw3p1-soc-system.dts` also needs
`#include <dt-bindings/phy/phy.h>` for `PHY_TYPE_PCIE`.

The board file must enable both. `radxa-allwinner-device/configs/cubie_a5e/
uboot-board.dts:1017-1023` already does:

```
&pcie { status = "okay"; };
&combophy { status = "okay"; };
```

`aw-device-config-a527/configs/radxa_a5e/uboot-board.dts` has no such nodes
(the file is used when building against the Allwinner device repo). The
device patch adds them at the end of that file.

### 3.5 A527 board wiring / GMA340

From `radxa-allwinner-device/configs/cubie_a5e/linux-6.6/board.dts` (and the
5.15 file):

- `reg_pcie_3v3` is a fixed regulator on `PL11`, `GPIO_ACTIVE_HIGH`
  (linux-6.6 lines 48-56).
- `gma340_oe` is on `PB7`, `GPIO_ACTIVE_LOW` (lines 70-78).
- `gma340_pcie` is on `PB6`, `GPIO_ACTIVE_HIGH` (lines 82-90).
- `&combophy { phy_use_sel = <0>; }` (lines 1410-1418): PCIe, not USB3.
- `&pcie` has `reset-gpios = <&pio PH 11 ...>` and
  `wake-gpios = <&pio PH 12 ...>`; 5.15 uses active-high for reset, 6.6 uses
  active-low. The user-provided board fact says PH11/PH12 active-high, which
  is what the current U-Boot defconfig/radxa driver assumes.
- `pcie3v3-supply` / `pcie1v8-supply` are Linux regulator links. The U-Boot
  driver reads **underscore** property names
  (`dev_read_string(dev, "pcie3v3_supply")` at
  `pcie_sunxi_rc.c:409-410`), while Linux uses hyphens. The U-Boot DTS should
  not be relied on for these supplies; PL11 is driven through
  `CONFIG_PCIE_POWER_GPIO`.

Radxa's `sunxi_pcie_host_init()` (`pcie_sunxi_rc.c:364-395`) handles
`PL11/PH11/PH12` but not `PB6/PB7`. The patch adds an optional
`sunxi_pcie_gma340_setup()` called from `sunxi_pcie_probe()` before
`sunxi_pcie_plat_hw_init()`:

- `PB7` output low (OE active-low)
- `PB6` output high (PCIe select)
- 10 ms delay

This is marked unverified; it is only compiled when the two new config
strings are non-empty.

### 3.6 orangepi `cf5885b`

The Orange Pi tree is an older/simpler variant of the same Allwinner PCIe
driver:

- `pcie_sunxi_rc.c` is 11,317 bytes versus Radxa's 13,164.
- It has only a reset GPIO (`CONFIG_PCIE_PERST_GPIO`), no WAKE or POWER GPIO
  handling; `sunxi_pcie_host_init()` starts at line 357 and handles only
  PERST.
- `pcie-sunxi.h` is version `1.0.0` and uses a fixed
  `SUNXI_PCIE_DBI_ADDR 0x4800000` rather than `SUNXI_PCIE_BASE`.
- `pcie-sunxi-plat.c` sets `pci->link_gen = 2` and `lanes = 1` in
  `sunxi_pcie_plat_init()` (lines 377-398), rather than reading
  `max-link-speed` from DTS.
- The Orange Pi `sun55iw3p1_nor_defconfig` has no PCIe/NVMe flags; its
  `sun55iw3p1_t527_defconfig` has `CONFIG_NVME=y`,
  `CONFIG_PCIE_ALLWINNER_RC=y`, `CONFIG_AW_INNO_COMBOPHY=y` but no power/wake
  GPIO.

Conclusion: use Radxa's newer driver as the base. Orange Pi is useful only as
a second data point for the PERST-only sequence; it lacks the A5E power/wake
control and the DTS link-speed handling.

### 3.7 Defconfig delta

The new `configs/sun55iw3p1_android_nor_nvme_defconfig` is
`sun55iw3p1_nor_defconfig` plus:

```
CONFIG_DM=y
CONFIG_AW_BLK=y
CONFIG_BLOCK_CACHE=y
CONFIG_PCI=y
CONFIG_DM_PCI=y
CONFIG_CMD_PCI=y
CONFIG_PCIE_ALLWINNER_RC=y
CONFIG_NVME=y
CONFIG_CMD_NVME=y
CONFIG_PHY=y
CONFIG_AW_INNO_COMBOPHY=y
CONFIG_PCIE_PERST_GPIO="PH11"
CONFIG_PCIE_WAKE_GPIO="PH12"
CONFIG_PCIE_POWER_GPIO="PL11"
CONFIG_PCIE_GMA340_OE_GPIO="PB7"
CONFIG_PCIE_GMA340_PCIE_GPIO="PB6"
CONFIG_SUNXI_FLASH_NVME=y
```

`CONFIG_DM=y` is required even though radxa's minimal
`radxa-cubie-a5e_defconfig` omits it; without DM, `DM_PCI` is dropped.
`CONFIG_AW_BLK=y` is selected by `CONFIG_NVME` after the Kconfig change but is
listed explicitly. `CONFIG_BLOCK_CACHE=y` requires the AW_BLK Kconfig change.

---

## 4. SPI NOR layout and `boot_package` size limits

The 16 MiB reference image `cubie_a5e_spi_nor_raw_050624.img` and the source
constants agree on this layout:

| region | physical byte range | sectors (512 B) | source |
|---|---:|---:|---|
| boot0 | 0x000000-0x00F800 | 0-123 | ROM / `boot0_spinor.bin` |
| boot_param | 0x00F800-0x010000 | 124-127 | `BOOT_PARAM_SIZE=2048` (`include/boot_param.h:48`) |
| TOC1 / boot_package | 0x010000-0x0FC000 | 128-2015 | `SPINOR_UBOOT_OFFSET=128`; `TOC1.size=1888` |
| GPT | 0x0FC000-0x100000 | 2016-2047 | `SPINOR_LOGICAL_OFFSET=2016`; `SUNXI_MBR_SIZE=16 KiB` |
| first partition | 0x140000... | 2560... | reference image `ANDROID!` at 0x140000 |

Details:

- `CONFIG_SPINOR_UBOOT_OFFSET=128` (`configs/sun55iw3p1_nor_defconfig:64`)
  places TOC1 at sector 128 = 0x10000.
- `CONFIG_SPINOR_LOGICAL_OFFSET=2016` (line 65) is the logical sector used by
  `sunxi_flash_spinor_read/write`; physical = logical + 2016.
- `sunxi_flashmap.c:152-162`: `BOOT_PARAM.start = 124`, size 4 sectors;
  `TOC1.start = 128`, `TOC1.size = 1888` sectors.
- `sunxi_flash_spinor_download_toc()` (`spinor.c:654-664`) rejects a package
  when `len/512 + 128 > 2016`, i.e. `len > 1888*512 = 966,656` bytes.
- `sunxi_flash_spinor_download_spl()` (`spinor.c:561-569`) rejects a boot0
  image larger than `TOC1.start - BOOT_PARAM.size = 128 - 4 = 124` sectors =
  63,488 bytes. The reference image's boot0 is 61,440 bytes (`0xF000`), so
  it fits with 2,048 bytes to spare.
- `boot_package_nor.cfg` (`aw-device-config-a527/configs/default/
  boot_package_nor.cfg`) lists `u-boot`, `monitor`, `dtb` (no SCP). Radxa's
  package generator (`radxa-pkg-u-boot-aw2501/.github/local/Makefile.local:
  200-210`) packs `u-boot`, `monitor`, `scp`, `dtb`. The SCP addition consumes
  part of the remaining space.
- The reference image's TOC1 header at 0x10000 has `valid_len = 0x000E8000`
  = 950,272 bytes (928 KiB), leaving only
  `966,656 - 950,272 = 16,384` bytes (32 sectors) of headroom. Any
  boot-package growth (larger U-Boot, SCP, additional DTB/logo) must be
  measured; exceeding 966,656 truncated/corrupted the package.
- GPT at 2016: the protective MBR is at 0xFC000, the GPT header at
  0xFC200 (LBA 1), entries at LBA 2-33. `sprite_download.c:1000-1010` and
  1285-1295 skip the backup GPT for SPI NOR; `last_usable_lba` is set to
  `total_sectors - 1` (no backup GPT reserve). `sunxi_sprite_download_mbr()`
  uses `mbr_num = 1` for NOR (`sprite_download.c:120-127`).
- The reference image's first Android boot image is at 0x140000 (2,560
  sectors). The space 0x100000-0x140000 is erased/zero padding.

`boot_package_nor.fex` is therefore a hard 944 KiB (1888-sector) budget, not
1 MiB. The 16 MiB chip itself has 32,768 sectors; GPT and boot_package leave
about 15 MiB for Android partitions/UDISK.

---

## 5. Patch status and validation

### 5.1 Files

- `patches/uboot/0001-cubie-a5e-uboot-nvme.patch` (125,898 bytes)
  - AW_BLK layer (`drivers/block/blk_sunxi.c`, `blk_legacy.c`, `include/blk.h`,
    Kconfig/Makefile, `drivers/nvme/Kconfig`).
  - NVMe cache/DMA fixes (`drivers/nvme/nvme.c`; duplicate PRP allocation
    removed).
  - A527 PCIe RC/PHY drivers and Kconfig/Makefile entries.
  - CCM/CPU PCIe definitions, GPIO configs, optional GMA340 mux/OE.
  - `sunxi_flash` NVMe backend (`nvme_blk.c`, Kconfig/Makefile,
    `flash_interface.h`, `sunxi_flash.c` hook, `include/sunxi_flash.h`).
  - DTS nodes in `arch/arm/dts/sun55iw3p1-soc-system.dts`.
  - Board hooks (`pci_init`, `sunxi_pcie_exit`), bootargs `mbr_offset`/
    `setargs_nor`/NVMe partition names, AVB rollback field bugfix.
  - New `configs/sun55iw3p1_android_nor_nvme_defconfig`.
- `patches/uboot/0002-device-uboot-board-pcie.patch` (423 bytes)
  - Adds `&pcie { status = "okay"; }` and
    `&combophy { status = "okay"; }` to
    `aw-device-config-a527/configs/radxa_a5e/uboot-board.dts`.
- `patches/uboot/nvme_blk.c` (4,508 bytes)
  - Standalone source for the new `drivers/sunxi_flash/nvme_blk.c`.
- `scripts/apply_uboot_integration.py`
  - Applies all of the above to an aw tree; optional third argument applies
    the board DTS enable. It copies the Radxa drivers, performs the textual
    edits, creates the defconfig, and copies `nvme_blk.c`.

### 5.2 Validation performed

- `git apply --check` on a clean `research/src/aw-u-boot-2018` tree:
  **passes**.
- `git apply --check` of `0002-device-uboot-board-pcie.patch` on a clean
  `research/src/aw-device-config-a527`: **passes**.
- WSL Debian build in the temporary worktree:
  - `make ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- \
     sun55iw3p1_android_nor_nvme_defconfig` -> success.
  - `make -j4 ARCH=arm CROSS_COMPILE=arm-linux-gnueabi- KCFLAGS=-Wno-error`
    -> **exit 0**; `u-boot.bin` 507,618 bytes.
  - `drivers/pci/pcie_sunxi_rc.o`, `drivers/pci/pcie-sunxi-plat.o`,
    `drivers/phy/allwinner/sunxi-inno-combophy.o`,
    `drivers/sunxi_flash/nvme_blk.o`, `drivers/block/blk_sunxi.o`,
    `drivers/nvme/nvme.o`, `board/sunxi/board_common.o`,
    `board/sunxi/sunxi_bootargs.o`, `board/sunxi/board_helper.o` all compiled
    with no warnings beyond the pre-existing `sdmmc.c` array-bounds warnings.
  - `sunxi_nvme_desc`, `sunxi_flash_nvme_probe`, `sunxi_flash_is_nvme`,
    `sunxi_pcie_exit`, `aw_blk_dread` are present in `u-boot` symbols.
  - DTS build with the modified board file succeeded; the decompiled
    `dtb` reports `status = "okay"` for both `phy@4f00000` and
    `pcie@4800000`.
- Full build used `-Wno-error` because this vendor tree has GCC 14
  `-Werror=array-bounds` failures in unrelated legacy code; the new files
  themselves are clean.

### 5.3 Unresolved / unverified items

Marked in code as `UNVERIFIED` where relevant:

1. **GMA340 mux/OE polarity and necessity** (`PB7` active-low OE, `PB6`
   active-high PCIe select). The Linux DTS supports this wiring, but U-Boot
   was not run on the A5E. If the mux is wrong, the link will not train.
2. **PH11 reset polarity**: 5.15 DTS says active-high, 6.6 DTS says
   active-low. The U-Boot config/defconfig follows the user-provided
   active-high fact. Verify on hardware.
3. **U-Boot PMIC/rail sequencing**: `pcie_sunxi_plat_power_on()` only calls
   `pmu_set_voltage()` if DTS strings named `pcie1v8_supply`/
   `pcie3v3_supply` exist. The U-Boot DTS has no such strings, and the driver
   reads underscore names while Linux uses hyphen names. PL11 is handled by
   `CONFIG_PCIE_POWER_GPIO`; the AXP2202 rails must already be on from boot0.
4. **Runtime `pci_init()` / `nvme_scan_namespace()`**: compiled and linked but
   not exercised. The exact A527 PCIe link training and NVMe enumeration
   timing (PERST, PHY, 100 ms delays, `max-link-speed=2`) are unverified.
5. **NVMe namespace LBA size**: only 512-byte LBA namespaces are accepted.
   4Kn drives fall back to SPI NOR; `blk_desc.lba` is 32-bit unless
   `CONFIG_SYS_64BIT_LBA` is enabled, so >2 TiB namespaces are not supported
   by this path.
6. **`sunxi_flash_nvme_exit()`** is a no-op; PCIe quiesce is done by
   `board_quiesce_devices()` via `sunxi_pcie_exit()`. If an exit path calls
   `sunxi_flash_exit()` without running board quiesce, the RC is not
   de-initialized.
7. **Fastboot/product mode**: the NVMe swap is only installed in
   `WORK_MODE_BOOT`/`WORK_MODE_SPRITE_RECOVERY` (`sunxi_flash_init_ext()`).
   `WORK_MODE_PRODUCT` still uses `sunxi_flash_probe()` and will not expose
   NVMe partitions. Fastboot writes to `boot`/`super` via `sunxi_flash` would
   need this extended.
8. **`sunxi_flash_nvme_erase()`/`force_erase()`** return -1. Fastboot erase
   of an NVMe partition will fail unless it uses writes/no-op erase.
9. **AVB rollback** is still not enforced (`common/avb_verify.c:607-639`);
   only the header field bug at `sunxi_avb.c:114` was fixed.
10. **Secure storage on SPI NOR** remains a stub
    (`spinor.c:642-648`). A/B falls back to misc, but fastboot lock state,
    HDCP/Widevine keys, and other `CONFIG_SUNXI_SECURE_STORAGE` items are not
    persistent. This is a platform design issue independent of the NVMe
    backend.
11. **GPT lockflag**: standard GPT has no `"softw411"` MBR magic, so
    `gd->lockflag` stays 0/locked unless secure storage or fastboot sets it.
    On a secure build, verify the desired green/locked behavior.
12. **`CONFIG_PHY=y` and `CONFIG_DM=y`** are mandatory. Radxa's minimal
    defconfig omits both; the new defconfig/patch adds them. Without
    `CONFIG_PHY`, `generic_phy_*` becomes an inline `-ENOSYS` stub and PCIe
    probe fails.
13. **AW_BLK** must be ported before NVMe can build with `CONFIG_BLK=n`.
    The patch includes it; if it is dropped, `CONFIG_NVME` cannot be enabled
    and `blk_create_devicef()`/`blk_dread()` are missing.
14. **DTS board include path**: `aw-u-boot-2018` builds
    `sun55iw3p1-soc-system.dts` and copies
    `$(LICHEE_BOARD_CONFIG_DIR)/uboot-board.dts` to `.board-uboot.dts`
    (`Makefile:1033-1071`). The device tree must be the one actually passed by
    the build; if the build uses `radxa-allwinner-device`, its board file
    already enables `&pcie`/`&combophy`.