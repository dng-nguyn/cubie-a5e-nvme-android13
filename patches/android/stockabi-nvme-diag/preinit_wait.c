// Pre-init wrapper for the SD-assisted NVMe Android bootstrap.
//
// Why: on this board the first NVM Read after probe puts the PM9B1 controller
// into CSTS.CFS and the driver only recovers ~31 s later (timeout -> reset ->
// re-init). Android first-stage init waits at most 10 s for its required
// block partitions and then aborts with InitFatalReboot.
//
// This wrapper runs as /init (PID 1) from the vendor ramdisk. It mounts sysfs
// on a private directory, waits until nvme0n1 partitions exist and the nvme0
// controller state is "live", then unmounts and execs the real Android init
// (/init.android), which is still PID 1. It changes nothing else.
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
static struct timespec t_start;

static long long now_ms(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (long long)(ts.tv_sec - t_start.tv_sec) * 1000 +
	       (ts.tv_nsec - t_start.tv_nsec) / 1000000;
}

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

static int read_file(const char *path, char *buf, size_t sz)
{
	int fd = open(path, O_RDONLY | O_CLOEXEC);
	int n;
	if (fd < 0)
		return -1;
	n = read(fd, buf, sz - 1);
	close(fd);
	if (n < 0)
		return -1;
	buf[n] = 0;
	while (n > 0 && (buf[n - 1] == '\n' || buf[n - 1] == '\r'))
		buf[--n] = 0;
	return n;
}

int main(int argc, char **argv)
{
	const char *wait_sys = "/wait-sys";
	char state[64] = "(missing)";
	char last_state[64] = "";
	long long last_log = -100000;
	int have_parts = 0;
	int i;

	clock_gettime(CLOCK_MONOTONIC, &t_start);

	mkdir("/dev", 0755);
	if (access("/dev/kmsg", F_OK) != 0) {
		mknod("/dev/kmsg", S_IFCHR | 0600, makedev(1, 11));
	}
	kmsg_fd = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
	if (access("/dev/console", F_OK) != 0)
		mknod("/dev/console", S_IFCHR | 0600, makedev(5, 1));
	con_fd = open("/dev/console", O_WRONLY | O_CLOEXEC | O_NOCTTY);
	msg("starting; waiting for NVMe partitions before Android init");

	mkdir(wait_sys, 0755);
	if (mount("sysfs", wait_sys, "sysfs", 0, NULL) != 0)
		msg("mount sysfs at %s failed errno=%d", wait_sys, errno);

	/* Wait up to 75 s: first read -> CFS -> timeout(30 s) -> reset -> scan. */
	for (i = 0; i < 750; i++) {
		int st = read_file("/wait-sys/class/nvme/nvme0/state",
				   state, sizeof(state));
		if (st < 0)
			strcpy(state, "(missing)");
		have_parts = (access("/wait-sys/class/block/nvme0n1p1", F_OK) == 0);
		if (strcmp(state, last_state) != 0) {
			msg("t=%lldms nvme0.state=%s parts=%d", now_ms(),
			    state, have_parts);
			strcpy(last_state, state);
			last_log = now_ms();
		} else if (now_ms() - last_log >= 5000) {
			msg("t=%lldms still waiting nvme0.state=%s parts=%d",
			    now_ms(), state, have_parts);
			last_log = now_ms();
		}
		if (have_parts && strcmp(state, "live") == 0)
			break;
		usleep(100 * 1000);
	}

	msg("t=%lldms done waiting state=%s parts=%d; exec /init.android",
	    now_ms(), state, have_parts);

	umount2(wait_sys, MNT_DETACH);
	rmdir(wait_sys);

	if (kmsg_fd >= 0) {
		close(kmsg_fd);
		kmsg_fd = -1;
	}

	/* exec the real Android init, keeping PID 1 and argv. */
	{
		const char *cands[] = {
			"/system/bin/init",
			"/init.android",
			"/init",
			NULL,
		};
		int c;
		for (c = 0; cands[c]; c++) {
			argv[0] = (char *)cands[c];
			execv(cands[c], argv);
		}
	}
	msg("exec Android init failed errno=%d", errno);
	for (;;)
		sleep(3600);
	return 0;
}