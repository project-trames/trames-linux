#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate native CLI probe reports inside a bounded Linux/amd64 KVM service."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

bundle = Path(__file__).resolve().parent
work = Path(tempfile.mkdtemp(prefix='probe-work-', dir=bundle))
build = json.loads((bundle / 'build.json').read_text())
print('Probe records:', work, flush=True)
results = []
for label, arguments, transport, expected in [
    ('auto', ['--iterations', '64'], None, 0),
    ('out', ['--iterations', '2', '--transport', 'out'], 'out', 0),
    ('wrong-transport', ['--iterations', '2', '--transport', 'mmio'], None, 2),
]:
    env = os.environ.copy()
    env.pop('TRAMES_KVM_TRANSPORT', None)
    if transport:
        env['TRAMES_KVM_TRANSPORT'] = transport
    result = subprocess.run([str(bundle / 'trames'), 'probe', '--json', '--deadline-ms', '2000', *arguments],
                            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=15)
    (work / (label + '.stdout')).write_bytes(result.stdout)
    (work / (label + '.stderr')).write_bytes(result.stderr)
    results.append({'case': label, 'exit': result.returncode})
    (work / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
    print(label, 'exit=', result.returncode, flush=True)
    assert result.returncode == expected, (label, result.stderr.decode(errors='replace'))
    if expected:
        assert b'select auto or out' in result.stderr
        continue
    data = json.loads(result.stdout)
    assert data['runtime']['commit'] == build['runtime_commit']
    report = data['probe']
    assert report['transport'] == 'out'
    assert report['host']['host_arch'] == 'x86_64'
    assert report['host']['backend_implemented']
    assert report['guest_page_size'] == 4096
    for key in ['hardware_executed', 'registers_preserved', 'canonical_memory',
                'permission_fault', 'permission_resume', 'unmapped_fault',
                'monitor_isolated', 'execute_fault', 'deadline_interrupted']:
        assert report[key] is True, (label, key)
    assert 'el1_isolated' not in report
    assert report['syscall_round_trips'] == (64 if label == 'auto' else 2)
    assert report['kvm_run_calls'] == 2 * report['syscall_round_trips']
    assert report['elapsed_ns'] > 0 and report['deadline_elapsed_ns'] > 0
    assert report['ram_slots'] >= 1 and report['ram_bytes'] >= 4096
print(json.dumps({'native_probe': True, 'auto_and_out': True, 'wrong_transport_rejected': True}), flush=True)
