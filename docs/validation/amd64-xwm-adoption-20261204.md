# AMD64 Xwayland first frame and late XWM adoption — 2026-12-04

The first-buffer failure from the [previous GUI record](amd64-xwayland-20261204.md)
is fixed. The original X11 fixture now passes pixels, keyboard/pointer input,
focus, resize, expose and close under KVM with both one and four workers.
Original xterm also passes again. No client wait, drawing workaround, patched
Xwayland binary or alternate scheduling option is used for these acceptance
cells.

Runtime `009b62b349635ad59f3ad83fa5bad67337ed89ee` changes only the shared XWM
startup/adoption path. The paired product pin is the same commit. The GNU CLI
SHA-256 is `8e350ae02e850ee6a411981e0a3f41a0b2bd7ff1c8ac12c1b09746ce7c65ae59`.
Both repositories retain `research/amd64-kvm`; main is untouched.

## Cause and fix

Reading the failing guest window through X11 returned the expected green
pixel, even though no Wayland buffer was attached. A diagnostic client that
waited for `_NET_SUPPORTING_WM_CHECK` before creating its window passed the
whole interaction sequence. That barrier is diagnostic only, and was not
added to the original fixture.

The XWM previously performed atom/extension round trips before claiming root
MapRequests. An already-mapped window could therefore be redirected later.
In original Xwayland 24.1.6, `SetWindowPixmap` can create the surface during
late redirection, while the damage registration for that surface happens in
`RealizeWindow`. This leaves the late surface without drawing notifications.
The owning upstream paths are
[`xwayland-window.c`](https://sources.debian.org/data/main/x/xwayland/2%3A24.1.6-1/hw/xwayland/xwayland-window.c),
[`compalloc.c`](https://sources.debian.org/data/main/x/xwayland/2%3A24.1.6-1/composite/compalloc.c)
and [`window.c`](https://sources.debian.org/data/main/x/xwayland/2%3A24.1.6-1/dix/window.c).

The XWM now claims root MapRequests immediately after its X11 handshake,
before the setup round trips. When adopting an already-viewable InputOutput
window from the initial tree, it unmaps/maps it so Xwayland realizes the
surface and registers damage. Normal MapNotify processing then supplies its
metadata. InputOnly windows are excluded. This is a shared window-management
fix, not a KVM CPU/ABI change, and adds no production thread, global lock,
runtime ISA branch or work to CPU execution/syscall hot paths.

## Results

| Case | Result |
|---|---|
| Original X11 fixture, KVM one worker | Pass |
| Original X11 fixture, KVM four workers | Pass |
| Original xterm, KVM four workers | Pass |
| Forced late adoption, native Runtime before fix | Expected missing initial pixel |
| Same regression source, native Runtime after fix | Initial and repaint pixels pass |

The KVM cells reuse the existing host pixel/XTEST probe and unchanged X11
fixture. They check green → red → blue center pixels, keys, buttons, wheel,
focus loss, 320×200 resize, expose, host close and successful exit. xterm
executes the keyboard-entered shell command and the CLI continues afterward.
This remains private Xvfb/software presentation; physical display, GPU
composition, native Wayland host frontend and input methods are not qualified
by these tests.

`tests/fixtures/xwm-adoption.rs` supplies a deterministic native regression.
A diagnostic-only socket relay holds the XWM's first root-selection request
until an independent X11 connection has mapped its window and confirmed
VIEWABLE. It then releases XWM setup and checks actual submitted SHM pixels,
first green and then blue after a separate clear/repaint. The test uses original
Xwayland in a private root and network namespace, with TCP disabled. Its relay
threads exist only in this regression executable.

The final old/new regression sources have identical SHA-256. Build manifests
bind their binaries and dependencies to Runtime `539b7e6a` and `009b62b3`.
The old binary prints `mapped-before-xwm` and fails with
`missing submitted pixel [64, 192, 32]`; the new binary prints both pixel
milestones and exits zero. This reproduces the defect without KVM and proves
the late-adoption path independently of the earlier root-claim improvement.

The earlier native comparison used `-listenfd`, which defers accepting clients
and hid this startup race. The regression instead matches the guest's ordinary
listening mode. Three harness-development failures are retained separately:
waiting behind `-listenfd`, an invalid pre-redirection rootless GetImage
assumption, and blocking reads on a nonblocking relay endpoint. They are not
counted as the production counterexample or acceptance results.

## Build and checks

All binaries were compiled on the Mac. PVE ran only prebuilt AMD64 code.
The shared Wayland unit suite has 43 passing cases in aggregate: 42 passed in
the initial run; one existing Android graphics allocation test hit macOS error
95 inside the sandbox, then passed when rerun alone with native graphics
access. Both results are retained. Strict all-target clippy passes for the
changed crate. Apple product, Linux ARM product and GNU AMD64 product builds
pass. The final Linux ARM check ran with the fixed submodule restored after
building the native old/new control binaries.

The seven existing desktop/clipboard/X11/alarm/launcher fixtures from the final
bundle match the tested bundle byte-for-byte. The controller adds an optional
native regression case; passing KVM cells were retained rather than rerun for
that controller-only extension. Unchanged audio, Vulkan, syscall and Wayland
matrices retain their earlier evidence.

Build the standalone native regression with the same GNU sysroot/toolchain:

```sh
CARGO_TARGET_DIR=EXISTING_CROSS_CACHE \
python3 scripts/build-amd64-xwm-adoption.py \
  --sysroot GNU_SYSROOT --llvm-ar LLVM_AR --out NATIVE_PROBE
```

Use the [application desktop bundle](amd64-xwayland-20261204.md) and run the
following in a bounded low-priority systemd unit on the AMD64 test host:

```sh
python3 DESKTOP_BUNDLE/validate-amd64-desktop.py \
  --wsi-bundle EXISTING_WSI_BUNDLE --runner PREBUILT_CLI \
  --weston-sysroot WESTON_SYSROOT --xterm-sysroot XTERM_SYSROOT \
  --native-xwm-probe NATIVE_PROBE --case native-xwm-adoption \
  --output FRESH_RESULTS
```

The controller verifies the native probe's binary hash and Runtime commit
against the desktop manifest, then verifies all three milestones and exit
status. The original KVM cases remain `kvm-1-xwayland`, `kvm-4-xwayland` and
`terminal-xterm`; they do not need `--native-xwm-probe`.

## Resource boundary and retained evidence

Target batches ran sequentially with CPUQuota=100%, CPUWeight=1, Nice=15,
IOWeight=10, MemoryMax=512M, MemorySwapMax=0, TasksMax=96, TimeoutStopSec=2s,
KillMode=control-group and LimitCORE=0. Product acceptance had a 180-second
ceiling; native controls had 60 seconds.

| Batch | Elapsed | CPU | Peak memory | Test swap |
|---|---:|---:|---:|---:|
| Two original X11 cells and xterm | 46.597 s | 44.299 s | 412.8 MiB | 0 |
| Final native old-version counterexample | 6.910 s | 2.158 s | 122.1 MiB | 0 |
| Final native fixed-version regression | 2.564 s | 2.483 s | 285 MiB | 0 |

[Evidence](amd64-xwm-adoption-20261204/) includes commands, hashes, stdout/stderr,
protocol logs, final/baseline results and the diagnostic harness history.
Verbose logs are losslessly compressed. Only this phase's five identified
failed transient units had their failed markers reset after evidence capture;
no user service was stopped or restarted. At 12:47:48 UTC the host reports
`running`, zero failed services, no running test units, 1,289 MiB available
memory and zero memory-pressure averages. No matching new GPU/DRM/OOM kernel
entries were found since the 12:19:28 UTC baseline. Existing host swap is
separate from test swap. The health and kernel-log checks are retained.
