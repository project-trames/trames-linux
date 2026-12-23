<p align="center">
  <img src="https://raw.githubusercontent.com/project-trames/.github/main/assets/trames-icon.png" alt="Trames icon" width="112">
</p>

<h1 align="center">Trames Linux</h1>

<p align="center">
  <strong>A high-performance KVM execution engine powered by a shared userspace Linux kernel.</strong>
</p>

<p align="center">
  Run unmodified ARM64 or AMD64 Linux binaries on a matching host ISA with hardware-accelerated CPU execution and isolated userspace OS services.<br>
  KVM accelerates hardware execution and page translation; Trames Runtime handles all system calls without booting a guest kernel.
</p>

<p align="center">
  <a href="https://github.com/project-trames/trames-linux/actions/workflows/build.yml"><img src="https://github.com/project-trames/trames-linux/actions/workflows/build.yml/badge.svg?branch=main" alt="Build and unit checks"></a>
  <a href=".github/workflows/hardware.yml"><img src="https://img.shields.io/badge/execution-KVM-7c5269?style=flat-square" alt="KVM execution"></a>
  <a href="#requirements"><img src="https://img.shields.io/badge/host-Linux%20ARM64%20%7C%20AMD64-30303d?style=flat-square&amp;logo=linux&amp;logoColor=white" alt="Linux ARM64 or AMD64 host"></a>
  <a href="#requirements"><img src="https://img.shields.io/badge/pages-4%20KiB-f0ad43?style=flat-square" alt="4 KiB host pages"></a>
  <a href="rust-toolchain.toml"><img src="https://img.shields.io/badge/Rust-nightly-b65437?style=flat-square&amp;logo=rust&amp;logoColor=white" alt="Rust nightly"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-7c5269?style=flat-square" alt="GPL-3.0-or-later"></a>
</p>

<p align="center">
  <a href="#features">Features</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="#graphics-and-audio">Graphics &amp; Audio</a> ·
  <a href="#building-and-testing">Building</a> ·
  <a href="#documentation">Documentation</a>
</p>

---

## Features

Trames Linux pairs Linux's native Kernel-based Virtual Machine (KVM) with the userspace runtime engine shared across Mac, Windows, iPad, Android, and `trames-run`:

* **Near-Native KVM Acceleration**: ARM64 and AMD64 user instructions execute directly on matching hardware vCPUs. A lightweight trap handler routes syscalls and page faults to the userspace runtime with minimal overhead.
* **Zero Guest Kernel Bloat**: Boots instantly without a guest vmlinux image. Syscalls, signal dispatches, futexes, and process lifecycles are serviced directly by `trames-runtime`.
* **Flexible Execution Contexts**: Run raw static ELF executables, mount full distribution rootfs directories, or launch interactive terminal shells with complete PTY job control.
* **Virtual Memory & Storage**: Sparse 4 KiB guest memory mapping with copy-on-write, direct directory passthrough, and persistent state stores.
* **Configurable Networking**: Named private IPv4/IPv6 networks, outbound NAT or internal isolation, native host sockets, and explicitly granted TCP/UDP host publications. See the [network acceptance record](docs/validation/networks-20261127.md).
* **Hardware Compute & Display**: Headless Vulkan compute acceleration, X11 fixed-surface window presentation, and low-latency ALSA PCM audio playback/capture.
* **Native Desktop Windows**: Guest Wayland/Xwayland windows on host X11 or Wayland, with maximize/fullscreen/minimize, restore, native move/resize, transient parents, HiDPI/fractional scaling and multiple host outputs. See [desktop architecture](docs/architecture/desktop.md) the [window acceptance record](docs/validation/windows-20261127.md), and [HiDPI acceptance](docs/validation/hidpi-20261127.md).
* **Named Environments**: Create Alpine/Debian or import an original rootfs; manage persistent UUID stores, background sessions, exec/shell, configuration, shares, clone and portable backups. See the [environment guide](docs/guides/environments.md).
* **Built-in Diagnostics**: Comprehensive host environment validation via `trames doctor` and transport stress testing via `trames probe`.

---

## Architecture

Trames Linux separates physical instruction virtualization from operating system abstractions:

```text
┌─────────────────────────────────────────────────────────────┐
│                 Linux ARM64 / AMD64 Host                     │
│           Host OS Kernel · /dev/kvm · X11 / ALSA            │
└──────────────────────────────┬──────────────────────────────┘
                               │
┌──────────────────────────────┴──────────────────────────────┐
│                    trames-linux-app                         │
│           CLI Host · Session Management · Diagnostics       │
│   ┌─────────────────────────────────────────────────────┐   │
│   │             trames-runtime (Userspace Kernel)       │   │
│   │       VFS · Tasks · Sockets · Soft Page Tables      │   │
│   └──────────────────────────┬──────────────────────────┘   │
│                              │ Syscall Dispatch / Page Faults
│   ┌──────────────────────────┴──────────────────────────┐   │
│   │             trames-kvm (Execution Engine)           │   │
│   │        vCPU Loop · ISA-specific Mailbox Trap        │   │
│   └──────────────────────────┬──────────────────────────┘   │
└──────────────────────────────┼──────────────────────────────┘
                               │ Hardware vCPU Execution (ARM64)
┌──────────────────────────────┴──────────────────────────────┐
│                  Unmodified Linux Binaries                  │
└─────────────────────────────────────────────────────────────┘
```

* **Syscall Trap Mechanism**: When guest code invokes a syscall or encounters a fault, execution traps into `trames-kvm` via ARM64 SMCCC (`HVC`)/MMIO notifications or AMD64 OUT notifications, returning through the host KVM interface to `trames-runtime` for userspace handling.
* **Transport Selection**: ARM64 supports `smccc` and `mmio`; AMD64 uses `out`. Select automatically or configure the matching transport via `TRAMES_KVM_TRANSPORT`.

---

## Requirements

* **CPU Architecture**: ARM64 (AArch64) host with ARM64 guests, or AMD64 (x86_64) host with AMD64 guests. Guest ABI selection is compiled in; AMD64 uses KVM without an interpreter.
* **Page Size**: 4096-byte (4 KiB) host page configuration.
* **Virtualization**: Functional `/dev/kvm` with read/write access permissions.

Verify your host environment using the built-in diagnostic tool:
```sh
target/release/trames doctor --json --require-kvm
```

---

## Quickstart

### Build the Binary

```sh
# Clone repository with required submodules
git clone --recurse-submodules https://github.com/project-trames/trames-linux.git
cd trames-linux

# ARM64 host/guest: build the guest interop client and release CLI
python3 runtime/scripts/build-guest-cli.py
cargo build --workspace --release --locked
```

For an AMD64 host/guest build, select the profile at compile time:

```sh
python3 runtime/scripts/build-guest-cli.py --arch amd64
cargo build --workspace --release --features guest-amd64 --locked
```

### Running Binaries & Shells

Run a standalone static binary matching the compiled guest ISA:
```sh
target/release/trames run --cpus 4 -- ./hello-static arg1
```

Run dynamic applications inside an explicit rootfs directory:
```sh
target/release/trames run --rootfs /path/to/rootfs --cpus 4 -- /bin/sh -c 'echo hello'
```

Spawn an interactive terminal session inside the guest rootfs:
```sh
target/release/trames shell --rootfs /path/to/rootfs
```

Execute commands with explicit environment variables, working directory, and timeout:
```sh
target/release/trames exec --rootfs /path/to/rootfs \
  --cwd /tmp \
  --setenv MODE=production \
  --timeout-ms 5000 \
  -- /usr/bin/env
```

### Persistent Storage Modes

* **Direct Rootfs Mount (`--rootfs`)**: Directly mounts a host directory as the guest root (`/`). Modifications made by the guest write directly to the host directory.
* **Managed Store (`--store`)**: Initializes an isolated copy in a dedicated persistent store directory:

```sh
# Initialize a persistent store from a base rootfs template
target/release/trames run --store /path/to/store --rootfs /path/to/rootfs -- /bin/sh -c 'echo "state" > /root/data'

# Reopen the existing store directly
target/release/trames run --store /path/to/store -- /bin/cat /root/data

# Extract files from a stopped store without spawning a vCPU
target/release/trames read-file --store /path/to/store -- /root/data
```

---

## Graphics and Audio

### Wayland and Xwayland desktop

Use `--desktop x11` or `--desktop wayland` for native host windows, keyboard/pointer input, bidirectional text clipboard and the host input method. SHM windows use software composition by default; Vulkan-backed windows use native GPU composition with the original image/device/queue. `--desktop-renderer auto|software|vulkan` selects the renderer. Applications use the shared Runtime Wayland compositor; X11 applications use original Xwayland and the authenticated launcher. See [desktop setup and boundaries](docs/architecture/desktop.md).

```sh
target/release/trames run --rootfs /path/to/rootfs --desktop x11 -- /usr/bin/weston-terminal
```


### Vulkan Compute & Presentation

Trames Linux supports headless Vulkan compute and windowed presentation via X11 when a compatible host Vulkan library and matching guest ICD are configured. Use `--vulkan-icd` to install the guest SDK; `--vulkan` uses an already installed SDK:

```sh
# Windowed Vulkan presentation via X11
target/release/trames run --rootfs /path/to/rootfs \
  --vulkan-icd /path/to/libtrames_vulkan_icd.so \
  --display x11 --display-size 1024x768 \
  --setenv VK_DRIVER_FILES=/usr/share/vulkan/icd.d/trames.json \
  -- /path/to/guest-vulkan-app

# Headless Vulkan compute (omit --display)
target/release/trames run --rootfs /path/to/rootfs \
  --vulkan \
  -- /path/to/vulkan-compute-benchmark
```

### ALSA Audio

Audio playback and input capture can be toggled independently:

```sh
# Audio playback routed to host ALSA/PipeWire/PulseAudio
TRAMES_AUDIO_OUTPUT_DEVICE=default target/release/trames run \
  --audio \
  --rootfs /path/to/rootfs \
  -- /usr/bin/aplay /path/to/audio.wav

# Audio input recording
target/release/trames run --audio-input --rootfs /path/to/rootfs -- /usr/bin/arecord /tmp/test.wav
```

---

## Building and Testing

### Prerequisites

* Rust nightly toolchain (specified in [`rust-toolchain.toml`](rust-toolchain.toml)).
* Python 3 and a native C compiler (`gcc` or `clang`).
* `libasound2-dev` (Debian/Ubuntu) for native ALSA ABI bindings.

### Workspace Checks

Use `--features guest-amd64` for the AMD64 profile when running Cargo checks.

```sh
python3 scripts/check-boundaries.py
cargo fmt --all --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
```

### Hardware & KVM Tests

The amd64 KVM backend exposes `trames_kvm::x86_64::{Cpu, Engine}` as a
`Cpu<X86_64Abi>` implementation on Linux/amd64. It uses Runtime's monitor and
canonical memory with the existing product storage/timer code. The shared Session
now runs native amd64 ELF tasks, including signals, fork/clone, exec and wait.
The normal product CLI selects its CPU at compile time (`guest-amd64` for the
amd64 profile, default for ARM64). See
[amd64 Session validation](docs/validation/amd64-session-20261204.md).
The scoped bundle also exercises a real static musl program with pthread TLS,
blocking vector pipe I/O, join, native stat/seccomp and memory mappings; see
[musl acceptance](docs/validation/amd64-libc-20261204.md).
Native epoll now uses the compile-selected 12-byte event wire layout through the
same retained waits, including ctl/wait/pwait/pwait2, one-shot delivery and page
recovery. The musl fixture also covers pipe-thread wakeups, mask restoration and
raw-entry seccomp checks; see [epoll acceptance](docs/validation/amd64-epoll-20261204.md).
Native io_uring setup/enter/register now use the same qualified memory and retained
resource paths, including structural pin registration. One unchanged static ELF
passes both native Linux and the KVM Session; see [io_uring acceptance](docs/validation/amd64-uring-20261204.md).
The `amd64-rootfs` example now imports a checksum-verified original Alpine amd64
archive into the shared VFS and runs its dynamic musl/BusyBox shell through the
same Session, including fork/exec pipelines, directory enumeration, native stat
and file transfers. See [rootfs acceptance](docs/validation/amd64-rootfs-20261204.md)
and `scripts/build-amd64-rootfs-tests.py` for the scoped cross-build bundle.
The amd64 CLI now passes standalone guest CLI execution, persistent store
create/reopen/read-file, and named environment create/start/exec/stop acceptance.
Named environments install the matching guest CLI and expose read-only session
information through the shared Broker. See [CLI validation](docs/validation/amd64-cli-20261204.md).

On a Linux/amd64 host, build the source-checked guest asset and selected CLI with:

```sh
python3 runtime/scripts/build-guest-cli.py --arch amd64
cargo build -p trames-linux-app --features guest-amd64 --locked
target/debug/trames doctor --json --require-kvm
```

For a weak test host, cross-build on the development machine with
`scripts/build-amd64-cli-tests.py` and upload its bundle. That acceptance bundle
also needs the default ARM guest asset for a wrong-ISA rejection case. The amd64
profile pins matching Alpine and Debian images; the normal CLI has passed
[Debian/glibc catalog and environment acceptance](docs/validation/amd64-debian-20261204.md),
[Python/Node service lifecycle](docs/validation/amd64-services-20261204.md), and
[systemd running with zero failed units and graceful shutdown](docs/validation/amd64-systemd-running-20261204.md).
Extended attributes also pass original Python/coreutils metadata copies; see
[xattr acceptance](docs/validation/amd64-xattr-20261204.md). Native splice/tee use
shared transfer waits with 1/2/4-worker hardware coverage; see
[pipe transfer acceptance](docs/validation/amd64-splice-20261204.md).

The amd64 [Session audio bridge](docs/validation/amd64-audio-session-20261204.md)
passes real KVM authorization, capability and process-lifecycle tests. The
[ALSA plugin and software PCM playback/capture](docs/validation/amd64-alsa-pcm-20261204.md)
also pass native/KVM sample comparisons with one and four workers.
[Named-environment audio setup](docs/validation/amd64-managed-audio-20261204.md)
installs the matching bundled plugin and preserves user configuration across
output/input permission changes. [Alpine/musl audio](docs/validation/amd64-musl-audio-20261204.md)
also passes the same PCM and named-environment acceptance. Physical audio hardware,
long-running load and latency remain unvalidated. The
[Vulkan Session bridge](docs/validation/amd64-vulkan-session-20261204.md) passes KVM
call authorization, user-memory and process-lifecycle checks. The original
[amd64 glibc Vulkan ICD and hardware compute](docs/validation/amd64-vulkan-compute-20261204.md)
also pass native/KVM Intel UHD 600 comparisons with one and four workers, including
coherent mappings, concurrent pipeline compilation, semaphores and cold SDK install.
Foreground `run --vulkan-icd` and `--vulkan` are enabled.
[Alpine/musl Vulkan](docs/validation/amd64-vulkan-musl-20261204.md) passes the same
compute and installation checks with the original musl loader and ICD.
[Named-environment Vulkan](docs/validation/amd64-managed-vulkan-20261204.md) supports
explicit enablement, matching glibc/musl ICD preparation and reuse across restarts;
amd64's default `auto` remains disabled. [X11 window pixels and lifecycle](docs/validation/amd64-wsi-20261204.md)
pass with glibc/musl guests on KVM using software Vulkan.
[Physical Intel GPU presentation](docs/validation/amd64-weston-intel-20261204.md)
also passes through private Weston/Xwayland with Mesa 26.1.6; the older 25.0.7
driver has a reproduced native zero-timeout acquire failure.
[Guest Wayland desktop and clipboard](docs/validation/amd64-desktop-20261204.md)
also pass with glibc/musl and one/four workers through the software X11 frontend,
including keyboard/pointer input, focus cleanup, resize, close and UTF-8 text
in both directions. Guest Xwayland, native Wayland host presentation and input
methods remain unqualified on AMD64. Native compute/allocator and video
accelerators are still disabled. These results do not establish full desktop
acceptance. Execution is same-ISA only, with KVM on Linux/amd64; there is no amd64
interpreter. Windows/WHPX host execution lives in [trames-windows](https://github.com/project-trames/trames-windows), and OCI container execution is tracked in [trames-run](https://github.com/project-trames/trames-run).

The native amd64 `probe` now accepts `auto` or `out`, validates canonical memory,
single-page permission recovery, NX and monitor isolation, and interrupts an
executing syscall-free loop. Its JSON uses `monitor_isolated`; the original ARM
`el1_isolated` key remains present on ARM reports. See
[amd64 probe validation](docs/validation/amd64-probe-20261204.md). The cross-build
script's `--probe-only` mode packages just the CLI and scoped probe validator.

Cross-build its scoped KVM tests and original Runtime ELF fixture locally with
`scripts/build-amd64-kvm-tests.py --out <directory> --llvm-ar <llvm-ar>`. The bundle
is self-contained; run `run-tests.sh` inside a bounded service on the KVM host.

Run hardware-level integration tests on an ARM64 host with KVM enabled:

```sh
# Test default SMCCC transport
cargo test -p trames-kvm --lib --test hardware --locked -- --ignored --test-threads=1

# Test MMIO mailbox transport fallback
TRAMES_KVM_TRANSPORT=mmio cargo test -p trames-kvm --lib --test hardware --locked -- --ignored --test-threads=1

# Full hardware validation script
bash scripts/validate-hardware.sh
```

---

## Documentation

| Domain | Deep Dives |
| :--- | :--- |
| **Architecture & Transport** | [KVM Transport & Memory Ownership](docs/architecture.md) · [CPU Capabilities & States](docs/architecture/cpu-capabilities.md) |
| **Host CLI & Runtime** | [Shared Host CLI Design](docs/architecture/host-cli.md) · [Implementation Ledger](docs/implementation.md) |
| **Acceleration & Media** | [Vulkan Presentation & Compute](docs/architecture/presentation.md) · [ALSA PCM Provider](docs/architecture/audio.md) |
| **Testing & Methodology** | [Acceptance Test Design](docs/architecture/acceptance.md) · [Memory & Performance Acceptance](docs/architecture/memory-performance-acceptance.md) |
| **Evidence & Benchmarks** | [Hardware Validation Records](docs/validation/) · [KVM Memory Publication](docs/validation/kvm-joined-writes-20261126.md) |

---

## Community and Contributing

Bug reports, reproduction cases, benchmarks, and pull requests are welcome. Please read our [Contribution Guidelines](https://github.com/project-trames/.github/blob/main/CONTRIBUTING.md) and [`AGENTS.md`](AGENTS.md) before submitting patches.

* **Issues**: [GitHub Issue Tracker](https://github.com/project-trames/trames-linux/issues)
* **Security**: For private vulnerability reports, see [SECURITY.md](https://github.com/project-trames/.github/blob/main/SECURITY.md)
* **Conduct**: We adhere to the [Project Code of Conduct](https://github.com/project-trames/.github/blob/main/CODE_OF_CONDUCT.md)
* **AI Agent Consent**: AI agents interacting with this repository are requested to follow [`AGENT-CONSENT.md`](AGENT-CONSENT.md) (ARCP)

---

## License

Trames Linux is licensed under the **GNU General Public License v3.0 or later** ([GPL-3.0-or-later](LICENSE)).<br>
Third-party notices and provenance tracking are maintained across component roots.

---

<p align="center">
  Part of <a href="https://github.com/project-trames">Project Trames</a> · A portable userspace Linux runtime with pluggable execution engines.
</p>
