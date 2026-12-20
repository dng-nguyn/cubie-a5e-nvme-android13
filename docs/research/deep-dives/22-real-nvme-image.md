# 22 — Real Android 13 NVMe GPT image from live microSD partitions

Date: 2026-12-19 (offline/read-only w.r.t. hardware; no SSD, SPI, microSD or
board state was written, unlocked, reflashed or rebooted)

Scope: pull the live Android 13 microSD partitions read-only via ADB, build
the real 128 GB-class PM991a NVMe GPT raw image with
`scripts/mk_android_nvme_img.py`, validate it, and document the result.

---

## 1. Result

| Item | Value |
| --- | --- |
| Raw image (D:) | `D:\Cubie-A5E-NVMe\images\android13-nvme-128g.raw` |
| Workspace symlink | `images\android13-nvme-128g.raw` → D: path (file symbolic link) |
| Logical size | **128,000,000,000 bytes** (119.209 GiB = 250,000,000 × 512 B; `128g` PM991a planning profile) |
| Full-file SHA-256 | **`a973c921b9bc6cb9a451b88f60afb64107fe7f55f4624020df4670235f7b1d65`** (over the full 128,000,000,000 bytes including sparse-hole zeros; 162.7 s) |
| On-disk allocation | **3,869,638,656 bytes = 3.604 GiB** in 10 allocated NTFS ranges (sparse flag set; holes are zero reads) |
| GPT validation | `validate_android_gpt.py` → **OK, 0 warnings** (28/28 partitions, names/order/sizes match `sys_partition.fex`, primary+backup GPT/CRC OK, 512e, userdata last & ends at last usable LBA) |
| Region re-verify | `verify_nvme_image.py` → **ALL_OK=True** (all 28 partitions hashed in-image; 8 payloads equal pulled sources, 20 others all-zero; relocated AVB footers/hash descriptors and vbmeta headers re-checked) |
| Build | `mk_android_nvme_img.py` → PASS, 28 partitions, 8 payloads, `--verify-readback` re-read every payload OK; 7 expected warnings (missing slot-B sources) |
| Super AVB/hashtree check | `verify_avb_chain.py` on our verified `super.img` → **OVERALL_OK=True** (all 5 hashtree roots/tree bytes/FEC footers/bounds OK; 4 slot-A boot-chain footers OK; chain keys consistent) |

Supporting files (small, in workspace `images/`):

- `android13-nvme-128g.manifest.json` — build manifest (28 partition rows,
  source/device hashes, readback hashes, AVB results, disk/GPT geometry)
- `android13-nvme-128g.build.txt` / `.build.log` — generator report/log
- `android13-nvme-128g.validation.json` / `.validation.txt` — GPT validator
- `android13-nvme-128g.region-verify.json` / `.txt` / `.log` — independent
  in-image region/AVB verification
- `android13-nvme-128g.sha256` / `.fullhash.log` — full-file SHA-256 record
- `avb-verification-our-super.txt` — `verify_avb_chain.py` on our `super.img`

All large artifacts (pulled partition images and raw image) are on `D:`
(`D:\Cubie-A5E-NVMe\pulled-live\`, `D:\Cubie-A5E-NVMe\images\`); `C:` had only
~0.1–5 GB free and was not used for large files.

---

## 2. Live pulls (read-only, ADB USB)

Transport: `adb -s 60d7596d71054831d56` (USB, same board as
`192.168.1.209:5555`; same serial/fingerprint/vbmeta digest/IP). Tool:
`scripts/pull_live_partitions.py` — raw `adb exec-out su 0 dd` stdout pipe
(never PowerShell `>` redirection, which corrupted a test pull), streaming
SHA-256 compared with on-device `su 0 sha256sum /dev/block/by-name/<name>` and
size compared with `blockdev --getsize64`. Manifest:
`D:\Cubie-A5E-NVMe\pulled-live\pull-manifest.json`; logs `pull.log`,
`super-repair.log`.

All 15 pulled partitions matched the device SHA-256 (device = local):

| Partition | Bytes | SHA-256 | Used in image? |
| --- | ---: | --- | --- |
| `boot_a` | 67,108,864 | `002b3413365478cef2d7f5aaa8aea7908ac68534b94b24cacb59b3d416c16635` | yes, exact copy |
| `vendor_boot_a` | 33,554,432 | `e9686353a8f88ebdc9f22f76af2301f8d2cdfcf515b6359c55d1e53db4689796` | yes, exact copy |
| `init_boot_a` | 8,388,608 | `c17135b812d68765fcbd809f33d293ad2d1d1a409fee56338b9626a89e6ba811` | yes, exact copy |
| `dtbo_a` | 2,097,152 | `6d4ab22f96f2a12eabc0650a781847601b1193082098b263d1d16cd906e78721` | yes, exact copy |
| `vbmeta_a` | 131,072 | `75427b37d44be1b6d299dde2b23902220638a1c9714caedc629e6d77876b37bb` | yes, exact copy |
| `vbmeta_system_a` | 65,536 | `f9201cae4296c7ffd9521efc9c21aa92e9d872978115c7577b11611164281d7f` | yes, exact copy |
| `vbmeta_vendor_a` | 65,536 | `b98201b85fe1faea0defcf928ee9a449b020256891b363dbaab509496cb9c81c` | yes, exact copy |
| `super` | 3,758,096,384 | `885c2e7b3e60b6d709f7751380b501dfbd27a3184641bdb8c1fd499b9d8aba9d` | yes, exact copy (raw block dump, not Android-sparse) |
| `misc` | 16,777,216 | `cb5236b69e3698b3094fe603d0a4dda80cc9d4177372e163bfd37215e48c114a` | no (analysis only; image zero) |
| `metadata` | 16,777,216 | `b2c300c71c5199cd61c4e0f09289d00b10c4aa4b966775cdcc503debd9635582` | no (live key material; image fresh zero) |
| `frp` | 524,288 | `a6359568679b599351bc4946e11c9753d2c4c1e3963ca58b8146bb9a342633c4` | no (analysis only; image zero) |
| `bootloader_a` | 33,554,432 | `4dd864a65b579110a0dfa71374843ed21660cb3caa0ebf85a161c6bdd771f1d6` | no (analysis only; image zero) |
| `env_a` | 262,144 | `8eb6ef2d59e5f986504158389927ac3e4a34c18af90756712d934d119954f713` | no (live SD env; image zero) |
| `media_data` | 16,777,216 | `c8bd7ca42e0b374b27ade5df106730ed1e9df25fa747219c13242ad7a456abb2` | no (analysis only; image zero) |
| `empty` | 15,728,640 | `d3bd4df80a47bd2b004e189152ace94f487a246bbe6e07adc5219b11f1bbfc66` | no (analysis only; image zero) |

Notes:

- Live block enumeration has **no `Reserve0`** partition and **no
  `/dev/nvme*`** device (kernel 5.15 microSD image); the fex adds `Reserve0`
  between `media_data` and `userdata`. Live sizes match the fex for all 28
  partitions.
- **`super` pull integrity:** a single 3.5 GiB `adb exec-out dd` stream had 5
  corrupted 4 MiB blocks (blocks 9, 273, 673, 737, 740 at 0x2400000,
  0x44400000, 0xa8400000, 0xb8400000, 0xb9000000; 6–16 byte runs near page
  end), giving stream hash `dcd5a125…3dc58` vs device `885c2e7b…aba9d`.
  `scripts/repair_super_pull.py` re-pulled those 5 blocks from the device,
  verified each against the on-device per-block SHA-256, patched them, and the
  full file then matched the device SHA-256 exactly (`885c2e7b…aba9d`,
  `super-repair.log`).
- The same issue explains P2's earlier super corruption: P2's first
  `research/artifacts/p2-live/super.img` hashed `7165e572…f3f7` with failing
  hashtree roots (`product`, `vendor_dlkm`, `system`); P2 re-pulled it at
  11:38 (now `885c2e7b…aba9d`, equal to device) and refreshed
  `avb-verification.txt` to `OVERALL_OK=True`. The earlier failures were pull
  corruption, not partition damage.
- Live `metadata` is non-zero (92,155 non-zero bytes: FBE/metadata-encryption
  key material) and is deliberately **not** reused. Live `misc` carries the
  on-SD A/B state (slot A prio 15/tries 1/successful 1; slot B prio 15/tries
  7/successful 0); the image uses fresh zeroed `misc` instead. Live
  `bootloader_a`/`env_a`/`media_data`/`empty` also have SD content; none of it
  is copied into the NVMe image.
- Apparent live slot-B remnants (`boot_b`/`vendor_boot_b`/`init_boot_b` per
  `research/19-nvme-image-completeness.md`) were **not** pulled or copied; the
  image leaves all slot-B partitions zero.

---

## 3. Image build

Command (from `C:\Users\Admin\Desktop\Cubie-A5E-NVMe`, `TEMP`/`TMP` pointed at
`D:\Cubie-A5E-NVMe\tmp`):

```
python scripts\mk_android_nvme_img.py ^
  --fex research\src\aw-saturn\a527-radxa-a5e\system\sys_partition.fex ^
  --input-dir D:\Cubie-A5E-NVMe\pulled-live ^
  --reference-ssd pm991a --capacity-profile 128g --allow-missing ^
  --verify-readback ^
  --output D:\Cubie-A5E-NVMe\images\android13-nvme-128g.raw ^
  --manifest images\android13-nvme-128g.manifest.json ^
  --report images\android13-nvme-128g.build.txt
```

Result: `[PASS] output written ... (119.209 GiB sparse)`,
`[PASS] post-write verification: 28 partitions, 8 payloads`; manifest
`ok=true`, `errors=[]`, 7 warnings — all expected missing sources:
`boot_b`, `vendor_boot_b`, `init_boot_b`, `vbmeta_b`, `vbmeta_system_b`,
`vbmeta_vendor_b`, `dtbo_b` (slot B is empty/zero in the image by design).
Slot A is complete.

Sparse-output tooling fix: `image_common.create_sparse_file()` marked the file
sparse and then called `f.truncate(128 GB)`. On this Windows/NTFS host that
`SetEndOfFile` allocated the whole range (the first build attempt filled D:
and failed with `ENOSPC`; artifact discarded). `create_sparse_file()` now
extends sparse NTFS files by seeking to `size-1` and writing one byte, which
keeps the hole unallocated (test: 4 GiB/create → 64 KiB allocated; final
image: 128,000,000,000 B logical → 3,869,638,656 B = 3.604 GiB allocated).
No other generator logic was changed.

### 3.1 GPT layout written

- Disk: 128,000,000,000 B = 250,000,000 × 512 B sectors (`512e`, LBA format
  0 expected for PM991a), PM991a `128g` profile (conservative planning value;
  live namespace size/LBA could not be read because the SD kernel has no NVMe
  enumeration yet).
- Disk GUID `814e4b51-064e-55ab-bb7c-fa2f8badd056`; front gap 4 MiB;
  1 MiB alignment; first usable LBA `0x22`; last usable LBA `0xee6b25e`;
  primary header CRC `0x939c49f1`, entries CRC `0x3b021a5c`; backup GPT at
  the end of the 128 GB disk.
- 28 partitions in fex order/sizes; `userdata` (fex `UDISK`) last at
  `0x101000000..0x1dcd64be00` = **123,688,238,592 B (115.194 GiB)**.

| # | Name | Size | Start | End | Content in image |
| ---: | --- | --- | --- | --- | --- |
| 0 | `bootloader_a` | 32 MiB | 0x400000 | 0x2400000 | zero |
| 1 | `bootloader_b` | 32 MiB | 0x2400000 | 0x4400000 | zero |
| 2 | `env_a` | 256 KiB | 0x4400000 | 0x4440000 | zero |
| 3 | `env_b` | 256 KiB | 0x4500000 | 0x4540000 | zero |
| 4 | `boot_a` | 64 MiB | 0x4600000 | 0x8600000 | live `boot_a` (exact) |
| 5 | `boot_b` | 64 MiB | 0x8600000 | 0xc600000 | zero |
| 6 | `vendor_boot_a` | 32 MiB | 0xc600000 | 0xe600000 | live `vendor_boot_a` (exact) |
| 7 | `vendor_boot_b` | 32 MiB | 0xe600000 | 0x10600000 | zero |
| 8 | `init_boot_a` | 8 MiB | 0x10600000 | 0x10e00000 | live `init_boot_a` (exact) |
| 9 | `init_boot_b` | 8 MiB | 0x10e00000 | 0x11600000 | zero |
| 10 | `super` | 3.5 GiB | 0x11600000 | 0xf1600000 | live `super` (exact) |
| 11 | `misc` | 16 MiB | 0xf1600000 | 0xf2600000 | zero (fresh) |
| 12 | `vbmeta_a` | 128 KiB | 0xf2600000 | 0xf2620000 | live `vbmeta_a` (exact) |
| 13 | `vbmeta_b` | 128 KiB | 0xf2700000 | 0xf2720000 | zero |
| 14 | `vbmeta_system_a` | 64 KiB | 0xf2800000 | 0xf2810000 | live `vbmeta_system_a` (exact) |
| 15 | `vbmeta_system_b` | 64 KiB | 0xf2900000 | 0xf2910000 | zero |
| 16 | `vbmeta_vendor_a` | 64 KiB | 0xf2a00000 | 0xf2a10000 | live `vbmeta_vendor_a` (exact) |
| 17 | `vbmeta_vendor_b` | 64 KiB | 0xf2b00000 | 0xf2b10000 | zero |
| 18 | `frp` | 512 KiB | 0xf2c00000 | 0xf2c80000 | zero (fresh) |
| 19 | `empty` | 15 MiB | 0xf2d00000 | 0xf3c00000 | zero |
| 20 | `metadata` | 16 MiB | 0xf3c00000 | 0xf4c00000 | zero (fresh; live keys not copied) |
| 21 | `treadahead` | 96 MiB | 0xf4c00000 | 0xfac00000 | zero |
| 22 | `private` | 16 MiB | 0xfac00000 | 0xfbc00000 | zero |
| 23 | `dtbo_a` | 2 MiB | 0xfbc00000 | 0xfbe00000 | live `dtbo_a` (exact) |
| 24 | `dtbo_b` | 2 MiB | 0xfbe00000 | 0xfc000000 | zero |
| 25 | `media_data` | 16 MiB | 0xfc000000 | 0xfd000000 | zero |
| 26 | `Reserve0` | 64 MiB | 0xfd000000 | 0x101000000 | zero (fex-only; absent on live SD) |
| 27 | `userdata` | 115.194 GiB | 0x101000000 | 0x1dcd64be00 | zero (fresh; formattable) |

All non-copy partitions are zero-filled by generator design
(`is_copy_partition` = `boot`, `init_boot`, `vendor_boot`, `dtbo`,
`vbmeta*`; plus exact `super`). Non-payload allocated ranges in the raw file
are only the primary/backup GPT sectors.

---

## 4. Validation and verification

### 4.1 GPT validator

`scripts/validate_android_gpt.py` on `D:\Cubie-A5E-NVMe\images\android13-nvme-128g.raw`
with `--fex .../sys_partition.fex --min-userdata 1G`:

- `OK (0 warning(s))`, JSON `ok=true`, `errors=[]`, `warnings=[]`.
- PASS: GPT signature/revision/size/CRCs, `my_lba==1`, `alternate_lba` =
  last sector, backup GPT present + entries CRC, protective MBR 0xEE,
  every partition 1 MiB aligned / non-empty / inside usable range / within
  disk, names unique, no overlap, no literal `UDISK`, `userdata` last and
  ends at last usable LBA and ≥ 1 GiB, 28/28 names/order/sizes match fex.
- Free space: 23,585 sectors = 11.516 MiB in 11 alignment gaps.

(`parse_gpt_file` emits one benign warning `backup: first_usable_lba 34
overlaps the primary entry array` — an artifact of applying the primary
entry-array check to the backup header; the standalone validator reports 0
warnings.)

### 4.2 Independent region + AVB re-verification

`scripts/verify_nvme_image.py --image D:\...\android13-nvme-128g.raw
--input-dir D:\Cubie-A5E-NVMe\pulled-live`:

- Re-hashed every GPT partition region directly in the raw image: all 8
  payload partitions equal the pulled source SHA-256 (which equals device
  SHA-256), sizes equal; all 20 other partitions hash to the SHA-256 of the
  expected all-zero buffer (including `userdata` 123,688,238,592 B and all
  slot-B partitions).
- Relocated AVB footers/hash descriptors for `boot_a`, `vendor_boot_a`,
  `init_boot_a`, `dtbo_a` verified from image offsets (footer + vbmeta hash
  descriptor `ok`); `vbmeta_a`, `vbmeta_system_a`, `vbmeta_vendor_a` start
  with valid `AVB0` headers.
- Result: **`ALL_OK=True`** (see `images/android13-nvme-128g.region-verify.txt`
  / `.json`; the run read every partition region ≈125.7 GB in 275.5 s).
  The first pass read only 256 bytes for each vbmeta header and reported a
  buffer-length error; `finalize_region_verify.py` recomputed those three
  header checks from the raw image with a 64 KiB read (all `magic=AVB0`,
  `errors=none`: `vbmeta_a` alg 1 rollback 0 flags 0; `vbmeta_system_a` /
  `vbmeta_vendor_a` alg 1 rollback 1,691,193,600 flags 0).

### 4.3 AVB chain / signer / hashtrees

`verify_avb_chain.py --super D:\Cubie-A5E-NVMe\pulled-live\super.img`
(output `images/avb-verification-our-super.txt`): `OVERALL_OK=True`.

- Vendor key SHA-1: `4728165bce7c07e3e2df5f4d787a0bfedc5ac133` for `vbmeta_a`,
  `vbmeta_system_a`, `vbmeta_vendor_a`, and both chain descriptors.
- `vbmeta_a` (`SHA256_RSA2048`, flags 0, rollback 0, loc 0): 2 chain
  descriptors (`vbmeta_system` loc 1, `vbmeta_vendor` loc 2), 15 prop, 4 hash
  (`boot` image 42,397,696 B; `dtbo` 1,568 B; `init_boot` 2,351,104 B;
  `vendor_boot` 22,052,864 B), 3 hashtree (`product`, `system_dlkm`,
  `vendor_dlkm`). `vbmeta_system_a` rollback 1,691,193,600 → `system`
  hashtree; `vbmeta_vendor_a` rollback 1,691,193,600 → `vendor` hashtree.
- Slot-A boot-chain footers: `boot`, `init_boot`, `vendor_boot`, `dtbo`
  digest_ok=True, footer_size_ok=True.
- Super hashtrees: `product`, `system_dlkm`, `vendor_dlkm`, `system`,
  `vendor` all root_ok=True, tree_bytes_ok=True, avb0_footer_ok=True,
  bounds_ok=True.
- Live `ro.boot.vbmeta.digest` =
  `a1d3f91a207f8061b6fe175ad8562c6e032bcc76c1299a689a4a2181533b659c` equals
  SHA-256 of the concatenated `vbmeta_a` (5,760 B) + `vbmeta_system_a`
  (1,728 B) + `vbmeta_vendor_a` (1,728 B) = 9,216 B from the pulled files
  (recomputed; matches `research/18-boot-policy.md`). With the live
  `secure enable bit: 0`, shipped U-Boot takes the non-secure branch that
  reports this digest and does not enforce RSA/descriptor decisions; the
  stock chain is nevertheless complete and self-consistent.

### 4.4 Super logical partitions (from live `super`)

LP metadata (geometry `0x616c4467`, 3 slots, 64 KiB/slot, 4096 block size,
tables SHA-256 ok in all 3 slots; digest `aba7b506…`) has **only slot-A
logical partitions allocated**; all `*_b` logical partitions are size 0 with
no extents:

| Logical partition | Bytes | Start sector (512 B) | Extents |
| --- | ---: | ---: | ---: |
| `system_a` | 734,961,664 | 2048 | 1,435,472 |
| `vendor_a` | 137,695,232 | 1,437,696 | 268,936 |
| `product_a` | 165,638,144 | 1,708,032 | 323,512 |
| `vendor_dlkm_a` | 18,841,600 | 2,031,616 | 36,800 |
| `system_dlkm_a` | 348,160 | 2,068,480 | 680 |
| `system_b`, `vendor_b`, `product_b`, `vendor_dlkm_b`, `system_dlkm_b` | 0 | — | none |

Max extent end ≈ 1,059,409,920 B of the 3,584 MiB super; the rest of the
3.5 GiB partition is zero/unallocated. (Evidence:
`research/artifacts/p2-live/super-metadata.json`, `lp_table.py`.)

---

## 5. Fresh-state / environment consistency notes

- **Fresh `userdata` + fresh `metadata`** (both zero) — formattable on first
  boot; never mixed with live microSD keys/data.
- **Zeroed `misc`** is a valid fresh A/B state: with blank `BCAB` magic,
  U-Boot `ab_control_default()` in `common/android_ab.c` defaults slot suffix
  `a` with both slots prio 15 / tries 7 / successful 0, so slot A boots.
  (`patches/android/option-a-v2/nvme-image/misc-fresh-slot-a.img` is an
  alternative explicit slot-A misc but is not needed for this raw image.)
- **`boot_devices` gap (important):** the stock `vendor_boot_a` DTB carries
  the SD-only `/firmware/android/boot_devices`
  (`soc@3000000/4020000.sdmmc,soc@3000000/4022000.sdmmc,soc@3000000`) and
  the stock vendor bootconfig has no `boot_devices` key. First-stage init
  `GetBootDevices()` reads bootconfig → cmdline `androidboot.boot_devices`
  (U-Boot copies `androidboot.*` bootargs into vendor bootconfig) → DT. This
  image contains the stock partitions **unchanged**, so to boot Android from
  NVMe it needs either:
  1. U-Boot/env bootargs `androidboot.boot_devices=soc@3000000/4800000.pcie`
     — note `images/nvme-boot/env-nvme.txt` currently has **no**
     `boot_devices` key (SPI NOR candidate env must agree with
     `BoardConfig.mk.patch`), or
  2. a repacked `vendor_boot` with a patched NVMe/dual DTB (e.g.
     `patches/android/option-a-v2/boot-devices-fix/vendor_boot_b-*-bootdev-dual.img`,
     AVB footer NONE) — not used in this raw image.
  See `research/20-bootdevices-spi-integration.md` and
  `research/18-boot-policy.md`.
- **SPI NOR ownership:** `bootloader_a/b` and `env_a/b` are zero (Option A
  has boot0/U-Boot/env on SPI NOR); live `env_a` (SD bootargs, `slot_suffix=_a`,
  `root=/dev/mmcblk0p4`) is deliberately not copied.
- **Slot B zero:** no A/B fallback; all slot-B sources are absent (7 build
  warnings). Slot-B logical partitions also have zero extents in `super`.
- **No hardware writes:** pulls were read-only (`dd` from `/dev/block/by-name/*`,
  `sha256sum`, `blockdev --getsize64`, `dmesg`/sysfs reads); the SSD was not
  written, SPI was not flashed, microSD was not modified, no unlock and no
  reboot; `192.168.1.8` was untouched.

---

## 6. Limits / blockers

1. **Live NVMe namespace geometry unknown:** no `/dev/nvme*` exists in the
   current Android 13 microSD kernel; the actual PM991a namespace size / LBA
   format was not readable. Output uses the `128g` planning profile
   (128,000,000,000 B, 512-byte logical sectors). Before writing to a real
   SSD, read the namespace (`blockdev --getsize64`/`nvme id-ns`) and place
   the backup GPT at the true device end if size differs; writing this image
   to a physically larger SSD leaves an unused tail and a non-terminal backup
   GPT.
2. **Not yet boot-tested from NVMe:** the image is built/validated offline
   only. NVMe enumeration in Linux/Android, boot_devices, env/U-Boot
   integration and dm-verity/first-boot formatting remain to be tested on
   hardware (see §5 and `research/20-bootdevices-spi-integration.md`).
3. **Boot gap:** stock `vendor_boot_a` + stock env lack the PCIe
   `boot_devices` value described in §5; the raw image uses live stock
   partitions as instructed, so it must be paired with the env/BoardConfig fix
   (or a patched `vendor_boot`) to locate `by-name` links on NVMe.
4. **Slot B / A/B:** zeroed by design (factory layout); no fallback slot.
   Live slot-B remnants on microSD are invalid and intentionally excluded.
5. **Fresh state:** `metadata`, `userdata`, `misc`, `frp`, `treadahead`,
   `media_data`, `private`, `empty`, `Reserve0`, `bootloader_*`, `env_*` are
   zero-filled; first boot must format metadata/userdata (and other
   formattable partitions).
6. **SHA-256 cost:** hashing the 128 GB logical file reads sparse-hole zeros
   (~163 s on this host); the recorded SHA-256 is valid for the full logical
   file, not just the allocated payload extents.
7. `verify_avb_chain.py --json-out` still fails on a bytes value
   (`TypeError: Object of type bytes is not JSON serializable`); text output
   was used and JSON was not required. Not modified.
