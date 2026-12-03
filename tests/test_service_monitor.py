"""Tests for the background semantic service monitor."""
from __future__ import annotations

import threading

from PyQt6.QtCore import QThread
from PyQt6.QtWidgets import QApplication

from src.constants import Ports
from src.workers import server_worker
from src.workers.server_worker import ServiceMonitor


def test_monitor_emits_an_initial_offline_probe(
    qapp: QApplication,
    monkeypatch,
) -> None:
    monkeypatch.setattr(server_worker, "native_game_ready", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(server_worker, "native_market_ready", lambda **_kwargs: False)
    observed = []
    monitor = ServiceMonitor(interval_ms=10_000)
    monitor.probe_changed.connect(observed.append)

    monitor.start()
    try:
        qapp.processEvents()
        assert len(observed) == 1
        assert observed[0].game_reachable is False
        assert observed[0].market_reachable is False
        assert monitor._timer is not None
        assert monitor._timer.thread() is QThread.currentThread()
    finally:
        monitor.stop()


def test_monitor_change_detects_later_endpoint_observations(
    qapp: QApplication,
    monkeypatch,
) -> None:
    endpoints = {
        int(Ports.GAME_TCP): False,
        int(Ports.MARKET_RPC): False,
    }
    monkeypatch.setattr(server_worker, "native_game_ready", lambda port, **_kwargs: endpoints[port])
    monkeypatch.setattr(server_worker, "native_market_ready", lambda **_kwargs: endpoints[int(Ports.MARKET_RPC)])
    observed = []
    monitor = ServiceMonitor(interval_ms=10_000)
    monitor.probe_changed.connect(observed.append)

    monitor.start()
    try:
        qapp.processEvents()
        monitor.probe_now()
        assert len(observed) == 1

        endpoints[int(Ports.GAME_TCP)] = True
        monitor.probe_now()
        assert len(observed) == 2
        assert observed[-1].game_reachable is True
        assert observed[-1].market_reachable is False
    finally:
        monitor.stop()


def test_monitor_observes_stable_reachability_without_reemitting_change(
    qapp: QApplication,
    monkeypatch,
) -> None:
    monkeypatch.setattr(server_worker, "native_game_ready", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(server_worker, "native_market_ready", lambda **_kwargs: True)
    observations = []
    changes = []
    monitor = ServiceMonitor(interval_ms=10_000)
    monitor.probe_observed.connect(observations.append)
    monitor.probe_changed.connect(changes.append)

    monitor.start()
    try:
        qapp.processEvents()
        monitor.probe_now()

        assert len(observations) == 2
        assert all(probe.game_reachable for probe in observations)
        assert len(changes) == 1
    finally:
        monitor.stop()


def test_monitor_binds_configured_endpoints_to_owned_processes(
    qapp: QApplication,
    monkeypatch,
) -> None:
    calls = []

    monkeypatch.setattr(server_worker, "native_game_ready",
        lambda port, *, pid: calls.append(("game", port, pid)))
    monkeypatch.setattr(server_worker, "native_market_ready",
        lambda *, pid: calls.append(("market", pid)))
    monitor = ServiceMonitor(interval_ms=10_000, game_port=27555)
    monitor.set_owned_processes(795, 796)

    monitor.start()
    try:
        qapp.processEvents()
        assert calls == [("game", 27555, 795), ("market", 796)]
    finally:
        monitor.stop()


def test_monitor_shutdown_requested_before_start_exits_without_probing(
    qapp: QApplication,
    monkeypatch,
) -> None:
    """A pending shutdown must win over monitor startup in a real QThread."""
    probe_called = threading.Event()

    def record_probe(*_args, **_kwargs) -> bool:
        probe_called.set()
        return False

    monkeypatch.setattr(server_worker, "native_game_ready", record_probe)
    monkeypatch.setattr(server_worker, "native_market_ready", record_probe)
    thread = QThread()
    monitor = ServiceMonitor(interval_ms=10_000)
    monitor.moveToThread(thread)
    thread.started.connect(monitor.start)

    try:
        monitor.request_shutdown()
        thread.start()

        assert thread.wait(1_000)
        assert probe_called.is_set() is False
        assert monitor._timer is None
    finally:
        if thread.isRunning():
            thread.quit()
            assert thread.wait(2_000)
