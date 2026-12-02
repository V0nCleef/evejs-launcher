import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from src.core import client_sessions
from src.core.process_tracker import ProcessTracker


_OWNER = """
import json, os, subprocess, sys
from pathlib import Path
from src import config
from src.core.client_sessions import ClientSessions, _capture
from src.core.host import IS_LINUX
from src.core.process_tracker import ProcessTracker

directory = Path(sys.argv[1])
config.CONFIG_DIR = directory
cfg = json.loads(sys.argv[2])
tracker = ProcessTracker()
with (directory / "clients.log").open("wb") as stream:
    for seat in (1, 2):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                                   stdin=subprocess.DEVNULL, stdout=stream, stderr=stream,
                                   start_new_session=IS_LINUX)
        if IS_LINUX:
            from src.core.linux_client_identity import PinnedClientProcess, _boot, _identity
            process = PinnedClientProcess({"schema": 1, "boot": _boot(), "uid": os.getuid(),
                                           "processes": [_identity(process.pid)]})
        tracker.add(f"account{seat}", "Same Name", process).character_id = 100 + seat
ClientSessions().save(tracker, cfg)
print(json.dumps([{"pid": client.pid, "process": _capture(client.process)} for client in tracker.running]))
"""


def _wait_for_exit(process):
    stop = time.monotonic() + 6
    while process.poll() is None and time.monotonic() < stop:
        time.sleep(0.05)
    return process.poll() is not None


def test_fresh_launcher_process_reattaches_clients_and_closes_only_the_selected_one(tmp_path, monkeypatch):
    monkeypatch.setattr(client_sessions.config, "CONFIG_DIR", tmp_path)
    world = tmp_path / "World"
    world.mkdir()
    cfg = {"evejs_root": str(world), "active_installation_profile": "first"}
    result = subprocess.run([sys.executable, "-c", _OWNER, str(tmp_path), json.dumps(cfg)],
                            check=True, capture_output=True, text=True, timeout=15)
    receipts = json.loads(result.stdout)
    pids = [record["pid"] for record in receipts]
    sessions = client_sessions.ClientSessions()
    tracker = ProcessTracker()
    try:
        assert sessions.restore(tracker, cfg | {"active_installation_profile": "other"}) == 0
        assert sessions.restore(tracker, cfg) == 2
        first = tracker.client_for_character("account1", 101, "Renamed display")
        second = tracker.client_for_character("account2", 102, "Same Name")
        assert [first.pid, second.pid] == pids
        assert tracker.client_for_character("account1", 102, "Same Name") is None
        assert tracker.kill(first.pid)
        assert _wait_for_exit(first.process)
        assert second.is_running
        assert tracker.prune_dead() == 1
        sessions.save(tracker, cfg)
        assert tracker.running_count == 1
        assert client_sessions.ClientSessions().restore(ProcessTracker(), cfg) == 0
    finally:
        for record in receipts:
            try:
                process = client_sessions._reconnect(record, cfg)
            except (OSError, ValueError):
                continue
            process.terminate()
            _wait_for_exit(process)
        tracker.prune_dead()
        sessions.save(tracker, cfg)


def test_corrupt_record_is_read_only_and_presents_no_client(tmp_path, monkeypatch):
    monkeypatch.setattr(client_sessions.config, "CONFIG_DIR", tmp_path)
    cfg = {"evejs_root": str(tmp_path)}
    path = client_sessions._session_file(client_sessions._context(cfg))
    path.parent.mkdir(mode=0o700)
    path.write_bytes(b"corrupted")
    if os.name != "nt":
        path.chmod(0o600)
    tracker = ProcessTracker()
    assert client_sessions.ClientSessions().restore(tracker, cfg) == 0
    assert tracker.running_count == 0
    assert path.read_bytes() == b"corrupted"


def test_close_character_rechecks_the_exact_client_after_confirmation(monkeypatch):
    from src.app import MainWindow, QMessageBox

    tracker = ProcessTracker()
    stopped = []
    def fake(pid):
        return SimpleNamespace(pid=pid, poll=lambda: None, terminate=lambda: stopped.append(pid))

    tracker.add("account", "Pilot", fake(11)).character_id = 101
    tracker.add("second", "Pilot", fake(12)).character_id = 102
    owner = SimpleNamespace(_tracker=tracker, _update_allows_mutation=lambda: True, _prune_and_update=lambda: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    MainWindow._close_character_client(owner, "account", "Pilot", 101)
    assert stopped == [11]

    def replace_before_confirming(*_):
        tracker.remove(11)
        tracker.add("account", "Pilot", fake(13)).character_id = 101
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QMessageBox, "question", replace_before_confirming)
    MainWindow._close_character_client(owner, "account", "Pilot", 101)
    assert stopped == [11]
