#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise named audio configuration and cold plugin installation in a private registry."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parent
os.chdir(root)
subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], check=True)
profile = json.loads((root / 'audio-profile.json').read_text())
plugin = profile['plugin']
source = root / profile['bundled_plugin']
native_command = [str(root / 'audio')]
if profile['native_loader']:
    native_command = [str(root / profile['native_loader']), '--library-path',
                      ':'.join(str(root / p) for p in profile['native_library_path']), *native_command]
samples = root / 'managed-samples.raw'
config = root / 'managed-host.conf'
config.write_text('</usr/share/alsa/alsa.conf>\npcm.trames_clock {type trames_clock}\n'
                  f'pcm.trames_file {{type file slave.pcm null file "{samples}" format raw}}\n')
base_env = os.environ | {'LC_ALL': 'C', 'ALSA_CONFIG_PATH': str(config), 'ALSA_PLUGIN_DIR': str(root),
                        'TRAMES_AUDIO_OUTPUT_DEVICE': 'trames_file', 'TRAMES_AUDIO_INPUT_DEVICE': 'trames_clock'}
base_env.pop('TRAMES_GUEST_ASSETS', None)
records = []
with tempfile.TemporaryDirectory(prefix='managed-audio-', dir=root) as temporary:
    temp = Path(temporary)
    env = base_env | {'TRAMES_HOME': str(temp / 'registry'), 'XDG_CONFIG_HOME': str(temp / 'config')}
    def run(*args, code=0, extra=None):
        result = subprocess.run([str(root / 'trames'), *map(str, args)], env=env | (extra or {}),
                                capture_output=True, timeout=25)
        assert result.returncode == code, (args, result.returncode, result.stdout, result.stderr)
        return result
    def record(case, **data):
        records.append(dict(case=case, passed=True, **data))
        (root / 'managed-results.json').write_text(json.dumps(records, indent=2) + '\n')
        print(json.dumps(records[-1]), flush=True)
    def configure(name, **settings):
        args = []
        for key, value in settings.items():
            args += [key, str(value).lower()]
        run('-e', name, 'config', 'set', *args)
    def execute(name, *args, **kwargs):
        return run('-e', name, 'exec', '--', *args, **kwargs)
    def exported(name, path):
        return execute(name, '/test/read-file', path).stdout
    try:
        shutil.copytree(root / 'rootfs', temp / 'rootfs')
        (temp / 'rootfs' / plugin).unlink()
        run('config', '--global', 'set', 'defaults.components.vulkan', 'false',
            'defaults.display.windows', 'false', 'defaults.resources.cpus', '1',
            'defaults.resources.memory', '128MiB', 'defaults.network.mode', 'none')
        for name in ['audio', 'missing']:
            run('env', 'create', name, '--rootfs', temp / 'rootfs')
        run('env', 'start', 'audio')
        execute('audio', '/bin/sh', '-c', f'test ! -e /{plugin} && test ! -e /etc/asound.conf')
        run('env', 'stop', 'audio')
        record('disabled-does-not-install')

        configure('missing', **{'components.audio': True})
        empty = temp / 'empty';empty.mkdir()
        failed = run('env', 'start', 'missing', code=2, extra={'TRAMES_GUEST_ASSETS': str(empty)})
        assert b'missing guest audio plugin' in failed.stderr, failed.stderr
        assert not json.loads(run('env', 'inspect', 'missing', '--json').stdout)['running']
        wrong = bytearray(source.read_bytes());wrong[18:20] = (183).to_bytes(2, 'little')
        bad = temp / 'wrong/amd64' / profile['guest_libc'];bad.mkdir(parents=True);(bad / source.name).write_bytes(wrong)
        failed = run('env', 'start', 'missing', code=2, extra={'TRAMES_GUEST_ASSETS': str(temp / 'wrong')})
        assert b'does not match' in failed.stderr, failed.stderr
        record('missing-and-wrong-isa-assets-rejected')

        configure('audio', **{'components.audio': True})
        run('env', 'start', 'audio')
        native = subprocess.run([*native_command, 'trames_file', 'playback'],
                                env=base_env | {'ALSA_PLUGIN_DIR': str(root / profile['native_plugin_dir'])},
                                capture_output=True, timeout=15, check=True)
        reference = samples.read_bytes();assert len(reference) == 3840;samples.unlink()
        result = execute('audio', '/test/audio', 'trames', 'playback')
        assert result.stdout == native.stdout == b'playback:960 frames\n' and samples.read_bytes() == reference
        denied = execute('audio', '/test/audio', 'trames', 'capture', code=1)
        assert b'Permission denied' in denied.stderr
        custom = 'pcm.trames {type trames}\n# user configuration survives restart\n'
        execute('audio', '/bin/sh', '-c', "printf '%s' '" + custom + "' > /etc/asound.conf")
        assert exported('audio', '/' + plugin) == source.read_bytes()
        assert exported('audio', '/etc/asound.conf') == custom.encode()
        run('env', 'stop', 'audio')
        record('output-installs-plugin-and-preserves-capture-permission', samples_sha256=hashlib.sha256(reference).hexdigest())

        configure('audio', **{'components.audio': False, 'components.audio_input': True})
        # No bundle: the previously installed, validated plugin remains usable.
        run('env', 'start', 'audio', extra={'TRAMES_GUEST_ASSETS': str(empty)})
        assert exported('audio', '/' + plugin) == source.read_bytes()
        assert exported('audio', '/etc/asound.conf') == custom.encode()
        result = execute('audio', '/test/audio', 'trames', 'capture')
        assert result.stdout == b'capture:960 frames\n'
        denied = execute('audio', '/test/audio', 'trames', 'playback', code=1)
        assert b'Permission denied' in denied.stderr
        assert exported('audio', '/etc/asound.conf') == custom.encode()
        run('env', 'stop', 'audio')
        record('input-only-reuses-installed-plugin-and-custom-config')

        configure('audio', **{'components.audio_input': False})
        run('env', 'start', 'audio', extra={'TRAMES_GUEST_ASSETS': str(empty)})
        denied = execute('audio', '/test/audio', 'trames', 'playback', code=1)
        assert b'No such device' in denied.stderr
        assert exported('audio', '/' + plugin) == source.read_bytes()
        assert exported('audio', '/etc/asound.conf') == custom.encode()
        run('env', 'stop', 'audio')
        record('disable-revokes-capability-without-removing-user-files')
    finally:
        for name in ['audio', 'missing']:
            subprocess.run([str(root / 'trames'), 'env', 'stop', name], env=env,
                           capture_output=True, timeout=25)
print('managed amd64 audio acceptance passed', flush=True)
