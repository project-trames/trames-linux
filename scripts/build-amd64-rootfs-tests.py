#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-build original dynamic userspace acceptance from a verified archive."""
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
parser.add_argument('--musl-lib', type=Path, required=True)
parser.add_argument('--rootfs', type=Path, required=True)
parser.add_argument('--sha256', required=True)
parser.add_argument('--debian', action='store_true', help='exercise glibc, shell, coreutils and package metadata')
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
assert not subprocess.check_output(['git', '-C', 'runtime', 'status', '--porcelain'], cwd=root, text=True).strip()
digest = hashlib.sha256(args.rootfs.read_bytes()).hexdigest()
assert digest == args.sha256.lower(), 'rootfs digest mismatch'
out = args.out.resolve()
bundle = out / 'bundle'
bundle.mkdir(parents=True, exist_ok=True)
env = os.environ.copy()
host = next(line[6:] for line in subprocess.check_output(['rustc', '-vV'], text=True).splitlines() if line.startswith('host: '))
sysroot = Path(subprocess.check_output(['rustc', '--print', 'sysroot'], text=True).strip())
env.setdefault('CARGO_TARGET_DIR', str(out / 'build'))
env.setdefault('CARGO_PROFILE_DEV_DEBUG', '0')
env['CARGO_INCREMENTAL'] = '0'
env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER'] = str(sysroot / f'lib/rustlib/{host}/bin/rust-lld')
env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_RUSTFLAGS'] = shlex.join([
    '-Zunstable-options', '-Clinker-flavor=gnu-lld', '-Lnative=' + str(args.musl_lib.resolve())])
env['CC_x86_64_unknown_linux_musl'] = 'clang'
env['CFLAGS_x86_64_unknown_linux_musl'] = shlex.join([
    '--target=x86_64-unknown-linux-musl', '-isystem', str(args.musl_include.resolve())])
env['AR_x86_64_unknown_linux_musl'] = str(args.llvm_ar.resolve())
env['RANLIB_x86_64_unknown_linux_musl'] = str(args.llvm_ar.resolve().with_name('llvm-ranlib'))
result = subprocess.run(['cargo', 'build', '--manifest-path', str(root / 'runtime/Cargo.toml'), '-p', 'trames-kvm', '--example', 'amd64-rootfs',
    '--features', 'guest-amd64,trames-session/guest-amd64,trames-distro/guest-amd64', '--locked', '--offline', '--target', 'x86_64-unknown-linux-musl',
    '--message-format=json-render-diagnostics'], cwd=root, env=env, check=True, stdout=subprocess.PIPE, text=True)
executables = [Path(item['executable']) for line in result.stdout.splitlines()
               if (item := json.loads(line)).get('reason') == 'compiler-artifact'
               and item.get('executable') and item['target']['name'] == 'amd64-rootfs']
assert len(executables) == 1
shutil.copy2(executables[0], bundle / 'amd64-rootfs')
shutil.copy2(args.rootfs, bundle / 'rootfs.tar.gz')
(bundle / 'run-tests.sh').write_text('''#!/bin/sh
set -eu
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
./amd64-rootfs rootfs.tar.gz ''' + digest + (' --debian' if args.debian else '') + '\n')
(bundle / 'run-tests.sh').chmod(0o700)
checksums = {name: hashlib.sha256((bundle / name).read_bytes()).hexdigest()
             for name in ['amd64-rootfs', 'rootfs.tar.gz', 'run-tests.sh']}
(bundle / 'SHA256SUMS').write_text(''.join(value + '  ' + name + '\n' for name, value in checksums.items()))
(out / 'build.json').write_text(json.dumps({'target': 'x86_64-unknown-linux-musl', 'built_on': host,
    'runtime_commit': subprocess.check_output(['git', '-C', 'runtime', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
    'rootfs_sha256': digest, 'debian': args.debian, 'sha256': checksums}, indent=2) + '\n')
print(f'Built {bundle}; run only inside a bounded Linux/amd64 KVM service.')
