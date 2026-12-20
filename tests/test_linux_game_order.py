"""Exercise the Linux Game shutdown and handoff contracts without live services."""
import json
import os
from pathlib import Path
import signal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.core import linux_process, linux_supervisor as supervisor, runtime_handoff_linux as handoff


@pytest.fixture
def game(monkeypatch):
    child = supervisor.SupervisedServiceProcess.__new__(supervisor.SupervisedServiceProcess)
    child.pid = 222
    child.started = "700"
    child.descriptor = dict(supervisorPid=111, pid=222, started="700", uid=500, image="/bin/node")
    child.returncode = None
    child.shared_store_game = True
    child._query = Mock(return_value={"code": None})
    monkeypatch.setitem(linux_process._OWNED, child.pid, child)

    # Field 22 is the start time. A comm field may itself contain parentheses.
    proc = Mock()
    proc.__truediv__ = Mock(return_value=proc)
    proc.read_text.return_value = "222 (node (Game)) S 111 222 222 " + "0 " * 15 + "700"
    proc.stat.return_value.st_uid = 500
    monkeypatch.setattr(supervisor, "Path", Mock(return_value=proc))
    monkeypatch.setattr(supervisor, "os", SimpleNamespace(
        pidfd_open=Mock(return_value=88), close=Mock(), readlink=Mock(return_value="/bin/node")))
    monkeypatch.setattr(supervisor, "signal", SimpleNamespace(
        SIGINT=signal.SIGINT, SIGTERM=signal.SIGTERM, SIGKILL=9, pidfd_send_signal=Mock()))
    return child


@pytest.mark.parametrize("value", [signal.SIGINT, signal.SIGTERM])
def test_shared_store_interrupt_is_delivered_only_to_game_leader(game, value):
    assert linux_process.signal_owned_service(game.pid, value)
    game._query.assert_called_once_with("status")
    supervisor.os.pidfd_open.assert_called_once_with(game.pid)
    supervisor.signal.pidfd_send_signal.assert_called_once_with(88, value)
    supervisor.os.close.assert_called_once_with(88)
    assert game.poll() is None  # Only the supervisor can confirm the whole group exited.


@pytest.mark.parametrize("fault", ["start", "uid", "image", "parent", "pgid", "session", "supervisor"])
def test_identity_change_never_falls_back_to_group_interrupt(game, fault):
    proc = supervisor.Path.return_value
    if fault == "start":
        game.started = "701"
    elif fault == "uid":
        proc.stat.return_value.st_uid = 501
    elif fault == "image":
        supervisor.os.readlink.return_value = "/bin/other"
    elif fault == "supervisor":
        game._query.side_effect = OSError("lost supervisor")
    else:
        fields = proc.read_text.return_value.rsplit(")", 1)[1].split()
        fields[{"parent": 1, "pgid": 2, "session": 3}[fault]] = "333"
        proc.read_text.return_value = "222 (node) " + " ".join(fields)
    with pytest.raises(OSError):
        linux_process.signal_owned_service(game.pid, signal.SIGINT)
    supervisor.signal.pidfd_send_signal.assert_not_called()
    game._query.assert_called_once_with("status")
    assert supervisor.os.close.call_count == int(fault != "supervisor")


def test_exiting_game_during_interrupt_still_waits_on_group(game):
    supervisor.signal.pidfd_send_signal.side_effect = ProcessLookupError()
    assert linux_process.signal_owned_service(game.pid, signal.SIGINT)
    assert [a.args for a in game._query.call_args_list] == [("status",), ("status",)]
    supervisor.os.close.assert_called_once_with(88)
    assert game.poll() is None


@pytest.mark.parametrize("shared,value", [(False, signal.SIGINT), (False, signal.SIGTERM), (True, 9)])
def test_market_legacy_and_forced_shutdown_retain_group_control(game, shared, value):
    game.shared_store_game = shared
    assert linux_process.signal_owned_service(game.pid, value)
    game._query.assert_called_once_with("signal", signal=int(value))
    supervisor.os.pidfd_open.assert_not_called()


@pytest.mark.parametrize("version,expected", [("261130.2", True), ("261125.3", True), ("261115.2", False)])
def test_legacy_handoff_checks_bound_game_metadata(tmp_path, version, expected):
    (tmp_path / "package.json").write_text(json.dumps({"version": version}))
    old = {"supervisor": {"image": "/usr/bin/node"}}
    assert handoff._game_stop_policy(old, tmp_path) is expected
    assert handoff._game_stop_policy(dict(old, shared_store_game=not expected), tmp_path) is not expected


def test_missing_old_metadata_protects_node_only(tmp_path):
    root = tmp_path / "missing"
    assert handoff._game_stop_policy({"supervisor": {"image": "/opt/node/bin/node"}}, root)
    assert not handoff._game_stop_policy({"supervisor": {"image": "/usr/bin/python3"}}, root)
    with pytest.raises(ValueError):
        handoff._game_stop_policy({"shared_store_game": "false"}, root)


def test_handoff_keeps_game_policy_and_mod_receipt_separate(game, tmp_path, monkeypatch):
    from src.core import runtime_handoff as runtime
    checkpoint = tmp_path / "handoff.bin"
    monkeypatch.setattr(runtime, "checkpoint_path", lambda _: checkpoint)
    monkeypatch.setattr(handoff, "_identity", lambda _: {"pid": 555})
    monkeypatch.setattr(handoff, "_running", lambda _: False)
    # Simulate the transport only. Exercise the production record and ownership paths.
    monkeypatch.setattr(handoff, "_protect", lambda data: data)
    monkeypatch.setattr(handoff, "_unprotect", json.loads)
    if os.name == "nt":
        def publish(source, destination, **_):
            with destination.open("xb") as file:
                file.write(Path(source).read_bytes())
        monkeypatch.setattr(os, "link", publish)
    cfg = {"evejs_root": str(tmp_path), "runtime_backend": "native"}
    exe = tmp_path / "launcher"
    owner = SimpleNamespace(_cfg=cfg, _server_proc=game)
    assert handoff.prepare(owner, exe)
    saved = json.loads(checkpoint.read_bytes())["records"][0]
    assert saved["shared_store_game"] is True and saved["receipt"] is None
    recovered = SimpleNamespace(_cfg=cfg)
    game.shared_store_game = False
    monkeypatch.setattr(handoff, "SupervisedServiceProcess", lambda descriptor: game)
    if os.name == "nt":
        # Windows has neither Unix permission bits nor geteuid.
        original = Path.stat
        def private(path, *args, **kwargs):
            if path == checkpoint:
                return SimpleNamespace(st_uid=0, st_mode=0o100600)
            return original(path, *args, **kwargs)
        monkeypatch.setattr(Path, "stat", private)
        monkeypatch.setattr(os, "getuid", lambda: 0, raising=False)
    assert handoff.resume(recovered, exe).game
    assert recovered._server_proc is game and game.shared_store_game
    assert linux_process.signal_owned_service(game.pid, signal.SIGINT)
    supervisor.signal.pidfd_send_signal.assert_called_once_with(88, signal.SIGINT)
