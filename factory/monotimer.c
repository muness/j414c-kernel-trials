// SPDX-License-Identifier: MIT
/*
 * monotimer: time limits on CLOCK_MONOTONIC, which does not advance while the machine is
 * suspended, so a trial that suspends on purpose is not charged for the time it slept.
 *
 *   monotimer <seconds> <kill-after> -- <command> [args...]
 *       Run the command in its own session. At <seconds> of monotonic time send SIGTERM to its
 *       process group, <kill-after> seconds later SIGKILL, and wait <kill-after> more.
 *       Exit status: the command's (128+signal when a signal ended it on its own); 124 when the
 *       limit was reached and SIGTERM ended it; 137 when SIGKILL was needed; 125 when it still had
 *       not exited after SIGKILL (stuck in the kernel; it is left behind); 126/127 when it could
 *       not be started.
 *   monotimer <seconds>
 *       Sleep <seconds> of monotonic time (absolute deadline, so signals do not stretch it).
 *   monotimer now
 *       Print CLOCK_MONOTONIC in seconds with millisecond resolution.
 * Seconds may be fractional. Touches nothing but its child.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <sys/timerfd.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

static struct timespec deadline(double seconds)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	t.tv_sec += (time_t)seconds;
	t.tv_nsec += (long)((seconds - (time_t)seconds) * 1e9);
	if (t.tv_nsec >= 1000000000L) {
		t.tv_sec++;
		t.tv_nsec -= 1000000000L;
	}
	return t;
}

static int parse(const char *s, double *v)
{
	char *end;

	errno = 0;
	*v = strtod(s, &end);
	return !errno && end != s && !*end && *v >= 0 && *v < 1e7;
}

/* Wait for the child until the absolute monotonic time @until. 1 when it exited. */
static int wait_until(int pidfd, pid_t pid, struct timespec until, int *status)
{
	int tfd = timerfd_create(CLOCK_MONOTONIC, TFD_CLOEXEC);
	struct itimerspec its = { .it_value = until };

	if (tfd < 0 || timerfd_settime(tfd, TFD_TIMER_ABSTIME, &its, NULL)) {
		perror("monotimer: timerfd");
		exit(125);
	}
	for (;;) {
		struct pollfd p[2] = { { pidfd, POLLIN, 0 }, { tfd, POLLIN, 0 } };

		if (poll(p, 2, -1) < 0) {
			if (errno == EINTR)
				continue;
			perror("monotimer: poll");
			exit(125);
		}
		if (p[0].revents) {
			close(tfd);
			return waitpid(pid, status, 0) == pid;
		}
		if (p[1].revents) {
			close(tfd);
			return 0;
		}
	}
}

int main(int argc, char **argv)
{
	double limit, grace;
	int status = 0, pidfd;
	pid_t pid;

	if (argc == 2 && !strcmp(argv[1], "now")) {
		struct timespec t;

		clock_gettime(CLOCK_MONOTONIC, &t);
		printf("%lld.%03ld\n", (long long)t.tv_sec, t.tv_nsec / 1000000);
		return 0;
	}
	if (argc == 2 && parse(argv[1], &limit)) {
		struct timespec t = deadline(limit);

		while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &t, NULL) == EINTR)
			;
		return 0;
	}
	if (argc < 5 || !parse(argv[1], &limit) || !parse(argv[2], &grace) || strcmp(argv[3], "--")) {
		fprintf(stderr, "usage: monotimer <seconds> <kill-after> -- <command> [args...] | <seconds> | now\n");
		return 125;
	}
	struct timespec until = deadline(limit);

	pid = fork();
	if (pid < 0) {
		perror("monotimer: fork");
		return 125;
	}
	if (!pid) {
		setsid();
		execvp(argv[4], argv + 4);
		int e = errno;
		perror(argv[4]);
		_exit(e == ENOENT ? 127 : 126);
	}
	pidfd = syscall(SYS_pidfd_open, pid, 0);
	if (pidfd < 0) {
		perror("monotimer: pidfd_open");
		kill(-pid, SIGKILL);
		return 125;
	}
	if (wait_until(pidfd, pid, until, &status))
		return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
	fprintf(stderr, "monotimer: %s exceeded %g s of monotonic time; SIGTERM\n", argv[4], limit);
	kill(-pid, SIGTERM);
	kill(pid, SIGTERM);
	if (wait_until(pidfd, pid, deadline(grace), &status))
		return 124;
	fprintf(stderr, "monotimer: SIGKILL\n");
	kill(-pid, SIGKILL);
	kill(pid, SIGKILL);
	if (wait_until(pidfd, pid, deadline(grace), &status))
		return 137;
	fprintf(stderr, "monotimer: %s did not exit after SIGKILL\n", argv[4]);
	return 125;
}
