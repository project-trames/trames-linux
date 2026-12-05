// SPDX-License-Identifier: GPL-3.0-or-later
// Native regression: hold the XWM's first root selection until a real X11
// window is already mapped, then verify initial and subsequent SHM pixels.
use std::{
    ffi::CString,
    io::{self, Read, Write},
    net::Shutdown,
    os::{fd::AsRawFd, unix::{net::UnixStream, process::CommandExt}},
    path::PathBuf,
    process::{Child, Command},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};
use trames_wayland::Server;
use x11rb::{connection::Connection, protocol::xproto::*, rust_connection::{DefaultStream, RustConnection}, wrapper::ConnectionExt as _};

struct OwnedChild(Child);
impl Drop for OwnedChild {
    fn drop(&mut self) { let _ = self.0.kill(); let _ = self.0.wait(); }
}
struct Relay {
    sockets: [UnixStream; 2],
    release: mpsc::SyncSender<()>,
    workers: Vec<thread::JoinHandle<io::Result<()>>>,
}
impl Drop for Relay {
    fn drop(&mut self) {
        let _ = self.release.try_send(());
        for s in &self.sockets { let _ = s.shutdown(Shutdown::Both); }
        for worker in self.workers.drain(..) { let _ = worker.join(); }
    }
}
fn relay(wm: UnixStream, xserver: UnixStream) -> io::Result<Relay> {
    // Server::connect_xwm returns a nonblocking guest-facing endpoint. This
    // diagnostic's dedicated forwarding threads use blocking exact reads.
    wm.set_nonblocking(false)?;
    let sockets = [wm.try_clone()?, xserver.try_clone()?];
    let (release, wait) = mpsc::sync_channel(1);
    let mut from_server = xserver.try_clone()?;
    let mut to_wm = wm.try_clone()?;
    let replies = thread::spawn(move || io::copy(&mut from_server, &mut to_wm).map(|_| ()));
    let requests = thread::spawn(move || {
        let mut wm = wm;
        let mut xserver = xserver;
        let mut hello = [0; 12];
        wm.read_exact(&mut hello)?;
        assert_eq!(hello[0], b'l');
        let padded = |at| (usize::from(u16::from_le_bytes([hello[at], hello[at + 1]])) + 3) & !3;
        let mut auth = vec![0; padded(6) + padded(8)];
        wm.read_exact(&mut auth)?;
        xserver.write_all(&hello)?;
        xserver.write_all(&auth)?;
        let mut held = false;
        loop {
            let mut header = [0; 4];
            wm.read_exact(&mut header)?;
            let bytes = usize::from(u16::from_le_bytes([header[2], header[3]])) * 4;
            assert!(bytes >= 4);
            let mut body = vec![0; bytes - 4];
            wm.read_exact(&mut body)?;
            if header[0] == 2 && !held { // ChangeWindowAttributes: claim the root.
                wait.recv_timeout(Duration::from_secs(10)).map_err(io::Error::other)?;
                held = true;
            }
            xserver.write_all(&header)?;
            xserver.write_all(&body)?;
        }
    });
    Ok(Relay { sockets, release, workers: vec![replies, requests] })
}
fn pixels(server: &Server, rgb: [u8; 3]) -> io::Result<(u64, u64)> {
    let until = Instant::now() + Duration::from_secs(5);
    while Instant::now() < until {
        for window in server.snapshot().windows {
            if window.title != "Late XWM adoption" { continue; }
            for image in window.scene {
                let Some(buffer) = image.buffer.shm() else { continue; };
                assert_eq!((buffer.width, buffer.height), (240, 160));
                let value = buffer.file.read_at(u64::from(buffer.stride) * 80 + 120 * 4, 4)?;
                if value[..3] == rgb { return Ok((window.id, window.revision)); }
            }
        }
        thread::sleep(Duration::from_millis(10));
    }
    Err(io::Error::other(format!("missing submitted pixel {rgb:?}")))
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = PathBuf::from(std::env::args_os().nth(1).expect("private rootfs"));
    std::fs::create_dir_all(root.join("tmp/.X11-unix"))?;
    std::env::set_current_dir(&root)?;
    // Match the guest's ordinary Xwayland listening mode. -listenfd defers
    // accepting clients until XWM setup, hiding this particular startup race.
    // Isolate Linux abstract sockets as well as the disposable filesystem root.
    if unsafe { libc::unshare(libc::CLONE_NEWNET) } != 0 { return Err(io::Error::last_os_error().into()); }
    let server = Server::new()?;
    let wm = server.connect_xwm(1, 0, 0)?;
    let (_, wayland) = server.connect(1, 0, 0)?;
    let (xwm, proxy) = UnixStream::pair()?;
    let relay = relay(wm, proxy)?;
    let fds = [xwm.as_raw_fd(), wayland.as_raw_fd()];
    let mut command = Command::new("/usr/bin/Xwayland");
    command.args([":97", "-rootless", "-shm", "-ac", "-nolisten", "tcp", "-wm", &fds[0].to_string()])
        .env("WAYLAND_SOCKET", fds[1].to_string()).env("WAYLAND_DEBUG", "client")
        .env("LD_LIBRARY_PATH", "/usr/lib/x86_64-linux-gnu").env("XKB_CONFIG_ROOT", "/usr/share/X11/xkb");
    let enter = CString::new(root.as_os_str().as_encoded_bytes())?;
    // Only the owned child enters the disposable root; inherited socket FDs
    // carry the original Xwayland protocol, never guest pointers.
    unsafe { command.pre_exec(move || {
        if libc::chroot(enter.as_ptr()) != 0 || libc::chdir(c"/".as_ptr()) != 0 { return Err(io::Error::last_os_error()); }
        for fd in fds { if libc::fcntl(fd, libc::F_SETFD, 0) < 0 { return Err(io::Error::last_os_error()); } }
        Ok(())
    }); }
    let _child = OwnedChild(command.spawn()?);
    drop(xwm); drop(wayland);
    let until = Instant::now() + Duration::from_secs(5);
    while !std::path::Path::new("tmp/.X11-unix/X97").exists() {
        assert!(Instant::now() < until, "Xwayland listener timeout");
        thread::sleep(Duration::from_millis(10));
    }
    let (stream, _) = DefaultStream::from_unix_stream(UnixStream::connect("tmp/.X11-unix/X97")?)?;
    let c = RustConnection::connect_to_stream(stream, 0)?;
    let screen = &c.setup().roots[0];
    let window = c.generate_id()?;
    c.create_window(0, window, screen.root, 0, 0, 240, 160, 0, WindowClass::INPUT_OUTPUT, screen.root_visual,
        &CreateWindowAux::new().background_pixel(0x20c040).event_mask(EventMask::EXPOSURE | EventMask::STRUCTURE_NOTIFY))?;
    c.change_property8(PropMode::REPLACE, window, AtomEnum::WM_NAME, AtomEnum::STRING, b"Late XWM adoption")?;
    c.map_window(window)?.check()?;
    assert_eq!(c.get_window_attributes(window)?.reply()?.map_state, MapState::VIEWABLE);
    // An unredirected rootless window is VIEWABLE but GetImage may return
    // BadMatch until Composite allocates its pixmap. Check submitted pixels
    // after adoption, rather than assuming a full-screen backing drawable.
    println!("mapped-before-xwm");
    relay.release.send(())?;
    let (id, revision) = pixels(&server, [0x40, 0xc0, 0x20])?;
    println!("adopted-initial-pixel");
    server.presented(id, revision, 1)?;
    c.change_window_attributes(window, &ChangeWindowAttributesAux::new().background_pixel(0x2040c0))?;
    c.clear_area(false, window, 0, 0, 0, 0)?.check()?;
    let (id, revision) = pixels(&server, [0xc0, 0x40, 0x20])?;
    server.presented(id, revision, 2)?;
    c.destroy_window(window)?.check()?;
    println!("adopted-repaint-pixel");
    Ok(())
}
