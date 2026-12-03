// SPDX-License-Identifier: GPL-3.0-or-later
//! Exercise the original Session scheduler and resource handlers on amd64 KVM.
#![recursion_limit = "512"]

#[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
fn main() {
    eprintln!("requires Linux/amd64 with KVM");
    std::process::exit(1);
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
fn main() -> Result<(), Box<dyn std::error::Error>> {
    use trames_session::{MemoryLimits, Runtime, RuntimeOptions};
    let arguments: Vec<_> = std::env::args().skip(1).collect();
    assert_eq!(
        arguments.len(),
        2,
        "usage: amd64-session MAIN.elf CHILD.elf"
    );
    let main = std::fs::read(&arguments[0])?;
    let child = std::fs::read(&arguments[1])?;
    let mut vfs = trames_vfs::Vfs::default();
    vfs.import_executable(b"/child", child)?;
    let mut runtime = Runtime::<trames_kvm::x86_64::Cpu>::load_with_options(
        &main,
        &["/main".into()],
        &[],
        vfs,
        RuntimeOptions {
            memory_limits: MemoryLimits {
                per_process: 32 << 20,
                total: 128 << 20,
            },
            ..Default::default()
        },
    )?;
    runtime.cpu_count = 2;
    runtime.linux.trace = std::env::var_os("TRAMES_SYSCALL_TRACE").is_some();
    let mut output = trames_linux_abi::CapturedOutput::default();
    let exit = runtime.run(&mut output, u64::MAX)?;
    let stdout = output.stdout.snapshot();
    eprintln!(
        "exit={exit:?}, stdout={:?}, stderr={:?}",
        String::from_utf8_lossy(&stdout),
        output.stderr.snapshot()
    );
    assert_eq!(exit.code, 0);
    assert_eq!(stdout, b"child-exec\nsession-amd64 ok\n");
    println!("{{\"hardware_executed\":true,\"production_session\":true,\"tls\":true,\"vdso\":true,\"signals\":true,\"fork_exec_wait\":true,\"clone_tls_tid\":true,\"seccomp_native_entry\":true}}");
    Ok(())
}
