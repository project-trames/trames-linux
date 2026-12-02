# 4 KiB memory and paired performance acceptance

The original application and library instructions are the inputs to both native
Linux and Trames. The acceptance controller is external to the product. No guest
instruction patch, runtime source scan, per-instruction counter, coordinator or
resource service thread is part of this work.

## Core memory gate

`tests/acceptance/validate-memory.py` builds one static original ELF with every
LOAD segment aligned to 4096 bytes and checks the ELF program headers. It requires
an actual Linux 4096-byte host page size. Its deliberately 4 KiB-only addresses
have an offset of 4096 within both 16 KiB and 64 KiB boundaries.

The 11 native references cover geometry/zero-fill, independent protection,
unmap/replacement, adjacent file owners/aliases, file offsets/private COW,
EOF/truncate/grow/SIGBUS, discard/remap, fork COW, concurrent permission faults,
bounded retirement and exec/CLOEXEC. The same original ELF runs through SMCCC
and MMIO with one, two and four workers: **77 cells** including native references.
Signals check the original fault address and code. Expected faults use
sigsetjmp/siglongjmp, so this also catches artificial signal-depth limits.

```sh
python3 tests/acceptance/validate-memory.py --native-only --output /new/native
python3 tests/acceptance/validate-memory.py \
  --runner /frozen/trames --receipt /frozen/build.json --output /new/kvm
```

Hosted Linux CI checks the native reference. The labelled KVM workflow requires
all 77 cells; a missing KVM or an unsupported host page size fails the gate.
The Vulkan/KVM buffer test additionally places code and data at 4 KiB-only
addresses with independent read-only sentinel pages around the imported range.
Its software-driver result does not qualify physical GPU operation.

## Original backing ownership

The VFS retains the physical file descriptor, local window offset and original
byte ownership when publishing a mapped page. KVM uses that explicit capability
instead of trying to infer ownership from an arbitrary pointer. SharedFile
logical truncate zeros bytes/updates EOF without shrinking retained physical
storage. Native FD consumers retain their no-physical-shrink obligation; the
new constructor states that requirement as an unsafe Rust contract.

Foreign files and composite sparse windows do not acquire this capability.
Distant single windows retain their actual inode and local file offset. Opaque
FD exports still require the existing grow/shrink seals. The original page guard
domain and device synchronization responsibility are unchanged. Admission does
not add an fstat, FD duplication, lock or barrier to each guest byte access.

Pending architectural maintenance belongs to the EL1 mailbox after publication.
An interruption before its acknowledgement must carry those flags to the next
restore. The stopped-root checkpoint now preserves them, including permission
revocations. Normal completed syscall entry still uses the existing path.

## Canonical anonymous blocks and cached roots

The production worker may use a 2 MiB stage-1 block only for an already admitted,
uniform private RW anonymous range. Runtime owns the canonical allocation and
records its COW generation at admission. A later fork, partial protection/unmap,
quota or userfault transition withdraws eligibility; the stopped worker clears
the block and retries through ordinary 4 KiB leaves. Installing a block touches
no guest bytes and consumes no residency for untouched pages. File/shared/code
mappings and per-page publication requirements retain their existing path.

Range admission precedes the ordinary operand check, which can otherwise create
a separate canonical page and exclude the range. Cached roots retain weak page
and range owners. Runtime's mapping/COW/source-retirement token and interval
journal drive revalidation before reentry, including expired owners. Returning
to an unchanged root does not scan its whole working set. Dirty epoch publication
and ASID/TLB maintenance remain in the existing stopped-worker contract.

On ARM64 kernels with `KVM_CAP_COUNTER_OFFSET`, every VM fixes its counter offset
to zero before creating vCPUs. Guest CNTVCT/CNTFRQ then share the host sample
used by Runtime's vDSO. Unsupported kernels keep the original SVC fallback.
No application instructions, syscall sites or libraries are patched.

## Paired performance gate

Run the clock gate before collecting timings; it is also required by the
performance workflow:

```sh
python3 scripts/validate-clock.py \
  --runner /frozen/trames --receipt /frozen/build.json --output /new/clock
python3 scripts/validate-clock.py --audit --output /new/clock
python3 tests/acceptance/benchmark.py \
  --runner /frozen/trames --receipt /frozen/build.json --output /new/baseline
python3 tests/acceptance/benchmark.py --audit --output /new/baseline
```

The clock gate observes native Linux and both KVM transports at one/four CPUs
concurrently for 45 seconds. It brackets realtime reads with monotonic reads to
exclude call preemption, rejects forward/backward offset steps above 1 ms, and
checks freshly written inode timestamps against a later raw realtime syscall.
It retains the original static ELF, source/controller hashes, build receipt,
commands, transcripts and independent audit. This is a scoped measurement gate,
not a guarantee that CLOCK_REALTIME is monotonic or that NTP never steps.

For Lima 2.2.x test VMs with active, synchronized systemd-timesyncd, run inside
the VM once:

```sh
sudo sh scripts/configure-lima-clock.sh --apply
sh scripts/configure-lima-clock.sh --check
```

The persistent systemd drop-in removes only CAP_SYS_TIME from lima-guestagent.
NTP continues owning the VM clock; the agent's other services remain active.
The installer checks that NTP is synchronized first and is idempotent. Lima may
log denied SyncTime calls; these remain visible. Do not disable the entire agent
or suppress make warnings. Run the clock gate again after suspend/resume or any
clock-service change. Rollback removes only
`/etc/systemd/system/lima-guestagent.service.d/90-trames-clock.conf`, followed by
`systemctl daemon-reload` and `systemctl restart lima-guestagent.service`.
[The measured fix and limits](../validation/clock-consistency-20261126.md) retain
native controls and the original warning.

The default schedule covers 13 workloads at one, two and four workers, with
native Linux plus both KVM transports. Each configuration has a native
correctness calibration, a separate KVM warmup and five measured samples per
lane. The seeded schedule interleaves native and KVM samples. It retains
**585 measured samples and 117 calibration/warmup executions**. Native and KVM
have the same CPU affinity per worker count. Pipe/socket/futex cases use two
communicating application threads even at one execution CPU.

Workloads cover dependent integer computation, prefaulted 8 MiB arrays per
thread, raw getpid, cached 4 KiB file I/O, pipe/socket roundtrips, futex handoff,
mmap/protection/unmap, fork COW, fork/exec, timed idle, original make/GCC builds
and original Node worker threads. Native and KVM run the same work, binaries,
libraries and Node scripts. Compiler objects and workload checksums must match
the native calibration before timings are accepted. Mutable outputs are cleaned
between cases; immutable input hashes are checked after the complete run.

Each result retains the command, controlled environment, stdout/stderr hashes,
actual workload/iterations/checksum and raw timing/resource data. Source/build
receipts bind the runner. Installed tools, dependencies, compiler versions,
fixture sources, controller, actual host/kernel/page size and affinity are bound
in inputs.json. An independent audit rejects incomplete schedules, changed logs,
changed sample metadata, failed executions and differing results.

Two clocks answer different questions:

- `work_ns` is the original application's monotonic measurement. Setup and RAM
  prefault occur before that region. Worker-local KVM translations can still be
  admitted on first use inside the region; this is a real execution cost.
- `wall_ns` includes process/session startup, loading, setup and shutdown. An
  external pidfd observer notices exit without subprocess polling quantization.

External wait4 records CPU time, context switches and page faults, including
descendants reaped by their parents. The 250 ms RSS/PSS process-tree snapshots
can miss short peaks; summed RSS counts shared mappings more than once. wait4
maxrss is the largest single process, not a simultaneous sum of all children.
PSS is reported only for complete snapshots. The observer runs on a spare CPU
when available and can still perturb measured workloads through OS sampling.

Host page caches are retained. Separate process warmups do not establish a cold
page-cache measurement or eliminate application JIT startup. Inner workload and
total wall time distributions are reported separately. This is a scoped host
baseline, not a universal near-native speed guarantee. Bare-metal ARM64, combined
KVM/accelerated-GPU hardware and amd64 need their own receipts and measurements.
KVM exits and ioctl counts require a **separate traced diagnostic**, excluded
from the primary timing distribution.

## Product release boundary

Core memory success is not complete product 4 KiB qualification. Release still
requires same-host KVM plus accelerated graphics, image/FD/fence import/export,
device alignment and fallbacks, physical PCM recovery/clocks, A/V synchronization
and hardware video. Missing hardware remains an explicit pending gate.

## Comparing an execution-backend change

The benchmark also accepts `--baseline-runner` and `--baseline-receipt` alongside
its candidate runner/receipt. Both are checked before measurement. Each round
shuffles native, baseline SMCCC/MMIO and candidate SMCCC/MMIO under the same
work, input hashes and affinity. Reports retain ratios to native plus matched
candidate/baseline work and wall ratios. Calibrations/warmups remain excluded.

The first retained comparison is [vCPU timer reuse](../validation/kvm-timer-reuse-20261126.md).
Its six-workload sequential data remains separate from the interleaved micro
comparison and from traced diagnostics. Reporting/audit changes derive results
from raw samples and do not trigger benchmark or hardware reexecution.

## KVM publication and profiling boundaries

KVM retains a checked write set per stopped address-space root, using the same
Runtime publication words/allocation epochs as HVF. Mapping generations refresh
membership; joined epochs re-publish before reentry; cold writable exports mark
new bindings before hardware stores. Ordinary private Page metadata stays compact.
No per-execute page scan, instruction rewriting or new resource thread is needed.

Sampling a nested KVM process also needs an explicit host/guest report scope.
Host-only rows can account for a small fraction of the recorded distribution.
An address at a hypercall return can include transition attribution or sampling
skid; it cannot establish that instruction's latency or a bare-metal ceiling.
See the [complete cohort and diagnostics](../validation/kvm-joined-writes-20261126.md).
