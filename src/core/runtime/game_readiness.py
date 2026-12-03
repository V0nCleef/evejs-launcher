"""Bounded, read-only MachoNet startup probe.

EveJS sends a VersionExchangeServer message before asking for login. A
successful TCP connect alone can occur before the server can send that reply.
"""
from __future__ import annotations

import math
import re
import socket
import struct
import time


_GREETING_PREFIX = b"\x7e\0\0\0\0\x14\x07"
_INTEGERS = {3: "<q", 4: "<i", 5: "<h", 6: "<b"}
_PROJECT = re.compile(rb"V([0-9]+\.[0-9]+)@ccp\Z")
_MAX_GREETING = 128


def _greeting_valid(payload: bytes) -> bool:
    """Read only the seven scalar fields of the initial EveJS version tuple."""
    if not payload.startswith(_GREETING_PREFIX):
        return False
    offset = len(_GREETING_PREFIX)

    def number() -> int | float:
        nonlocal offset
        opcode = payload[offset]
        offset += 1
        if opcode in (8, 9):
            return opcode - 8
        fmt = "<d" if opcode == 10 else _INTEGERS[opcode]
        value = struct.unpack_from(fmt, payload, offset)[0]
        offset += struct.calcsize(fmt)
        return value

    try:
        birthday, protocol, users, version, build = (number() for _ in range(5))
        opcode, length = payload[offset : offset + 2]
        offset += 2
        project = payload[offset : offset + length]
        project_version = _PROJECT.fullmatch(project) if opcode in (0x10, 0x13, 0x2e) else None
        return (
            type(birthday) is int and birthday == 170472
            and type(protocol) is int and protocol == 496
            and type(users) is int and users >= 0
            and math.isfinite(version) and version > 0
            and type(build) is int and build > 0
            and project_version is not None and float(project_version[1]) == version
            and payload[offset + length :] == b"\x01"
        )
    except (IndexError, KeyError, ValueError, struct.error):
        return False


def probe_game_greeting(host: str, port: int, *, timeout: float = 1.0) -> bool:
    """Read one unsolicited greeting, without sending client data or credentials."""
    deadline = time.monotonic() + timeout

    def read_exact(connection: socket.socket, count: int) -> bytes:
        data = bytearray()
        while len(data) < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            connection.settimeout(remaining)
            chunk = connection.recv(count - len(data))
            if not chunk:
                raise EOFError
            data.extend(chunk)
        return bytes(data)

    try:
        with socket.create_connection((host, port), timeout=timeout) as connection:
            size = struct.unpack("<I", read_exact(connection, 4))[0]
            return 0 < size <= _MAX_GREETING and _greeting_valid(read_exact(connection, size))
    except (OSError, EOFError, ValueError):
        return False
