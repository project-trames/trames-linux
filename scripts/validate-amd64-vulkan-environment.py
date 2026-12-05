#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check named-environment Vulkan preparation and GPU execution in a private registry."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parent
os.chdir(root)
subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], check=True)
profile = json.loads((root / 'vulkan-profile.json').read_text())
source = root / profile['bundled_icd']
host_manifest = root / 'host/managed-intel.json'
host_manifest.write_text(json.dumps({'file_format_version': '1.0.0', 'ICD': {
    'api_version': '1.3.0', 'library_path': str(root / 'host/libvulkan_intel.so')}}, indent=2) + '\n')
records = []
with tempfile.TemporaryDirectory(prefix='managed-vulkan-', dir=root) as temporary:
    temp = Path(temporary)
    xdg = temp / 'xdg';xdg.mkdir(mode=0o700)
    env = os.environ | {'TRAMES_HOME': str(temp / 'registry'), 'XDG_CONFIG_HOME': str(temp / 'config'),
        'XDG_RUNTIME_DIR': str(xdg), 'XDG_CACHE_HOME': str(xdg / 'cache'), 'LC_ALL': 'C',
        'VK_DRIVER_FILES': str(host_manifest), 'VK_ICD_FILENAMES': str(host_manifest),
        'MESA_SHADER_CACHE_DISABLE': 'true'}
    env.pop('TRAMES_GUEST_ASSETS', None)
    def run(*args, code=0, extra=None):
        result = subprocess.run([str(root / 'trames'), *map(str, args)], env=env | (extra or {}),
                                capture_output=True, timeout=25)
        assert result.returncode == code, (args, result.returncode, result.stdout, result.stderr)
        return result
    def record(case, **data):
        records.append(dict(case=case, passed=True, guest_libc=profile['guest_libc'], **data))
        (root / 'managed-results.json').write_text(json.dumps(records, indent=2) + '\n')
        print(json.dumps(records[-1]), flush=True)
    def configure(name, enabled):
        run('-e', name, 'config', 'set', 'components.vulkan', str(enabled).lower())
    def execute(name, *args):
        return run('-e', name, 'exec', '--setenv', 'VK_DRIVER_FILES=/usr/share/vulkan/icd.d/trames.json', '--', *args)
    def exported(name, path):
        return execute(name, '/test/read-file', path).stdout
    library = '/usr/lib/libtrames_vulkan_icd.so'
    manifest = '/usr/share/vulkan/icd.d/trames.json'
    try:
        shutil.copytree(root / 'rootfs', temp / 'rootfs')
        for path in [library, manifest]:
            (temp / 'rootfs' / path.lstrip('/')).unlink()
        # Leave the architecture's default Vulkan setting untouched: amd64 stays off.
        run('config', '--global', 'set', 'defaults.display.windows', 'false',
            'defaults.resources.cpus', '1', 'defaults.resources.memory', '128MiB',
            'defaults.network.mode', 'none')
        for name in ['gpu', 'missing']:
            run('env', 'create', name, '--rootfs', temp / 'rootfs')
        run('env', 'start', 'gpu')
        execute('gpu', '/bin/sh', '-c', f'test ! -e {library} && test ! -e {manifest}')
        run('env', 'stop', 'gpu')
        record('default-disabled-does-not-install')

        configure('missing', True)
        empty = temp / 'empty';empty.mkdir()
        failed = run('env', 'start', 'missing', code=2, extra={'TRAMES_GUEST_ASSETS': str(empty)})
        assert b'missing guest Vulkan ICD' in failed.stderr, failed.stderr
        assert not json.loads(run('env', 'inspect', 'missing', '--json').stdout)['running']
        wrong = bytearray(source.read_bytes());wrong[18:20] = (183).to_bytes(2, 'little')
        bad = temp / 'wrong/amd64' / profile['guest_libc'];bad.mkdir(parents=True);(bad / source.name).write_bytes(wrong)
        failed = run('env', 'start', 'missing', code=2, extra={'TRAMES_GUEST_ASSETS': str(temp / 'wrong')})
        assert b'does not match' in failed.stderr, failed.stderr
        record('missing-and-wrong-isa-assets-rejected')

        native = subprocess.run([str(root / 'vulkan-compute'), str(root / 'vulkan-compute.spv'), 'coherent'],
                                env=env, capture_output=True, timeout=25, check=True)
        assert native.stdout.endswith(b'vulkan-compute-ok\n') and b'(type=1)' in native.stderr
        configure('gpu', True)
        run('env', 'start', 'gpu')
        result = execute('gpu', '/test/vulkan-compute', '/test/vulkan-compute.spv', 'coherent')
        assert result.stdout == native.stdout
        assert exported('gpu', library) == source.read_bytes()
        assert json.loads(exported('gpu', manifest))['ICD']['library_path'] == library
        execute('gpu', '/bin/sh', '-c', 'printf keep > /usr/lib/trames-vulkan-user-data')
        run('env', 'stop', 'gpu')
        record('enable-installs-matching-icd-and-computes', stdout=result.stdout.decode())

        run('env', 'start', 'gpu', extra={'TRAMES_GUEST_ASSETS': str(empty)})
        assert exported('gpu', library) == source.read_bytes()
        assert exported('gpu', '/usr/lib/trames-vulkan-user-data') == b'keep'
        result = execute('gpu', '/test/vulkan-compute', '/test/vulkan-compute.spv', 'coherent')
        assert result.stdout == native.stdout
        run('env', 'stop', 'gpu')
        record('restart-without-bundle-reuses-installed-icd')

        configure('gpu', False)
        run('env', 'start', 'gpu', extra={'TRAMES_GUEST_ASSETS': str(empty)})
        denied = execute('gpu', '/test/vulkan-compute', '/test/vulkan-compute.spv', 'disabled')
        assert denied.stdout == b'vulkan-disabled-ok\n'
        assert exported('gpu', library) == source.read_bytes()
        assert exported('gpu', '/usr/lib/trames-vulkan-user-data') == b'keep'
        run('env', 'stop', 'gpu')
        record('disable-revokes-capability-and-preserves-files')
    finally:
        for name in ['gpu', 'missing']:
            subprocess.run([str(root / 'trames'), 'env', 'stop', name], env=env, capture_output=True, timeout=25)
print('managed amd64 Vulkan GPU acceptance passed', flush=True)
