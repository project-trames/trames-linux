#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-build ALSA software PCM acceptance on macOS; PVE runs binaries only.

The host sysroot contains Debian amd64 libc/ALSA headers, libraries and data.
An optional Alpine sysroot selects musl guest clients/plugins. The host CLI
keeps GNU dynamic linkage to exercise its real ALSA dlopen path.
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
parser.add_argument('--musl-sysroot', type=Path, help='Alpine amd64 musl/ALSA sysroot for the guest and native reference')
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--llvm-ar', type=Path, required=True)
parser.add_argument('--shell', type=Path, help='matching amd64 guest libc /bin/sh ELF, enables managed-environment acceptance')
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
musl = args.musl_sysroot is not None
guest_libc = 'musl' if musl else 'glibc'
guest_sysroot = args.musl_sysroot.resolve() if musl else sysroot
guest_libs = guest_sysroot / ('usr/lib' if musl else 'usr/lib/x86_64-linux-gnu')
guest_cc = ['clang', '--target=x86_64-linux-' + ('musl' if musl else 'gnu'),
            '--sysroot=' + str(guest_sysroot), '--ld-path=' + str(wrapper), '-nodefaultlibs', '-nostartfiles']
guest_loader = '/lib/ld-musl-x86_64.so.1' if musl else '/lib64/ld-linux-x86-64.so.2'
other_loader = 'lib64/ld-linux-x86-64.so.2' if musl else 'lib/ld-musl-x86_64.so.1'
if (bundle / 'rootfs' / other_loader).exists():
    parser.error('use a separate output directory for each guest libc')
plugin_dir = out / 'guest-plugin'
subprocess.run(['python3', root / 'runtime/scripts/build-audio-guest.py', '--arch', 'amd64',
                '--out', plugin_dir, '--cc', shlex.join(guest_cc), '--cflags=',
                '--ldflags=' + shlex.join(['-L' + str(guest_libs), '-lasound', '-lc'])], check=True)
def build_c(source, destination, shared, compiler, library, loader):
    destination.parent.mkdir(parents=True, exist_ok=True)
    flags = ['-shared', '-fPIC', '-DPIC'] if shared else [str(library / 'Scrt1.o'), str(library / 'crti.o'),
             '-Wl,--dynamic-linker=' + loader, '-pie']
    subprocess.run([*compiler, *flags, '-O2', str(source), '-L' + str(library), '-lasound', '-lc',
                    str(library / 'crtn.o'), '-o', str(destination)], check=True)
clock = root / 'runtime/crates/trames-audio/tests/clock-pcm.c'
build_c(clock, bundle / 'libasound_module_pcm_trames_clock.so', True, cc, libs, '/lib64/ld-linux-x86-64.so.2')
build_c(root / 'tests/fixtures/audio.c', bundle / 'audio', False, guest_cc, guest_libs, guest_loader)
if args.shell:
    build_c(root / 'tests/fixtures/read-file.c', bundle / 'read-file', False, guest_cc, guest_libs, guest_loader)
if musl:
    build_c(clock, bundle / 'musl-native/libasound_module_pcm_trames_clock.so', True, guest_cc, guest_libs, guest_loader)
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
if musl:
    for name in ['ld-musl-x86_64.so.1', 'libc.musl-x86_64.so.1']:
        copy(guest_sysroot / 'lib' / name, guest / 'lib' / name)
    copy(guest_libs / 'libasound.so.2', guest / 'usr/lib/libasound.so.2')
else:
    for name in ['libc.so.6', 'libm.so.6', 'libasound.so.2', 'ld-linux-x86-64.so.2']:
        copy(libs / name, guest / 'usr/lib/x86_64-linux-gnu' / name)
    copy(libs / 'ld-linux-x86-64.so.2', guest / 'lib64/ld-linux-x86-64.so.2')
copy(bundle / 'audio', guest / 'test/audio')
plugin = ('usr/lib/alsa-lib' if musl else 'usr/lib/x86_64-linux-gnu/alsa-lib') + '/libasound_module_pcm_trames.so'
bundled_plugin = f'guest/amd64/{guest_libc}/libasound_module_pcm_trames.so'
copy(plugin_dir / 'libasound_module_pcm_trames.so', guest / plugin)
copy(plugin_dir / 'libasound_module_pcm_trames.so', bundle / bundled_plugin)
(guest / 'test/asound.conf').write_text('pcm.trames {type trames}\n')
if args.shell:
    header = args.shell.read_bytes()[:64]
    if header[:7] != b'\x7fELF\x02\x01\x01' or int.from_bytes(header[18:20], 'little') != 62:
        parser.error('--shell must be an amd64 ELF')
    copy(args.shell, guest / 'bin/sh')
    copy(bundle / 'read-file', guest / 'test/read-file')
    shutil.copytree(guest_sysroot / 'usr/share/alsa', guest / 'usr/share/alsa', dirs_exist_ok=True)
    copy(root / 'scripts/validate-amd64-audio-environment.py', bundle / 'validate-amd64-audio-environment.py')
shutil.copy2(root / 'scripts/validate-amd64-audio.py', bundle / 'validate-amd64-audio.py')
(bundle / 'audio-profile.json').write_text(json.dumps({'guest_libc': guest_libc,
    'plugin': plugin, 'bundled_plugin': bundled_plugin,
    'native_loader': 'rootfs/lib/ld-musl-x86_64.so.1' if musl else None,
    'native_library_path': ['rootfs/lib', 'rootfs/usr/lib'] if musl else [],
    'native_plugin_dir': 'musl-native' if musl else '.',
}, indent=2) + '\n')
files = sorted(p for p in bundle.rglob('*') if p.is_file() and p.name != 'SHA256SUMS')
hashes = {p.relative_to(bundle).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
(bundle / 'SHA256SUMS').write_text(''.join(digest + '  ' + name + '\n' for name, digest in hashes.items()))
(out / 'build.json').write_text(json.dumps({'built_on': host, 'target': 'x86_64-unknown-linux-gnu',
    'managed_audio': args.shell is not None,
    'guest_libc': guest_libc,
    'runtime_commit': subprocess.check_output(['git', '-C', root / 'runtime', 'rev-parse', 'HEAD'], text=True).strip(),
    'sha256': hashes}, indent=2) + '\n')
print('Built', bundle, '; run validate-amd64-audio.py in a bounded service on Linux/amd64 KVM.')
