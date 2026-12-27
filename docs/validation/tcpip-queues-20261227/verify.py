#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check private Wire queues in pairs of real Trames Linux processes."""

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import platform
import select
import subprocess
import tempfile
import time


# Pinned QueueMap, seed 0, TCP from 35000..35007 to one listener on 34000.
# The regular Ethernet stream remains open for ARP/NDP.
QUEUES = {1: (1, 1), 2: (2, 2), 4: (3, 4), 6: (4, 5)}
BYTES = 8 * 128 * 32779


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stop(p):
    if p.poll() is None:
        p.kill()
    p.wait()
    p.stdin.close()
    p.stdout.close()


def expect(p, line):
    deadline = time.monotonic() + 45
    data = bytearray()
    while True:
        if not select.select([p.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
            raise TimeoutError((p.pid, line, data[-500:]))
        part = os.read(p.stdout.fileno(), 4096)
        if not part:
            raise RuntimeError((p.pid, line, data[-500:]))
        data.extend(part)
        if line.encode() in data.splitlines():
            return


def connections(directory):
    paths = [str(directory / f"p{i}") for i in (2, 3)]
    counts = [0, 0]
    with open("/proc/net/unix", encoding="utf-8", errors="replace") as unix:
        for line in unix:
            cols = line.split(maxsplit=7)
            if len(cols) == 8 and cols[5] == "03" and cols[7].strip() in paths:
                counts[paths.index(cols[7].strip())] += 1
    return counts


def trial(app, binary, ip, vcpus, client, server):
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="tq-") as tmp, ExitStack() as stack:
        base = Path(tmp)
        link = base / "net"
        link.mkdir()

        def launch(role, cores):
            home = base / role
            home.mkdir()
            args = [
                "taskset", "-c", ",".join(map(str, cores)), app, "run", "--cpus", str(vcpus),
                "--network", "outbound", "--network-link", link, "--network-nat", "false",
                "--network-id", "3" if role == "server" else "2", "--network-name", role,
                "--", binary, role, str(ip),
            ]
            proc = subprocess.Popen(
                args, cwd=base, env=dict(os.environ, TRAMES_HOME=str(home)),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
            )
            stack.callback(stop, proc)
            return proc

        srv = launch("server", server)
        expect(srv, "listening")
        cli = launch("client", client)
        for p in (cli, srv):
            expect(p, "halfway")
        widths = [int((link / f"mq-{i}").read_text().split()[-1]) for i in (2, 3)]
        counts = connections(link)
        expected = QUEUES[min(len(client), len(server))][int(ip == 6)]
        if widths != [len(client), len(server)] or counts != [1 + expected] * 2:
            raise ValueError((ip, widths, counts, expected))
        for p in (cli, srv):
            p.stdin.write(b"g\n")
        for role, p in (("client", cli), ("server", srv)):
            log, _ = p.communicate(timeout=45)
            marker = f"{role} IPv{ip} verified {BYTES}".encode()
            if p.returncode or marker not in log.splitlines():
                raise RuntimeError((role, p.returncode, log[-500:]))
        return dict(ip=ip, vcpus_each=vcpus, advertised=widths, connected=counts,
                    data_queues=expected, bytes_each_way=BYTES)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runner", type=Path)
    args = parser.parse_args()
    app = args.runner.resolve(strict=True)
    cpus = sorted(os.sched_getaffinity(0))[:6]
    if len(cpus) < 6:
        parser.error("this six-CPU comparison needs six allowed logical CPUs")
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="wire-fixture-") as tmp:
        binary = Path(tmp) / "exchange"
        source = Path(__file__).resolve().with_name("exchange.c")
        subprocess.run(
            ["cc", "-std=gnu11", "-pthread", "-static", "-O2", "-Wall", "-Wextra", "-Werror",
             source, "-o", binary], check=True,
        )
        subprocess.run(
            [app, "doctor", "--json", "--require-kvm"], check=True,
            env=dict(os.environ, TRAMES_HOME=tmp), stdout=subprocess.DEVNULL,
        )
        result = dict(host=platform.machine(), kernel=platform.release(),
                      runner_sha256=digest(app), fixture_sha256=digest(binary), trials=[])
        for vcpus, client, server in (
            (2, cpus, cpus),
            (1, cpus[:1], cpus[1:]),
            (2, cpus[:4], cpus[4:]),
            (4, cpus[:4], cpus),
            (1, cpus, cpus),
        ):
            for ip in (4, 6):
                result["trials"].append(trial(app, binary, ip, vcpus, client, server))
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
