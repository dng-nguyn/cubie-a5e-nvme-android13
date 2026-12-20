# 24 — Integrated NVMe 128 GB raw images (stock vendor ramdisk, AVB-complete)

Date: 2026-12-19. Status: **built, validated offline; not written to NVMe,
not flashed to SPI/microSD, not booted on hardware.** No board or network
target was touched. `STATUS-UPDATE.md` was not modified.

This report covers the stock-vendor-ramdisk integrated images built from
`patches/android/option-a-v2/nvme-image-integrated/`. A separate, later
diagnostic-ramdisk variant built by a concurrent session is documented
elsewhere (`patches/android/option-a-v2/nvme-image-diag/`,
`research/26-nvme-image-integrated.md`); see the naming note below.

## 1. Deliverables and file naming

| Variant | Raw image (D:, sparse NTFS) | Logical size | Allocated (NTFS) | Full-file SHA-256 |
| --- | --- | --- | --- | --- |
| `legacy-phy` | `D:\Cubie-A5E-NVMe\images\android13-nvme-128g-legacy-phy-stock-ramdisk.raw` | 128,000,000,000 B (119.209 GiB) | 3,886,415,872 B (3.620 GiB) | `5f6183106111bf40c9bd860d508942de7570f0000fb6867874a8727f58fd785e` |
| `dw-host` | `D:\Cubie-A5E-NVMe\images\android13-nvme-128g-dw-host-stock-ramdisk.raw` | 128,000,000,000 B (119.209 GiB) | 3,886,415,872 B (3.620 GiB) | `e726242ae98035a743eaf2d66ffe6860b65817160b6c7a7c9be14af66116a4ca` |

Workspace symlinks:

- `images/android13-nvme-128g-legacy-phy-stock-ramdisk.raw`
- `images/android13-nvme-128g-dw-host-stock-ramdisk.raw`

Per-variant records are kept in `images/android13-nvme-128g-<variant>-stock-ramdisk.*`
and copied to `patches/android/option-a-v2/nvme-image-integrated/records/`:
`.build.txt`, `.manifest.json`, `.validation.{json,txt}`,
`.region-verify.{json,txt}`, `.avb-chain.{json,txt}`, `.avbtool-verify.txt`,
`.sha256`, `.fullhash.log`. Machine-readable component/image manifest:
`patches/android/option-a-v2/nvme-image-integrated/integrated-manifest.json`.

Preserved original (untouched, for reference): `D:\Cubie-A5E-NVMe\images\android13-nvme-128g.raw`
(SHA-256 `a973c921b9bc6cb9a451b88f60afb64107fe7f55f4624020df4670235f7b1d65`),
workspace symlink `images/android13-nvme-128g.raw`.

### Naming / concurrency note

When built, the two new images were named
`android13-nvme-128g-{legacy-phy,dw-host}.raw`, and the validation records
above were written under the unsuffixed names. While this pass was finishing,
a concurrent session in the same workspace:

- moved both raw files, content unchanged, to the `-stock-ramdisk.raw` names
  used above (the originally recorded hashes were re-computed on the renamed
  files and match: `5f6183…785e` and `e72624…a4ca`; see §7);
- copied the unsuffixed records to `images/*-stock-ramdisk.*`;
- reused the unsuffixed `images/android13-nvme-128g-{legacy-phy,dw-host}.raw`
  names and the unsuffixed `images/` records for a diagnostic-ramdisk variant
  (components under `patches/android/option-a-v2/nvme-image-diag/`).

Consequently the unsuffixed `images/android13-nvme-128g-<variant>.*` records
now describe the diagnostic-ramdisk variant and are **not** the records for
the images documented here. Old path strings inside this set's `.txt`/`.json`
records (e.g. `D:\...\android13-nvme-128g-legacy-phy.raw`) refer to the
pre-rename names of these same files; image bytes, GPT, and hashes are
unchanged by the rename. This pass did not overwrite the concurrent session's
unsuffixed files.

## 2. `boot_devices`: single authoritative source

Decision (from `research/20-bootdevices-spi-integration.md` and the AVB/boot
constraints in `research/18-boot-policy.md`):

- The **only** runtime source of `boot_devices` in these images is the compiled
  NVMe-only DTB property `/firmware/android/boot_devices =
  "soc@3000000/4800000.pcie"` inside `vendor_boot_a`.
- The stock 177-byte vendor bootconfig (`7fbd7cff255e051b15eb14e4c0e1e2dd5e979d7bec36e868bc891560e60ea3d2`)
  is kept **byte-identical** to stock. It has five unique keys
  (`androidboot.load_modules_parallel`, `androidboot.dynamic_partitions`,
  `androidboot.dynamic_partitions_retrofit`, `androidboot.selinux`,
  `androidboot.dtbo_idx`) and **no** `boot_devices` key, so no duplicate or
  conflicting `androidboot` keys can break bootconfig parsing.
- No `boot_devices` key is added to `env_a`/`env_b` or `bootargs`.

Corrected DTBs (from `patches/android/option-a-v2/boot-devices-fix/`):

| Variant | DTB | Size | SHA-256 |
| --- | --- | --- | --- |
| `legacy-phy` | `sunxi-dtb-legacy-phy-bootdev-nvme.dtb` | 139,458 B | `45d48378eb47456f08563ca0047bb0e10e36b75e0e98e62e18cdd1c9820c24d3` |
| `dw-host` | `sunxi-dtb-dw-host-bootdev-nvme.dtb` | 139,812 B | `898fb27d728b9d7503a4d5c95e57239c3eab86813bba4c34da2147058e4ee11d` |

Repack and post-build evidence (unpacking the **raw `vendor_boot_a` region
read back from each image**):

| Check | `legacy-phy` | `dw-host` |
| --- | --- | --- |
| unpacked DTB == corrected DTB | True (`45d48378…24d3`) | True (`898fb27d…e11d`) |
| unpacked bootconfig == stock 177 B | True (`7fbd7cff…a3d2`) | True (`7fbd7cff…a3d2`) |
| unpacked vendor ramdisk == stock | True (`32de174e…f266`, 21,904,641 B) | True (`32de174e…f266`, 21,904,641 B) |
| raw `soc@3000000/4800000.pcie` occurrences | **1** (NUL-terminated DTB property) | **1** (NUL-terminated DTB property) |
| old `soc@3000000/4020000.sdmmc` string in DTB | absent | absent |
| `boot_devices` occurrences in bootconfig | 0 | 0 |
| `fdtget -t s dtb /firmware/android boot_devices` | `soc@3000000/4800000.pcie` | `soc@3000000/4800000.pcie` |

Stock vendor_boot raw payload reconstruction was also confirmed deterministic
(stock header + payload rebuilt byte-identical, SHA-256 `eadf5536…6688`).

## 3. Integrated component set

Directory: `patches/android/option-a-v2/nvme-image-integrated/`
(builder: `build_integrated_components.sh`; original `../nvme-image/` P2
files left untouched).

| Component | Size (B) | SHA-256 | Notes |
| --- | ---: | --- | --- |
| `boot_a-legacy-phy.img` | 67,108,864 | `a53034fb71fe185aeffd9d8f95947f0eb2b1d48c443cd4aa09542e4aa9231d51` | rebuilt legacy-PHY test bImage + stock boot ramdisk + AVB hash footer |
| `boot_a-dw-host.img` | 67,108,864 | `f8d7e2093fe6a95b2ee8398c4edcdbd1c9ff14e12bfecf3241baa8ad8721b9ef` | rebuilt DW-host test bImage + stock boot ramdisk + AVB hash footer |
| `vendor_boot_a-legacy-phy-nvme-dtb.img` | 33,554,432 | `dce3dc2ea3b76f42aa5150d80c169365843f543d0bcc40defdcbfca9fc8b260c` | header v4; corrected DTB + stock bootconfig + stock vendor ramdisk + hash footer; fingerprint prop `…yw01241502…` |
| `vendor_boot_a-dw-host-nvme-dtb.img` | 33,554,432 | `212c97953f756a589feaf98c03eec97e66d33d4bd3c8be1e3a705e74dfeb54d4` | same layout, dw-host DTB |
| `vbmeta_a-complete-unsigned-legacy-phy-nvme-dtb.img` | 131,072 | `3d7b66787c6503d6fb91f0dd5acb133cecef46fa85c20f461aeb1d36ed3d45fc` | complete unsigned `vbmeta_a`, Algorithm NONE, 4,928 B struct / 4,656 B descriptors |
| `vbmeta_a-complete-unsigned-dw-host-nvme-dtb.img` | 131,072 | `c12991af0a1a34036a5c9898b2baedba2a8eb6bd4020ba20237c2838c6e257ad` | same layout |
| `init_boot_a-stock.img` | 8,388,608 | `c17135b812d68765fcbd809f33d293ad2d1d1a409fee56338b9626a89e6ba811` | stock slot-A init_boot (hash footer) |
| `dtbo_a-stock.img` | 2,097,152 | `6d4ab22f96f2a12eabc0650a781847601b1193082098b263d1d16cd906e78721` | stock slot-A dtbo (hash footer) |
| `vbmeta_system_a.img` | 65,536 | `f9201cae4296c7ffd9521efc9c21aa92e9d872978115c7577b11611164281d7f` | stock vendor RSA-signed vbmeta (SHA256_RSA2048) |
| `vbmeta_vendor_a.img` | 65,536 | `b98201b85fe1faea0defcf928ee9a449b020256891b363dbaab509496cb9c81c` | stock vendor RSA-signed vbmeta (SHA256_RSA2048) |
| `misc-fresh-slot-a.img` | 16,777,216 | `cf5fc9da9edf28eb6af07fcd334c6a1d1a346ae126f3854f9879ebfc732539df` | fresh zero except BCB (see §5) |

`super` is the unmodified `D:\Cubie-A5E-NVMe\pulled-live\super.img` (raw
`super` region SHA-256 `885c2e7b3e60b6d709f7751380b501dfbd27a3184641bdb8c1fd499b9d8aba9d`).

### `vbmeta_a` descriptor coverage (both variants)

Algorithm NONE (`flags=0`, `rollback_index=0`, `rollback_index_location=0`,
no embedded key — the vendor key is unavailable; see §9):

- **2 chain descriptors**:
  - `vbmeta_system` → rollback_index_location 1, key SHA-1 `4728165bce7c07e3e2df5f4d787a0bfedc5ac133`
  - `vbmeta_vendor` → rollback_index_location 2, key SHA-1 `4728165bce7c07e3e2df5f4d787a0bfedc5ac133`
- **15 property descriptors**.
- **4 hash descriptors** (image_size):
  - `boot`: 32,108,544 (legacy-phy) / 32,038,912 (dw-host)
  - `dtbo`: 1,568
  - `init_boot`: 2,351,104
  - `vendor_boot`: 22,054,912
- **3 hashtree descriptors**:
  - `product`: image 162,455,552, tree_off 162,455,552 / tree_size 1,286,144, fec_off 163,741,696 / fec_size 1,302,528
  - `system_dlkm`: image 262,144, tree 4,096, fec 8,192
  - `vendor_dlkm`: image 18,403,328, tree 151,552, fec 147,456

Child vbmeta partitions (stock, RSA-signed): each has `alg=SHA256_RSA2048`,
`rollback_index=1691193600`, `rollback_index_location=0`,
`key_sha1=4728165b…c133`, 3 properties + 1 hashtree:

- `vbmeta_system_a` → `system`: image 721,113,088, tree 5,685,248, fec 5,750,784
- `vbmeta_vendor_a` → `vendor`: image 135,032,832, tree 1,073,152, fec 1,081,344

The stock child vbmeta headers carry rollback_index_location 0; the parent
chain descriptor owns the slot location (1 / 2), matching stock `vbmeta_a`.

## 4. Image layout and build

Target profile: Samsung PM991a 128 GB, 512e (512-byte logical sectors;
4Kn not supported by Android here), capacity profile `128g` = 128,000,000,000 B
(250,000,000 sectors), 1 MiB alignment, 4 MiB front gap. Actual PM991a
namespace geometry/LBA format is still unconfirmed on hardware.

- GPT: 28 partitions from
  `research/src/aw-saturn/a527-radxa-a5e/system/sys_partition.fex`;
  disk GUID `814e4b51-064e-55ab-bb7c-fa2f8badd056`; primary header CRC32
  `0x939c49f1` (2,476,493,297), partition entries CRC32 `0x3b021a5c`
  (989,993,564); backup GPT at LBA 249,999,999 (present, CRC valid);
  protective MBR `55aa`, type 0xEE start LBA 1 / 249,999,999 sectors.
- Key offsets: `boot_a` 0x4600000 (64 MiB), `vendor_boot_a` 0xC600000
  (32 MiB), `init_boot_a` 0x10600000 (8 MiB), `super` 0x11600000
  (3,758,096,384 B), `misc` 0xF1600000 (16 MiB), `vbmeta_a` 0xF2600000
  (128 KiB), `vbmeta_system_a` 0xF2800000 (64 KiB), `vbmeta_vendor_a`
  0xF2A00000 (64 KiB), `dtbo_a` 0xFBC00000 (2 MiB), `userdata`
  0x101000000..0x1DCD64BE00 (123,688,238,592 B = 115.194 GiB).
- Both variants share identical GPT, `super`, misc, init_boot, dtbo, vbmeta
  system/vendor; they differ only in `boot_a`, `vendor_boot_a`, `vbmeta_a`.

Build tooling changes (minimal, backward compatible):

- `scripts/mk_android_nvme_img.py`: explicit `--image NAME=PATH` overrides now
  work for any GPT partition (needed for `misc=fresh-slot-a.img`); vbmeta
  header parse reads up to 64 KiB instead of 256 B and reports parse errors
  (the old 256-byte read falsely flagged `vbmeta total size … exceeds buffer`).
- `scripts/verify_nvme_image.py`: repeatable `--payload NAME=PATH` adds or
  overrides payload sources (needed to verify nonzero fresh slot-A `misc`;
  default behavior unchanged).
- `scripts/verify_avb_chain.py`: chain consistency now handles an unsigned
  Algorithm NONE parent (no parent key, compare chain key to child key) and
  treats the chain descriptor as owner of rollback slot 1/2.

Build command was `mk_android_nvme_img.py --fex …sys_partition.fex --input-dir
D:\Cubie-A5E-NVMe\pulled-live --reference-ssd pm991a --capacity-profile 128g
--front-gap 4M --allow-missing --verify-readback --force` with explicit
`--image` overrides for `boot_a`, `vendor_boot_a`, `vbmeta_a`, `misc`,
`init_boot_a`, `dtbo_a`, `vbmeta_system_a`, `vbmeta_vendor_a`, `super`
(see README for the full command). Both builds exited 0: 28 partitions,
9 payloads, post-write readback verified, `ok=True`, `errors=[]`, 7 expected
warnings (missing slot-B source images for `boot_b`, `vendor_boot_b`,
`init_boot_b`, `vbmeta_b`, `misc`-like slot-B copies are zero-filled; only
slot-A is populated). The pre-existing manifest quirk (`status: "empty"` on
rows even when populated) is unchanged from the original tool.

## 5. `misc` / `metadata` / `userdata` policy

- `misc`: fresh 16 MiB zero except a 32-byte bootloader control block at
  `0x800..0x81f` (13 nonzero bytes): `slot_suffix = "a\0\0\0"`, magic
  `BCAB` (`0x42414342`), version 1, nb_slot/recovery `0x02`, slot A metadata
  `0x9f` (priority 15, tries 1, successful 1), slot B metadata `0x7f`
  (priority 15, tries 7, successful 0), CRC32 LE `0x0296fd7c`. This selects
  slot A explicitly on first boot; slot B remains unproven.
- `metadata`: all zero (16 MiB) — Android first boot initializes it.
- `userdata`: all zero (115.194 GiB, sparse hole) — Android first boot
  formats/initializes it to the full partition size.
- All remaining non-payload partitions (`bootloader_a/b`, `env_a/b`,
  `boot_b`, `vendor_boot_b`, `init_boot_b`, `vbmeta_b`, `vbmeta_system_b`,
  `vbmeta_vendor_b`, `frp`, `empty`, `treadahead`, `private`, `dtbo_b`,
  `media_data`, `Reserve0`) are zero. `bootloader_*`/`env_*` are zero because
  SPI owns boot0/U-Boot/env in this Option-A layout.

## 6. Offline validation results

All checks below ran on host image files only. Raw paths in record files show
the pre-rename name; bytes are identical to the `-stock-ramdisk.raw` files.

### 6.1 `validate_android_gpt.py` (`--min-userdata 1G`)

| Check | `legacy-phy` | `dw-host` |
| --- | --- | --- |
| result | `OK (0 warning(s))` | `OK (0 warning(s))` |
| checks | 164 PASS, 0 FAIL | 164 PASS, 0 FAIL |
| errors / warnings | `[]` / `[]` | `[]` / `[]` |
| sector / geometry | 512 B / 512e | 512 B / 512e |
| primary + backup GPT | valid CRC, backup present | valid CRC, backup present |
| partitions | 28, aligned, inside usable range, non-overlapping | same |

All 164 checks include 512e detection, size multiple of 512, GPT header and
entry CRCs, backup GPT CRCs, protective MBR, per-partition alignment/bounds/
non-overlap, userdata ≥ 1 GiB, and duplicate-name checks.

### 6.2 `verify_nvme_image.py` (independent readback, with `--payload misc=…`)

| Check | `legacy-phy` | `dw-host` |
| --- | --- | --- |
| `all_ok` | True | True |
| elapsed | 241.5 s | 249.8 s |
| partitions | 28 | 28 |
| payloads matched (full-partition SHA-256 + readback) | 9: `boot_a`, `vendor_boot_a`, `init_boot_a`, `super`, `misc`, `vbmeta_a`, `vbmeta_system_a`, `vbmeta_vendor_a`, `dtbo_a` | same 9 |
| zero-class partitions matched | 19 (incl. `metadata`, `userdata`, all slot-B) | same 19 |
| mismatches | none | none |
| `gpt_errors` | `[]` | `[]` |
| `gpt_warnings` | `['backup: first_usable_lba 34 overlaps the primary entry array']` | same |
| relocated AVB footer/vbmeta/hash check | `boot_a`, `vendor_boot_a`, `init_boot_a`, `dtbo_a` all `footer_valid=True vbmeta_valid=True hash_check=ok` | same |

Relative to payload sources, the populated `misc` was verified against
`nvme-image-integrated/misc-fresh-slot-a.img`; `super` matched the raw
`super` region; all other partitions matched the staged component images
exactly. The single `gpt_warnings` entry is the same benign parser message
present on the original validated image (backup header's `first_usable_lba=34`
vs primary entry array occupying LBA 2..33); `validate_android_gpt.py` passes
all checks including backup GPT CRC, and `gpt_errors` is empty.

### 6.3 `verify_avb_chain.py` (`--metadata research\artifacts\p2-live\super-metadata.json`)

For both variants: **`OVERALL_OK=True`** (`ok: true` in the JSON).

- `vbmeta_a`: `alg=NONE flags=0 rollback=0 loc=0 key_sha1=None`,
  `descs={'chain': 2, 'prop': 15, 'hash': 4, 'hashtree': 3}`; chain
  descriptors `vbmeta_system` loc=1 and `vbmeta_vendor` loc=2, key SHA-1
  `4728165b…c133`; hash image sizes listed in §3.
- `vbmeta_system_a` / `vbmeta_vendor_a`: `alg=SHA256_RSA2048 flags=0
  rollback=1691193600 loc=0 key_sha1=4728165b…c133`, `prop: 3, hashtree: 1`.
- Slot-A boot-chain hash footers: `boot`, `init_boot`, `vendor_boot`, `dtbo`
  all `digest_ok=True footer_size_ok=True alg=sha256 key_sha1=None
  header_alg=NONE` (image sizes 32,108,544 / 2,351,104 / 22,054,912 / 1,568
  for legacy-phy; boot 32,038,912 for dw-host; dtbo/init_boot/vendor_boot
  identical sizes).
- Slot-A super hashtrees against the live super extents:
  `product`, `system_dlkm`, `vendor_dlkm`, `system`, `vendor` all
  `root_ok=True tree_bytes_ok=True avb0_footer_ok=True bounds_ok=True`
  (exact sizes/tree/FEC in §3).
- Chain descriptor consistency:
  `vbmeta_system: chain_key==child_key: True; rollback_loc==1: True`
  and `vbmeta_vendor: chain_key==child_key: True; rollback_loc==2: True`
  (unsigned Algorithm NONE parent has no embedded key by design; child
  rollback index 1691193600, child loc 0).
- Coverage matrix in the JSON (`missing_data` / `missing_chain`) compares the
  stock coverage with the previously generated slot-B `vbmeta_b` test image
  (which intentionally covers only the boot chain); it is not a gap in this
  slot-A image. Slot-A coverage: 2 chains + 4 hashes + 3 hashtrees in
  `vbmeta_a`, plus `system` in `vbmeta_system_a` and `vendor` in
  `vbmeta_vendor_a` — all 11 items covered.

### 6.4 `avbtool verify_image` (staged from GPT offsets + super extents)

`extract_avbtool_stage.py` extracted slot-A `boot`, `vendor_boot`,
`init_boot`, `dtbo`, `vbmeta`, `vbmeta_system`, `vbmeta_vendor` regions from
the raw image at GPT offsets and the five logical partitions from raw
`super.img` extents (`super-metadata.json`), then verified each variant
(`images/android13-nvme-128g-<variant>-stock-ramdisk.avbtool-verify.txt`):

- `boot.img`: footer + NONE vbmeta verified; hash verified (32,108,544 legacy
  / 32,038,912 dw-host).
- `vendor_boot.img`: verified (22,054,912).
- `init_boot.img`: verified (2,351,104).
- `dtbo.img`: verified (1,568).
- `vbmeta_system.img`: RSA2048 vbmeta verified; `system` sha256 hashtree
  verified (721,113,088).
- `vbmeta_vendor.img`: RSA2048 vbmeta verified; `vendor` sha256 hashtree
  verified (135,032,832).
- `vbmeta.img --follow_chain_partitions`: NONE vbmeta verified; chained
  `vbmeta_system` + `system` hashtree, `vbmeta_vendor` + `vendor` hashtree,
  `boot`, `dtbo`, `init_boot`, `vendor_boot`, `product`, `system_dlkm`,
  `vendor_dlkm` all "Successfully verified"; **exit 0 for all 7 commands on
  both variants**.

Expected informational lines under `--follow_chain_partitions`:
`vbmeta_system: Chained but ROLLBACK_SLOT (which is 1) and KEY (which has
sha1 4728165b…) not specified` (same for `vbmeta_vendor` loc 2) — follow
mode does not receive expected key/slot on the CLI; key SHA-1 and rollback
slot equality were verified by `verify_avb_chain.py` (§6.3).

## 7. Full-file SHA-256

Full logical reads of 128,000,000,000 bytes each:

| Variant | SHA-256 | Build-time hash | Re-hash of renamed `-stock-ramdisk.raw` |
| --- | --- | --- | --- |
| `legacy-phy` | `5f6183106111bf40c9bd860d508942de7570f0000fb6867874a8727f58fd785e` | 148.8 s, 860.2 MB/s | 116.3 s, 1100.3 MB/s — match |
| `dw-host` | `e726242ae98035a743eaf2d66ffe6860b65817160b6c7a7c9be14af66116a4ca` | 153.7 s, 832.6 MB/s | 121.7 s, 1052.1 MB/s — match |

Both files are NTFS sparse (`fsutil sparse queryflag` = "This file is set as
sparse"), logical size 128,000,000,000 B, allocated 3,886,415,872 B each
(computed via `GetCompressedFileSizeW`).

## 8. `swap_test_kernel.sh` — offline variant swap

`patches/android/option-a-v2/nvme-image-integrated/swap_test_kernel.sh`
swaps only the three variant-specific slot-A partitions in an ordinary raw
image file: `boot_a`, `vendor_boot_a`, and `vbmeta_a` (legacy-phy ↔ dw-host):

- Refuses block-device paths (`\\.\…`, `/dev/…`) and the preserved original
  `android13-nvme-128g.raw`; requires file size 128,000,000,000 B and the
  28-partition GPT with pinned offsets.
- Checks candidate component sizes and pinned SHA-256 values (unless
  `--allow-unpinned` for a rebuilt test kernel set).
- Confirms the candidate `vendor_boot_a` has exactly one
  `soc@3000000/4800000.pcie` occurrence.
- Verifies component `boot_a` / `vendor_boot_a` AVB hash footers; checks the
  candidate `vbmeta_a`'s hash descriptors (image_size, algorithm, salt,
  digest, flags) against candidate boot/vendor_boot and against the image's
  `init_boot_a` / `dtbo_a`; checks chain descriptors against the image's
  `vbmeta_system_a` / `vbmeta_vendor_a` (key SHA-1, rollback location 1/2,
  child RSA/rollback), and that `vbmeta_a` is a raw AVB0 image (no footer).
- Default is a **dry run**. `--apply` backs up the three old regions to
  `<image>.swap-backup-<timestamp>/` (`backup.json` + region `.img` files),
  writes the new regions, re-reads and re-verifies region SHA-256, GPT, and
  the AVB checks; on any failure restores the original regions.

How to use (run in WSL/bash; host files only):

```bash
# dry run: show planned changes, no writes
bash patches/android/option-a-v2/nvme-image-integrated/swap_test_kernel.sh \
  --image /mnt/d/Cubie-A5E-NVMe/images/android13-nvme-128g-legacy-phy-stock-ramdisk.raw \
  --variant dw-host

# apply (make a copy first if you want to keep the original variant)
bash patches/android/option-a-v2/nvme-image-integrated/swap_test_kernel.sh \
  --image /mnt/d/Cubie-A5E-NVMe/images/test-copy.raw \
  --variant dw-host --apply
```

Test results from this pass:

- Dry run on the legacy-phy deliverable targeting `dw-host`: `DRY_RUN_OK
  (no bytes written; pass --apply to swap)` — pinned hashes matched, one
  `boot_devices` occurrence, chain descriptors loc 1/2 key SHA-1
  `4728165bce7c07e3`, `vbmeta_a alg=NONE flags=0 rollback=0 descriptors=ok`;
  planned region changes `boot_a a53034fb…→f8d7e209…`,
  `vendor_boot_a dce3dc2e…→212c9795…`,
  `vbmeta_a 3d7b6678…→c12991af…`.
- `--apply` tested on a disposable sparse copy assembled from the
  `legacy-phy-stock-ramdisk` regions (not the deliverable itself): created
  backup, wrote the three regions, post-swap re-read verified
  `boot_a=f8d7e209…b9ef`, `vendor_boot_a=212c9795…54d4`,
  `vbmeta_a=c12991af…57ad`, GPT re-parsed clean, vbmeta hash and chain
  checks passed → `APPLIED_OK`; the disposable copy and backup were deleted.
- A negative test (candidate vbmeta not matching the image's `init_boot_a`,
  encountered when an earlier test copy was accidentally taken from the
  diagnostic-ramdisk image) was correctly rejected with
  `vbmeta_a init_boot descriptor field image_size != init_boot_a footer`.

Alternative rebuild method (also offline): rerun `mk_android_nvme_img.py`
with the other variant's `--image` overrides to produce a fresh raw image.

Future hardware/fastboot path (NOT executed; offline only, requires unlocked
or patched bootloader): `fastboot flash boot_a boot_a-<variant>.img`,
`fastboot flash vendor_boot_a vendor_boot_a-<variant>-nvme-dtb.img`,
`fastboot flash vbmeta_a vbmeta_a-complete-unsigned-<variant>-nvme-dtb.img`
(or use `fastboot --disable-verity --disable-verification` only as dictated
by the unlocked-boot policy). Do not write any of these to a board until the
P0 blockers in §9 are resolved and the user authorizes hardware access.

## 9. Expected warnings and remaining blockers

Expected / benign:

- `verify_nvme_image.py` prints the GPT parser warning
  `backup: first_usable_lba 34 overlaps the primary entry array` on exactly
  the same layout as the validated original image; `gpt_errors=[]`,
  `validate_android_gpt.py` passes all checks.
- `mk_android_nvme_img.py` reports 7 warnings for missing slot-B source
  images (`boot_b`, `vendor_boot_b`, `init_boot_b`, `vbmeta_b`, and the other
  slot-B copies) — by design; slot-B partitions are fresh zero.
- Manifest rows show `status: "empty"` even for populated partitions — a
  pre-existing `mk_android_nvme_img.py` manifest quirk (same in original).
- Stock child vbmeta headers have `rollback_index_location=0`; their rollback
  slot locations (1, 2) are defined by the parent chain descriptors.

Blockers / not yet proven:

1. **P0 kernel ↔ vendor module compatibility (full Android boot).** Stock
   vendor ramdisk modules require `module_layout` CRC `0x0222dd63`; both new
   test kernels have `0xc0bef431`, so vendor modules will not load in full
   Android. These images are therefore bring-up/test-kernel images; a matched
   module set or the diagnostic-ramdisk path (`../nvme-image-diag/` /
   `research/26-nvme-image-integrated.md`, built separately) is required for
   full Android bring-up.
2. **AVB trust root / locked U-Boot.** `vbmeta_a` is Algorithm NONE because
   the vendor private key is unavailable. A locked/secure U-Boot that
   enforces AVB would reject it; booting requires an unlocked or patched
   U-Boot, or re-signing the whole chain with own keys (which changes the
   trust root). `research/18-boot-policy.md` notes the live non-secure U-Boot
   (`secure enable bit: 0`) does not enforce AVB on the non-secure branch;
   that is not a substitute for a hardware boot test.
3. **Hardware boot test not performed.** None of these images has been
   written to the PM991a or booted; NVMe training/PHY fixes (`legacy-phy`
   PHY 0x0c94 write vs `dw-host` DesignWare host path) remain to be tested on
   the board.
4. **Actual PM991a geometry/LBA unknown.** GPT assumes 512e
   (512-byte logical sectors, 128,000,000,000 B capacity profile); a 4Kn
   namespace would require different handling. Confirm on target hardware
   before writing.
5. **Naming overlap with concurrent diagnostic-ramdisk work.** The unsuffixed
   `images/android13-nvme-128g-{legacy-phy,dw-host}.raw` files/records are
   owned by the other session's diagnostic-ramdisk variant; always use the
   `-stock-ramdisk.raw` names for the images in this report.

## 10. Artifact index

- Components, builder (`build_integrated_components.sh`), manifest builder
  (`build_integrated_manifest.py`), README, `integrated-manifest.json`,
  swap/stage tools: `patches/android/option-a-v2/nvme-image-integrated/`
- Validation/build records: `images/android13-nvme-128g-<variant>-stock-ramdisk.*`,
  copies in `patches/android/option-a-v2/nvme-image-integrated/records/`
- Raw images: `D:\Cubie-A5E-NVMe\images\android13-nvme-128g-<variant>-stock-ramdisk.raw`
  (workspace symlinks `images/android13-nvme-128g-<variant>-stock-ramdisk.raw`)
- Original preserved image: `D:\Cubie-A5E-NVMe\images\android13-nvme-128g.raw`
- Source DTB fix: `patches/android/option-a-v2/boot-devices-fix/`
- Stock/boot tools: `patches/android/option-a-v2/slot-b-test/`
- AVB tool: `research/src/aosp-avb/avbtool.py`
- Temporary staged verification dirs (D:): `D:\Cubie-A5E-NVMe\tmp\avbtool-stage-<variant>\`,
  `D:\Cubie-A5E-NVMe\tmp\avb-root-<variant>\`, `D:\Cubie-A5E-NVMe\tmp\verify-input-<variant>\`
