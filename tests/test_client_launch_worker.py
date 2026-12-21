"""Regression tests for non-blocking single-client launch preparation."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QThread, QTimer, Qt
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication, QMainWindow

from src import app as app_module
from src import config
from src.app import MainWindow
from src.core.client_launch_queue import AsyncClientLaunchQueue
from src.core.host import IS_WINDOWS
from src.core.launcher import ClientLaunchContext
from src.core.overview_state import OverviewBridgeLaunch
from src.core.process_tracker import ProcessTracker
from src.core.runtime.docker_autologin import DockerAutoLoginProbe
from src.core.runtime.docker_compose import ComposeTarget
from src.workers.client_launch_worker import (
    ClientLaunchFailure,
    ClientLaunchRequest,
    ClientLaunchResult,
    ClientLaunchWorker,
)

if not IS_WINDOWS:
    from test_linux_client_launch import prepare_linux_launch
    from test_linux_installation import linux_installation


class _FakeProcess:
    pid = 4242

    @staticmethod
    def poll() -> int | None:
        return None


class _FailingStartThread(QThread):
    def start(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        del args, kwargs
        raise RuntimeError("fixture QThread start failure")


class _ImmediateFinishThread(QThread):
    def run(self) -> None:
        return


def _request(tmp_path: Path) -> ClientLaunchRequest:
    return ClientLaunchRequest(
        username="fixture-account",
        character_name="Fixture Character",
        evejs_root=str(tmp_path / "evejs"),
        client_path=str(tmp_path / "client" / "tq"),
        profiles_root=tmp_path / "profiles",
        launch_context=ClientLaunchContext.native(),
    )


def test_docker_request_captures_auto_login_probe_for_observed_server(
    tmp_path: Path,
) -> None:
    context = ClientLaunchContext(
        game_host="127.0.0.1",
        game_port=26000,
        proxy_url="http://127.0.0.1:26002",
        image_url="http://127.0.0.1:26003",
        target_identity="docker-target",
        settings_identity="docker-settings",
        monitor_generation=1,
    )
    target = ComposeTarget(tmp_path / "compose.yaml", tmp_path, "fixture")
    window = SimpleNamespace(
        _cfg={
            "evejs_root": "C:/Games/EveJS",
            "client_path": "C:/Games/EVE/tq",
            "auto_login_enabled": True,
        },
        _tracker=SimpleNamespace(is_account_running=lambda _username: False),
        _pending_client_launches=set(),
        _resolve_client_launch_context=lambda: (context, ""),
        _resolve_configured_client_path=(
            lambda _client_path, _evejs_root: Path("C:/Games/EVE/tq")
        ),
        _docker_mode=lambda: True,
        _runtime_snapshot=SimpleNamespace(game_runtime_identity="b" * 64),
        _docker_log_target_factory=lambda: lambda: target,
    )

    request = MainWindow._make_client_launch_request(
        window,
        "fixture-account",
        "Fixture Character",
        90000001,
    )

    assert request is not None
    assert request.auto_login_enabled is True
    assert request.hide_console is True
    assert request.docker_auto_login_probe == DockerAutoLoginProbe(
        target,
        "b" * 64,
    )


def test_docker_request_preserves_explicit_auto_login_off() -> None:
    context = ClientLaunchContext(
        game_host="127.0.0.1",
        game_port=26000,
        proxy_url="http://127.0.0.1:26002",
        image_url="http://127.0.0.1:26003",
        target_identity="docker-target",
        settings_identity="docker-settings",
        monitor_generation=1,
    )
    window = SimpleNamespace(
        _cfg={
            "evejs_root": "C:/Games/EveJS",
            "client_path": "C:/Games/EVE/tq",
            "auto_login_enabled": False,
        },
        _tracker=SimpleNamespace(is_account_running=lambda _username: False),
        _pending_client_launches=set(),
        _resolve_client_launch_context=lambda: (context, ""),
        _resolve_configured_client_path=(
            lambda _client_path, _evejs_root: Path("C:/Games/EVE/tq")
        ),
        _docker_mode=lambda: True,
    )

    request = MainWindow._make_client_launch_request(
        window,
        "fixture-account",
        "Fixture Character",
        90000001,
    )

    assert request is not None
    assert request.auto_login_enabled is False
    assert request.hide_console is False
    assert request.docker_auto_login_probe is None


def _wait_for_launch_teardown(
    qapp: QApplication,
    window: MainWindow,
    timeout: float = 2.0,
) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if window._client_launch_thread is None:
            qapp.processEvents()
            return
        QTest.qWait(5)
    assert window._client_launch_thread is None


def _wait_for_timer(timer_fired: list[bool], timeout: float = 0.5) -> None:
    """Process Qt events until a short timer fires, bounded below worker timeout."""
    deadline = time.monotonic() + timeout
    while not timer_fired and time.monotonic() < deadline:
        QTest.qWait(5)


def test_worker_keeps_qt_event_loop_responsive_during_blocking_launch(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    release = threading.Event()
    worker_thread_ids: list[int] = []
    timer_fired: list[bool] = []

    def blocking_operation(_request: ClientLaunchRequest) -> _FakeProcess:
        worker_thread_ids.append(threading.get_ident())
        assert release.wait(1.0)
        return _FakeProcess()

    thread = QThread()
    worker = ClientLaunchWorker(_request(tmp_path), blocking_operation)
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    worker.cleanup.connect(
        worker.deleteLater,
        Qt.ConnectionType.DirectConnection,
    )
    worker.destroyed.connect(thread.quit)
    thread_finished = QSignalSpy(thread.finished)
    completed = QSignalSpy(worker.completed)
    gui_thread_id = threading.get_ident()

    thread.start()
    QTimer.singleShot(10, lambda: timer_fired.append(True))
    _wait_for_timer(timer_fired)

    assert timer_fired == [True]
    assert len(completed) == 0
    assert worker_thread_ids and worker_thread_ids[0] != gui_thread_id

    release.set()
    assert thread_finished.wait(1_000)
    assert len(completed) == 1
    thread.deleteLater()


class _CharactersPage:
    def __init__(self) -> None:
        self.states: list[tuple[str, str, bool]] = []

    def set_account_launching(
        self,
        username: str,
        character_name: str,
        pending: bool,
    ) -> None:
        self.states.append((username, character_name, pending))


class _LaunchQueueProbe:
    def __init__(self) -> None:
        self.cancel_requested = False
        self.completions: list[bool] = []

    def cancel(self) -> None:
        self.cancel_requested = True

    def item_finished(self, succeeded: bool) -> None:
        self.completions.append(succeeded)


def _bare_launch_window(qapp: QApplication, tmp_path: Path) -> MainWindow:
    window = MainWindow.__new__(MainWindow)
    QMainWindow.__init__(window)
    cfg = deepcopy(config.DEFAULT_CONFIG)
    cfg.update(
        {
            "runtime_backend": "native",
            "evejs_root": str(tmp_path / "evejs"),
            "client_path": str(tmp_path / "client" / "tq"),
            "update_auto_check": False,
            "update_check_interval_hours": 0,
        }
    )
    window._cfg = cfg
    window._tracker = ProcessTracker()
    window._characters_page = _CharactersPage()
    window._pending_client_launches = set()
    window._client_launch_thread = None
    window._client_launch_worker = None
    window._client_launch_request = None
    window._client_launch_show_errors = False
    window._client_launch_from_queue = False
    window._client_launch_result_received = False
    window._client_launch_thread_finished = False
    window._client_launch_succeeded = False
    window._client_launch_result = None
    window._client_window_readiness_gate = None
    window._client_window_readiness_queue = None
    window._launch_queue = None
    window._close_in_progress = False
    window._resolve_configured_client_path = (
        lambda client_path, _evejs_root: Path(client_path)
    )
    window._refresh_character_views = lambda: None
    window._update_status_bar = lambda: None
    return window


def _queued_process(monkeypatch, tmp_path, probe, *, exit_code=None):
    raw = SimpleNamespace(pid=4242, poll=lambda: exit_code)
    if IS_WINDOWS:
        monkeypatch.setattr(app_module, "has_visible_window_for_pid", probe)
        return raw

    from src.core import linux_process

    # Exercise the actual Proton gate with a synthetic owned Wine child,
    # bypassing only /proc access and the 20-second startup grace period.
    class Process(linux_process.ProtonClientProcess):
        def _observe_locked(self):
            pass

        def launch_ready(self, pid):
            self._clients = {4243: "tick"} if probe(pid) else {}
            return super().launch_ready(pid, grace_seconds=0)

    monkeypatch.setattr(app_module, "has_visible_window_for_pid",
                        lambda _: pytest.fail("A Proton launch must not use a Windows probe"))
    monkeypatch.setattr(linux_process, "os", SimpleNamespace(readlink=lambda _: "/fixture/wine64"))
    monkeypatch.setattr(linux_process, "start_ticks", lambda pid: "tick" if pid == 4243 else None)
    return Process(raw, "/settingsprofile=fixture", tmp_path / "exefile.exe")


def _arm_completed_queued_launch(
    window: MainWindow,
    tmp_path: Path,
    process,
    queue: _LaunchQueueProbe,
) -> None:
    window._launch_queue = queue
    window._client_launch_request = _request(tmp_path)
    window._client_launch_from_queue = True
    window._client_launch_result_received = True
    window._client_launch_thread_finished = True
    window._client_launch_succeeded = True
    window._client_launch_result = ClientLaunchResult(
        window._client_launch_request,
        process,
    )


def test_main_window_launch_is_immediately_pending_rejects_duplicates_and_stays_responsive(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    release = threading.Event()
    calls: list[ClientLaunchRequest] = []
    timer_fired: list[bool] = []

    def blocking_operation(request: ClientLaunchRequest) -> _FakeProcess:
        calls.append(request)
        assert release.wait(1.0)
        return _FakeProcess()

    monkeypatch.setattr(app_module, "_perform_client_launch", blocking_operation)
    monkeypatch.setattr(app_module, "_restore_eve_window", lambda *_args: None)

    try:
        assert window._start_client_launch(
            "fixture-account",
            "Fixture Character",
            show_errors=False,
        )
        assert window._characters_page.states[-1] == (
            "fixture-account",
            "Fixture Character",
            True,
        )
        assert "fixture-account" in window._pending_client_launches
        assert not window._start_client_launch(
            "fixture-account",
            "Fixture Character",
            show_errors=False,
        )

        QTimer.singleShot(10, lambda: timer_fired.append(True))
        _wait_for_timer(timer_fired)
        assert timer_fired == [True]
        assert len(calls) == 1

        release.set()
        _wait_for_launch_teardown(qapp, window)

        assert "fixture-account" not in window._pending_client_launches
        assert window._characters_page.states[-1] == (
            "fixture-account",
            "Fixture Character",
            False,
        )
        assert window._tracker.is_account_running("fixture-account")
    finally:
        window.deleteLater()


def test_launch_all_waits_for_exact_process_window_before_releasing_queue(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    queue = _LaunchQueueProbe()
    observed_pids: list[int] = []
    first_probe = threading.Event()
    visible = False

    def window_probe(pid: int) -> bool:
        observed_pids.append(pid)
        first_probe.set()
        return visible

    process = _queued_process(monkeypatch, tmp_path, window_probe)
    monkeypatch.setattr(app_module, "_CLIENT_WINDOW_READY_POLL_MS", 5)
    _arm_completed_queued_launch(window, tmp_path, process, queue)

    try:
        window._finish_client_launch_if_complete()

        assert first_probe.wait(1.0)
        assert queue.completions == []
        assert observed_pids == [4242]
        assert window._client_window_readiness_gate is not None

        visible = True
        deadline = time.monotonic() + 0.2
        while not queue.completions and time.monotonic() < deadline:
            QTest.qWait(5)

        assert queue.completions == [True]
        assert set(observed_pids) == {4242}
        assert window._client_window_readiness_gate is None
    finally:
        window.deleteLater()


def test_real_launch_queue_does_not_start_item_two_before_item_one_window(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    started: list[str] = []
    visible = False

    def start_item(item: str) -> bool:
        started.append(item)
        return item == "first"

    queue = AsyncClientLaunchQueue(
        ["first", "second"],
        start_item,
        stagger_ms=0,
        parent=window,
    )
    process = _queued_process(monkeypatch, tmp_path, lambda _pid: visible)
    monkeypatch.setattr(app_module, "_CLIENT_WINDOW_READY_POLL_MS", 5)
    window._launch_queue = queue
    queue.start()
    _arm_completed_queued_launch(window, tmp_path, process, queue)

    try:
        window._finish_client_launch_if_complete()
        QTest.qWait(20)
        assert started == ["first"]

        visible = True
        deadline = time.monotonic() + 0.2
        while len(started) < 2 and time.monotonic() < deadline:
            QTest.qWait(5)

        assert started == ["first", "second"]
    finally:
        queue.cancel()
        queue.item_finished(False)
        window.deleteLater()


def test_successful_launch_restores_only_its_exact_process_window(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    captured: dict[str, object] = {}

    def thread_factory(*, target, args, daemon):
        captured.update(target=target, args=args, daemon=daemon)
        return SimpleNamespace(start=lambda: captured.update(started=True))

    monkeypatch.setattr(app_module.threading, "Thread", thread_factory)
    result = ClientLaunchResult(_request(tmp_path), _FakeProcess())

    try:
        window._finalize_client_launch(result)

        client, = window._tracker.running
        assert client.process is result.process
        assert client.watch_first_window is IS_WINDOWS
        args = (result.process,)
        if IS_WINDOWS:
            args = (result.process, 60, client, window._client_window_detected)
        assert captured == {
            "target": app_module._restore_eve_window,
            "args": args,
            "daemon": True,
            "started": True,
        }
    finally:
        window.deleteLater()


def test_window_restorer_stops_before_reusing_an_exited_pid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = SimpleNamespace(pid=4242, poll=lambda: 0)
    monkeypatch.setattr(
        "src.core.platform.find_and_focus_eve_window_for_pid",
        lambda _pid: pytest.fail("an exited process window must not be inspected"),
    )

    app_module._restore_eve_window(process, timeout=1)


def test_launch_all_stops_remaining_queue_when_process_exits_before_window(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    queue = _LaunchQueueProbe()
    window._launch_queue_failure_messages = []
    process = _queued_process(
        monkeypatch, tmp_path,
        lambda _pid: pytest.fail("dead process must be detected before window probing"),
        exit_code=17,
    )
    _arm_completed_queued_launch(window, tmp_path, process, queue)

    try:
        window._finish_client_launch_if_complete()

        assert queue.cancel_requested is True
        assert queue.completions == [False]
        assert window._client_window_readiness_gate is None
        assert window._launch_queue_failure_messages == [
            "EVE client process 4242 exited with code 17 before opening a usable window."
        ]
    finally:
        window.deleteLater()


def test_launch_all_timeout_stops_future_launches_but_counts_live_process(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    queue = _LaunchQueueProbe()
    window._launch_queue_failure_messages = []
    process = _queued_process(monkeypatch, tmp_path, lambda _pid: False)
    monkeypatch.setattr(app_module, "_CLIENT_WINDOW_READY_TIMEOUT_MS", 20)
    monkeypatch.setattr(app_module, "_CLIENT_WINDOW_READY_POLL_MS", 5)
    _arm_completed_queued_launch(window, tmp_path, process, queue)

    try:
        window._finish_client_launch_if_complete()
        deadline = time.monotonic() + 0.2
        while not queue.completions and time.monotonic() < deadline:
            QTest.qWait(5)

        assert queue.cancel_requested is True
        assert queue.completions == [True]
        assert window._client_window_readiness_gate is None
        assert window._launch_queue_failure_messages == [
            "EVE client process 4242 did not open a usable window within 1 seconds."
        ]
    finally:
        window.deleteLater()


def test_cancelling_launch_all_releases_window_gate_without_killing_process(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    queue = _LaunchQueueProbe()
    process = _queued_process(monkeypatch, tmp_path, lambda _pid: False)
    _arm_completed_queued_launch(window, tmp_path, process, queue)

    try:
        window._finish_client_launch_if_complete()
        assert window._client_window_readiness_gate is not None

        window._cancel_launch_queue()
        QTest.qWait(10)

        assert queue.cancel_requested is True
        assert queue.completions == [True]
        assert window._client_window_readiness_gate is None
    finally:
        window.deleteLater()


def test_failed_async_launch_clears_pending_and_allows_retry(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    attempts = 0

    def fail_then_succeed(_request: ClientLaunchRequest) -> _FakeProcess:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("fixture spawn failure")
        return _FakeProcess()

    monkeypatch.setattr(app_module, "_perform_client_launch", fail_then_succeed)
    monkeypatch.setattr(app_module, "_restore_eve_window", lambda *_args: None)

    try:
        assert window._start_client_launch(
            "fixture-account",
            "Fixture Character",
        )
        _wait_for_launch_teardown(qapp, window)
        assert "fixture-account" not in window._pending_client_launches
        assert not window._tracker.is_account_running("fixture-account")

        assert window._start_client_launch(
            "fixture-account",
            "Fixture Character",
        )
        _wait_for_launch_teardown(qapp, window)
        assert attempts == 2
        assert window._tracker.is_account_running("fixture-account")
    finally:
        window.deleteLater()


def test_thread_start_failure_releases_launch_ownership_without_pending_state(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    monkeypatch.setattr(app_module, "QThread", _FailingStartThread)

    try:
        assert not window._start_client_launch(
            "fixture-account",
            "Fixture Character",
            show_errors=False,
        )
        assert window._client_launch_thread is None
        assert window._client_launch_worker is None
        assert window._client_launch_request is None
        assert window._pending_client_launches == set()
        assert window._characters_page.states == []
    finally:
        window.deleteLater()
        qapp.processEvents()


def test_thread_finished_without_result_clears_only_its_pending_request(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    request = _request(tmp_path)
    thread = _ImmediateFinishThread(window)
    thread.finished.connect(
        window._on_client_launch_thread_finished,
        Qt.ConnectionType.QueuedConnection,
    )
    window._client_launch_thread = thread
    window._client_launch_worker = object()
    window._client_launch_request = request
    window._client_launch_thread_finished = False
    window._client_launch_result_received = False
    window._pending_client_launches.add("unrelated-account")
    window._set_client_launch_pending(request, True)
    window._announce_shipboard = lambda *_args, **_kwargs: None

    try:
        thread.start()
        _wait_for_launch_teardown(qapp, window)

        assert window._client_launch_request is None
        assert window._pending_client_launches == {"unrelated-account"}
        assert window._characters_page.states[-1] == (
            "fixture-account",
            "Fixture Character",
            False,
        )
    finally:
        window.deleteLater()
        qapp.processEvents()


def test_native_character_launch_is_blocked_during_mod_lifecycle(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    messages: list[tuple[str, str]] = []
    window._lifecycle_thread = object()
    window._ensure_server_if_needed = lambda _callback: pytest.fail(
        "server readiness must not run during mod lifecycle"
    )
    monkeypatch.setattr(
        app_module.QMessageBox,
        "information",
        lambda _parent, title, message: messages.append((title, message)),
    )

    try:
        window._on_character_launch(
            "fixture-account",
            "Fixture Character",
        )

        assert messages == [
            (
                "Runtime Change In Progress",
                "Wait for the active server or mod operation to finish before "
                "launching an EVE client.",
            )
        ]
        assert window._pending_client_launches == set()
        assert not window._start_client_launch(
            "fixture-account",
            "Fixture Character",
            show_errors=False,
        )
        assert window._client_launch_thread is None
    finally:
        window.deleteLater()
        qapp.processEvents()


def test_launch_queue_completion_surfaces_first_worker_failure(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    request = _request(tmp_path)
    messages: list[tuple[str, str]] = []
    window._client_launch_request = request
    window._client_launch_from_queue = True
    window._client_launch_result_received = False
    window._client_launch_thread_finished = False
    window._launch_queue_failure_messages = []
    window._finish_client_launch_if_complete = lambda: None
    window._home_page = SimpleNamespace(
        finish_launch_progress=lambda *_args: None,
    )
    window._characters_page.finish_group_launch_progress = lambda: None
    window._announce_shipboard = lambda *_args, **_kwargs: None
    monkeypatch.setattr(
        app_module.QMessageBox,
        "information",
        lambda _parent, title, message: messages.append((title, message)),
    )

    try:
        window._on_client_launch_failed(
            ClientLaunchFailure(
                request=request,
                error_type="RuntimeError",
                message="Close every EVE client before switching installations.",
            )
        )
        assert window._launch_queue_failure_messages == [
            "Close every EVE client before switching installations."
        ]

        window._launch_queue = object()
        window._on_launch_queue_finished(2, 0, False)

        assert messages
        assert messages[-1][0] == "Launch Complete"
        assert "First failure" in messages[-1][1]
        assert "Close every EVE client" in messages[-1][1]
    finally:
        window.deleteLater()


@pytest.mark.parametrize(
    ("skipped", "cancelled", "success_notice"), [(0, False, True), (1, False, False), (0, True, False)]
)
def test_only_clean_queue_completion_uses_a_timed_notice(qapp, tmp_path, monkeypatch, skipped, cancelled, success_notice):
    window = _bare_launch_window(qapp, tmp_path)
    window._launch_queue = object()
    window._launch_queue_skipped_unavailable = skipped
    window._home_page = SimpleNamespace(finish_launch_progress=lambda *_args: None)
    window._characters_page.finish_group_launch_progress = lambda: None
    window._announce_shipboard = lambda *_args, **_kwargs: None
    clean, reports = [], []
    window._show_clean_launch_completion = clean.append
    monkeypatch.setattr(app_module.QMessageBox, "information", lambda *_args: reports.append(_args[1]))
    try:
        window._on_launch_queue_finished(2, 2, cancelled)
        assert clean == ([2] if success_notice else [])
        assert len(reports) == (0 if success_notice else 1)
    finally:
        window.deleteLater()


def test_launch_completion_timer_owns_only_its_notice(qapp, tmp_path):
    window = _bare_launch_window(qapp, tmp_path)
    recorded = []
    window._home_page = SimpleNamespace(recent_activity=SimpleNamespace(record_launch_completion=recorded.append))
    try:
        window._show_clean_launch_completion(1)
        window._show_clean_launch_completion(2)
        notices = window.findChildren(app_module.QMessageBox, "launchCompleteNotice")
        assert len(notices) == 2
        assert recorded == [1, 2]
        first_timer = notices[0].findChild(QTimer)
        assert first_timer.interval() == 5_000
        assert notices[0].windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
        assert not notices[0].isModal()
        first_timer.timeout.emit()
        assert not notices[0].isVisible()
        assert notices[1].isVisible()
    finally:
        window.deleteLater()


def test_stale_queue_completion_cannot_clear_current_launch_queue(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    window = _bare_launch_window(qapp, tmp_path)
    current_queue = object()
    stale_queue = object()
    finish_calls: list[tuple[int, int, bool]] = []
    window._launch_queue = current_queue
    window._home_page = SimpleNamespace(
        finish_launch_progress=lambda *args: finish_calls.append(args),
    )
    window._characters_page.finish_group_launch_progress = lambda: None

    try:
        window._on_launch_queue_finished(
            1,
            1,
            False,
            expected_queue=stale_queue,
        )

        assert window._launch_queue is current_queue
        assert finish_calls == []
    finally:
        window.deleteLater()


@pytest.fixture
def check_proton_launch(request, tmp_path, monkeypatch):
    """Use the prepared Linux fixture and observe the actual adapter at spawn."""
    if IS_WINDOWS:
        return None
    from src.core import client_autologin, launcher, linux_client, linux_docker_client, linux_process
    from src.core.runtime import docker_autologin

    installation = request.getfixturevalue("linux_installation")
    require_arguments = client_autologin.require_auto_login_arguments
    template, calls = prepare_linux_launch(installation, monkeypatch, tmp_path, 3724492)
    prepare_settings = linux_client.prepare_account_settings
    spawn_fixture = linux_client.subprocess.Popen
    # The shared setup normally supplies simplified login and process stubs.
    # Restore the real argument validator and Proton wrapper for these tests.
    monkeypatch.setattr(linux_client, "ProtonClientProcess", linux_process.ProtonClientProcess)

    def check(launch, *, login=False, offline=False):
        context = launch.launch_context
        docker = context.target_identity is not None
        if docker:
            Path(launch.evejs_root).mkdir()
        launch = replace(launch, client_path=template.client_path,
                         evejs_root=launch.evejs_root if docker else template.evejs_root,
                         linux_setup_root=template.evejs_root if docker else "")
        stages, intents, bypass_checks = [], [], []

        def endpoints(actual):
            assert actual == context
            stages.append("endpoints")
            if offline:
                raise RuntimeError("proxy not ready")

        def check_native(actual, port):
            assert not docker and actual.root == installation.root and port == context.game_port
            stages.append("backend")

        def check_docker(actual, setup):
            assert docker and actual == launch and setup.root == installation.root
            stages.append("backend")

        def settings(actual, username, scope):
            profile = launch.profiles_root / username / "tq"
            assert profile.samefile(installation.client) and username == launch.username
            assert scope == (context.target_identity or "")
            folder, option = prepare_settings(actual, username, scope)
            assert (folder / "prefs.ini").is_file()
            stages.append("settings")
            return folder, option

        def spawn(*args, **kwargs):
            stages.append("spawn")
            return spawn_fixture(*args, **kwargs)

        def bypass(probe, selected):
            bypass_checks.append((probe, selected))
            return SimpleNamespace(enabled=login)

        def arguments(intent, **kwargs):
            intents.append((intent, kwargs["server_password_bypass_verified"]))
            return require_arguments(intent, **kwargs)

        def supported(*_args):
            assert launch.auto_login_enabled and (not launch.character_name or launch.character_id)
            return SimpleNamespace(supported=True)

        monkeypatch.setattr(launcher, "wait_for_client_endpoints", endpoints)
        monkeypatch.setattr(linux_client, "prepare_account_settings", settings)
        monkeypatch.setattr(linux_client.subprocess, "Popen", spawn)
        monkeypatch.setattr(linux_client, "require_backend_tls", check_native)
        monkeypatch.setattr(linux_docker_client, "require_docker_runtime", check_docker)
        monkeypatch.setattr(docker_autologin, "inspect_docker_auto_login_capability", bypass)
        monkeypatch.setattr(client_autologin, "inspect_client_auto_login_capability", supported)
        monkeypatch.setattr(client_autologin, "inspect_auto_login_capability", supported)
        monkeypatch.setattr(client_autologin, "require_auto_login_arguments", arguments)
        if offline:
            with pytest.raises(RuntimeError, match="proxy not ready"):
                app_module._perform_client_launch(launch)
            assert stages == ["endpoints"] and not calls and not launch.profiles_root.exists()
            return

        process = app_module._perform_client_launch(launch)
        try:
            assert isinstance(process, linux_process.ProtonClientProcess)
            assert stages == ["endpoints", "backend", "settings", "endpoints", "backend", "spawn"]
            assert bypass_checks == ([(launch.docker_auto_login_probe, context)]
                                     if docker and launch.auto_login_enabled else [])
            intent = client_autologin.AutoLoginLaunch(launch.username, launch.character_id)
            assert intents == ([(intent, docker)] if login else [])
            (command, options), = calls
            expected = client_autologin.build_auto_login_arguments(intent) if login else ()
            assert command == [
                str(installation.proton), "run", str(installation.client / "bin64/exefile.exe"),
                process.marker.decode(), f"/server:{context.game_host}", f"/port:{context.game_port}",
                *expected, "/fixtureMod=ready",
            ]
            assert process.marker.startswith(b"/settingsprofile=EveJSLauncher_run_")
            assert options["start_new_session"] and options["env"]["HTTPS_PROXY"] == context.proxy_url
            if launch.overview_bridge:
                assert options["env"]["EVEJS_OVERVIEW_BRIDGE"] == launch.overview_bridge.command
                assert options["env"]["EVEJS_OVERVIEW_ACK_PATH"] == linux_client.wine_path(launch.overview_bridge.ack_path)
        finally:
            linux_process.retire_settings_alias(process.settings_alias)

    return check


@pytest.mark.parametrize("character_id", [None, 90000001])
def test_perform_launch_forwards_account_and_optional_character_as_auto_login_intent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    character_id: int | None,
    check_proton_launch,
) -> None:
    request = ClientLaunchRequest(
        username="fixture-account",
        character_name="Fixture Character" if character_id is not None else "",
        evejs_root=str(tmp_path / "evejs"),
        client_path=str(tmp_path / "client" / "tq"),
        profiles_root=tmp_path / "profiles",
        launch_context=ClientLaunchContext.native(),
        character_id=character_id,
        auto_login_enabled=True,
    )
    if check_proton_launch:
        return check_proton_launch(request, login=True)
    (request.profiles_root / request.username / "tq").mkdir(parents=True)
    captured: dict[str, object] = {}
    endpoint_checks: list[ClientLaunchContext] = []

    monkeypatch.setattr(app_module, "wait_for_client_endpoints", lambda _context: None)
    monkeypatch.setattr(
        app_module,
        "inspect_client_auto_login_capability",
        lambda _client: SimpleNamespace(supported=True, reason="supported"),
    )
    monkeypatch.setattr(
        app_module,
        "inspect_auto_login_capability",
        lambda *_args: SimpleNamespace(supported=True, reason="supported"),
    )
    monkeypatch.setattr(
        app_module,
        "require_client_endpoints_ready",
        endpoint_checks.append,
    )
    monkeypatch.setattr(
        app_module,
        "create_profile",
        lambda _username, _client_path, _profiles_root: (
            request.profiles_root / request.username
        ),
    )
    monkeypatch.setattr(app_module, "prefill_username", lambda _username, **_kwargs: None)
    monkeypatch.setattr(
        app_module,
        "configure_profile_game_endpoint",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        app_module,
        "launch_client",
        lambda **kwargs: captured.update(kwargs) or _FakeProcess(),
    )

    process = app_module._perform_client_launch(request)

    assert process.pid == 4242
    intent = captured["auto_login"]
    assert intent is not None
    assert intent.username == "fixture-account"
    assert intent.character_id == character_id
    assert captured["auto_login_server_password_bypass_verified"] is False
    pre_spawn_check = captured["pre_spawn_check"]
    assert callable(pre_spawn_check)
    pre_spawn_check()
    assert endpoint_checks == [request.launch_context]


@pytest.mark.parametrize(("bypass_enabled", "overview_enabled", "character_id"), [
    (True, False, None), (False, False, None),
    (True, False, 90000001), (False, False, 90000001),
    (False, True, 90000001),
])
def test_docker_launch_uses_only_verified_bypass_and_rechecks_before_spawn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bypass_enabled: bool,
    overview_enabled: bool,
    character_id: int | None,
    check_proton_launch,
) -> None:
    target = ComposeTarget(tmp_path / "compose.yaml", tmp_path, "fixture")
    context = ClientLaunchContext(
        game_host="127.0.0.1",
        game_port=26000,
        proxy_url="http://127.0.0.1:26002",
        image_url="http://127.0.0.1:26001",
        target_identity="docker-target",
        settings_identity="docker-settings",
        monitor_generation=7,
    )
    request = ClientLaunchRequest(
        username="fixture-account",
        character_name="Fixture Character" if character_id is not None else "",
        evejs_root=str(tmp_path / "evejs"),
        client_path=str(tmp_path / "client" / "tq"),
        profiles_root=tmp_path / "profiles",
        launch_context=context,
        character_id=character_id,
        auto_login_enabled=not overview_enabled,
        docker_auto_login_probe=DockerAutoLoginProbe(target, "b" * 64),
        overview_bridge=OverviewBridgeLaunch("capture|90000001", tmp_path / "capture.ack") if overview_enabled else None,
    )
    if check_proton_launch:
        return check_proton_launch(request, login=bypass_enabled)
    (request.profiles_root / request.username / "tq").mkdir(parents=True)
    captured: dict[str, object] = {}
    identity_checks: list[tuple[DockerAutoLoginProbe, ClientLaunchContext]] = []
    endpoint_checks: list[ClientLaunchContext] = []

    monkeypatch.setattr(app_module, "wait_for_client_endpoints", lambda _context: None)
    monkeypatch.setattr(
        app_module,
        "inspect_client_auto_login_capability",
        lambda _client: SimpleNamespace(supported=True, reason="supported"),
    )
    monkeypatch.setattr(
        app_module,
        "inspect_docker_auto_login_capability",
        lambda _probe, _context: SimpleNamespace(
            enabled=bypass_enabled,
            reason="enabled" if bypass_enabled else "disabled",
        ),
    )
    monkeypatch.setattr(
        app_module,
        "assert_docker_auto_login_context_current",
        lambda probe, launch_context: identity_checks.append(
            (probe, launch_context)
        ),
    )
    monkeypatch.setattr(
        app_module,
        "require_client_endpoints_ready",
        endpoint_checks.append,
    )
    monkeypatch.setattr(
        app_module,
        "create_profile",
        lambda _username, _client_path, _profiles_root: (
            request.profiles_root / request.username
        ),
    )
    monkeypatch.setattr(app_module, "prefill_username", lambda _username, **_kwargs: None)
    monkeypatch.setattr(
        app_module,
        "configure_profile_game_endpoint",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        app_module,
        "launch_client",
        lambda **kwargs: captured.update(kwargs) or _FakeProcess(),
    )

    process = app_module._perform_client_launch(request)

    assert process.pid == 4242
    assert (captured["auto_login"] is not None) is bypass_enabled
    assert captured["auto_login_server_password_bypass_verified"] is bypass_enabled
    assert captured["overview_bridge"] == request.overview_bridge
    pre_spawn_check = captured["pre_spawn_check"]
    assert callable(pre_spawn_check)
    pre_spawn_check()
    assert endpoint_checks == [context]
    assert identity_checks == [(request.docker_auto_login_probe, context)]


@pytest.mark.parametrize("auto_login_requested", [False, True])
def test_named_character_without_id_keeps_manual_mode_argument_free(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    auto_login_requested: bool,
    check_proton_launch,
) -> None:
    request = replace(_request(tmp_path), auto_login_enabled=auto_login_requested)
    if check_proton_launch:
        return check_proton_launch(request)
    (request.profiles_root / request.username / "tq").mkdir(parents=True)
    captured: dict[str, object] = {}

    monkeypatch.setattr(app_module, "wait_for_client_endpoints", lambda _context: None)
    monkeypatch.setattr(
        app_module, "inspect_client_auto_login_capability",
        lambda *_args: pytest.fail("A named character needs its ID for automatic login"),
    )
    monkeypatch.setattr(
        app_module,
        "create_profile",
        lambda _username, _client_path, _profiles_root: (
            request.profiles_root / request.username
        ),
    )
    monkeypatch.setattr(app_module, "prefill_username", lambda _username, **_kwargs: None)
    monkeypatch.setattr(
        app_module,
        "configure_profile_game_endpoint",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        app_module,
        "launch_client",
        lambda **kwargs: captured.update(kwargs) or _FakeProcess(),
    )

    app_module._perform_client_launch(request)

    assert captured["auto_login"] is None


def test_perform_launch_observes_bounded_preparation_stages(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    check_proton_launch,
) -> None:
    request = _request(tmp_path)
    if check_proton_launch:
        return check_proton_launch(request)
    (request.profiles_root / request.username / "tq").mkdir(parents=True)
    messages: list[str] = []
    monkeypatch.setattr(app_module, "wait_for_client_endpoints", lambda _context: None)
    monkeypatch.setattr(
        app_module,
        "create_profile",
        lambda _username, _client_path, _profiles_root: (
            request.profiles_root / request.username
        ),
    )
    monkeypatch.setattr(app_module, "prefill_username", lambda _username, **_kwargs: None)
    monkeypatch.setattr(
        app_module,
        "configure_profile_game_endpoint",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        app_module,
        "launch_client",
        lambda **_kwargs: _FakeProcess(),
    )
    monkeypatch.setattr(
        app_module.log,
        "info",
        lambda message, *args: messages.append(message % args),
    )

    stages = []
    monkeypatch.setattr(app_module.log, "debug", lambda message, *args: stages.append(message % args))
    app_module._perform_client_launch(request)
    assert not any("fixture-account" in message or "Client launch stage=" in message for message in messages)
    assert [s for s in stages if "Client launch stage=" in s] == [
        "Client launch stage=endpoints_waiting",
        "Client launch stage=endpoints_ready",
        "Client launch stage=profile_ready",
        "Client launch stage=settings_ready",
        "Client launch stage=certificate_and_spawn",
    ]


def test_perform_launch_does_not_mutate_profile_when_runtime_is_not_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    check_proton_launch,
) -> None:
    request = _request(tmp_path)
    if check_proton_launch:
        return check_proton_launch(request, offline=True)
    monkeypatch.setattr(
        app_module,
        "wait_for_client_endpoints",
        lambda _context: (_ for _ in ()).throw(RuntimeError("proxy not ready")),
    )
    monkeypatch.setattr(
        app_module,
        "create_profile",
        lambda *_args: pytest.fail("profile must not be inspected or mutated"),
    )

    with pytest.raises(RuntimeError, match="proxy not ready"):
        app_module._perform_client_launch(request)
