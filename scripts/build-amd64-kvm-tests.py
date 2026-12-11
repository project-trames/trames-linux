#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the actual amd64 KVM backend's scoped tests locally, without SSH."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--llvm-ar', type=Path)
parser.add_argument('--media-entry-only', action='store_true', help='build only the CPU/media entry hardware contract tests')
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
out = args.out.resolve()
bundle = out / 'bundle'
bundle.mkdir(parents=True, exist_ok=True)
env = os.environ.copy()
host = next(line[6:] for line in subprocess.check_output(['rustc', '-vV'], text=True).splitlines()
            if line.startswith('host: '))
sysroot = Path(subprocess.check_output(['rustc', '--print', 'sysroot'], text=True).strip())
env.setdefault('CARGO_TARGET_DIR', str(out / 'build'))
env.setdefault('CARGO_PROFILE_DEV_DEBUG', '0')
env.setdefault('CARGO_PROFILE_TEST_DEBUG', '0')
env['CARGO_INCREMENTAL'] = '0'
env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER'] = str(sysroot / f'lib/rustlib/{host}/bin/rust-lld')
env.setdefault('CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_RUSTFLAGS', '-Zunstable-options -Clinker-flavor=gnu-lld')
env.setdefault('CC_x86_64_unknown_linux_musl', 'clang')
env.setdefault('CFLAGS_x86_64_unknown_linux_musl', '--target=x86_64-unknown-linux-musl')
if args.llvm_ar:
    env['AR_x86_64_unknown_linux_musl'] = str(args.llvm_ar.resolve())
elif sys.platform == 'darwin' and 'AR_x86_64_unknown_linux_musl' not in env:
    parser.error('macOS cross builds require --llvm-ar (BSD ar cannot index ELF)')
result = subprocess.run(['cargo', 'test', '--manifest-path', str(root / 'runtime/Cargo.toml'), '-p', 'trames-kvm', '--lib', '--no-run', '--locked',
                         '--features', 'guest-amd64,trames-session/guest-amd64,trames-distro/guest-amd64',
                         '--offline', '--target', 'x86_64-unknown-linux-musl',
                         '--message-format=json-render-diagnostics'], cwd=root, env=env,
                        check=True, stdout=subprocess.PIPE, text=True)
executables = [Path(item['executable']) for line in result.stdout.splitlines()
               if (item := json.loads(line)).get('reason') == 'compiler-artifact'
               and item.get('executable') and item['target']['name'] == 'trames_kvm']
assert len(executables) == 1, executables
shutil.copy2(executables[0], bundle / 'kvm-tests')
if args.media_entry_only:
    (bundle / 'run-tests.sh').write_text("""#!/bin/sh
set -eu
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
./kvm-tests x86_64::cpu::tests::media_entry --ignored --list | awk '/: test$/ {n++} END {exit n != 2}'
./kvm-tests x86_64::cpu::tests:: --ignored --test-threads=1 --nocapture
""")
    (bundle / 'run-tests.sh').chmod(0o700)
    checksums = {name: hashlib.sha256((bundle / name).read_bytes()).hexdigest()
                 for name in ['kvm-tests', 'run-tests.sh']}
    (bundle / 'SHA256SUMS').write_text(''.join(digest + '  ' + name + '\n'
                                             for name, digest in checksums.items()))
    (out / 'build.json').write_text(json.dumps({'target': 'x86_64-unknown-linux-musl',
        'built_on': host, 'guest_task_profile': 'amd64', 'media_entry_only': True,
        'runtime_commit': subprocess.check_output(['git', '-C', 'runtime', 'rev-parse', 'HEAD'],
            cwd=root, text=True).strip(), 'sha256': checksums}, indent=2) + '\n')
    print(f'Built {bundle}; media transport only, not audio/GPU acceptance.')
    sys.exit(0)
result = subprocess.run(['cargo', 'build', '--manifest-path', str(root / 'runtime/Cargo.toml'), '-p', 'trames-kvm', '--example', 'amd64-runtime',
                         '--features', 'guest-amd64,trames-session/guest-amd64,trames-distro/guest-amd64',
                         '--locked', '--offline', '--target', 'x86_64-unknown-linux-musl',
                         '--message-format=json-render-diagnostics'], cwd=root, env=env,
                        check=True, stdout=subprocess.PIPE, text=True)
executables = [Path(item['executable']) for line in result.stdout.splitlines()
               if (item := json.loads(line)).get('reason') == 'compiler-artifact'
               and item.get('executable') and item['target']['name'] == 'amd64-runtime']
assert len(executables) == 1, executables
shutil.copy2(executables[0], bundle / 'amd64-runtime')
subprocess.run(['clang', '--target=x86_64-linux-gnu', '-c',
                root / 'runtime/tests/abi/amd64-runtime-entry.S', '-o', out / 'user.o'], check=True)
subprocess.run([env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER'], '-flavor', 'gnu',
                '-m', 'elf_x86_64', '-T', root / 'runtime/tests/abi/amd64-runtime-entry.ld',
                '-o', bundle / 'runtime-user.elf', out / 'user.o'], check=True)
(bundle / 'run-tests.sh').write_text('''#!/bin/sh
set -eu
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
run_case() {
  "$@" --list | awk '/: test$/{found=1} END{exit !found}'
  "$@" --test-threads=1 --nocapture
}
if [ "${1-}" != "--support-only" ] && [ "${1-}" != "--runtime-only" ]; then
  run_case ./kvm-tests x86_64:: --ignored
fi
if [ "${1-}" != "--backend-only" ] && [ "${1-}" != "--runtime-only" ]; then
  run_case ./kvm-tests storage::retirement_tests:: --ignored
  run_case ./kvm-tests deadline::tests::
fi
./amd64-runtime runtime-user.elf
''')
(bundle / 'run-tests.sh').chmod(0o700)
checksums = {name: hashlib.sha256((bundle / name).read_bytes()).hexdigest()
             for name in ['kvm-tests', 'run-tests.sh', 'amd64-runtime', 'runtime-user.elf']}
(bundle / 'SHA256SUMS').write_text(''.join(digest + '  ' + name + '\n'
                                         for name, digest in checksums.items()))
(out / 'build.json').write_text(json.dumps({'target': 'x86_64-unknown-linux-musl',
    'built_on': host, 'guest_task_profile': 'amd64', 'runtime_commit': subprocess.check_output(
        ['git', '-C', 'runtime', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
    'sha256': checksums}, indent=2) + '\n')
print(f'Built {bundle}; run only inside a bounded test service on Linux/amd64 KVM.')
