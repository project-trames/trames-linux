use std::{ffi::CString, io, os::{fd::AsRawFd, unix::{net::UnixListener, process::CommandExt}}, path::PathBuf, process::{Child, Command}, thread, time::{Duration, Instant}};
use trames_wayland::Server;

struct OwnedChild(Child);
impl Drop for OwnedChild { fn drop(&mut self) { let _ = self.0.kill(); let _ = self.0.wait(); } }
fn main() -> io::Result<()> {
    let root = PathBuf::from(std::env::args_os().nth(1).expect("private rootfs"));
    std::fs::create_dir_all(root.join("tmp/.X11-unix"))?;
    std::env::set_current_dir(&root)?;
    let listener = UnixListener::bind("tmp/.X11-unix/X97")?;
    listener.set_nonblocking(true)?;
    let server = Server::new()?;
    server.desktop_outputs(vec![trames_wayland::DesktopOutput {
        id: 1, name: "screen".into(), description: "screen".into(), position: (0,0),
        logical_size: (640,480), pixel_size: (640,480), physical_mm: (169,127),
        scale_120: 120, refresh_millihz: 60000, transform: 0,
    }])?;
    server.manage_windows()?;
    let wm = server.connect_xwm(1,0,0)?;
    let (_, wayland) = server.connect(1,0,0)?;
    let fds = [wm.as_raw_fd(), wayland.as_raw_fd(), listener.as_raw_fd()];
    let mut cmd = Command::new("/usr/bin/Xwayland");
    cmd.args([":97", "-rootless", "-shm", "-ac", "-nolisten", "tcp", "-nolisten", "local", "-nolisten", "unix", "-wm", &fds[0].to_string(), "-listenfd", &fds[2].to_string()])
        .env("WAYLAND_SOCKET", fds[1].to_string()).env("WAYLAND_DEBUG", "client")
        .env("LD_LIBRARY_PATH", "/usr/lib/x86_64-linux-gnu").env("XKB_CONFIG_ROOT", "/usr/share/X11/xkb");
    let chroot = CString::new(root.as_os_str().as_encoded_bytes()).unwrap();
    let enter = chroot.clone();
    unsafe { cmd.pre_exec(move || {
        if libc::chroot(enter.as_ptr()) != 0 || libc::chdir(c"/".as_ptr()) != 0 { return Err(io::Error::last_os_error()); }
        for fd in fds { if libc::fcntl(fd, libc::F_SETFD, 0) < 0 { return Err(io::Error::last_os_error()); } }
        Ok(())
    }); }
    let _xwayland = OwnedChild(cmd.spawn()?);
    drop(wm); drop(wayland); drop(listener);
    let mut cmd = Command::new("/test/x11-client");
    cmd.env("DISPLAY", ":97").env("LD_LIBRARY_PATH", "/usr/lib/x86_64-linux-gnu");
    unsafe { cmd.pre_exec(move || {
        if libc::chroot(chroot.as_ptr()) != 0 || libc::chdir(c"/".as_ptr()) != 0 { return Err(io::Error::last_os_error()); }
        Ok(())
    }); }
    let _client = OwnedChild(cmd.spawn()?);
    let deadline = Instant::now() + Duration::from_secs(10);
    while Instant::now() < deadline {
        let snapshot = server.snapshot();
        for window in &snapshot.windows {
            println!("window title={:?} size={}x{} images={}", window.title, window.width, window.height, window.scene.len());
            if !window.scene.is_empty() { println!("native-runtime-xwm: buffer attached"); return Ok(()); }
        }
        thread::sleep(Duration::from_millis(50));
    }
    println!("native-runtime-xwm: no buffer attached");
    Ok(())
}
