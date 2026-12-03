# Vulkan recording runtime pin, 2026-12-03

Runtime `0468a2e2354343dac94cf69094420223d363e273` enables concurrent recording across command pools of one
device, borrows one command capability per tape, and preserves exclusive controls.
[Ownership contract](../../runtime/docs/architecture/vulkan-context.md).

Apple Vulkan 120 and Linux 105 tests passed (reusing unchanged final-code results
and adding one descriptor-interest regression). Session GPU: 16 passed, one
manual timing case ignored. Product GPU: Apple HVF 20/20 and Linux SMCCC/MMIO
40/40; 36 concurrent outputs matched native Vulkan. Four-pool batch-64 host
recording throughput improved 4.756x / 3.896x; these are not FPS measurements.

[Full method and evidence](https://github.com/project-trames/trames-ipad/blob/main/docs/validation/vulkan-recording-20261203.md).

KVM retains the assignment deadline across authorized native handoffs, shortens
it for a smaller quantum, and clears it for faults/non-handoffs or assignment
end. Host work consumes the same budget; expired budgets yield before guest
execution. Guest code and Session native authorization are unchanged.

SMCCC/MMIO KVM suites passed 38/38 each; Linux all-target clippy and Apple cfg
check passed. Isolated timer-only native HLT: 35974.24 -> 34403.99 ns (SMCCC),
45762.17 -> 44300.00 ns (MMIO). SVC controls stayed flat. This is nested
Lima/VZ KVM with Lavapipe, not bare-metal or physical GPU performance.
