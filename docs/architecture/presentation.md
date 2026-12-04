# Linux Vulkan presentation

The Linux product exposes the shared guest Vulkan bridge through native
`libvulkan`. Compute can run without a display. The first foreground presenter
uses an original host X11 window; the shared display contract also accepts an
original, configured Wayland surface. Apple continues to use its Metal target.

```sh
trames run --rootfs /path/to/rootfs --cpus 4 \
  --vulkan-icd /path/to/libtrames_vulkan_icd.so \
  --display x11 --display-size 1024x768 \
  --setenv VK_DRIVER_FILES=/usr/share/vulkan/icd.d/trames.json \
  -- /path/to/guest-vulkan-program
```

`--vulkan-icd` installs the existing guest SDK and its manifest into the current
rootfs/mount namespace and enables the GPU context. Supply an original SDK built
for the guest architecture and libc. `--vulkan` enables an already installed SDK;
omit `--display` for headless execution. `--display-size` accepts dimensions from
1 through 4096. Installing the SDK writes the explicitly selected environment.
The guest Vulkan loader must also be available in that rootfs.

amd64 foreground headless compute is validated with the original glibc ICD and
Intel UHD 600 native/KVM comparisons, including cold SDK installation and reuse.
See [amd64 compute acceptance](../validation/amd64-vulkan-compute-20261204.md) for
cross-build inputs and the private-driver procedure. [musl guest compute](../validation/amd64-vulkan-musl-20261204.md)
is also validated against the GNU native reference. amd64
[X11 window acceptance](../validation/amd64-wsi-20261204.md) covers glibc/musl,
native/KVM pixels, two swapchain lifecycles and host-close cancellation using
explicit Mesa software Vulkan. [Intel hardware presentation](../validation/amd64-weston-intel-20261204.md)
also passes for both libcs with private GL Weston/Xwayland and a Mesa 26.1.6 ICD.
This exercises actual GPU rendering and X11 window pixels on a virtual output,
not a physical monitor or complete guest desktop. Xvfb lacks the DRI3 support
needed for this path. Mesa 25.0.7 has a native zero-timeout acquire failure
reproduced outside KVM; the validator requires an explicit checksum-verified ICD
and does not hide driver errors or silently switch to software rendering.

amd64 named environments support explicit `components.vulkan=true`; their default
`auto` remains disabled until host/SDK availability negotiation is implemented.
At enabled startup, the product prepares
`guest/amd64/<glibc|musl>/libtrames_vulkan_icd.so` beside the executable, selecting
libc from the guest loader. `TRAMES_GUEST_ASSETS` overrides the `guest` bundle root.
The override must be in the host service environment when using login services.
If the bundle is absent, a valid installed ICD can be reused. Missing or wrong-ISA
assets fail startup; identical bytes retain their inode and a missing manifest
is repaired by the original installer. Explicit `--vulkan-icd` takes precedence.
Disabling the component revokes GPU access without deleting the installed SDK or
user files. Changes take effect on the next start:

```sh
trames -e work config set components.vulkan true
trames env restart work
```

This asset preparation runs before guest tasks, with compile-time ISA selection.
ARM keeps its existing component defaults and SDK setup. See
[named-environment GPU acceptance](../validation/amd64-managed-vulkan-20261204.md)
for glibc/musl installation, restart, disable and real Intel GPU results.

## Native targets and ownership

The host supplies a typed Metal, XCB or Wayland target, its dimensions and an
owning lease. Guest handles cannot supply host window pointers. The Vulkan
instance enables `VK_KHR_surface` and the target's actual platform extension
only after confirming native support. Surface creation rejects a target of a
different platform from that enabled on the original instance.

The surface retains the original connection/window owner through swapchain
teardown, including after the embedding detaches its display. A resized target
retains the live surface claim, so the new target generation cannot acquire a
second producer over an existing surface. Native presentation uses the driver's
swapchain; the product does not read back pixels or copy rendered frames into a
host image. The pixel readback in acceptance belongs to the external test probe.

Resizing replaces the shared fixed-display target generation. Its existing guest
surface reports surface loss and must be recreated; this batch tests native
event delivery, target dimensions and ownership, rather than transparent guest
swapchain recovery after a resize.

The foreground adapter opens separate XCB event and Vulkan connections. This
keeps driver requests from consuming or buffering host input readiness. The
existing foreground `HostWait` watches the event descriptor alongside signals
and the actual session deadline. Configure events update the target dimensions;
`WM_DELETE_WINDOW` and window destruction cancel the original session. There is
no additional Trames window thread, periodic retry or service bus.

The public Wayland target is a native WSI capability, with a tested retained
connection/surface lifetime. This batch does not add a Wayland foreground shell
or a guest Wayland/X11 desktop compositor. Applications currently present through
the shared `VK_KHR_display` fixed-display interface in the X11 foreground window.
Keyboard/pointer/clipboard integration and full desktop presentation need their
own product adapter.

## CPU and GPU memory contracts

`Cpu::NATIVE_POINTER_IMPORTS` declares at compilation whether the execution
backend can import a driver-owned pointer. KVM declares `false`: a pointer alone
does not provide the separately revocable alias required by its memory contract.
The shared session passes that capability when creating a GPU context; additional
original instance/device graphs inherit it. Ordinary guest execution gains no
capability probe or extra instruction/memory check.

Dedicated sealed-file Vulkan buffers keep direct sharing of their original
bytes through KVM's FD importer. Generic driver allocations use the existing
coherent transfer path on the original worker. This preserves their allocation
and alias semantics without trying to import an unsupported raw pointer or
forcing a structural checkpoint for it. It does not make all Vulkan mappings
zero-copy. GPU allocation alignment remains independent of CPU page size.

The SDK installer resolves paths through the caller's VFS namespace, including
host mounts, chroots and directory aliases. It writes a bounded temporary sibling,
syncs/closes it and renames it into place. Identical installed bytes retain their
inode. The same namespace correction covers the existing Zink, VA-API and codec
install helpers.

## Acceptance and remaining dependencies

[`validate-wsi.py`](../../scripts/validate-wsi.py) compares original native and
guest Vulkan programs, reads actual X11 server pixels, tests two swapchain
lifecycles, keeps stdin open during host-close cancellation, and verifies native
XCB/Wayland owner retention. Headless tests use invalid display names and multiple
original instances/devices. KVM runs both SMCCC and MMIO with one/four workers.

Hosted CI runs the native Mesa/Xvfb/Weston references on Linux ARM64 and AMD64.
Those jobs make no KVM or physical GPU claim. Local 4 KiB ARM64 KVM results and
exact build inputs are recorded in [the validation report](../validation/presentation-20261125.md).

Remaining dependencies include authenticated DMA-BUF image import/export and
sync fences, guest Wayland/Xwayland/Zink integration, native Wayland foreground
events, hardware rendering/display, VA-API/V4L2 video and physical PCM/A/V clock
acceptance. No physical GPU is exposed by the current nested VM.

Native API contracts: [Khronos XCB surface](https://docs.vulkan.org/refpages/latest/refpages/source/vkCreateXcbSurfaceKHR.html),
[Wayland surface](https://docs.vulkan.org/refpages/latest/refpages/source/vkCreateWaylandSurfaceKHR.html)
and [WSI ownership/order requirements](https://docs.vulkan.org/spec/latest/chapters/VK_KHR_surface/wsi.html).
