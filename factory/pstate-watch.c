// SPDX-License-Identifier: MIT
/*
 * pstate-watch <outfile> -- <command> [args...]
 *
 * Runs the command and samples the PMGR's DRAM (dcs_ps) and fabric (fabric_ps) p-state words
 * from /sys/kernel/debug/apple-pmgr-misc-* every 100 ms: 5 samples before the command starts,
 * one every 100 ms while it runs, 5 after it exits. One line per sample, appended and flushed
 * as it is taken (fdatasync about once a second):
 *   <CLOCK_MONOTONIC s> <pre|run|post> dcs_ps=<raw> fabric_ps=<raw>
 * A missing or unreadable file is recorded as "absent". Exits with the command's status
 * (128+signal when it was killed). Needs root for debugfs; touches nothing else.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <glob.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static char dcs[512], fabric[512];
static FILE *out;
static int lines;

static void word(const char *path, char *buf, size_t len)
{
	int fd = path[0] ? open(path, O_RDONLY) : -1;
	ssize_t n = fd >= 0 ? read(fd, buf, len - 1) : -1;

	if (fd >= 0)
		close(fd);
	if (n <= 0) {
		strcpy(buf, "absent");
		return;
	}
	buf[n] = 0;
	buf[strcspn(buf, "\n")] = 0;
}

static void sample(const char *phase)
{
	struct timespec ts;
	char d[64], f[64];

	clock_gettime(CLOCK_MONOTONIC, &ts);
	word(dcs, d, sizeof(d));
	word(fabric, f, sizeof(f));
	fprintf(out, "%lld.%03ld %s dcs_ps=%s fabric_ps=%s\n", (long long)ts.tv_sec, ts.tv_nsec / 1000000,
		phase, d, f);
	fflush(out);
	if (++lines % 10 == 0)
		fdatasync(fileno(out));
}

static void tick(void)
{
	struct timespec t = { 0, 100 * 1000 * 1000 };

	while (nanosleep(&t, &t) && errno == EINTR)
		;
}

int main(int argc, char **argv)
{
	glob_t g;
	int status, i;
	pid_t pid;

	if (argc < 4 || strcmp(argv[2], "--")) {
		fprintf(stderr, "usage: pstate-watch <outfile> -- <command> [args...]\n");
		return 2;
	}
	out = fopen(argv[1], "a");
	if (!out) {
		perror(argv[1]);
		return 2;
	}
	if (!glob("/sys/kernel/debug/apple-pmgr-misc-*", 0, NULL, &g) && g.gl_pathc) {
		snprintf(dcs, sizeof(dcs), "%s/dcs_ps", g.gl_pathv[0]);
		snprintf(fabric, sizeof(fabric), "%s/fabric_ps", g.gl_pathv[0]);
		fprintf(out, "# %s (actual bits 7:4, desired bits 3:0)\n", g.gl_pathv[0]);
	} else {
		fprintf(out, "# no /sys/kernel/debug/apple-pmgr-misc-*\n");
	}
	fprintf(out, "# command:");
	for (i = 3; i < argc; i++)
		fprintf(out, " %s", argv[i]);
	fprintf(out, "\n");
	for (i = 0; i < 5; i++) {
		sample("pre");
		tick();
	}
	pid = fork();
	if (pid < 0) {
		perror("fork");
		return 2;
	}
	if (!pid) {
		execvp(argv[3], argv + 3);
		perror(argv[3]);
		_exit(127);
	}
	/* The command shares stdout/stderr; the sampler only writes <outfile>. */
	for (;;) {
		pid_t r = waitpid(pid, &status, WNOHANG);

		if (r == pid)
			break;
		if (r < 0 && errno != EINTR) {
			perror("waitpid");
			return 2;
		}
		sample("run");
		tick();
	}
	for (i = 0; i < 5; i++) {
		tick();
		sample("post");
	}
	fdatasync(fileno(out));
	fclose(out);
	return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}
