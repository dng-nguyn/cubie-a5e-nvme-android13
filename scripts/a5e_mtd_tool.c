/*
 * a5e_mtd_tool.c - Minimal static aarch64 MTD probe/dump/flash utility
 *
 * Designed for Radxa Cubie A5E Phase 5 (SPI NOR probe/backup/flash).
 *
 * Subcommands:
 *   info  <mtd_dev>
 *   read  <mtd_dev> <out_file>
 *   flash <mtd_dev> <in_file> [--dry-run]
 *
 * Build (static aarch64):
 *   /usr/bin/aarch64-linux-gnu-gcc -O2 -Wall -Wextra -static -o a5e_mtd_tool a5e_mtd_tool.c
 */

#define _FILE_OFFSET_BITS 64

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <mtd/mtd-user.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

static void usage(const char *prog)
{
	fprintf(stderr,
		"Usage:\n"
		"  %s info  <mtd_dev>\n"
		"  %s read  <mtd_dev> <out_file>\n"
		"  %s flash <mtd_dev> <in_file> [--dry-run]\n",
		prog, prog, prog);
}

static const char *mtd_type_name(uint8_t type)
{
	switch (type) {
	case MTD_ABSENT:       return "MTD_ABSENT";
	case MTD_RAM:          return "MTD_RAM";
	case MTD_ROM:          return "MTD_ROM";
	case MTD_NORFLASH:     return "MTD_NORFLASH";
	case MTD_NANDFLASH:    return "MTD_NANDFLASH";
	case MTD_DATAFLASH:    return "MTD_DATAFLASH";
	case MTD_UBIVOLUME:    return "MTD_UBIVOLUME";
	case MTD_MLCNANDFLASH: return "MTD_MLCNANDFLASH";
	default:               return "UNKNOWN";
	}
}

static int read_full(int fd, uint8_t *buf, size_t len, size_t *out_done)
{
	size_t done = 0;

	while (done < len) {
		ssize_t n = read(fd, buf + done, len - done);
		if (n < 0) {
			if (errno == EINTR)
				continue;
			if (out_done)
				*out_done = done;
			return -1;
		}
		if (n == 0) {
			if (out_done)
				*out_done = done;
			return 0; /* EOF before len */
		}
		done += (size_t)n;
	}
	if (out_done)
		*out_done = done;
	return 0;
}

static int write_full(int fd, const uint8_t *buf, size_t len)
{
	size_t done = 0;

	while (done < len) {
		ssize_t n = write(fd, buf + done, len - done);
		if (n < 0) {
			if (errno == EINTR)
				continue;
			return -1;
		}
		if (n == 0) {
			errno = EIO;
			return -1;
		}
		done += (size_t)n;
	}
	return 0;
}

static int seek_exact(int fd, uint64_t off)
{
	off_t res = lseek(fd, (off_t)off, SEEK_SET);
	if (res < 0 || (uint64_t)res != off)
		return -1;
	return 0;
}

static int get_mtd_info(int fd, const char *dev, struct mtd_info_user *info)
{
	memset(info, 0, sizeof(*info));
	if (ioctl(fd, MEMGETINFO, info) < 0) {
		fprintf(stderr, "error: ioctl(MEMGETINFO) failed on %s: %s\n",
			dev, strerror(errno));
		return -1;
	}
	return 0;
}

static int cmd_info(const char *dev)
{
	int fd = open(dev, O_RDONLY);
	if (fd < 0) {
		fprintf(stderr, "error: open(%s, O_RDONLY) failed: %s\n",
			dev, strerror(errno));
		return 1;
	}

	struct mtd_info_user info;
	if (get_mtd_info(fd, dev, &info) < 0) {
		close(fd);
		return 1;
	}

	printf("device: %s\n", dev);
	printf("type: %u (0x%x) [%s]\n", info.type, info.type, mtd_type_name(info.type));
	printf("flags: %u (0x%x)\n", info.flags, info.flags);
	printf("size: %u (0x%x)\n", info.size, info.size);
	printf("erasesize: %u (0x%x)\n", info.erasesize, info.erasesize);
	printf("writesize: %u (0x%x)\n", info.writesize, info.writesize);
	printf("oobsize: %u (0x%x)\n", info.oobsize, info.oobsize);

	if (close(fd) < 0) {
		fprintf(stderr, "error: close(%s) failed: %s\n", dev, strerror(errno));
		return 1;
	}
	return 0;
}

static int cmd_read(const char *dev, const char *out_path)
{
	int rc = 1;
	int mfd = -1;
	int ofd = -1;
	uint8_t *buf = NULL;
	struct mtd_info_user info;

	mfd = open(dev, O_RDONLY);
	if (mfd < 0) {
		fprintf(stderr, "error: open(%s, O_RDONLY) failed: %s\n",
			dev, strerror(errno));
		goto out;
	}

	if (get_mtd_info(mfd, dev, &info) < 0)
		goto out;

	if (info.size == 0 || info.erasesize == 0) {
		fprintf(stderr, "error: invalid MTD geometry size=%u erasesize=%u\n",
			info.size, info.erasesize);
		goto out;
	}

	buf = malloc(info.erasesize);
	if (!buf) {
		fprintf(stderr, "error: malloc(%u) failed: %s\n",
			info.erasesize, strerror(errno));
		goto out;
	}

	ofd = open(out_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
	if (ofd < 0) {
		fprintf(stderr, "error: open(%s) failed: %s\n",
			out_path, strerror(errno));
		goto out;
	}

	uint64_t total = 0;
	uint64_t target = info.size;
	while (total < target) {
		uint64_t rem = target - total;
		size_t chunk = (rem > info.erasesize) ? info.erasesize : (size_t)rem;
		size_t got = 0;

		if (read_full(mfd, buf, chunk, &got) < 0) {
			fprintf(stderr, "error: read %s at offset 0x%" PRIx64 " failed: %s\n",
				dev, total, strerror(errno));
			goto out;
		}
		if (got > 0 && write_full(ofd, buf, got) < 0) {
			fprintf(stderr, "error: write %s at offset 0x%" PRIx64 " failed: %s\n",
				out_path, total, strerror(errno));
			goto out;
		}
		total += got;
		if (got < chunk) {
			fprintf(stderr,
				"warning: short EOF reading %s: got %" PRIu64 " of %" PRIu64 " bytes\n",
				dev, total, target);
			break;
		}
	}

	if (fsync(ofd) < 0) {
		fprintf(stderr, "error: fsync(%s) failed: %s\n",
			out_path, strerror(errno));
		goto out;
	}

	printf("read %" PRIu64 " bytes from %s to %s\n", total, dev, out_path);
	if (total != target) {
		fprintf(stderr,
			"warning: byte count mismatch: read %" PRIu64 " bytes, expected %" PRIu64 " bytes\n",
			total, target);
		rc = 1;
		goto out;
	}

	rc = 0;

out:
	free(buf);
	if (ofd >= 0 && close(ofd) < 0) {
		fprintf(stderr, "error: close(%s) failed: %s\n", out_path, strerror(errno));
		rc = 1;
	}
	if (mfd >= 0 && close(mfd) < 0) {
		fprintf(stderr, "error: close(%s) failed: %s\n", dev, strerror(errno));
		rc = 1;
	}
	return rc;
}

static int cmd_flash(const char *dev, const char *in_path, int dry_run)
{
	int rc = 1;
	int mfd = -1;
	int ifd = -1;
	uint8_t *cur_buf = NULL;
	uint8_t *new_buf = NULL;
	uint8_t *ver_buf = NULL;
	struct mtd_info_user info;
	struct stat st;

	ifd = open(in_path, O_RDONLY);
	if (ifd < 0) {
		fprintf(stderr, "error: open(%s, O_RDONLY) failed: %s\n",
			in_path, strerror(errno));
		goto out;
	}

	if (fstat(ifd, &st) < 0) {
		fprintf(stderr, "error: fstat(%s) failed: %s\n",
			in_path, strerror(errno));
		goto out;
	}

	if (!S_ISREG(st.st_mode)) {
		fprintf(stderr, "error: %s is not a regular file\n", in_path);
		goto out;
	}

	mfd = open(dev, dry_run ? O_RDONLY : O_RDWR);
	if (mfd < 0) {
		fprintf(stderr, "error: open(%s, %s) failed: %s\n",
			dev, dry_run ? "O_RDONLY" : "O_RDWR", strerror(errno));
		goto out;
	}

	if (get_mtd_info(mfd, dev, &info) < 0)
		goto out;

	if (info.erasesize == 0) {
		fprintf(stderr, "error: invalid MTD erasesize=0 on %s\n", dev);
		goto out;
	}

	if (info.size == 0 || (info.size % info.erasesize) != 0) {
		fprintf(stderr,
			"error: MTD size (%u) is not a non-zero multiple of erasesize (%u)\n",
			info.size, info.erasesize);
		goto out;
	}

	if (st.st_size < 0 || (uint64_t)st.st_size != (uint64_t)info.size) {
		fprintf(stderr,
			"error: input size mismatch: %s is %" PRId64 " bytes, %s expects %u bytes\n",
			in_path, (int64_t)st.st_size, dev, info.size);
		goto out;
	}

	size_t bsz = info.erasesize;
	cur_buf = malloc(bsz);
	new_buf = malloc(bsz);
	ver_buf = malloc(bsz);
	if (!cur_buf || !new_buf || !ver_buf) {
		fprintf(stderr, "error: malloc(%zu) failed: %s\n", bsz, strerror(errno));
		goto out;
	}

	uint64_t unchanged = 0;
	uint64_t would_write = 0;
	uint64_t written = 0;
	uint64_t verified = 0;
	uint64_t size = info.size;

	for (uint64_t off = 0; off < size; off += bsz) {
		size_t got = 0;

		if (seek_exact(ifd, off) < 0) {
			fprintf(stderr, "error: lseek(%s, 0x%" PRIx64 ") failed: %s\n",
				in_path, off, strerror(errno));
			goto out;
		}
		if (read_full(ifd, new_buf, bsz, &got) < 0 || got != bsz) {
			fprintf(stderr, "error: read %s at 0x%" PRIx64 " got %zu/%zu: %s\n",
				in_path, off, got, bsz,
				got != bsz ? "short read" : strerror(errno));
			goto out;
		}

		if (seek_exact(mfd, off) < 0) {
			fprintf(stderr, "error: lseek(%s, 0x%" PRIx64 ") failed: %s\n",
				dev, off, strerror(errno));
			goto out;
		}
		if (read_full(mfd, cur_buf, bsz, &got) < 0 || got != bsz) {
			fprintf(stderr, "error: read %s at 0x%" PRIx64 " got %zu/%zu: %s\n",
				dev, off, got, bsz,
				got != bsz ? "short read" : strerror(errno));
			goto out;
		}

		if (memcmp(cur_buf, new_buf, bsz) == 0) {
			unchanged++;
			continue;
		}

		if (dry_run) {
			would_write++;
			continue;
		}

		if (off > UINT32_MAX) {
			fprintf(stderr, "error: offset 0x%" PRIx64 " exceeds uint32_t MEMERASE range\n",
				off);
			goto out;
		}

		struct erase_info_user ei;
		ei.start = (uint32_t)off;
		ei.length = info.erasesize;
		if (ioctl(mfd, MEMERASE, &ei) < 0) {
			fprintf(stderr,
				"error: ioctl(MEMERASE) failed at 0x%" PRIx64 " len %u on %s: %s\n",
				off, info.erasesize, dev, strerror(errno));
			goto out;
		}

		if (seek_exact(mfd, off) < 0) {
			fprintf(stderr, "error: lseek(%s, 0x%" PRIx64 ") before write failed: %s\n",
				dev, off, strerror(errno));
			goto out;
		}
		if (write_full(mfd, new_buf, bsz) < 0) {
			fprintf(stderr, "error: write %s at 0x%" PRIx64 " failed: %s\n",
				dev, off, strerror(errno));
			goto out;
		}

		if (seek_exact(mfd, off) < 0) {
			fprintf(stderr, "error: lseek(%s, 0x%" PRIx64 ") before verify failed: %s\n",
				dev, off, strerror(errno));
			goto out;
		}
		if (read_full(mfd, ver_buf, bsz, &got) < 0 || got != bsz) {
			fprintf(stderr, "error: verify read %s at 0x%" PRIx64 " got %zu/%zu: %s\n",
				dev, off, got, bsz,
				got != bsz ? "short read" : strerror(errno));
			goto out;
		}
		if (memcmp(ver_buf, new_buf, bsz) != 0) {
			fprintf(stderr,
				"error: immediate readback mismatch at offset 0x%" PRIx64 "\n",
				off);
			goto out;
		}
		written++;
	}

	if (dry_run) {
		printf("dry_run=1 unchanged=%" PRIu64 " would_write=%" PRIu64 " written=0 verified=0\n",
		       unchanged, would_write);
		rc = 0;
		goto out;
	}

	/* Full-pass readback verification of every eraseblock against in_file. */
	for (uint64_t off = 0; off < size; off += bsz) {
		size_t got = 0;

		if (seek_exact(ifd, off) < 0) {
			fprintf(stderr, "error: lseek(%s, 0x%" PRIx64 ") during full verify failed: %s\n",
				in_path, off, strerror(errno));
			goto out;
		}
		if (read_full(ifd, new_buf, bsz, &got) < 0 || got != bsz) {
			fprintf(stderr, "error: full verify read %s at 0x%" PRIx64 " got %zu/%zu: %s\n",
				in_path, off, got, bsz,
				got != bsz ? "short read" : strerror(errno));
			goto out;
		}

		if (seek_exact(mfd, off) < 0) {
			fprintf(stderr, "error: lseek(%s, 0x%" PRIx64 ") during full verify failed: %s\n",
				dev, off, strerror(errno));
			goto out;
		}
		if (read_full(mfd, ver_buf, bsz, &got) < 0 || got != bsz) {
			fprintf(stderr, "error: full verify read %s at 0x%" PRIx64 " got %zu/%zu: %s\n",
				dev, off, got, bsz,
				got != bsz ? "short read" : strerror(errno));
			goto out;
		}

		if (memcmp(ver_buf, new_buf, bsz) != 0) {
			fprintf(stderr,
				"error: full-pass readback mismatch at offset 0x%" PRIx64 "\n",
				off);
			goto out;
		}
		verified++;
	}

	printf("unchanged=%" PRIu64 " written=%" PRIu64 " verified=%" PRIu64 "\n",
	       unchanged, written, verified);
	rc = 0;

out:
	free(ver_buf);
	free(new_buf);
	free(cur_buf);
	if (mfd >= 0 && close(mfd) < 0) {
		fprintf(stderr, "error: close(%s) failed: %s\n", dev, strerror(errno));
		rc = 1;
	}
	if (ifd >= 0 && close(ifd) < 0) {
		fprintf(stderr, "error: close(%s) failed: %s\n", in_path, strerror(errno));
		rc = 1;
	}
	return rc;
}

int main(int argc, char **argv)
{
	if (argc < 3) {
		usage(argv[0]);
		return 2;
	}

	const char *cmd = argv[1];

	if (strcmp(cmd, "info") == 0) {
		if (argc != 3) {
			usage(argv[0]);
			return 2;
		}
		return cmd_info(argv[2]);
	}

	if (strcmp(cmd, "read") == 0) {
		if (argc != 4) {
			usage(argv[0]);
			return 2;
		}
		return cmd_read(argv[2], argv[3]);
	}

	if (strcmp(cmd, "flash") == 0) {
		if (argc == 4)
			return cmd_flash(argv[2], argv[3], 0);
		if (argc == 5 && strcmp(argv[4], "--dry-run") == 0)
			return cmd_flash(argv[2], argv[3], 1);
		usage(argv[0]);
		return 2;
	}

	fprintf(stderr, "error: unknown subcommand '%s'\n", cmd);
	usage(argv[0]);
	return 2;
}
