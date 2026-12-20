"""Phase 3 application integration tests for runtime-selected character data."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import threading
import time

import pytest
from PyQt6.QtCore import QEvent, QThread
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from src import app as app_module
from src import config
from src.app import MainWindow
from src.core import character_order, groups
from src.core.db import Account, Character
from src.core.runtime.data import (
    DataSourceError,
    RuntimeDataSelection,
    docker_settings_identity,
    native_data_selection,
)
from src.core.runtime.endpoints import Endpoint, RuntimeEndpoints
from src.core.service_status import RuntimeBackend, RuntimeSnapshot, ServiceState
from src.workers.db_worker import AccountLoadResult


@pytest.fixture(autouse=True)
def isolate_character_preferences(monkeypatch, tmp_path):
    # These tests use injected loaders and fictional paths. The current UI
    # correctly refuses to schedule loads for folders that are really missing.
    present = app_module.installation_folder_present
    monkeypatch.setattr(app_module, "installation_folder_present",
                        lambda root: root in {"C:/Synthetic/EveJS", "C:/Fixture"} or present(root))
    monkeypatch.setattr(groups, "GROUPS_FILE", tmp_path / "groups.json")
    monkeypatch.setattr(character_order, "ORDER_FILE", tmp_path / "character-order.json")


def _account(label: str, char_id: int = 101) -> Account:
    return Account(
        username=f"fixture-{label}",
        account_id=char_id,
        role="0",
        banned=False,
        characters=[Character(char_id=char_id, name=f"Fixture {label}")],
    )


def _config() -> dict:
    cfg = deepcopy(config.DEFAULT_CONFIG)
    cfg.update(
        {
            "evejs_root": "C:/Synthetic/EveJS",
            "client_path": "",
            "hide_test_characters": False,
            "audio_music_enabled": False,
            "audio_voice_enabled": False,
            "update_auto_check": False,
            "update_check_interval_hours": 0,
        }
    )
    return cfg


def _wait_until(qapp: QApplication, predicate, timeout_ms: int = 2_000) -> None:
    deadline = time.monotonic() + timeout_ms / 1_000
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return
        QTest.qWait(5)
    assert predicate()


def _close_window(qapp: QApplication, window: MainWindow) -> None:
    window.close()
    _wait_until(qapp, lambda: not window._data_load_active())
    window.deleteLater()
    qapp.sendPostedEvents(window, QEvent.Type.DeferredDelete)
    qapp.processEvents()


def _new_window(qapp: QApplication) -> MainWindow:
    """Wait for constructor-started Mods work before exercising data paths."""
    window = MainWindow()
    window._status_timer.stop()
    window._prune_timer.stop()
    coordinator = window._mod_coordinator
    coordinator._updates.poll_timer.stop()
    deadline = time.monotonic() + 8.0
    quiet_cycles = 0
    while time.monotonic() < deadline:
        qapp.processEvents()
        active = (
            coordinator._token is not None
            or coordinator._thread is not None
            or getattr(window, "_mod_operation_request", None) is not None
            or getattr(window, "_mod_operation_thread", None) is not None
        )
        if active:
            quiet_cycles = 0
        else:
            quiet_cycles += 1
            if quiet_cycles >= 3:
                return window
        QTest.qWait(5)
    pytest.fail("Initial Mods inventory did not release its operation slot")


def test_client_exit_refreshes_existing_card_and_selected_details(qapp, monkeypatch):
    cfg = _config()
    account = _account("Activity")
    account.characters[0].isk = 1_000_000
    calls = []

    def load(_root):
        calls.append(True)
        return [deepcopy(account)]

    monkeypatch.setattr(config, "load", lambda: deepcopy(cfg))
    monkeypatch.setattr(config, "save", lambda _cfg: None)
    monkeypatch.setattr(app_module, "load_accounts", load)
    monkeypatch.setattr(app_module.CharactersPage, "_load_portrait_for_card", lambda *_args: None)
    monkeypatch.setattr(app_module, "is_server_running", lambda **_kwargs: False)
    window = _new_window(qapp)
    try:
        _wait_until(qapp, lambda: not window._data_load_active() and bool(window._accounts))
        page = window._characters_page
        key = (account.username, 101)
        card = page._cards[key]
        page._selected_key = key
        page._show_in_detail(*key)
        process = SimpleNamespace(pid=987654, poll=lambda: 0)
        window._tracker.add(account.username, account.characters[0].name, process)
        character = account.characters[0]
        character.isk = 2_500_000
        character.skill_points = 12000
        character.ship_name = "Retriever"
        character.location = "Jita · 0.9"
        character.security_status = 0.13
        window._prune_and_update()
        _wait_until(qapp, lambda: len(calls) >= 2 and not window._data_load_active())
        assert page._cards[key] is card
        assert card.isk == "2.5M"
        assert card.sp == "12k"
        assert card.ship == "Retriever"
        assert card.location == "Jita · 0.9"
        assert card.sec_status == "0.13"
        assert "2.5M ISK" in card._summary_label.toolTip()
        assert "2.5M" in card.accessibleDescription()
        assert page._selected_key == key
        assert page.detail_panel._stat_rows["ISK"][1].text() == "2.5M"
        assert page.detail_panel._stat_rows["Location"][1].text() == "Jita · 0.9"
        assert page.detail_panel._stat_rows["Sec Status"][1].text() == "0.13"
    finally:
        _close_window(qapp, window)


@pytest.mark.parametrize("backend", [RuntimeBackend.NATIVE, RuntimeBackend.DOCKER_COMPOSE])
def test_service_activity_refresh_is_coalesced_and_unchanged_polls_are_ignored(qapp, backend):
    from PyQt6.QtCore import QTimer

    window = MainWindow.__new__(MainWindow)
    window._close_in_progress = False
    window._character_activity_key = None
    timer = QTimer()
    timer.setSingleShot(True)
    timer.setInterval(10)
    window._character_activity_timer = timer
    calls = []
    timer.timeout.connect(lambda: calls.append(True))
    snapshot = RuntimeSnapshot(ServiceState.OFFLINE, ServiceState.OFFLINE, 0, backend=backend)
    window._observe_character_activity(snapshot)
    assert not timer.isActive()  # initial load owns the first read
    window._observe_character_activity(replace(snapshot, game=ServiceState.ONLINE))
    window._observe_character_activity(replace(snapshot, game=ServiceState.ONLINE, market=ServiceState.ONLINE))
    _wait_until(qapp, lambda: len(calls) == 1)
    online = replace(snapshot, game=ServiceState.ONLINE, market=ServiceState.ONLINE)
    window._observe_character_activity(replace(online))
    assert not timer.isActive()
    window._observe_character_activity(replace(online, market=ServiceState.OFFLINE))
    _wait_until(qapp, lambda: len(calls) == 2)
    window._observe_character_activity(replace(online, running_clients=1))
    _wait_until(qapp, lambda: len(calls) == 3)
    window._observe_character_activity(replace(online, running_clients=0))
    _wait_until(qapp, lambda: len(calls) == 4)
    window._observe_character_activity(replace(online, game_runtime_identity="restarted"))
    _wait_until(qapp, lambda: len(calls) == 5)
    window._close_in_progress = True
    window._observe_character_activity(snapshot)
    assert not timer.isActive()


def test_native_account_refresh_uses_existing_loader_seam_off_gui_thread(
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _config()
    expected = _account("One")
    calls: list[tuple[str, QThread]] = []
    gui_thread = QThread.currentThread()

    def load_accounts(root: str) -> list[Account]:
        calls.append((root, QThread.currentThread()))
        return [expected]

    monkeypatch.setattr(config, "load", lambda: deepcopy(cfg))
    monkeypatch.setattr(config, "save", lambda _cfg: None)
    monkeypatch.setattr(app_module, "load_accounts", load_accounts)
    monkeypatch.setattr(app_module.CharactersPage, "_load_portrait_for_card", lambda *_args: None)
    monkeypatch.setattr(app_module, "is_server_running", lambda **_kwargs: False)

    window = _new_window(qapp)
    try:
        _wait_until(qapp, lambda: window._accounts == [expected])

        assert calls == [("C:/Synthetic/EveJS", calls[0][1])]
        assert calls[0][1] is not gui_thread
        assert window._home_page.accounts_count == 1
    finally:
        _close_window(qapp, window)


@pytest.mark.parametrize("backend", [RuntimeBackend.NATIVE, RuntimeBackend.DOCKER_COMPOSE])
def test_refresh_button_rereads_roster_for_selected_backend(qapp, monkeypatch, tmp_path, backend):
    cfg = _config()
    cfg.update(evejs_root=str(tmp_path), runtime_backend=backend.value)
    account = _account("Pilot")
    character = account.characters[0]
    character.isk = 1_000_000
    reads = []
    gui_thread = QThread.currentThread()
    target_identity = "docker:fixture-target"
    docker_target = object()

    def load_accounts():
        reads.append(QThread.currentThread())
        return [deepcopy(account)]

    def load_native(root):
        assert backend is RuntimeBackend.NATIVE
        assert root == str(tmp_path)
        return load_accounts()

    def inspect_docker(target, *, settings_identity, monitor_generation, **_kwargs):
        assert backend is RuntimeBackend.DOCKER_COMPOSE
        assert target is docker_target
        return RuntimeDataSelection(
            data_source=SimpleNamespace(load_accounts=load_accounts),
            endpoints=None,
            target_identity=target_identity,
            settings_identity=settings_identity,
            monitor_generation=monitor_generation,
        )

    monkeypatch.setattr(config, "load", lambda: deepcopy(cfg))
    monkeypatch.setattr(config, "save", lambda _cfg: None)
    monkeypatch.setattr(app_module, "load_accounts", load_native)
    monkeypatch.setattr(app_module, "inspect_docker_data_source", inspect_docker)
    monkeypatch.setattr(MainWindow, "_docker_log_target_factory", lambda self: lambda: docker_target)
    monkeypatch.setattr(app_module.CharactersPage, "_load_portrait_for_card", lambda *_args: None)

    window = MainWindow(defer_runtime_startup=True)
    try:
        window._runtime_startup_deferred = False
        if backend is RuntimeBackend.DOCKER_COMPOSE:
            window._runtime_snapshot = RuntimeSnapshot(
                ServiceState.OFFLINE, ServiceState.OFFLINE, 0,
                backend=backend,
                target_identity=target_identity,
                settings_identity=window._docker_monitor_settings_identity(),
                monitor_generation=window._monitor_generation,
            )
        window._refresh_characters()
        page = window._characters_page
        key = (account.username, character.char_id)
        _wait_until(qapp, lambda: key in page._cards and not window._data_load_active())
        card = page._cards[key]
        assert card.isk == "1.0M"
        assert len(reads) == 1

        page.search_edit.setText("Fixture Pilot")
        character.isk = 2_500_000
        page.refresh_button.click()
        _wait_until(qapp, lambda: card.isk == "2.5M" and not window._data_load_active())

        assert len(reads) == 2
        assert all(thread is not gui_thread for thread in reads)
        assert page._cards[key] is card
        assert page.search_edit.text() == "Fixture Pilot"
    finally:
        _close_window(qapp, window)


@pytest.mark.parametrize("backend", [RuntimeBackend.NATIVE, RuntimeBackend.DOCKER_COMPOSE])
def test_roster_precedes_statistics_and_survives_same_target_timeout(qapp, monkeypatch, tmp_path, backend):
    cfg = _config()
    cfg.update(evejs_root=str(tmp_path), runtime_backend=backend.value)
    pause_statistics = threading.Event()
    statistics_started = threading.Event()
    account = _account("Pilot")
    key = account.username, account.characters[0].char_id

    class Source:
        timeout = False
        error_code = "export_timeout"
        statistics_timeout = False

        def load_accounts_progressively(self, publish_roster):
            if self.timeout:
                if backend is RuntimeBackend.NATIVE:
                    raise TimeoutError
                raise DataSourceError(self.error_code, "Docker roster temporarily unavailable")
            roster = deepcopy(account)
            roster.characters[0].statistics_available = False
            if not publish_roster([roster]):
                return []
            statistics_started.set()
            assert pause_statistics.wait(5)
            if self.statistics_timeout:
                raise TimeoutError
            updated = deepcopy(account)
            updated.characters[0].isk = 2_500_000
            return [updated]

    provider = Source()
    identity = "fixture-roster"
    monkeypatch.setattr(config, "load", lambda: deepcopy(cfg))
    monkeypatch.setattr(config, "save", lambda _cfg: None)
    monkeypatch.setattr(app_module.CharactersPage, "_load_portrait_for_card", lambda *_args: None)
    window = MainWindow(defer_runtime_startup=True)
    try:
        window._runtime_startup_deferred = False
        if backend is RuntimeBackend.DOCKER_COMPOSE:
            window._runtime_snapshot = RuntimeSnapshot(
                ServiceState.OFFLINE, ServiceState.OFFLINE, 0, backend=backend,
                target_identity=identity, settings_identity=window._docker_monitor_settings_identity(),
                monitor_generation=window._monitor_generation,
            )
        window._make_data_selection_factory = lambda: lambda: RuntimeDataSelection(
            provider, None, identity, settings_identity=window._docker_monitor_settings_identity(),
            monitor_generation=window._monitor_generation,
        )
        page = window._characters_page
        page.refresh_button.click()
        _wait_until(qapp, lambda: statistics_started.is_set() and key in page._cards)
        card = page._cards[key]
        assert window._data_load_active() and "Loading" in page._data_warning
        assert card.isk == "—"
        pause_statistics.set()
        _wait_until(qapp, lambda: card.isk == "2.5M" and not window._data_load_active())
        assert page._cards[key] is card and not page._data_warning

        provider.timeout = True
        for _ in range(2):
            page.refresh_button.click()
            _wait_until(qapp, lambda: not window._data_load_active())
            assert page._cards[key] is card and card.isk == "2.5M"
            assert "last loaded roster" in page._data_error and not page._launch_available

        if backend is RuntimeBackend.DOCKER_COMPOSE:
            provider.error_code = "mod_lifecycle_busy"
            page.refresh_button.click()
            _wait_until(qapp, lambda: not window._data_load_active())
            assert page._cards[key] is card and card.isk == "2.5M"
            assert "mod preparation is in progress" in page._data_error
            assert not page._launch_available

        provider.timeout = False
        page.refresh_button.click()
        _wait_until(qapp, lambda: not window._data_load_active())
        assert page._cards[key] is card and not page._data_error

        provider.statistics_timeout = True
        page.refresh_button.click()
        _wait_until(qapp, lambda: not window._data_load_active())
        assert page._cards[key] is card and card.isk == "—" and not page._data_error
        assert "statistics are unavailable" in page._data_warning

        provider.timeout = True
        window._cfg["active_installation_profile"] = "different-profile"
        page.refresh_button.click()
        _wait_until(qapp, lambda: not window._data_load_active())
        assert key not in page._cards and "last loaded roster" not in page._data_error
    finally:
        pause_statistics.set()
        _close_window(qapp, window)


def test_overlapping_account_refresh_is_cancelled_then_serially_replaced(
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _config()
    first_started = threading.Event()
    release_first = threading.Event()
    calls: list[int] = []

    def load_accounts(_root: str) -> list[Account]:
        call_number = len(calls) + 1
        calls.append(call_number)
        if call_number == 1:
            first_started.set()
            assert release_first.wait(2.0)
            return [_account("Stale")]
        return [_account("Current", 202)]

    monkeypatch.setattr(config, "load", lambda: deepcopy(cfg))
    monkeypatch.setattr(config, "save", lambda _cfg: None)
    monkeypatch.setattr(app_module, "load_accounts", load_accounts)
    monkeypatch.setattr(app_module.CharactersPage, "_load_portrait_for_card", lambda *_args: None)
    monkeypatch.setattr(app_module, "is_server_running", lambda **_kwargs: False)

    window = _new_window(qapp)
    try:
        _wait_until(qapp, first_started.is_set)

        window._characters_page.refresh_button.click()
        release_first.set()
        _wait_until(
            qapp,
            lambda: window._accounts == [_account("Current", 202)]
            and not window._data_load_active(),
        )

        assert calls == [1, 2]
        assert all(account.username != "fixture-Stale" for account in window._accounts)
    finally:
        release_first.set()
        _close_window(qapp, window)


def test_stale_account_result_cannot_replace_current_accounts(
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _config()
    cfg["evejs_root"] = ""
    monkeypatch.setattr(config, "load", lambda: deepcopy(cfg))
    monkeypatch.setattr(config, "save", lambda _cfg: None)
    monkeypatch.setattr(app_module, "is_server_running", lambda **_kwargs: False)

    window = MainWindow()
    try:
        current = _account("Current")
        stale = _account("Stale", 202)
        current_token = object()
        window._accounts = [current]
        window._account_request_token = current_token

        window._on_account_load_completed(
            AccountLoadResult(
                RuntimeDataSelection(
                    native_data_selection("C:/Synthetic/Old").data_source,
                    None,
                    "native:stale",
                ),
                (stale,),
                object(),
            )
        )

        assert window._accounts == [current]
    finally:
        _close_window(qapp, window)


def test_clearing_the_evejs_root_retires_a_stale_data_error() -> None:
    window = MainWindow.__new__(MainWindow)
    window._save_migration_thread = None
    window._close_in_progress = False
    window._cfg = {"evejs_root": ""}
    window._account_request_token = object()
    window._pending_account_request = (object(), object())
    window._account_start_scheduled = True
    window._account_worker = None
    window._data_selection = object()
    window._data_load_error = "Old Docker roster failure"
    window._accounts = [_account("Stale")]
    window._group_target_identity = "docker:old-target"
    window._cancel_detail_load = lambda: None
    refreshes: list[str] = []
    window._refresh_character_views = lambda: refreshes.append("views")

    window._refresh_characters()

    assert window._data_selection is None
    assert window._data_load_error == ""
    assert window._accounts == []
    assert window._group_target_identity is None
    assert refreshes == ["views"]


def test_selected_character_detail_is_loaded_off_thread_and_applied(
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _config()
    account = _account("Detail")
    detail_threads: list[QThread] = []
    gui_thread = QThread.currentThread()

    def get_character_detail(_root: str, _char_id: int) -> dict[str, object]:
        detail_threads.append(QThread.currentThread())
        return {
            "balance": 2_500_000,
            "skillPoints": 12_500,
            "shipName": "Fixture Cruiser",
            "solarSystemName": "Fixture System",
            "securityStatus": 0.0324,
        }

    monkeypatch.setattr(config, "load", lambda: deepcopy(cfg))
    monkeypatch.setattr(config, "save", lambda _cfg: None)
    monkeypatch.setattr(app_module, "load_accounts", lambda _root: [account])
    monkeypatch.setattr(app_module, "get_character_detail", get_character_detail, raising=False)
    monkeypatch.setattr(app_module.CharactersPage, "_load_portrait_for_card", lambda *_args: None)
    monkeypatch.setattr(app_module, "is_server_running", lambda **_kwargs: False)

    window = _new_window(qapp)
    try:
        _wait_until(qapp, lambda: bool(window._characters_page._cards))

        window._characters_page._on_card_selected(
            account.username,
            account.characters[0].name,
            account.characters[0].char_id,
        )
        ship_value = window._characters_page.detail_panel._stat_rows["Ship"][1]
        _wait_until(qapp, lambda: ship_value.text() == "Fixture Cruiser")

        assert detail_threads and detail_threads[0] is not gui_thread
        assert window._characters_page.detail_panel._stat_rows["ISK"][1].text() == "2.5M"
        assert window._characters_page.detail_panel._stat_rows["Sec Status"][1].text() == "0.03"
        assert window._characters_page.detail_panel._stat_rows["SP"][1].text() == "12k"
    finally:
        _close_window(qapp, window)


def test_close_cancels_data_load_without_waiting_on_gui_thread(
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = _config()
    load_started = threading.Event()
    release_load = threading.Event()

    def load_accounts(_root: str) -> list[Account]:
        load_started.set()
        assert release_load.wait(2.0)
        return [_account("Late")]

    monkeypatch.setattr(config, "load", lambda: deepcopy(cfg))
    monkeypatch.setattr(config, "save", lambda _cfg: None)
    monkeypatch.setattr(app_module, "load_accounts", load_accounts)
    monkeypatch.setattr(app_module.CharactersPage, "_load_portrait_for_card", lambda *_args: None)
    monkeypatch.setattr(app_module, "is_server_running", lambda **_kwargs: False)

    window = _new_window(qapp)
    try:
        _wait_until(qapp, load_started.is_set)

        started_at = time.monotonic()
        window.close()
        elapsed = time.monotonic() - started_at

        assert elapsed < 0.2
        assert window._close_in_progress is True
        assert window._data_load_active() is True
        release_load.set()
        _wait_until(qapp, lambda: not window._data_load_active())
        assert window._accounts == []
    finally:
        release_load.set()
        _close_window(qapp, window)


def test_docker_portrait_target_requires_matching_runtime_data_and_observation(
    qapp: QApplication,
) -> None:
    window = MainWindow.__new__(MainWindow)
    window._cfg = {
        "runtime_backend": "docker_compose",
        "evejs_root": "C:/Fixture",
        "docker_compose_file": "C:/Fixture/compose.yaml",
        "docker_project_name": "fixture",
    }
    window._monitor_generation = 7
    settings_identity = docker_settings_identity(
        "C:/Fixture",
        "C:/Fixture/compose.yaml",
        "fixture",
    )

    def endpoints(image_port: int) -> RuntimeEndpoints:
        def endpoint(name: str, port: int, target: int) -> Endpoint:
            return Endpoint(
                "market" if name == "market" else "server",
                "127.0.0.1",
                port,
                target,
                "tcp",
            )

        return RuntimeEndpoints(
            game=endpoint("game", 32600, 26000),
            image=endpoint("image", image_port, 26001),
            proxy=endpoint("proxy", 32602, 26002),
            assets=endpoint("assets", 32603, 26003),
            xmpp=endpoint("xmpp", 35222, 5222),
            market=endpoint("market", 40110, 40110),
        )

    window._data_selection = RuntimeDataSelection(
        data_source=object(),  # type: ignore[arg-type]
        endpoints=endpoints(39991),
        target_identity="docker:fixture-target",
        settings_identity=settings_identity,
        monitor_generation=7,
    )
    window._runtime_snapshot = RuntimeSnapshot(
        ServiceState.ONLINE,
        ServiceState.ONLINE,
        0,
        backend=RuntimeBackend.DOCKER_COMPOSE,
        endpoints=endpoints(32601),
        target_identity="docker:fixture-target",
        settings_identity=settings_identity,
        monitor_generation=7,
    )

    target = window._current_portrait_target()

    assert target is not None
    assert target.target_identity == "docker:fixture-target"
    assert target.settings_identity == settings_identity
    assert target.monitor_generation == 7
    assert target.image_endpoint is not None
    assert target.image_endpoint.port == 32601

    window._runtime_snapshot = RuntimeSnapshot(
        ServiceState.ONLINE,
        ServiceState.ONLINE,
        0,
        backend=RuntimeBackend.DOCKER_COMPOSE,
        endpoints=endpoints(32601),
        target_identity="docker:different-target",
        settings_identity=settings_identity,
        monitor_generation=7,
    )
    assert window._current_portrait_target() is None


def test_docker_data_factory_carries_current_private_settings_and_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = MainWindow.__new__(MainWindow)
    window._cfg = {
        "runtime_backend": "docker_compose",
        "docker_control_policy": "connect_only",
        "evejs_root": "C:/Private/Fixture",
        "docker_compose_file": "C:/Private/Fixture/compose.yaml",
        "docker_project_name": "private-project",
    }
    window._monitor_generation = 11
    target = object()
    window._docker_log_target_factory = lambda: (lambda: target)
    captured: dict[str, object] = {}

    def inspect(actual_target, **kwargs):
        captured.update(target=actual_target, **kwargs)
        return RuntimeDataSelection(
            data_source=object(),  # type: ignore[arg-type]
            endpoints=None,
            target_identity="docker:fixture-target",
            settings_identity=kwargs["settings_identity"],
            monitor_generation=kwargs["monitor_generation"],
        )

    monkeypatch.setattr(app_module, "inspect_docker_data_source", inspect)

    selection = window._make_data_selection_factory()()

    expected_settings = docker_settings_identity(
        "C:/Private/Fixture",
        "C:/Private/Fixture/compose.yaml",
        "private-project",
    )
    assert captured["target"] is target
    assert captured["settings_identity"] == expected_settings
    assert captured["monitor_generation"] == 11
    assert selection.settings_identity == expected_settings
    assert selection.monitor_generation == 11
    assert "Private" not in expected_settings
    assert "private-project" not in expected_settings


def test_docker_account_refresh_rejects_result_from_other_observed_target() -> None:
    window = MainWindow.__new__(MainWindow)
    window._save_migration_thread = None
    window._cfg = {
        "runtime_backend": "docker_compose",
        "docker_control_policy": "connect_only",
        "evejs_root": "C:/Fixture",
        "docker_compose_file": "C:/Fixture/compose.yaml",
        "docker_project_name": "fixture",
    }
    window._close_in_progress = False
    window._monitor_generation = 7
    window._settings_generation = 3
    window._data_request_sequence = 0
    window._account_worker = None
    window._account_request_token = None
    expected_settings = docker_settings_identity(
        "C:/Fixture",
        "C:/Fixture/compose.yaml",
        "fixture",
    )
    window._runtime_snapshot = RuntimeSnapshot(
        ServiceState.ONLINE,
        ServiceState.ONLINE,
        0,
        backend=RuntimeBackend.DOCKER_COMPOSE,
        target_identity="docker:observed-target",
        settings_identity=expected_settings,
        monitor_generation=7,
    )
    window._cancel_detail_load = lambda: None
    selection_factory = lambda: None
    window._make_data_selection_factory = lambda: selection_factory
    scheduled: list[bool] = []
    window._schedule_account_load = lambda: scheduled.append(True)

    window._refresh_characters()

    token = window._account_request_token
    assert token is not None
    assert token.target_identity == "docker:observed-target"
    assert window._pending_account_request == (token, selection_factory)
    assert scheduled == [True]

    current_account = _account("Current")
    stale_account = _account("Other Target", 202)
    current_selection = object()
    window._accounts = [current_account]
    window._data_selection = current_selection
    window._refresh_character_views = lambda: pytest.fail(
        "other-target account result was rendered"
    )

    window._on_account_load_completed(
        AccountLoadResult(
            RuntimeDataSelection(
                data_source=object(),  # type: ignore[arg-type]
                endpoints=None,
                target_identity="docker:other-target",
                settings_identity=expected_settings,
                monitor_generation=7,
            ),
            (stale_account,),
            token,
        )
    )

    assert window._accounts == [current_account]
    assert window._data_selection is current_selection


def test_docker_account_results_require_observed_target_authority() -> None:
    window = MainWindow.__new__(MainWindow)
    window._save_migration_thread = None
    window._settings_page = None
    window._cfg = {
        "runtime_backend": "docker_compose",
        "docker_control_policy": "connect_only",
        "evejs_root": "C:/Fixture",
        "docker_compose_file": "C:/Fixture/compose.yaml",
        "docker_project_name": "fixture",
    }
    window._close_in_progress = False
    window._monitor_generation = 7
    window._settings_generation = 3
    window._data_request_sequence = 0
    window._account_worker = None
    window._account_request_token = None
    expected_settings = docker_settings_identity(
        "C:/Fixture",
        "C:/Fixture/compose.yaml",
        "fixture",
    )
    window._runtime_snapshot = RuntimeSnapshot(
        ServiceState.UNKNOWN,
        ServiceState.UNKNOWN,
        0,
        backend=RuntimeBackend.DOCKER_COMPOSE,
        target_identity=None,
        settings_identity=expected_settings,
        monitor_generation=7,
    )
    window._cancel_detail_load = lambda: None
    selection_factory = lambda: None
    window._make_data_selection_factory = lambda: selection_factory
    scheduled: list[bool] = []
    window._schedule_account_load = lambda: scheduled.append(True)
    rendered: list[tuple[str, ...]] = []
    window._accounts = []
    window._data_selection = None
    window._refresh_character_views = lambda: rendered.append(
        tuple(account.username for account in window._accounts)
    )

    window._refresh_characters()
    unattributed_token = window._account_request_token
    assert unattributed_token is not None
    assert unattributed_token.target_identity is None

    attributed_selection = RuntimeDataSelection(
        data_source=object(),  # type: ignore[arg-type]
        endpoints=None,
        target_identity="docker:observed-target",
        settings_identity=expected_settings,
        monitor_generation=7,
    )
    window._on_account_load_completed(
        AccountLoadResult(
            attributed_selection,
            (_account("Premature"),),
            unattributed_token,
        )
    )

    assert window._accounts == []
    assert window._data_selection is None
    assert rendered == []

    window._runtime_snapshot = RuntimeSnapshot(
        ServiceState.ONLINE,
        ServiceState.ONLINE,
        0,
        backend=RuntimeBackend.DOCKER_COMPOSE,
        target_identity="docker:observed-target",
        settings_identity=expected_settings,
        monitor_generation=7,
    )
    window._refresh_characters()
    attributed_token = window._account_request_token
    assert attributed_token is not None
    assert attributed_token.target_identity == "docker:observed-target"

    accepted_account = _account("Accepted", 202)
    window._on_account_load_completed(
        AccountLoadResult(
            attributed_selection,
            (accepted_account,),
            attributed_token,
        )
    )

    assert window._accounts == [accepted_account]
    assert window._data_selection is attributed_selection
    assert rendered == [(accepted_account.username,)]
    assert scheduled == [True, True]
