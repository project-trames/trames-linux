# SPDX-License-Identifier: GPL-3.0-or-later
"""Original distro Python: threads, fork, mmap, SQLite and asyncio sockets."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import mmap
import multiprocessing
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import tempfile


def child(connection):
    connection.send((platform.machine(), os.getpid()))
    connection.close()


async def sockets():
    async def echo(reader, writer):
        data = await reader.readexactly(4)
        writer.write(data.upper())
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(echo, '127.0.0.1', 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection('127.0.0.1', port)
        writer.write(b'echo')
        await writer.drain()
        assert await reader.readexactly(4) == b'ECHO'
        writer.close()
        await writer.wait_closed()


if __name__ == '__main__':
    assert platform.machine() == 'x86_64'
    assert subprocess.check_output(['/bin/sh', '-ec', 'printf python-child']) == b'python-child'
    with ThreadPoolExecutor(max_workers=4) as pool:
        actual = list(pool.map(lambda n: hashlib.sha256(bytes([n]) * 4096).hexdigest(), range(8)))
    assert actual == [hashlib.sha256(bytes([n]) * 4096).hexdigest() for n in range(8)]
    context = multiprocessing.get_context('fork')
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=child, args=(sender,))
    process.start()
    sender.close()
    assert receiver.poll(10), 'forked process must wake the pipe reader'
    architecture, pid = receiver.recv()
    receiver.close()
    process.join(10)
    assert architecture == 'x86_64' and pid != os.getpid() and process.exitcode == 0
    with tempfile.TemporaryDirectory(prefix='native-python-') as directory:
        path = Path(directory) / 'mapped'
        with path.open('w+b') as file:
            file.truncate(4096)
            with mmap.mmap(file.fileno(), 4096) as region:
                region[2048:2054] = b'native'
                region.flush()
        assert path.read_bytes()[2048:2054] == b'native'
        with sqlite3.connect(str(Path(directory) / 'test.db')) as database:
            database.execute('create table records (id integer primary key, value text)')
            database.executemany('insert into records(value) values (?)', [('one',), ('two',)])
            database.commit()
            assert database.execute('select value from records order by id').fetchall() == [('one',), ('two',)]
    asyncio.run(asyncio.wait_for(sockets(), 10))
    print('python-amd64 ok', flush=True)
