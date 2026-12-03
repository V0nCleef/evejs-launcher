"""Request-level checks and listener ownership for Launcher-managed Native services."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import struct
import time

from ..constants import Ports
from .host import IS_LINUX
from .runtime.endpoints import Endpoint, probe_http_health
from .runtime.game_readiness import probe_game_greeting


_LOOPBACK = "127.0.0.1"


def _linux_owns_listener(pid: int, port: int) -> bool:
    inodes: set[str] = set()
    for table_name, loopback, any_address in (
        ("tcp", "0100007F", "00000000"),
        ("tcp6", "0000000000000000FFFF00000100007F", "0" * 32),
    ):
        specific, wildcard = set(), set()
        try:
            with Path(f"/proc/{pid}/net/{table_name}").open("r", encoding="ascii") as table:
                next(table, None)
                for row in table:
                    fields = row.split()
                    if len(fields) < 10 or fields[3] != "0A":
                        continue
                    address, raw_port = fields[1].split(":")
                    if int(raw_port, 16) != port:
                        continue
                    if address == loopback:
                        specific.add(fields[9])
                    elif address == any_address:
                        wildcard.add(fields[9])
        except FileNotFoundError:
            continue
        inodes = specific or wildcard
        if inodes:
            break
    if len(inodes) != 1:
        return False
    socket_link = f"socket:[{inodes.pop()}]"
    with os.scandir(f"/proc/{pid}/fd") as descriptors:
        for descriptor in descriptors:
            try:
                if os.readlink(descriptor.path) == socket_link:
                    return True
            except FileNotFoundError:
                continue
    return False


def _windows_tcp_table(family: int, row_type: struct.Struct) -> list[tuple]:
    # GetExtendedTcpTable(AF_INET, TCP_TABLE_OWNER_PID_LISTENER) returns
    # DWORD count followed by MIB_TCPROW_OWNER_PID rows. Addresses and ports
    # are stored in network byte order within the corresponding DWORDs.
    import ctypes
    from ctypes import wintypes

    table = ctypes.windll.iphlpapi.GetExtendedTcpTable
    size = wintypes.DWORD()
    if table(None, ctypes.byref(size), False, family, 3, 0) != 122:
        return []
    buffer = ctypes.create_string_buffer(size.value)
    if table(buffer, ctypes.byref(size), False, family, 3, 0):
        return []
    rows = struct.unpack_from("<I", buffer)[0]
    end = 4 + rows * row_type.size
    if end > size.value:
        return []
    return list(row_type.iter_unpack(memoryview(buffer).cast("B")[4:end]))


def _windows_owns_listener(pids: set[int], port: int) -> bool:
    specific: set[int] = set()
    wildcard: set[int] = set()
    for _state, local, local_port, _remote, _remote_port, owner in _windows_tcp_table(
        socket.AF_INET, struct.Struct("<IIIIII"),
    ):
        if socket.ntohs(local_port & 0xffff) == port:
            if local == 0x0100007f:
                specific.add(owner)
            elif local == 0:
                wildcard.add(owner)
    owners = specific or wildcard
    if owners:
        return len(owners) == 1 and owners <= pids
    # Node can also accept IPv4 connections using a dual-stack IPv6 socket.
    for local, _scope, local_port, _remote, _remote_scope, _remote_port, _state, owner in _windows_tcp_table(
        socket.AF_INET6, struct.Struct("<16sII16sIIII"),
    ):
        if socket.ntohs(local_port & 0xffff) != port:
            continue
        if local == socket.inet_pton(socket.AF_INET6, "::ffff:127.0.0.1"):
            specific.add(owner)
        elif local == bytes(16):
            wildcard.add(owner)
    owners = specific or wildcard
    return len(owners) == 1 and owners <= pids


def owns_listener(pid: int, port: int, *, allow_descendants: bool = False) -> bool:
    """Fail closed when this process cannot be tied to the loopback listener."""
    try:
        if IS_LINUX:
            return _linux_owns_listener(pid, port)
        if os.name == "nt":
            if allow_descendants:
                # Market may run under Cargo until its release binary exists.
                from .platform_win import _process_tree_pids
                return _windows_owns_listener(_process_tree_pids(pid), port)
            return _windows_owns_listener({pid}, port)
    except (OSError, ValueError, struct.error):
        pass
    return False


def game_ready(port: int, *, pid: int | None = None) -> bool:
    return (
        (pid is None or owns_listener(pid, port))
        and probe_game_greeting(_LOOPBACK, port)
        and (pid is None or owns_listener(pid, port))
    )


def _market_rpc_healthy(port: int) -> bool:
    timeout = 1.0
    deadline = time.monotonic() + timeout
    try:
        with socket.create_connection((_LOOPBACK, port), timeout=timeout) as connection:
            connection.sendall(b'{"id":"launcher-readiness","method":"Health"}\n')
            data = bytearray()
            while len(data) < 4096:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                connection.settimeout(remaining)
                chunk = connection.recv(4096 - len(data))
                if not chunk:
                    return False
                data.extend(chunk)
                line, newline, _ = data.partition(b"\n")
                if newline:
                    reply = json.loads(line)
                    return (
                        reply.get("id") == "launcher-readiness"
                        and reply.get("ok") is True
                        and reply["result"].get("status") == "ok"
                    )
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        pass
    return False


def market_ready(*, pid: int | None = None) -> bool:
    http, rpc = int(Ports.MARKET_HTTP), int(Ports.MARKET_RPC)

    def owned() -> bool:
        return pid is None or (
            owns_listener(pid, http, allow_descendants=True)
            and owns_listener(pid, rpc, allow_descendants=True)
        )

    return (
        owned()
        and probe_http_health(Endpoint("market", _LOOPBACK, http, http, "tcp"))
        and _market_rpc_healthy(rpc)
        and owned()
    )
