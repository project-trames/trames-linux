#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run prebuilt native/KVM Vulkan compute comparisons using a private Intel ICD."""
from pathlib import Path
import json
import os
import subprocess
import shutil
import tempfile

root = Path(__file__).resolve().parent
os.chdir(root)
subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], check=True)
profile = json.loads((root / 'vulkan-profile.json').read_text())
host_manifest = root / 'host/intel.json'
host_manifest.write_text(json.dumps({'file_format_version': '1.0.0', 'ICD': {
    'api_version': '1.3.0', 'library_path': str(root / 'host/libvulkan_intel.so')}}, indent=2) + '\n')
xdg = root / 'xdg'
xdg.mkdir(mode=0o700, exist_ok=True)
env = os.environ | {'VK_DRIVER_FILES': str(host_manifest), 'VK_ICD_FILENAMES': str(host_manifest),
                    'MESA_SHADER_CACHE_DISABLE': 'true', 'XDG_RUNTIME_DIR': str(xdg),
                    'XDG_CACHE_HOME': str(xdg / 'cache'), 'LC_ALL': 'C'}
results = []
def record(case, result, passed):
    data = dict(case=case, passed=passed, code=result.returncode,
                guest_libc=profile['guest_libc'], native_libc=profile['native_libc'],
                stdout=result.stdout.decode(errors='replace'), stderr=result.stderr.decode(errors='replace'))
    results.append(data)
    (root / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
    print(json.dumps(data), flush=True)
    assert passed, data

def guest(mode, enabled=True, cpus=1):
    flags = (['--vulkan-icd', str(root / 'libtrames_vulkan_icd.so')] if cpus == 1 else ['--vulkan']) if enabled else []
    return [str(root / 'trames'), 'run', *flags, '--cpus', str(cpus),
            '--rootfs', str(guest_root), '--timeout-ms', '30000',
            '--setenv', 'VK_DRIVER_FILES=/usr/share/vulkan/icd.d/trames.json',
            '--', '/test/vulkan-compute', '/test/vulkan-compute.spv', *([mode] if mode else [])]

with tempfile.TemporaryDirectory(prefix='vulkan-work-', dir=root) as work:
    guest_root = Path(work) / 'rootfs'
    shutil.copytree(root / 'rootfs', guest_root)
    installed = guest_root / 'usr/lib/libtrames_vulkan_icd.so'
    installed.unlink()
    (guest_root / 'usr/share/vulkan/icd.d/trames.json').unlink()
    assert not installed.exists()
    inode = None
    for mode in ['', 'coherent']:
        native = subprocess.run([str(root / 'vulkan-compute'), str(root / 'vulkan-compute.spv'),
                                 *([mode] if mode else [])], env=env, capture_output=True, timeout=35)
        record(f'{mode or "explicit"}/native', native, native.returncode == 0 and
               native.stdout.endswith(b'vulkan-compute-ok\n') and
               b'Intel' in native.stderr and b'(type=1)' in native.stderr)
        for cpus in [1, 4]:
            result = subprocess.run(guest(mode, cpus=cpus), env=env, capture_output=True, timeout=35)
            record(f'{mode or "explicit"}/kvm/{cpus}-workers', result,
                   result.returncode == 0 and result.stdout == native.stdout)
            assert installed.read_bytes() == (root / 'libtrames_vulkan_icd.so').read_bytes()
            manifest = json.loads((guest_root / 'usr/share/vulkan/icd.d/trames.json').read_text())
            assert manifest['ICD']['library_path'] == '/usr/lib/libtrames_vulkan_icd.so'
            if inode is None:
                inode = installed.stat().st_ino
            else:
                assert installed.stat().st_ino == inode, 'reuse/reinstall changed an identical ICD inode'
    # The original frontend must refuse before entering an ungranted private stub.
    result = subprocess.run(guest('disabled', enabled=False), env=env, capture_output=True, timeout=15)
    record('disabled-by-default', result, result.returncode == 0 and result.stdout == b'vulkan-disabled-ok\n')
    print('amd64 native/KVM Intel Vulkan compute acceptance passed; window presentation untested', flush=True)
