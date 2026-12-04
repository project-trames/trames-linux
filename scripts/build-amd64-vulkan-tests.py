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
parser.add_argument('--musl-sysroot', type=Path, help='Alpine amd64 musl/loader sysroot for the guest; host/reference remain GNU')
parser.add_argument('--shell', type=Path, help='matching amd64 guest /bin/sh; enables named-environment acceptance')
parser.add_argument('--wsi-sysroot', type=Path, help='private Debian Xvfb/XCB development sysroot; enables X11 pixel acceptance')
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
musl = args.musl_sysroot is not None
guest_libc = 'musl' if musl else 'glibc'
guest_sysroot = args.musl_sysroot.resolve() if musl else sysroot
guest_libs = guest_sysroot / ('usr/lib' if musl else 'usr/lib/x86_64-linux-gnu')
guest_loader = '/lib/ld-musl-x86_64.so.1' if musl else '/lib64/ld-linux-x86-64.so.2'
other_loader = 'lib64/ld-linux-x86-64.so.2' if musl else 'lib/ld-musl-x86_64.so.1'
if (bundle / 'rootfs' / other_loader).exists():
    parser.error('use a separate output directory for each guest libc')
host = next(line[6:] for line in subprocess.check_output(['rustc', '-vV'], text=True).splitlines() if line.startswith('host: '))
rust = Path(subprocess.check_output(['rustc', '--print', 'sysroot'], text=True).strip())
linker = rust / f'lib/rustlib/{host}/bin/rust-lld'
wrapper = out / 'ld.lld'
wrapper.write_text('#!/bin/sh\nexec ' + shlex.quote(str(linker)) + ' -flavor gnu "$@"\n')
wrapper.chmod(0o700)
def compiler(target, sdk, library):
    return ['clang', '--target=x86_64-linux-' + target, '--sysroot=' + str(sdk),
            '--ld-path=' + str(wrapper), '-nodefaultlibs', '-nostartfiles', '-O2',
            '-Wall', '-Wextra', '-Werror', '-Wno-misleading-indentation',
            '-I' + str(args.headers.resolve()), '-L' + str(library)]
cc = compiler('gnu', sysroot, libs)
guest_cc = compiler('musl' if musl else 'gnu', guest_sysroot, guest_libs)
stub = root / 'runtime/crates/trames-vulkan/guest/calls-amd64.S'
icd = bundle / 'libtrames_vulkan_icd.so'
subprocess.run([*guest_cc, '-shared', '-fPIC', '-fvisibility=hidden',
                str(source / 'icd.c'), str(stub), '-lc',
                '-Wl,--no-undefined', '-Wl,-z,noexecstack', '-o', str(icd)], check=True)
def elf(path, kind):
    data = path.read_bytes()
    if data[:7] != b'\x7fELF\x02\x01\x01' or int.from_bytes(data[16:18], 'little') != kind or int.from_bytes(data[18:20], 'little') != 62:
        raise ValueError('wrong amd64 ELF: ' + str(path))
elf(icd, 3)
fixture = product / 'tests/fixtures/vulkan-compute.c'
def build_client(command, library, loader, vulkan_library, output):
    subprocess.run([*command, '-pie', str(library / 'Scrt1.o'), str(library / 'crti.o'),
                    str(fixture), '-L' + str(vulkan_library), '-l:libvulkan.so.1', '-lc',
                    str(library / 'crtn.o'), '-Wl,--dynamic-linker=' + loader,
                    '-o', str(output)], check=True)
    elf(output, 3)
build_client(cc, libs, '/lib64/ld-linux-x86-64.so.2', vulkan, bundle / 'vulkan-compute')
if musl:
    build_client(guest_cc, guest_libs, guest_loader, guest_libs, bundle / 'vulkan-compute-guest')
shader = args.shader.read_bytes()
if len(shader) < 20 or shader[:4] != b'\x03\x02\x23\x07' or len(shader) % 4:
    parser.error('--shader must be SPIR-V for the original compute fixture')
(bundle / 'vulkan-compute.spv').write_bytes(shader)
def copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
guest = bundle / 'rootfs'
if musl:
    for name in ['ld-musl-x86_64.so.1', 'libc.musl-x86_64.so.1']:
        copy(guest_sysroot / 'lib' / name, guest / 'lib' / name)
    copy(guest_libs / 'libvulkan.so.1', guest / 'usr/lib/libvulkan.so.1')
else:
    for name in ['libc.so.6', 'libm.so.6', 'ld-linux-x86-64.so.2']:
        copy(libs / name, guest / 'usr/lib/x86_64-linux-gnu' / name)
    copy(libs / 'ld-linux-x86-64.so.2', guest / 'lib64/ld-linux-x86-64.so.2')
    copy(vulkan / 'libvulkan.so.1', guest / 'usr/lib/x86_64-linux-gnu/libvulkan.so.1')
copy(bundle / ('vulkan-compute-guest' if musl else 'vulkan-compute'), guest / 'test/vulkan-compute')
(bundle / 'vulkan-profile.json').write_text(json.dumps({
    'guest_libc': guest_libc, 'native_libc': 'glibc',
    'bundled_icd': f'guest/amd64/{guest_libc}/libtrames_vulkan_icd.so',
    'reference': 'same original C source; native GNU driver, selected guest libc/loader/ICD',
}, indent=2) + '\n')
copy(bundle / 'vulkan-compute.spv', guest / 'test/vulkan-compute.spv')
# An installed ICD is needed for the default-disabled test. Enabled tests also
# exercise the normal cold-start --vulkan-icd installer against these files.
copy(icd, guest / 'usr/lib/libtrames_vulkan_icd.so')
copy(icd, bundle / f'guest/amd64/{guest_libc}/libtrames_vulkan_icd.so')
if args.shell:
    header = args.shell.read_bytes()[:64]
    if header[:7] != b'\x7fELF\x02\x01\x01' or int.from_bytes(header[18:20], 'little') != 62:
        parser.error('--shell must be an amd64 ELF for the selected libc')
    copy(args.shell, guest / 'bin/sh')
    subprocess.run([*guest_cc, '-pie', str(guest_libs / 'Scrt1.o'), str(guest_libs / 'crti.o'),
                    str(root / 'tests/fixtures/read-file.c'), '-lc', str(guest_libs / 'crtn.o'),
                    '-Wl,--dynamic-linker=' + guest_loader, '-o', str(bundle / 'read-file')], check=True)
    elf(bundle / 'read-file', 3)
    copy(bundle / 'read-file', guest / 'test/read-file')
    copy(root / 'scripts/validate-amd64-vulkan-environment.py', bundle / 'validate-amd64-vulkan-environment.py')
manifest = guest / 'usr/share/vulkan/icd.d/trames.json'
manifest.parent.mkdir(parents=True, exist_ok=True)
manifest.write_text(json.dumps({'file_format_version': '1.0.0', 'ICD': {
    'api_version': '1.1.0', 'library_path': '/usr/lib/libtrames_vulkan_icd.so'}}, indent=2) + '\n')
# Select the private Intel driver explicitly; never change system loader files.
copy(vulkan / 'libvulkan_intel.so', bundle / 'host/libvulkan_intel.so')
copy(root / 'scripts/validate-amd64-vulkan.py', bundle / 'validate-amd64-vulkan.py')
if args.wsi_sysroot:
    wsi = args.wsi_sysroot.resolve()
    wsi_libs = wsi / 'usr/lib/x86_64-linux-gnu'
    def wsi_client(command, library, loader, extra, fixture_name, output, vulkan_library=None):
        subprocess.run([*command, '-I' + str(wsi / 'usr/include'), '-pie',
            str(library / 'Scrt1.o'), str(library / 'crti.o'),
            str(root / 'tests/fixtures' / fixture_name), *extra,
            *(['-L' + str(vulkan_library), '-l:libvulkan.so.1'] if vulkan_library else []),
            '-lc', str(library / 'crtn.o'), '-Wl,--dynamic-linker=' + loader,
            '-o', str(output)], check=True)
        elf(output, 3)
    wsi_client(cc, libs, '/lib64/ld-linux-x86-64.so.2',
        ['-L' + str(wsi_libs), '-l:libxcb.so.1'], 'vulkan-wsi.c', bundle / 'wsi-native', vulkan)
    wsi_client(guest_cc, guest_libs, guest_loader, ['-DTRAMES_WSI_GUEST'],
        'vulkan-wsi.c', guest / 'test/wsi', guest_libs if musl else vulkan)
    wsi_client(cc, libs, '/lib64/ld-linux-x86-64.so.2',
        ['-L' + str(wsi_libs), '-l:libxcb.so.1'], 'x11-probe.c', bundle / 'x11-probe')
    for name in ['Xvfb', 'xkbcomp']:
        copy(wsi / 'usr/bin' / name, bundle / 'host/bin' / name)
    for name in ['libXfont2.so.2', 'libfontenc.so.1', 'libxkbfile.so.1']:
        copy(wsi_libs / name, bundle / 'host/lib' / name)
    shutil.copytree(wsi / 'usr/share/X11/xkb', bundle / 'host/xkb', dirs_exist_ok=True)
    copy(root / 'scripts/validate-amd64-wsi.py', bundle / 'validate-amd64-wsi.py')
    copy(root / 'scripts/validate-amd64-weston.py', bundle / 'validate-amd64-weston.py')
    copy(vulkan / 'libvulkan_lvp.so', bundle / 'host/libvulkan_lvp.so')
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
    'guest_libc': guest_libc, 'native_libc': 'glibc', 'managed_vulkan': args.shell is not None,
    'wsi': args.wsi_sysroot is not None,
    'wsi_fixture_sha256': {name: digest(root / 'tests/fixtures' / name)
        for name in ['vulkan-wsi.c', 'x11-probe.c']} if args.wsi_sysroot else {},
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
