// Pre-init wrapper for the SD-assisted / eventually SPI-NOR NVMe Android boot.
//
// Why: the NVMe first Read after probe sometimes puts the PM9B1 into
// CSTS.CFS (controller fatal). The kernel then waits nvme_core.io_timeout
// (30 s), resets the controller and rescans; after that everything works.
// Android first-stage init only waits 10 s for its required partitions and
// aborts with InitFatalReboot, so a bare early boot fails.
//
// This wrapper runs as /init (PID 1, from the vendor ramdisk), loads the
// vendor ramdisk kernel modules itself (same list Android init would load),
// then waits until:
//   - the nvme0 controller is live,
//   - the drive model matches the expected PM9B1, and
//   - the required named partitions (super, metadata, userdata) exist.
// Only then does it exec the real Android init as PID 1. Android init later
// re-loads the same modules from modules.load; those finit_module calls just
// fail with EEXIST and are non-fatal.
//
// Failure handling is explicit and bounded: on setup errors, a missing or
// unexpected drive, a recovery timeout, incomplete partitions, or exec
// failure, the wrapper logs the reason, refuses to start Android, and
// reboots (on the slot-B bootstrap the one-shot misc try returns the board
// to the stock microSD slot-A recovery path). It never execs /init again, so
// it cannot recursively restart itself.
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/types.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#ifndef __NR_finit_module
#define __NR_finit_module 273
#endif
#ifndef __NR_init_module
#define __NR_init_module 105
#endif
#define MODNAME_LEN 96
#define MAX_MODULES 160

#ifndef EXPECTED_MODEL
#define EXPECTED_MODEL "SAMSUNG MZ9L4128HCHQ-00BH1"
#endif
#define WAIT_SYS "/wait-sys"
/* Boot-only NVMe I/O timeout (seconds). With HMB off and CLDO1 always-on, a
 * 2 s timeout resets a CSTS.CFS controller and partitions appear ~3-4 s later
 * instead of waiting 30 s. The original runtime value is restored before
 * Android init starts. */
#define EARLY_IO_TIMEOUT_S "2"
#define QUEUE_TIMEOUT_PATH WAIT_SYS "/block/nvme0n1/queue/io_timeout"
#define IO_TIMEOUT_PATH WAIT_SYS "/module/nvme_core/parameters/io_timeout"

static const char *const required_parts[] = { "super", "metadata", "userdata" };
#define N_REQUIRED ((int)(sizeof(required_parts) / sizeof(required_parts[0])))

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
		char out[620];
		int m = snprintf(out, sizeof(out), "<3>[preinit] %s\n", buf);
		if (m > 0)
			write(kmsg_fd, out, m);
	}
	if (con_fd >= 0) {
		char out[620];
		int m = snprintf(out, sizeof(out), "[preinit] %s\n", buf);
		if (m > 0)
			write(con_fd, out, m);
	}
}

static void trim_trailing(char *s)
{
	size_t n = strlen(s);
	while (n > 0 && (s[n - 1] == '\n' || s[n - 1] == '\r' ||
			 s[n - 1] == ' ' || s[n - 1] == '\t'))
		s[--n] = 0;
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
	trim_trailing(buf);
	return n;
}

static int write_str_file(const char *path, const char *s)
{
	int fd = open(path, O_WRONLY | O_CLOEXEC);
	int n, rc, saved;
	if (fd < 0)
		return -1;
	n = write(fd, s, strlen(s));
	saved = errno;
	close(fd);
	errno = saved;
	rc = (n == (int)strlen(s)) ? 0 : -1;
	return rc;
}

/* The NVMe tag set seeds q->rq_timeout at queue creation. Updating
 * nvme_core alone leaves that existing queue on the boot timeout. */
static int timeout_ms(const char *seconds, char *buf, size_t size)
{
	unsigned long value;
	int n;

	if (!*seconds || strspn(seconds, "0123456789") != strlen(seconds))
		return -1;
	errno = 0;
	value = strtoul(seconds, NULL, 10);
	if (errno || !value || value > UINT_MAX / 1000U)
		return -1;
	n = snprintf(buf, size, "%lu", value * 1000UL);
	return n > 0 && (size_t)n < size ? 0 : -1;
}

static int set_verified(const char *path, const char *want)
{
	char got[32];

	if (write_str_file(path, want) != 0 ||
	    read_file(path, got, sizeof(got)) <= 0)
		return -1;
	return strcmp(got, want) == 0 ? 0 : -1;
}

static int restore_runtime_timeout(const char *seconds)
{
	char ms[32];
	int i;

	if (timeout_ms(seconds, ms, sizeof(ms)) != 0)
		return -1;
	/* Allow up to ~2 s if queue attributes lag partition discovery. */
	for (i = 0; i < 40; ++i) {
		if (set_verified(IO_TIMEOUT_PATH, seconds) == 0 &&
		    set_verified(QUEUE_TIMEOUT_PATH, ms) == 0) {
			msg("verified runtime nvme_core.io_timeout=%s s nvme0n1/queue/io_timeout=%s ms",
			    seconds, ms);
			return 0;
		}
		if (i != 39)
			usleep(50000);
	}
	msg("timeout restore failed: expected nvme_core=%s s nvme0n1 queue=%s ms",
	    seconds, ms);
	return -1;
}

static int load_one(const char *name)
{
	char path[512];
	int fd, rc, saved;

	snprintf(path, sizeof(path), "/lib/modules/%s", name);
	if (access(path, R_OK) != 0)
		snprintf(path, sizeof(path), "/lib/modules/5.15.119-aiot-t527-android13-v1.0/%s", name);
	fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0)
		return -1;
	rc = (int)syscall(__NR_finit_module, fd, "", 0);
	saved = errno;
	close(fd);
	errno = saved;
	return rc;
}

static int path_exists(const char *path)
{
	return access(path, F_OK) == 0;
}

static int wait_path(const char *path, int ms)
{
	int i;

	for (i = 0; i < ms / 100; i++) {
		if (path_exists(path))
			return 1;
		usleep(100 * 1000);
	}
	return 0;
}

static int dir_has_entry(const char *path)
{
	DIR *d = opendir(path);
	struct dirent *de;
	int found = 0;

	if (!d)
		return 0;
	while ((de = readdir(d)) != NULL) {
		if (de->d_name[0] != '.') {
			found = 1;
			break;
		}
	}
	closedir(d);
	return found;
}

/* Legacy Android property service protocol: cmd (u32) + name[32] + value[92]. */
struct prop_msg {
	uint32_t cmd;
	char name[32];
	char value[92];
};

static int set_android_prop(const char *name, const char *value)
{
	struct sockaddr_un sa;
	struct prop_msg msg;
	int fd, rc;

	fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
	if (fd < 0)
		return -1;
	memset(&sa, 0, sizeof(sa));
	sa.sun_family = AF_UNIX;
	strncpy(sa.sun_path, "/hproc/1/root/dev/socket/property_service",
		sizeof(sa.sun_path) - 1);
	if (connect(fd, (struct sockaddr *)&sa, sizeof(sa)) != 0) {
		close(fd);
		return -1;
	}
	memset(&msg, 0, sizeof(msg));
	msg.cmd = 1; /* PROP_MSG_SETPROP */
	strncpy(msg.name, name, sizeof(msg.name) - 1);
	strncpy(msg.value, value, sizeof(msg.value) - 1);
	rc = (int)write(fd, &msg, sizeof(msg));
	close(fd);
	return rc == (int)sizeof(msg) ? 0 : -1;
}

/*
 * Short-lived root helper forked just before exec of Android init.
 *
 * The wrapper runs in the initial ramdisk root. Android's first-stage init
 * later performs SwitchRoot(), so the helper's own root keeps only the hidden
 * first_stage_ramdisk directory. Mount a private procfs and reach the live
 * Android root through /hproc/1/root/... (the magic link follows PID 1's
 * current root on every access; no chroot/exec is needed).
 *
 * Once Android has finished booting, enable ADB over TCP through the property
 * service socket, then power the AIC8800 Wi-Fi chip, rescan SDIO and load
 * aic8800_fdrv.ko. The SDIO host probes before the chip is powered, so the
 * one-shot early-boot wireless_hwinfo never sees an SDIO ID and never loads
 * the driver; this reproduces the verified manual sequence.
 */
static void post_boot_helper(void)
{
	int i;

	setsid();
	/* Android's first-stage init scans and relocates early mounts right at
	 * startup; a visible /hproc mount then makes it abort. Wait until that
	 * pass is over, then mount procfs in the shared namespace (needed so
	 * /hproc/1/root/... sees Android's mounted /dev, /system, /vendor_dlkm).
	 * Unmount it again before exiting. */
	sleep(8);
	mkdir("/hproc", 0755);
	if (mount("proc", "/hproc", "proc", 0, NULL) != 0) {
		msg("post-boot helper: proc mount failed errno=%d", errno);
		_exit(0);
	}

	/* Property service and adbd become available early in second stage. */
	for (i = 0; i < 300; i++) {
		if (path_exists("/hproc/1/root/dev/socket/property_service"))
			break;
		usleep(100 * 1000);
	}
	msg("post-boot helper: enabling ADB over TCP port 5555");
	if (set_android_prop("persist.adb.tcp.port", "5555") != 0)
		msg("post-boot helper: persist.adb.tcp.port failed errno=%d", errno);
	if (set_android_prop("service.adb.tcp.port", "5555") != 0)
		msg("post-boot helper: service.adb.tcp.port failed errno=%d", errno);
	if (set_android_prop("ctl.restart", "adbd") != 0)
		msg("post-boot helper: ctl.restart adbd failed errno=%d", errno);
	if (wait_path("/hproc/1/root/apex/com.android.adbd/bin/adbd", 30000)) {
		usleep(1000 * 1000);
		if (set_android_prop("ctl.restart", "adbd") != 0)
			msg("post-boot helper: second ctl.restart adbd failed errno=%d", errno);
	}

	if (!wait_path("/hproc/1/root/vendor_dlkm/lib/modules/aic8800_fdrv.ko", 30000)) {
		msg("post-boot helper: aic8800_fdrv.ko not found; skipping Wi-Fi");
		umount2("/hproc", MNT_DETACH);
		_exit(0);
	}
	msg("post-boot helper: powering AIC8800 and rescanning SDIO");
	write_str_file("/hproc/1/root/sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/power_state", "1");
	usleep(500 * 1000);
	write_str_file("/hproc/1/root/sys/devices/virtual/misc/sunxi-wlan/rf-ctrl/scan_device", "1");
	for (i = 0; i < 80; i++) {
		if (dir_has_entry("/hproc/1/root/sys/bus/sdio/devices"))
			break;
		usleep(100 * 1000);
	}
	if (dir_has_entry("/hproc/1/root/sys/bus/sdio/devices"))
		msg("post-boot helper: AIC8800 SDIO enumerated; Wi-Fi HAL loads aic8800_fdrv");
	else
		msg("post-boot helper: AIC8800 SDIO card did not enumerate");
	umount2("/hproc", MNT_DETACH);
	_exit(0);
}

/*
 * Scan /wait-sys/class/block for nvme0n1p* partitions and match PARTNAME from
 * each partition's uevent. Returns the number of nvme0n1p* entries seen and
 * fills found[]/missing[] with comma-separated required names.
 */
static int scan_partitions(int found[N_REQUIRED], char *missing, size_t msz,
			   char *found_str, size_t fsz)
{
	DIR *d;
	struct dirent *de;
	int total = 0, i;

	for (i = 0; i < N_REQUIRED; i++)
		found[i] = 0;
	if (msz)
		missing[0] = 0;
	if (fsz)
		found_str[0] = 0;

	d = opendir(WAIT_SYS "/class/block");
	if (!d)
		return -1;
	while ((de = readdir(d)) != NULL) {
		char path[512], ue[512], *line, *save;
		int pnum = -1;

		if (strncmp(de->d_name, "nvme0n1p", 8) != 0)
			continue;
		total++;
		snprintf(path, sizeof(path), WAIT_SYS "/class/block/%s/uevent", de->d_name);
		if (read_file(path, ue, sizeof(ue)) < 0)
			continue;
		for (line = strtok_r(ue, "\n", &save); line;
		     line = strtok_r(NULL, "\n", &save)) {
			if (strncmp(line, "PARTN=", 6) == 0)
				pnum = atoi(line + 6);
			if (strncmp(line, "PARTNAME=", 9) == 0) {
				for (i = 0; i < N_REQUIRED; i++) {
					if (strcmp(line + 9, required_parts[i]) == 0)
						found[i] = 1;
				}
			}
		}
		(void)pnum;
	}
	closedir(d);

	for (i = 0; i < N_REQUIRED; i++) {
		if (found[i]) {
			if (fsz > 1 && found_str[0]) {
				strncat(found_str, ",", fsz - strlen(found_str) - 1);
			}
			if (fsz > 1)
				strncat(found_str, required_parts[i], fsz - strlen(found_str) - 1);
		} else {
			if (msz > 1 && missing[0]) {
				strncat(missing, ",", msz - strlen(missing) - 1);
			}
			if (msz > 1)
				strncat(missing, required_parts[i], msz - strlen(missing) - 1);
		}
	}
	return total;
}

static void fatal_reboot(const char *reason)
{
	msg("FATAL: %s", reason);
	msg("refusing to exec Android init; rebooting in 3s for recovery");
	umount2(WAIT_SYS, MNT_DETACH);
	rmdir(WAIT_SYS);
	if (kmsg_fd >= 0) {
		close(kmsg_fd);
		kmsg_fd = -1;
	}
	if (con_fd >= 0) {
		close(con_fd);
		con_fd = -1;
	}
	sync();
	sleep(3);
	reboot(RB_AUTOBOOT);
	for (;;)
		sleep(3600);
}

int main(int argc, char **argv)
{
	static char mods[MAX_MODULES][MODNAME_LEN];
	int nmods = 0, ok = 0, fail = 0, i, pass;
	FILE *mf;
	char state[64] = "(missing)";
	char last_state[64] = "";
	char model[128] = "";
	char missing[128] = "";
	char found_str[128] = "";
	long long last_log = -100000;
	int have_parts = 0, nparts = 0;
	int found[N_REQUIRED];
	int ready = 0, model_mismatch = 0, model_ok = 0, bad_model = 0;
	int setup_err = 0, early_timeout_set = 0;
	char orig_timeout[32] = "", orig_ms[32];
	char fatal[512];

	clock_gettime(CLOCK_MONOTONIC, &t_start);
	mkdir("/dev", 0755);
	if (access("/dev/kmsg", F_OK) != 0)
		mknod("/dev/kmsg", S_IFCHR | 0600, makedev(1, 11));
	kmsg_fd = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
	if (access("/dev/console", F_OK) != 0)
		mknod("/dev/console", S_IFCHR | 0600, makedev(5, 1));
	con_fd = open("/dev/console", O_WRONLY | O_CLOEXEC | O_NOCTTY);
	msg("starting: load modules, wait for NVMe partitions, then exec Android init");

	/* Mount sysfs before loading modules so the NVMe timeout can be shortened
	 * for the initial probe/first-read recovery only. */
	mkdir(WAIT_SYS, 0755);
	if (mount("sysfs", WAIT_SYS, "sysfs", 0, NULL) != 0) {
		msg("SETUP_FAIL: mount sysfs at %s failed errno=%d", WAIT_SYS, errno);
		setup_err = 1;
	}

	if (!setup_err) {
		if (read_file(IO_TIMEOUT_PATH, orig_timeout, sizeof(orig_timeout)) > 0 &&
		    timeout_ms(orig_timeout, orig_ms, sizeof(orig_ms)) == 0) {
			if (write_str_file(IO_TIMEOUT_PATH, EARLY_IO_TIMEOUT_S) == 0) {
				early_timeout_set = 1;
				msg("boot-only nvme_core.io_timeout %s -> %s s (will restore after READY)",
				    orig_timeout, EARLY_IO_TIMEOUT_S);
			} else {
				msg("SETUP_WARN: could not set early io_timeout errno=%d (continuing with %s s)",
				    errno, orig_timeout);
			}
		} else {
			msg("SETUP_WARN: %s unavailable; continuing with built-in timeout", IO_TIMEOUT_PATH);
		}
	}

	mf = fopen("/lib/modules/modules.load", "r");
	if (!mf)
		mf = fopen("/modules.load", "r");
	if (!mf) {
		msg("SETUP_FAIL: modules.load not found");
		setup_err = 1;
	} else {
		char line[256];
		while (fgets(line, sizeof(line), mf) && nmods < MAX_MODULES) {
			char *p = line;
			char *e;
			while (*p == ' ' || *p == '\t')
				p++;
			e = p + strlen(p);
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
	}
	if (!setup_err) {
		msg("loading %d vendor modules", nmods);
		for (pass = 0; pass < 3; pass++) {
			int progress = 0;
			for (i = 0; i < nmods; i++) {
				if (mods[i][0] == 0)
					continue;
				if (load_one(mods[i]) == 0) {
					mods[i][0] = 0;
					ok++;
					progress++;
				}
			}
			if (!progress)
				break;
		}
		for (i = 0; i < nmods; i++)
			if (mods[i][0] != 0)
				fail++;
		msg("modules loaded ok=%d fail=%d at t=%lldms", ok, fail, now_ms());
		if (fail > 0)
			msg("SETUP_WARN: %d module(s) failed to load (continuing; readiness is still verified)", fail);
	}

	if (setup_err) {
		snprintf(fatal, sizeof(fatal), "setup error (module list or sysfs mount); state=%s", state);
		fatal_reboot(fatal);
		return 1;
	}

	/* Wait up to 150 s: quick when the first read is clean, ~8 s when the
	 * controller hits CSTS.CFS and recovers via the 2 s boot-only timeout +
	 * reset (or up to 36 s if the early timeout could not be applied). */
	for (i = 0; i < 1500; i++) {
		int st = read_file(WAIT_SYS "/class/nvme/nvme0/state", state, sizeof(state));
		if (st < 0)
			strcpy(state, "(missing)");

		/* The model attribute is only meaningful once the controller is live;
		 * reads during early/connecting states can return garbage. Require
		 * several consecutive live mismatches before declaring a wrong drive. */
		if (strcmp(state, "live") == 0 && !model_ok) {
			char mtmp[128] = "";
			if (read_file(WAIT_SYS "/class/nvme/nvme0/model", mtmp, sizeof(mtmp)) > 0 &&
			    mtmp[0] != 0) {
				if (strcmp(mtmp, EXPECTED_MODEL) == 0) {
					strncpy(model, mtmp, sizeof(model) - 1);
					model[sizeof(model) - 1] = 0;
					model_ok = 1;
					bad_model = 0;
				} else {
					if (strcmp(model, mtmp) != 0) {
						strncpy(model, mtmp, sizeof(model) - 1);
						model[sizeof(model) - 1] = 0;
						bad_model = 0;
					}
					if (++bad_model >= 5) {
						model_mismatch = 1;
						break;
					}
				}
			}
		}

		nparts = scan_partitions(found, missing, sizeof(missing),
					 found_str, sizeof(found_str));
		have_parts = (nparts >= 0);
		for (st = 0; st < N_REQUIRED; st++) {
			if (!found[st]) {
				have_parts = 0;
				break;
			}
		}

		if (strcmp(state, last_state) != 0) {
			msg("t=%lldms nvme0.state=%s parts=%d found=[%s] missing=[%s]",
			    now_ms(), state, nparts, found_str, missing);
			strcpy(last_state, state);
			last_log = now_ms();
		} else if (now_ms() - last_log >= 5000) {
			msg("t=%lldms waiting nvme0.state=%s parts=%d found=[%s] missing=[%s]",
			    now_ms(), state, nparts, found_str, missing);
			last_log = now_ms();
		}
		if (have_parts && strcmp(state, "live") == 0 && model_ok) {
			ready = 1;
			break;
		}
		usleep(100 * 1000);
	}

	if (!ready) {
		if (model_mismatch) {
			snprintf(fatal, sizeof(fatal),
				 "unexpected NVMe model [%s], expected [%s]",
				 model, EXPECTED_MODEL);
		} else if (strcmp(state, "(missing)") == 0 && nparts <= 0) {
			snprintf(fatal, sizeof(fatal),
				 "NVMe controller nvme0 never appeared after %lldms (SSD missing, not powered, or driver not loaded)",
				 now_ms());
		} else {
			snprintf(fatal, sizeof(fatal),
				 "readiness timeout after %lldms: state=%s parts=%d missing=[%s] model=[%s] (controller recovery failed or partition discovery incomplete)",
				 now_ms(), state, nparts, missing, model);
		}
		fatal_reboot(fatal);
		return 1;
	}

	msg("t=%lldms READY state=%s parts=%d found=[%s] model=[%s]; exec Android init",
	    now_ms(), state, nparts, found_str, model);

	if (early_timeout_set && restore_runtime_timeout(orig_timeout) != 0) {
		fatal_reboot("could not verify runtime NVMe module and block queue timeouts");
		return 1;
	}

	umount2(WAIT_SYS, MNT_DETACH);
	rmdir(WAIT_SYS);

	{
		/* Fork a short-lived root helper to enable ADB over TCP and load the
		 * AIC8800 Wi-Fi driver once Android has finished booting. */
		pid_t hp = fork();
		if (hp == 0) {
			post_boot_helper();
			_exit(0);
		} else if (hp > 0) {
			msg("started post-boot helper pid=%d", (int)hp);
		} else {
			msg("warning: could not fork post-boot helper errno=%d", errno);
		}
	}

	{
		/* Never include "/init": that is this wrapper and would restart the
		 * whole wait cycle as PID 1. The log fds are O_CLOEXEC, so they close
		 * automatically on a successful exec and stay usable if exec fails. */
		const char *cands[] = { "/system/bin/init", "/init.android", NULL };
		int c;
		for (c = 0; cands[c]; c++) {
			argv[0] = (char *)cands[c];
			execv(cands[c], argv);
			msg("exec %s failed errno=%d", cands[c], errno);
		}
	}
	fatal_reboot("exec of Android init failed (/system/bin/init and /init.android)");
	return 1;
}
