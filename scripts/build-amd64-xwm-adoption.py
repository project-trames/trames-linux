#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-build a native desktop protocol peer on the Mac.

Use the same GNU development sysroot/toolchain as the AMD64 desktop bundle.
The default XWM regression requires a private application rootfs.
--peer xim builds the existing host XIM test directly, without linking the CLI
test suite. Run either peer through a bounded desktop acceptance unit.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess

p = argparse.ArgumentParser(description=__doc__)
for name in ['sysroot', 'llvm-ar', 'out']:
    p.add_argument('--'+name, type=Path, required=True)
p.add_argument('--peer', choices=['xwm-adoption', 'xim'], default='xwm-adoption')
a = p.parse_args()
repo = Path(__file__).resolve().parents[1]
out = a.out.resolve(); out.mkdir(parents=True, exist_ok=False)
sdk = a.sysroot.resolve(); libs = sdk/'usr/lib/x86_64-linux-gnu'
ar = a.llvm_ar.resolve()
source = repo/'tests/fixtures/xwm-adoption.rs' if a.peer == 'xwm-adoption' else repo/'crates/trames-linux-app/src/interop_tests.rs'
names = {'trames_wayland', 'libc', 'x11rb'} if a.peer == 'xwm-adoption' else {'xim', 'x11rb'}
rust = Path(subprocess.check_output(['rustc', '--print', 'sysroot'], text=True).strip())
host = next(x[6:] for x in subprocess.check_output(['rustc', '-vV'], text=True).splitlines() if x.startswith('host: '))
linker = rust/f'lib/rustlib/{host}/bin/rust-lld'
flags = ['-Zunstable-options', '-Clinker-flavor=gnu-lld', '-Clink-arg=--sysroot='+str(sdk),
    '-Lnative='+str(libs), *['-Clink-arg='+str(libs/name) for name in ['Scrt1.o', 'crti.o', 'crtn.o']],
    '-Clink-arg=--dynamic-linker=/lib64/ld-linux-x86-64.so.2']
env = os.environ | dict(CARGO_PROFILE_DEV_DEBUG='0', CARGO_INCREMENTAL='0',
    CC_x86_64_unknown_linux_gnu='clang',
    CFLAGS_x86_64_unknown_linux_gnu=shlex.join(['--target=x86_64-linux-gnu', '--sysroot='+str(sdk)]),
    AR_x86_64_unknown_linux_gnu=str(ar), RANLIB_x86_64_unknown_linux_gnu=str(ar.with_name('llvm-ranlib')),
    CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=str(linker),
    CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS=shlex.join(flags))
env.setdefault('CARGO_TARGET_DIR', str(out/'build'))
cargo = ['cargo', 'build', '-p', 'trames-wayland', '--target', 'x86_64-unknown-linux-gnu',
    '--locked', '--offline', '--message-format=json-render-diagnostics']
output = subprocess.check_output(cargo, cwd=repo, env=env, text=True)
selected = {}; directories = set()
for line in output.splitlines():
    artifact = json.loads(line)
    if artifact.get('reason') != 'compiler-artifact':
        continue
    files = artifact['filenames']
    directories.update(str(Path(f).parent) for f in files)
    name = artifact['target']['name']
    if name in names:
        libraries = [f for f in files if f.endswith(('.rlib', '.rmeta'))
            and 'x86_64-unknown-linux-gnu' in Path(f).parts]
        if libraries:
            selected[name] = libraries
assert set(selected) == names, selected
binary = out/a.peer
command = ['rustc', '--edition=2024', '--target=x86_64-unknown-linux-gnu', str(source),
    '-o', str(binary), '-Cdebuginfo=0', '-Clinker='+str(linker), *flags]
if a.peer == 'xim': command += ['--test']
command += ['-Ldependency='+directory for directory in sorted(directories)]
for name, files in selected.items():
    for filename in files:
        command += ['--extern', name+'='+filename]
subprocess.run(command, check=True)
digest = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
(out/'build.json').write_text(json.dumps(dict(
    runtime_commit=subprocess.check_output(['git', '-C', repo/'runtime', 'rev-parse', 'HEAD'], text=True).strip(),
    peer=a.peer, source_sha256=digest(source), binary_sha256=digest(binary), cargo_command=cargo,
    dependencies={f:digest(f) for files in selected.values() for f in files}, command=command), indent=2)+'\n')
print('Built', binary)
