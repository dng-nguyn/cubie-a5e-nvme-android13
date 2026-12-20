# 18 — Stock U-Boot boot policy reassessment (secure bit 0)

Date: 2026-12-19
Scope: offline analysis of the shipped microSD U-Boot behavior, the
`aw-u-boot-2018` source tree, existing UART/Android logs, and local image
files. No board command was sent; no unlock, secure-storage write, lock-flag
change, microSD/SPI/NVMe write, or reboot was performed.

**Bottom line:** with the live `secure enable bit: 0`, the shipped U-Boot enters
the **non-secure branch** of `sunxi_android_boot()`. That branch does **not**
verify `boot`/`vendor_boot`/`dtbo` signatures and does **not** block, warn, or
shut down on AVB failure. It only reads the three `vbmeta` headers, hashes
them, and appends informational `androidboot.vbmeta.*` / `veritymode` bootargs
(the return value is ignored). **Bootloader unlock is not required for U-Boot
to load an unsigned/modified test kernel, DTB, or ramdisk.** The lock flag only
changes the `androidboot.vbmeta.device_state=` string in that non-secure branch.

---

## 1. Identity of the shipped U-Boot and source/binary comparison

### 1.1 Live identity

Every cold boot on COM7 prints:

- `U-Boot 2018.07-00005-g63500d6 (Oct 14 2024 - 08:46:00 +0000) Allwinner Technology`
  (`logs/uart-stage1-noop-20261218.txt:298`,
  `logs/uart-reset-to-android-20261219.txt:83`,
  `logs/uart-fastboot-fresh-20261219.txt:131`)
- `secure enable bit: 0`
  (`logs/uart-stage1-noop-20261218.txt:305`,
  `logs/uart-reset-to-android-20261219.txt:90`,
  `logs/uart-fastboot-fresh-20261219.txt:138`)
- Boot chain before U-Boot is boot0 `BOOT0 commit : 1cbb5ea8b3`, BL31
  `v2.5(debug):55b180a27`, no OP-TEE (`ERROR: Error initializing runtime
  service opteed_fast`; `logs/uart-stage1-noop-20261218.txt:291-295`).
- U-Boot prints `workmode = 0,storage type = 1` (SD/MMC boot) and
  `Loading Environment from SUNXI_FLASH... OK`
  (`logs/uart-fastboot-fresh-20261219.txt:145-177`).

### 1.2 Source tree vs. shipped binary

- Local source: `research/src/aw-u-boot-2018` @
  `bb3a8452e9af4e49c6acb1a8a3c04220acf85e05` (2025-07-29, branch
  `a733-radxa-v1.0`). The clone is grafted/shallow (`git log --all` has only
  that one commit), so commit `63500d6` is not present in the local object
  database.
- The board's actual microSD U-Boot binary was not dumped in this offline pass,
  so a byte-for-byte binary comparison was not possible.
- The local `C:\Users\Admin\Downloads\cubie_a5e_spi_nor_raw_050624.img` is a
  **different** image: its U-Boot item is
  `U-Boot 2018.07-00016-g167377c-dirty (Jun 24 2025 - 18:13:48 +0800)` with
  `secure_mode=0`, `secureos_exist=0`
  (`logs/image-cubie-spi-analysis.txt:51-53`). It is a Radxa Linux/SPI
  reference image (`bootcmd=run distro_bootcmd` etc.), not the board's Android
  microSD U-Boot. It does contain the same `sunxi_android_boot` strings
  (`logs/cubie-spi-strings.txt`: `total_size = %d`, `orange_warning.bmp`,
  `boota: verify the %s failed`, `androidboot.vbmeta.*`).
- Despite the exact-binary gap, the **live behavior of the shipped U-Boot
  proves which branch it executes** (section 2.4), and that behavior matches
  source `bb3a845` exactly.

### 1.3 Defconfig context

`configs/sun55iw3p1_defconfig` has:

- `CONFIG_SUNXI_SECURE_BOOT=y` (line 13) — compile-time option, but ...
- `CONFIG_SUNXI_AVB=y` (line 116)
- `CONFIG_SUNXI_ANDROID_BOOT=y` (line 117)
- `CONFIG_ANDROID_AB=y` (line 120)
- `CONFIG_CMD_SUNXI_EFEX=y` (line 127)
- `CONFIG_CMD_FASTBOOT=y` (line 132)
- `CONFIG_OF_SEPARATE=y` / `CONFIG_SUNXI_NECESSARY_REPLACE_FDT=y` (lines 231-232)

`configs/sun55iw3p1_nor_defconfig` has
`#CONFIG_SUNXI_SECURE_BOOT=y` (line 13) plus the same AVB/Android/EFEX/
FASTBOOT/REPLACE_FDT options (lines 96-110, 195-196). Either way, the
`sunxi_android_boot()` decision is a **runtime** test of `gd->securemode`, not
a compile-time `#ifdef` (see 2.1).

---

## 2. Exact runtime boot policy in `sunxi_android_boot.c`

### 2.1 `gd->securemode` is set from the hardware secure bit

- `board/sunxi/board.c:198` calls `sunxi_probe_securemode()`.
- `board/sunxi/board_common.c:202-251`:
  - reads the secure-board bit; prints `secure enable bit: %d` (line 207);
  - if nonzero → `SUNXI_SECURE_MODE_WITH_SECUREOS` or
    `SUNXI_SECURE_MODE_NO_SECUREOS` (lines 209-219);
  - if zero → `gd->securemode = SUNXI_NORMAL_MODE` (0) (line 233).
- Live log `secure enable bit: 0` therefore gives `gd->securemode == 0`
  (normal / non-secure mode) on every boot in the current logs.

### 2.2 Caller: a nonzero return from `sunxi_android_boot()` aborts bootm

`cmd/bootm.c:244-248`:

```c
#ifdef CONFIG_SUNXI_ANDROID_BOOT
    if (sunxi_android_boot(env_get("boot_from_partion"),
                           os_load_addr)) {
        return -1;
    }
```

So the only way U-Boot blocks a kernel at this layer is if `sunxi_android_boot()`
returns nonzero.

### 2.3 Secure branch (`gd->securemode != 0`) — the only enforcing path

`board/sunxi/android/sunxi_android_boot.c:85-205`:

- **Secure + unlocked** (`gd->lockflag == SUNXI_UNLOCKED`, lines 90-115):
  sets orange state, shows `orange_warning.bmp`, waits up to 5 s, calls
  `android_vbmeta_avb_verify("unlocked")` and ignores its return, then boots.
- **Secure + locked** (any other lock flag, lines 115-205):
  - Sets `SUNXI_VB_INFO_LOCK=1` and calls
    `android_vbmeta_avb_verify("locked")` (line 121).
  - If that returns 0: `ret = sunxi_verify_os(os_load_addr, image_name)`
    (lines 122-123).
  - If it returns 1: reads `vbmeta` data (`sunxi_avb_read_vbmeta_data`,
    lines 128-129), computes length via `android_image_get_end_by_avbfooter()`
    or `android_image_get_end()` (lines 132-139), then calls
    `verify_image_by_vbmeta(image_name, os_load_addr, total_len, vb_meta_data,
    vb_len, "vbmeta")` (lines 140-144).
  - Any nonzero `ret` → `verifiedbootstate=red`, prints
    `boota: verify the %s failed` / `Your device is corrupt...`, shows
    `red_warning.bmp`, `mdelay(30000)`, `sunxi_board_shutdown()`, and
    `return -1` (lines 194-204).
- `sunxi_verify_os()` and the main `verify_image_by_vbmeta()` call are **only**
  reachable inside this secure locked branch (besides
  `verify_image_by_vbmeta()`'s own recursive in-partition fallback,
  `board/sunxi/sunxi_image_verifier.c:790-836`).

### 2.4 Non-secure branch (`gd->securemode == 0`) — reporting only, no enforcement

`board/sunxi/android/sunxi_android_boot.c:207-225`:

```c
#ifdef CONFIG_SUNXI_AVB
    else {
        u32 start_block;
        start_block = sunxi_partition_get_offset_byname("vbmeta");
        if (start_block) {
            if (gd->lockflag == SUNXI_UNLOCKED) {
                android_vbmeta_avb_verify("unlocked");
            } else {
                android_vbmeta_avb_verify("locked");
            }
        }
    }
#endif
    return 0;
```

Key points, line by line:

1. The return value of `android_vbmeta_avb_verify()` is **discarded** (lines
   216-220). There is no `ret`, no branch, no warning, no shutdown.
2. `sunxi_android_boot()` unconditionally `return 0` at line 225 after the
   `if/else`. Therefore `do_bootm()` at `cmd/bootm.c:245-248` never aborts
   because of AVB in non-secure mode.
3. `sunxi_verify_os()` and `verify_image_by_vbmeta()` are **not called at all**
   in this branch. The only AVB function called is
   `android_vbmeta_avb_verify()`.

What `android_vbmeta_avb_verify()` actually does
(`sunxi_android_boot.c:35-78`, under `CONFIG_SUNXI_AVB`):

- Reads first 512 bytes of `vbmeta`, `vbmeta_system`, `vbmeta_vendor` headers
  via `sunxi_avb_read_vbmeta_head()` (lines 47-64). With A/B aliasing these
  names resolve to the active slot (`sys_partition.c:283-310`).
- Sums the three header-declared sizes (`sunxi_avb_vbmeta_size()` =
  `authentication_data_block_size + auxiliary_data_block_size + 256`,
  `sunxi_avb.c:51-56`) and logs `total_size` (lines 65-68).
- If the main `vbmeta` header magic is `AVB0`
  (`sunxi_avb_check_magic()`, `sunxi_avb.c:13-16`), calls
  `sunxi_avb_verify_all_vbmeta()` (lines 69-71).
- `sunxi_avb_verify_all_vbmeta()` (`sunxi_avb.c:118-220`) only:
  - allocates buffers, reads the three vbmeta partitions (lines 164-190);
  - computes **SHA-256 of the concatenated raw vbmeta headers**
    (`sunxi_sha_calc(sha1_hash, 32, addr, vbmeta_size + ...)`, lines
    191-199);
  - prints the hash and returns `1` (lines 201-208).
  - It does **not** check RSA signatures, public keys, descriptors, or hash
    trees, and it does not inspect the boot image.
- On that return, `sunxi_avb_setup_env("2.0", "sha256", total_size, sha1_hash,
  lock_state)` (`sunxi_avb.c:58-85`) appends:
  - `androidboot.vbmeta.avb_version=2.0`
  - `androidboot.vbmeta.hash_alg=sha256`
  - `androidboot.vbmeta.size=<total_size>`
  - `androidboot.vbmeta.digest=<sha256>`
  - `androidboot.vbmeta.device_state=<unlocked|locked>`
  - `androidboot.veritymode=<disabled if vbmeta flags HASHTREE_DISABLED,
    else enforcing>`
  to the `bootargs` environment variable.
- If any vbmeta is missing/invalid, the magic check fails and the function
  returns 0 without appending these bootargs. The caller still ignores that.
  (There is a latent stack-uninitialized-size bug if a header read fails, but
  it affects only the logged `total_size`/hash inputs; it cannot return -1 to
  `do_bootm` because the return value is ignored.)

Later in the same `do_bootm()` (`cmd/bootm.c:330-331`),
`update_bootargs()` (`board/sunxi/sunxi_bootargs.c:271+`) appends additional
`androidboot.*` arguments, and
`update_vendorbootconfig_and_bootgargs()` moves all `androidboot.*` keys from
`bootargs` into the vendor bootconfig
(`sunxi_bootargs.c:504-583`, `android_image_cmdline_to_vendorbootconfig()`
lines 537-583). That is why the live `/proc/bootconfig` contains the vbmeta
keys while `/proc/cmdline` does not.

Also note `sunxi_bootargs.c:372-376`: `androidboot.verifiedbootstate=...` is
appended **only** when `gd->securemode` is nonzero. Its absence live is
consistent with `gd->securemode == 0`.

### 2.5 Live proof that the shipped U-Boot ran this exact non-secure branch

1. **No `verifiedbootstate`:** `getprop ro.boot.verifiedbootstate` is empty
   (`logs/live-probe-serial-avb-01.txt:51-58`; `logs/unlock-assessment-20261219.txt:7`)
   and there is no `androidboot.verifiedbootstate` in `/proc/bootconfig`
   (`logs/live-probe-serial-baseline-01.txt:131-158`). A secure-mode boot would
   have emitted green/yellow/orange/red as shown in `sunxi_android_boot.c`.
2. **vbmeta reporting keys are present with `device_state=locked`:**
   `logs/live-baseline-adb-01.txt:13-17` and
   `logs/live-probe-serial-baseline-01.txt:135-140`:
   ```
   androidboot.vbmeta.avb_version = "2.0"
   androidboot.vbmeta.hash_alg = "sha256"
   androidboot.vbmeta.size = "9216"
   androidboot.vbmeta.digest = "a1d3f91a207f8061b6fe175ad8562c6e032bcc76c1299a689a4a2181533b659c"
   androidboot.vbmeta.device_state = "locked"
   androidboot.veritymode = "enforcing"
   ```
   These strings are produced only by `sunxi_avb_setup_env()`, which is called
   only from `android_vbmeta_avb_verify()` in the non-secure `else` branch (or
   the secure orange branch, which would also set `verifiedbootstate=orange`
   and print the orange warning; neither occurred).
3. **Digest independently recomputed and matched (offline):** reading the
   first `auth+aux+256` bytes of each live vbmeta:
   - `vbmeta_a.img` → auth 320 + aux 5184 + 256 = 5760 B
   - `vbmeta_system_a.img` → 320 + 1152 + 256 = 1728 B
   - `vbmeta_vendor_a.img` → 320 + 1152 + 256 = 1728 B
   - total = 9216 B; SHA-256 of the concatenation =
     `a1d3f91a207f8061b6fe175ad8562c6e032bcc76c1299a689a4a2181533b659c`,
     byte-for-byte equal to the live `androidboot.vbmeta.digest`.
   - All three headers have flags `0x0` → `veritymode=enforcing` as observed.
   This proves the shipped U-Boot executed `sunxi_avb_verify_all_vbmeta()` and
   `sunxi_avb_setup_env()` from the non-secure branch — i.e. the shipped
   binary has `CONFIG_SUNXI_AVB` and `CONFIG_SUNXI_ANDROID_BOOT` and
   `gd->securemode == 0`.
4. **No red/orange/30 s warning/shutdown** in any normal boot UART log
   (`logs/uart-stage1-noop-20261218.txt:298-385`,
   `logs/uart-reset-to-android-20261219.txt:83-...`).
5. **Stage 1 modified `dtbo_a` booted normally:** original SHA-256
   `6d4ab22f...e78721` was replaced by a different noop dt_table SHA-256
   `ad2ac784...f40`; Android still booted to completion with no AVB/U-Boot
   rejection (`logs/dtbo-test-results-20261218.txt:7-23, 89`;
   `logs/live-stage1-noop-check.txt:7`). U-Boot itself applies the active
   slot's `dtbo` via `sunxi_support_ufdt()` in `arch/arm/lib/bootm.c`
   (`CONFIG_SUNXI_ANDROID_OVERLAY`), and it did so without any signature
   check (consistent with the non-secure branch).

### 2.6 `gd->lockflag` in non-secure mode

- `gd->lockflag` is set either from an Allwinner MBR `lockflag` (not present
  on this GPT card; `sys_partition.c:235-258`), or from the secure-storage
  `fastboot_status_flag` read in `board_late_init()` →
  `sunxi_fastboot_status_read()` (`board_common.c:742,787`;
  `usb_fastboot.c:1846-1887`). On this card no `fastboot_status_flag` exists,
  so it ends as `SUNXI_LOCKED` (`0xAA`) or `0` — either way **not**
  `SUNXI_UNLOCKED` (`0xA5`).
- In non-secure `sunxi_android_boot()`, `lockflag` is used only to choose
  `android_vbmeta_avb_verify("unlocked")` vs `("locked")`, i.e. only the value
  of `androidboot.vbmeta.device_state=`. It does not gate kernel loading or
  cause any verification.
- If an unlock flag were written, in this non-secure build it would only
  change that bootarg to `unlocked`; it would **not** produce
  `verifiedbootstate=orange` (that requires `gd->securemode != 0`). See also
  `research/13-secure-storage-unlock.md:252-268`.
- In non-secure mode, `sunxi_fastboot_status()` returns `-1`
  (`usb_fastboot.c:1889-1897`), so `fastboot` `flash:` / `erase:` /
  `download:` / `boot` / `getvar:` guards (`if (!sunxi_fastboot_status())`)
  are all false; these fastboot commands are allowed without unlock.
  `fastboot oem unlock` itself only does anything when `gd->securemode` is
  secure; in normal mode it prints `the system is normal` and returns
  `FAILthe requst is invalid` via `sunxi_oem_op_lock(0)` (`usb_fastboot.c:
  1393-1466`, `1196-1255`; `research/12-uboot-unlock-audit.md:44-75`).

---

## 3. Would an unsigned/modified kernel be accepted?

**Yes — U-Boot will accept and boot an unsigned/modified kernel in the
current state (secure enable bit 0).**

Evidence chain:

1. `do_bootm()` loads the active slot's `boot` image data into RAM and calls
   `sunxi_android_boot(image_name, os_load_addr)` (`cmd/bootm.c:245-248`).
2. With `gd->securemode == 0`, `sunxi_android_boot()` only reads vbmeta
   headers and returns 0 (`sunxi_android_boot.c:207-225`). It never hashes,
   parses, or validates `os_load_addr` (the kernel/boot image), never checks
   `dtbo`, and never checks the image's AVB footer.
3. The only functions that inspect the boot image are `sunxi_verify_os()`
   (callers: only `sunxi_android_boot.c:119,122`, secure branch; and
   `cmd/bootm.c:287`, inside `#else` of `CONFIG_SUNXI_ANDROID_BOOT`, compiled
   out because `CONFIG_SUNXI_ANDROID_BOOT=y` is proven by live boot) and
   `verify_image_by_vbmeta()` (caller: only `sunxi_android_boot.c:140`, secure
   locked branch). Neither is reachable with `gd->securemode == 0`.
4. Live `dtbo_a` modification (stage 1) confirms the shipped binary accepted a
   modified boot-chain component without AVB rejection; the live bootconfig
   confirms the shipped binary's vbmeta path is the non-enforcing reporting
   branch.
5. U-Boot also applies the active slot's dtbo overlay in
   `arch/arm/lib/bootm.c` (`CONFIG_SUNXI_ANDROID_OVERLAY`) without checking
   it.

### 3.1 Required conditions that still apply (not AVB)

Even though AVB does not block the kernel, the normal Android boot flow still
requires valid, properly structured, matching-slot images:

- **Active slot mapping:** `sunxi_replace_android_ab_system()`
  (`sys_partition.c:283-310`) appends `_a` or `_b` to names listed in
  `ab_partition_list` (default array includes `boot`, `vendor_boot`,
  `init_boot`, `dtbo`, `vbmeta`, `vbmeta_system`, `vbmeta_vendor`), based on
  `ab_select_slot_from_partname("misc")`. `sunxi_update_bootcmd()`
  (`board_helper.c:806-851`) sets `slot_suffix` accordingly. Current `misc`
  metadata selects A (A prio 15/successful 1; B prio 15/successful 0/tries 7;
  `logs/slot-b-assessment-20261218.txt`). So to boot slot B, B's partitions
  and `misc` A/B metadata must be populated/selected.
- **DTB source:** at `board_late_init()`, `sunxi_replace_fdt_v2()`
  (`board_common.c:830-834`; `sunxi_replace_fdt.c:274-313`) reads the active
  slot's `vendor_boot` (via the `boot` image header v4 path in
  `android_image_get_dtb()`, `common/image-android.c:581-620`), falling back
  to a `dtb` partition if present. That DTB becomes `gd->fdt_blob` and is what
  `do_bootm_linux()` hands to the kernel. So the new
  `sunxi-dtb-legacy-phy.dtb` / `sunxi-dtb-dw-host.dtb` must be in the active
  slot's `vendor_boot` (or supplied by an equivalent DT/overlay path); U-Boot
  will not pick up the slot-B test DTB while slot A is active.
- **Ramdisk source:** `android_image_get_ramdisk()` looks up the active slot's
  `init_boot` partition when present (`common/image-android.c:441-460`), and
  the vendor ramdisk comes from the active `vendor_boot`. A diagnostic ramdisk
  must be in the active slot's `init_boot`/`vendor_boot` (or built into the
  kernel if using a legacy-uImage boot path).
- **Android userspace / dm-verity is separate:** U-Boot not enforcing AVB does
  not make Android 13 userspace accept an unsigned 4-descriptor `vbmeta_b`.
  With `androidboot.vbmeta.device_state=locked` and `veritymode=enforcing`
  (as the non-secure branch reports when the vbmeta header is valid with
  flags 0), first-stage init / `fs_mgr` may still fail verified mounts or
  reject vbmeta coverage. Missing/zero `vbmeta_b` simply makes U-Boot omit
  the vbmeta bootconfig entries; it still does not block boot. A diagnostic
  ramdisk or a fully consistent test installation avoids this separate
  userspace layer.

### 3.2 What would change the conclusion

If the hardware secure bit were 1 (fused secure device) or a differently
configured U-Boot is used such that `gd->securemode != 0`, the **secure
locked** branch would execute `sunxi_verify_os()` /
`verify_image_by_vbmeta()`, fail on an unsigned/modified kernel, set
`verifiedbootstate=red`, show `red_warning.bmp`, wait 30 s, and call
`sunxi_board_shutdown()` then `return -1`. Only in that scenario would
unlock/signing be a boot gate. The live secure bit is 0 on every captured
boot.

---

## 4. Documented recoverable development boot / recovery options

| Option | What source/live evidence shows | Limitations / status |
| --- | --- | --- |
| **Slot-B test images on a disposable microSD clone (recommended)** | Write `boot_b`, `vendor_boot_b` (test DTB + vendor ramdisk + bootconfig), `init_boot_b`, `dtbo_b`, optional `vbmeta_b`; set `misc` A/B metadata to select B. U-Boot maps names to `_b` via `sys_partition.c:283-310` and `board_helper.c:841-848`. | No unlock needed; unsigned images accepted by U-Boot per section 3. Original microSD must stay untouched; use a known-good separate card per parent review. Userspace dm-verity/AVB still separate. Slot B is currently all zero, so all required `_b` partitions must be written on the test medium. |
| **`fastboot boot` legacy uImage** | `drivers/sunxi_usb/usb_fastboot.c:1064-1122` `__boot()`: requires `all_download_bytes > 2048`; skips a 2048-byte prefix (`CFG_FASTBOOT_MKBOOTIMAGE_PAGE_SIZE`) and requires a legacy U-Boot `image_header_t` (`IH_MAGIC` 0x27051956) at offset 2048. If valid, calls `do_bootm(NULL, 0, 2, bootm)` at that address; sends no final status response (response TX is commented out). In normal mode `sunxi_fastboot_status()` returns -1 (`usb_fastboot.c:1889-1897`), so `boot` is allowed. | Standard Android `boot.img` (starts `ANDROID!`, not `IH_MAGIC` at +2048) is rejected; a custom host must send the 2048-byte header + legacy uImage (and ideally an initrd in a multi-image uImage). It does **not** load slot `vendor_boot`/`init_boot`; the DTB is `gd->fdt_blob` already loaded from the active slot's `vendor_boot` at `board_late_init()` (`common/bootm.c:330-371`; `sunxi_replace_fdt.c:274-313`). So it cannot by itself apply the new slot-B DTB or ramdisk; DTB comes from active slot (slot A stock DTB unless changed). Also needs the fastboot gadget reachable: Windows `fastboot.exe` did not see `VID_1F3A/PID_1010`; `scripts/fastboot_winusb.py` was written but no confirmed command exchange is logged, and at the pause the gadget was last seen in PnP (`logs/live-fastboot-visibility-03-20261219-003458.txt:44-52`). |
| **U-Boot interactive shell over UART** | Live evidence: the board was at `=>` prompt and accepted `reset` (`logs/uart-reset-to-android-20261219.txt:1-5`), after which boot proceeded. Source `common/autoboot.c:228-250`: with `bootdelay=0` an early `tstc()` pre-loop accepts three `s`/`S` characters (`sss`) to set `abort=1` and `set_boot_debug_mode(1)`; `board_helper.c:796-798` also sets `uboot_shell=1` for the `SUNXI_UBOOT_FLAG` (misc/RTC "uboot" mode). | Useful for recovery: `reset`, `run`, `setenv`, `saveenv`, `bootm`, `fastboot`, `efex`, `sunxi_flash read`, etc. Default-y commands include bootm (`cmd/Kconfig:203-207`), run (277-281), saveenv (391-396), memory (516-520), loadb/loads (820-830), source/setexpr; defconfig enables fastboot, efex, FAT, part, gpt, ab_select (`configs/sun55iw3p1_defconfig:120-134`). Loading a 32 MB kernel over 115200 UART via `loady`/`loadb` is slow; the shell is best for recovery/control or launching `fastboot`/`efex`, not the primary kernel delivery. |
| **`fastboot` gadget (normal mode) flash/download** | `usb_fastboot.c:1940-2055`: `flash:`, `erase:`, `download:`, `boot`, `getvar:` are not limited when `sunxi_fastboot_status()` returns -1 (normal mode). | Writes to whichever medium U-Boot sees as `sunxi_flash` (the microSD on current boot) — do not use on the original card. Same WinUSB transport caveat as above. |
| **FEL / Allwinner "maskrom"** | Allwinner has no separate Rockchip-style maskrom; BootROM FEL is the equivalent. Schematic v1.2 (2025-01-13) shows A527 pin F16 `FEL` on net `FEL_UBOOT` and a `UBOOT Key` (`research/artifacts/radxa_cubie_a5e_schematic_v1.2_20250113.txt:133,139,804-809`); product brief lists `1× UBOOT Button`. Holding UBOOT at power-on is the hardware FEL entry (not tested in this pass). Software entry: U-Boot `efex` command (`cmd/sunxi_efex.c:13-27`, `CONFIG_CMD_SUNXI_EFEX=y`) and fastboot `oem efex` (`usb_fastboot.c:1439-1446`) both call `sunxi_board_run_fel()` (`board_common.c:958-968`: sets RTC FEL flag, closes source, resets CPU). Local `sunxi-tools` (v1.4.2-195-g7540cb2) `soc_info.c:618-632` has an A523 entry (SoC ID 0x1890, SRAM `spl_addr=0x44000`), and `fel-spiflash.c:599-608` provides `spiflash-info/read/write`. | `sunxi-fel` is an x86-64 Linux ELF requiring WSL + USB passthrough or a native rebuild; A527-specific FEL operation and the A523 SPI controller path are **not verified on this board** (`research/04-local-images-and-alternatives.md:277-283, 376-388`). FEL is the strongest candidate for SPI backup/recovery (`fel-spiflash-read/write`). FEL does not initialize DRAM for you; booting a full Linux kernel directly via FEL requires a DRAM-initializing payload/SPL or vendor boot0 and is not an established drop-in test path here. |

### 4.1 What U-Boot does at normal boot (for context)

- `sunxi_update_bootcmd()` translates `setargs_nand` → `setargs_mmc` for SD
  (`board_helper.c:806-839`) and selects `slot_suffix` via A/B `misc`
  (`board_helper.c:841-848`). Live `androidboot.mode=normal` and
  `androidboot.slot_suffix=_a` in `/proc/bootconfig` are consistent with the
  stock `run setargs_mmc boot_normal` path (`sunxi_bootargs.c:280-292`).
- `boot_normal` reads the active `boot` partition and calls `bootm`; slot
  names are aliased by `sunxi_replace_android_ab_system()`.
- `board_late_init()` reads the secure-storage fastboot flag (non-fatal if
  absent), builds bootcmd/slot suffix, and loads DTB via
  `sunxi_replace_fdt_v2()`.

---

## 5. Recommendation

1. **Do not unlock and do not edit raw secure storage, lock flags, the
   original microSD, SPI, or NVMe for this boot-policy issue.** Unlock is not
   required for U-Boot to load the test kernel, and on this non-secure build
   `fastboot oem unlock` cannot unlock anyway (`the system is normal` →
   `FAILthe requst is invalid`). The raw secure-storage route would only
   change the `androidboot.vbmeta.device_state` bootarg in this build and adds
   card-write risk for no kernel-loading benefit.
2. **Load the test kernel through the active slot mechanism on a disposable
   known-good microSD clone** (or an explicitly authorized test medium),
   keeping the original microSD intact:
   - populate slot B with `boot_b`, `vendor_boot_b` (including the matching
     test DTB + vendor ramdisk + bootconfig), `init_boot_b` (diagnostic
     ramdisk with matched modules), `dtbo_b` as required, and optionally the
     unsigned `vbmeta_b`;
   - set `misc` A/B metadata so slot B is selected (and keep a trivial way to
     restore slot A selection);
   - capture UART from reset. U-Boot's non-secure branch will accept the
     unsigned images; no red warning/shutdown is expected from U-Boot.
   - A diagnostic ramdisk should avoid relying on Android's verified
     system/vendor mounts; full Android mount/verity with the 4-descriptor
     unsigned `vbmeta_b` remains a separate userspace gate noted in the
     parent review.
3. **Treat `fastboot boot` legacy-uImage as a secondary, not primary, test
   path** unless a self-contained multi-image uImage (kernel + initrd) is
   built and only the active slot's DTB is needed. It cannot load slot B's
   new DTB/vendor ramdisk, standard `boot.img` is rejected, and fastboot
   transport on this host is not confirmed (custom WinUSB client; Windows
   `fastboot.exe` did not enumerate the gadget).
4. **Keep recovery options ready:** UART `=>` shell is confirmed reachable
   (`reset` worked); FEL via UBOOT key or U-Boot `efex`/`fastboot oem efex`
   plus `sunxi-fel`/`fel-spiflash` is the candidate SPI backup/recovery path
   but must be verified on A527 hardware before relying on it for SPI work.
5. Revisit unlock/signing only if the security state changes (secure bit 1 or
   a secure-mode U-Boot): then the locked secure branch would enforce
   `sunxi_verify_os()` / `verify_image_by_vbmeta()` and reject unsigned test
   kernels.

---

## 6. Evidence index

Source (`research/src/aw-u-boot-2018`, commit `bb3a845`):

- `board/sunxi/android/sunxi_android_boot.c`: non-secure vs secure branch,
  lines 35-78, 81-226
- `board/sunxi/android/sunxi_avb.c`: `sunxi_avb_check_magic` 13-16,
  `sunxi_avb_setup_env` 58-85, `sunxi_avb_verify_all_vbmeta` 118-220,
  `sunxi_avb_read_vbmeta_data` 546-585
- `cmd/bootm.c`: `sunxi_android_boot` caller 244-248; update_bootargs 330;
  update_vendorbootconfig 331
- `board/sunxi/board.c:198`; `board/sunxi/board_common.c:202-251`
  (`sunxi_probe_securemode`), 830-834 (`sunxi_replace_fdt_v2`)
- `board/sunxi/sunxi_bootargs.c:271-380` (`update_bootargs`),
  504-583 (`update_vendorbootconfig_and_bootgargs` /
  `android_image_cmdline_to_vendorbootconfig`)
- `board/sunxi/sunxi_replace_fdt.c:274-313` (`sunxi_get_dtb`,
  `sunxi_replace_fdt_v2`), 315-328 (`set_working_fdt`)
- `board/sunxi/sys_partition.c:283-310` (A/B name aliasing)
- `board/sunxi/board_helper.c:756-851` (bootcmd, slot suffix, misc/RTC modes)
- `common/autoboot.c:228-250` (`sss` abort / `uboot_shell`)
- `common/image-android.c:441-460` (init_boot ramdisk), 581-620 (DTB)
- `common/bootm.c:314-371` (Sunxi uses `gd->fdt_blob`), 830-840
- `arch/arm/lib/bootm.c:360-380` (`sunxi_support_ufdt` dtbo merge)
- `drivers/sunxi_usb/usb_fastboot.c`: `__boot` 1064-1122, `__oem_operation`
  1393-1466, `sunxi_fastboot_status_read` 1846-1887,
  `sunxi_fastboot_status` 1889-1897, command loop 1940-2055
- `configs/sun55iw3p1_defconfig:13, 116-120, 127, 130-134, 231-232`;
  `configs/sun55iw3p1_nor_defconfig:13, 96-110, 195-196`

Live logs:

- `logs/uart-stage1-noop-20261218.txt:291-385`
- `logs/uart-reset-to-android-20261219.txt:1-5, 83-...`
- `logs/uart-fastboot-fresh-20261219.txt:131-...`
- `logs/live-probe-serial-baseline-01.txt:131-158`
- `logs/live-baseline-adb-01.txt:13-17`
- `logs/live-probe-serial-avb-01.txt:51-85`
- `logs/dtbo-test-results-20261218.txt:7-23, 89`
- `logs/live-stage1-noop-check.txt:7`
- `logs/live-slot-b-inspect-01.txt`, `logs/slot-b-assessment-20261218.txt`
- `logs/live-fastboot-visibility-03-20261219-003458.txt`
- `logs/image-cubie-spi-analysis.txt:51-53` (reference SPI image, not board
  microSD U-Boot)
- `research/artifacts/radxa_cubie_a5e_schematic_v1.2_20250113.txt:133, 139,
  804-809`; `research/artifacts/radxa_cubie_a5e_product_brief.txt:100`
- `C:\Users\Admin\Downloads\sunxi-tools\soc_info.c:618-632`,
  `fel-spiflash.c:599-608`

Prior project reports:

- `research/12-uboot-unlock-audit.md` (unlock behavior, fastboot limitations)
- `research/13-secure-storage-unlock.md:232-268` (non-secure unlock-flag
  behavior)
- `research/04-local-images-and-alternatives.md:277-283, 376-388`
  (FEL/sunxi-fel status)
- `logs/slot-b-assessment-20261218.txt` (A/B metadata and slot B zero state)
