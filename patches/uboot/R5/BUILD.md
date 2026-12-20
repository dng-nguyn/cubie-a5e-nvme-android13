# R5 — R4 + kernel compression type NONE

R4 passed the SPI/NVMe/CE/AER/vbmeta stage but failed in `bootm` with:

```
Error: Bad gzipped data
gzip compressed: uncompress error -1
```

Root cause: `CONFIG_SUNXI_COMP_GZ=y` in the vendor config makes
`common/bootm.c:bootm_find_os()` treat every Android boot image kernel as
`IH_COMP_GZIP`. The arm64 kernel inside `boot_a` is a raw Image (starts
`4d 5a 40 fa`, not gzip). The stock microSD U-Boot boots the same image
without decompression.

R5 is identical to R4 except:

```
-# CONFIG_SUNXI_COMP_NONE is not set
-CONFIG_SUNXI_COMP_GZ=y
+CONFIG_SUNXI_COMP_NONE=y
+# CONFIG_SUNXI_COMP_GZ is not set
 # CONFIG_SUNXI_COMP_DETECT is not set
```

(`config.patch` in this directory).

## Result

- `u-boot.bin` `490db1141e1ebeb43bb837748c41bdffb2e22c739d38f0766374998bfeb2f037`, 522,783 B (<= 524,288)
- `u-boot.dtb` `0ecc752b22d53462e44a15eb40ad72e367758268a575602b1d6c15a5d0a3f43e` (identical to R4, embedded in u-boot.bin at 0x75c74)
- `pack/cubie-a5e-spinor-candidate.img` `a9811f1458a3cce42e392654ae86766a21e9148ed82f518e9b0b5ec0d245bd93`
- env byte-identical to `env-nvme-ll4-bd2.fex` (CRC32 `0xe2a032cd`)
- `validate_spi_image.py`: OK (1 expected warning: backup GPT absent)

## Rebuild

Same as `../r4/BUILD.md`, with this directory's `aw-prod.config`
(= R4 config with the compression choice changed) and `uboot-board.dts`.
Parent image for the packer: `../r4/pack/cubie-a5e-spinor-candidate.img`.
Build working tree was `/home/dinhcap/cubie/spi-r5.*` (see `build-dir.txt`),
script `../build_r5.sh`.
