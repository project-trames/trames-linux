#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise a normal CLI terminal through a real host PTY (called by apps driver)."""
import fcntl
import json
import os
import pty
import re
import select
import signal
import struct
import subprocess
import termios
import time


def validate(binary, env, work):
    transcript = bytearray()
    checks = []
    master = slave = process = None
    saved = None

    def send(data):
        os.write(master, data)

    def receive(pattern, offset=0, timeout=40):
        deadline = time.monotonic() + timeout
        while True:
            match = re.search(pattern, bytes(transcript[offset:]))
            if match:
                return match
            assert time.monotonic() < deadline, ('terminal timeout', pattern, bytes(transcript[-4096:]))
            assert process.poll() is None, ('CLI exited early', process.returncode)
            if select.select([master], [], [], min(0.2, max(0, deadline-time.monotonic())))[0]:
                transcript.extend(os.read(master, 8192))

    def command(source, pattern, timeout=40):
        offset = len(transcript)
        send(source.encode() + b'\n')
        return receive(pattern, offset, timeout)

    def attach(arguments):
        nonlocal master, slave, process, saved
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 31, 99, 0, 0))
        saved = termios.tcgetattr(slave)
        offset = len(transcript)
        process = subprocess.Popen([str(binary), '-e', 'native', *arguments], env=env,
                                   stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        sid = int(receive(rb'Attached terminal (\d+)\.', offset).group(1))
        return sid

    def finish():
        nonlocal master, slave, process
        assert process.wait(timeout=20) == 0
        assert termios.tcgetattr(slave) == saved, 'host terminal attributes not restored'
        os.close(master)
        os.close(slave)
        master = slave = process = None

    def sessions():
        result = subprocess.run([str(binary), '-e', 'native', 'session', 'ls', '--json'],
                                env=env, capture_output=True, timeout=20, check=True)
        assert result.stderr == b''
        return json.loads(result.stdout)

    def task_stat(pid, label):
        result = subprocess.run([str(binary), '-e', 'native', 'exec', '--', '/bin/cat',
                                 f'/proc/{pid}/stat'], env=env, capture_output=True,
                                timeout=20, check=True)
        assert result.stderr == b''
        (work / (label + '.stat')).write_bytes(result.stdout)
        fields = result.stdout.rsplit(b') ', 1)[1].split()
        return {'state': fields[0].decode(), 'group': int(fields[2]),
                'session': int(fields[3]), 'foreground': int(fields[5])}

    def await_stat(pid, label, predicate):
        # Test-only observation of actual kernel state, bounded by a deadline.
        deadline = time.monotonic() + 15
        while True:
            state = task_stat(pid, label)
            if predicate(state):
                return state
            assert time.monotonic() < deadline, (label, state)
            time.sleep(0.05)

    try:
        sid = attach(['shell'])
        shell_pid = int(command("printf '\\nSHELL:%s\\n' \"$$\"", rb'\r\nSHELL:(\d+)\r\n').group(1))
        command("printf '\\nSIZE:'; stty size", rb'\r\nSIZE:31 99\r\n')
        checks.append('initial-window-size')
        command("trap 'printf \"\\nWINCH_RECEIVED\\n\"' WINCH; printf '\\nTRAP_READY\\n'", rb'\r\nTRAP_READY\r\n')
        # Let the interactive shell return from the trap-install command to
        # its idle read before testing an asynchronous terminal resize.
        time.sleep(0.2)
        offset = len(transcript)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 43, 117, 0, 0))
        os.kill(process.pid, signal.SIGWINCH)
        try:
            receive(rb'\r\nWINCH_RECEIVED\r\n', offset, timeout=15)
        except AssertionError:
            command("printf '\\nDIAGNOSTIC\\n'; stty size; cat /proc/$$/stat /proc/$$/status; trap -p WINCH; kill -WINCH $$; printf '\\nDIAGNOSTIC_DONE\\n'", rb'\r\nDIAGNOSTIC_DONE\r\n')
            raise
        command("printf '\\nSIZE:'; stty size", rb'\r\nSIZE:43 117\r\n')
        checks.append('resize-and-guest-sigwinch')
        offset = len(transcript)
        send(b"sh -c 'printf \"\\nCHILD:%s\\n\" \"$$\"; exec sleep 600'\n")
        child = int(receive(rb'\r\nCHILD:(\d+)\r\n', offset).group(1))
        # The shell printed its PID before exec; observe the intended program
        # before sending a terminal-generated interrupt.
        result = subprocess.run([str(binary), '-e', 'native', 'exec', '--', '/bin/cat',
                                 f'/proc/{child}/comm'], env=env, capture_output=True,
                                timeout=20, check=True)
        (work / 'terminal-child-comm.stdout').write_bytes(result.stdout)
        assert result.stdout == b'sleep\n' and result.stderr == b'', result
        status = subprocess.run([str(binary), '-e', 'native', 'exec', '--', '/bin/cat',
                                 f'/proc/{child}/status'], env=env, capture_output=True,
                                timeout=20, check=True)
        (work / 'terminal-child-before-int.stdout').write_bytes(status.stdout)
        ignored = int(re.search(rb'SigIgn:\s*([0-9a-f]+)', status.stdout).group(1), 16)
        assert ignored & 6 == 0, 'foreground child inherited ignored SIGINT/SIGQUIT'
        checks.append('foreground-child-signal-dispositions')
        send(b'\x03')
        try:
            command("result=$?; printf '\\nINTERRUPTED:%s\\n' \"$result\"", rb'\r\nINTERRUPTED:130\r\n', timeout=10)
        except AssertionError:
            diagnostic = subprocess.run([str(binary), '-e', 'native', 'exec', '--', '/bin/cat',
                                         f'/proc/{child}/stat', f'/proc/{child}/status',
                                         f'/proc/{shell_pid}/stat', f'/proc/{shell_pid}/status'], env=env,
                                        capture_output=True, timeout=20)
            (work / 'terminal-child-after-int.stdout').write_bytes(diagnostic.stdout)
            (work / 'terminal-child-after-int.stderr').write_bytes(diagnostic.stderr)
            raise
        command(f"if kill -0 {child} 2>/dev/null; then printf '\\nCHILD_ALIVE\\n'; else printf '\\nCHILD_REAPED\\n'; fi", rb'\r\nCHILD_REAPED\r\n')
        checks.append('ctrl-c-foreground-child-reaped-shell-alive')
        offset = len(transcript)
        send(b"sh -c 'printf \"\nJOB:%s\n\" \"$$\"; exec sleep 600'\n")
        job = int(receive(rb'\r\nJOB:(\d+)\r\n', offset).group(1))
        await_stat(job, 'job-before-stop', lambda state: state['group'] == state['foreground'])
        send(b'\x1a')
        command("result=$?; printf '\\nSTOPPED:%s\\n' \"$result\"", rb'\r\nSTOPPED:148\r\n')
        stopped = await_stat(job, 'job-stopped', lambda state: state['state'] == 'T')
        assert stopped['foreground'] == shell_pid and stopped['group'] != shell_pid
        command(f"printf '\\nSTOP_JOB:'; jobs -sp", fr'\r\nSTOP_JOB:{job}\r\n'.encode())
        checks.append('ctrl-z-stops-foreground-and-returns-terminal')
        command("bg %+; printf '\\nBG:%s\\n' \"$?\"", rb'\r\nBG:0\r\n')
        resumed = await_stat(job, 'job-background', lambda state: state['state'] in ('R', 'S'))
        assert resumed['foreground'] == shell_pid
        checks.append('bg-resumes-with-shell-foreground')
        send(b'fg %+\n')
        await_stat(job, 'job-foreground', lambda state: state['state'] in ('R', 'S') and state['foreground'] == state['group'])
        send(b'\x03')
        command("result=$?; printf '\\nFG_EXIT:%s\\n' \"$result\"", rb'\r\nFG_EXIT:130\r\n')
        command(f"if kill -0 {job} 2>/dev/null; then printf '\\nJOB_ALIVE\\n'; else printf '\\nJOB_REAPED\\n'; fi", rb'\r\nJOB_REAPED\r\n')
        checks.append('fg-restores-terminal-and-interrupt-reaps-job')
        reader = int(command("cat & reader=$!; printf '\\nREADER:%s\\n' \"$reader\"", rb'\r\nREADER:(\d+)\r\n').group(1))
        stopped = await_stat(reader, 'background-reader-stopped', lambda state: state['state'] == 'T')
        assert stopped['foreground'] == shell_pid and stopped['group'] != shell_pid
        command(f"printf '\\nREAD_STOP:'; jobs -sp", fr'\r\nREAD_STOP:{reader}\r\n'.encode())
        command("wait \"$reader\"; result=$?; printf '\\nREAD_SIGNAL:%s\\n' \"$result\"", rb'\r\nREAD_SIGNAL:149\r\n')
        checks.append('background-terminal-read-stops-with-sigttin')
        send(b'fg %+\n')
        await_stat(reader, 'reader-foreground', lambda state: state['state'] in ('R', 'S') and state['foreground'] == state['group'])
        offset = len(transcript)
        send(b'job-control-input\n')
        receive(rb'job-control-input\r\n.*job-control-input\r\n', offset)
        send(b'\x04')
        command("result=$?; printf '\\nREADER_EXIT:%s\\n' \"$result\"", rb'\r\nREADER_EXIT:0\r\n')
        command(f"if kill -0 {reader} 2>/dev/null; then printf '\\nREADER_ALIVE\\n'; else printf '\\nREADER_REAPED\\n'; fi", rb'\r\nREADER_REAPED\r\n')
        checks.append('fg-resumes-terminal-reader-and-eof-reaps-it')
        command("export TRAMES_PTY_MARK=retained; printf '\\nBEFORE_DETACH\\n'", rb'\r\nBEFORE_DETACH\r\n')
        send(b'\x1d')
        finish()
        assert any(row['id'] == sid and not row['attached'] for row in sessions())
        checks.append('detach-restores-host-terminal')
        assert attach(['session', 'attach', str(sid)]) == sid
        command("printf '\\nREATTACHED:%s\\n' \"$TRAMES_PTY_MARK\"", rb'\r\nREATTACHED:retained\r\n')
        checks.append('reattach-preserves-shell')
        send(b'exit\n')
        finish()
        rows = sessions()
        (work / 'terminal-sessions.json').write_text(json.dumps(rows, indent=2) + '\n')
        assert not any(row['id'] == sid and row['state'] == 'running' for row in rows), rows
        checks.append('shell-exit-restores-host-terminal')
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        if slave is not None:
            termios.tcsetattr(slave, termios.TCSANOW, saved)
            os.close(slave)
        if master is not None:
            os.close(master)
        (work / 'terminal-transcript.log').write_bytes(transcript)
        (work / 'terminal-checks.json').write_text(json.dumps(checks, indent=2) + '\n')
    return checks
