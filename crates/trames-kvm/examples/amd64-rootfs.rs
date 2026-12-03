// SPDX-License-Identifier: GPL-3.0-or-later
//! Original dynamic musl/BusyBox and rootfs resources on the real KVM Session.
#![recursion_limit = "512"]
#[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
fn main() {
    eprintln!("requires Linux/amd64 with KVM");
    std::process::exit(1);
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
fn main() -> Result<(), Box<dyn std::error::Error>> {
    use trames_session::{MemoryLimits, Runtime, RuntimeOptions};
    let args: Vec<_> = std::env::args().skip(1).collect();
    assert_eq!(args.len(), 2, "usage: amd64-rootfs ROOTFS.tar.gz SHA256");
    let mut vfs = trames_vfs::Vfs::default();
    let digest =
        trames_distro::rootfs::install(std::path::Path::new(&args[0]), &mut vfs, Some(&args[1]))?;
    let script = r#"
test "$(/bin/busybox uname -m)" = x86_64
test -r /etc/alpine-release
/bin/busybox mkdir -p /tmp/native
printf 'original\n' >/tmp/native/input
/bin/busybox cp /tmp/native/input /tmp/native/copy
/bin/busybox cmp /tmp/native/input /tmp/native/copy
test "$(/bin/busybox stat -c '%s' /tmp/native/copy)" = 9
test "$(/bin/busybox ls -1 /tmp/native | /bin/busybox wc -l)" -eq 2
test "$(printf 'native pipe' | /bin/busybox tr a-z A-Z)" = 'NATIVE PIPE'
/bin/busybox ln -s input /tmp/native/link
test "$(/bin/busybox readlink /tmp/native/link)" = input
/bin/busybox mv /tmp/native/copy /tmp/native/moved
/bin/busybox rm /tmp/native/input /tmp/native/moved /tmp/native/link
/bin/busybox rmdir /tmp/native
printf 'busybox-amd64 ok\n'
"#;
    let argv = vec![
        "/bin/busybox".into(),
        "sh".into(),
        "-ec".into(),
        script.into(),
    ];
    trames_distro::rootfs::validate_command_for::<trames_execution::X86_64Abi>(&mut vfs, &argv)?;
    let bytes = vfs
        .executable_file_at(trames_vfs::AT_FDCWD, b"/bin/busybox", 0)?
        .bytes()?;
    let mut runtime = Runtime::<trames_kvm::x86_64::Cpu>::load_with_options(
        &bytes,
        &argv,
        &[
            "PATH=/usr/sbin:/usr/bin:/sbin:/bin".into(),
            "HOME=/root".into(),
            "LANG=C".into(),
        ],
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
    runtime.profile_syscalls = true;
    runtime.linux.trace = std::env::var_os("TRAMES_SYSCALL_TRACE").is_some();
    let mut output = trames_linux_abi::CapturedOutput::default();
    let exit = runtime.run(&mut output, u64::MAX)?;
    eprintln!(
        "rootfs exit={exit:?}, stdout={:?}, stderr={:?}, syscalls={}",
        String::from_utf8_lossy(&output.stdout.snapshot()),
        String::from_utf8_lossy(&output.stderr.snapshot()),
        runtime.metrics.syscalls
    );
    assert_eq!(exit.code, 0);
    assert_eq!(output.stdout.snapshot(), b"busybox-amd64 ok\n");
    println!("{{\"dynamic_musl\":true,\"busybox_rootfs\":true,\"fork_exec_pipeline\":true,\"filesystem\":true,\"rootfs_sha256\":\"{digest}\"}}");
    Ok(())
}
