# Release QA checkpoint — 2026-12-02

Paired Runtime: `e5287cff37e8e0c6ae50ccd20869e38dfbd928d5`. This commit integrates the reviewed isolated KVM
candidate: mapping journal deltas, retained-root versions, bounded weak leaf
metadata, coalesced zeroed retirement batches, page-scoped hardware byte loans,
and sparse write-publication refresh. Raw auto memory receives the host provider;
explicit programs receive the selected guest login environment and still honor
explicit environment/cwd overrides. Conditional FP-control restores preserve the
complete bank; no qualified performance benefit is claimed for that detail.

Validation: 33 library + 8 hardware + 1 GPU checks on real ARM64 KVM/4KiB pages
passed. Coverage includes unchanged root return, edits to inactive roots, bounded
working sets, zeroed pressure reuse, overlapping whole/page loans, actual native
neighbor execution during a page loan, and sparse write-token refresh. Login
variables and explicit overrides passed two smoke checks. Runtime pin and product
boundary checks passed after integration; source files match the tested snapshot.

Original code-server parent/child handshake passed the unchanged ten-second
allowance (latest about 6.45s). Browser file open/reopen/disk edit passed, but
terminal execution still failed. Standalone original shell-environment and
node-pty one-shot/interactive probes passed; this is not full VS Code acceptance.
The openat2 InRoot race, final performance qualification and complete QA remain
pending. No guest instructions, original application timeouts or identity files
were patched to obtain a pass. Rejected software-JIT cache expansions are absent.
