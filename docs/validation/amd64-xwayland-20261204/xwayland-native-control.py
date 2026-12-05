#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Intel GPU X11 pixel/lifecycle acceptance in a private Weston/Xwayland root.

Run under unshare --mount --propagation private, as root, in a bounded cgroup.
The separately supplied Debian Weston sysroot must include SHA256SUMS.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import selectors
import shutil
import signal
import stat
import subprocess
import tempfile
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--weston-sysroot', type=Path, required=True)
parser.add_argument('--intel-icd', type=Path, required=True,
    help='explicit Intel ICD within the checksum-verified Weston sysroot')
a = parser.parse_args()
base = Path(__file__).resolve().parent
sdk = a.weston_sysroot.resolve()
icd = a.intel_icd.resolve()
assert icd.is_relative_to(sdk), 'Intel ICD must be inside the supplied sysroot'
icd_hash = hashlib.sha256(icd.read_bytes()).hexdigest()
assert icd_hash + '  ' + str(icd.relative_to(sdk)) in (sdk/'SHA256SUMS').read_text().splitlines()
assert os.readlink('/proc/self/ns/mnt') != os.readlink('/proc/1/ns/mnt'), 'private mount namespace required'
subprocess.run(['mount', '--make-rprivate', '/'], check=True)
for directory in [base, sdk]:
    subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], cwd=directory, check=True, stdout=subprocess.DEVNULL)
profile = json.loads((base / 'vulkan-profile.json').read_text())
output = base / 'xwayland-native-shm-control'; output.mkdir()
root = Path(tempfile.mkdtemp(prefix='weston-', dir=base))
mounts = []
records = []
weston = None

def bind(source, target):
    dst = root / target.lstrip('/'); dst.mkdir(parents=True, exist_ok=True)
    subprocess.run(['mount', '--bind', str(source), str(dst)], check=True)
    mounts.append(dst)
    subprocess.run(['mount', '-o', 'remount,bind,ro', str(dst)], check=True)

def stop(process):
    if process is not None and process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL); process.wait(timeout=3)

def record(case, **extra):
    records.append(dict(case=case, passed=True, guest_libc=profile['guest_libc'],
        driver='intel', driver_sha256=icd_hash, display='weston-gl-xwayland', **extra))
    (output / 'results.json').write_text(json.dumps(records, indent=2) + '\n')
    print(json.dumps(records[-1]), flush=True)

def ready(process):
    data = b''; deadline = time.monotonic() + 25
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while b'wsi-ready frames=16\n' not in data:
            left = deadline - time.monotonic()
            if left <= 0 or not selector.select(left):
                raise TimeoutError(('render readiness', data))
            block = os.read(process.stdout.fileno(), 65536)
            if not block:
                raise RuntimeError(('renderer exited', process.poll(), data))
            data += block
    return data

try:
    for source, target in [('/usr/lib','/usr/lib'),('/lib','/lib'),('/lib64','/lib64'),
        ('/sys','/sys'),('/proc','/proc'),('/usr/share/glvnd','/usr/share/glvnd'),
        (sdk,'/opt/sdk'),(sdk/'usr/libexec','/usr/libexec'),(base/'host','/opt/host'),
        (base/'host/xkb','/usr/share/X11/xkb'),(sdk/'usr/share/weston','/usr/share/weston'),
        ('/usr/share/fonts','/usr/share/fonts'),('/etc/fonts','/etc/fonts')]:
        bind(source, target)
    for directory in ['usr/bin','bin','dev/dri','dev/shm','tmp/.X11-unix','var/lib/xkb']:
        (root / directory).mkdir(parents=True, exist_ok=True)
    os.chmod(root/'tmp', 0o1777); os.chmod(root/'dev/shm', 0o1777)
    for name, major, minor in [('null',1,3),('zero',1,5),('random',1,8),('urandom',1,9)]:
        os.mknod(root/'dev'/name, stat.S_IFCHR | 0o666, os.makedev(major,minor))
    node = Path('/dev/dri/renderD128').stat()
    assert stat.S_ISCHR(node.st_mode)
    os.mknod(root/'dev/dri/renderD128', stat.S_IFCHR | 0o600, node.st_rdev)
    for source, target in [(sdk/'usr/bin/weston','usr/bin/weston'),
        (base/'host/bin/xkbcomp','usr/bin/xkbcomp'),(Path('/bin/sh'),'bin/sh')]:
        shutil.copy2(source, root/target)
    launcher = root/'usr/bin/Xwayland'
    launcher.write_text('#!/bin/sh\nexport WAYLAND_DEBUG=client\nexec /opt/sdk/usr/bin/Xwayland "$@" -shm -auth /run/Xauthority -nolisten tcp\n')
    launcher.chmod(0o700)
    (root/'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\n')
    (root/'etc/group').write_text('root:x:0:\n')
    (root/'run').mkdir(mode=0o700)
    modules = {p.name:'/opt/sdk/'+str(p.relative_to(sdk)) for p in
        list((sdk/'usr/lib/x86_64-linux-gnu/libweston-14').glob('*.so')) +
        list((sdk/'usr/lib/x86_64-linux-gnu/weston').glob('*.so'))}
    env = os.environ | {'XDG_RUNTIME_DIR':'/run','XKB_CONFIG_ROOT':'/opt/host/xkb',
        'WESTON_MODULE_MAP':';'.join(k+'='+v for k,v in modules.items()),
        'LD_LIBRARY_PATH':'/opt/sdk/usr/lib/x86_64-linux-gnu:/opt/sdk/usr/lib/x86_64-linux-gnu/weston:/opt/host/lib',
        'MESA_SHADER_CACHE_DISABLE':'true','LIBGL_DRIVERS_PATH':'/usr/lib/x86_64-linux-gnu/dri'}
    def enter():
        os.chroot(root); os.chdir('/')
    with (output/'weston.log').open('wb') as log:
        weston = subprocess.Popen(['/usr/bin/weston','--backend=headless','--renderer=gl',
            '--width=640','--height=480','--shell=desktop-shell.so','--xwayland','--no-config',
            '--idle-time=0','--socket=trames-weston'], env=env, preexec_fn=enter,
            stdout=log, stderr=log, start_new_session=True)
        deadline = time.monotonic() + 15
        while True:
            data = (output/'weston.log').read_text(errors='replace')
            found = re.search(r'xserver listening on display (:[0-9]+)', data)
            if found:
                break
            if weston.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError(data)
            time.sleep(0.05)
        assert 'GL renderer: Mesa Intel(R) UHD Graphics 600' in data, data
        assert 'Using rendering device: /dev/dri/renderD128' in data, data
        def field(value):
            return len(value).to_bytes(2, 'big') + value
        cookie = (65535).to_bytes(2,'big') + field(b'') + field(found[1][1:].encode()) + field(b'MIT-MAGIC-COOKIE-1') + field(os.urandom(16))
        authority = root/'run/Xauthority'; authority.write_bytes(cookie); authority.chmod(0o600)
        manifest = output/'intel.json'
        manifest.write_text(json.dumps({'file_format_version':'1.0.0','ICD':{
            'api_version':'1.3.0','library_path':str(icd)}}))
        client_env = os.environ | {'DISPLAY':found[1],'XAUTHORITY':str(authority),
            'LD_LIBRARY_PATH':str(sdk/'usr/lib/x86_64-linux-gnu'),
            'VK_DRIVER_FILES':str(manifest),'VK_ICD_FILENAMES':str(manifest),
            'MESA_SHADER_CACHE_DISABLE':'true','XDG_RUNTIME_DIR':str(root/'run')}
        record('intel-compositor-started')
        def render(name, command, title, close=False):
            case = output/name; case.mkdir()
            with (case/'stderr').open('wb') as stderr:
                process = subprocess.Popen(list(map(str, command)), env=client_env, stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=stderr, start_new_session=True)
                try:
                    data = ready(process)
                    deadline = time.monotonic() + 5
                    while True:
                        pixels = subprocess.run([str(base/'x11-probe'),title], env=client_env,
                            capture_output=True, timeout=5)
                        (case/'pixels.stdout').write_bytes(pixels.stdout)
                        (case/'pixels.stderr').write_bytes(pixels.stderr)
                        if pixels.returncode == 0:
                            break
                        if time.monotonic() > deadline:
                            raise RuntimeError(pixels.stderr)
                        time.sleep(0.02)
                    assert pixels.stdout == b'pixels: 320x240 green\n'
                    if close:
                        subprocess.run([str(base/'x11-probe'),title,'close'], env=client_env, check=True, timeout=5)
                        process.wait(timeout=15)  # stdin stays open until the host close event ends the session
                    else:
                        process.stdin.write(b'q'); process.stdin.flush()
                    rest, _ = process.communicate(timeout=15); data += rest
                    (case/'stdout').write_bytes(data)
                    assert process.returncode == 0, process.returncode
                    assert close or b'wsi: ok\n' in data
                    record(name, frames=16, physical_gpu_qualified=True,
                        pixels_sha256=hashlib.sha256(pixels.stdout).hexdigest(), host_close=close)
                finally:
                    stop(process); process.stdin.close(); process.stdout.close()
        executable = Path('/var/tmp/trames-amd64-xwayland-desktop-20261204/x11-client')
        with (output/'client.stderr').open('wb') as err:
            process = subprocess.Popen([executable],env=client_env,stdout=subprocess.PIPE,stderr=err,start_new_session=True)
            try:
                time.sleep(5)
                (output/'native-command.json').write_text(json.dumps([str(executable)]))
                (output/'native-binary.sha256').write_text(hashlib.sha256(executable.read_bytes()).hexdigest()+'\n')
            finally:
                stop(process)
                stdout,_ = process.communicate(timeout=3)
                (output/'client.stdout').write_bytes(stdout)

finally:
    stop(weston)
    failures = [str(path) for path in reversed(mounts) if subprocess.run(['umount',str(path)]).returncode]
    if failures:
        raise RuntimeError(('private mounts not released; retained temporary root',failures))
    shutil.rmtree(root)
print('native Xwayland SHM control observation finished', flush=True)
