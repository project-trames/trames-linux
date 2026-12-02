# KVM counter, anonymous mappings and cached roots — 2026-12-02

This batch uses the block API introduced in Runtime
`23fbc2a75343be6491774be5847b3c5744f69921`, followed by CI-only
portable test/notice cleanup `5c0f3ffe37e7a212368004a3c32abb1bd1f41f04`, with
optional canonical anonymous block leaves and journal-based cached-root
revalidation. The VM counter offset is fixed before vCPU creation when supported,
so Runtime can sample the same counter domain as guest vDSO code.

Both SMCCC and MMIO passed 36 real ARM64 Linux KVM library tests, including
cross-vCPU/recreated-VM counters, real writes to unwrapped anonymous pages,
sparse residency, preexisting/subsequent forks, 4 KiB protection revocation,
neighbouring host borrows, inactive-root discard/replacement and ASID retirement.

Core memory and original application qualification, frozen binaries, source hashes,
attempts and remaining failures are retained in the
[paired product report](https://github.com/project-trames/trames-ipad/blob/main/docs/validation/kvm-followup-20261202.md).
This batch is not whole-product GPU/audio/video or a complete release matrix.
