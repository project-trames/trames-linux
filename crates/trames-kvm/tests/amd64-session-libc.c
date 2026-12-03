/* SPDX-License-Identifier: GPL-3.0-or-later */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

static __thread int thread_value = 11;
static int channel[2];

static void native_filter(void) {
    struct instruction { unsigned short code; unsigned char yes, no; unsigned value; };
    struct instruction instructions[] = {
        { 0x20, 0, 0, 4 }, { 0x15, 1, 0, 0xc000003e }, { 0x06, 0, 0, 0x80000000 },
        { 0x20, 0, 0, 0 }, { 0x15, 0, 3, SYS_fstat }, { 0x20, 0, 0, 16 },
        { 0x15, 0, 1, 0xfffffff0 }, { 0x06, 0, 0, 0x00050000 | ERANGE },
        { 0x06, 0, 0, 0x7fff0000 },
    };
    struct { unsigned short count; struct instruction *instructions; } program = { 9, instructions };
    if (prctl(PR_SET_NO_NEW_PRIVS, 1UL, 0UL, 0UL, 0UL) != 0
        || syscall(SYS_seccomp, 1, 0, &program) != 0) _exit(117);
}

static void check(int ok, int code) {
    if (!ok) {
        dprintf(2, "libc check %d errno=%d\n", code, errno);
        _exit(code);
    }
}

static void *writer(void *argument) {
    check(argument == (void *)0x1234 && thread_value == 11, 91);
    thread_value = 22;
    errno = EDOM;
    struct timespec delay = { .tv_nsec = 2000000 };
    check(nanosleep(&delay, NULL) == 0, 92);
    const struct iovec parts[] = { { "thread", 6 }, { "-io", 3 } };
    check(writev(channel[1], parts, 2) == 9, 93);
    check(thread_value == 22 && errno == EDOM, 94);
    return (void *)0x5678;
}

int main(void) {
    check(getpid() == 1 && thread_value == 11, 95);
    struct utsname uts;
    check(uname(&uts) == 0 && strcmp(uts.machine, "x86_64") == 0, 96);
    check(pipe(channel) == 0, 97);
    pthread_t thread;
    errno = E2BIG;
    check(pthread_create(&thread, NULL, writer, (void *)0x1234) == 0, 98);
    char first[6], second[3];
    const struct iovec parts[] = { { first, sizeof first }, { second, sizeof second } };
    check(readv(channel[0], parts, 2) == 9, 99);
    check(memcmp(first, "thread", 6) == 0 && memcmp(second, "-io", 3) == 0, 100);
    void *value;
    check(pthread_join(thread, &value) == 0 && value == (void *)0x5678, 101);
    check(thread_value == 11 && errno == E2BIG, 102);
    struct pollfd poll = { channel[0], POLLIN, 0 };
    const struct timespec zero = { 0, 0 };
    check(ppoll(&poll, 1, &zero, NULL) == 0, 103);
    check(close(channel[0]) == 0 && close(channel[1]) == 0, 104);

    native_filter();

    int fd = open("/libc-data", O_CREAT | O_TRUNC | O_RDWR, 0600);
    check(fd >= 0, 105);
    check(write(fd, "original", 8) == 8, 106);
    char bytes[8];
    check(pread(fd, bytes, 8, 0) == 8 && memcmp(bytes, "original", 8) == 0, 107);
    struct stat status;
    check(fstat(fd, &status) == 0 && status.st_size == 8, 108);
    check(syscall(SYS_fstat, 0xfffffff0L, &status) == -1 && errno == ERANGE, 118);
    struct iovec invalid = { (void *)((uintptr_t)bytes | UINT64_C(0xab00000000000000)), 8 };
    check(writev(fd, &invalid, 1) == -1 && errno == EFAULT, 109);
    check(fstat(fd, &status) == 0 && status.st_size == 8, 110);
    check(close(fd) == 0, 111);

    char *page = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    check(page != MAP_FAILED, 112);
    page[0] = 42;
    check(mprotect(page, 4096, PROT_READ) == 0 && page[0] == 42, 113);
    check(mprotect(page, 4096, PROT_READ | PROT_WRITE) == 0, 114);
    check(munmap(page, 4096) == 0, 115);
    check(puts("libc-amd64 ok") >= 0, 116);
    return 0;
}
