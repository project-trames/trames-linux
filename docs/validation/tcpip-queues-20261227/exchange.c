// SPDX-License-Identifier: GPL-3.0-or-later
// Bidirectional TCP on one listener in two independent Hosted KVM processes.
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/tcp.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

enum { FLOWS = 8, SIZE = 32779, ROUNDS = 128, SRC = 35000, DST = 34000 };
static int family, server;
static pthread_barrier_t halfway;
struct flow {
    int fd;
    unsigned index;
};

static void check(int ok, const char *what) {
    if (!ok) {
        fprintf(stderr, "%s failed\n", what);
        _exit(1);
    }
}

static int endpoint(unsigned id, unsigned port) {
    int fd = socket(family, SOCK_STREAM, 0);
    check(fd >= 0, "socket");
    if (family == AF_INET) {
        struct sockaddr_in v4 = {
            .sin_family = AF_INET, .sin_port = htons(port),
            .sin_addr.s_addr = htonl(0x0a000000u + id),
        };
        check(!bind(fd, (void *)&v4, sizeof(v4)), "bind IPv4");
        if (!server) {
            v4.sin_addr.s_addr = htonl(0x0a000003u);
            v4.sin_port = htons(DST);
            check(!connect(fd, (void *)&v4, sizeof(v4)), "connect IPv4");
        }
    } else {
        struct sockaddr_in6 v6 = {.sin6_family = AF_INET6, .sin6_port = htons(port)};
        v6.sin6_addr.s6_addr[0] = 0xfd;
        v6.sin6_addr.s6_addr[15] = id;
        check(!bind(fd, (void *)&v6, sizeof(v6)), "bind IPv6");
        if (!server) {
            v6.sin6_addr.s6_addr[15] = 3;
            v6.sin6_port = htons(DST);
            check(!connect(fd, (void *)&v6, sizeof(v6)), "connect IPv6");
        }
    }
    return fd;
}

static void transfer(int fd, int sending, uint8_t *data, size_t left) {
    while (left) {
        ssize_t n = sending ? send(fd, data, left, MSG_NOSIGNAL) : recv(fd, data, left, 0);
        if (n < 0 && errno == EINTR)
            continue;
        check(n > 0, sending ? "send" : "recv");
        data += n;
        left -= n;
    }
}

static void rendezvous(void) {
    int result = pthread_barrier_wait(&halfway);
    check(result == 0 || result == PTHREAD_BARRIER_SERIAL_THREAD, "barrier");
}

static void *exchange(void *arg) {
    struct flow *flow = arg;
    int fd = flow->fd, one = 1;
    check(!setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one)), "TCP_NODELAY");
    uint8_t expected[SIZE], actual[SIZE];
    for (unsigned round = 0; round < ROUNDS; ++round) {
        for (unsigned i = 0; i < SIZE; ++i)
            expected[i] = (uint8_t)(flow->index * 71 + round * 17 + i * 3 + (i >> 8));
        if (!server)
            transfer(fd, 1, expected, SIZE);
        transfer(fd, 0, actual, SIZE);
        if (!server)
            for (unsigned i = 0; i < SIZE; ++i)
                actual[i] ^= 0x93;
        check(!memcmp(expected, actual, SIZE), "stream contents");
        if (server) {
            for (unsigned i = 0; i < SIZE; ++i)
                actual[i] ^= 0x93;
            transfer(fd, 1, actual, SIZE);
        }
        if (round + 1 == ROUNDS / 2) {
            struct tcp_info info = {0};
            socklen_t n = sizeof(info);
            check(!getsockopt(fd, IPPROTO_TCP, TCP_INFO, &info, &n), "TCP_INFO");
            check(n > 0 && info.tcpi_state == TCP_ESTABLISHED, "established");
            // Keep every flow open until the host has counted the live streams.
            rendezvous();
            rendezvous();
        }
    }
    if (!server)
        check(!shutdown(fd, SHUT_WR), "client shutdown");
    check(recv(fd, actual, 1, 0) == 0, "end of stream");
    if (server)
        check(!shutdown(fd, SHUT_WR), "server shutdown");
    close(fd);
    return NULL;
}

int main(int argc, char **argv) {
    check(argc == 3 && (!strcmp(argv[1], "server") || !strcmp(argv[1], "client")) &&
          (!strcmp(argv[2], "4") || !strcmp(argv[2], "6")), "role and IP version");
    server = !strcmp(argv[1], "server");
    family = !strcmp(argv[2], "4") ? AF_INET : AF_INET6;
    int listener = -1;
    if (server) {
        listener = endpoint(3, DST);
        check(!listen(listener, 32), "listen");
        puts("listening");
        fflush(stdout);
    }
    check(!pthread_barrier_init(&halfway, NULL, FLOWS + 1), "barrier init");
    struct flow flows[FLOWS];
    pthread_t threads[FLOWS];
    unsigned seen = 0;
    for (unsigned i = 0; i < FLOWS; ++i) {
        int fd;
        unsigned index = i;
        if (server) {
            union { struct sockaddr_in v4; struct sockaddr_in6 v6; } peer;
            socklen_t len = sizeof(peer);
            fd = accept(listener, (void *)&peer, &len);
            check(fd >= 0, "accept");
            index = ntohs(family == AF_INET ? peer.v4.sin_port : peer.v6.sin6_port) - SRC;
        } else {
            fd = endpoint(2, SRC + i);
        }
        check(index < FLOWS && !(seen & (1u << index)), "unique port");
        seen |= 1u << index;
        flows[i] = (struct flow){fd, index};
        check(!pthread_create(&threads[i], NULL, exchange, &flows[i]), "pthread_create");
    }
    rendezvous();
    puts("halfway");
    fflush(stdout);
    check(getchar() == 'g', "host acknowledgement");
    rendezvous();
    for (int i = 0; i < FLOWS; ++i)
        check(!pthread_join(threads[i], NULL), "pthread_join");
    if (server)
        close(listener);
    printf("%s IPv%s verified %d\n", argv[1], argv[2], FLOWS * SIZE * ROUNDS);
    return 0;
}
