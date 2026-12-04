#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run native guest package/application checks in an existing private test registry."""
import argparse
import json
import os
from pathlib import Path
import pwd
import runpy
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--trames', type=Path, required=True)
parser.add_argument('--registry', type=Path, required=True)
parser.add_argument('--out', type=Path, required=True)
parser.add_argument('--step', choices=['dns', 'update', 'install', 'configure', 'workloads', 'python', 'node', 'services', 'terminal', 'systemd-probe', 'systemd-install'], required=True)
parser.add_argument('--apt-timeout', type=float, default=300, help='seconds allowed for apt on the test host')
parser.add_argument('--fixtures', type=Path, help='directory containing the amd64 application and service fixtures')
options = parser.parse_args()
if options.apt_timeout <= 0:
    parser.error('--apt-timeout must be positive')
if options.step in ('workloads', 'python', 'node', 'services') and not options.fixtures:
    parser.error('application workloads require --fixtures')
options.out.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp(prefix=options.step + '-', dir=options.out))
env = dict(os.environ, TRAMES_HOME=str(options.registry.resolve()))
env.setdefault('HOME', pwd.getpwuid(os.getuid()).pw_dir)
rows = []
print('Application records:', work, flush=True)


def run(label, *arguments, timeout=30):
    command = [str(options.trames.resolve()), *map(str, arguments)]
    stdout_path = work / (label + '.stdout')
    stderr_path = work / (label + '.stderr')
    # Keep partial output available while apt is running and if the outer service
    # deadline terminates the driver; process timeouts still stop the environment.
    with stdout_path.open('wb') as stdout_file, stderr_path.open('wb') as stderr_file:
        try:
            result = subprocess.run(command, env=env, stdin=subprocess.DEVNULL,
                                    stdout=stdout_file, stderr=stderr_file, timeout=timeout)
            code = result.returncode
        except subprocess.TimeoutExpired:
            code = 'timeout'
    stdout, stderr = stdout_path.read_bytes(), stderr_path.read_bytes()
    rows.append({'case': label, 'argv': list(map(str, arguments)), 'exit': code})
    print(label, 'exit=', code, flush=True)
    assert code == 0, (label, stdout[-4096:].decode(errors='replace'), stderr[-4096:].decode(errors='replace'))
    return stdout


started = False
try:
    state = json.loads(run('before', 'env', 'inspect', 'native'))
    assert state['distribution'] == 'debian' and state['running'] is False
    run('memory', '-e', 'native', 'config', 'set', 'resources.memory', '512MiB')
    started = True
    run('start', 'env', 'start', 'native')
    prefix = ['-e', 'native', 'exec', '--setenv', 'DEBIAN_FRONTEND=noninteractive', '--setenv', 'LC_ALL=C', '--']
    if options.step == 'dns':
        run('resolver', *prefix, '/bin/cat', '/etc/resolv.conf')
        run('dns-query', *prefix, '/usr/bin/getent', 'ahostsv4', 'deb.debian.org', timeout=45)
    elif options.step == 'update':
        run('apt-update', *prefix, '/usr/bin/apt-get', '--error-on=any',
            '-o', 'Acquire::Retries=0', '-o', 'Acquire::http::Timeout=15', 'update', timeout=options.apt_timeout)
    elif options.step in ('install', 'configure'):
        if options.step == 'install':
            run('apt-install', *prefix, '/usr/bin/apt-get', '-y', '--no-install-recommends', '--no-remove',
                '-o', 'Dpkg::Use-Pty=0', '-o', 'Acquire::Retries=0', '-o', 'Acquire::http::Timeout=15',
                'install', 'python3', 'nodejs', timeout=options.apt_timeout)
        else:
            run('dpkg-configure', *prefix, '/usr/bin/dpkg', '--configure', '-a', timeout=options.apt_timeout)
        assert not run('dpkg-audit', *prefix, '/usr/bin/dpkg', '--audit', timeout=60).strip()
        assert run('package-status', *prefix, '/usr/bin/dpkg-query', '-W', '-f=${db:Status-Status}\n',
                   'python3', 'nodejs') == b'installed\ninstalled\n'
        run('packages', *prefix, '/usr/bin/dpkg-query', '-W', '-f=${Package} ${Version} ${Architecture}\n',
            'python3', 'python3-minimal', 'nodejs')
        run('python-version', *prefix, '/usr/bin/python3', '--version')
        run('node-version', *prefix, '/usr/bin/node', '--version')
    elif options.step == 'systemd-install':
        run('systemd-install', *prefix, '/usr/bin/apt-get', '-y', '--no-install-recommends', '--no-remove',
            '-o', 'Dpkg::Use-Pty=0', '-o', 'Acquire::Retries=0', '-o', 'Acquire::http::Timeout=15',
            'install', 'systemd', 'systemd-sysv', 'dbus', timeout=options.apt_timeout)
        assert not run('systemd-dpkg-audit', *prefix, '/usr/bin/dpkg', '--audit', timeout=60).strip()
        assert run('systemd-package-status', *prefix, '/usr/bin/dpkg-query', '-W', '-f=${db:Status-Status}\n',
                   'systemd', 'systemd-sysv', 'dbus') == b'installed\ninstalled\ninstalled\n'
        run('systemd-version', *prefix, '/usr/bin/systemctl', '--version')
    elif options.step == 'systemd-probe':
        run('systemd-probe', *prefix, '/bin/sh', '-c',
            'for p in /sbin/init /usr/lib/systemd/systemd /usr/bin/systemctl /usr/bin/dbus-daemon; do '
            'if test -x \"$p\"; then echo \"present $p\"; else echo \"missing $p\"; fi; done; '
            'dpkg-query -W -f=\'${Package} ${db:Status-Status} ${Version}\\n\' systemd systemd-sysv dbus 2>&1; true')
    elif options.step == 'terminal':
        terminal_record = {'case': 'terminal', 'exit': 'failed'}
        rows.append(terminal_record)
        checks = runpy.run_path(str(Path(__file__).with_name('validate-amd64-terminal.py')))['validate'](
            options.trames.resolve(), env, work)
        terminal_record.update(exit=0, checks=checks)
    elif options.step == 'services':
        assert run('service-workload', *prefix, '/usr/bin/python3', '-c',
                   (options.fixtures / 'amd64-services.py').read_text(),
                   (options.fixtures / 'amd64-service-node.js').read_text(), timeout=240) == b'services-amd64 ok\n'
    else:
        if options.step in ('workloads', 'python'):
            assert run('python-workload', *prefix, '/usr/bin/python3', '-c',
                       (options.fixtures / 'amd64-python.py').read_text(), timeout=90) == b'python-amd64 ok\n'
        if options.step in ('workloads', 'node'):
            assert run('node-workload', *prefix, '/usr/bin/node', '-e',
                       (options.fixtures / 'amd64-node.js').read_text(), timeout=90) == b'node-amd64 ok\n'
finally:
    try:
        if started:
            run('stop', 'env', 'stop', 'native')
            assert json.loads(run('stopped', 'env', 'inspect', 'native'))['running'] is False
    finally:
        (work / 'results.json').write_text(json.dumps(rows, indent=2) + '\n')
