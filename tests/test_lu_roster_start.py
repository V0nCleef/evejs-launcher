"""The launcher's own pilot refresh must not rewrite SQLite's index during Start."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
from threading import Event
from unittest.mock import Mock

import pytest

from src.core import db, lu_authors, mod_preload_review
from src.core.linux_installation import LinuxInstallation
from src.core.server_launcher import inspect_native_market_database
from src.workers import server_worker
from test_lu_install_recovery import make_pair, readonly


def worker_for(monkeypatch, root, prepare, *, game):
    monkeypatch.setattr(lu_authors, "verify_native_selection", lambda *args: None)
    monkeypatch.setattr(mod_preload_review, "require_lu_market_isolation", lambda *args: None)
    monkeypatch.setattr(server_worker, "require_completed_evejs_setup", lambda *args: None)
    monkeypatch.setattr(LinuxInstallation, "load", Mock(return_value=Mock()))
    def process(*args, **kwargs):
        return Mock(pid=55432, poll=lambda: None)
    worker = server_worker.ServiceStartWorker(
        str(root), mode="vanilla", start_market=True, start_game=game,
        start_market_fn=process, start_game_fn=process, probe=lambda port: True,
        check_lu_pair=True, prepare_server_fn=prepare, market_preflight_fn=inspect_native_market_database,
    )
    monkeypatch.setattr(worker, "_wait_for_linux_tls", lambda process, installation: (True, None))
    return worker


@pytest.mark.parametrize("with_game", [False, True])
@pytest.mark.parametrize("reader", ["accounts", "detail"])
@pytest.mark.parametrize("initial", ["closed", "empty-log"])
def test_refresh_during_start(monkeypatch, tmp_path, with_game, reader, initial):
    root, game, _ = make_pair(tmp_path)
    with closing(sqlite3.connect(game)) as con:
        con.executescript("""
            CREATE TABLE accounts(key TEXT, json TEXT);
            CREATE TABLE characters(key TEXT, json TEXT);
            INSERT INTO accounts VALUES ('alpha', '{"id":10}');
        """)
    if initial == "empty-log":
        readonly(game)
    requested = Event()
    def read():
        requested.set()
        if reader == "accounts":
            return [a.username for a in db.load_accounts(str(root))]
        return db.get_character_detail(str(root), 99)
    pending = []
    overlaps = []
    results = []
    with ThreadPoolExecutor(max_workers=1) as pool:
        def prepare(_):
            pending.append(pool.submit(read))
            assert requested.wait(5)
            try:
                pending[0].result(timeout=0.15)
            except TimeoutError:
                pass
            overlaps.append(pending[0].done())
        worker = worker_for(monkeypatch, root, prepare, game=with_game)
        worker.completed.connect(results.append)
        worker.run()
        assert len(results) == 1
        assert results[0].market_ready, results[0]
        assert results[0].game_ready is with_game
        assert overlaps == [False]
        assert pending[0].result(timeout=5) == (["alpha"] if reader == "accounts" else None)


def test_live_save_lease_is_not_an_idle_index(tmp_path):
    import time
    from src.core import lu_playthrough_gate as gate
    root, game, _ = make_pair(tmp_path)
    with closing(sqlite3.connect(game, isolation_level=None)) as con:
        con.execute("CREATE TABLE _persistence_owners(active INTEGER, lease_expires_at INTEGER)")
        con.execute("INSERT INTO _persistence_owners VALUES (1, ?)", (int(time.time() * 1000) + 60000,))
    readonly(game)
    with pytest.raises(ValueError, match="active save session"):
        gate.check_native(root)
    with closing(sqlite3.connect(game, isolation_level=None)) as con:
        con.execute("UPDATE _persistence_owners SET lease_expires_at=0")
    assert gate.check_native(root).economy == "other-seed"


@pytest.mark.parametrize("role", ("Game", "Market"))
def test_local_sqlite_writer_is_preserved_and_refused(tmp_path, role):
    from src.core import lu_playthrough_gate as gate
    root, game, book = make_pair(tmp_path)
    with closing(sqlite3.connect(game if role == "Game" else book)) as con:
        con.execute("BEGIN IMMEDIATE")
        with pytest.raises(ValueError, match=role + " database is open"):
            gate.check_native(root)
        assert con.in_transaction
        con.rollback()
    assert gate.check_native(root).economy == "other-seed"


def test_private_diagnostic_names_the_file_check_without_the_path(tmp_path, caplog):
    from src.core import lu_playthrough_gate as gate
    from pathlib import Path
    root, game, _ = make_pair(tmp_path)
    Path(str(game) + "-wal").write_bytes(b"damaged")
    with pytest.raises(ValueError, match="Cannot verify") as failure:
        gate.check_native(root)
    assert "gamestore.sqlite" in str(failure.value) and str(root) not in str(failure.value)
    assert "Game snapshot" in caplog.text
    assert str(root) not in caplog.text


def test_failed_start_releases_reader_and_keeps_real_change_blocked(monkeypatch, tmp_path):
    root, game, _ = make_pair(tmp_path)
    def change_file(_):
        with closing(sqlite3.connect(game)) as con:
            con.execute("CREATE TABLE unrelated(new_value)")
    worker = worker_for(monkeypatch, root, change_file, game=True)
    results = []
    worker.completed.connect(results.append)
    worker.run()
    assert not results[0].market_ready and not results[0].game_ready
    assert results[0].market_preflight.reason.startswith("Cannot verify")
    assert "database_path" not in results[0].market_preflight.reason
    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(db.load_accounts, str(root)).result(timeout=5) == []


@pytest.mark.parametrize("outcome", ["greeting", "exit", "unresponsive"])
def test_cancel_after_game_launch_protects_initial_save(tmp_path, monkeypatch, outcome):
    root, _, _ = make_pair(tmp_path)
    worker = worker_for(monkeypatch, root, None, game=True)
    finished, phases = [], []
    now = [0.0]
    game = Mock(pid=9431)
    game.poll.side_effect = lambda: 1 if outcome == "exit" and now[0] >= 3 else None
    worker._clock = lambda: now[0]
    worker._sleep = lambda delay: now.__setitem__(0, now[0] + max(1.0, delay))
    worker._start_game_fn = lambda *a, **k: game
    worker._probe = None
    monkeypatch.setattr(server_worker, "native_market_ready", lambda **kwargs: True)
    def greeting(port, *, pid):
        assert pid == game.pid
        worker.request_start_cancellation()
        return outcome == "greeting" and now[0] >= 3
    monkeypatch.setattr(server_worker, "native_game_ready", greeting)
    worker._game_runtime_validator = Mock(side_effect=AssertionError("cancelled startup"))
    worker.completed.connect(finished.append)
    worker.phase_changed.connect(lambda role, phase: phases.append((role, phase)))
    worker.run()
    result, = finished
    assert result.cancelled and not result.succeeded and not result.game_ready
    assert result.game_process is game and result.market_process is not None
    assert phases.count(("game", "cancel_waiting_for_game")) == 1
    assert ("game", "ready") not in phases
    worker._game_runtime_validator.assert_not_called()
    assert result.stop_unverified == (outcome == "unresponsive")
    if outcome == "unresponsive":
        assert now[0] == 600 and "left running" in result.game_error
    else:
        assert now[0] == 3


@pytest.mark.parametrize("role", ["game", "market"])
def test_cancellation_inside_final_selection_check_prevents_spawn(tmp_path, monkeypatch, role):
    root, _, _ = make_pair(tmp_path)
    worker = worker_for(monkeypatch, root, None, game=True)
    worker._start_game_fn = Mock(side_effect=AssertionError("Game was started"))
    worker._start_market_fn = Mock(wraps=worker._start_market_fn)
    worker.phase_changed.connect(lambda name, phase: worker.request_start_cancellation()
                                if name == role and phase == "starting" else None)
    finished = []
    worker.completed.connect(finished.append)
    worker.run()
    result, = finished
    assert result.cancelled and not result.stop_unverified and not result.succeeded
    assert result.game_process is None
    worker._start_game_fn.assert_not_called()
    assert worker._start_market_fn.call_count == int(role == "game")


def test_native_verification_deadline_has_bounded_disk_allowance(monkeypatch):
    from src.core import lu_game_snapshot as offline
    now = [0.0]
    monkeypatch.setattr(offline, "monotonic", lambda: now[0])
    stop = Event()
    tick = offline.budget(stop.is_set)
    tick.include_files(800 << 20, 64 << 20)
    now[0] = 185
    tick()
    tick.include_files(800 << 20, 64 << 20)
    now[0] = 186
    with pytest.raises(offline.SnapshotTimeout):
        tick()
    now[0] = 0
    tick = offline.budget(stop.is_set)
    tick.include_files(1 << 42, 1 << 31)
    now[0] = 1220
    with pytest.raises(offline.SnapshotTimeout):
        tick()
    tick = offline.budget(stop.is_set)
    stop.set()
    with pytest.raises(ValueError):
        tick()


def test_large_world_copy_includes_readback_and_honours_cancel(monkeypatch):
    from src.core import lu_game_snapshot as offline
    now = [0.0]
    monkeypatch.setattr(offline, "monotonic", lambda: now[0])
    stop = Event()
    tick = offline.budget(stop.is_set)
    tick.include_files(4_049_010_688, 0)
    for now[0] in (145, 300, 450):
        tick()
    stop.set()
    with pytest.raises(ValueError) as error:
        tick()
    assert not isinstance(error.value, offline.SnapshotTimeout)


@pytest.mark.parametrize("role", ["Game", "Market"])
def test_private_snapshot_timeout_identifies_the_slow_store(role):
    from src.core import lu_game_snapshot as offline, lu_playthrough_gate as gate
    def timeout():
        gate._STAGE.set(role + " snapshot")
        raise offline.SnapshotTimeout()
    with pytest.raises(ValueError, match=role + " database took too long"):
        gate._guard(timeout, native=True)
