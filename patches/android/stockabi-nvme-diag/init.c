// SPDX-License-Identifier: GPL-2.0
/*
 * Read-only stock-ABI NVMe diagnostic /init for the Cubie A5E.
 *
 * - Loads the 39 stock-ABI early modules from the vendor ramdisk
 *   (/lib/modules/modules.load, /lib/modules/<name>).
 * - Waits for the built-in PCIe host and NVMe driver to create nvme0n1.
 * - Forks a child that performs aligned O_DIRECT O_RDONLY reads of four
 *   specific 4 KiB blocks and prints their SHA-256 digests.  It never writes
 *   to any block device.
 * - The parent keeps printing /proc/interrupts and controller state every two
 *   seconds even if the child blocks in an I/O, then auto-reboots to slot A.
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <stdint.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <dirent.h>
#include <time.h>
#include <signal.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/sysmacros.h>
#include <sys/mount.h>
#include <sys/syscall.h>
#include <sys/reboot.h>
#include <sys/wait.h>
#include <linux/reboot.h>

#ifndef __NR_finit_module
#define __NR_finit_module 273
#endif
#ifndef __NR_init_module
#define __NR_init_module 105
#endif

#define MODULE_RELEASE "5.15.119-aiot-t527-android13-v1.0"
#define MAX_MODULES 128
#define MODNAME_LEN 128

static int console_fd = -1;
static int kmsg_fd = -1;
static int console_trying;
static char early_buf[65536];
static size_t early_len;

static void try_open_console(void);

static void write_all(int fd, const char *s, size_t n)
{
	while (n > 0) {
		ssize_t w = write(fd, s, n);
		if (w < 0) {
			if (errno == EINTR)
				continue;
			break;
		}
		s += w;
		n -= (size_t)w;
	}
}

static void kmsg_write_str(const char *s, size_t n)
{
	if (kmsg_fd < 0)
		return;
	size_t i = 0;
	while (i < n) {
		size_t start = i;
		while (i < n && s[i] != '\n')
			i++;
		size_t len = i - start;
		if (i < n && s[i] == '\n')
			i++;
		while (len > 0 && s[start + len - 1] == '\r')
			len--;
		size_t pos = 0;
		while (pos < len) {
			size_t chunk = len - pos;
			if (chunk > 900)
				chunk = 900;
			char buf[910];
			buf[0] = '<';
			buf[1] = '6';
			buf[2] = '>';
			memcpy(buf + 3, s + start + pos, chunk);
			buf[3 + chunk] = '\n';
			write_all(kmsg_fd, buf, 4 + chunk);
			pos += chunk;
		}
	}
}

static void tty_emit(const char *s, size_t n)
{
	if (console_fd < 0 && !console_trying)
		try_open_console();
	if (console_fd >= 0) {
		write_all(console_fd, s, n);
		return;
	}
	if (early_len + n < sizeof(early_buf)) {
		memcpy(early_buf + early_len, s, n);
		early_len += n;
	}
}

static void outn(const char *s, size_t n)
{
	kmsg_write_str(s, n);
	tty_emit(s, n);
}

static void outstr(const char *s)
{
	outn(s, strlen(s));
}

static void outf(const char *fmt, ...)
{
	char buf[2048];
	va_list ap;
	va_start(ap, fmt);
	vsnprintf(buf, sizeof(buf), fmt, ap);
	va_end(ap);
	outstr(buf);
}

static void diag_sleep_ms(int ms)
{
	while (ms > 0) {
		int step = ms > 100 ? 100 : ms;
		struct timespec ts;
		ts.tv_sec = step / 1000;
		ts.tv_nsec = (long)(step % 1000) * 1000000L;
		nanosleep(&ts, NULL);
		try_open_console();
		ms -= step;
	}
}

static ssize_t read_file(const char *path, char *buf, size_t cap)
{
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0)
		return -1;
	ssize_t n = read(fd, buf, cap - 1);
	int e = errno;
	close(fd);
	if (n < 0) {
		errno = e;
		return -1;
	}
	buf[n] = 0;
	return n;
}

static void trim_tail(char *s, ssize_t n)
{
	while (n > 0 && (s[n - 1] == '\n' || s[n - 1] == '\r' ||
			 s[n - 1] == ' ' || s[n - 1] == '\t'))
		s[--n] = 0;
}

static void mkdir_p(const char *path, mode_t mode)
{
	mkdir(path, mode);
}

static void make_node(const char *path, mode_t type, unsigned maj, unsigned min)
{
	unlink(path);
	if (mknod(path, type | 0600, makedev(maj, min)) < 0)
		outf("[diag] mknod %s failed errno=%d (%s)\n", path, errno, strerror(errno));
}

static int mknod_from_sysfs(const char *sysfs_dev, const char *devpath, mode_t type)
{
	char buf[64];
	unsigned maj, min;
	ssize_t n = read_file(sysfs_dev, buf, sizeof(buf));
	if (n < 0)
		return -1;
	if (sscanf(buf, "%u:%u", &maj, &min) != 2)
		return -1;
	make_node(devpath, type, maj, min);
	return 0;
}

static void try_open_console(void)
{
	if (console_fd >= 0 || console_trying)
		return;
	if (access("/sys/class/tty/ttyAS0", F_OK) != 0 &&
	    access("/sys/class/tty/ttyS0", F_OK) != 0)
		return;
	console_trying = 1;
	mkdir_p("/dev", 0755);
	make_node("/dev/null", S_IFCHR, 1, 3);
	make_node("/dev/console", S_IFCHR, 5, 1);
	if (mknod_from_sysfs("/sys/class/tty/ttyAS0/dev", "/dev/ttyAS0", S_IFCHR) < 0)
		mknod_from_sysfs("/sys/class/tty/ttyS0/dev", "/dev/ttyS0", S_IFCHR);

	const char *cands[] = { "/dev/ttyAS0", "/dev/console", "/dev/ttyS0", NULL };
	for (int i = 0; cands[i]; i++) {
		int fd = open(cands[i], O_RDWR | O_NOCTTY | O_NONBLOCK);
		if (fd >= 0) {
			int fl = fcntl(fd, F_GETFL, 0);
			if (fl >= 0)
				fcntl(fd, F_SETFL, fl & ~O_NONBLOCK);
			console_fd = fd;
			dup2(fd, 0);
			dup2(fd, 1);
			dup2(fd, 2);
			if (early_len > 0) {
				write_all(console_fd, early_buf, early_len);
				early_len = 0;
			}
			char line[128];
			int m = snprintf(line, sizeof(line), "[diag] console opened: %s\n", cands[i]);
			if (m > 0) {
				write_all(console_fd, line, (size_t)m);
				kmsg_write_str(line, (size_t)m);
			}
			console_trying = 0;
			return;
		}
	}
	console_trying = 0;
}

static int load_one(const char *name)
{
	char path[512];
	snprintf(path, sizeof(path), "/lib/modules/%s", name);
	if (access(path, R_OK) != 0)
		snprintf(path, sizeof(path), "/lib/modules/%s/%s", MODULE_RELEASE, name);
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0)
		return -1;
	int rc = (int)syscall(__NR_finit_module, fd, "", 0);
	int saved = errno;
	close(fd);
	if (rc == 0)
		return 0;
	if (saved == ENOSYS) {
		fd = open(path, O_RDONLY | O_CLOEXEC);
		if (fd < 0)
			return -1;
		struct stat st;
		if (fstat(fd, &st) == 0) {
			void *buf = malloc((size_t)st.st_size);
			if (buf) {
				ssize_t got = 0;
				while (got < st.st_size) {
					ssize_t r = read(fd, (char *)buf + got,
							 (size_t)(st.st_size - got));
					if (r <= 0)
						break;
					got += r;
				}
				close(fd);
				rc = (int)syscall(__NR_init_module, buf, (unsigned long)got, "");
				saved = errno;
				free(buf);
				errno = saved;
				return rc;
			}
		}
		close(fd);
	}
	errno = saved;
	return rc;
}

/* ---------------- minimal SHA-256 ---------------- */
struct sha256_ctx {
	uint32_t h[8];
	uint64_t bits;
	uint8_t buf[64];
	size_t len;
};

static uint32_t ror32(uint32_t x, int n)
{
	return (x >> n) | (x << (32 - n));
}

static void sha256_block(struct sha256_ctx *c, const uint8_t *p)
{
	static const uint32_t k[64] = {
		0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
		0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
		0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
		0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
		0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
		0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
		0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
		0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
	};
	uint32_t w[64];
	for (int i = 0; i < 16; i++)
		w[i] = ((uint32_t)p[i * 4] << 24) | ((uint32_t)p[i * 4 + 1] << 16) |
		       ((uint32_t)p[i * 4 + 2] << 8) | p[i * 4 + 3];
	for (int i = 16; i < 64; i++) {
		uint32_t s0 = ror32(w[i - 15], 7) ^ ror32(w[i - 15], 18) ^ (w[i - 15] >> 3);
		uint32_t s1 = ror32(w[i - 2], 17) ^ ror32(w[i - 2], 19) ^ (w[i - 2] >> 10);
		w[i] = w[i - 16] + s0 + w[i - 7] + s1;
	}
	uint32_t a = c->h[0], b = c->h[1], cc = c->h[2], d = c->h[3];
	uint32_t e = c->h[4], f = c->h[5], g = c->h[6], h = c->h[7];
	for (int i = 0; i < 64; i++) {
		uint32_t S1 = ror32(e, 6) ^ ror32(e, 11) ^ ror32(e, 25);
		uint32_t ch = (e & f) ^ (~e & g);
		uint32_t t1 = h + S1 + ch + k[i] + w[i];
		uint32_t S0 = ror32(a, 2) ^ ror32(a, 13) ^ ror32(a, 22);
		uint32_t maj = (a & b) ^ (a & cc) ^ (b & cc);
		uint32_t t2 = S0 + maj;
		h = g; g = f; f = e; e = d + t1;
		d = cc; cc = b; b = a; a = t1 + t2;
	}
	c->h[0] += a; c->h[1] += b; c->h[2] += cc; c->h[3] += d;
	c->h[4] += e; c->h[5] += f; c->h[6] += g; c->h[7] += h;
}

static void sha256_init(struct sha256_ctx *c)
{
	c->h[0] = 0x6a09e667; c->h[1] = 0xbb67ae85;
	c->h[2] = 0x3c6ef372; c->h[3] = 0xa54ff53a;
	c->h[4] = 0x510e527f; c->h[5] = 0x9b05688c;
	c->h[6] = 0x1f83d9ab; c->h[7] = 0x5be0cd19;
	c->bits = 0;
	c->len = 0;
}

static void sha256_update(struct sha256_ctx *c, const void *data, size_t n)
{
	const uint8_t *p = data;
	c->bits += (uint64_t)n * 8;
	while (n > 0) {
		size_t take = 64 - c->len;
		if (take > n)
			take = n;
		memcpy(c->buf + c->len, p, take);
		c->len += take;
		p += take;
		n -= take;
		if (c->len == 64) {
			sha256_block(c, c->buf);
			c->len = 0;
		}
	}
}

static void sha256_final(struct sha256_ctx *c, uint8_t out[32])
{
	uint64_t bits = c->bits;
	uint8_t pad[72];
	size_t padlen;
	memset(pad, 0, sizeof(pad));
	pad[0] = 0x80;
	padlen = (c->len < 56) ? (56 - c->len) : (120 - c->len);
	sha256_update(c, pad, padlen);
	/* sha256_update changed bits; construct length block separately */
	uint8_t lenb[8];
	for (int i = 0; i < 8; i++)
		lenb[i] = (uint8_t)(bits >> (56 - 8 * i));
	/* bypass bits accounting */
	for (int i = 0; i < 8; i++) {
		c->buf[c->len++] = lenb[i];
		if (c->len == 64) {
			sha256_block(c, c->buf);
			c->len = 0;
		}
	}
	for (int i = 0; i < 8; i++) {
		out[i * 4] = (uint8_t)(c->h[i] >> 24);
		out[i * 4 + 1] = (uint8_t)(c->h[i] >> 16);
		out[i * 4 + 2] = (uint8_t)(c->h[i] >> 8);
		out[i * 4 + 3] = (uint8_t)(c->h[i]);
	}
}

static void sha256_hex(const uint8_t *data, size_t n, char hex[65])
{
	struct sha256_ctx c;
	uint8_t out[32];
	sha256_init(&c);
	sha256_update(&c, data, n);
	sha256_final(&c, out);
	static const char *d = "0123456789abcdef";
	for (int i = 0; i < 32; i++) {
		hex[i * 2] = d[out[i] >> 4];
		hex[i * 2 + 1] = d[out[i] & 15];
	}
	hex[64] = 0;
}

static void dump_proc_interrupts(const char *tag)
{
	FILE *f = fopen("/proc/interrupts", "r");
	if (!f) {
		outf("[diag] %s /proc/interrupts open failed errno=%d\n", tag, errno);
		return;
	}
	char line[1024];
	int shown = 0;
	while (fgets(line, sizeof(line), f)) {
		if (strstr(line, "nvme") || strstr(line, "pcie") ||
		    strstr(line, "PCI") || strstr(line, "MSI") ||
		    strstr(line, "msi")) {
			outf("[diag] %s IRQ: %s", tag, line);
			shown++;
		}
	}
	if (!shown)
		outf("[diag] %s IRQ: (no nvme/pcie/msi lines)\n", tag);
	fclose(f);
}

static void dump_nvme_state(const char *tag)
{
	char buf[256];
	ssize_t n = read_file("/sys/class/nvme/nvme0/state", buf, sizeof(buf));
	if (n >= 0) {
		trim_tail(buf, n);
		outf("[diag] %s nvme0.state=%s\n", tag, buf);
	} else {
		outf("[diag] %s nvme0.state=(missing)\n", tag);
	}
	n = read_file("/sys/class/block/nvme0n1/size", buf, sizeof(buf));
	if (n >= 0) {
		trim_tail(buf, n);
		outf("[diag] %s nvme0n1.size_sectors=%s\n", tag, buf);
	}
}

static int child_read_test(void)
{
	static const uint64_t lbas[] = { 0, 571392, 571400, 250069672 };
	outf("[child] read test starting\n");
	static const char *expect[] = {
		"e1c947dade42f3bad6908a90d37f24cdbab77485bbe33cea3e981249be2eeae8",
		"6abf2e528c2ed0cfeede6eb0600ee0555f193776a85624f82308b5dc8c11f2e0",
		"26e00dc4749e192b39e7457849a029b43626966f93712c9800f07b8a7d4a00da",
		"4eccb9ae4067fb2d9079f5c4f398e9f9ac56b40553c3c8d4e88514069f47c5da",
	};
	const int nloc = 4;
	const int nrounds = 60;
	const int nexpected = nrounds * nloc;
	int fd = -1;
	void *buf = NULL;
	long nok = 0, nfail = 0;
	int fatal = 0;

	if (posix_memalign(&buf, 4096, 4096) != 0 || !buf) {
		outf("[child] posix_memalign failed\n");
		outf("[child] VERDICT FAIL ok=0 fail=0 expected=%d (alloc)\n", nexpected);
		return 1;
	}
	outf("[child] buffer aligned, opening /dev/nvme0n1\n");
	fd = open("/dev/nvme0n1", O_RDONLY | O_DIRECT | O_CLOEXEC);
	if (fd < 0) {
		/* O_DIRECT is part of the test. A buffered fallback would silently
		 * exercise the page cache instead of the raw device, so it is a
		 * failure, not an alternate success path. */
		outf("[child] O_DIRECT open /dev/nvme0n1 failed errno=%d (%s)\n",
		     errno, strerror(errno));
		outf("[child] VERDICT FAIL ok=0 fail=0 expected=%d (no O_DIRECT)\n", nexpected);
		free(buf);
		return 1;
	}
	outf("[child] /dev/nvme0n1 opened O_RDONLY mode=O_DIRECT\n");

	struct timespec start;
	clock_gettime(CLOCK_MONOTONIC, &start);
	for (int round = 0; round < nrounds && !fatal; round++) {
		for (int i = 0; i < nloc; i++) {
			struct timespec t0, t1;
			uint64_t off = lbas[i] * 512ULL;
			errno = 0;
			clock_gettime(CLOCK_MONOTONIC, &t0);
			ssize_t r = pread(fd, buf, 4096, (off_t)off);
			int e = errno;
			clock_gettime(CLOCK_MONOTONIC, &t1);
			long ms = (t1.tv_sec - t0.tv_sec) * 1000L +
				  (t1.tv_nsec - t0.tv_nsec) / 1000000L;
			if (r == 4096) {
				char hex[65];
				sha256_hex(buf, 4096, hex);
				int match = strcmp(hex, expect[i]) == 0;
				if (match)
					nok++;
				else
					nfail++;
				outf("[child] round=%d lba=%llu r=4096 ms=%ld sha256=%s %s\n",
				     round, (unsigned long long)lbas[i], ms, hex,
				     match ? "MATCH" : "MISMATCH");
			} else {
				nfail++;
				if (r < 0)
					outf("[child] round=%d lba=%llu r=%zd errno=%d (%s) ms=%ld\n",
					     round, (unsigned long long)lbas[i], r, e,
					     strerror(e), ms);
				else
					outf("[child] round=%d lba=%llu SHORT r=%zd (expected 4096) ms=%ld\n",
					     round, (unsigned long long)lbas[i], r, ms);
				if (r < 0 && (e == EIO || e == ENXIO || e == ENODEV)) {
					outf("[child] fatal read error, abandoning test\n");
					fatal = 1;
					break;
				}
			}
		}
		if (fatal)
			break;
		/* Wait ~2 s between rounds, printing an occasional progress line. */
		for (int s = 0; s < 20; s++)
			diag_sleep_ms(100);
		if (round % 5 == 4) {
			struct timespec now;
			clock_gettime(CLOCK_MONOTONIC, &now);
			long secs = now.tv_sec - start.tv_sec;
			outf("[child] completed %d rounds in %lds\n", round + 1, secs);
		}
	}
	close(fd);
	free(buf);
	{
		int pass = (!fatal && nfail == 0 && nok == nexpected);
		outf("[child] VERDICT %s ok=%ld fail=%ld expected=%d%s\n",
		     pass ? "PASS" : "FAIL", nok, nfail, nexpected,
		     fatal ? " (fatal read error)" : "");
		return pass ? 0 : 1;
	}
}

int main(void)
{
	mkdir_p("/proc", 0555);
	mkdir_p("/sys", 0555);
	mkdir_p("/dev", 0755);
	mkdir_p("/tmp", 0777);
	mount("proc", "/proc", "proc", 0, "");
	mount("sysfs", "/sys", "sysfs", 0, "");
	mount("tmpfs", "/tmp", "tmpfs", 0, "");

	make_node("/dev/kmsg", S_IFCHR, 1, 11);
	kmsg_fd = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
	int pkfd = open("/proc/sys/kernel/printk_devkmsg", O_WRONLY | O_CLOEXEC);
	if (pkfd >= 0) {
		write_all(pkfd, "on\n", 3);
		close(pkfd);
	}
	outf("[diag] stock-ABI NVMe read-only diag init starting (kmsg_fd=%d)\n", kmsg_fd);

	/* Optional delay before any module is loaded, from
	 * diag.preinit_delay_ms=<n> on the kernel cmdline. Used to test whether
	 * the first-read CFS depends on time since boot. */
	{
		char cbuf[2048];
		const char *key = "diag.preinit_delay_ms=";
		int cn = read_file("/proc/cmdline", cbuf, sizeof(cbuf));
		if (cn > 0) {
			char *p = strstr(cbuf, key);
			if (p) {
				int d = atoi(p + strlen(key));
				outf("[diag] preinit_delay_ms=%d: sleeping before loading modules\n", d);
				if (d > 0) {
					diag_sleep_ms(d);
					outf("[diag] preinit_delay_ms=%d: sleep done\n", d);
				}
			}
		}
	}

	char buf[1024];
	if (read_file("/proc/version", buf, sizeof(buf)) >= 0) {
		trim_tail(buf, strlen(buf));
		outf("[diag] version: %s\n", buf);
	}
	if (read_file("/proc/device-tree/model", buf, sizeof(buf)) >= 0) {
		trim_tail(buf, strlen(buf));
		outf("[diag] model: %s\n", buf);
	}

	static char mods[MAX_MODULES][MODNAME_LEN];
	int nmods = 0;
	FILE *mf = fopen("/lib/modules/modules.load", "r");
	if (!mf)
		mf = fopen("/modules.load", "r");
	if (mf) {
		char line[256];
		while (fgets(line, sizeof(line), mf) && nmods < MAX_MODULES) {
			char *p = line;
			while (*p == ' ' || *p == '\t')
				p++;
			char *e = p + strlen(p);
			while (e > p && (e[-1] == '\n' || e[-1] == '\r' ||
					 e[-1] == ' ' || e[-1] == '\t'))
				*--e = 0;
			if (!*p || *p == '#')
				continue;
			strncpy(mods[nmods], p, MODNAME_LEN - 1);
			mods[nmods][MODNAME_LEN - 1] = 0;
			nmods++;
		}
		fclose(mf);
	} else {
		outf("[diag] modules.load open failed errno=%d\n", errno);
	}
	outf("[diag] loading %d early modules\n", nmods);

	try_open_console();
	int loaded[MAX_MODULES];
	memset(loaded, 0, sizeof(loaded));
	for (int pass = 0; pass < 3; pass++) {
		int progress = 0;
		for (int i = 0; i < nmods; i++) {
			if (loaded[i])
				continue;
			int rc = load_one(mods[i]);
			if (rc == 0) {
				loaded[i] = 1;
				progress = 1;
			} else if (pass == 2) {
				outf("[diag] mod FAIL %s errno=%d (%s)\n",
				     mods[i], errno, strerror(errno));
			}
		}
		if (!progress)
			break;
	}
	int nok = 0, nfail = 0;
	for (int i = 0; i < nmods; i++) {
		if (loaded[i])
			nok++;
		else
			nfail++;
	}
	try_open_console();
	outf("[diag] modules ok=%d fail=%d\n", nok, nfail);

	/* Wait for PCIe/NVMe enumeration. */
	int waited = 0;
	for (; waited < 20; waited++) {
		if (access("/sys/class/nvme/nvme0", F_OK) == 0 &&
		    access("/sys/class/block/nvme0n1", F_OK) == 0)
			break;
		diag_sleep_ms(1000);
	}
	outf("[diag] waited %ds for nvme0/nvme0n1\n", waited);
	mkdir_p("/dev", 0755);
	mknod_from_sysfs("/sys/class/nvme/nvme0/dev", "/dev/nvme0", S_IFCHR);
	mknod_from_sysfs("/sys/class/block/nvme0n1/dev", "/dev/nvme0n1", S_IFBLK);
	dump_nvme_state("initial");
	dump_proc_interrupts("initial");

	pid_t child = fork();
	if (child == 0) {
		int rc = child_read_test();
		_exit(rc);
	}
	outf("[diag] forked read-test child pid=%d\n", (int)child);

	/* Parent monitor: keep printing IRQ/controller state for ~80 s. */
	for (int t = 0; t < 80; t++) {
		diag_sleep_ms(2000);
		if (t % 2 == 0) {
			outf("[parent] t=%ds\n", (t + 1) * 2);
			dump_nvme_state("monitor");
			if (t % 10 == 4)
				dump_proc_interrupts("monitor");
		}
		int st;
		pid_t w = waitpid(child, &st, WNOHANG);
		if (w == child) {
			outf("[parent] child exited status=0x%x; waiting 4s then rebooting\n", st);
			diag_sleep_ms(4000);
			break;
		}
	}
	outf("[diag] monitoring complete; rebooting to Android slot A\n");
	sync();
	reboot(RB_AUTOBOOT);
	sleep(30);
	for (;;)
		pause();
	return 0;
}
