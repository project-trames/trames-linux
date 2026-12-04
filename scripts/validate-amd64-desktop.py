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
import time

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--wsi-bundle',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--runner',type=Path,help='explicit prebuilt CLI matching build.json')
p.add_argument('--weston-sysroot',type=Path,help='checksum-verified original Debian Weston/Xwayland sysroot')
p.add_argument('--xterm-sysroot',type=Path,help='checksum-verified original Debian xterm sysroot')
p.add_argument('--wayland-host-sysroot',type=Path,help='original Weston host sysroot, independent of guest libc')
p.add_argument('--native-xwm-probe',type=Path,help='prebuilt native late-adoption regression directory with build.json')
p.add_argument('--case',action='append',choices=[f'kvm-{cpus}-{kind}' for cpus in [1,4] for kind in ['desktop','clipboard','xwayland','alarm','ime-wayland','ime-x11']]+[f'wayland-{cpus}-{kind}' for cpus in [1,4] for kind in ['desktop','copy','paste','ime']]+['native-alarm','native-xwm-adoption','terminal-weston','terminal-xterm'],
    help='run only selected cells; retain prior passing evidence for other cells')
a = p.parse_args()
base = Path(__file__).resolve().parent; wsi = a.wsi_bundle.resolve()
runner = a.runner.resolve() if a.runner else wsi/'trames'
if bool(a.weston_sysroot) != bool(a.xterm_sysroot): p.error('both application sysroots are required together')
applications = a.weston_sysroot is not None
if a.case and any('xwayland' in c or 'ime-' in c or c.startswith('terminal-') or c == 'native-xwm-adoption' for c in a.case) and not applications:
    p.error('application cases require both sysroots')
if a.case and 'native-xwm-adoption' in a.case and not a.native_xwm_probe:
    p.error('native-xwm-adoption requires --native-xwm-probe')
if a.native_xwm_probe and not applications:
    p.error('the native XWM probe requires both application sysroots')
wayland_host = bool(a.case and any(c.startswith('wayland-') for c in a.case))
wayland_sdk = a.wayland_host_sysroot or a.weston_sysroot
if wayland_host and not wayland_sdk: p.error('Wayland host cases require --wayland-host-sysroot')
out = a.output.resolve(); out.mkdir(parents=True,exist_ok=False)
digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
directories = [base,wsi]+([a.weston_sysroot.resolve(),a.xterm_sysroot.resolve()] if applications else [])
if wayland_host: directories.append(wayland_sdk.resolve())
for directory in dict.fromkeys(directories):
    subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=directory,check=True,stdout=subprocess.DEVNULL)
build = json.loads((base/'build.json').read_text())
assert digest(runner) == build['runner_sha256']
if a.wayland_host_sysroot:
    assert digest(a.wayland_host_sysroot/'SHA256SUMS') == build['wayland_host_manifest_sha256']
if applications: assert build.get('xwayland') and build.get('guest_libc') == 'glibc'
ime = build.get('ime',False) and (not a.case or any('ime-' in c for c in a.case))
if a.case and any('ime-' in c for c in a.case): assert ime, 'IME fixtures missing'
if ime:
    peer = json.loads((base/'xim-peer-build.json').read_text())
    assert peer['runtime_commit'] == build['runtime_commit']
    assert digest(base/'xim-peer') == peer['binary_sha256']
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
            if ime: env['XMODIFIERS'] = '@im=trames-test'
            doctor = subprocess.run([runner,'doctor','--json','--require-kvm'],env=env,capture_output=True,timeout=10)
            (out/'doctor.stdout').write_bytes(doctor.stdout); (out/'doctor.stderr').write_bytes(doctor.stderr); doctor.check_returncode()
            def guest(cpus,fixture,case):
                root = temp/'guest'; shutil.copytree(base/'rootfs',root,dirs_exist_ok=True)
                return d.Process([runner,'run','--rootfs',root,'--desktop','x11',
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
            if wayland_host:
                spec = importlib.util.spec_from_file_location('wayland_host',base/'validate-amd64-wayland-host.py')
                wh = importlib.util.module_from_spec(spec); spec.loader.exec_module(wh)
                def record(row):
                    rows.append(row); save(False); print(row['case']+(': passed' if row['passed'] else ': failed'),flush=True)
                wh.run_cases(base,wsi,wayland_sdk.resolve(),xroot,out,env,runner,a.case,d,record)
            if applications and (not a.case or any(not c.startswith('wayland-') for c in a.case)):
                name = 'application-setup'
                sdk = a.weston_sysroot.resolve(); xterm = a.xterm_sysroot.resolve()
                for binary,directory in [('Xwayland',sdk),('weston-terminal',sdk),('xterm',xterm)]:
                    assert digest(directory/'usr/bin'/binary) == build['application_binaries'][binary]
                template = temp/'applications'; shutil.copytree(base/'rootfs',template)
                sources = {}; app_deps = set()
                library_path = ':'.join(str(p) for p in [xterm/'usr/lib/x86_64-linux-gnu',
                    sdk/'usr/lib/x86_64-linux-gnu',wsi/'host/lib',base/'host/lib'])
                def install(source,target):
                    dst = template/target.lstrip('/'); dst.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copy2(source,dst); sources[str(source)] = dict(target=target,sha256=digest(source))
                for source,target in [(sdk/'usr/bin/Xwayland','/usr/bin/Xwayland'),
                    (sdk/'usr/bin/weston-terminal','/usr/bin/weston-terminal'),
                    (xterm/'usr/bin/xterm','/usr/bin/xterm'),(wsi/'host/bin/xkbcomp','/usr/bin/xkbcomp')]+[
                    (Path('/bin')/name,'/bin/'+name) for name in ['sh','sleep','cat','rm']]:
                    install(source,target)
                    linkage = subprocess.check_output(['ldd',str(source)],env=os.environ|{'LD_LIBRARY_PATH':library_path},text=True)
                    assert 'not found' not in linkage, linkage
                    for path in re.findall(r'(/[\w./+\-]+)',linkage):
                        if Path(path).is_file(): app_deps.add(Path(path))
                for source in sorted(app_deps):
                    target = '/lib64/ld-linux-x86-64.so.2' if source.name == 'ld-linux-x86-64.so.2' else '/usr/lib/x86_64-linux-gnu/'+source.name
                    install(source,target)
                for source,target in [(wsi/'host/xkb','usr/share/X11/xkb'),
                    (sdk/'usr/share/weston','usr/share/weston'),(Path('/etc/fonts'),'etc/fonts'),
                    (Path('/usr/share/fonts'),'usr/share/fonts'),(xterm/'etc/X11/app-defaults','etc/X11/app-defaults')]:
                    shutil.copytree(source,template/target,dirs_exist_ok=True)
                helper = xterm/'usr/lib/x86_64-linux-gnu/utempter/utempter'
                if helper.exists(): install(helper,'/usr/lib/x86_64-linux-gnu/utempter/utempter')
                if ime:
                    for path in ['usr/share/X11/locale','usr/lib/locale/C.utf8']:
                        shutil.copytree(Path('/')/path,template/path,dirs_exist_ok=True)
                for directory in ['tmp','run','root','dev','proc','usr/bin']:
                    (template/directory).mkdir(parents=True,exist_ok=True)
                (template/'tmp').chmod(0o1777)
                (out/'application-sources.json').write_text(json.dumps(sources,indent=2)+'\n')
                (out/'application-rootfs.json').write_text(json.dumps({str(f.relative_to(template)):digest(f)
                    for f in sorted(template.rglob('*')) if f.is_file()},indent=2)+'\n')
                name = 'native-xwm-adoption'
                if a.native_xwm_probe and (not a.case or name in a.case):
                    directory = a.native_xwm_probe.resolve(); binary = directory/'xwm-adoption'
                    manifest = json.loads((directory/'build.json').read_text())
                    assert manifest['runtime_commit'] == build['runtime_commit']
                    assert digest(binary) == manifest['binary_sha256']
                    (out/'native-xwm-build.json').write_text(json.dumps(manifest,indent=2)+'\n')
                    root = temp/name; shutil.copytree(template,root)
                    os.mknod(root/'dev/null',0o020666,os.makedev(1,3))
                    child = d.Process([binary,root],env,out/name)
                    try:
                        child.expect(b'mapped-before-xwm\n',seconds=15)
                        child.expect(b'adopted-initial-pixel\n',seconds=10)
                        child.expect(b'adopted-repaint-pixel\n',seconds=10)
                        child.finish()
                        assert digest(binary) == manifest['binary_sha256']
                        rows.append(dict(case=name,passed=True,native_only=True,
                            late_mapping=True,initial_pixel=True,repaint_pixel=True))
                        save(False); print(name+': passed',flush=True)
                    finally: child.close()
                prefix = 'trames-xwayland :0 -ac >&2 & xpid=$!; trap "kill $xpid" EXIT; while [ ! -S /tmp/.X11-unix/X0 ]; do sleep .05; done; '
                def app(cpus,command,case):
                    root = temp/case.name; shutil.copytree(template,root)
                    return d.Process([runner,'run','--rootfs',root,'--desktop','x11',
                        '--desktop-renderer','software','--xwayland-launcher',base/'launcher',
                        *(['--setenv','LC_ALL=C.UTF-8'] if ime else []),
                        '--cpus',cpus,'--timeout-ms','60000','--','/bin/sh','-ec',command],env,case)
                for cpus in [1,4]:
                    name = f'kvm-{cpus}-xwayland'
                    if a.case and name not in a.case: continue
                    child = app(cpus,prefix+'DISPLAY=:0 /test/x11-client',out/name)
                    try:
                        details = d.interaction(child,base/'probe',env,x11=True)
                        rows.append(dict(case=name,passed=True,**details)); save(False); print(name+': passed',flush=True)
                    finally: child.close()
                if ime:
                    for cpus in [1,4]:
                        for x11 in [False,True]:
                            name = f'kvm-{cpus}-ime-'+('x11' if x11 else 'wayland')
                            if a.case and name not in a.case: continue
                            im = d.Process([base/'xim-peer','host_xim_peer','--ignored','--exact','--nocapture'],env,out/(name+'-im'))
                            child = None
                            try:
                                im.expect(b'xim-ready')
                                command = prefix+'DISPLAY=:0 /test/xim-client' if x11 else '/test/interop-client'
                                child = app(cpus,command,out/name)
                                if x11:
                                    child.expect(b'guest-xim-ready')
                                    title = 'Trames XIM acceptance'
                                else:
                                    child.expect(b'size ')
                                    title = d.TITLE
                                    d.pixels(base/'probe',env,title,b'pixels 240 160 20c040\n')
                                d.probe(base/'probe',env,title,'focus')
                                if not x11:
                                    child.expect(b'focus-in'); send(child,'text')
                                im.expect(b'xim-focus')
                                if x11:
                                    subprocess.run([base/'xim-control'],env=env,check=True,timeout=10)
                                    child.expect('guest-xim-commit 中文输入 ✅\n'.encode())
                                else:
                                    for code,marker in [(39,'preedit 拼音'),(36,'commit 中文输入 ✅\n')]:
                                        for pressed in [1,0]: d.probe(base/'probe',env,title,'key',code,pressed)
                                        child.expect(marker.encode())
                                    send(child,'quit'); child.expect(b'interop-done')
                                child.finish()
                                rows.append(dict(case=name,passed=True,utf8_commit=True,
                                    preedit_observed=not x11,original_xlib=x11))
                                save(False); print(name+': passed',flush=True)
                            finally:
                                if child: child.close()
                                im.close()
                for x11 in [False,True]:
                    name = 'terminal-'+('xterm' if x11 else 'weston')
                    if a.case and name not in a.case: continue
                    title = 'Trames terminal acceptance' if x11 else '*'
                    program = prefix+'DISPLAY=:0 xterm -T "Trames terminal acceptance" -fa monospace -e /bin/sh' if x11 else 'weston-terminal --shell=/bin/sh'
                    command = 'rm -f /tmp/gui-result; ('+program+') & pid=$!; while [ ! -f /tmp/gui-result ]; do sleep .05; done; cat /tmp/gui-result; kill "$pid"; wait "$pid" || :; echo cli-survived; read reply; [ "$reply" = resume ]'
                    child = app(4,command,out/name)
                    try:
                        deadline = time.monotonic()+30
                        while True:
                            try: d.probe(base/'probe',env,title,'focus'); break
                            except subprocess.CalledProcessError:
                                child.drain(.05)
                                if time.monotonic()>deadline: raise RuntimeError('terminal window missing '+title)
                        d.type_text(base/'probe',env,title,'echo guiok >/tmp/gui-result\n')
                        child.expect(b'guiok\n'); child.expect(b'cli-survived\n'); assert child.child.poll() is None
                        send(child,'resume'); child.finish()
                        rows.append(dict(case=name,passed=True,keyboard_shell_command=True,cli_survives=True)); save(False); print(name+': passed',flush=True)
                    finally: child.close()
            for cpus in [0,1,4]:
                name = f'kvm-{cpus}-alarm' if cpus else 'native-alarm'
                if not a.case or name not in a.case: continue
                argv = [base/'alarm-client'] if not cpus else [runner,'run','--rootfs',base/'rootfs',
                    '--cpus',str(cpus),'--timeout-ms','10000','--','/test/alarm-client']
                case = out/name; case.mkdir()
                (case/'command.json').write_text(json.dumps(list(map(str,argv)),indent=2)+'\n')
                result = subprocess.run(argv,env=env,capture_output=True,timeout=15)
                (case/'stdout').write_bytes(result.stdout); (case/'stderr').write_bytes(result.stderr)
                result.check_returncode()
                assert result.stdout == b'alarm: scalar-width rounding shared-itimer errno signal passed\n'
                rows.append(dict(case=name,passed=True,headless=True)); save(False); print(name+': passed',flush=True)
            assert digest(runner) == build['runner_sha256']
            assert rows, 'no cases executed'
            if a.case: assert {r['case'] for r in rows} == set(a.case)
            save(True)
        except Exception as error:
            if not rows or rows[-1]['passed']: rows.append(dict(case=locals().get('name','startup'),passed=False,error=str(error)))
            save(False); raise
        finally:
            if server.poll() is None:
                os.killpg(server.pid,signal.SIGTERM)
                try: server.wait(timeout=3)
                except subprocess.TimeoutExpired: os.killpg(server.pid,signal.SIGKILL); server.wait(timeout=3)
