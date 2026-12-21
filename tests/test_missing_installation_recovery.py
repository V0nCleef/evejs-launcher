"""Leaving a missing registration is a chooser action, never an offline attestation."""
from dataclasses import replace
from pathlib import Path
import stat
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import edition_guard
from src.core import installation_recovery as recovery
from src.core.installation_recovery import MissingProject
from src.core.runtime.docker_cli import DockerCommandRunner
from src.core.service_status import RuntimeBackend, RuntimeSnapshot, ServiceState as State
from src.workers.docker_monitor import DockerMonitor, DockerObservation
from src.workers.server_worker import ServiceProbe


@pytest.fixture
def engine(monkeypatch):
    """Keep the CLI's actual endpoint pinning, errors and output limits, with no executable."""
    fake = SimpleNamespace(identity="linux|fixture-engine-28", stdout="", stderr="", code=0,
                           calls=[], during_ps=lambda: None)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("DOCKER_HOST", "unix:///fixture.sock")

    def execute(argv, cwd, timeout):
        assert argv[1:3] == ("--host", "unix:///fixture.sock")
        assert cwd.is_dir() and timeout > 0
        fake.calls.append(argv)
        if argv[3] == "info":
            return subprocess.CompletedProcess(argv, 0, fake.identity, "")
        assert argv[3] == "ps" and "--all" in argv
        fake.during_ps()
        return subprocess.CompletedProcess(argv, fake.code, fake.stdout, fake.stderr)

    monkeypatch.setattr(recovery, "DockerCommandRunner", lambda: DockerCommandRunner("fake", execute=execute))
    return fake


@pytest.mark.parametrize("project,rows,expected", [
    ("world", "", MissingProject.STOPPED),
    ("world", "created\tinit\nexited\tserver\ndead\tmarket\n", MissingProject.STOPPED),
    ("world", "exited\tserver\nrunning\tcustom", MissingProject.BUSY),
    ("world", "paused\tmarket", MissingProject.BUSY),
    ("world", "restarting\tserver", MissingProject.BUSY),
    ("world", "removing\tinit", MissingProject.BUSY),
    ("", "running\tunrelated\nexited\tmarket", MissingProject.STOPPED),
    ("", "running\tunrelated\nrunning\tserver", MissingProject.BUSY),
    ("", "paused\tmarket-tools", MissingProject.BUSY),
    ("", "running\tmaintenance", MissingProject.BUSY),
    ("", "running\t", MissingProject.UNVERIFIED),
    ("world", "exited\tserver\nunknown\tmarket", MissingProject.UNVERIFIED),
    ("world", "exited", MissingProject.UNVERIFIED),
])
def test_missing_project_checks_all_matching_containers(tmp_path, engine, project, rows, expected):
    engine.stdout = rows
    assert recovery.check_missing_project(str(tmp_path / "gone"), project) is expected
    command, = [argv for argv in engine.calls if argv[3] == "ps"]
    if expected is MissingProject.STOPPED:
        assert [argv[3] for argv in engine.calls] == ["info", "ps", "info"]
    label = "label=com.docker.compose.project" + ("=" + project if project else "")
    assert command[command.index("--filter") + 1] == label


@pytest.mark.parametrize("identity", ["", "linux|", "windows|fixture-engine-28", "linux|invalid engine"])
def test_unknown_or_wrong_engine_never_counts_as_stopped(tmp_path, engine, identity):
    engine.identity = identity
    assert recovery.check_missing_project(str(tmp_path / "gone"), "world") is MissingProject.UNVERIFIED


@pytest.mark.parametrize("fault", ["remote", "switched", "replaced", "error", "warning", "truncated", "returned"])
def test_inconclusive_docker_inventory_cannot_confirm_stop(tmp_path, engine, monkeypatch, fault):
    root = tmp_path / "gone"
    if fault == "remote":
        monkeypatch.setenv("DOCKER_HOST", "tcp://remote.invalid")
    elif fault == "switched":
        engine.during_ps = lambda: monkeypatch.setenv("DOCKER_HOST", "unix:///another.sock")
    elif fault == "replaced":
        engine.during_ps = lambda: setattr(engine, "identity", "linux|fixture-engine-29")
    elif fault == "error":
        engine.code = 1
    elif fault == "warning":
        engine.stderr = "incomplete inventory"
    elif fault == "truncated":
        engine.stdout = "exited\tserver\n" * 8192
    elif fault == "returned":
        engine.during_ps = root.mkdir
    assert recovery.check_missing_project(str(root), "world") is MissingProject.UNVERIFIED


def test_missing_project_works_when_modules_only_exist_in_a_frozen_archive(tmp_path, engine, monkeypatch):
    monkeypatch.setattr(recovery, "__file__", str(tmp_path / "_internal" / "src" / "core" / "installation_recovery.pyc"))
    assert recovery.check_missing_project(str(tmp_path / "gone"), "world") is MissingProject.STOPPED
    assert not (tmp_path / "_internal").exists()


def test_missing_evidence_requires_a_safe_absolute_root_and_valid_project(tmp_path, engine):
    for path in (None, "", "relative", str(tmp_path), str(tmp_path / "other" / ".." / "gone")):
        assert recovery.check_missing_project(path, "world") is None
    assert recovery.check_missing_project(str(tmp_path / "gone"), "bad project") is MissingProject.UNVERIFIED
    assert not engine.calls


def test_monitor_refreshes_chooser_evidence_without_promoting_unknown(tmp_path, engine):
    def missing():
        raise FileNotFoundError("missing compose file")

    monitor = DockerMonitor(missing, inspector_factory=lambda: pytest.fail("unexpected Compose inspection"),
                            monitor_generation=4, settings_identity="current",
                            missing_selection=(str(tmp_path / "gone"), "world"))
    samples = []
    monitor.observation_sampled.connect(samples.append)
    monitor.observe_now()
    engine.stdout = "running\tmarket"
    monitor.observe_now()
    engine.code = 1
    monitor.observe_now()
    assert [s.missing_project for s in samples] == [
        MissingProject.STOPPED, MissingProject.BUSY, MissingProject.UNVERIFIED,
    ]
    for sample in samples:
        assert sample.game is sample.market is State.UNKNOWN
        assert sample.endpoints is sample.target_identity is None
        assert sample.monitor_generation == 4 and sample.settings_identity == "current"


@pytest.fixture
def chooser(tmp_path, monkeypatch, qapp):
    from src import app

    # Guard installs its specialized monitor globally. Restore it after each test.
    monkeypatch.setattr(app, "DockerMonitor", app.DockerMonitor)
    clock = SimpleNamespace(now=100_000_000_000)
    monkeypatch.setattr(edition_guard, "monotonic_ns", lambda: clock.now)
    monkeypatch.setattr(edition_guard, "ports_free", Mock(return_value=True))
    root = tmp_path / "gone"

    def create(docker=True):
        backend = RuntimeBackend.DOCKER_COMPOSE if docker else RuntimeBackend.NATIVE
        w = SimpleNamespace(
            _cfg=dict(evejs_root=str(root), runtime_backend=backend.value, docker_project_name="world",
                      active_installation_profile="old", startup_installation_profile="new"),
            _installation_bar=SimpleNamespace(rejection=lambda: None),
            _monitor_generation=4, _docker_mode=lambda: docker, _docker_monitor_settings_identity=lambda: "current",
            _tracker=SimpleNamespace(running_count=0), _lifecycle_active=lambda: False, _close_in_progress=False,
            _requires_chooser=lambda: True, _open_home_installation=Mock(), _native_game_port=lambda: 32123,
            _server_intent=None, _market_intent=None,
            _runtime_snapshot=RuntimeSnapshot(State.UNKNOWN if docker else State.FAILED,
                                              State.UNKNOWN if docker else State.OFFLINE, 0, backend=backend),
        )
        guard = edition_guard.Guard(w)
        clock.now += 1
        sample = (DockerObservation(State.UNKNOWN, State.UNKNOWN, monitor_generation=4, settings_identity="current",
                                    sample_started_monotonic_ns=clock.now, missing_project=MissingProject.STOPPED)
                  if docker else ServiceProbe(False, False, sample_started_ns=clock.now))
        return SimpleNamespace(w=w, guard=guard, sample=sample, clock=clock, root=root)

    return create


@pytest.mark.parametrize("docker", [False, True])
def test_fresh_evidence_only_unlocks_manual_chooser_navigation(chooser, docker):
    c = chooser(docker)
    original = c.w._runtime_snapshot
    assert c.guard.reason()
    c.guard.sample(c.sample, 4, docker)
    assert c.w._installation_bar.rejection() is None
    assert c.guard.reason(settings=True)
    assert c.w._runtime_snapshot is original and not c.root.exists()
    c.w._requires_chooser = lambda: False
    assert c.guard.reason()
    assert c.guard.reason(navigate=True) is None
    c.w.connected_selector = SimpleNamespace(isVisible=lambda: True)
    assert c.guard.reason() is None
    c.clock.now += edition_guard.FRESH_NS
    assert c.guard.reason()


def _broken_compose_monitor(c):
    from src.core.runtime.docker_setup import DockerSetupDraft, build_compose_target
    draft = DockerSetupDraft(str(c.root), "", "world", "managed", False, "")
    monitor = DockerMonitor(lambda: build_compose_target(draft),
                            inspector_factory=lambda: pytest.fail("No compose.yaml"),
                            monitor_generation=4, settings_identity="current",
                            missing_selection=(draft.evejs_root, draft.project_name))
    monitor.observation_sampled.connect(lambda sample: c.guard.sample(
        replace(sample, sample_started_monotonic_ns=c.clock.now), 4, True))
    return monitor


@pytest.mark.parametrize("directory", ["empty", "partial"])
def test_unreadable_project_manual_switch_and_setup_only(chooser, engine, directory):
    c = chooser()
    c.root.mkdir()
    if directory == "partial":
        (c.root / "server").mkdir()
    c.w._requires_chooser = lambda: False
    monitor = _broken_compose_monitor(c)
    original = c.w._runtime_snapshot
    engine.stdout = "exited\tserver\tworld\ncreated\tmarket\tworld\nrunning\tweb\tother"
    monitor.observe_now()
    assert c.guard.reason(navigate=True) is None
    assert c.w._installation_bar.setup_rejection() is None
    assert c.guard.reason(settings=True) and c.w._installation_bar.rejection()
    assert c.w._runtime_snapshot is original and original.game is original.market is State.UNKNOWN
    c.w._installation_bar.selector = SimpleNamespace(currentData=lambda: "other")
    assert c.w._installation_bar.rejection() is None
    c.clock.now += 1
    engine.stdout = "paused\tserver\tworld"
    monitor.observe_now()  # UNKNOWN did not change, but inventory did.
    assert c.guard.reason(navigate=True) == edition_guard.tr(edition_guard.DOCKER_BUSY)
    c.clock.now += 1
    engine.code = 1
    monitor.observe_now()
    assert c.w._installation_bar.setup_rejection() == edition_guard.tr(edition_guard.DOCKER_CHECK_FAILED)
    assert not (c.root / "compose.yaml").exists()


@pytest.mark.parametrize("rows", [
    "running\tserver\tother", "running\tmarket\tworld", "restarting\tcustom\tworld",
    "removing\tinit\tworld", "running\tunknown", "running\t\tworld", "invalid\tserver\tworld",
])
def test_invalid_or_active_inventory_cannot_release_an_existing_registration(chooser, engine, rows):
    c = chooser()
    c.root.mkdir()
    engine.stdout = rows
    _broken_compose_monitor(c).observe_now()
    assert c.guard.reason(navigate=True)


@pytest.mark.parametrize("change", ["dir", "gone", "engine", "stale", "profile", "port", "pending", "client",
                                    "recovery", "mutation", "runtime", "started"])
def test_directory_stop_proof_rechecked_at_click(chooser, engine, change):
    c = chooser()
    c.root.mkdir()
    if change == "engine":
        engine.during_ps = lambda: setattr(engine, "identity", "linux|changed-engine-id")
    _broken_compose_monitor(c).observe_now()
    if change != "engine":
        assert c.guard.reason(navigate=True) is None
    if change in ("dir", "gone"):
        c.root.rename(c.root.with_name("old"))
        if change == "dir":
            c.root.mkdir()
    elif change == "stale":
        c.clock.now += edition_guard.FRESH_NS
    elif change == "profile":
        c.w._cfg["active_installation_profile"] = "new"
    elif change == "port":
        edition_guard.ports_free.return_value = False
        assert c.guard.reason(navigate=True) == edition_guard.tr(edition_guard.PORT_BUSY)
    elif change == "pending":
        c.w._deferred_docker_mod_verification = {"target": {"settings": "current"}}
    elif change == "client":
        c.w._tracker.running_count = 1
    elif change == "recovery":
        c.w._cfg["lu_docker_transaction_id"] = "pending"
    elif change == "mutation":
        c.w._save_migration_worker = object()
    elif change == "runtime":
        c.w._runtime_snapshot = replace(c.w._runtime_snapshot, game_runtime_identity="active")
    elif change == "started":
        c.w._runtime_snapshot = replace(c.w._runtime_snapshot, market=State.STARTING)
    assert c.guard.reason(navigate=True)
    assert c.w._installation_bar.setup_rejection()


def test_unknown_docker_does_not_skip_the_setup_draft_check(chooser, engine):
    c = chooser()
    c.root.mkdir()
    c.w._installation_bar = SimpleNamespace(rejection=lambda: "Unsaved Settings")
    c.guard = edition_guard.Guard(c.w)
    c.clock.now += 1
    _broken_compose_monitor(c).observe_now()
    assert c.guard.reason(navigate=True) is None
    assert c.w._installation_bar.setup_rejection() == "Unsaved Settings"


def test_docker_navigation_uses_real_port_availability():
    import socket
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        assert not edition_guard.ports_free([port])
    assert edition_guard.ports_free([port])


@pytest.mark.parametrize("docker", [False, True])
def test_missing_selection_cannot_activate_a_startup_preference(chooser, monkeypatch, docker):
    c = chooser(docker)
    callbacks = []
    monkeypatch.setattr(edition_guard, "QTimer", SimpleNamespace(singleShot=lambda ms, fn: callbacks.append(fn)))
    c.guard.defer("new")
    c.guard.sample(c.sample, 4, docker)
    for callback in callbacks:
        callback()
    c.w._open_home_installation.assert_not_called()
    assert c.guard.reason() is None


def test_queued_preference_rechecks_the_root_when_it_runs(chooser, monkeypatch):
    c = chooser(False)
    c.root.mkdir()
    c.w._runtime_snapshot = replace(c.w._runtime_snapshot, game=State.OFFLINE)
    callbacks = []
    monkeypatch.setattr(edition_guard, "QTimer", SimpleNamespace(singleShot=lambda ms, fn: callbacks.append(fn)))
    c.guard.defer("new")
    c.guard.sample(c.sample, 4, False)
    callback, = callbacks
    c.root.rename(c.root.with_name("relocated"))
    callback()
    c.w._open_home_installation.assert_not_called()


def test_stale_other_profile_hold_does_not_strand_the_missing_selection(chooser):
    c = chooser()
    c.guard.sample(c.sample, 4, True)
    c.w._deferred_docker_mod_verification = {"other": {"settings": "other-settings"}}
    c.w._docker_mod_quarantined_targets = {"other": 1}
    assert c.guard.reason() is None
    c.w._deferred_docker_mod_verification["other"]["settings"] = "current"
    assert c.guard.reason()


@pytest.mark.parametrize("kind", ["evejs", "living_universe"])
def test_unavailable_footer_target_never_becomes_active(qapp, tmp_path, monkeypatch, kind):
    from PyQt6.QtWidgets import QMainWindow
    from src.widgets.lu_home_context import PrototypeInstallationBar
    from src.core.installation_profiles import add_profile, ensure_profiles
    from src.ui import installation_coordinator

    w = QMainWindow()
    w._refresh_lu_home = Mock()
    source = ensure_profiles({"evejs_root": str(tmp_path)})
    folder = str(tmp_path / "missing")
    w._cfg = add_profile(source, "Other", {"installation_kind": kind, "evejs_root": folder})
    row = (w._cfg["installation_profiles"][1]["id"], "Other", folder)
    side = int(kind == "living_universe")
    rows = ((), (row,)) if side else ((row,), ())
    picker = w.connected_selector = SimpleNamespace(phase="closed", registry=lambda: rows,
                                                    missing_installation=Mock())
    write = Mock()
    monkeypatch.setattr(installation_coordinator.config, "save", write)
    try:
        bar = PrototypeInstallationBar(w)
        bar.selector.setCurrentIndex(bar.selector.findData(row[0]))
        assert bar.selector.currentData() == "default"
        assert w._cfg["active_installation_profile"] == "default"
        picker.missing_installation.assert_called_once_with(row, side, anchor=bar.selector)
        write.assert_not_called()
    finally:
        w.close()
        w.deleteLater()


@pytest.mark.parametrize("changes", [
    dict(game_reachable=True), dict(market_reachable=True), dict(game_pid=45), dict(market_pid=46),
])
def test_native_failure_needs_both_negative_probes_and_matching_processes(chooser, changes):
    c = chooser(False)
    c.guard.sample(replace(c.sample, **changes), 4, False)
    assert c.guard.reason()


@pytest.mark.parametrize("changes", [
    dict(missing_project=None), dict(missing_project=MissingProject.UNVERIFIED),
    dict(missing_project=MissingProject.BUSY), dict(settings_identity="other"), dict(monitor_generation=3),
])
def test_only_correlated_affirmative_docker_samples_can_unlock_the_chooser(chooser, changes):
    c = chooser()
    c.guard.sample(replace(c.sample, **changes), 4, True)
    assert c.guard.reason()


def test_late_stopped_sample_cannot_overwrite_a_newer_busy_observation(chooser):
    c = chooser()
    c.guard.sample(c.sample, 4, True)
    assert c.guard.reason() is None
    c.clock.now += 1
    c.guard.sample(replace(c.sample, sample_started_monotonic_ns=c.clock.now,
                           missing_project=MissingProject.BUSY), 4, True)
    c.guard.sample(c.sample, 4, True)
    assert c.guard.reason()
    c.guard.invalidate()
    c.guard.sample(c.sample, 4, True)
    assert c.guard.reason()


@pytest.mark.parametrize("changes", [
    dict(game=State.STARTING), dict(market=State.STOPPING), dict(game=State.ONLINE),
    dict(market=State.FAILED), dict(game=State.OFFLINE), dict(game_runtime_identity="active"),
    dict(backend=RuntimeBackend.NATIVE), dict(running_clients=1),
])
def test_docker_stop_evidence_never_overrides_incompatible_runtime_state(chooser, changes):
    c = chooser()
    c.guard.sample(c.sample, 4, True)
    c.w._runtime_snapshot = replace(c.w._runtime_snapshot, **changes)
    assert c.guard.reason()


@pytest.mark.parametrize("field,value", [
    ("_server_proc", SimpleNamespace(poll=lambda: None)), ("_service_reachability", (False, True)),
    ("_tracker", SimpleNamespace(running_count=1)), ("_pending_client_launches", ["queued"]),
    ("_lifecycle_active", lambda: True), ("_market_intent", State.STARTING),
    ("_save_migration_worker", object()), ("_mod_operation_request", object()),
    ("_deferred_docker_mod_verification", {"pending"}), ("_docker_mod_quarantined_targets", {"held"}),
    ("_monitor_generation", 5),
])
def test_busy_or_changed_launcher_cannot_reuse_stop_evidence(chooser, field, value):
    c = chooser()
    c.guard.sample(c.sample, 4, True)
    setattr(c.w, field, value)
    assert c.guard.reason()


@pytest.mark.parametrize("key", ["active_installation_profile", "docker_project_name",
                                 "lu_docker_transaction_id", "lu_recovery_return"])
def test_changed_registration_or_unfinished_recovery_blocks_switch(chooser, key):
    c = chooser()
    c.guard.sample(c.sample, 4, True)
    c.w._cfg[key] = "other"
    assert c.guard.reason()


@pytest.mark.parametrize("condition", ["returned", "denied", "dangling"])
def test_presence_is_rechecked_before_switching(chooser, monkeypatch, condition):
    c = chooser()
    c.guard.sample(c.sample, 4, True)
    assert c.guard.reason() is None
    if condition == "returned":
        c.root.mkdir()
    else:
        original = Path.lstat

        def lstat(path, *args, **kwargs):
            if path != c.root:
                return original(path, *args, **kwargs)
            if condition == "denied":
                raise PermissionError
            # A dangling link is visible to lstat even on hosts without symlink privileges.
            return SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)

        monkeypatch.setattr(Path, "lstat", lstat)
    assert c.guard.reason()


@pytest.mark.parametrize("docker", [False, True])
def test_occupied_ports_veto_an_otherwise_safe_switch(chooser, docker):
    c = chooser(docker)
    c.guard.sample(c.sample, 4, docker)
    edition_guard.ports_free.return_value = False
    assert c.guard.reason()
    edition_guard.ports_free.assert_called_once()


@pytest.mark.parametrize("side,action", [(0, "cancel"), (0, "choose"), (1, "choose"), (1, "changed")])
def test_missing_tile_offers_checked_setup_and_defaults_to_cancel(qapp, tmp_path, monkeypatch, side, action):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QMessageBox, QWidget
    from connected_selector import ConnectedSelector, tr

    shell = QWidget()
    shell._cfg = {"active_installation_profile": "old"}
    shell._close_in_progress = False
    row = ("old", "<b>Offline</b>", str(tmp_path / "gone"))
    selector = SimpleNamespace(shell=shell, phase="idle", registry=lambda: ((row,), (row,)), management=Mock())

    def respond(dialog):
        assert dialog.textFormat() == Qt.TextFormat.PlainText
        assert row[1] in dialog.text() and row[2] in dialog.text()
        assert dialog.defaultButton() is dialog.button(QMessageBox.StandardButton.Cancel)
        if action == "changed":
            shell._cfg["active_installation_profile"] = "other"
        label = tr("Use existing LU setup" if side else "Choose EveJS folder")
        choose, = [button for button in dialog.buttons() if button.text() == label]
        (dialog.defaultButton() if action == "cancel" else choose).click()

    monkeypatch.setattr(QMessageBox, "exec", respond)
    try:
        ConnectedSelector.missing_installation(selector, row, side)
        if action == "choose":
            selector.management.assert_called_once_with(side=side, existing=True)
        else:
            selector.management.assert_not_called()
        assert shell._cfg == {"active_installation_profile": "other" if action == "changed" else "old"}
        assert not Path(row[2]).exists()
    finally:
        shell.close()
        shell.deleteLater()
