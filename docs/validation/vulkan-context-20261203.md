# Vulkan Context Runtime pin, 2026-12-03

Runtime: `60bfa66607cb23645c021eb21e8bba6a15022501` (implementation `368d8b5bfbc6d44658bed0418737fdd7d582d8a9`).

Independent original Vulkan device graphs now execute on their calling workers
under separate leases, including multiple devices from one instance. Shared
surface capabilities use Arc; argument routing and invocation use one snapshot.
Same-device pools/queues still share their device lease.

[Runtime validation](../../runtime/docs/validation/vulkan-context-20261203.md)
and [full measurements and evidence](https://github.com/project-trames/trames-ipad/blob/main/docs/validation/vulkan-context-20261203.md).
Apple/Linux release builds, GPU conformance and native-oracle correctness checks
cover the changed common code. This pin does not claim a new APK/IPA installation
or on-device Android/iPad performance acceptance.

Final pin release build passed; `doctor --json --require-kvm` passed and reported
the exact pinned Runtime commit. Prior GPU checks use identical execution code.
