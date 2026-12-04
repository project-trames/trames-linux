#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cross-build the shared Vulkan ICD and original compute client for amd64 KVM.

The ICD C frontend and fixture remain owned by the supplied product checkout.
The native-call stub comes from the exact Runtime pin. No host packages install.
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
for name in ['product', 'headers', 'shader', 'sysroot', 'vulkan-sysroot', 'out', 'llvm-ar']:
    parser.add_argument('--' + name, type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
if subprocess.check_output(['git', '-C', root / 'runtime', 'status', '--porcelain'], text=True).strip():
    parser.error('build from a clean, committed Runtime pin')
product = args.product.resolve()
source = product / 'accelerator/vulkan'
sysroot = args.sysroot.resolve()
libs = sysroot / 'usr/lib/x86_64-linux-gnu'
vulkan = args.vulkan_sysroot.resolve() / 'usr/lib/x86_64-linux-gnu'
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
      '--ld-path=' + str(wrapper), '-nodefaultlibs', '-nostartfiles', '-O2',
      '-Wall', '-Wextra', '-Werror', '-Wno-misleading-indentation',
      '-I' + str(args.headers.resolve()), '-L' + str(libs)]
stub = root / 'runtime/crates/trames-vulkan/guest/calls-amd64.S'
icd = bundle / 'libtrames_vulkan_icd.so'
subprocess.run([*cc, '-shared', '-fPIC', '-fvisibility=hidden',
                str(source / 'icd.c'), str(stub), '-lc',
                '-Wl,--no-undefined', '-Wl,-z,noexecstack', '-o', str(icd)], check=True)
def elf(path, kind):
    data = path.read_bytes()
    if data[:7] != b'\x7fELF\x02\x01\x01' or int.from_bytes(data[16:18], 'little') != kind or int.from_bytes(data[18:20], 'little') != 62:
        raise ValueError('wrong amd64 ELF: ' + str(path))
elf(icd, 3)
fixture = product / 'tests/fixtures/vulkan-compute.c'
subprocess.run([*cc, '-pie', str(libs / 'Scrt1.o'), str(libs / 'crti.o'),
                str(fixture), '-L' + str(vulkan), '-l:libvulkan.so.1', '-lc',
                str(libs / 'crtn.o'), '-Wl,--dynamic-linker=/lib64/ld-linux-x86-64.so.2',
                '-o', str(bundle / 'vulkan-compute')], check=True)
elf(bundle / 'vulkan-compute', 3)
shader = args.shader.read_bytes()
if len(shader) < 20 or shader[:4] != b'\x03\x02\x23\x07' or len(shader) % 4:
    parser.error('--shader must be SPIR-V for the original compute fixture')
(bundle / 'vulkan-compute.spv').write_bytes(shader)
def copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
guest = bundle / 'rootfs'
for name in ['libc.so.6', 'libm.so.6', 'ld-linux-x86-64.so.2']:
    copy(libs / name, guest / 'usr/lib/x86_64-linux-gnu' / name)
copy(libs / 'ld-linux-x86-64.so.2', guest / 'lib64/ld-linux-x86-64.so.2')
copy(vulkan / 'libvulkan.so.1', guest / 'usr/lib/x86_64-linux-gnu/libvulkan.so.1')
copy(bundle / 'vulkan-compute', guest / 'test/vulkan-compute')
copy(bundle / 'vulkan-compute.spv', guest / 'test/vulkan-compute.spv')
# An installed ICD is needed for the default-disabled test. Enabled tests also
# exercise the normal cold-start --vulkan-icd installer against these files.
copy(icd, guest / 'usr/lib/libtrames_vulkan_icd.so')
manifest = guest / 'usr/share/vulkan/icd.d/trames.json'
manifest.parent.mkdir(parents=True, exist_ok=True)
manifest.write_text(json.dumps({'file_format_version': '1.0.0', 'ICD': {
    'api_version': '1.1.0', 'library_path': '/usr/lib/libtrames_vulkan_icd.so'}}, indent=2) + '\n')
# Select the private Intel driver explicitly; never change system loader files.
copy(vulkan / 'libvulkan_intel.so', bundle / 'host/libvulkan_intel.so')
copy(root / 'scripts/validate-amd64-vulkan.py', bundle / 'validate-amd64-vulkan.py')
copy(root / 'runtime/LICENSE', bundle / 'GPL-3.0.txt')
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
copy(executables[0], bundle / 'trames')
digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
files = sorted(p for p in bundle.rglob('*') if p.is_file() and p.name != 'SHA256SUMS')
hashes = {p.relative_to(bundle).as_posix(): digest(p) for p in files}
(bundle / 'SHA256SUMS').write_text(''.join(value + '  ' + name + '\n' for name, value in hashes.items()))
(out / 'build.json').write_text(json.dumps({
    'built_on': host, 'target': 'x86_64-unknown-linux-gnu', 'wire_revision': 22,
    'runtime_commit': subprocess.check_output(['git', '-C', root / 'runtime', 'rev-parse', 'HEAD'], text=True).strip(),
    'product_commit': subprocess.check_output(['git', '-C', product, 'rev-parse', 'HEAD'], text=True).strip(),
    'product_sources_dirty': bool(subprocess.check_output(['git', '-C', product, 'status', '--porcelain', '--',
        'accelerator/vulkan', 'tests/fixtures/vulkan-compute.c', 'tests/fixtures/vulkan-compute.comp'], text=True).strip()),
    'icd_source_sha256': {p.name: digest(p) for p in sorted(source.iterdir()) if p.suffix in ('.c', '.inc', '.S')},
    'stub_sha256': digest(stub), 'fixture_sha256': digest(fixture), 'shader_sha256': digest(args.shader),
    'shader_source_sha256': digest(product / 'tests/fixtures/vulkan-compute.comp'),
    'sha256': hashes,
}, indent=2) + '\n')
print('Built', bundle, '; validate-amd64-vulkan.py requires a bounded Linux/amd64 KVM host.')
