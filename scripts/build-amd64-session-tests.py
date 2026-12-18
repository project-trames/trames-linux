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
mode = parser.add_mutually_exclusive_group()
mode.add_argument('--uring-only', action='store_true', help='build only the native/Session io_uring comparison')
mode.add_argument('--mmsg-only', action='store_true', help='build only the native/Session message batch comparison')
mode.add_argument('--udp-errors-only', action='store_true', help='build native/Session UDP error queue comparison')
mode.add_argument('--memory-queries-only', action='store_true', help='build native/Session memory advice, residency and writeback comparison')
mode.add_argument('--vulkan-only', action='store_true', help='build guest-only Vulkan bridge, memory and authority checks')
mode.add_argument('--video-only', action='store_true', help='build guest-only video entry, resource lifetime and unavailable-backend checks')
mode.add_argument('--audio-only', action='store_true', help='build guest-only audio bridge, authorization and capability checks')
mode.add_argument('--splice-only', action='store_true', help='build native/Session pipe transfer, wakeup and signal comparison')
mode.add_argument('--xattr-only', action='store_true', help='build native/Session extended attribute comparison')
mode.add_argument('--nodes-only', action='store_true', help='build native/Session mknod and FIFO lifecycle comparison')
mode.add_argument('--allocation-only', action='store_true', help='build native/Session file allocation and shared mapping comparison')
mode.add_argument('--process-controls-only', action='store_true', help='build personality native/Session comparison and guest-only halt/poweroff checks')
mode.add_argument('--sandbox-only', action='store_true', help='build native/Session capability and mount namespace comparison')
mode.add_argument('--inotify-only', action='store_true', help='build native/Session inotify event comparison')
mode.add_argument('--system-info-only', action='store_true', help='build native/Session system statistics and UTS comparison')
mode.add_argument('--statfs-only', action='store_true', help='build native/Session filesystem statistics comparison')
mode.add_argument('--locks-only', action='store_true', help='build only the native/Session record lock comparison')
parser.add_argument('--linux-headers', type=Path, help='Linux UAPI include root, used after musl headers')
parser.add_argument('--linux-asm-headers', type=Path, help='target asm UAPI include root, used after musl headers')
args = parser.parse_args()
if args.uring_only and (not args.linux_headers or not args.linux_asm_headers):
    parser.error('--uring-only requires --linux-headers and --linux-asm-headers')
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
result = subprocess.run(['cargo', 'build', '--manifest-path', str(root / 'runtime/Cargo.toml'), '-p', 'trames-kvm', '--example', 'amd64-session',
    '--features', 'guest-amd64,trames-session/guest-amd64,trames-distro/guest-amd64', '--locked', '--offline', '--target', 'x86_64-unknown-linux-musl',
    '--message-format=json-render-diagnostics'], cwd=root, env=env,
    check=True, stdout=subprocess.PIPE, text=True)
executables = [Path(item['executable']) for line in result.stdout.splitlines()
               if (item := json.loads(line)).get('reason') == 'compiler-artifact'
               and item.get('executable') and item['target']['name'] == 'amd64-session']
assert len(executables) == 1, executables
shutil.copy2(executables[0], bundle / 'amd64-session')
fixtures = root / 'runtime/crates/trames-kvm/tests'
musl = sysroot / 'lib/rustlib/x86_64-unknown-linux-musl/lib/self-contained'
def build_c(source, name, extra=(), objects=()):
    obj = out / (name + '.o')
    subprocess.run(['clang', '--target=x86_64-unknown-linux-musl', '-isystem',
                    str(args.musl_include.resolve()), *extra, '-O2', '-Wall', '-Wextra',
                    '-Werror', '-fno-pie', '-c', fixtures / source, '-o', obj], check=True)
    subprocess.run([linker, '-flavor', 'gnu', '-m', 'elf_x86_64', '-static',
                    musl / 'crt1.o', musl / 'crti.o', obj, *objects, '-L' + str(musl), '-lc',
                    musl / 'crtn.o', '-o', bundle / (name + '.elf')], check=True)

if args.vulkan_only:
    calls = out / 'vulkan-calls.o'
    subprocess.run(['clang', '--target=x86_64-linux-gnu', '-c',
                    root / 'runtime/crates/trames-vulkan/guest/calls-amd64.S', '-o', calls], check=True)
    build_c('amd64-session-vulkan.c', 'session-vulkan', objects=[calls])
    # Private UD2/TR media entries must never run as native host applications.
    commands = 'for cpus in 1 2 4; do\n    TRAMES_TEST_CPUS="$cpus" ./amd64-session --vulkan-only session-vulkan.elf\ndone\n./amd64-session --vulkan-disabled-only session-vulkan.elf\n'
    names = ['amd64-session', 'session-vulkan.elf', 'run-tests.sh']
elif args.audio_only:
    calls = out / 'audio-calls.o'
    subprocess.run(['clang', '--target=x86_64-linux-gnu', '-c',
                    root / 'runtime/crates/trames-audio/guest/calls-amd64.S', '-o', calls], check=True)
    build_c('amd64-session-audio.c', 'session-audio', objects=[calls])
    # Private UD2/TR media entries must never run as native host applications.
    commands = 'for cpus in 1 2 4; do\n    TRAMES_TEST_CPUS="$cpus" ./amd64-session --audio-only session-audio.elf\ndone\n./amd64-session --audio-disabled-only session-audio.elf\n'
    names = ['amd64-session', 'session-audio.elf', 'run-tests.sh']
elif args.video_only:
    calls = out / 'video-calls.o'
    subprocess.run(['clang', '--target=x86_64-linux-gnu', '-c',
                    root / 'runtime/crates/trames-video/guest/calls-amd64.S', '-o', calls], check=True)
    build_c('amd64-session-video.c', 'session-video', objects=[calls])
    # Private UD2/TR media entries must never run as native host applications.
    commands = 'for cpus in 1 2 4; do\n    TRAMES_TEST_CPUS="$cpus" ./amd64-session --video-only session-video.elf\ndone\n./amd64-session --video-disabled-only session-video.elf\n'
    names = ['amd64-session', 'session-video.elf', 'run-tests.sh']
elif args.splice_only:
    build_c('amd64-session-splice.c', 'session-splice')
    commands = 'mkdir -p native-work\n(cd native-work && ../session-splice.elf)\nfor cpus in 1 2 4; do\n    TRAMES_TEST_CPUS="$cpus" ./amd64-session --splice-only session-splice.elf\ndone\n'
    names = ['amd64-session', 'session-splice.elf', 'run-tests.sh']
elif args.xattr_only:
    build_c('amd64-session-xattr.c', 'session-xattr')
    commands = 'mkdir -p native-work\n(cd native-work && ../session-xattr.elf)\n./amd64-session --xattr-only session-xattr.elf\n'
    names = ['amd64-session', 'session-xattr.elf', 'run-tests.sh']
elif args.nodes_only:
    build_c('amd64-session-nodes.c', 'session-nodes')
    commands = 'mkdir -p native-work\n(cd native-work && ../session-nodes.elf)\n./amd64-session --nodes-only session-nodes.elf\n'
    names = ['amd64-session', 'session-nodes.elf', 'run-tests.sh']
elif args.allocation_only:
    build_c('amd64-session-allocation.c', 'session-allocation')
    commands = 'mkdir -p native-work\n(cd native-work && ../session-allocation.elf)\n./amd64-session --allocation-only session-allocation.elf\n'
    names = ['amd64-session', 'session-allocation.elf', 'run-tests.sh']
elif args.process_controls_only:
    build_c('amd64-session-personality.c', 'session-personality')
    build_c('amd64-session-power.c', 'session-power')
    commands = './session-personality.elf\n./amd64-session --personality-only session-personality.elf\n'
    # Power ELF is NEVER run natively: only the userspace guest may shut down.
    commands += 'for cpus in 1 2; do\n    TRAMES_TEST_CPUS="$cpus" ./amd64-session --halt-only session-power.elf\n    TRAMES_TEST_CPUS="$cpus" ./amd64-session --poweroff-only session-power.elf\ndone\n'
    names = ['amd64-session', 'session-personality.elf', 'session-power.elf', 'run-tests.sh']
elif args.sandbox_only:
    build_c('amd64-session-sandbox.c', 'session-sandbox')
    commands = 'mkdir -p native-work\n(cd native-work && ../session-sandbox.elf)\n./amd64-session --sandbox-only session-sandbox.elf\n'
    names = ['amd64-session', 'session-sandbox.elf', 'run-tests.sh']
elif args.inotify_only:
    build_c('amd64-session-inotify.c', 'session-inotify')
    commands = 'mkdir -p native-work\n(cd native-work && ../session-inotify.elf)\n./amd64-session --inotify-only session-inotify.elf\n'
    names = ['amd64-session', 'session-inotify.elf', 'run-tests.sh']
elif args.system_info_only:
    build_c('amd64-session-system-info.c', 'session-system-info')
    commands = './session-system-info.elf\n./amd64-session --system-info-only session-system-info.elf\n'
    names = ['amd64-session', 'session-system-info.elf', 'run-tests.sh']
elif args.memory_queries_only:
    build_c('amd64-session-memory-queries.c', 'session-memory-queries')
    commands = '''mkdir -p native-work
(cd native-work && ../session-memory-queries.elf)
./amd64-session --memory-queries-only session-memory-queries.elf
'''
    names = ['amd64-session', 'session-memory-queries.elf', 'run-tests.sh']
elif args.statfs_only:
    build_c('amd64-session-statfs.c', 'session-statfs')
    commands = '''mkdir -p native-work
(cd native-work && ../session-statfs.elf)
./amd64-session --statfs-only session-statfs.elf
'''
    names = ['amd64-session', 'session-statfs.elf', 'run-tests.sh']
elif args.udp_errors_only:
    build_c('amd64-session-udp-errors.c', 'session-udp-errors')
    commands = './session-udp-errors.elf\n./amd64-session --udp-errors-only session-udp-errors.elf\n'
    names = ['amd64-session', 'session-udp-errors.elf', 'run-tests.sh']
elif args.locks_only:
    build_c('amd64-session-locks.c', 'session-locks')
    commands = '''mkdir -p native-work
(cd native-work && ../session-locks.elf)
for cpus in 1 2 4; do
    TRAMES_TEST_CPUS="$cpus" ./amd64-session --locks-only session-locks.elf
done
'''
    names = ['amd64-session', 'session-locks.elf', 'run-tests.sh']
elif args.mmsg_only:
    build_c('amd64-session-mmsg.c', 'session-mmsg')
    commands = './session-mmsg.elf\n./amd64-session --mmsg-only session-mmsg.elf\n'
    names = ['amd64-session', 'session-mmsg.elf', 'run-tests.sh']
elif args.uring_only:
    build_c('amd64-session-uring.c', 'session-uring', [
        '-idirafter', str(args.linux_headers.resolve()),
        '-idirafter', str(args.linux_asm_headers.resolve())])
    commands = """mkdir -p native-work
(cd native-work && ../session-uring.elf)
./amd64-session --uring-only session-uring.elf
"""
    names = ['amd64-session', 'session-uring.elf', 'run-tests.sh']
else:
    for name, define in [('session-main', []), ('session-child', ['-DCHILD_IMAGE'])]:
        obj = out / (name + '.o')
        subprocess.run(['clang', '--target=x86_64-linux-gnu', *define, '-c',
                        fixtures / 'amd64-session.S', '-o', obj], check=True)
        subprocess.run([linker, '-flavor', 'gnu', '-m', 'elf_x86_64', '-T',
                        fixtures / 'amd64-session.ld', '-o', bundle / (name + '.elf'), obj], check=True)
    build_c('amd64-session-libc.c', 'session-libc')
    commands = './amd64-session session-main.elf session-child.elf session-libc.elf\n'
    names = ['amd64-session', 'session-main.elf', 'session-child.elf', 'session-libc.elf', 'run-tests.sh']
(bundle / 'run-tests.sh').write_text('''#!/bin/sh
set -eu
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
''' + commands)
(bundle / 'run-tests.sh').chmod(0o700)
checksums = {name: hashlib.sha256((bundle / name).read_bytes()).hexdigest() for name in names}
(bundle / 'SHA256SUMS').write_text(''.join(value + '  ' + name + '\n'
                                         for name, value in checksums.items()))
(out / 'build.json').write_text(json.dumps({'target': 'x86_64-unknown-linux-musl',
    'built_on': host, 'guest_task_profile': 'amd64', 'production_session': True,
    'musl_archive_sha256': hashlib.sha256((musl / 'libc.a').read_bytes()).hexdigest(),
    'audio_only': args.audio_only,
    'video_only': args.video_only,
    'vulkan_only': args.vulkan_only,
    'splice_only': args.splice_only,
    'xattr_only': args.xattr_only,
    'nodes_only': args.nodes_only,
    'allocation_only': args.allocation_only,
    'process_controls_only': args.process_controls_only,
    'sandbox_only': args.sandbox_only,
    'inotify_only': args.inotify_only,
    'system_info_only': args.system_info_only,
    'uring_only': args.uring_only,
    'mmsg_only': args.mmsg_only,
    'locks_only': args.locks_only,
    'udp_errors_only': args.udp_errors_only,
    'linux_io_uring_header_sha256': hashlib.sha256((args.linux_headers / 'linux/io_uring.h').read_bytes()).hexdigest() if args.uring_only else None,
    'runtime_commit': subprocess.check_output(['git', '-C', 'runtime', 'rev-parse', 'HEAD'],
        cwd=root, text=True).strip(), 'sha256': checksums}, indent=2) + '\n')
print(f'Built {bundle}; run inside a bounded service on Linux/amd64 KVM.')
