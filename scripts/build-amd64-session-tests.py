#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-build the real amd64 Session acceptance; never compiles on the KVM host."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--llvm-ar', type=Path, required=True)
parser.add_argument('--musl-include', type=Path, required=True)
parser.add_argument('--musl-lib', type=Path, required=True,
                    help='musl compatibility archives, including empty libdl.a')
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
if subprocess.check_output(['git', '-C', 'runtime', 'status', '--porcelain'],
                           cwd=root, text=True).strip():
    parser.error('build from a clean, committed Runtime pin')
out = args.out.resolve()
bundle = out / 'bundle'
bundle.mkdir(parents=True, exist_ok=True)
env = os.environ.copy()
host = next(line[6:] for line in subprocess.check_output(['rustc', '-vV'], text=True).splitlines()
            if line.startswith('host: '))
sysroot = Path(subprocess.check_output(['rustc', '--print', 'sysroot'], text=True).strip())
linker = sysroot / f'lib/rustlib/{host}/bin/rust-lld'
env.setdefault('CARGO_TARGET_DIR', str(out / 'build'))
env.setdefault('CARGO_PROFILE_DEV_DEBUG', '0')
env['CARGO_INCREMENTAL'] = '0'
env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER'] = str(linker)
env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_RUSTFLAGS'] = shlex.join([
    '-Zunstable-options', '-Clinker-flavor=gnu-lld', '-Lnative=' + str(args.musl_lib.resolve())])
env['CC_x86_64_unknown_linux_musl'] = 'clang'
env['CFLAGS_x86_64_unknown_linux_musl'] = shlex.join([
    '--target=x86_64-unknown-linux-musl', '-isystem', str(args.musl_include.resolve())])
env['AR_x86_64_unknown_linux_musl'] = str(args.llvm_ar.resolve())
env['RANLIB_x86_64_unknown_linux_musl'] = str(args.llvm_ar.resolve().with_name('llvm-ranlib'))
result = subprocess.run(['cargo', 'build', '-p', 'trames-kvm', '--example', 'amd64-session',
    '--features', 'guest-amd64', '--locked', '--offline', '--target', 'x86_64-unknown-linux-musl',
    '--message-format=json-render-diagnostics'], cwd=root, env=env,
    check=True, stdout=subprocess.PIPE, text=True)
executables = [Path(item['executable']) for line in result.stdout.splitlines()
               if (item := json.loads(line)).get('reason') == 'compiler-artifact'
               and item.get('executable') and item['target']['name'] == 'amd64-session']
assert len(executables) == 1, executables
shutil.copy2(executables[0], bundle / 'amd64-session')
fixtures = root / 'crates/trames-kvm/tests'
for name, define in [('session-main', []), ('session-child', ['-DCHILD_IMAGE'])]:
    obj = out / (name + '.o')
    subprocess.run(['clang', '--target=x86_64-linux-gnu', *define, '-c',
                    fixtures / 'amd64-session.S', '-o', obj], check=True)
    subprocess.run([linker, '-flavor', 'gnu', '-m', 'elf_x86_64', '-T',
                    fixtures / 'amd64-session.ld', '-o', bundle / (name + '.elf'), obj], check=True)
musl = sysroot / 'lib/rustlib/x86_64-unknown-linux-musl/lib/self-contained'
subprocess.run(['clang', '--target=x86_64-unknown-linux-musl', '-isystem',
                args.musl_include.resolve(), '-O2', '-fno-pie', '-c',
                fixtures / 'amd64-session-libc.c', '-o', out / 'libc.o'], check=True)
subprocess.run([linker, '-flavor', 'gnu', '-m', 'elf_x86_64', '-static',
                musl / 'crt1.o', musl / 'crti.o', out / 'libc.o', '-L' + str(musl), '-lc',
                musl / 'crtn.o', '-o', bundle / 'session-libc.elf'], check=True)
(bundle / 'run-tests.sh').write_text('''#!/bin/sh
set -eu
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
./amd64-session session-main.elf session-child.elf session-libc.elf
''')
(bundle / 'run-tests.sh').chmod(0o700)
names = ['amd64-session', 'session-main.elf', 'session-child.elf', 'session-libc.elf', 'run-tests.sh']
checksums = {name: hashlib.sha256((bundle / name).read_bytes()).hexdigest() for name in names}
(bundle / 'SHA256SUMS').write_text(''.join(value + '  ' + name + '\n'
                                         for name, value in checksums.items()))
(out / 'build.json').write_text(json.dumps({'target': 'x86_64-unknown-linux-musl',
    'built_on': host, 'guest_task_profile': 'amd64', 'production_session': True,
    'musl_archive_sha256': hashlib.sha256((musl / 'libc.a').read_bytes()).hexdigest(),
    'runtime_commit': subprocess.check_output(['git', '-C', 'runtime', 'rev-parse', 'HEAD'],
        cwd=root, text=True).strip(), 'sha256': checksums}, indent=2) + '\n')
print(f'Built {bundle}; run inside a bounded service on Linux/amd64 KVM.')
