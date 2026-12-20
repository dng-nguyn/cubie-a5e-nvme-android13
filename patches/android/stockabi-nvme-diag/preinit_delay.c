// Delay before Android first-stage init loads modules (which triggers the
// PCIe/NVMe probe). The PM9B1 first NVM Read trips CSTS.CFS if the probe/first
// read happens in the first ~15-30 s after boot; a probe after the threshold
// starts clean with no CFS and no reset (see diag.preinit_delay_ms sweep).
//
// Reads the delay in seconds from /preinit_delay_sec (default 35), sleeps,
// then execs the real Android init as PID 1.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

static int kmsg_fd = -1;
static int con_fd = -1;

static void msg(const char *fmt, ...)
{
	char buf[512];
	va_list ap;
	int n;

	va_start(ap, fmt);
	n = vsnprintf(buf, sizeof(buf), fmt, ap);
	va_end(ap);
	if (n < 0)
		return;
	if (n > (int)sizeof(buf) - 1)
		n = sizeof(buf) - 1;
	if (kmsg_fd >= 0) {
		char out[600];
		int m = snprintf(out, sizeof(out), "<6>[preinit] %s\n", buf);
		if (m > 0)
			write(kmsg_fd, out, m);
	}
	if (con_fd >= 0) {
		char out[600];
		int m = snprintf(out, sizeof(out), "[preinit] %s\n", buf);
		if (m > 0)
			write(con_fd, out, m);
	}
}

static int read_int_file(const char *path, int def)
{
	char b[32];
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	int n;
	if (fd < 0)
		return def;
	n = read(fd, b, sizeof(b) - 1);
	close(fd);
	if (n <= 0)
		return def;
	b[n] = 0;
	return atoi(b);
}

int main(int argc, char **argv)
{
	int delay_s = 35;
	int i;

	mkdir("/dev", 0755);
	if (access("/dev/kmsg", F_OK) != 0)
		mknod("/dev/kmsg", S_IFCHR | 0600, makedev(1, 11));
	kmsg_fd = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
	if (access("/dev/console", F_OK) != 0)
		mknod("/dev/console", S_IFCHR | 0600, makedev(5, 1));
	con_fd = open("/dev/console", O_WRONLY | O_CLOEXEC | O_NOCTTY);

	delay_s = read_int_file("/preinit_delay_sec", 35);
	if (delay_s < 0)
		delay_s = 0;
	msg("wrapping Android init: sleep %ds before module load/NVMe probe", delay_s);

	for (i = 0; i < delay_s; i++)
		sleep(1);

	msg("sleep done; exec Android init");
	if (kmsg_fd >= 0) {
		close(kmsg_fd);
		kmsg_fd = -1;
	}
	if (con_fd >= 0) {
		close(con_fd);
		con_fd = -1;
	}

	{
		const char *cands[] = { "/system/bin/init", "/init.android", "/init", NULL };
		int c;
		for (c = 0; cands[c]; c++) {
			argv[0] = (char *)cands[c];
			execv(cands[c], argv);
		}
	}
	for (;;)
		sleep(3600);
	return 0;
}