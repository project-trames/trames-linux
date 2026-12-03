// SPDX-License-Identifier: GPL-3.0-or-later
//! Real Runtime ELF/syscalls/signals through the product Cpu<X86_64Abi> backend.
#[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
fn main() {
    eprintln!("requires Linux/amd64 KVM");
    std::process::exit(2);
}
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
fn main() {
    if let Err(error) = run() {
        eprintln!("amd64 backend Runtime integration failed: {error}");
        std::process::exit(1);
    }
}
#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
fn run() -> Result<(), Box<dyn std::error::Error>> {
    use trames_engine::{Cpu as _, CpuFault, SliceOutcome};
    use trames_execution::{ArchitecturalState, X86_64Abi};
    use trames_kernel::signal::{x86_64, Action, Fault, Signals};
    use trames_kvm::x86_64::{Cpu, Engine};
    use trames_linux_abi::{CapturedOutput, Linux, SyscallReturn};
    use trames_memory::{Access, Memory, Permissions, PAGE_SIZE};
    const TEXT: u64 = 0x400000;
    const DATA: u64 = 0x1_0000_0000;
    const STACK: u64 = 0x7fff_ffff_e000;
    fn execute(
        memory: &mut Memory,
        linux: &mut Linux,
        engine: &mut Engine,
        marker: u64,
    ) -> Result<usize, Box<dyn std::error::Error>> {
        let mut cpu = Cpu::new(TEXT, STACK);
        cpu.state.regs.r15 = marker;
        cpu.state.regs.rbp = 0xfeed;
        cpu.state.fp.0[..2].copy_from_slice(&0x0b7fu16.to_le_bytes());
        cpu.state.fp.0[24..28].copy_from_slice(&0x3f80u32.to_le_bytes());
        cpu.state.fp.0[400..416].fill(0x5a);
        let code = memory.read_array::<4096>(TEXT)?;
        let mapped = memory.mapped_bytes();
        let mut output = CapturedOutput::default();
        let mut signals = Signals::default();
        signals.actions.set(
            11,
            Action {
                handler: TEXT + 0x400,
                flags: 0x0400_0004,
                restorer: TEXT + 0x480,
                mask: 0,
            },
        );
        let mut calls = 0usize;
        let mut saved_fault = None;
        let mut signal_returned = false;
        let mut protected = None;
        for _ in 0..256 {
            match cpu.run(engine, memory, 0) {
                SliceOutcome::Yield { .. } => continue,
                SliceOutcome::Fault(CpuFault::Memory { pc, error }) => {
                    assert_eq!(calls, 6);
                    assert_eq!(pc, TEXT + 0x300);
                    assert_eq!(
                        (
                            cpu.state.trap,
                            cpu.state.error_code,
                            cpu.state.fault_address
                        ),
                        (14, 7, DATA + 0x308)
                    );
                    assert_eq!(
                        memory.read_array::<4096>(DATA)?,
                        protected.ok_or("missing mprotect snapshot")?
                    );
                    assert!(saved_fault.is_none());
                    let fault = Fault::memory(pc, &error);
                    assert_eq!(
                        (fault.signal, fault.code, fault.address),
                        (11, 2, DATA + 0x308)
                    );
                    saved_fault = Some(cpu.state.clone());
                    assert!(signals.force_fault_for::<X86_64Abi>(fault));
                    let (sig, shared) = signals
                        .select(false, false)
                        .ok_or("missing synchronous signal")?;
                    let info = signals.take_signal(sig, shared);
                    let mut prepared = signals.prepare_x86_64(
                        &cpu.state,
                        sig,
                        *info,
                        signals.actions.get(sig as usize),
                    )?;
                    prepared.progress(memory)?;
                    let mut frame = signals.pending_frame_state();
                    prepared.commit(&mut frame, &mut cpu.state);
                    signals.commit_pending_frame(frame);
                    continue;
                }
                SliceOutcome::Fault(error) => {
                    return Err(format!("unexpected backend fault: {error}").into())
                }
                SliceOutcome::Syscall { .. } => {}
                _ => return Err("unexpected native-call exit in original amd64 ELF".into()),
            }
            assert_eq!(memory.read_array::<4096>(TEXT)?, code);
            assert_eq!(memory.read_u64(DATA + 0x300)?, marker);
            if let Some(saved) = &saved_fault {
                if !signal_returned {
                    let entry = cpu.state.syscall_entry(TEXT + 0x4c0);
                    assert_eq!(
                        (entry.dispatch_number(), entry.resume_pc),
                        (15, TEXT + 0x4c2)
                    );
                    assert_eq!((cpu.state.regs.r12, cpu.state.regs.r15), (0, 0));
                    assert_eq!(cpu.state.fp, Default::default());
                    let mut frame = signals.pending_frame_state();
                    let mut returned = x86_64::Return::new(cpu.state.regs.rsp)?;
                    let _ = returned.progress(&mut frame, &mut cpu.state, memory)?;
                    signals.commit_pending_frame(frame);
                    assert_eq!((signals.frames, signals.mask), (0, 0));
                    assert_eq!(
                        (cpu.state.regs.rip, cpu.state.regs.rsp),
                        (TEXT + 0x500, STACK)
                    );
                    assert_eq!(cpu.state.fp, saved.fp);
                    signal_returned = true;
                    continue;
                }
                let stage = calls - 6;
                let numbers = [9, 10, 11, 9, 11, 60];
                let sites = [0x580, 0x5c0, 0x600, 0x640, 0x680, 0x6c0];
                assert!(stage < 6);
                let entry = cpu.state.syscall_entry(TEXT + sites[stage]);
                assert_eq!(
                    (entry.dispatch_number(), entry.resume_pc),
                    (numbers[stage], TEXT + sites[stage] + 2)
                );
                assert_eq!(
                    (cpu.state.regs.r12, cpu.state.regs.r15, cpu.state.regs.rbp),
                    (saved.regs.r12, marker, 0xfeed)
                );
                assert_eq!(cpu.state.fp, saved.fp);
                assert_eq!(
                    (
                        cpu.state.trap,
                        cpu.state.error_code,
                        cpu.state.fault_address
                    ),
                    (14, 7, DATA + 0x308)
                );
                match linux.dispatch_entry(7, entry, memory, &mut output) {
                    SyscallReturn::Exit(code) => {
                        assert_eq!((stage, code), (5, 0));
                        assert_eq!(memory.read_array::<5>(DATA + 0x200)?, *b"hello");
                        assert_eq!(output.stdout.read(5), b"hello");
                        return Ok(calls + 1);
                    }
                    SyscallReturn::Return(value) => {
                        assert_eq!(
                            value,
                            if numbers[stage] == 9 {
                                0x4000_0000_0000
                            } else {
                                0
                            }
                        );
                        if numbers[stage] == 9 {
                            assert_eq!(memory.mapped_bytes(), mapped + 0x100000);
                        }
                        if numbers[stage] == 11 {
                            assert_eq!(memory.mapped_bytes(), mapped);
                            assert!(memory.check(0x4000_0000_0000, 1, Access::Read).is_err());
                        }
                        calls += 1;
                        cpu.state.set_syscall_result(value);
                        continue;
                    }
                    SyscallReturn::Deferred => {
                        return Err("unexpected deferred fixture mmap".into())
                    }
                }
            }
            let numbers = [257, 1, 8, 0, 1, 10];
            let sites = [0x40, 0x80, 0xc0, 0x100, 0x140, 0x1c0];
            assert!(calls < 6);
            let entry = cpu.state.syscall_entry(TEXT + sites[calls]);
            assert_eq!(
                (entry.dispatch_number(), entry.resume_pc),
                (numbers[calls], TEXT + sites[calls] + 2)
            );
            let SyscallReturn::Return(value) = linux.dispatch_entry(7, entry, memory, &mut output)
            else {
                return Err("unexpected blocking fixture syscall".into());
            };
            match calls {
                0 => assert!(value < 1024),
                1 | 3 | 4 => assert_eq!(value, 5),
                _ => assert_eq!(value, 0),
            };
            if calls == 5 {
                protected = Some(memory.read_array::<4096>(DATA)?);
            }
            calls += 1;
            cpu.state.set_syscall_result(value);
        }
        Err("backend ELF integration exceeded its bound".into())
    }
    let elf = std::fs::read(
        std::env::args()
            .nth(1)
            .ok_or("usage: amd64-runtime USER.elf")?,
    )?;
    let mut image = trames_elf::load_for::<X86_64Abi>(&elf, 8 * 1024 * 1024)?;
    assert_eq!(image.entry, TEXT);
    image
        .memory
        .map(STACK - PAGE_SIZE, PAGE_SIZE, Permissions::RW)?;
    let mut parent = image.memory;
    let mut linux = Linux::new(0);
    let mut engine = Engine::default();
    let parent_calls = execute(&mut parent, &mut linux, &mut engine, 0x1234)?;
    let mut child = parent.try_fork_for(8)?;
    child.protect(DATA, PAGE_SIZE, Permissions::RW)?;
    let mut child_linux = linux.clone_with_resources(false, false, false);
    let child_calls = execute(&mut child, &mut child_linux, &mut engine, 0x5678)?;
    assert_eq!(parent.read_u64(DATA + 0x300)?, 0x1234);
    assert_eq!(child.read_u64(DATA + 0x300)?, 0x5678);
    drop(engine);
    assert_eq!(parent.read_array::<5>(DATA + 0x200)?, *b"hello");
    assert_eq!(child.read_array::<5>(DATA + 0x200)?, *b"hello");
    println!("{{\"hardware_executed\":true,\"cpu_trait_x86_64\":true,\"product_storage\":true,\"real_linux_syscalls\":{},\"rt_sigreturns\":2,\"signal_restored_gpr_fp\":true,\"sparse_mmap_remap_zeroed\":true,\"cow_isolated\":true,\"memory_survives_worker\":true,\"production_session\":false}}",parent_calls+child_calls);
    Ok(())
}
