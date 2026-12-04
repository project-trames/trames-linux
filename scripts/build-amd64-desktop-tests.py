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
a = p.parse_args()
if bool(a.musl_sysroot) != bool(a.musl_wayland_sysroot):
    p.error('both musl sysroots are required together')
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
    'probe':[fixtures/'desktop-probe.c','-l:libxcb.so.1','-l:libxcb-xtest.so.0'],
    'xclip':[fixtures/'interop-xclip.c','-l:libxcb.so.1'],
}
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
for name in ['desktop-client','interop-client']:
    copy(out/name,out/'rootfs/test'/name)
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
for name in ['validate-amd64-desktop.py','validate-desktop.py']:
    copy(repo/'scripts'/name,out/name)
inputs = [fixtures/name for name in ['desktop-client.c','interop-client.c','desktop-probe.c','interop-xclip.c']]
inputs += [protocols/name for name in ['xdg-shell-protocol.c','xdg-shell-client-protocol.h','text-input-v3-protocol.c','text-input-v3-client-protocol.h']]
(out/'build.json').write_text(json.dumps(dict(build_host=platform.platform(),target='x86_64-linux-gnu',
    guest_libc='musl' if a.musl_sysroot else 'glibc',
    runtime_commit=subprocess.check_output(['git','-C',repo/'runtime','rev-parse','HEAD'],text=True).strip(),
    runner_sha256=digest(base/'trames'),wsi_manifest_sha256=digest(base/'SHA256SUMS'),
    sources={str(f.relative_to(repo)):digest(f) for f in inputs}),indent=2)+'\n')
files = sorted(f for f in out.rglob('*') if f.is_file())
(out/'SHA256SUMS').write_text(''.join(digest(f)+'  '+str(f.relative_to(out))+'\n' for f in files))
print('Built',out)
