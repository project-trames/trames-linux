# AMD64 original GUI applications and alarm — 2026-12-04

Follow-up: the first-buffer failure retained below is resolved by the
[XWM startup/adoption fix](amd64-xwm-adoption-20261204.md), with original
one/four-worker X11 interaction and deterministic native regression evidence.
This document preserves the preceding batch's results and identities.

Original Debian Weston Terminal and xterm now accept a keyboard-entered shell
command under AMD64 KVM, and the CLI continues after closing the application.
This phase fixes the Xwayland asset installer and implements AMD64 `alarm(37)`.
It does **not** complete the Xwayland interaction matrix: the small X11 fixture
still lacks its first submitted buffer with both one and four workers.

## Production changes and identities

Runtime commits on `research/amd64-kvm`:

- `9a54e8f72ab6b01fc1b11940ca5274ef97e05bd8`: validate installed Xwayland
  assets with the compile-time `SelectedAbi`. The previous default ELF loader
  always selected AArch64. The static/musl interpreter restrictions remain;
  tests reject the other ISA and preserve existing installed files.
- `539b7e6a70cb48182863c9e27d21640882465250`: route raw AMD64 syscall 37 to
  the existing process `ITIMER_REAL` implementation. `alarm` shares the timer,
  deadline and signal delivery with `setitimer`; it introduces no new timer
  thread, global lock, guest scratch allocation or runtime ISA selection.

The final GNU CLI SHA-256 is
`268c107fb905bfe3bc99b23de6a900049486410afedfa4374ac415fbe067f8d8`.
`runtime-version.json` and the submodule point to the real final Runtime commit.
The original applications and libraries are not patched. Builds run on the
Mac; PVE only executes prebuilt AMD64 artifacts on AMD64 hardware through KVM.

## Verified behavior

| Case | Runtime | Result |
|---|---|---|
| Weston Terminal, four workers | `9a54e8f7` | Keyboard shell command and CLI continuation pass |
| xterm, four workers | `539b7e6a` | Keyboard shell command and CLI continuation pass |
| Native Linux alarm fixture | Native kernel | Pass |
| KVM alarm fixture, one worker | `539b7e6a` | Pass |
| KVM alarm fixture, four workers | `539b7e6a` | Pass |
| X11 interaction fixture, one worker | `539b7e6a` | First-buffer failure |
| X11 interaction fixture, four workers | `539b7e6a` | First-buffer failure |

For each terminal, the independent host XTEST probe types
`echo guiok >/tmp/gui-result` into the original GUI shell. The guest parent
reads `guiok`, closes the owned application, prints `cli-survived`, then accepts
`resume` through the CLI and exits successfully. This is actual keyboard,
PTY and process execution, not just a window title or process-start assertion.
The frontend is the production shared compositor and X11 software presenter
against private Xvfb. Physical display, GPU composition and input methods are
not qualified. xterm still reports unsupported locale/input-method warnings
with this deliberately small rootfs; ASCII shell interaction passes.

The first xterm attempt failed with errno 38 after probing `/dev/tty`. Its
original [source](https://sources.debian.org/data/main/x/xterm/398-1/main.c)
calls `alarm(2)`, `open("/dev/tty")`, then `alarm(0)` before checking errno.
The trace shows the correct `ENXIO` from open, overwritten by `ENOSYS` from
the missing alarm syscall. The fix preserves the terminal semantics and
implements the missing syscall rather than changing the application's error.

The new fixture checks low-32-bit argument handling, cancellation, replacement
of periodic `ITIMER_REAL`, shared `getitimer` state, errno preservation and
actual SIGALRM delivery. Rounding follows Linux
[`alarm_setitimer`](https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/plain/kernel/time/itimer.c?h=v6.14):
nearest second, with a minimum of one for a nonzero subsecond remainder. It is
not unconditional ceiling. Native and KVM stdout are identical.

## Remaining first-buffer failure

Original Xwayland authenticates its XWM and Wayland connections, creates a
240×160 SHM buffer and surface, sends its surface serial and an empty commit,
but no initial `wl_surface.attach` is observed in the failing protocol trace.
A diagnostic variant of the unchanged X11 fixture that only prints event
types receives MapNotify (19), MappingNotify (34) and Expose (12).

The following diagnostics are retained separately from passing acceptance:

- The original fixture submits a buffer under native original Weston/Xwayland
  with SHM. Weston reparents/decorates windows, so this alone is not a matched
  Runtime XWM comparison.
- A prebuilt native harness using the same Runtime `Server`, XWM and original
  Xwayland/fixture receives the first buffer. This also passes after enabling
  managed windows and the product's 640×480 output topology. The harness does
  not run a CPU backend or native presenter. The diagnostic controller reuses
  the case label `kvm-1-xwayland`; its command is explicitly the native harness,
  and it is **not** counted as KVM acceptance. Its first run hit the Unix socket
  pathname limit; binding relative to the private root fixed the harness.
- Adding a one-second client-start delay, observing pixels for 45 seconds, and
  using original Xwayland's `-dumbSched` option all leave the guest failure.
  None of these options changes the final production/test default.

These observations narrow investigation to the guest path between initial
mapping/exposure and buffer submission. They do not yet establish the faulty
component. The fixture and original applications have not been rewritten to
hide the failure. One-worker failure aborts a batch, so four workers were run
separately. `results.json` deliberately reports the phase as not fully passed.

## Build and targeted checks

The installer has three passing tests for each guest ABI, including wrong-ISA
rejection. AMD64 timer tests pass 19/19, existing ARM timer tests 17/17, and the
AMD64 syscall-routing test passes. Strict clippy passes for both ABI variants
of the changed distro/kernel/Linux crates and the AMD64 Linux product. Apple
and ARM Linux product checks pass, as does the GNU AMD64 CLI cross-build.
The first AMD64 test link ran out of Mac disk space before any test executed;
the damaged generated executable was removed and the same test ran alone and
passed. Both logs are retained. Unchanged GPU/audio/Wayland matrices were not
rerun; their previous records remain the evidence for those capabilities.

Extend the [desktop build](amd64-desktop-20261204.md) with:

```sh
python3 scripts/build-amd64-desktop-tests.py \
  --sysroot GNU_SYSROOT --desktop-sysroot DESKTOP_SYSROOT \
  --wsi-sysroot WSI_SYSROOT --wsi-bundle EXISTING_WSI_BUNDLE \
  --runner PREBUILT_CLI --xwayland-launcher-sysroot MUSL_DEV_SYSROOT \
  --weston-sysroot WESTON_SYSROOT --xterm-sysroot XTERM_SYSROOT \
  --out NEW_BUNDLE
```

This builds the existing X11 fixture, the new alarm fixture and the original
static launcher locally. Original Debian Xwayland 24.1.6-1, Weston 14.0.2 and
xterm 398-1 are bound by SHA-256 in `build.json`. Package index/archive hashes,
private dependency closures, host font data and application rootfs hashes are
retained. No packages are installed on PVE. This application gate is GNU only.

On PVE, under the bounded systemd unit described below:

```sh
python3 NEW_BUNDLE/validate-amd64-desktop.py \
  --wsi-bundle EXISTING_WSI_BUNDLE --runner PREBUILT_CLI \
  --weston-sysroot WESTON_SYSROOT --xterm-sysroot XTERM_SYSROOT \
  --output NEW_RESULTS --case terminal-xterm
```

Select `native-alarm`, `kvm-1-alarm` and `kvm-4-alarm` without the application
sysroot options for the alarm batch. Failed X11 cases remain selectable as
`kvm-1-xwayland` and `kvm-4-xwayland` for continued investigation. Every output
directory must be fresh. The controller verifies manifests and CLI identity,
uses private disposable roots and disables TCP X11 listening.

## Resource boundary and evidence

All target runs were sequential low-priority units: CPUQuota=100%, CPUWeight=1,
Nice=15, IOWeight=10, MemoryMax=512M, MemorySwapMax=0, TasksMax=96,
TimeoutStopSec=2s, KillMode=control-group and LimitCORE=0, with per-batch runtime
ceilings. The final xterm run used 27.927 s elapsed / 27.496 s CPU / 359.9 MiB
peak; the three alarm cells together used 5.163 s / 2.087 s / 207.7 MiB.
All reported test swap was zero. Existing host swap is separate.

The [evidence directory](amd64-xwayland-20261204/) contains passing and failing
results, commands, stdout/stderr, bounded-unit logs, build manifests, source
snapshots and diagnostics. Larger logs are losslessly gzip-compressed. The
combined result selects only the five passing cells; earlier failing xterm
results and all first-buffer failures remain visible. Native observations are
not folded into KVM totals.

After evidence capture, only the 14 identified failed transient units owned
by this phase had their failed markers reset. No existing service was stopped
or restarted. Final health at 12:19:28 UTC shows `running`, zero failed services,
no running test units, 1,277 MiB available memory and zero memory-pressure
averages. No matching new GPU/DRM/OOM kernel entries were found since the
11:27:10 UTC baseline. Host health and owned-unit cleanup logs are retained.
