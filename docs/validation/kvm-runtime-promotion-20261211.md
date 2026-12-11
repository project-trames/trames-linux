# KVM promoted to the shared Runtime

2026-12-11. Linux main now references published Runtime
`0124827608e5f979a59870352cecec0515702f71`; runtime-version.json matches.
The old KVM workspace member moves completely into Runtime, with original
examples and fixtures. Runtime's report documents all 60 source identities,
57 byte-identical files and three necessary integration/compatibility changes.
This stage preserves the private page-table algorithms; shared KVM tables and
performance acceptance are the following Stage 2/3 work.

Builders now invoke KVM examples/tests through their owning Runtime manifest
and explicitly enable Session/Distro's amd64 dev features. Product and KVM
unit targets use separate owning-workspace invocations. Remaining product-only
workspace keys replace the old member; no CLI code or Linux policy moves into
the transport. The shared graph guard validates the actual product composition.

- amd64 Linux product all-target build and strict workspace/all-target Clippy
  pass. Product full cargo fmt check passes. The original eight relocated Python
  builder/guard scripts parse successfully.
- aarch64 Linux/musl product all-target strict Clippy cross-check passes. No
  aarch64 KVM machine was available; this is not ARM hardware validation.
- Actual Linux product unit tests: **14 passed, 4 existing GUI/XIM ignores**.
  Actual CLI integration tests: **3 passed** (doctor, invalid arguments and
  200KB binary stdin with separate stdout/stderr/status and literal argv).
  Doctor output verifies the exact Runtime commit above. Temporary child-path
  fixtures are removed after execution; no guest registry or installation is
  created for these tests.
- Shared Runtime validation: **3025 default Linux tests** with explicit failed-
  target retries, **4 compile-fail doc tests**, and **13 actual amd64 KVM hardware
  tests** pass. Apple full Runtime build, Windows final native workspace build,
  architecture guards, and strict Linux amd64/aarch64 Runtime Clippy pass.
  See runtime/docs/validation/kvm-v6-stage1-20261211.md for exact scope and logs.

The original unpublished video example and C fixture remain byte-identical at
their old product paths as WIP, excluded from the new Runtime. The session build
script retains its existing video WIP on top of only required path/dev-feature
relocation; that unrelated video change is not included in this commit. Original
bytes and patch hashes are retained privately. No hard reset, history rewrite,
new checkout, branch or third deployment was used.

The available node has four logical CPUs and no AVX/FMA. Required >=8-core/YMM
and ARM transport performance/hardware coverage is still pending; no score,
shared-table speedup, or final v6 KVM acceptance is claimed by this promotion.

[Hashed product evidence](kvm-runtime-promotion-20261211/evidence.sha256) retains
CLI/host report identities, original outputs, cross-host checks and source deltas.
