#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the real CLI in a private directory inside a bounded KVM service."""
import argparse
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--skip-unit-checks', action='store_true', help='reuse already passed checks when their sources are unchanged')
parser.add_argument('--managed-only', action='store_true', help='reuse passed standalone/store cases and validate named environments')
parser.add_argument('--existing-registry', type=Path, help='continue a previously created private test environment')
options = parser.parse_args()
if options.existing_registry and not options.managed_only:
    parser.error('--existing-registry requires --managed-only')
bundle = Path(__file__).resolve().parent
distribution = json.loads((bundle / 'build.json').read_text()).get('distribution', 'alpine')
assert distribution in ('alpine', 'debian'), distribution
work = Path(tempfile.mkdtemp(prefix='cli-work-', dir=bundle))
env = dict(os.environ, TRAMES_HOME=str(options.existing_registry or work / 'registry'))
# Transient system services may omit the account's normal login environment.
env.setdefault('HOME', pwd.getpwuid(os.getuid()).pw_dir)
results = []
print('CLI records:', work, flush=True)


def run(label, *args, code=0, timeout=30):
    return invoke(label, 'trames', *args, code=code, timeout=timeout)


def invoke(label, executable, *args, code=0, timeout=30):
    result = subprocess.run([str(bundle / executable), *map(str, args)], env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=timeout)
    (work / (label + '.stdout')).write_bytes(result.stdout)
    (work / (label + '.stderr')).write_bytes(result.stderr)
    results.append({'case': label, 'exit': result.returncode})
    print(label, 'exit=', result.returncode, flush=True)
    assert result.returncode == code, (label, result.stderr.decode(errors='replace'))
    return result.stdout


started = False
try:
    for label, executable, selector, extra in [
        ('kvm-native', 'kvm-tests', 'x86_64::', ['--ignored']),
        ('cpu-alias', 'kvm-tests', 'tests::selected_cpu_has_the_compiled_guest_abi', ['--exact']),
        ('cli-options', 'app-tests', 'foreground::tests::', []),
        ('cli-selection', 'app-tests', 'environments::tests::', []),
        ('cli-control', 'app-tests', 'control::tests::', []),
    ]:
        if not options.skip_unit_checks:
            output = invoke(label, executable, selector, *extra, '--test-threads=1')
            assert re.search(rb'test result: ok\. [1-9][0-9]* passed;', output), output
    if not options.managed_only:
        doctor = json.loads(run('doctor', 'doctor', '--json', '--require-kvm'))
        assert doctor['host']['backend_implemented']
        assert doctor['host']['cpu']['architecture'] == 'x86_64'
        assert doctor['host']['host_page_size'] == 4096
        assert doctor['runtime']['commit'] == json.loads((bundle / 'build.json').read_text())['runtime_commit']
        common = ['--cpus', '2', '--memory-mib', '128', '--timeout-ms', '15000']
        assert b'Usage: trames' in run('guest-help', 'run', *common, '--', bundle / 'guest-trames', '--help')
        run('reject-arm', 'run', *common, '--', bundle / 'guest-arm64', '--help', code=2)
        assert b'machine does not match selected guest ABI' in (work / 'reject-arm.stderr').read_bytes()
        store = work / 'store'
        script = '''
test "$(uname -m)" = x86_64
printf 'persistent-amd64\n' >/tmp/native-data
cp /tmp/native-data /tmp/native-copy
cmp /tmp/native-data /tmp/native-copy
test "$(stat -c '%s' /tmp/native-copy)" = 17
test "$(printf native | tr a-z A-Z)" = NATIVE
printf 'cli-rootfs ok\n'
'''
        assert run('store-create', 'run', *common, '--store', store, '--rootfs', bundle / 'rootfs.tar.gz',
               '--', '/bin/sh', '-ec', script) == b'cli-rootfs ok\n'
        assert run('store-reopen', 'run', *common, '--store', store, '--', '/bin/sh', '-ec',
               'test "$(cat /tmp/native-data)" = persistent-amd64; echo cli-store ok') == b'cli-store ok\n'
        assert run('read-file', 'read-file', '--store', store, '--', '/tmp/native-data') == b'persistent-amd64\n'
    if not options.existing_registry:
        run('env-create', 'env', 'create', 'native', '--distro', distribution, '--archive', bundle / 'rootfs.tar.gz',
            '--cpus', '1', '--memory', '128MiB', timeout=90 if distribution == 'debian' else 30)
    created = json.loads(run('env-created', 'env', 'inspect', 'native'))
    assert created['distribution'] == distribution
    assert created['config']['image']['sha256'] == json.loads((bundle / 'build.json').read_text())['rootfs_sha256']
    run('env-start', 'env', 'start', 'native')
    started = True
    assert b'Usage: trames' in run('injected-cli', '-e', 'native', 'exec', '--', '/usr/bin/trames', '--help')
    status = json.loads(run('guest-status', '-e', 'native', 'exec', '--', '/usr/bin/trames', 'status', '--json'))
    assert status['ok'] is True
    assert status['data']['platform'] == 'linux'
    assert status['data']['environment']['name'] == 'native'
    assert all(not capability['allowed'] and not capability['supported']
               for capability in status['data']['capabilities'].values())
    assert run('managed-exec', '-e', 'native', 'exec', '--', '/bin/sh', '-ec',
               'test "$(uname -m)" = x86_64; echo cli-managed ok') == b'cli-managed ok\n'
    if distribution == 'debian':
        assert run('managed-glibc', '-e', 'native', 'exec', '--', '/bin/sh', '-ec',
                   'test "$(dpkg --print-architecture)" = amd64; test "$(getconf GNU_LIBC_VERSION)" = "glibc 2.41"; '
                   'printf "debian-persistent\\n" >/root/native-data; echo cli-debian ok') == b'cli-debian ok\n'
    run('env-stop', 'env', 'stop', 'native')
    started = False
    state = json.loads(run('env-stopped', 'env', 'inspect', 'native'))
    assert state['running'] is False
    if distribution == 'debian':
        run('env-restart', 'env', 'start', 'native')
        started = True
        assert run('managed-persistent', '-e', 'native', 'exec', '--', '/bin/cat', '/root/native-data') == b'debian-persistent\n'
        run('env-restop', 'env', 'stop', 'native')
        started = False
        assert json.loads(run('env-restopped', 'env', 'inspect', 'native'))['running'] is False
    report = {'native_guest_cli': True, 'named_environment': True, 'distribution': distribution}
    if not options.managed_only:
        report.update(normal_cli=True, persistent_store=True, wrong_isa_rejected=True)
    print(json.dumps(report), flush=True)
finally:
    if started:
        run('cleanup-stop', 'env', 'stop', 'native')
    (work / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
