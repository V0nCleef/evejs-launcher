"""A failed Game stop must never dispatch a Market stop on its way out."""
from dataclasses import replace
from threading import Event
from types import SimpleNamespace

import pytest

from src.core.runtime.docker_cli import DockerCommandError, DockerCommandResult
from src.core.runtime.data import docker_project_identity
from src.core.runtime.docker_compose import (
    ComposeCapabilities, ComposeConfig, ComposeTarget, ContainerRecord, PreflightReport,
)
from src.core.runtime.docker_controller import DockerLifecycleAction as Action, ManagedComposeController
from src.core.runtime.endpoints import Endpoint, RuntimeEndpoints
from src.core.service_status import DockerControlPolicy, ServiceState


IDS = {"server": "a" * 64, "market": "b" * 64}
EPOCHS = {"server": "game-start", "market": "market-start"}


@pytest.fixture(autouse=True)
def game_helper(monkeypatch):
    def signal_game(runner, target, binding, *, target_matches, pinned):
        assert binding == (IDS["server"], EPOCHS["server"]) and target_matches()
        runner.run(("leader", binding[0]), cwd=target.project_directory, timeout=120)
    monkeypatch.setattr("src.core.lu_docker_stop.stop_lu_game", signal_game)


class Project:
    """In-memory runner and inspector. No command reaches a real engine."""
    executable = "docker"

    def __init__(self, path, fault=None):
        self.target = ComposeTarget(path / "compose.yaml", path, "fixture")
        self.fault = fault
        self.calls = []
        self.records = {
            role: ContainerRecord(role, None, cid[:12], ServiceState.ONLINE, "healthy", None, (), raw_state="running")
            for role, cid in IDS.items()
        }

    def controller(self, expected=None, *, lu=True):
        return ManagedComposeController(
            self.target, self, self, policy=DockerControlPolicy.MANAGED,
            expected_stop_runtimes=expected, lu_selected=lu, readiness_timeout_sec=.01,
            poll_interval_sec=0,
        )

    def preflight(self, target):
        if self.calls and self.fault == "preflight":
            return PreflightReport(False, ("unavailable",))
        return PreflightReport(True, (), records=self.status(target))

    def status(self, target):
        assert target == self.target
        return self.records.copy()

    def container_runtime_identity(self, target, record):
        return self.container_runtime_id_and_identity(target, record)[1]

    def container_runtime_id_and_identity(self, target, record):
        role = record.service
        assert record.raw_state == "running"
        if role == "market" and (self.calls or self.fault == "single-returned"):
            if self.fault == "restart":
                return IDS[role], "different-epoch"
            if self.fault in ("game-returned", "single-returned"):
                self.records["server"] = replace(self.records["server"], raw_state="running", exists=True)
        return record.short_id[0] * 64, EPOCHS[role]

    def run(self, args, *, cwd, timeout):
        assert cwd == self.target.project_directory
        self.calls.append(args)
        if len(self.calls) == 1 and self.fault == "timeout":
            raise DockerCommandError("stop", DockerCommandResult(args, None, "", "", False, True))
        for role, cid in IDS.items():
            if cid in args or role in args:
                self.records[role] = replace(self.records[role], raw_state="exited", state=ServiceState.OFFLINE)
        if len(self.calls) == 1:
            if self.fault in ("running", "paused", "restarting", "unknown"):
                self.records["server"] = replace(self.records["server"], raw_state=self.fault)
            elif self.fault == "replacement":
                self.records["market"] = replace(self.records["market"], short_id="c" * 12)
            elif self.fault == "project":
                self.target.compose_file.write_text("changed")
            elif self.fault == "market-exited":
                self.records["market"] = replace(self.records["market"], raw_state="exited", state=ServiceState.OFFLINE)
        return DockerCommandResult(args, 0, "", "", False, False)


@pytest.mark.parametrize("cancel", [True, False], ids=["cancel", "explicit-lu"])
@pytest.mark.parametrize("fault", [None, "timeout", "preflight", "running", "paused", "restarting",
                                    "unknown", "replacement", "restart", "project", "game-returned"])
def test_stop_all_verifies_game_exit_and_market_identity(tmp_path, cancel, fault):
    project = Project(tmp_path, fault)
    result = project.controller(EPOCHS if cancel else None).execute(Action.STOP_ALL)
    assert result.action is Action.STOP_ALL
    assert result.succeeded is (fault is None)
    assert len(project.calls) == (1 if fault else 2)
    for role, command in zip(("server", "market"), project.calls):
        assert command == ("leader" if role == "server" else "stop", IDS[role])


def test_cancel_after_game_process_appears_uses_both_startup_identities(tmp_path):
    project = Project(tmp_path)
    project.records["server"] = replace(project.records["server"], state=ServiceState.STARTING)
    controller = project.controller(lu=False)
    event = Event()
    controller.watch_startup(lambda _: event.set(), event)
    controller._startup_stop_roles.update(IDS)
    cancelled = controller._poll(Action.START_STACK, docker_project_identity(project.target, None))
    assert cancelled.cancelled and dict(cancelled.startup_runtimes) == EPOCHS
    assert project.controller(dict(cancelled.startup_runtimes), lu=False).execute(Action.STOP_ALL).succeeded
    assert project.calls == [("stop", IDS["server"]), ("stop", IDS["market"])]


def test_market_cancel_rechecks_server_after_identity_lookup(tmp_path):
    project = Project(tmp_path, "single-returned")
    project.records["server"] = ContainerRecord.absent("server")
    controller = project.controller({"market": EPOCHS["market"]})
    assert not controller.execute(Action.STOP_MARKET).succeeded
    assert not project.calls


@pytest.mark.parametrize("role", ["server", "market"])
def test_explicit_lu_stop_all_skips_absent_role(tmp_path, role):
    project = Project(tmp_path)
    project.records[role] = ContainerRecord.absent(role)
    assert project.controller().execute(Action.STOP_ALL).succeeded
    command, = project.calls
    assert role not in command and IDS[role] not in command


def test_market_exiting_during_game_stop_needs_no_second_signal(tmp_path):
    project = Project(tmp_path, "market-exited")
    assert project.controller(EPOCHS).execute(Action.STOP_ALL).succeeded
    assert project.calls == [("leader", IDS["server"])]


@pytest.mark.parametrize("expected", [{"server": EPOCHS["server"]}, dict(EPOCHS, market="old"), dict(EPOCHS, server="old")])
def test_cancel_requires_both_original_epochs_before_first_stop(tmp_path, expected):
    project = Project(tmp_path)
    assert not project.controller(expected).execute(Action.STOP_ALL).succeeded
    assert not project.calls


@pytest.mark.parametrize("role,action", [("server", Action.STOP_GAME), ("market", Action.STOP_MARKET)])
def test_individual_cancel_never_signals_peer(tmp_path, role, action):
    project = Project(tmp_path)
    controller = project.controller({role: EPOCHS[role]})
    if role == "market":
        assert not controller.execute(action).succeeded
        assert not project.calls
        project.records["server"] = ContainerRecord.absent("server")
    assert controller.execute(action).succeeded
    assert project.calls == [("leader" if role == "server" else "stop", IDS[role])]


@pytest.mark.parametrize("action", [Action.STOP_GAME, Action.STOP_ALL])
@pytest.mark.parametrize("cancel", [True, False])
def test_refused_game_signal_never_broadcasts_or_stops_market(tmp_path, monkeypatch, action, cancel):
    def refuse(*args, **kwargs):
        raise ValueError("unverified leader")
    monkeypatch.setattr("src.core.lu_docker_stop.stop_lu_game", refuse)
    project = Project(tmp_path)
    expected = EPOCHS if action == Action.STOP_ALL else {"server": EPOCHS["server"]}
    result = project.controller(expected if cancel else None).execute(action)
    assert not result.succeeded and "unverified leader" in result.error
    assert not project.calls


@pytest.fixture
def boot(tmp_path, monkeypatch):
    """Run the actual startup controller with synthetic publications and time."""
    project = Project(tmp_path)
    project.running = project.records
    project.records = {role: ContainerRecord.absent(role) for role in IDS}
    endpoints = RuntimeEndpoints(*(Endpoint(
        "market" if port == 26005 else "server", "127.0.0.1", port, port, "tcp",
    ) for port in range(26000, 26006)))
    config = ComposeConfig("fixture", {}, endpoints, ComposeCapabilities(False, False))
    project.preflight = lambda target: PreflightReport(True, (), config, project.status(target))
    project.local_publication_endpoint = lambda target: "npipe://fixture"
    project.container_tcp_publications = lambda target, record, cid: (
        (endpoints.game, endpoints.proxy) if record.service == "server" else (endpoints.market,)
    )
    monkeypatch.setattr("src.core.lu_stopped_volume.pinned", lambda runner, target: runner)
    monkeypatch.setattr("src.core.runtime.docker_compose.ComposeInspector", lambda runner: project)
    monkeypatch.setattr("src.core.lu_stopped_volume.Gate",
                        lambda *_: SimpleNamespace(verify=lambda **_: None, started_market=None))
    project.cancel = Event()
    project.progress = []
    project.waits = []
    project.greetings = []
    project.cancel_at = "server"
    project.ready_at = 4
    stop = project.run

    def run(args, *, cwd, timeout):
        if "up" not in args:
            return stop(args, cwd=cwd, timeout=timeout)
        role = args[-1]
        assert not project.cancel.is_set()
        project.calls.append(("up", role))
        project.records[role] = project.running[role]
        if role == project.cancel_at:
            project.cancel.set()
        return DockerCommandResult(args, 0, "", "", False, False)

    def greeting(endpoint):
        assert endpoint == endpoints.game
        now = sum(project.waits)
        project.greetings.append(now)
        return now >= project.ready_at

    def progress(result):
        project.progress.append(result.diagnostic_code)
        if project.cancel_at == "progress":
            project.cancel.set()

    project.run = run
    project.start = ManagedComposeController(
        project.target, project, project, policy=DockerControlPolicy.MANAGED, lu_selected=True,
        clock_fn=lambda: sum(project.waits), sleep_fn=project.waits.append,
        endpoint_probe=greeting, http_probe=lambda endpoint: endpoint == endpoints.proxy,
        market_probe=lambda endpoint: endpoint == endpoints.market,
    )
    project.start.watch_startup(progress, project.cancel)
    return project


@pytest.mark.parametrize("fails", [True, False])
def test_lu_start_drains_offline_reads_and_reopens_admission(boot, monkeypatch, fails):
    from concurrent.futures import ThreadPoolExecutor
    from src.core.mod_lifecycle_lock import docker_offline_export, DockerOfflineExportBusyError
    from src.core.runtime.docker_controller import DockerLifecycleResult
    from src.core import lu_stopped_volume

    root = boot.target.project_directory
    checking, reached = Event(), Event()
    original = lu_stopped_volume.Gate

    def gate(*args):
        checking.set()
        return original(*args)

    def start(action):
        reached.set()
        with pytest.raises(DockerOfflineExportBusyError):
            with docker_offline_export(root):
                pytest.fail("A query ran during verification")
        with docker_offline_export(root.parent / "other-world"):
            pass
        return DockerLifecycleResult(action, not fails)

    monkeypatch.setattr(lu_stopped_volume, "Gate", gate)
    monkeypatch.setattr(boot.start, "_execute_with_lease", start)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with docker_offline_export(root):
            job = pool.submit(boot.start.execute, Action.START_STACK)
            assert checking.wait(4)
            assert not reached.wait(.12)
        assert job.result(5).succeeded is not fails
        assert reached.is_set()
    with docker_offline_export(root):
        pass


def test_lu_refresh_is_deferred_until_the_last_startup_worker_finishes():
    from src.app import MainWindow
    from unittest.mock import Mock

    window = SimpleNamespace(_lu_docker_roster_held=True, _close_in_progress=False,
                             _refresh_characters=Mock())
    MainWindow._refresh_characters(window)
    window._refresh_characters.assert_not_called()
    MainWindow._resume_lu_docker_roster(window)
    MainWindow._resume_lu_docker_roster(window)
    window._refresh_characters.assert_called_once_with()


@pytest.mark.parametrize("cancel_at", ["server", "progress"])
@pytest.mark.parametrize("owned_market", [False, True])
def test_cancel_waits_for_bound_game_greeting_then_stops_only_owned_roles(boot, cancel_at, owned_market):
    boot.cancel_at = cancel_at
    if not owned_market:
        boot.records["market"] = boot.running["market"]
    result = boot.start.execute(Action.START_STACK)
    assert result.cancelled and not result.succeeded and result.error is None
    assert boot.progress.count("cancel_waiting_for_game") == 1
    assert boot.greetings[0] == 0 and boot.greetings[-1] == sum(boot.waits) == 4
    assert boot.calls == ([("up", "market")] if owned_market else []) + [("up", "server")]
    expected = EPOCHS if owned_market else {"server": EPOCHS["server"]}
    assert dict(result.startup_runtimes) == expected
    action = Action.STOP_ALL if owned_market else Action.STOP_GAME
    assert boot.controller(expected).execute(action).succeeded
    assert boot.calls[-len(expected):] == [("leader", IDS["server"])] + (
        [("stop", IDS["market"])] if owned_market else [])


@pytest.mark.parametrize("cancel_at", ["before", "market"])
def test_lu_prelaunch_cancel_never_starts_or_waits_for_game(boot, cancel_at):
    boot.cancel_at = cancel_at
    if cancel_at == "before":
        boot.cancel.set()
    boot.start._before_game_start = lambda: pytest.fail("Cancelled setup prepared Game")
    result = boot.start.execute(Action.START_STACK)
    assert result.cancelled
    assert boot.calls == ([] if cancel_at == "before" else [("up", "market")])
    assert dict(result.startup_runtimes) == ({} if cancel_at == "before" else {"market": EPOCHS["market"]})
    assert not boot.greetings and not boot.waits


def test_cancelled_lu_boot_is_bounded_even_with_healthy_container(boot):
    boot.ready_at = 601
    result = boot.start.execute(Action.START_STACK)
    assert not result.succeeded and not result.cancelled and not result.startup_runtimes
    assert result.diagnostic_code == "cancel_unverified" and "Stop All" in result.error
    assert sum(boot.waits) == 600 and boot.progress == ["cancel_waiting_for_game"]
    assert boot.calls == [("up", "market"), ("up", "server")]


def test_cancel_inside_greeting_skips_post_launch_attestation(boot):
    boot.cancel_at = None
    boot.records["market"] = boot.running["market"]

    def greeting(endpoint):
        boot.cancel.set()
        return True

    boot.start._endpoint_probe = greeting
    boot.start._verify_immutable_images = lambda *_a, **_kw: pytest.fail("Cancelled Game was attested")
    result = boot.start.execute(Action.START_GAME)
    assert result.cancelled and dict(result.startup_runtimes) == {"server": EPOCHS["server"]}
    assert not boot.waits and boot.calls == [("up", "server")]


def test_cancel_at_last_lu_prelaunch_check_never_dispatches_game(boot):
    boot.cancel_at = None
    boot.start._check_lu_mods = lambda: boot.cancel.set() if boot.calls else None
    result = boot.start.execute(Action.START_STACK)
    assert result.cancelled and dict(result.startup_runtimes) == {"market": EPOCHS["market"]}
    assert boot.calls == [("up", "market")] and not boot.waits


def test_cancelled_restart_cannot_claim_already_running_previous_epoch(boot):
    boot.records.update(boot.running)
    boot.start._startup_stop_roles.add("server")
    boot.cancel.set()
    result = boot.start._poll(Action.RESTART_GAME, docker_project_identity(boot.target, None),
                              previous_runtime=EPOCHS["server"])
    assert result.diagnostic_code == "cancel_unverified" and not result.startup_runtimes
    assert not boot.calls and not boot.waits and not boot.greetings


def test_cancel_during_failed_compose_up_cannot_trigger_deferred_close_stop(boot):
    run = boot.run

    def failed_up(args, **kwargs):
        run(args, **kwargs)
        if args[-1] == "server":
            raise DockerCommandError("up", DockerCommandResult(args, 1, "", "fixture error", False, False))

    boot.run = failed_up
    result = boot.start.execute(Action.START_STACK)
    assert not result.succeeded and not result.cancelled and not result.startup_runtimes
    assert result.diagnostic_code == "cancel_unverified" and "fixture error" in result.error
    assert boot.calls == [("up", "market"), ("up", "server")]


def test_cancel_during_exit_inspection_never_enters_lease_retry(boot, monkeypatch):
    boot.cancel_at = None
    status = boot.status

    def exited(target):
        records = status(target)
        if records["server"].exists:
            boot.cancel.set()
            records["server"] = replace(records["server"], raw_state="exited", exit_code=1)
        return records

    boot.status = exited
    boot.start._recover_game_start = lambda *_: pytest.fail("A cancelled Game must not retry")
    boot.start._runner.run_with_input = lambda args, **kw: boot.run(args, cwd=kw["cwd"], timeout=kw["timeout"])
    monkeypatch.setattr("src.core.runtime.docker_controller.installed_evejs_version", lambda _: "261130.2")
    result = boot.start.execute(Action.START_STACK)
    assert result.diagnostic_code == "cancel_unverified" and not result.startup_runtimes
    assert boot.calls == [("up", "market"), ("up", "server")]


@pytest.mark.parametrize("change", ["server", "market", "project", "replaced", "exited"])
def test_cancel_while_lu_boot_changes_grants_no_stop_authority(boot, change):
    identity = boot.container_runtime_id_and_identity

    def changed_identity(target, record):
        cid, epoch = identity(target, record)
        return cid, "different" if record.service == change and boot.waits else epoch

    def sleep(delay):
        boot.waits.append(delay)
        if change == "project":
            boot.target.compose_file.write_text("changed")
        elif change == "replaced":
            boot.records["server"] = replace(boot.records["server"], short_id="c" * 12)
        elif change == "exited":
            boot.records["server"] = replace(boot.records["server"], raw_state="exited")

    boot.container_runtime_id_and_identity = changed_identity
    boot.start._sleep = sleep
    result = boot.start.execute(Action.START_STACK)
    assert not result.succeeded and not result.cancelled and not result.startup_runtimes
    assert result.diagnostic_code == "cancel_unverified"
    assert boot.waits == [2] and boot.calls == [("up", "market"), ("up", "server")]
