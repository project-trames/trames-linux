# KVM native boundary, 2026-12-03

Completed mailboxes identify whether the stopped guest already owns the
requested FPCR/FPSR. Two bits let the EL1 restore skip unchanged controls
without rereading them. Cold/asynchronous entries restore both; mapping-only
fault continuations preserve the bank. Guest SVC/native stub instructions,
full GPR/SIMD state, timer/signal lifetimes and worker ownership are unchanged.

Compared with `3cbcf7f`, both using Runtime `6b8513b4`, this structural cleanup
has no stable measured speedup in the available nested Lima/VZ ARM64 KVM:
full getpid SMCCC 34758.8 → 34882.2 ns; MMIO 44779.5 → 44867.8 ns. SVC-only
boundary is approximately 34/44 microseconds respectively. These are not bare
metal KVM numbers. Do not present instruction removal as a measured gain.

Validation: real KVM tests 37/37 per transport, including changed/unchanged and
cold FP controls; Apple and Linux all-targets Clippy/cfg checks; two transports
× 1/4 CPU signal/alternate-stack/autodisarm/counter/privileged integration;
16 Lavapipe compute/coherent/batch-template/headless-render cases; 32 gzip
checksum runs with baseline/candidate wall time effectively unchanged.
One existing test assertion was rewritten as contains_key for current Clippy;
this and the final assembly comment change do not change the measured path.

Corrected stale runtime-version.json to match the existing committed gitlink;
no shared Runtime source or dependency revision changed. Metadata-only product
rebuild/version smoke reuses passed execution checks. Raw samples, source and
binary hashes, exact commands, Context contention evidence and limitations
are in the [paired validation report](https://github.com/project-trames/trames-ipad/blob/main/docs/validation/hardware-boundary-20261203.md).
