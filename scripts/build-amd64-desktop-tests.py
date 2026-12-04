#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-build existing Wayland/input/clipboard fixtures; no target compilation.

Uses an existing GNU amd64 WSI bundle for the unchanged CLI/private Xvfb.
Protocol bindings are the original scanner outputs retained in this repository.
"""
import argparse
import hashlib
import json
import platform
from pathlib import Path
import shlex
import shutil
import subprocess

p = argparse.ArgumentParser(description=__doc__)
for name in ['sysroot', 'desktop-sysroot', 'wsi-sysroot', 'wsi-bundle', 'out']:
    p.add_argument('--'+name, type=Path, required=True)
p.add_argument('--musl-sysroot',type=Path,help='optional Alpine musl/libc development sysroot')
p.add_argument('--musl-wayland-sysroot',type=Path,help='matching original Alpine Wayland/libffi libraries')
p.add_argument('--runner',type=Path,help='prebuilt CLI override, verified separately from the reused WSI bundle')
p.add_argument('--xwayland-launcher-sysroot',type=Path,help='musl development sysroot for the static Xwayland launcher; enables GNU guest X11 fixtures')
p.add_argument('--weston-sysroot',type=Path,help='original Debian Weston/Xwayland binaries to bind into the application manifest')
p.add_argument('--xterm-sysroot',type=Path,help='original Debian xterm binary to bind into the application manifest')
p.add_argument('--ime-sysroot', type=Path, help='original Xlib headers and shared library')
p.add_argument('--xim-peer', type=Path, help='prebuilt native XIM protocol peer directory')
p.add_argument('--wayland-host-sysroot',type=Path,help='original Weston host sysroot, independent of guest libc')
a = p.parse_args()
if bool(a.ime_sysroot) != bool(a.xim_peer): p.error('IME requires both --ime-sysroot and --xim-peer')
if a.ime_sysroot and not a.xwayland_launcher_sysroot: p.error('IME currently requires GNU application fixtures')
if bool(a.musl_sysroot) != bool(a.musl_wayland_sysroot):
    p.error('both musl sysroots are required together')
if a.xwayland_launcher_sysroot and a.musl_sysroot:
    p.error('the original distro Xwayland application gate currently requires a GNU guest')
if any([a.xwayland_launcher_sysroot,a.weston_sysroot,a.xterm_sysroot]) and not all([a.xwayland_launcher_sysroot,a.weston_sysroot,a.xterm_sysroot]):
    p.error('Xwayland application builds require launcher, Weston and xterm sysroots together')
repo = Path(__file__).resolve().parents[1]
out = a.out.resolve(); out.mkdir(parents=True, exist_ok=False)
sdk = a.sysroot.resolve(); libs = sdk/'usr/lib/x86_64-linux-gnu'
desktop = a.desktop_sysroot.resolve(); dlibs = desktop/'usr/lib/x86_64-linux-gnu'
wsi = a.wsi_sysroot.resolve(); wlibs = wsi/'usr/lib/x86_64-linux-gnu'
base = a.wsi_bundle.resolve()
digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
host = next(line[6:] for line in subprocess.check_output(['rustc','-vV'],text=True).splitlines() if line.startswith('host: '))
rust = Path(subprocess.check_output(['rustc','--print','sysroot'],text=True).strip())
linker = rust/f'lib/rustlib/{host}/bin/rust-lld'
wrapper = out/'ld.lld'
wrapper.write_text('#!/bin/sh\nexec '+shlex.quote(str(linker))+' -flavor gnu "$@"\n'); wrapper.chmod(0o700)
protocols = repo/'docs/validation/windows-20261127/interop-release/tools'
fixtures = repo/'tests/fixtures'
cc = ['clang','--target=x86_64-linux-gnu','--sysroot='+str(sdk),
      '--ld-path='+str(wrapper),'-nodefaultlibs','-nostartfiles','-O2','-Wall','-Wextra','-Werror',
      '-I'+str(protocols),'-I'+str(desktop/'usr/include'),'-I'+str(wsi/'usr/include'),'-I'+str(wsi/'usr/include/xcb'),
      '-L'+str(libs),'-L'+str(dlibs),'-L'+str(wlibs),'-pie',str(libs/'Scrt1.o'),str(libs/'crti.o')]
commands = {
    'desktop-client':[fixtures/'desktop-client.c',protocols/'xdg-shell-protocol.c','-l:libwayland-client.so.0'],
    'interop-client':[fixtures/'interop-client.c',protocols/'xdg-shell-protocol.c',protocols/'text-input-v3-protocol.c','-l:libwayland-client.so.0'],
    'host-interop-client':[fixtures/'interop-client.c',protocols/'xdg-shell-protocol.c',protocols/'text-input-v3-protocol.c','-l:libwayland-client.so.0'],
    'input-method':[fixtures/'interop-input-method.c',protocols/'input-method-v1-protocol.c','-l:libwayland-client.so.0'],
    'probe':[fixtures/'desktop-probe.c','-l:libxcb.so.1','-l:libxcb-xtest.so.0'],
    'xclip':[fixtures/'interop-xclip.c','-l:libxcb.so.1'],
}
if a.xwayland_launcher_sysroot:
    commands['x11-client'] = [fixtures/'desktop-x11.c','-l:libxcb.so.1']
    commands['alarm-client'] = [fixtures/'amd64-alarm.c']
if a.ime_sysroot:
    cc += ['-I'+str(a.ime_sysroot.resolve()/'usr/include'), '-L'+str(a.ime_sysroot.resolve()/'usr/lib/x86_64-linux-gnu')]
    commands['xim-client'] = [fixtures/'interop-xim-client.c', '-l:libX11.so.6', '-l:libxcb.so.1']
    commands['xim-control'] = [fixtures/'xim-control.c', '-l:libxcb.so.1', '-l:libxcb-xtest.so.0']
guest_cc = cc
guest_libs = libs
loader = '/lib64/ld-linux-x86-64.so.2'
if a.musl_sysroot:
    musl = a.musl_sysroot.resolve(); guest_libs = musl/'usr/lib'
    musl_wayland = a.musl_wayland_sysroot.resolve()/'usr/lib'
    loader = '/lib/ld-musl-x86_64.so.1'
    guest_cc = [arg.replace('--target=x86_64-linux-gnu','--target=x86_64-linux-musl')
        .replace('--sysroot='+str(sdk),'--sysroot='+str(musl))
        .replace('-L'+str(libs),'-L'+str(guest_libs))
        .replace('-L'+str(dlibs),'-L'+str(musl_wayland))
        .replace(str(libs/'Scrt1.o'),str(guest_libs/'Scrt1.o'))
        .replace(str(libs/'crti.o'),str(guest_libs/'crti.o')) for arg in cc]
for name, sources in commands.items():
    guest = name in ['desktop-client','interop-client']
    argv = list(map(str, (guest_cc if guest else cc)+sources+['-lc',(guest_libs if guest else libs)/'crtn.o',
        '-Wl,--dynamic-linker='+(loader if guest else '/lib64/ld-linux-x86-64.so.2'),'-o',out/name]))
    (out/(name+'.command.json')).write_text(json.dumps(argv,indent=2)+'\n')
    subprocess.run(argv,check=True)
    header = (out/name).read_bytes()[:64]
    assert header[:7] == b'\x7fELF\x02\x01\x01' and int.from_bytes(header[18:20],'little') == 62
def copy(source, target):
    target.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(source,target)
for name in ['desktop-client','interop-client'] + (['x11-client','alarm-client'] if a.xwayland_launcher_sysroot else []):
    copy(out/name,out/'rootfs/test'/name)
if a.xwayland_launcher_sysroot:
    static_sdk = a.xwayland_launcher_sysroot.resolve(); static_libs = static_sdk/'usr/lib'
    argv = ['clang','--target=x86_64-linux-musl','--sysroot='+str(static_sdk),
        '--ld-path='+str(wrapper),'-nostartfiles','-nodefaultlibs','-static','-O2','-Wall','-Wextra','-Werror',
        str(static_libs/'crt1.o'),str(static_libs/'crti.o'),str(repo/'tools/xwayland-launcher.c'),
        '-L'+str(static_libs),'-lc',str(static_libs/'crtn.o'),'-o',str(out/'launcher')]
    (out/'launcher.command.json').write_text(json.dumps(argv,indent=2)+'\n')
    subprocess.run(argv,check=True)
if a.ime_sysroot:
    copy(out/'xim-client',out/'rootfs/test/xim-client')
    copy(a.ime_sysroot/'usr/lib/x86_64-linux-gnu/libX11.so.6',out/'rootfs/usr/lib/x86_64-linux-gnu/libX11.so.6')
    peer = json.loads((a.xim_peer/'build.json').read_text())
    assert peer['source_sha256'] == digest(repo/'crates/trames-linux-app/src/interop_tests.rs')
    assert peer.get('peer') == 'xim' and digest(a.xim_peer/'xim') == peer['binary_sha256']
    assert peer['runtime_commit'] == subprocess.check_output(['git','-C',repo/'runtime','rev-parse','HEAD'],text=True).strip()
    copy(a.xim_peer/'xim',out/'xim-peer')
    copy(a.xim_peer/'build.json',out/'xim-peer-build.json')
if a.musl_sysroot:
    for name in ['ld-musl-x86_64.so.1','libc.musl-x86_64.so.1']:
        copy(musl/'lib'/name,out/'rootfs/lib'/name)
    for name in ['libwayland-client.so.0','libffi.so.8']:
        copy(musl_wayland/name,out/'rootfs/usr/lib'/name)
else:
    for name in ['libc.so.6','libm.so.6','ld-linux-x86-64.so.2']:
        copy(libs/name,out/'rootfs/usr/lib/x86_64-linux-gnu'/name)
    copy(libs/'ld-linux-x86-64.so.2',out/'rootfs/lib64/ld-linux-x86-64.so.2')
    for name in ['libwayland-client.so.0','libffi.so.8']:
        copy(dlibs/name,out/'rootfs/usr/lib/x86_64-linux-gnu'/name)
for name in ['libxcb-xtest.so.0','libxkbcommon-x11.so.0','libxcb-xkb.so.1','libxkbcommon.so.0']:
    copy(dlibs/name,out/'host/lib'/name)
for name in ['validate-amd64-desktop.py','validate-amd64-wayland-host.py','validate-desktop.py']:
    copy(repo/'scripts'/name,out/name)
inputs = [fixtures/name for name in ['desktop-client.c','interop-client.c','desktop-probe.c','interop-xclip.c','interop-input-method.c']]
inputs += [protocols/name for name in ['xdg-shell-protocol.c','xdg-shell-client-protocol.h','text-input-v3-protocol.c','text-input-v3-client-protocol.h','input-method-v1-client-protocol.h','input-method-v1-protocol.c']]
if a.xwayland_launcher_sysroot:
    inputs += [fixtures/'desktop-x11.c',fixtures/'amd64-alarm.c',repo/'tools/xwayland-launcher.c']
if a.ime_sysroot: inputs += [fixtures/'interop-xim-client.c', fixtures/'xim-control.c', repo/'crates/trames-linux-app/src/interop_tests.rs']
(out/'build.json').write_text(json.dumps(dict(build_host=platform.platform(),target='x86_64-linux-gnu',
    guest_libc='musl' if a.musl_sysroot else 'glibc',
    runtime_commit=subprocess.check_output(['git','-C',repo/'runtime','rev-parse','HEAD'],text=True).strip(),
    xwayland=a.xwayland_launcher_sysroot is not None, ime=a.ime_sysroot is not None,
    wayland_host_manifest_sha256=digest(a.wayland_host_sysroot/'SHA256SUMS') if a.wayland_host_sysroot else None,
    application_binaries={name:digest(directory/'usr/bin'/name) for name,directory in
        [('Xwayland',a.weston_sysroot),('weston-terminal',a.weston_sysroot),('xterm',a.xterm_sysroot)]}
        if a.xwayland_launcher_sysroot else {},
    runner_sha256=digest(a.runner.resolve() if a.runner else base/'trames'),wsi_manifest_sha256=digest(base/'SHA256SUMS'),
    sources={str(f.relative_to(repo)):digest(f) for f in inputs}),indent=2)+'\n')
files = sorted(f for f in out.rglob('*') if f.is_file())
(out/'SHA256SUMS').write_text(''.join(digest(f)+'  '+str(f.relative_to(out))+'\n' for f in files))
print('Built',out)
