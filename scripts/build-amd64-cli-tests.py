#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-build the normal amd64 CLI and a self-contained product acceptance bundle."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--llvm-ar', type=Path, required=True)
parser.add_argument('--musl-include', type=Path, required=True)
parser.add_argument('--musl-lib', type=Path, required=True)
parser.add_argument('--rootfs', type=Path)
parser.add_argument('--sha256')
parser.add_argument('--distro', choices=['alpine', 'debian'], default='alpine')
parser.add_argument('--probe-only', action='store_true', help='bundle only the normal CLI and native probe validation')
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
if subprocess.check_output(['git', '-C', 'runtime', 'status', '--porcelain'], cwd=root, text=True).strip():
    parser.error('build from a clean, committed Runtime pin')
if not args.probe_only:
    if not args.rootfs or not args.sha256:
        parser.error('--rootfs and --sha256 are required for CLI/rootfs acceptance')
    digest = hashlib.sha256(args.rootfs.read_bytes()).hexdigest()
    if digest != args.sha256.lower():
        parser.error('rootfs digest mismatch')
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
result = subprocess.run(['cargo', 'build', '-p', 'trames-linux-app', '--features', 'guest-amd64',
    '--locked', '--offline', '--target', 'x86_64-unknown-linux-musl', '--message-format=json-render-diagnostics'],
    cwd=root, env=env, check=True, stdout=subprocess.PIPE, text=True)
executables = [Path(item['executable']) for line in result.stdout.splitlines()
               if (item := json.loads(line)).get('reason') == 'compiler-artifact'
               and item.get('executable') and item['target']['name'] == 'trames']
assert len(executables) == 1
shutil.copy2(executables[0], bundle / 'trames')
if args.probe_only:
    shutil.copy2(root / 'scripts/validate-amd64-probe.py', bundle / 'validate-amd64-probe.py')
    checksums = {name: hashlib.sha256((bundle / name).read_bytes()).hexdigest()
                 for name in ['trames', 'validate-amd64-probe.py']}
    (bundle / 'build.json').write_text(json.dumps({'target': 'x86_64-unknown-linux-musl',
        'built_on': host, 'probe_only': True,
        'runtime_commit': subprocess.check_output(['git', '-C', 'runtime', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
        'sha256': checksums}, indent=2) + '\n')
    checksums['build.json'] = hashlib.sha256((bundle / 'build.json').read_bytes()).hexdigest()
    (bundle / 'SHA256SUMS').write_text(''.join(value + '  ' + name + '\n' for name, value in checksums.items()))
    shutil.copy2(bundle / 'build.json', out / 'build.json')
    print(f'Built {bundle}; validate inside a bounded Linux/amd64 KVM service.')
    sys.exit(0)
test_output = []
for manifest, package, features in [
    (root / 'runtime/Cargo.toml', 'trames-kvm', 'guest-amd64,trames-session/guest-amd64,trames-distro/guest-amd64'),
    (root / 'Cargo.toml', 'trames-linux-app', 'guest-amd64'),
]:
    tests = subprocess.run(['cargo', 'test', '--manifest-path', str(manifest), '-p', package,
        '--no-run', '--features', features, '--locked', '--offline',
        '--target', 'x86_64-unknown-linux-musl', '--message-format=json-render-diagnostics'],
        cwd=root, env=env, check=True, stdout=subprocess.PIPE, text=True)
    test_output.extend(tests.stdout.splitlines())
for name, destination in [('trames_kvm', 'kvm-tests'), ('trames', 'app-tests')]:
    artifacts = [Path(item['executable']) for line in test_output
                 if (item := json.loads(line)).get('reason') == 'compiler-artifact'
                 and item.get('executable') and item['target']['name'] == name
                 and item['profile']['test']]
    assert len(artifacts) == 1, artifacts
    shutil.copy2(artifacts[0], bundle / destination)
shutil.copy2(root / 'runtime/target/guest-cli/amd64/trames', bundle / 'guest-trames')
shutil.copy2(root / 'runtime/target/guest-cli/trames', bundle / 'guest-arm64')
shutil.copy2(args.rootfs, bundle / 'rootfs.tar.gz')
shutil.copy2(root / 'scripts/validate-amd64-cli.py', bundle / 'validate-amd64-cli.py')
checksums = {name: hashlib.sha256((bundle / name).read_bytes()).hexdigest()
             for name in ['trames', 'kvm-tests', 'app-tests', 'guest-trames', 'guest-arm64', 'rootfs.tar.gz', 'validate-amd64-cli.py']}
(bundle / 'build.json').write_text(json.dumps({'target': 'x86_64-unknown-linux-musl', 'built_on': host,
    'runtime_commit': subprocess.check_output(['git', '-C', 'runtime', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
    'rootfs_sha256': digest, 'distribution': args.distro, 'sha256': checksums}, indent=2) + '\n')
checksums['build.json'] = hashlib.sha256((bundle / 'build.json').read_bytes()).hexdigest()
(bundle / 'SHA256SUMS').write_text(''.join(value + '  ' + name + '\n' for name, value in checksums.items()))
shutil.copy2(bundle / 'build.json', out / 'build.json')
print(f'Built {bundle}; validate inside a bounded Linux/amd64 KVM service.')
