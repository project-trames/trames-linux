#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prebuilt amd64 guest Wayland -> host X11 software desktop acceptance.

Run as root in a bounded cgroup. A private Xvfb chroot retains its original
xkbcomp path without changing the host. No compilation or package installation.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import subprocess
import tempfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--wsi-bundle',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--case',action='append',choices=[f'kvm-{cpus}-{kind}' for cpus in [1,4] for kind in ['desktop','clipboard']],
    help='run only selected cells; retain prior passing evidence for other cells')
a = p.parse_args()
base = Path(__file__).resolve().parent; wsi = a.wsi_bundle.resolve()
out = a.output.resolve(); out.mkdir(parents=True,exist_ok=False)
digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
for directory in [base,wsi]:
    subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=directory,check=True,stdout=subprocess.DEVNULL)
build = json.loads((base/'build.json').read_text())
assert digest(wsi/'trames') == build['runner_sha256']
assert digest(wsi/'SHA256SUMS') == build['wsi_manifest_sha256']
spec = importlib.util.spec_from_file_location('desktop',base/'validate-desktop.py')
d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)
rows = []
def save(complete):
    (out/'results.json').write_text(json.dumps(dict(complete=complete,rows=rows,
        passed=complete and all(r['passed'] for r in rows),physical_gpu_qualified=False,
        runner_sha256=build['runner_sha256'],guest_libc=build.get('guest_libc','glibc'),selected_cases=a.case),indent=2)+'\n')
def send(child,line):
    child.child.stdin.write((line+'\n').encode()); child.child.stdin.flush()
with tempfile.TemporaryDirectory(prefix='amd64-desktop-',dir=out) as temporary:
    temp = Path(temporary); xroot = temp/'xserver'
    def copy(source,target):
        dst = xroot/target.lstrip('/'); dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(source,dst)
    deps = set()
    libenv = os.environ | {'LD_LIBRARY_PATH':str(wsi/'host/lib')}
    for source,target in [(wsi/'host/bin/Xvfb','/usr/bin/Xvfb'),(wsi/'host/bin/xkbcomp','/usr/bin/xkbcomp'),(Path('/bin/sh'),'/bin/sh')]:
        copy(source,target)
        linkage = subprocess.check_output(['ldd',str(source)],env=libenv,text=True)
        assert 'not found' not in linkage, linkage
        for path in re.findall(r'(/[\w./+\-]+)',linkage):
            if Path(path).is_file(): deps.add(Path(path))
    for path in sorted(deps):
        copy(path,'/lib/'+path.name if path.is_relative_to(wsi/'host/lib') else str(path))
    (out/'host-dependencies.json').write_text(json.dumps({str(f):digest(f) for f in sorted(deps)},indent=2)+'\n')
    shutil.copytree(wsi/'host/xkb',xroot/'usr/share/X11/xkb')
    (xroot/'tmp').mkdir(mode=0o1777); (xroot/'var/lib/xkb').mkdir(parents=True)
    xdg = temp/'xdg'; xdg.mkdir(mode=0o700)
    env = os.environ | {'LC_ALL':'C.UTF-8','XDG_RUNTIME_DIR':str(xdg),
        'LD_LIBRARY_PATH':str(base/'host/lib'), 'XKB_CONFIG_ROOT':str(wsi/'host/xkb')}
    def enter(): os.chroot(xroot); os.chdir('/')
    read,write = os.pipe()
    with (out/'xvfb.log').open('wb') as log:
        server = subprocess.Popen(['/usr/bin/Xvfb','-displayfd',str(write),'-screen','0','640x480x24',
            '-nolisten','tcp','-noreset','-extension','GLX'],preexec_fn=enter,pass_fds=(write,),
            start_new_session=True,env={'PATH':'/usr/bin:/bin','LD_LIBRARY_PATH':'/lib'},stdout=log,stderr=log)
        os.close(write)
        try:
            with os.fdopen(read,'rb',buffering=0) as stream,selectors.DefaultSelector() as selector:
                selector.register(stream,selectors.EVENT_READ)
                assert selector.select(10), 'Xvfb startup timeout'
                display = stream.readline().decode().strip(); assert display.isdecimal(), display
            env['DISPLAY'] = ':'+display
            doctor = subprocess.run([wsi/'trames','doctor','--json','--require-kvm'],env=env,capture_output=True,timeout=10)
            (out/'doctor.stdout').write_bytes(doctor.stdout); (out/'doctor.stderr').write_bytes(doctor.stderr); doctor.check_returncode()
            def guest(cpus,fixture,case):
                root = temp/'guest'; shutil.copytree(base/'rootfs',root,dirs_exist_ok=True)
                return d.Process([wsi/'trames','run','--rootfs',root,'--desktop','x11',
                    '--desktop-renderer','software','--cpus',cpus,'--timeout-ms','45000','--','/test/'+fixture],env,case)
            for cpus in [1,4]:
                name = f'kvm-{cpus}-desktop'
                if not a.case or name in a.case:
                    child = guest(cpus,'desktop-client',out/name)
                    try:
                        details = d.interaction(child,base/'probe',env)
                        rows.append(dict(case=name,passed=True,**details)); save(False); print(name+': passed',flush=True)
                    finally: child.close()
                name = f'kvm-{cpus}-clipboard'
                if a.case and name not in a.case: continue
                child = guest(cpus,'interop-client',out/name); owner = None
                try:
                    child.expect(b'size ')
                    # Guest configure acknowledgement precedes native window creation.
                    # Wait for actual host pixels before sending native focus.
                    d.pixels(base/'probe',env,d.TITLE,b'pixels 240 160 20c040\n')
                    d.probe(base/'probe',env,d.TITLE,'focus'); child.expect(b'focus-in')
                    send(child,'copy'); child.expect(b'clipboard-sent')
                    value = subprocess.check_output([base/'xclip','get'],env=env,timeout=10)
                    (out/name/'host-paste.stdout').write_bytes(value)
                    assert value == 'guest 剪贴板 ✅\n'.encode(), value
                    start = len(child.data)
                    owner = d.Process([base/'xclip','own','host 剪贴板 🧪'],env,out/(name+'-owner'))
                    owner.expect(b'owner-ready'); child.expect(b'selection 1',after=start)
                    send(child,'paste'); child.expect('paste host 剪贴板 🧪\n'.encode())
                    send(child,'quit'); child.expect(b'interop-done'); child.finish()
                    rows.append(dict(case=name,passed=True,clipboard_both_directions=True,utf8=True)); save(False); print(name+': passed',flush=True)
                finally:
                    child.close()
                    if owner: owner.close()
            assert digest(wsi/'trames') == build['runner_sha256']
            save(True)
        except Exception as error:
            rows.append(dict(case=locals().get('name','startup'),passed=False,error=str(error))); save(False); raise
        finally:
            if server.poll() is None:
                os.killpg(server.pid,signal.SIGTERM)
                try: server.wait(timeout=3)
                except subprocess.TimeoutExpired: os.killpg(server.pid,signal.SIGKILL); server.wait(timeout=3)
