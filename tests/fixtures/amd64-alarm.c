// SPDX-License-Identifier: GPL-3.0-or-later
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

static volatile sig_atomic_t delivered;
static void handler(int signal) { assert(signal == SIGALRM); delivered++; }
static void arm(long seconds, long micros, long interval) {
    struct itimerval timer = {.it_interval = {interval, 0}, .it_value = {seconds, micros}};
    assert(setitimer(ITIMER_REAL, &timer, NULL) == 0);
}
int main(void) {
    assert(alarm(0) == 0);
    assert(syscall(SYS_alarm, 0x100000007ULL) == 0);
    assert(alarm(0) == 7);
    arm(1, 250000, 0); assert(alarm(0) == 1);
    arm(1, 750000, 0); assert(alarm(0) == 2);
    arm(0, 250000, 0); assert(alarm(0) == 1);
    arm(30, 0, 5); assert(alarm(7) == 30);
    struct itimerval timer;
    assert(getitimer(ITIMER_REAL, &timer) == 0);
    assert(timer.it_interval.tv_sec == 0 && timer.it_interval.tv_usec == 0);
    assert(timer.it_value.tv_sec >= 6 && timer.it_value.tv_sec <= 7);
    assert(alarm(0) == 7 && alarm(0) == 0);
    // xterm probes /dev/tty between alarm(2) and alarm(0). Successful alarm
    // calls must leave libc errno intact after the expected ENXIO from open.
    assert(alarm(2) == 0);
    errno = 0; assert(open("/dev/tty", O_RDWR) == -1 && errno == ENXIO);
    assert(alarm(0) == 2 && errno == ENXIO);
    struct sigaction action = {.sa_handler = handler};
    sigemptyset(&action.sa_mask); assert(sigaction(SIGALRM, &action, NULL) == 0);
    assert(alarm(1) == 0);
    struct timespec before, now;
    assert(clock_gettime(CLOCK_MONOTONIC, &before) == 0);
    while (!delivered) {
        struct timespec delay = {0, 10000000};
        nanosleep(&delay, NULL);
        assert(clock_gettime(CLOCK_MONOTONIC, &now) == 0);
        assert(now.tv_sec - before.tv_sec < 5);
    }
    assert(delivered == 1 && alarm(0) == 0);
    puts("alarm: scalar-width rounding shared-itimer errno signal passed");
    return 0;
}
