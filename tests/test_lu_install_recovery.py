"""Regressions for first setup, retained SQLite companions and safe retry."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import time

import pytest

from src.core import lu_playthrough_gate as gate
from src.core import lu_game_snapshot as offline
from src.core.lu_destination import check_folder, empty_folder, publish_name, suggested_folder
from src.core.lu_install_artifact import InstallArtifact
from src.core.lu_installation import _publish_new, _stage_identity
from src.core.server_launcher import inspect_native_market_database


def make_pair(tmp_path):
    root = tmp_path / "Games with spaces" / "server"
    book = root / gate._DEFAULT_BOOK
    game = root / gate._GAME
    config = root / gate._MARKET / "config/market-server.local.toml"
    for path in (game, book, config):
        path.parent.mkdir(parents=True, exist_ok=True)
    config.write_text('[storage]\ndatabase_path = "data/generated/market.sqlite"\n')
    with closing(sqlite3.connect(book)) as c:
        c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE seed_stock(x);
            CREATE TABLE seed_buy_orders(x);
            CREATE TABLE manifest(key TEXT, value TEXT);
            INSERT INTO manifest VALUES ('manifest_json', '{"schema_version":1,"selection_mode":"full_universe"}');
        """)
    with closing(sqlite3.connect(game)) as c:
        c.executescript("PRAGMA journal_mode=WAL; PRAGMA application_id=0x45564744;")
        for table in gate._TABLES:
            c.execute(f"CREATE TABLE {table}(x)")
    return root, game, book


def readonly(path):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as c:
        assert c.execute("PRAGMA quick_check").fetchall() == [("ok",)]
    assert Path(str(path)+"-wal").stat().st_size == 0
    assert Path(str(path)+"-shm").stat().st_size == 32768


def contents(folder):
    return {f.relative_to(folder): (f.read_bytes(), f.stat().st_mtime_ns) for f in folder.rglob("*") if f.is_file()}


@pytest.mark.parametrize("side", ["game", "book", "both"])
def test_idle_sqlite_file_family_does_not_prevent_start_or_rewrite_save(tmp_path, side):
    root, game, book = make_pair(tmp_path)
    for name, path in (("game", game), ("book", book)):
        if side in (name, "both"):
            readonly(path)
    original = contents(root)
    pair = gate.check_native(root)
    assert pair.economy == "other-seed"
    result, pair = gate.preflight(root, pair, inspect_native_market_database)
    assert result.available
    assert gate.before_market(root, pair) == pair
    assert gate.check_native(root, previous=pair, market_owned=True).economy == "other-seed"
    assert contents(root) == original


@pytest.mark.parametrize("issue", ["orphan", "bad-index", "torn", "invalid-log", "journal", "false-empty"])
@pytest.mark.parametrize("side", ["game", "book"])
def test_unproven_companions_are_preserved_and_refused(tmp_path, issue, side):
    root, game, book = make_pair(tmp_path)
    path = game if side == "game" else book
    readonly(path)
    wal, shm, journal = [Path(str(path)+suffix) for suffix in ("-wal", "-shm", "-journal")]
    if issue == "orphan":
        wal.unlink()
    elif issue == "bad-index":
        shm.write_bytes(bytes(32768))
    elif issue == "torn":
        shm.write_bytes(shm.read_bytes()[:100])
    elif issue == "invalid-log":
        wal.write_bytes(b"corrupt")
    elif issue == "journal":
        journal.write_bytes(b"uncommitted")
    else:
        raw = bytearray(shm.read_bytes())
        raw[16] = raw[64] = 1
        shm.write_bytes(raw)
    before = contents(root)
    with pytest.raises(ValueError):
        gate.check_native(root)
    assert contents(root) == before


def test_private_market_reads_actual_wal_and_never_uses_stale_main(tmp_path):
    root, _, book = make_pair(tmp_path)
    staging = tmp_path / "writer.sqlite"
    shutil.copyfile(book, staging)
    with closing(sqlite3.connect(staging)) as writer:
        writer.execute("UPDATE manifest SET value = replace(value,'full_universe','jita_only')")
        writer.commit()
        for suffix in ("-wal", "-shm"):
            shutil.copyfile(str(staging)+suffix, str(book)+suffix)
    before = contents(root)
    pair = gate.check_native(root)
    assert gate._private_market(pair.book)
    status, current = gate.preflight(root, pair, inspect_native_market_database)
    assert status.available and current == pair
    assert contents(root) == before
    # A missing manifest in the most recent committed state must win over the valid base.
    with closing(sqlite3.connect(staging)) as writer:
        writer.execute("DELETE FROM manifest")
        writer.commit()
        for suffix in ("", "-wal", "-shm"):
            shutil.copyfile(str(staging)+suffix, str(book)+suffix)
    with pytest.raises(ValueError):
        gate.check_native(root)


def test_stopped_market_requires_writer_exit_and_keeps_last_committed_order(tmp_path):
    root, _, book = make_pair(tmp_path)
    script = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
db.execute('CREATE TABLE market_orders (order_id INTEGER PRIMARY KEY, amount INTEGER)')
db.execute('INSERT INTO market_orders VALUES(1, 200)')
db.commit()
db.execute('BEGIN IMMEDIATE')
print('ready', flush=True)
sys.stdin.readline()
os._exit(7)
"""
    proc = subprocess.Popen([sys.executable, "-I", "-B", "-c", script, str(book)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "ready"
        with pytest.raises(ValueError, match="open in another process"):
            gate.check_native(root)
    finally:
        proc.communicate("exit\n", timeout=10)
    assert proc.returncode == 7
    before = contents(root)
    pair = gate.check_native(root)
    assert gate._private_market(pair.book)
    assert gate.before_market(root, pair) == pair
    assert contents(root) == before
    with closing(sqlite3.connect(book)) as db:
        assert db.execute("SELECT * FROM market_orders").fetchall() == [(1, 200)]
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]


def test_managed_market_build_can_touch_only_index_time(tmp_path):
    root, game, _ = make_pair(tmp_path)
    readonly(game)
    before = gate.check_native(root)
    index = Path(str(game)+"-shm")
    t = index.stat().st_mtime_ns + 2_000_000_000
    os.utime(index, ns=(t, t))
    with pytest.raises(ValueError):
        gate.before_market(root, before)
    changed = gate.check_native(root)
    old = before.game
    folders, markers, hashes = old[-1]
    # Some hosts update ctime in addition to mtime. The Windows build
    # exception binds birthtime and intentionally permits only the latter.
    simulated = list(markers)
    simulated[2] = (*markers[2][:3], t, *markers[2][4:])
    refreshed = (*old[:5], (folders, tuple(simulated), hashes))
    assert gate._same_game_after_build(old, refreshed)
    assert not gate._same_game_after_build(old, (*old[:5], (folders, tuple(simulated), (*hashes[:2], b"changed", None))))
    assert not gate._same_game_after_build(old, (*old[:5], (folders, (None, *markers[1:]), hashes)))
    if os.name == "nt":
        assert gate._same_game_after_build(old, changed.game)


def test_selected_empty_folder_and_cancel_keep_user_folder(tmp_path):
    base = tmp_path / "Games"
    dest = base / "server"
    dest.mkdir(parents=True)
    assert suggested_folder(base, "EveJS-LU") == base / "EveJS-LU"
    assert suggested_folder(dest, "EveJS-LU") == dest
    expected = empty_folder(dest)
    work = base / "staging"
    source = work / "files"
    source.mkdir(parents=True)
    (source / "config").mkdir()
    (source / "config/file").write_text("controlled")
    artifact = InstallArtifact.capture(source, dest, restore_empty=True)
    with publish_name(dest, expected):
        _publish_new(source, dest, _stage_identity(work))
    artifact.remove()
    assert dest.is_dir() and not list(dest.iterdir())


@pytest.mark.parametrize("event", ["unlock", "permanent", "cancel", "collision", "replace", "unrelated"])
def test_busy_windows_publish_never_overwrites_or_adopts_another_folder(tmp_path, monkeypatch, event):
    from threading import Event
    from src.core import lu_installation as install
    stage = tmp_path / "work" / "new"
    dest = tmp_path / "server"
    stage.mkdir(parents=True)
    dest.mkdir()
    (stage / "game").write_text("mine")
    attempts, delays = [], []
    cancel = Event()
    rename = Path.rename

    def blocked(path, target):
        assert path == stage and target == dest
        attempts.append(1)
        if event == "unlock" and len(attempts) == 3:
            return rename(path, target)
        error = PermissionError("scanner")
        error.winerror = 87 if event == "unrelated" else 5
        raise error

    def wait(delay):
        delays.append(delay)
        if event == "cancel":
            cancel.set()
        if event == "collision":
            dest.mkdir()
            (dest / "user").write_text("keep")
        if event == "replace":
            rename(stage, stage.with_name("old"))
            stage.mkdir()
            (stage / "user").write_text("keep")

    monkeypatch.setattr(Path, "rename", blocked)
    monkeypatch.setattr(install.time, "sleep", wait)

    def publish():
        with publish_name(dest, empty_folder(dest)):
            install._windows_publish(stage, dest, cancel)

    if event == "unlock":
        publish()
        assert (dest / "game").read_text() == "mine" and len(attempts) == 3
    else:
        expected = {"cancel": install.InstallCancelled, "collision": ValueError,
                    "replace": install._StagingChanged}.get(event, PermissionError)
        with pytest.raises(expected):
            publish()
        assert len(attempts) == (5 if event == "permanent" else 1)
        assert dest.is_dir()
        if event == "collision":
            assert (dest / "user").read_text() == "keep"
        else:
            assert not list(dest.iterdir())
        if event == "replace":
            assert (stage / "user").read_text() == "keep"
    assert sum(delays) < 1 and (event != "unrelated" or not delays)


@pytest.mark.skipif(os.name != "nt", reason="Windows handle and junction identity")
def test_windows_copy_verifies_folder_even_if_path_stat_lacks_id(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from src.core import lu_installation as install
    from src.core.platform import create_directory_link, remove_directory_link

    parent = tmp_path / "Games" / "Living Universe"
    stage = parent / ".lu-client-qa" / "client"
    stage.mkdir(parents=True)
    target = parent / "EveJS-LU-Client"
    target.mkdir()
    cache = parent / "ResFiles"
    cache.mkdir()
    original = Path.lstat

    def missing_id(path):
        info = original(path)
        if path in (stage, stage.parent, parent, target):
            return SimpleNamespace(st_mode=info.st_mode, st_ino=0, st_file_attributes=info.st_file_attributes)
        return info

    monkeypatch.setattr(Path, "lstat", missing_id)
    empty = empty_folder(target)
    before = install._publication_identity(stage, target)
    (stage / "tq").mkdir()
    create_directory_link(cache, stage / "ResFiles")
    try:
        with publish_name(target, empty):
            install._windows_publish(stage, target, None, before=before)
        assert (target / "ResFiles").samefile(cache)
        assert (target / "tq").is_dir()
        with pytest.raises(install._StagingChanged):
            install._publication_identity(target / "ResFiles", stage)
    finally:
        for path in (stage, target):
            if os.path.lexists(path / "ResFiles"):
                remove_directory_link(path / "ResFiles")


@pytest.mark.parametrize("event", ["transient", "replaced", "cancel", "unknown", "permanent"])
def test_windows_identity_read_retry_never_adopts_another_folder(tmp_path, monkeypatch, event):
    from threading import Event
    from types import SimpleNamespace
    from src.core import lu_installation as install

    source = tmp_path / "work" / "client"
    source.mkdir(parents=True)
    target = tmp_path / "EveJS-LU-Client"
    before = install._publication_identity(source, target)
    reader = install._directory_info
    cancel = Event()
    delays = []

    def read(path):
        if event == "unknown":
            return SimpleNamespace(st_mode=source.stat().st_mode, st_ino=0)
        if not delays or event == "permanent":
            error = PermissionError("scanner")
            error.winerror = 32
            raise error
        return reader(path)

    def retry(delay):
        delays.append(delay)
        if event == "replaced":
            source.rename(source.with_name("old"))
            source.mkdir()
            (source / "keep").touch()
        if event == "cancel":
            cancel.set()

    monkeypatch.setattr(install, "_directory_info", read)
    monkeypatch.setattr(install.time, "sleep", retry)
    if event == "transient":
        install._windows_publish(source, target, cancel, before=before)
        assert target.is_dir() and len(delays) == 1
    else:
        with pytest.raises(install.InstallCancelled if event == "cancel" else install._StagingChanged):
            install._windows_publish(source, target, cancel, before=before)
        assert source.is_dir() and not target.exists()
        if event == "replaced":
            assert (source / "keep").exists()
    assert sum(delays) < 1


def test_folder_collision_never_adopted(tmp_path):
    target = tmp_path / "server"
    planned = empty_folder(target)
    target.mkdir()
    with pytest.raises(ValueError):
        check_folder(target, planned)
    empty = empty_folder(target)
    (target / ".mine").write_text("keep")
    with pytest.raises(ValueError), publish_name(target, empty):
        pytest.fail("raw destination reused")
    assert (target / ".mine").read_text() == "keep"


def test_failed_publish_restores_preselected_directory(tmp_path):
    target = tmp_path / "New"
    target.mkdir()
    with pytest.raises(RuntimeError), publish_name(target, empty_folder(target)):
        raise RuntimeError("cancelled")
    assert target.is_dir() and not list(target.iterdir())


def test_external_copy_tool_details(monkeypatch, tmp_path):
    from src.core import client_copy as copy
    def fail(*args, **kw):
        assert kw['stdin'] == subprocess.DEVNULL
        assert 'PYTHONHOME' not in kw['env'] and 'PYTHONPATH' not in kw['env']
        raise subprocess.CalledProcessError(2, args[0], stderr=b"preflight\nClient build does not match\n")
    monkeypatch.setattr(shutil, 'which', lambda *a, **k: sys.executable)
    monkeypatch.setattr(subprocess, 'run', fail)
    with pytest.raises(ValueError, match="Linux client check.*Client build does not match"):
        copy._client_tool('Linux client check', ['python3'], tmp_path, 15)


def test_empty_index_implementation_matches_container():
    import base64, inspect, re, zlib
    from src.core.lu_stopped_volume import _PROGRAM
    payload = zlib.decompress(base64.b85decode(re.search(rb"b'([^']{500,})'", _PROGRAM)[1])).decode()
    from src.core import lu_playthrough_gate as native
    assert inspect.getsource(native._policy_tables).strip() in payload
    assert inspect.getsource(offline.check_idle_index).strip() in payload
    assert 'check_idle_index(stream.read(100), database.read(100))' in payload
    assert "market_family=_family(market)" in payload
    prior = ("f"*64, "recorded-attempt", "f"*64, "f"*64+"."+"e"*64)
    prefix = ("NONCE=%r\nACTIVE=False\nPRIOR=%r\n" % ("a"*32, prior)).encode("ascii")
    assert len(_PROGRAM) + len(prefix) <= 16 * 1024
    compile(prefix + _PROGRAM, 'docker-stdin', 'exec')
    compile(payload, 'stopped-volume-reader', 'exec')


def test_failed_scan_marks_the_actual_step(qapp):
    from src.widgets.client_copy_scan import ClientCopyScan
    from src.core.client_copy import ClientCopyStage
    scan = ClientCopyScan(None)
    scan.begin()
    scan.update_progress(ClientCopyStage.VERIFY, 25, 25)
    scan.finish(False)
    assert scan._rows[-1][-1].text() == "Stopped"
    scan.begin()
    scan.finish(True)
    assert scan._rows[-1][-1].text() == "Verified"
    scan.close()


def test_single_error_dialog_leaves_other_logs_visible(qapp):
    from PyQt6.QtCore import QObject, pyqtSignal
    from error_sources import LauncherLog
    class Sink(QObject):
        logged = pyqtSignal(str)
    sink = Sink()
    seen = []
    sink.logged.connect(seen.append)
    handler = LauncherLog(sink)
    record = logging.LogRecord("src.app", logging.ERROR, __file__, 1, "setup problem", (), None)
    record.launcher_dialog_shown = True
    handler.emit(record)
    assert not seen
    record.launcher_dialog_shown = False
    handler.emit(record)
    assert len(seen) == 1
