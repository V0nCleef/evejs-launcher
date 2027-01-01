"""One-click LU orchestration with actual registry writes and offline downloads."""
from hashlib import sha256
from io import BytesIO
import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src import config
from src.core import installation_profiles as profiles
from src.core import lu_batch as batch, lu_native_upgrade as native, lu_native_trial as trial
from src.core import lu_docker_upgrade as docker, lu_installation, public_lu_release as feed


def world(root, new=False):
    (root / "config").mkdir(parents=True)
    eve = "261223.2" if new else "261130.2"
    (root / "config/version.json").write_text(json.dumps(dict(evejsVersion=eve)))
    (root / "config/lu-version.json").write_text(json.dumps(dict(
        format=1, luRelease="261229.3" if new else "261223.1", bundle=33 if new else 32,
        commit=("b" if new else "a")*40, evejsVersion=eve, worldDataLevel=2 if new else 1)))
    return str(root)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    monkeypatch.setattr(config, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(config, "CONFIG_FILE", cfg_dir / "config.json")
    monkeypatch.setattr(lu_installation, "setup_busy_ports", lambda: [])
    cfg = profiles.ensure_profiles({**config.DEFAULT_CONFIG, "installation_kind": "living_universe",
        "evejs_root": world(tmp_path / "one"), "client_path": str(tmp_path / "client")})
    cfg = profiles.add_profile(cfg, "Two", dict(installation_kind="living_universe",
        evejs_root=world(tmp_path / "two"), client_path=str(tmp_path / "client2"),
        docker_control_policy="managed", runtime_backend="docker_compose", docker_project_name="two"))
    cfg = profiles.add_profile(cfg, "Classic", dict(evejs_root=str(tmp_path / "classic")))
    config.save(cfg)
    cfg = config.load()
    data = b"LU" * 300000
    name = "LU-261229.3.tar.zst"
    release = feed.Release("261229.3", name, "b"*40, sha256(data).hexdigest(),
                           len(data), f"{feed.WEB}/releases/download/v261229.3/{name}")
    fetch = Mock(side_effect=lambda url: BytesIO(data))
    monkeypatch.setattr(feed, "update_target", lambda: release)
    monkeypatch.setattr(feed, "response", fetch)
    monkeypatch.setattr(trial, "finish_pending", Mock())
    monkeypatch.setattr(trial, "verify", Mock())
    paths = []
    def upgrade(root, settings, archive, offer, progress, cancel, **kw):
        assert archive.read_bytes() == data
        paths.append(archive)
        change = dict(evejs_root=world(root.with_name(root.name + "-new"), True))
        if kw:
            kw["confirm_selection"]()
            change.update(docker_project_name="updated", lu_docker_previous_root=str(root))
            kw["activate"](change)()
        else:
            change.update(runtime_backend="native", game_port=26001)
        return change
    monkeypatch.setattr(native, "upgrade", upgrade)
    monkeypatch.setattr(docker, "upgrade", upgrade)
    task = batch.Batch(cfg, Mock())
    progress = Mock()
    cancel = Event()
    offer, rows = task.check(progress, cancel)
    assert len(rows) == 2 and not any(row.blocked for row in rows), rows
    return SimpleNamespace(**locals())


def submit(lab, choices=(0, 1)):
    return lab.task.run([lab.rows[i].id for i in choices], lab.offer, lab.progress, lab.cancel)


def test_current_native_first_start_can_resume_without_downloading_again(lab, monkeypatch):
    assert set(submit(lab, (0,)).values()) == {"Updated and verified"}
    from pathlib import Path
    settings = config.load()
    pending = Path(settings["evejs_root"]) / "_local/lu-update/world-upgrade-pending.json"
    pending.parent.mkdir(parents=True)
    pending.write_text("{}")
    status = Mock(pending_backup="before-upgrade")
    tool = Mock()
    tool.status.return_value = status
    monkeypatch.setattr(trial, "_checked_tool", lambda *args: tool)
    task = batch.Batch(settings, Mock())
    offer, rows = task.check(lab.progress, lab.cancel)
    assert not rows[0].blocked and "First start pending" in rows[0].version
    trial.finish_pending.reset_mock()
    trial.finish_pending.side_effect = lambda *args: setattr(status, "pending_backup", None)
    results = task.run([rows[0].id], offer, lab.progress, lab.cancel)
    assert results == {rows[0].id: "Updated and verified"}
    trial.finish_pending.assert_called_once()
    lab.fetch.assert_called_once()
    assert pending.exists()
    assert batch.Batch(settings, Mock()).check(lab.progress, lab.cancel)[1][0].blocked == "Up to date"


def test_one_download_two_backends_durable_selection_and_rollback(lab, monkeypatch):
    assert set(submit(lab).values()) == {"Updated and verified"}
    lab.fetch.assert_called_once()
    lab.task.prepare.assert_called_once()
    trial.verify.assert_called_once()
    assert lab.paths[0] == lab.paths[1] and not lab.paths[0].exists()
    cfg = config.load()
    assert cfg["active_installation_profile"] == "default"
    assert cfg["game_port"] == 26001 and cfg["evejs_root"].endswith("one-new")
    assert cfg["installation_profiles"][2] == lab.cfg["installation_profiles"][2]
    assert batch._entry(cfg, lab.rows[1].id)["docker_project_name"] == "updated"
    assert batch.rollback_available(cfg)
    assert all(r.blocked == "Up to date" for r in lab.task.check(lab.progress, lab.cancel)[1])
    for name in ("lu_client_guard.check_start", "lu_numbered_receipt.verify_managed", "lu_playthrough_gate.check_native"):
        monkeypatch.setattr("src.core." + name, Mock())
    restored = batch.restore_native(cfg)
    assert not batch.rollback_available(restored)
    assert restored["evejs_root"] == lab.cfg["evejs_root"]
    assert restored["installation_profiles"][1:] == cfg["installation_profiles"][1:]
    assert (lab.tmp_path / "one-new").is_dir()


def test_only_inactive_selection_changes(lab):
    assert list(submit(lab, (1,)).values()) == ["Updated and verified"]
    trial.verify.assert_not_called()
    assert config.load()["evejs_root"] == lab.cfg["evejs_root"]


@pytest.mark.parametrize("active", [0, 1])
def test_moves_only_selected_shared_sources_and_restores_current_choice(lab, monkeypatch, active):
    cfg = config.load()
    before = []
    for i, row in enumerate(lab.rows):
        settings = batch._entry(cfg, row.id)
        source = dict(username=f"pilot{i}", account_id=10 + i, character_id=20 + i,
                      evejs_root=settings["evejs_root"])
        settings.update(client_settings_mode="shared", shared_settings_source=source)
        before.append(source)
    cfg = profiles.select_profile(profiles.ensure_profiles(cfg), lab.rows[active].id)
    config.save(cfg)
    lab.task = batch.Batch(config.load(), Mock())
    lab.offer, lab.rows = lab.task.check(lab.progress, lab.cancel)
    assert set(submit(lab).values()) == {"Updated and verified"}
    moved = config.load()
    assert moved["active_installation_profile"] == lab.rows[active].id
    assert moved["installation_profiles"][2] == cfg["installation_profiles"][2]
    for row, source in zip(lab.rows, before):
        settings = batch._entry(moved, row.id)
        assert settings["shared_settings_source"] == {**source, "evejs_root": source["evejs_root"] + "-new"}
    assert moved["shared_settings_source"] == batch._entry(moved, lab.rows[active].id)["shared_settings_source"]

    # A player may choose a new template after migrating. Rollback keeps that choice.
    current = profiles.select_profile(moved, lab.rows[0].id)
    replacement = dict(username="newpilot", account_id=51, character_id=71, evejs_root=current["evejs_root"])
    current["shared_settings_source"] = replacement
    config.save(current)
    for name in ("lu_client_guard.check_start", "lu_numbered_receipt.verify_managed", "lu_playthrough_gate.check_native"):
        monkeypatch.setattr("src.core." + name, Mock())
    restored = batch.restore_native(config.load())
    assert restored["shared_settings_source"] == {**replacement, "evejs_root": before[0]["evejs_root"]}
    assert restored["installation_profiles"][1:] == moved["installation_profiles"][1:]


def test_inactive_move_does_not_rebind_matching_active_pilot(lab):
    cfg = config.load()
    for row in lab.rows:
        settings = batch._entry(cfg, row.id)
        settings.update(client_settings_mode="shared", shared_settings_source=dict(
            username="pilot", account_id=10, character_id=20, evejs_root=settings["evejs_root"]))
    config.save(profiles.ensure_profiles(cfg))
    initial = config.load()
    inactive = lab.rows[1].id
    target = world(lab.tmp_path / "docker-copy", True)
    moved = batch._persist(initial, inactive, {"evejs_root": target})
    assert moved["shared_settings_source"] == initial["shared_settings_source"]
    assert moved["installation_profiles"][0] == initial["installation_profiles"][0]
    assert batch._entry(moved, inactive)["shared_settings_source"]["evejs_root"] == target


@pytest.mark.parametrize("index", [0, 1])
def test_updater_cannot_supply_a_shared_source(lab, index):
    with pytest.raises(ValueError, match="unrelated settings"):
        batch._persist(lab.cfg, lab.rows[index].id, {"shared_settings_source": {}})
    assert config.load() == lab.cfg


def test_failed_first_start_never_activates_or_runs_next_world(lab):
    trial.verify.side_effect = ValueError("No readiness")
    result = submit(lab)
    assert "No readiness" in result["default"]
    assert "Skipped" in result[lab.rows[1].id]
    assert config.load() == lab.cfg
    assert len(lab.paths) == 1


def test_registration_change_during_job_keeps_new_settings(lab):
    lab.task.prepare.side_effect = lambda *_: config.save(profiles.rename_profile(lab.cfg, "default", "Edited"))
    assert "settings changed" in submit(lab)["default"]
    assert not lab.paths and config.load()["installation_profiles"][0]["name"] == "Edited"


def test_reject_duplicate_and_unapproved_ids(lab):
    for ids in ([], ["default", "default"], [lab.cfg["installation_profiles"][2]["id"]]):
        with pytest.raises(ValueError):
            lab.task.run(ids, lab.offer, lab.progress, lab.cancel)
    lab.fetch.assert_not_called()


def test_cancel_download_cleans_partial_and_never_stops_game(lab, monkeypatch):
    work = batch.ReviewWorkspace()
    monkeypatch.setattr(batch, "ReviewWorkspace", lambda: work)
    lab.progress.side_effect = lambda *args: lab.cancel.set() if len(args) == 3 else None
    assert set(submit(lab).values()) == {"Cancelled safely"}
    assert not work.path.exists()
    lab.task.prepare.assert_not_called()


def test_invalid_checksum_cannot_trigger_shutdown(lab):
    lab.fetch.side_effect = lambda url: BytesIO(b"0"*len(lab.data))
    with pytest.raises(ValueError, match="checksum"):
        submit(lab)
    lab.task.prepare.assert_not_called()


def test_pending_first_start_must_be_verified_and_same_backup(tmp_path):
    tool = object.__new__(trial.LUWorldUpdater)
    tool.root = tmp_path
    tool.status = Mock()
    tool._run = Mock(return_value="")
    status = SimpleNamespace(unfinished=False, pending_backup="a", can_confirm=False, startup_message="Waiting")
    tool.status.return_value = status
    with pytest.raises(ValueError, match="Waiting"):
        trial._confirm(tool, "a", Mock())
    status.can_confirm = True
    with pytest.raises(ValueError, match="changed"):
        trial._confirm(tool, "b", Mock())
    tool._run.assert_not_called()
    tool.status.reset_mock()
    tool.status.side_effect = [status, SimpleNamespace(unfinished=False, pending_backup=None)]
    messages = []
    trial._confirm(tool, "a", messages.append)
    tool._run.assert_called_once_with(tmp_path, "confirm-update")
    assert tool.status.call_count == 2  # One full roster audit before, one final status afterward.
    assert len(messages) == 2


@pytest.mark.parametrize("pending,unfinished,expected,raises", [
    (None, False, None, False), (None, False, "a", False), (None, True, "a", True),
    ("a", True, "a", True), ("a", False, None, True), ("other", False, "a", True),
])
def test_trial_never_confirms_missing_changed_or_interrupted_backup(tmp_path, pending, unfinished, expected, raises):
    tool = object.__new__(trial.LUWorldUpdater)
    tool.root = tmp_path
    tool.status = Mock(return_value=SimpleNamespace(unfinished=unfinished, pending_backup=pending, can_confirm=True))
    tool._run = Mock()
    if raises:
        with pytest.raises(ValueError, match="changed"):
            trial._confirm(tool, expected, Mock())
    else:
        trial._confirm(tool, expected, Mock())
    tool._run.assert_not_called()
    tool.status.assert_called_once_with()


def test_confirmation_manual_review_and_postcheck_still_required(tmp_path):
    tool = object.__new__(trial.LUWorldUpdater)
    tool.root = tmp_path
    tool._run = Mock(return_value="")
    tool.status = Mock(return_value=SimpleNamespace(unfinished=False, pending_backup="a", can_confirm=True))
    with pytest.raises(ValueError, match="verdict changed"):
        tool.confirm("other")
    tool._run.assert_not_called()
    with pytest.raises(ValueError, match="not finished"):
        trial._confirm(tool, "a", Mock())
    tool._run.assert_called_once_with(tmp_path, "confirm-update")


def test_native_moved_world_requires_its_own_witness(tmp_path, monkeypatch):
    from src.core import lu_world_update as update
    tool = object.__new__(update.LUWorldUpdater)
    tool.root = tmp_path
    assert tool.moved_world_ready()
    markers = tmp_path / "_local/lu-update"
    markers.mkdir(parents=True)
    (markers / "world-upgrade-pending.json").write_text("{}")
    assert not tool.moved_world_ready()
    (markers / "world-upgrade-ready.json").write_text("{}")
    game = tmp_path / "_local/gameStore/gamestore.sqlite"
    module = tmp_path / "tools/lu-update/worldReadiness.js"
    for path in (game, module):
        path.parent.mkdir(parents=True)
        path.touch()
    monkeypatch.setattr(tool, "_node", lambda: "node")
    monkeypatch.setattr(update.shutil, "which", lambda *args, **kwargs: "node")
    run = Mock(return_value=SimpleNamespace(returncode=1))
    monkeypatch.setattr(update.subprocess, "run", run)
    with pytest.raises(ValueError, match="population"):
        tool.moved_world_ready()
    assert run.call_args.args[0][-2:] == [str(module), str(game)]
    assert run.call_args.kwargs["cwd"] == tmp_path
    run.return_value.returncode = 0
    assert tool.moved_world_ready()


def test_docker_migration_carries_only_explicit_overrides(tmp_path):
    from src.core.lu_upgrade_sandbox import carry_docker
    old, new = tmp_path / "old", tmp_path / "new"
    for path, speed in ((old, 2.5), (new, 1)):
        (path / "config").mkdir(parents=True)
        (path / "config/gameplay.json").write_text(json.dumps({
            "skills": {"skillTrainingSpeed": speed}, "other": path.name}))
    carry_docker(old, new)
    assert json.loads((new / "config/gameplay.json").read_text()) == {
        "skills": {"skillTrainingSpeed": 2.5}, "other": "new"}
    assert json.loads((old / "config/gameplay.json").read_text())["other"] == "old"


@pytest.mark.parametrize("backend", ["native", "docker_compose"])
def test_real_dialog_routes_shutdown_and_publication_on_correct_threads(lab, qapp, backend):
    import time
    import threading
    from PyQt6.QtWidgets import QWidget
    from PyQt6.QtTest import QTest
    from src.ui.lu_batch_controller import BatchController

    def wait_until(predicate):
        deadline = time.monotonic() + 10
        while not predicate():
            QTest.qWait(20)
            assert time.monotonic() < deadline

    window = QWidget()
    cfg = lab.cfg
    if backend == "docker_compose":
        cfg = profiles.select_profile(cfg, lab.rows[1].id)
        config.save(cfg)
    window._cfg = config.load()
    window._docker_mode = lambda: backend == "docker_compose"
    window._docker_managed = lambda: True
    window._close_in_progress = False
    window._data_load_active = window._lifecycle_active = lambda: False
    for name in ("_on_settings_saved", "_settings_page", "_installation_bar", "_lu_page",
                 "_refresh_characters", "_switch_page", "_refresh_lu_home", "_cancel_data_loads"):
        setattr(window, name, Mock())
    window._service_reachability = (True, True)
    window._server_proc = window._market_proc = SimpleNamespace(poll=lambda: None)
    requested = []
    def stop(*args, **kwargs):
        assert threading.current_thread() is threading.main_thread()
        requested.append(kwargs)
        window._service_reachability = (False, False)
        window._server_proc = window._market_proc = None
        kwargs["on_complete"](*([True] if args else []))
        return True
    window._begin_docker_lifecycle = window._run_stop_sequence = stop
    BatchController(window).open()
    dialog = window._lu_world_update_dialog
    wait_until(lambda: dialog.worker is None)
    assert dialog.update_button.isEnabled()
    dialog.update_button.click()
    wait_until(lambda: dialog.worker is None)
    assert dialog.results == {cfg["active_installation_profile"]: "Updated and verified"}, dialog.status.text()
    assert len(requested) == 1
    if backend == "native":
        assert requested[0]["allow_force_game_kill"] is False
    dialog.update_button.click()
    assert window._lu_world_update_dialog is None
    window._switch_page.assert_called_once_with(0)
    window._on_settings_saved.assert_called_once_with(config.load())
    window.deleteLater()


def test_slow_docker_shutdown_waits_for_confirmed_stop(lab, qapp, monkeypatch):
    from PyQt6.QtWidgets import QWidget
    from src.ui import lu_batch_controller as ui
    window = QWidget()
    window._cfg = lab.cfg
    window._close_in_progress = False
    window._data_load_active = lambda: False
    window._docker_mode = window._docker_managed = lambda: True
    window._lifecycle_active = lambda: bool(running)
    window._begin_docker_lifecycle = Mock(return_value=True)
    control = ui.BatchController(window)
    window._lu_world_update_dialog = control.dialog = object()
    running, polls = ["Game", "Market"], []
    monkeypatch.setattr(ui, "running_runtime_components", lambda _: running)
    monkeypatch.setattr(ui, "active_mutations", lambda *a, **k: False)
    monkeypatch.setattr(ui, "QTimer", SimpleNamespace(singleShot=lambda ms, slot: polls.append(slot)))
    clock = Mock(side_effect=[0, 620, 800])
    monkeypatch.setattr(ui, "time", SimpleNamespace(monotonic=clock))
    errors, done = [], Event()
    control._stop(([lab.cfg["active_installation_profile"]], Event(), errors, done))
    polls.pop()()
    assert not errors and not done.is_set()
    running.clear()
    window._begin_docker_lifecycle.call_args.kwargs["on_complete"](True)
    polls.pop()()
    assert done.is_set() and not errors
    window.deleteLater()


def test_no_launch_when_unselected_or_client_is_running(lab, qapp):
    from PyQt6.QtWidgets import QWidget
    from src.ui.lu_batch_controller import BatchController
    window = QWidget()
    window._cfg = lab.cfg
    window._close_in_progress = False
    window._data_load_active = lambda: False
    window._service_reachability = (True, True)
    window._tracker = SimpleNamespace(running_count=1)
    control = BatchController(window)
    window._lu_world_update_dialog = control.dialog = object()
    for count, phrase in ((1, "game client"), (0, "unselected")):
        window._tracker.running_count = count
        errors, done = [], Event()
        control._stop(([lab.rows[1].id], Event(), errors, done))
        assert done.is_set() and phrase in errors[0]
    window.deleteLater()
