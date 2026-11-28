// SPDX-License-Identifier: GPL-2.0-or-later
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/watchdog.h>
#include <sched.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(void)
{
    cpu_set_t allowed, one;
    int timeout = 45;

    if (sched_getaffinity(0, sizeof allowed, &allowed) < 0) {
        perror("watchdog affinity");
        return 1;
    }
    int fd = open("/dev/watchdog0", O_WRONLY | O_CLOEXEC);
    if (fd < 0) {
        perror("open watchdog0");
        return 1;
    }
    if (ioctl(fd, WDIOC_SETTIMEOUT, &timeout) < 0) {
        perror("set watchdog timeout");
        if (write(fd, "V", 1) < 0)
            perror("disarm watchdog");
        return 1;
    }
    fprintf(stderr, "Hardware watchdog armed, timeout %d seconds\n", timeout);
    for (;;) {
        // 每轮在所有可用核上实际获得调度，再喂硬件狗。
        for (int cpu = 0; cpu < CPU_SETSIZE; cpu++) {
            if (!CPU_ISSET(cpu, &allowed))
                continue;
            CPU_ZERO(&one);
            CPU_SET(cpu, &one);
            if (sched_setaffinity(0, sizeof one, &one) < 0 && errno != EINVAL) {
                perror("watchdog CPU health check");
                return 1;
            }
        }
        if (ioctl(fd, WDIOC_KEEPALIVE, 0) < 0) {
            perror("feed watchdog");
            return 1;
        }
        sleep(4);
    }
}
