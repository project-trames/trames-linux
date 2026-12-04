#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run original X11/Vulkan pixel and lifecycle probes with a private Xvfb."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import re
import selectors
import shutil
import signal
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parent
os.chdir(root)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--driver', choices=['intel', 'lavapipe'], required=True,
    help='explicit native driver; software results never imply physical GPU presentation')
args = parser.parse_args()
subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], check=True, stdout=subprocess.DEVNULL)
profile = json.loads((root / 'vulkan-profile.json').read_text())
out = root / ('wsi-' + args.driver)
out.mkdir()
results = []

def stop(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=3)


def ready(stream, expected, process, seconds=25):
    data = b''
    deadline = time.monotonic() + seconds
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        while expected not in data:
            left = deadline - time.monotonic()
            if left <= 0 or not selector.select(left):
                raise TimeoutError(('readiness', data, process.poll()))
            block = os.read(stream.fileno(), 65536)
            if not block:
                raise RuntimeError(('early exit', data, process.poll()))
            data += block
    return data


def record(case, **extra):
    results.append(dict(case=case, passed=True, guest_libc=profile['guest_libc'],
        driver=args.driver, physical_gpu_qualified=args.driver == 'intel', **extra))
    (out / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
    print(json.dumps(results[-1]), flush=True)

with tempfile.TemporaryDirectory(prefix='wsi-', dir=root) as temporary:
    temp = Path(temporary)
    # Xvfb's compiled /usr/bin/xkbcomp path is retained inside a private root.
    # Copy runtime libraries; do not install files or mount over host directories.
    xroot = temp / 'xserver'
    def copy(source, target):
        destination = xroot / target.lstrip('/')
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    deps = set()
    libenv = os.environ | {'LD_LIBRARY_PATH': str(root / 'host/lib')}
    for source, target in [(root / 'host/bin/Xvfb', '/usr/bin/Xvfb'),
                           (root / 'host/bin/xkbcomp', '/usr/bin/xkbcomp'),
                           (Path('/bin/sh'), '/bin/sh')]:
        copy(source, target)
        linkage = subprocess.check_output(['ldd', str(source)], env=libenv, text=True)
        assert 'not found' not in linkage, linkage
        for path in re.findall(r'(/[\w./+\-]+)', linkage):
            resolved = Path(path)
            if resolved.is_file():
                deps.add(resolved)
    for path in sorted(deps):
        target = '/lib/' + path.name if path.is_relative_to(root / 'host/lib') else str(path)
        copy(path, target)
    (out / 'host-dependencies.json').write_text(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(deps)}, indent=2) + '\n')
    shutil.copytree(root / 'host/xkb', xroot / 'usr/share/X11/xkb')
    (xroot / 'tmp').mkdir(mode=0o1777)
    (xroot / 'var/lib/xkb').mkdir(parents=True)
    xdg = temp / 'xdg'; xdg.mkdir(mode=0o700)
    manifest = temp / 'driver.json'
    driver = 'libvulkan_intel.so' if args.driver == 'intel' else 'libvulkan_lvp.so'
    manifest.write_text(json.dumps({'file_format_version':'1.0.0','ICD':{
        'api_version':'1.3.0','library_path':str(root / 'host' / driver)}}))
    env = os.environ | {'XDG_RUNTIME_DIR':str(xdg), 'LC_ALL':'C',
        'VK_DRIVER_FILES':str(manifest), 'VK_ICD_FILENAMES':str(manifest),
        'MESA_SHADER_CACHE_DISABLE':'true', 'LP_NUM_THREADS':'1'}
    def enter_xroot():
        os.chroot(xroot)
        os.chdir('/')
    read_fd, write_fd = os.pipe()
    with (out / 'xvfb.log').open('wb') as log:
        xvfb = subprocess.Popen(['/usr/bin/Xvfb', '-displayfd', str(write_fd),
            '-screen','0','640x480x24','-nolisten','tcp','-noreset','-extension','GLX'],
            preexec_fn=enter_xroot, pass_fds=(write_fd,), start_new_session=True,
            env={'PATH':'/usr/bin:/bin','LD_LIBRARY_PATH':'/lib'}, stdout=log, stderr=log)
        os.close(write_fd)
        try:
            with os.fdopen(read_fd, 'rb', buffering=0) as stream:
                display = ready(stream, b'\n', xvfb).decode().strip()
            assert display.isdecimal(), display
            env['DISPLAY'] = ':' + display
            record('private-xvfb-started')
            def render(name, command, title, close=False):
                case = out / name; case.mkdir()
                with (case / 'stderr').open('wb') as stderr:
                    p = subprocess.Popen(list(map(str, command)), env=env, stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE, stderr=stderr, start_new_session=True)
                    try:
                        output = ready(p.stdout, b'wsi-ready frames=16\n', p)
                        deadline = time.monotonic() + 5
                        while True:
                            pixels = subprocess.run([str(root / 'x11-probe'), title], env=env,
                                capture_output=True, timeout=5)
                            (case / 'pixels.stdout').write_bytes(pixels.stdout)
                            (case / 'pixels.stderr').write_bytes(pixels.stderr)
                            if pixels.returncode == 0:
                                break
                            if time.monotonic() >= deadline:
                                raise RuntimeError(('window pixels', pixels.stderr))
                            time.sleep(0.02)
                        assert pixels.stdout == b'pixels: 320x240 green\n'
                        if close:
                            subprocess.run([str(root / 'x11-probe'), title, 'close'], env=env,
                                check=True, timeout=5)
                            # Keep stdin open: the host window event must end the session.
                            p.wait(timeout=15)
                        else:
                            p.stdin.write(b'q'); p.stdin.flush()
                        rest, _ = p.communicate(timeout=15)
                        output += rest
                        (case / 'stdout').write_bytes(output)
                        assert p.returncode == 0, p.returncode
                        assert close or b'wsi: ok\n' in output
                        record(name, frames=16, pixels=pixels.stdout.decode().strip(), host_close=close)
                    finally:
                        stop(p)
                        p.stdin.close(); p.stdout.close()
            render('native', [root / 'wsi-native'], 'Trames WSI native')
            for cpus, close in [(1,False),(4,False),(4,True)]:
                name = f'kvm-{cpus}' + ('-close' if close else '')
                scratch = temp / name
                shutil.copytree(root / 'rootfs', scratch)
                render(name, [root / 'trames','run','--cpus',cpus,'--rootfs',scratch,
                    '--vulkan-icd',root / 'libtrames_vulkan_icd.so','--display','x11',
                    '--display-size','320x240','--timeout-ms','40000','--setenv',
                    'VK_DRIVER_FILES=/usr/share/vulkan/icd.d/trames.json','--','/test/wsi'],
                    'Trames Linux', close)
        finally:
            stop(xvfb)
print('amd64 X11 Vulkan pixel acceptance passed', flush=True)
