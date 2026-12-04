# amd64 shared syscall acceptance, 2026-12-04

Runtime `6faf3b54` contains the 75 shared syscall adapters and the accepted
scheduling query repair. Its production sources are identical to the KVM-tested
`d53096fe`; the later commit adds validation records only.

The static fixture covers file operations, SysV/POSIX IPC, legacy AIO,
scheduling, process-memory transfer, NUMA policy, shared memory, new mount
interfaces, BPF, perf, keys and Landlock. The 1- and 4-vCPU KVM runs exercised
all 75 entries with resource-effect assertions and selected error paths. The
same ELF's 49 safe native checks ran under a private IPC namespace. Privileged
namespace/security/policy checks and sync were guest-only. This is targeted
acceptance, not a complete gVisor run or complete syscall semantics.

[Runtime report and remaining syscall/disabled-test lists](../../runtime/docs/validation/amd64-shared-syscalls-20261204.md)
contains the raw logs, original hashes and source audit. The
[final build record](amd64-shared-syscalls-20261204/build-final.json) proves that
the final source checkout and harness build reproduce the exact PVE-tested
runner and ELF SHA-256 values. The initial fixture needed an empty-VFS /tmp
setup; subsequent hardware acceptance exposed and repaired the older shared
sched_rr_get_interval ENOSYS path.

Build on the development Mac with:

```sh
CARGO_TARGET_DIR=/path/to/cache python3 scripts/build-amd64-shared-syscalls.py \
  --out /path/to/output --llvm-ar /path/to/llvm-ar \
  --musl-include /path/to/musl/include --musl-lib /path/to/musl/lib
```

Run `shared.elf native` inside a disposable IPC namespace for the native
subset. Run `TRAMES_TEST_CPUS=1` (then `4`) with
`amd64-shared-syscalls shared.elf` on the matching amd64 KVM host. The acceptance
used sequential systemd services with Nice=10, CPUQuota=100%, MemoryMax=512M,
MemorySwapMax=0 and a 120-second service timeout. Final KVM runs used under
5 MiB host memory and 0.14 seconds each; post-run memory PSI was zero with no
failed or remaining test services.

The pre-existing paused video example/build-script changes are not part of
this harness commit.
