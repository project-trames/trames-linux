#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run a prebuilt amd64 audio bundle; never compile or install host packages."""
from pathlib import Path
import hashlib
import json
import os
import subprocess

root = Path(__file__).resolve().parent
os.chdir(root)
subprocess.run(['sha256sum', '-c', 'SHA256SUMS'], check=True)
profile = json.loads((root / 'audio-profile.json').read_text())
native_command = [str(root / 'audio')]
if profile['native_loader']:
    native_command = [str(root / profile['native_loader']), '--library-path',
                      ':'.join(str(root / p) for p in profile['native_library_path']), *native_command]
samples = root / 'samples.raw'
config = root / 'host.conf'
config.write_text('</usr/share/alsa/alsa.conf>\n'
                  'pcm.trames_clock {type trames_clock}\n'
                  f'pcm.trames_file {{type file slave.pcm null file "{samples}" format raw}}\n')
env = os.environ | {'ALSA_CONFIG_PATH': str(config), 'ALSA_PLUGIN_DIR': str(root),
                    'LC_ALL': 'C',
                    'TRAMES_AUDIO_OUTPUT_DEVICE': 'trames_file',
                    'TRAMES_AUDIO_INPUT_DEVICE': 'trames_clock'}
results = []
def command(mode, enabled, cpus=2):
    return [str(root / 'trames'), 'run', *enabled, '--cpus', str(cpus), '--rootfs', str(root / 'rootfs'),
            '--timeout-ms', '10000', '--setenv', 'ALSA_CONFIG_PATH=/test/asound.conf',
            '--setenv', 'ALSA_PLUGIN_DIR=/' + str(Path(profile['plugin']).parent),
            '--', '/test/audio', 'trames', mode]
def record(case, result, passed, **extra):
    data = dict(case=case, passed=passed, code=result.returncode,
                stdout=result.stdout.decode(errors='replace'), stderr=result.stderr.decode(errors='replace'), **extra)
    results.append(data)
    (root / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
    print(json.dumps(data), flush=True)
    assert passed, data
for mode, device, flag in [('playback', 'trames_file', '--audio'), ('capture', 'trames_clock', '--audio-input')]:
    native = subprocess.run([*native_command, device, mode],
                            env=env | {'ALSA_PLUGIN_DIR': str(root / profile['native_plugin_dir'])},
                            capture_output=True, timeout=15)
    record(mode + '/native', native, native.returncode == 0 and native.stdout == f'{mode}:960 frames\n'.encode())
    reference = samples.read_bytes() if mode == 'playback' else None
    if reference is not None:
        assert reference == bytes(i % 251 for i in range(1920)) * 2
    for cpus in [1, 4]:
        if reference is not None:
            samples.unlink(missing_ok=True)
        guest = subprocess.run(command(mode, [flag], cpus), env=env, capture_output=True, timeout=20)
        actual = samples.read_bytes() if reference is not None and samples.exists() else None
        record(f'{mode}/kvm/{cpus}-workers', guest, guest.returncode == 0 and guest.stdout == native.stdout and
               (reference is None or actual == reference),
               samples_sha256=hashlib.sha256(actual).hexdigest() if actual is not None else None)
for case, mode, flags, error in [('disabled-by-default', 'playback', [], b'No such device'),
                                ('capture-not-granted', 'capture', ['--audio'], b'Permission denied')]:
    denied = subprocess.run(command(mode, flags), env=env, capture_output=True, timeout=20)
    record(case, denied, denied.returncode == 1 and not denied.stdout and error in denied.stderr)
print('amd64 ALSA software PCM acceptance passed; physical sound hardware untested', flush=True)
