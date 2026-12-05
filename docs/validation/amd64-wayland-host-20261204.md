# AMD64 native host Wayland — 2026-12-04

The existing native Wayland frontend passes 16 AMD64 KVM cells: glibc and
musl guests, one and four vCPUs, each with desktop interaction, clipboard
copy, clipboard paste and input methods. No Runtime or production frontend
change was required. This extends the [host XIM result](amd64-ime-20261204.md)
to the native host Wayland protocol path.

Runtime and the paired pin remain
`009b62b349635ad59f3ad83fa5bad67337ed89ee`. Every cell uses the same prebuilt
GNU CLI, SHA-256
`8e350ae02e850ee6a411981e0a3f41a0b2bd7ff1c8ac12c1b09746ce7c65ae59`.
The guest ABI is AMD64; musl and glibc select original guest libraries and
loaders, not an interpreter. Work remains on `research/amd64-kvm`.

## What the tests exercise

Original Weston 14.0.2 runs with its X11 backend and pixman renderer in a
private filesystem. A separate private Xvfb supplies the outer test screen
and XTEST input. Trames connects to Weston's actual Wayland socket using
`--desktop wayland --desktop-renderer software`; it does not create an X11
frontend window. The outer X11 connection belongs to Weston.

| Operation | glibc 1 / 4 vCPUs | musl 1 / 4 vCPUs | Checks |
|---|---|---|---|
| Desktop | Pass / Pass | Pass / Pass | Green/red/blue pixels; key press/release; pointer motion/button/wheel; resize to 400×300 |
| Copy | Pass / Pass | Pass / Pass | Guest `guest 剪贴板 ✅` reaches independent native Wayland client |
| Paste | Pass / Pass | Pass / Pass | Independent native client `host 剪贴板 🧪` reaches guest |
| IME | Pass / Pass | Pass / Pass | Preedit `拼音`, delete-before 3 bytes, commit `中文输入 ✅` |

Each guest and clipboard peer exits normally after its protocol checks. The
input method is the existing original libwayland input-method-v1 fixture,
launched by original Weston. It receives surrounding text `a中文b` at byte
cursor/anchor 7, sends preedit cursor 6, deletes the preceding three bytes,
and commits Chinese through the frontend into guest text-input-v3. This
checks real protocol translation; the controller does not inject compositor
or guest text state.

These software tests qualify the nested host Wayland protocol path. They do
not qualify physical monitor/input, GPU composition, a particular installed
IBus/Fcitx configuration, host WM close/focus stress, keyboard compose/dead
keys, or performance. The sparse private desktop-shell filesystem reports
missing optional cursors and a disabled compose table; the explicitly tested
input-method-v1 path still receives and commits the expected text. Earlier
physical GPU, X11 frontend, clipboard and syscall results remain separate.

## Test tooling and reproducibility

`scripts/validate-amd64-wayland-host.py` supplies the optional Wayland cases
through the existing desktop controller. The builder adds the unchanged
input-method fixture and a distinct GNU `host-interop-client`; guest clients
can therefore use musl without requiring a host musl installation. The
existing retained scanner outputs are reused. No compilation or package
installation takes place on PVE.

Build with the existing desktop sysroots and current CLI:

```sh
python3 scripts/build-amd64-desktop-tests.py \
  --sysroot GNU_SYSROOT --desktop-sysroot WAYLAND_SYSROOT \
  --wsi-sysroot XCB_SYSROOT --wsi-bundle EXISTING_GNU_WSI_BUNDLE \
  --runner PREBUILT_CLI --wayland-host-sysroot WESTON_SYSROOT \
  --out FRESH_BUNDLE
```

For the musl guest add `--musl-sysroot ALPINE_SYSROOT` and
`--musl-wayland-sysroot ALPINE_WAYLAND_SYSROOT`. The host peer and input method
remain GNU. The manifest binds the Weston SDK checksum list independently of
guest libc; the runner, bundle and SDK files are checked before execution.
The controller also records the original host dependency closure.

Run under a bounded low-priority unit:

```sh
python3 DESKTOP_BUNDLE/validate-amd64-desktop.py \
  --wsi-bundle EXISTING_GNU_WSI_BUNDLE --runner PREBUILT_CLI \
  --wayland-host-sysroot WESTON_SYSROOT --output FRESH_RESULTS \
  --case wayland-1-desktop --case wayland-1-copy \
  --case wayland-1-paste --case wayland-1-ime \
  --case wayland-4-desktop --case wayland-4-copy \
  --case wayland-4-paste --case wayland-4-ime
```

The initial glibc acceptance used the existing application-SDK arguments;
the final optional host-SDK argument removes that unnecessary guest-libc
restriction. All five relevant GNU fixture binaries are byte-identical in
the final bundle; the separate host peer also matches the original tested
GNU interop client exactly. Passing glibc cells are retained. The final
controller and separated host peer were exercised by all eight musl cells.
Python syntax and whitespace checks pass. Unchanged production Apple/Linux
builds and unaffected acceptance gates are reused.

## Startup diagnosis

The first harness attempted to populate Weston's libraries in the filesystem
already used by Xvfb. Weston failed before any guest started. A bounded native
strace shows the X11 socket connected, then its initial handshake received
ECONNRESET. The setup could overwrite loader/library files already mapped by
Xvfb. Giving Weston its own filesystem removes those writes to the running
server's files; both complete matrices then pass with original binaries.

Both failed attempts and the compressed native trace are retained. They are
harness failures, not guest acceptance passes or Runtime regressions. The
first console reporter incorrectly printed `passed` for its failed row and
added a stale case label; its JSON had `complete=false` and `passed=false`.
The reporter now respects row status and avoids duplicating a recorded
failure. The original output is preserved rather than rewritten.

## Resource boundary and host state

Batches ran sequentially with CPUQuota=100%, CPUWeight=1, Nice=15,
IOWeight=10, MemoryMax=512M, MemorySwapMax=0, TasksMax=96, TimeoutStopSec=2s,
KillMode=control-group and LimitCORE=0. Acceptance ceiling was 180 seconds;
the startup trace had 60 seconds.

| Batch | Elapsed | CPU | Peak memory | Test swap |
|---|---:|---:|---:|---:|
| glibc, eight cells | 7.879 s | 7.756 s | 180.3 MiB | 0 |
| musl, eight cells | 7.211 s | 7.071 s | 180.7 MiB | 0 |

At 13:09:17 UTC PVE was running with no failed services or active owned test
units, 1288 MiB available memory, unchanged 776 MiB host swap, zero memory
PSI averages and no new matching OOM/GPU kernel errors since 13:03:04 UTC.
Only the two owned, terminal failed test-unit markers were reset after their
logs were collected. No host service was restarted or display stack installed.

[Retained evidence](amd64-wayland-host-20261204/) contains both eight-row
results, host and guest protocol logs, Weston logs/configuration, tested and
final controller copies, manifests, fixture identity checks, failed startup
records, native trace, systemd accounting and host health.
