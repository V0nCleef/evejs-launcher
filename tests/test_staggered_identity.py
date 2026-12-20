"""same-playthrough regression. No engine, endpoint probe or client spawn."""
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QMainWindow
from PyQt6.QtTest import QTest
from src.app import MainWindow
from src.core.db import Account, Character
from src.core.groups import TargetGroupState
from src.core.launcher import ClientLaunchContext


@pytest.mark.parametrize("backend", ["native", "docker_compose"])
@pytest.mark.parametrize("change", ["unchanged", "hidden", "replaced", "banned", "account", "pilot"])
def test_staggered_launch_all_revalidates_current_pilot(tmp_path, qapp, backend, change):
    window = MainWindow.__new__(MainWindow)
    QMainWindow.__init__(window)
    window._cfg = dict(evejs_root=str(tmp_path), client_path=str(tmp_path),
                       runtime_backend=backend, stagger_delay_sec=0)
    window._accounts = [Account("A", 1, "0", False, [Character(101, "First")]),
                        Account("B", 2, "0", False, [Character(202, "Second")])]
    window._data_selection = object()
    window._data_load_error = None
    window._settings_generation = window._monitor_generation = 1
    window._close_in_progress = False
    window._group_state = TargetGroupState()
    window._tracker = SimpleNamespace(is_account_running=lambda _: False)
    window._client_launch_thread = window._launch_queue = None
    window._pending_client_launches = set()
    window._effective_hidden_characters = lambda: set()
    window._ensure_server_if_needed = lambda ready: ready()
    context = ClientLaunchContext.native()
    if backend != "native":
        context = ClientLaunchContext(game_host="127.0.0.1", game_port=26000,
            proxy_url="http://127.0.0.1:26002", image_url="http://127.0.0.1:26001",
            target_identity="docker-fixture", settings_identity="test", monitor_generation=1)
    window._resolve_client_launch_context = lambda: (context, "")
    noop = lambda *a, **k: None
    window._home_page = SimpleNamespace(set_launch_progress=noop)
    window._characters_page = SimpleNamespace(set_group_launch_progress=noop)
    window._announce_shipboard = window._on_launch_queue_progress = noop
    window._on_launch_queue_finished = noop
    calls = []
    window._start_client_launch = lambda user, name, character_id=None, **kw: (
        calls.append((user, name, character_id)) or True)
    try:
        window._launch_all()
        assert calls == [("A", "First", 101)]
        if change == "hidden":
            window._effective_hidden_characters = lambda: {"Second"}
        elif change == "replaced":
            window._accounts[1] = Account("B", 22, "0", False, [Character(222, "Replacement")])
        elif change == "banned":
            window._accounts[1].banned = True
        elif change == "account":
            window._accounts[1].account_id = 22
        elif change == "pilot":
            window._accounts[1].characters[0].char_id = 222
        window._launch_queue.item_finished(True)
        QTest.qWait(20)
        expected = [("B", "Second", 202)] if change == "unchanged" else []
        assert calls[1:] == expected
    finally:
        if window._launch_queue:
            window._launch_queue.cancel()
            window._launch_queue.item_finished(False)
        window.deleteLater()
        qapp.processEvents()
