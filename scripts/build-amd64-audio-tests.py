#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-build ALSA software PCM acceptance on macOS; PVE runs binaries only.

The sysroot must contain Debian amd64 libc/ALSA headers, libraries and data.
GNU dynamic linkage is required to exercise the host's real ALSA dlopen path.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--sysroot', type=Path, required=True)
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--llvm-ar', type=Path, required=True)
parser.add_argument('--shell', type=Path, help='matching amd64 glibc /bin/sh ELF, enables managed-environment acceptance')
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
if subprocess.check_output(['git', '-C', root / 'runtime', 'status', '--porcelain'], text=True).strip():
    parser.error('build from a clean, committed Runtime pin')
sysroot = args.sysroot.resolve()
libs = sysroot / 'usr/lib/x86_64-linux-gnu'
out = args.out.resolve()
bundle = out / 'bundle'
bundle.mkdir(parents=True, exist_ok=True)
host = next(line[6:] for line in subprocess.check_output(['rustc', '-vV'], text=True).splitlines() if line.startswith('host: '))
rust = Path(subprocess.check_output(['rustc', '--print', 'sysroot'], text=True).strip())
linker = rust / f'lib/rustlib/{host}/bin/rust-lld'
wrapper = out / 'ld.lld'
wrapper.write_text('#!/bin/sh\nexec ' + shlex.quote(str(linker)) + ' -flavor gnu "$@"\n')
wrapper.chmod(0o700)
cc = ['clang', '--target=x86_64-linux-gnu', '--sysroot=' + str(sysroot),
      '--ld-path=' + str(wrapper), '-nodefaultlibs', '-nostartfiles']
plugin_dir = out / 'guest-plugin'
subprocess.run(['python3', root / 'runtime/scripts/build-audio-guest.py', '--arch', 'amd64',
                '--out', plugin_dir, '--cc', shlex.join(cc), '--cflags=',
                '--ldflags=' + shlex.join(['-L' + str(libs), '-lasound', '-lc'])], check=True)
clients = [(root / 'tests/fixtures/audio.c', 'audio', False),
           (root / 'runtime/crates/trames-audio/tests/clock-pcm.c', 'libasound_module_pcm_trames_clock.so', True)]
if args.shell:
    clients.append((root / 'tests/fixtures/read-file.c', 'read-file', False))
for source, name, shared in clients:
    flags = ['-shared', '-fPIC', '-DPIC'] if shared else [str(libs / 'Scrt1.o'), str(libs / 'crti.o'),
             '-Wl,--dynamic-linker=/lib64/ld-linux-x86-64.so.2', '-pie']
    subprocess.run([*cc, *flags, '-O2', str(source), '-L' + str(libs), '-lasound', '-lc',
                    str(libs / 'crtn.o'), '-o', str(bundle / name)], check=True)
env = os.environ.copy()
env.setdefault('CARGO_TARGET_DIR', str(out / 'build'))
env.setdefault('CARGO_PROFILE_DEV_DEBUG', '0')
env['CARGO_INCREMENTAL'] = '0'
env['CC_x86_64_unknown_linux_gnu'] = 'clang'
env['CFLAGS_x86_64_unknown_linux_gnu'] = shlex.join(['--target=x86_64-linux-gnu', '--sysroot=' + str(sysroot)])
env['AR_x86_64_unknown_linux_gnu'] = str(args.llvm_ar.resolve())
env['RANLIB_x86_64_unknown_linux_gnu'] = str(args.llvm_ar.resolve().with_name('llvm-ranlib'))
env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER'] = str(linker)
env['CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS'] = shlex.join([
    '-Zunstable-options', '-Clinker-flavor=gnu-lld', '-Clink-arg=--sysroot=' + str(sysroot),
    '-Lnative=' + str(libs), *['-Clink-arg=' + str(libs / name) for name in ['Scrt1.o', 'crti.o', 'crtn.o']],
    '-Clink-arg=--dynamic-linker=/lib64/ld-linux-x86-64.so.2'])
result = subprocess.check_output(['cargo', 'build', '-p', 'trames-linux-app', '--features', 'guest-amd64',
    '--target', 'x86_64-unknown-linux-gnu', '--locked', '--offline', '--message-format=json-render-diagnostics'],
    cwd=root, env=env, text=True)
executables = [Path(d['executable']) for line in result.splitlines() if
               (d := json.loads(line)).get('reason') == 'compiler-artifact' and
               d.get('executable') and d['target']['name'] == 'trames']
assert len(executables) == 1
shutil.copy2(executables[0], bundle / 'trames')
guest = bundle / 'rootfs'
def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
for name in ['libc.so.6', 'libm.so.6', 'libasound.so.2', 'ld-linux-x86-64.so.2']:
    copy(libs / name, guest / 'usr/lib/x86_64-linux-gnu' / name)
copy(libs / 'ld-linux-x86-64.so.2', guest / 'lib64/ld-linux-x86-64.so.2')
copy(bundle / 'audio', guest / 'test/audio')
copy(plugin_dir / 'libasound_module_pcm_trames.so', guest / 'usr/lib/x86_64-linux-gnu/alsa-lib/libasound_module_pcm_trames.so')
copy(plugin_dir / 'libasound_module_pcm_trames.so', bundle / 'guest/amd64/glibc/libasound_module_pcm_trames.so')
(guest / 'test/asound.conf').write_text('pcm.trames {type trames}\n')
if args.shell:
    header = args.shell.read_bytes()[:64]
    if header[:7] != b'\x7fELF\x02\x01\x01' or int.from_bytes(header[18:20], 'little') != 62:
        parser.error('--shell must be an amd64 ELF')
    copy(args.shell, guest / 'bin/sh')
    copy(bundle / 'read-file', guest / 'test/read-file')
    shutil.copytree(sysroot / 'usr/share/alsa', guest / 'usr/share/alsa', dirs_exist_ok=True)
    copy(root / 'scripts/validate-amd64-audio-environment.py', bundle / 'validate-amd64-audio-environment.py')
shutil.copy2(root / 'scripts/validate-amd64-audio.py', bundle / 'validate-amd64-audio.py')
files = sorted(p for p in bundle.rglob('*') if p.is_file() and p.name != 'SHA256SUMS')
hashes = {p.relative_to(bundle).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
(bundle / 'SHA256SUMS').write_text(''.join(digest + '  ' + name + '\n' for name, digest in hashes.items()))
(out / 'build.json').write_text(json.dumps({'built_on': host, 'target': 'x86_64-unknown-linux-gnu',
    'managed_audio': args.shell is not None,
    'runtime_commit': subprocess.check_output(['git', '-C', root / 'runtime', 'rev-parse', 'HEAD'], text=True).strip(),
    'sha256': hashes}, indent=2) + '\n')
print('Built', bundle, '; run validate-amd64-audio.py in a bounded service on Linux/amd64 KVM.')
