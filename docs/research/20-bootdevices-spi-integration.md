# 20 — `boot_devices` in compiled DTBs + NVMe env integrated into SPI candidate

Date: 2026-12-19
Scope: **offline only**. No unlock, no raw secure-storage edit, no microSD write,
no SPI flash, no NVMe write, no board command or reboot. All work was file-level
under `C:\Users\Admin\Desktop\Cubie-A5E-NVMe` (with WSL `dtc`/`python3`).

Artifacts: `patches/android/option-a-v2/boot-devices-fix/` and
`images/spinor-candidate-env-nvme/`. Preserved original:
`images/spinor-candidate/` (unchanged).

---

## P3 — `boot_devices` in compiled artifacts

### 1. Shipped test DTBs (confirmed)

Both new DTBs carry only the SD/MMC fallback value and lack the PCIe path:

| DTB | SHA-256 | `/firmware/android/boot_devices` |
| --- | --- | --- |
| `research/artifacts/sunxi-dtb-legacy-phy.dtb` | `ec757a4929c124581906b2cd5324f1fb30af4ec9bbc114bec1cbede919844cab` | `soc@3000000/4020000.sdmmc,soc@3000000/4022000.sdmmc,soc@3000000` |
| `research/artifacts/sunxi-dtb-dw-host.dtb` | `bcd52c8c646b034f8b4e6e1cf7de0241451e734ff31184f63d7f05b6e437a8e1` | same |

Both contain `/soc@3000000/pcie@4800000` with `status = "okay"`
(`allwinner,sunxi-pcie-v210-rc` in legacy-phy, `allwinner,sun55iw3-pcie` +
`snps,dw-pcie` in dw-host), and neither `boot_devices` string contains
`soc@3000000/4800000.pcie`. The third original token is the truncated
`soc@3000000`. The stock `vendor_boot_a` DTB
(`slot-b-test/vendor_boot_a_unpacked/dtb`, `342b5367...`) has the same
SD-only value.

### 2. Corrected DTBs (decompile → patch → recompile → verify)

Script: `patches/android/option-a-v2/boot-devices-fix/build_boot_devices_fix.sh`
(WSL, DTC 1.7.2). Steps per variant:

1. `dtc -I dtb -O dts` on the shipped DTB (a no-change round trip of both
   originals is byte-identical to the shipped DTBs).
2. Replace exactly one line: `boot_devices = "<original>";` →
   `boot_devices = "<target>";` under `/firmware/android`.
3. `dtc -I dts -O dtb`.
4. Verify with `fdtget`: exact target value; re-decompile and diff against the
   original DTS shows exactly the one changed line; old NUL-terminated
   property string absent; PCIe node still present.

| Variant | `boot_devices` value | Patched DTB SHA-256 |
| --- | --- | --- |
| legacy-phy, NVMe-only | `soc@3000000/4800000.pcie` | `45d48378eb47456f08563ca0047bb0e10e36b75e0e98e62e18cdd1c9820c24d3` |
| dw-host, NVMe-only | `soc@3000000/4800000.pcie` | `898fb27d728b9d7503a4d5c95e57239c3eab86813bba4c34da2147058e4ee11d` |
| legacy-phy, dual (microSD bootstrap) | `soc@3000000/4020000.sdmmc,soc@3000000/4022000.sdmmc,soc@3000000/4800000.pcie` | `a370f4d9951bfda35d3ebf1ea89b31216cdec7f881104edf0d57046574e3e29d` |
| dw-host, dual (microSD bootstrap) | same dual value | `85f25e0dd1ad6612d5b8735580fed215eb51ebdd8091c5dbe3321dbcc77dcca5` |

Use NVMe-only for the SPI/final NVMe path. Use dual when booting from microSD
while Android storage is on NVMe (keeps both MMC paths plus the PCIe path).

### 3. Stock vendor bootconfig, `env-nvme.txt`, Option A BoardConfig

- **Stock `vendor_boot_a` bootconfig** (`slot-b-test/vendor_boot_a_unpacked/bootconfig`,
  SHA-256 `7fbd7cff255e051b15eb14e4c0e1e2dd5e979d7bec36e868bc891560e60ea3d2`,
  identical to `slot-b-test/out/bootconfig`) contains 5 keys and **no**
  `boot_devices`. The live `vendor_boot_a.img` SHA-256 is
  `e9686353a8f88ebdc9f22f76af2301f8d2cdfcf515b6359c55d1e53db4689796`.
- **`images/nvme-boot/env-nvme.txt`** (`05a9d559838bfc2249d40d051426fd6c70ac4a440ec8196bc5ab6343d526bf39`)
  and `env.fex` (`75d75b1d97ef25cece977e0458154a6a454fb847a89af05346ec761df707e20c`,
  CRC32 `0xf57c7047`, 31 entries) have **no** `boot_devices`. **Nothing was
  added** to either env file.
- **`BoardConfig.mk.patch`** adds exactly:
  `BOARD_BOOTCONFIG += androidboot.boot_devices=soc@3000000/4800000.pcie`.
  The cloned `research/src/aw-saturn/a527-radxa-a5e/BoardConfig.mk` has no
  `boot_devices` line and its lines 7–10 match the patch context. The value
  matches the live platform path from `research/05-android-init-storage.md`
  (`/sys/devices/platform/soc@3000000/4800000.pcie/...`); the DT node
  `pcie@4800000` under `soc@3000000` yields `4800000.pcie` on both DTBs.

**Why not add it to env:** first-stage init's `GetBootDevices()`
(`research/src/aosp-system-core/fs_mgr/fs_mgr_fstab.cpp:874-918`) reads
bootconfig first, then cmdline/DT (`/firmware/android/boot_devices`, split on
commas), then `/proc/cmdline` singular, then an fstab fallback that skips
`/dev/block/by-name/...`. Only listed platform devices get global
`/dev/block/by-name/*` links. U-Boot's
`android_image_cmdline_to_vendorbootconfig()` (`board/sunxi/sunxi_bootargs.c:504-589`)
copies every `androidboot.*` token from `bootargs` into the vendor_boot
bootconfig via `addBootConfigParameters()` with no duplicate check. Adding the
key to `env.cfg`/`setargs_*` alongside the BoardConfig key would produce a
redefined bootconfig key, which Linux rejects. So:

- Full Option A Android build: `BOARD_BOOTCONFIG` is the single bootconfig
  source; the env files stay clean. Any packed DTB should carry the same NVMe
  value (bootconfig wins if both exist).
- Slot-B microSD-bootstrap test (stock bootconfig, no key): the patched **DTB**
  is the single runtime source. The rebuilt dual-DTB `vendor_boot_b` images
  leave the stock bootconfig unchanged (0 keys in bootconfig, 1 DT property).

### 4. Rebuilt slot-B vendor_boot images (dual DTB)

Built with `slot-b-test/mkbootimg.py` using the same cmdline, ramdisk,
bootconfig and AVB salt as `slot-b-test/build_slot_b.sh`; only the DTB is
replaced by the dual-bootdev patched DTB. AVB footer is `NONE` (still
untrusted, slot-B unlock still required).

| Image | SHA-256 | DTB |
| --- | --- | --- |
| `vendor_boot_b-legacy-phy-bootdev-dual.img` | `72f06b762bb2a1439e9cf7162bd7464e7c451b4293e4dd1d1f09c4abf2445787` | `a370f4d9...` (dtb_size 139510) |
| `vendor_boot_b-dw-host-bootdev-dual.img` | `0829f2fea4f9000a70313cee8924b85af6cd84dcd868028b0a283e18e013455f` | `85f25e0d...` (dtb_size 139864) |

Verified via `unpack_bootimg.py`: header v4, bootconfig is the 5 stock keys
with no `boot_devices`, extracted `dtb` is byte-identical to the patched dual
DTB, `fdtget` returns the dual value. `avbtool verify_image` passes footer +
SHA-256 hash for both (copy to `/tmp/vendor_boot.img` first because avbtool's
descriptor looks for `vendor_boot.img`; 22,054,912 bytes verified). Image size
33,554,432 bytes each. Pair with the existing `boot_b-legacy-phy.img` /
`boot_b-dw-host.img` from `slot-b-test/`.

Full hashes: `patches/android/option-a-v2/boot-devices-fix/hashes.txt`.
README: `patches/android/option-a-v2/boot-devices-fix/README.md`.

---

## P4 — NVMe env integrated into SPI candidate

### 1. Preserved original

`images/spinor-candidate/` was not modified. Original candidate image:
`aacc26048adfdedbf25a8762d1750aa5a906e8642b19e4f865f1b283bc236873`
(16,777,216 bytes, env CRC `0x190691d1`).

### 2. New candidate directory

`images/spinor-candidate-env-nvme/` (built by
`scripts/integrate_spinor_env.py`, regular files only). Contents:
`boot0.bin`, `boot0-padded.bin`, `gpt.bin`, `toc1.bin`, `env.bin`,
`u-boot-raw.bin`, `u-boot-item.bin`, `u-boot-diagnostic.bin`,
`cubie-a5e-spinor-candidate.img`, `manifest.json`, `README.md`,
`validation.txt`, `validation.json`, `hashes.txt`.

Integration:

- **Env:** `images/nvme-boot/env.fex` (131,072 bytes, SHA-256
  `75d75b1d97ef25cece977e0458154a6a454fb847a89af05346ec761df707e20c`,
  stored CRC32 `0xf57c7047` = calculated over bytes `[4:131072]`, 31 entries)
  written verbatim at `0x120000..0x140000`. It is `0xff`-padded after the
  terminating double NUL; U-Boot `himport_r()` (`lib/hashtable.c:776-934`)
  stops at the empty string after the last entry, and the CRC covers the full
  128 KiB, so the padding is valid. `env.bin` in the new dir is byte-identical
  to `env.fex`.
- **TOC1 header fix (pre-existing packaging bug):** the preserved candidate's
  0x40-byte TOC1 header had end magic `0x3b454949` (the per-item end magic)
  where the reference image and `validate_spi_image.py` expect `0x3b45494d`.
  `scripts/build_spinor_candidate.py` used `TOC_ITEM_END` for both; the
  original candidate fails the validator on that one check. In the new
  candidate the header end magic at `0x1003c` is corrected to `0x3b45494d` and
  the header `add_sum` at `0x10014` is recomputed from `0xdaa81b40` to
  `0xdaa81b44`. TOC1 item table/payloads, valid_len (955,392), boot0, GPT,
  BL31/SCP/DTB and U-Boot payload are unchanged. `scripts/build_spinor_candidate.py`
  was corrected (`TOC1_HEADER_END = 0x3B45494D`) so future builds do not repeat
  the bug. Changed bytes vs original: only the 128 KiB env region and those
  two TOC1 header words (131,004 byte positions differ because some env bytes
  coincide; no unexpected offsets).
- **Manifest:** updated `layout.env` (offset 0x120000, length 131072, CRC
  `0xf57c7047`, entries 31), `env_source`, `layout.toc1.add_sum`/`end_magic`,
  `based_on`, `changes_vs_base`, `image` (size/sha256), notes, and per-artifact
  SHA-256.

### 3. New image

| Field | Value |
| --- | --- |
| Path | `images/spinor-candidate-env-nvme/cubie-a5e-spinor-candidate.img` |
| Size | 16,777,216 bytes (16 MiB) |
| SHA-256 | `a1017e5a1dd653bb0b0ff51b764f9e6bb5998e4622b446c723e41c34b22ab435` |
| Env CRC32 | `0xf57c7047` (stored = calculated, 31 entries) |
| boot0 | 61,440 bytes (limit 63,488), checksum `0x6128f4af` |
| TOC1 | 955,392 bytes (limit 966,656, headroom 11,264), end magic `0x3b45494d`, add_sum `0xdaa81b44` |
| GPT | offset 0xfc000, length 16,384; header CRC `0xb95805cc`, entries CRC `0xa788cc2e`; partitions boot-resource 0x20..0x11f, env 0x120..0x21f |

### 4. Validation (`scripts/validate_spi_image.py`)

Run in WSL: `python3 scripts/validate_spi_image.py images/spinor-candidate-env-nvme/cubie-a5e-spinor-candidate.img --json .../validation.json --report .../validation.txt`
→ **exit 0, all checks PASS**, one expected warning (`backup GPT present:
absent (Allwinner SPI-NOR convention)`). Key lines:

- `[PASS] file size == 16.000 MiB: 16777216 bytes`
- `[PASS] boot0 length <= 63,488: 61440 (limit 63488)`, checksum PASS
- `[PASS] TOC1 end magic: 0x3b45494d expected 0x3b45494d`
- `[PASS] TOC1 valid_len <= 966,656: 0xe9400 (limit 0xec000)`
- `[PASS] TOC1 add_sum: stored=0xdaa81b44 calculated=0xdaa81b44`
- all 4 items (`u-boot, monitor, scp, dtb`) PASS magic/alignment/range/overlap
- GPT MBR/GPT/header CRC/entry CRC/partition ranges/overlap all PASS
- `[PASS] env CRC32: stored=0xf57c7047 calculated=0xf57c7047`, entries=31,
  sample includes `nor_root=/dev/nvme0n1`
- `[PASS] structural overlap: none`; free ranges: `0xf000..0x10000` (4 KiB),
  `0xf9400..0xfc000` (11 KiB), `0xfc680..0x100000` (14.375 KiB),
  `0x140000..0x1000000` (14.75 MiB)

### 5. Hashes of all new SPI artifacts

From `images/spinor-candidate-env-nvme/hashes.txt`:

| File | SHA-256 |
| --- | --- |
| `cubie-a5e-spinor-candidate.img` | `a1017e5a1dd653bb0b0ff51b764f9e6bb5998e4622b446c723e41c34b22ab435` |
| `env.bin` | `75d75b1d97ef25cece977e0458154a6a454fb847a89af05346ec761df707e20c` |
| `toc1.bin` | `51ac131c58d9ab01bfa99d69d38b6d3562fd9852e51733f12a8c52473a318176` |
| `boot0.bin` | `9b4c61941e698683fff07bfe2c1e94fee2596023b942674b26dfa2269e1a4963` |
| `boot0-padded.bin` | `1db861bde8753df3d1f9d9125b12059dfe341a805b4eab3067bf26c0585a3730` |
| `gpt.bin` | `9e356e4c004c27c15d921230bdb57ce55734f89ac5682e0a60b894528823088a` |
| `u-boot-raw.bin` | `79efe2a17be896fcce4909fdafb609aa8a94837d75caed9fbf1ee034d81ada9b` |
| `u-boot-item.bin` | `36a4bff72e19c90bf409718a65fae235782301f9aa33cab8fb3c14009cd25ccb` |
| `u-boot-diagnostic.bin` | `34d0dd060ae3f6962b37ee0b1982624277fa71ab8506fe5c89f0ba5039954424` |
| `manifest.json` | `b75e7a5a8fb4eb7b690db300feba0e83b24f6ece264a31222fa9305c4c7c75b3` |
| `README.md` | `db381b3882c6cd012e094d3a2c796cce4d38fb94d7b8bd6640239f211f9c5a5a` |
| `validation.json` | `8f9c31c4c58392b7eeae0f3c08bf6be2c5630dda177c2a59400cc9c6154427bc` |
| `validation.txt` | `d34df619f967be034ad535f7bca7344c5b0041c4a6e3a3ee6ab6672db9b2dc6e` |
| preserved `../spinor-candidate/...img` | `aacc26048adfdedbf25a8762d1750aa5a906e8642b19e4f865f1b283bc236873` |

---

## Status / next gates

- P3 and P4 are complete offline. Nothing was flashed, unlocked or booted.
- SPI remains a packaging prototype with an NVMe U-Boot env; per the parent
  review, do not flash SPI until the microSD-bootstrap NVMe boot works, the
  packaged environment is verified on hardware, and recovery is tested.
- For the slot-B test, use `boot_b-{legacy-phy,dw-host}.img` plus the new
  `vendor_boot_b-*-bootdev-dual.img`; for the final build keep
  `BOARD_BOOTCONFIG` `boot_devices` as the single bootconfig source and leave
  env clean.
