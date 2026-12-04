/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Inspect installed guest resources through ordinary libc/VFS reads. */
#include <stdio.h>
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file) return 1;
    unsigned char bytes[4096];
    size_t count;
    while ((count = fread(bytes, 1, sizeof(bytes), file)) != 0) {
        if (fwrite(bytes, 1, count, stdout) != count) return 1;
    }
    int failed = ferror(file);
    return fclose(file) != 0 || fflush(stdout) != 0 || failed;
}
