#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Native host Wayland acceptance, called by validate-amd64-desktop.py.

Original Weston runs in the a private filesystem separate from Xvfb. Its X11
backend is only the outer test display/input device; Trames connects through
Wayland. Neither compositor accesses host DRM or modifies host installation.
"""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time


def run_cases(base,wsi,sdk,root,out,env,runner,cases,d,record):
    # Do not replace loader/library files mapped by the already-running Xvfb.
    xserver_root = root
    root = root.parent/'weston'; root.mkdir()
    shutil.copytree(xserver_root/'usr/share/X11/xkb',root/'usr/share/X11/xkb')
    (root/'tmp').mkdir(mode=0o1777)
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    paths = [sdk/'usr/lib/x86_64-linux-gnu',sdk/'usr/lib/x86_64-linux-gnu/weston',
        base/'host/lib',wsi/'host/lib']
    linkage_env = os.environ | {'LD_LIBRARY_PATH':':'.join(map(str,paths))}
    inputs = {}
    def install(source,target):
        dst = root/target.lstrip('/'); dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source,dst); inputs[target] = dict(source=str(source),sha256=digest(source))
    modules = [sdk/'usr/lib/x86_64-linux-gnu'/directory/name for directory,name in [
        ('libweston-14','x11-backend.so'),('weston','kiosk-shell.so'),('weston','desktop-shell.so')]]
    executables = [(sdk/'usr/bin/weston','/usr/bin/weston'),
        (sdk/'usr/libexec/weston-desktop-shell','/usr/libexec/weston-desktop-shell'),
        (base/'input-method','/test/input-method')]
    dependencies = set()
    for source,target in executables+[(p,'/'+str(p.relative_to(sdk))) for p in modules]:
        install(source,target)
        linkage = subprocess.check_output(['ldd',str(source)],env=linkage_env,text=True)
        assert 'not found' not in linkage,linkage
        for name in re.findall(r'(/[\w./+\-]+)',linkage):
            if Path(name).is_file(): dependencies.add(Path(name))
    for source in sorted(dependencies):
        target = '/lib64/ld-linux-x86-64.so.2' if source.name == 'ld-linux-x86-64.so.2' else '/usr/lib/x86_64-linux-gnu/'+source.name
        install(source,target)
    for source,target in [(sdk/'usr/share/weston','usr/share/weston'),
        (Path('/usr/share/fonts'),'usr/share/fonts'),(Path('/etc/fonts'),'etc/fonts')]:
        shutil.copytree(source,root/target,dirs_exist_ok=True)
    for name in ['run','dev','root']:
        (root/name).mkdir(exist_ok=True)
    (root/'run').chmod(0o700)
    os.mknod(root/'dev/null',0o020666,os.makedev(1,3))
    (root/'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\n')
    (out/'wayland-host-inputs.json').write_text(json.dumps(inputs,indent=2)+'\n')
    host_env = env | {'XDG_RUNTIME_DIR':'/run','HOME':'/root','XKB_CONFIG_ROOT':'/usr/share/X11/xkb',
        'LD_LIBRARY_PATH':'/usr/lib/x86_64-linux-gnu:/lib',
        'WESTON_MODULE_MAP':';'.join(p.name+'=/'+str(p.relative_to(sdk)) for p in modules)}
    native_env = env | {'XDG_RUNTIME_DIR':str(root/'run'),'WAYLAND_DISPLAY':'interop',
        'LD_LIBRARY_PATH':':'.join(map(str,paths))}
    def enter(): os.chroot(root); os.chdir('/')
    def send(child,line):
        child.child.stdin.write((line+'\n').encode()); child.child.stdin.flush()
    @contextlib.contextmanager
    def compositor(case,ime):
        config = '[core]\nidle-time=0\n[shell]\nlocking=false\npanel-position=none\n[input-method]\npath=/test/input-method\n'
        (root/'run/weston.ini').write_text(config); (case/'weston.ini').write_text(config)
        argv = ['/usr/bin/weston','--backend=x11','--renderer=pixman','--width=320','--height=240',
            '--shell='+('desktop-shell.so' if ime else 'kiosk-shell.so'),'--socket=interop','--config=/run/weston.ini']
        (case/'weston.command.json').write_text(json.dumps(argv,indent=2)+'\n')
        with (case/'weston.log').open('wb') as log:
            process = subprocess.Popen(argv,env=host_env,preexec_fn=enter,
                stdout=log,stderr=log,start_new_session=True)
            try:
                deadline = time.monotonic()+10
                while not (root/'run/interop').exists():
                    if process.poll() is not None or time.monotonic()>deadline: raise RuntimeError('Weston startup failed')
                    time.sleep(.02)
                while True:
                    try: d.probe(base/'probe',env,'*','focus'); break
                    except subprocess.CalledProcessError:
                        if time.monotonic()>deadline: raise
                        time.sleep(.02)
                yield
            finally:
                if process.poll() is None:
                    os.killpg(process.pid,signal.SIGTERM)
                    try: process.wait(timeout=3)
                    except subprocess.TimeoutExpired: os.killpg(process.pid,signal.SIGKILL); process.wait(timeout=3)
    for cpus in [1,4]:
        for operation in ['desktop','copy','paste','ime']:
            name = f'wayland-{cpus}-{operation}'
            if name not in cases: continue
            case = out/name; case.mkdir()
            child = peer = None
            try:
                with compositor(case,operation=='ime'):
                    if operation=='paste':
                        peer = d.Process([base/'host-interop-client'],native_env,case/'peer')
                        peer.expect(b'focus-in')
                        for pressed in [1,0]: d.probe(base/'probe',env,'*','key',40,pressed)
                        peer.expect(b'key 32 0')
                        send(peer,'value host 剪贴板 🧪'); send(peer,'copy'); peer.expect(b'copy-ready')
                    guest_root = case/'rootfs'; shutil.copytree(base/'rootfs',guest_root)
                    child = d.Process([runner,'run','--rootfs',guest_root,'--desktop','wayland',
                        '--desktop-renderer','software','--cpus',str(cpus),'--timeout-ms','45000',
                        '--','/test/interop-client'],native_env,case/'guest')
                    child.expect(b'focus-in')
                    if operation=='desktop':
                        d.pixels(base/'probe',env,'*',b'pixels 320 240 20c040\n')
                        for pressed in [1,0]: d.probe(base/'probe',env,'*','key',38,pressed)
                        child.expect(b'key 30 1'); child.expect(b'key 30 0')
                        d.pixels(base/'probe',env,'*',b'pixels 320 240 c04020\n')
                        d.probe(base/'probe',env,'*','motion',80,60)
                        for pressed in [1,0]: d.probe(base/'probe',env,'*','button',1,pressed)
                        child.expect(b'button 272 1'); child.expect(b'button 272 0')
                        d.pixels(base/'probe',env,'*',b'pixels 320 240 2040c0\n')
                        for pressed in [1,0]: d.probe(base/'probe',env,'*','button',4,pressed)
                        child.expect(b'scroll 0 -10')
                        d.probe(base/'probe',env,'*','resize',400,300); child.expect(b'size 400 300')
                        d.pixels(base/'probe',env,'*',b'pixels 400 300 2040c0\n')
                    elif operation=='copy':
                        for pressed in [1,0]: d.probe(base/'probe',env,'*','key',40,pressed)
                        child.expect(b'key 32 0'); send(child,'copy'); child.expect(b'clipboard-sent')
                        peer = d.Process([base/'host-interop-client'],native_env,case/'peer')
                        peer.expect(b'focus-in'); peer.expect(b'selection 1')
                        send(peer,'paste'); peer.expect('paste guest 剪贴板 ✅\n'.encode())
                    elif operation=='paste':
                        child.expect(b'selection 1'); send(child,'paste')
                        child.expect('paste host 剪贴板 🧪\n'.encode())
                    elif operation=='ime':
                        send(child,'text')
                        for marker in ['preedit 拼音','delete 3 0','commit 中文输入 ✅\n']:
                            child.expect(marker.encode())
                    send(child,'quit'); child.expect(b'interop-done'); child.finish()
                    if peer:
                        send(peer,'quit'); peer.expect(b'interop-done'); peer.finish()
                    record(dict(case=name,passed=True,native_wayland_host=True,operation=operation,renderer='software'))
            except Exception as error:
                record(dict(case=name,passed=False,error=str(error))); raise
            finally:
                for process in [child,peer]:
                    if process: process.close()
                shutil.rmtree(case/'rootfs',ignore_errors=True)
