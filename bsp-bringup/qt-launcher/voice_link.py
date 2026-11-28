"""通过现有 SSH 命令通道连接两端的私有语音套接字。"""
import asyncio
import os
from pathlib import Path
import struct
import sys

HEADER = struct.Struct("!cII")
BOARD = "/home/boardterm/.rk-voice.sock"


async def bridge(reader, writer, host_path=None):
    peers = {}
    serial = 0
    send_lock = asyncio.Lock()

    async def send(action, key, data=b""):
        async with send_lock:
            writer.write(HEADER.pack(action, key, len(data)) + data)
            await writer.drain()

    async def copy(key, src, dest):
        try:
            while data := await src.read(32768):
                await send(b"D", key, data)
        except (ConnectionError, OSError):
            pass
        finally:
            peers.pop(key, None)
            dest.close()
            await send(b"C", key)

    async def accept(src, dest):
        nonlocal serial
        serial += 1
        key = serial
        peers[key] = dest
        await send(b"O", key)
        await copy(key, src, dest)

    listener = None
    if host_path is None:
        os.umask(0o077)
        Path(BOARD).unlink(missing_ok=True)
        listener = await asyncio.start_unix_server(accept, BOARD)
    try:
        while True:
            action, key, size = HEADER.unpack(await reader.readexactly(HEADER.size))
            if size > 32768:
                raise ValueError("invalid voice frame")
            data = await reader.readexactly(size)
            if action == b"O" and host_path:
                try:
                    src, dest = await asyncio.open_unix_connection(host_path)
                except OSError:
                    await send(b"C", key)
                    continue
                peers[key] = dest
                asyncio.create_task(copy(key, src, dest))
            elif key in peers:
                dest = peers[key]
                if action == b"D":
                    try:
                        dest.write(data)
                        await dest.drain()
                    except ConnectionError:
                        dest.close()
                elif action == b"C":
                    dest.close()
    finally:
        for dest in peers.values():
            dest.close()
        if listener:
            listener.close()
            Path(BOARD).unlink(missing_ok=True)


async def main():
    if len(sys.argv) > 1:
        proc = await asyncio.create_subprocess_exec("ssh", "-T", "-oBatchMode=yes", "-oConnectTimeout=3",
            "-oServerAliveInterval=4", "-oServerAliveCountMax=2", "rk3568", "python3", "/opt/qt-launcher/voice_link.py",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        await bridge(proc.stdout, proc.stdin, sys.argv[1])
    else:
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader()
        await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer)
        transport, protocol = await loop.connect_write_pipe(asyncio.streams.FlowControlMixin, sys.stdout.buffer)
        writer = asyncio.StreamWriter(transport, protocol, None, loop)
        await bridge(reader, writer)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
