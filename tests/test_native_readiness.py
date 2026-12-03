"""Request-level Native readiness and same-port instance protection."""
from __future__ import annotations

from contextlib import contextmanager
import os
import socket
import threading
import time

import pytest

from src.core.native_readiness import game_ready, owns_listener
from src.core.runtime.game_readiness import probe_game_greeting


# VersionExchangeServer produced by the stock 261108.1 and 261130.2 codecs
# with zero connected players. These contain neither usernames nor login data.
_LEGACY = bytes.fromhex("2b0000007e00000000140704e899020005f001080ac3f5285c8f0238400472d23300130a5632342e30314063637001")
_CURRENT = bytes.fromhex("2b0000007e00000000140704e899020005f001080a85eb51b81e05384004ccd43800130a5632342e30324063637001")


@contextmanager
def greeting_listener(*chunks, silent=False, dual_stack=False):
    family = socket.AF_INET6 if dual_stack else socket.AF_INET
    with socket.socket(family) as listener:
        if dual_stack:
            listener.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        listener.bind(("::" if dual_stack else "127.0.0.1", 0))
        listener.listen()
        listener.settimeout(1)
        release = threading.Event()

        def reply():
            try:
                connection, _ = listener.accept()
                with connection:
                    for chunk in chunks:
                        connection.sendall(chunk)
                    if silent:
                        release.wait(1)
            except OSError:
                pass

        thread = threading.Thread(target=reply, daemon=True)
        thread.start()
        try:
            yield listener.getsockname()[1]
        finally:
            release.set()
            thread.join(2)
            assert not thread.is_alive()


@pytest.mark.parametrize("frame", (_LEGACY, _CURRENT))
def test_accepts_fragmented_stock_version_exchange(frame):
    with greeting_listener(frame[:2], frame[2:8], frame[8:]) as port:
        assert game_ready(port, pid=os.getpid())


@pytest.mark.parametrize("reply", (b"", b"HTTP/1.1 200 OK", _CURRENT[:-1], _CURRENT[:-1] + b"\x09"))
def test_port_alone_and_malformed_messages_do_not_count(reply):
    with greeting_listener(reply) as port:
        assert not probe_game_greeting("127.0.0.1", port)


def test_other_pid_with_a_valid_greeting_cannot_complete_selected_start():
    with greeting_listener(_CURRENT) as port:
        assert owns_listener(os.getpid(), port)
        assert not game_ready(port, pid=2**30)
        assert game_ready(port, pid=os.getpid())


@pytest.mark.skipif(not socket.has_dualstack_ipv6(), reason="IPv6 dual-stack socket unavailable")
def test_dual_stack_listener_has_the_same_native_process_ownership():
    with greeting_listener(_CURRENT, dual_stack=True) as port:
        assert game_ready(port, pid=os.getpid())


def test_silent_listener_probe_has_a_total_time_budget():
    with greeting_listener(silent=True) as port:
        start = time.monotonic()
        assert not probe_game_greeting("127.0.0.1", port, timeout=0.05)
        assert time.monotonic() - start < 0.8
