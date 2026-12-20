// SPDX-License-Identifier: GPL-2.0+
/*
 * Allwinner sunxi_flash backend for U-Boot DM NVMe.
 *
 * Used on SPI-NOR-booted Android systems where boot0/BL31/OP-TEE/SCP/U-Boot
 * live in SPI NOR but the Android GPT partitions (boot, vbmeta, super,
 * metadata, userdata, ...) live on an NVMe namespace.
 *
 * Requires CONFIG_SUNXI_FLASH_NVME, CONFIG_SUNXI_SPINOR, CONFIG_PCI, CONFIG_DM_PCI, CONFIG_NVME and CONFIG_AW_BLK.
 */

#include <common.h>
#include <blk.h>
#include <dm.h>
#include <nvme.h>
#include <pci.h>
#include <init.h>
#include <sunxi_flash.h>
#include "flash_interface.h"

static struct blk_desc *nvme_desc;

int sunxi_flash_nvme_probe(void)
{
	int ret;

	if (nvme_desc)
		return 0;

	/* Enumerate PCI and bind/probe the DesignWare PCIe RC + NVMe. */
	pci_init();

	ret = nvme_scan_namespace();
	if (ret) {
		printf("sunxi_flash_nvme: nvme_scan_namespace failed: %d\n", ret);
		return -ENODEV;
	}

	nvme_desc = blk_get_devnum_by_type(IF_TYPE_NVME, 0);
	if (!nvme_desc || nvme_desc->type == DEV_TYPE_UNKNOWN) {
		printf("sunxi_flash_nvme: nvme 0 block device not found\n");
		nvme_desc = NULL;
		return -ENODEV;
	}

	if (nvme_desc->blksz != 512) {
		printf("sunxi_flash_nvme: nvme 0 LBA size %lu != 512\n",
		       nvme_desc->blksz);
		nvme_desc = NULL;
		return -EINVAL;
	}

	printf("sunxi_flash_nvme: nvme 0: %llu sectors x %lu B\n",
	       (unsigned long long)nvme_desc->lba, nvme_desc->blksz);
	return 0;
}

static int sunxi_flash_nvme_init(int stage, int card_no)
{
	(void)stage;
	(void)card_no;
	return sunxi_flash_nvme_probe();
}

static int sunxi_flash_nvme_exit(int force)
{
	(void)force;
	return 0;
}

static int sunxi_flash_nvme_read(uint start_block, uint nblock, void *buffer)
{
	ulong cnt;

	if (!nvme_desc)
		return 0;

	cnt = blk_dread(nvme_desc, (lbaint_t)start_block,
			(lbaint_t)nblock, buffer);
	return (cnt == nblock) ? (int)cnt : 0;
}

static int sunxi_flash_nvme_write(uint start_block, uint nblock, void *buffer)
{
	ulong cnt;

	if (!nvme_desc)
		return 0;

	cnt = blk_dwrite(nvme_desc, (lbaint_t)start_block,
			 (lbaint_t)nblock, buffer);
	return (cnt == nblock) ? (int)cnt : 0;
}

static int sunxi_flash_nvme_phyread(uint start_block, uint nblock,
				    void *buffer)
{
	return sunxi_flash_nvme_read(start_block, nblock, buffer);
}

static int sunxi_flash_nvme_phywrite(uint start_block, uint nblock,
				     void *buffer)
{
	return sunxi_flash_nvme_write(start_block, nblock, buffer);
}

static uint sunxi_flash_nvme_size(void)
{
	if (!nvme_desc)
		return 0;
	/* sunxi_flash_size() returns uint (sector count, 2 TiB at 512 B). */
	if (nvme_desc->lba > 0xffffffffULL)
		return 0xffffffffU;
	return (uint)nvme_desc->lba;
}

static int sunxi_flash_nvme_flush(void)
{
	return 0;
}

static int sunxi_flash_nvme_erase(int erase, void *mbr_buffer)
{
	(void)erase;
	(void)mbr_buffer;
	return -1;
}

static int sunxi_flash_nvme_force_erase(void)
{
	return -1;
}

static int sunxi_flash_nvme_erase_area(uint start_block, uint nblock)
{
	(void)start_block;
	(void)nblock;
	return 0;
}

static int sunxi_flash_nvme_write_end(void)
{
	return 0;
}

/*
 * Keep the Allwinner secure-storage items on SPI NOR (they are not available
 * on the NVMe backend).  On this SoC the SPI NOR implementation returns -1,
 * which is handled as "not present" by android_ab(); sunxi_avb() does not
 * depend on it for rollback indices.
 */
static int sunxi_flash_nvme_secstorage_read(int item, unsigned char *buf,
					    unsigned int len)
{
	if (sunxi_spinor_desc.secstorage_read)
		return sunxi_spinor_desc.secstorage_read(item, buf, len);
	return -1;
}

static int sunxi_flash_nvme_secstorage_write(int item, unsigned char *buf,
					     unsigned int len)
{
	if (sunxi_spinor_desc.secstorage_write)
		return sunxi_spinor_desc.secstorage_write(item, buf, len);
	return -1;
}

static int sunxi_flash_nvme_secstorage_flush(void)
{
	return 0;
}

sunxi_flash_desc sunxi_nvme_desc = {
	.init = sunxi_flash_nvme_init,
	.exit = sunxi_flash_nvme_exit,
	.read = sunxi_flash_nvme_read,
	.write = sunxi_flash_nvme_write,
	.phyread = sunxi_flash_nvme_phyread,
	.phywrite = sunxi_flash_nvme_phywrite,
	.size = sunxi_flash_nvme_size,
	.flush = sunxi_flash_nvme_flush,
	.erase = sunxi_flash_nvme_erase,
	.force_erase = sunxi_flash_nvme_force_erase,
	.erase_area = sunxi_flash_nvme_erase_area,
	.write_end = sunxi_flash_nvme_write_end,
	.secstorage_read = sunxi_flash_nvme_secstorage_read,
	.secstorage_write = sunxi_flash_nvme_secstorage_write,
	.secstorage_flush = sunxi_flash_nvme_secstorage_flush,
};
