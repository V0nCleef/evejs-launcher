"""Unit tests for background service lifecycle workers."""
from __future__ import annotations

import subprocess
import pytest

from src.constants import Ports
from src.workers.server_worker import ServiceStartWorker, ServiceStopWorker


class FakeProcess:
    def __init__(self, pid: int, return_code: int | None = None) -> None:
        self.pid = pid
        self.return_code = return_code
        self.terminate_calls = 0

    def poll(self) -> int | None:
        return self.return_code

    def terminate(self) -> None:
        self.terminate_calls += 1
        self.return_code = 0


def request_terminate(process: FakeProcess) -> bool:
    process.terminate()
    return True


@pytest.mark.parametrize("market,game", [(True, False), (False, True), (True, True)])
def test_native_mod_preparation_precedes_every_requested_service(market, game):
    events, results = [], []
    worker = ServiceStartWorker("fixture", mode="modded", start_market=market, start_game=game,
        prepare_server_fn=lambda root: events.append("prepare"), probe=lambda port: True,
        start_market_fn=lambda root: events.append("market") or FakeProcess(1),
        start_game_fn=lambda root, **kw: events.append("game") or FakeProcess(2))
    worker.completed.connect(results.append)
    worker.run()
    assert events == ["prepare", *(["market"] if market else []), *(["game"] if game else [])]
    assert len(results) == 1 and results[0].succeeded


@pytest.mark.parametrize("market,game", [(True, False), (False, True), (True, True)])
def test_mod_preparation_failure_blocks_all_spawns_even_with_optional_market(market, game):
    events, results = [], []
    def fail(root):
        raise RuntimeError("Unrecognised native source")
    worker = ServiceStartWorker("fixture", mode="modded", start_market=market, start_game=game,
        prepare_server_fn=fail, continue_game_after_market_failure=True, probe=lambda port: True,
        start_market_fn=lambda root: events.append("market") or FakeProcess(1),
        start_game_fn=lambda root, **kw: events.append("game") or FakeProcess(2))
    worker.completed.connect(results.append)
    worker.run()
    assert not events and len(results) == 1 and not results[0].succeeded
    assert ("Unrecognised" in results[0].market_error) if market else results[0].market_error is None
    assert ("Unrecognised" in results[0].game_error) if game else results[0].game_error is None


def test_start_worker_waits_for_market_before_starting_game() -> None:
    events: list[str] = []
    probe_counts = {
        int(Ports.MARKET_HTTP): 0,
        int(Ports.MARKET_RPC): 0,
        int(Ports.GAME_TCP): 0,
    }

    def probe(port: int) -> bool:
        probe_counts[port] += 1
        events.append(f"probe:{port}")
        return probe_counts[port] > 1

    def start_market(_root: str) -> FakeProcess:
        events.append("start:market")
        return FakeProcess(1001)

    def start_game(_root: str, *, mode: str) -> FakeProcess:
        assert mode == "modded"
        events.append("start:game")
        return FakeProcess(1002)

    observed = []
    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode="modded",
        start_market=True,
        start_game=True,
        readiness_timeout_sec=1,
        poll_interval_sec=0,
        probe=probe,
        start_market_fn=start_market,
        start_game_fn=start_game,
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert events.index("start:market") < events.index("start:game")
    assert events.count(f"probe:{int(Ports.MARKET_HTTP)}") >= 2
    assert events.count(f"probe:{int(Ports.MARKET_RPC)}") >= 2
    assert events.count(f"probe:{int(Ports.GAME_TCP)}") >= 2
    assert len(observed) == 1
    assert observed[0].succeeded is True
    assert observed[0].market_process.pid == 1001
    assert observed[0].game_process.pid == 1002


def test_start_worker_verifies_mod_runtime_after_game_readiness() -> None:
    events: list[object] = []
    snapshot = object()

    def probe(port: int) -> bool:
        events.append(("probe", port))
        return True

    def validate(process: FakeProcess) -> object:
        events.append(("verify", process.pid))
        return snapshot

    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode="modded",
        start_market=False,
        start_game=True,
        probe=probe,
        start_game_fn=lambda _root, *, mode: FakeProcess(1002),
        game_runtime_validator=validate,
    )
    observed = []
    worker.completed.connect(observed.append)

    worker.run()

    assert events == [("probe", int(Ports.GAME_TCP)), ("verify", 1002)]
    assert observed[0].game_ready is True
    assert observed[0].mod_runtime_snapshot is snapshot
    assert observed[0].mod_runtime_error is None
    assert observed[0].succeeded is True


@pytest.mark.parametrize(("version", "delayed"), [("261115.2", True), ("261125.3", False)])
def test_windows_previous_cold_start_deadlines_only_affect_progress(tmp_path, monkeypatch, version, delayed):
    from src.core import host

    monkeypatch.setattr(host, "IS_LINUX", False)
    (tmp_path / "package.json").write_text(f'{{"version":"{version}"}}', encoding="utf-8")
    elapsed = 0.0

    def sleep(seconds):
        nonlocal elapsed
        elapsed += seconds

    results = []
    worker = ServiceStartWorker(
        str(tmp_path), mode="vanilla", start_market=False, start_game=True,
        probe=lambda _port: elapsed >= 125, poll_interval_sec=1,
        start_game_fn=lambda _root, *, mode: FakeProcess(3),
        clock_fn=lambda: elapsed, sleep_fn=sleep,
    )
    worker.completed.connect(results.append)
    phases = []
    worker.phase_changed.connect(lambda role, phase: phases.append((role, phase)))
    worker.run()

    assert len(results) == 1 and results[0].game_ready
    assert (("game", "still_starting") in phases) is delayed


def test_start_worker_reports_mod_runtime_verification_failure() -> None:
    def fail_validation(_process: FakeProcess) -> object:
        raise RuntimeError("missing disabled marker")

    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode="modded",
        start_market=False,
        start_game=True,
        probe=lambda _port: True,
        start_game_fn=lambda _root, *, mode: FakeProcess(1002),
        game_runtime_validator=fail_validation,
    )
    observed = []
    worker.completed.connect(observed.append)

    worker.run()

    assert observed[0].game_process.pid == 1002
    assert observed[0].game_ready is True
    assert observed[0].game_error is None
    assert "missing disabled marker" in str(observed[0].mod_runtime_error)
    assert observed[0].succeeded is False


def test_start_worker_does_not_publish_ready_after_mod_verification_failure() -> None:
    phases: list[tuple[str, str]] = []
    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode="modded",
        start_market=False,
        start_game=True,
        probe=lambda _port: True,
        start_game_fn=lambda _root, *, mode: FakeProcess(1002),
        game_runtime_validator=lambda _process: None,
    )
    observed = []
    worker.phase_changed.connect(lambda service, phase: phases.append((service, phase)))
    worker.completed.connect(observed.append)

    worker.run()

    assert ("game", "verification_failed") in phases
    assert ("game", "ready") not in phases
    assert observed[0].game_ready is True
    assert "returned no evidence" in str(observed[0].mod_runtime_error)
    assert observed[0].succeeded is False


def test_start_worker_reports_delay_and_keeps_waiting_for_game() -> None:
    now = [0.0]
    game_started_at: list[float] = []
    observed = []

    def probe(port: int) -> bool:
        if port in (int(Ports.MARKET_HTTP), int(Ports.MARKET_RPC)):
            return now[0] >= 70.0
        return now[0] >= 150.0

    def sleep(seconds: float) -> None:
        now[0] += seconds

    def start_game(_root: str, *, mode: str) -> FakeProcess:
        assert mode == "vanilla"
        game_started_at.append(now[0])
        return FakeProcess(1002)

    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode="vanilla",
        start_market=True,
        start_game=True,
        readiness_timeout_sec=60,
        market_readiness_timeout_sec=300,
        poll_interval_sec=10,
        probe=probe,
        start_market_fn=lambda _root: FakeProcess(1001),
        start_game_fn=start_game,
        sleep_fn=sleep,
        clock_fn=lambda: now[0],
    )
    worker.completed.connect(observed.append)
    phases = []
    worker.phase_changed.connect(lambda role, phase: phases.append((role, phase)))

    worker.run()

    assert game_started_at == [70.0]
    assert now[0] == 150.0
    assert len(observed) == 1
    assert observed[0].market_ready is True
    assert phases.count(("game", "still_starting")) == 1
    assert phases[-1] == ("game", "ready")
    assert observed[0].game_ready and observed[0].succeeded


def test_start_worker_does_not_start_game_after_market_exits_by_default() -> None:
    game_start_calls: list[str] = []
    observed = []
    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode="vanilla",
        start_market=True,
        start_game=True,
        probe=lambda _port: False,
        start_market_fn=lambda _root: FakeProcess(1001, return_code=17),
        start_game_fn=lambda _root, *, mode: game_start_calls.append(mode),
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert game_start_calls == []
    assert len(observed) == 1
    assert observed[0].succeeded is False
    assert "17" in str(observed[0].market_error)
    assert "skipped" in str(observed[0].game_error).lower()


def test_start_worker_does_not_start_game_after_market_spawn_failure_by_default() -> None:
    game_start_calls: list[str] = []
    observed = []

    def fail_market_start(_root: str) -> FakeProcess:
        raise RuntimeError("market executable is unavailable")

    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode="vanilla",
        start_market=True,
        start_game=True,
        start_market_fn=fail_market_start,
        start_game_fn=lambda _root, *, mode: game_start_calls.append(mode),
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert game_start_calls == []
    assert len(observed) == 1
    assert observed[0].market_process is None
    assert observed[0].market_ready is False
    assert "market executable is unavailable" in str(observed[0].market_error)
    assert "skipped" in str(observed[0].game_error).lower()


def test_start_worker_can_continue_game_after_market_spawn_failure() -> None:
    events: list[str] = []
    observed = []

    def fail_market_start(_root: str) -> FakeProcess:
        events.append("start:market")
        raise RuntimeError("market executable is unavailable")

    def start_game(_root: str, *, mode: str) -> FakeProcess:
        assert mode == "vanilla"
        events.append("start:game")
        return FakeProcess(1002)

    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode="vanilla",
        start_market=True,
        start_game=True,
        continue_game_after_market_failure=True,
        probe=lambda port: port == int(Ports.GAME_TCP),
        start_market_fn=fail_market_start,
        start_game_fn=start_game,
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert events == ["start:market", "start:game"]
    assert len(observed) == 1
    assert observed[0].market_process is None
    assert observed[0].market_ready is False
    assert "market executable is unavailable" in str(observed[0].market_error)
    assert observed[0].game_process.pid == 1002
    assert observed[0].game_ready is True
    assert observed[0].game_error is None
    assert observed[0].succeeded is False


def test_start_worker_can_continue_game_after_market_exits_before_readiness() -> None:
    game_start_calls: list[str] = []
    observed = []
    market = FakeProcess(1001, return_code=17)

    def start_game(_root: str, *, mode: str) -> FakeProcess:
        game_start_calls.append(mode)
        return FakeProcess(1002)

    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode="vanilla",
        start_market=True,
        start_game=True,
        continue_game_after_market_failure=True,
        probe=lambda port: port == int(Ports.GAME_TCP),
        start_market_fn=lambda _root: market,
        start_game_fn=start_game,
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert game_start_calls == ["vanilla"]
    assert len(observed) == 1
    assert observed[0].market_process is market
    assert observed[0].market_ready is False
    assert "17" in str(observed[0].market_error)
    assert observed[0].game_process.pid == 1002
    assert observed[0].game_ready is True
    assert observed[0].game_error is None
    assert observed[0].succeeded is False


def test_start_worker_cancels_alive_unready_market_without_spawning_game() -> None:
    now = [0.0]
    observed = []
    process = FakeProcess(1001)
    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode=None,
        start_market=True,
        start_game=True,
        readiness_timeout_sec=0.01,
        probe=lambda _port: False,
        start_market_fn=lambda _root: process,
        start_game_fn=lambda *_args, **_kwargs: pytest.fail("Cancelled startup spawned Game."),
        clock_fn=lambda: now[0],
        sleep_fn=lambda _seconds: now.__setitem__(0, now[0] + 1),
    )
    worker.completed.connect(observed.append)
    worker.phase_changed.connect(
        lambda _, phase: worker.request_start_cancellation() if phase == "still_starting" else None
    )

    worker.run()

    assert len(observed) == 1
    assert observed[0].succeeded is False
    assert observed[0].cancelled
    assert observed[0].market_error is None
    assert observed[0].market_process is process
    assert process.poll() is None


def test_start_worker_game_only_uses_configured_port_and_never_probes_market() -> None:
    launched: list[tuple[str, str | None]] = []
    probed_ports: list[int] = []
    observed = []

    def start_game(_root: str, *, mode: str) -> FakeProcess:
        launched.append(("game", mode))
        return FakeProcess(1002)

    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode="vanilla",
        start_market=False,
        start_game=True,
        game_port=27555,
        probe=lambda port: probed_ports.append(port) is None,
        start_market_fn=lambda _root: (_ for _ in ()).throw(AssertionError("market launch")),
        start_game_fn=start_game,
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert launched == [("game", "vanilla")]
    assert probed_ports == [27555]
    assert len(observed) == 1
    assert observed[0].game_ready is True
    assert observed[0].market_process is None


def test_start_worker_market_only_uses_both_native_market_readiness_ports() -> None:
    launched: list[str] = []
    probed_ports: list[int] = []
    observed = []

    def start_market(_root: str) -> FakeProcess:
        launched.append("market")
        return FakeProcess(1001)

    worker = ServiceStartWorker(
        "C:/Games/EveJS",
        mode=None,
        start_market=True,
        start_game=False,
        probe=lambda port: probed_ports.append(port) is None,
        start_market_fn=start_market,
        start_game_fn=lambda _root, *, mode: (_ for _ in ()).throw(AssertionError("game launch")),
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert launched == ["market"]
    assert probed_ports == [int(Ports.MARKET_HTTP), int(Ports.MARKET_RPC)]
    assert len(observed) == 1
    assert observed[0].market_ready is True
    assert observed[0].game_process is None


def test_stop_worker_stops_game_before_market_without_blocking_callers() -> None:
    events: list[str] = []

    class OrderedProcess(FakeProcess):
        def __init__(self, pid: int, name: str) -> None:
            super().__init__(pid)
            self.name = name

        def terminate(self) -> None:
            events.append(self.name)
            super().terminate()

    game = OrderedProcess(1001, "game")
    market = OrderedProcess(1002, "market")
    observed = []
    worker = ServiceStopWorker(
        game,
        market,
        game_graceful_timeout_sec=1,
        market_graceful_timeout_sec=1,
        poll_interval_sec=0,
        graceful_game_stop_fn=request_terminate,
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert events == ["game", "market"]
    assert len(observed) == 1
    assert observed[0].game_stopped is True
    assert observed[0].market_stopped is True
    assert observed[0].succeeded is True


def test_stop_worker_skips_absent_and_dead_processes() -> None:
    dead_market = FakeProcess(1002, return_code=0)
    observed = []
    worker = ServiceStopWorker(None, dead_market)
    worker.completed.connect(observed.append)

    worker.run()

    assert dead_market.terminate_calls == 0
    assert len(observed) == 1
    assert observed[0].game_stopped is True
    assert observed[0].market_stopped is True


def test_stop_worker_force_kill_does_not_inherit_launcher_stdin(
    monkeypatch,
) -> None:
    observed: dict[str, object] = {}

    def fake_run(*_args: object, **kwargs: object) -> subprocess.CompletedProcess:
        observed.update(kwargs)
        return subprocess.CompletedProcess([], 0)

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert ServiceStopWorker._default_force_kill(FakeProcess(4242)) is True
    assert observed["stdin"] is subprocess.DEVNULL
    assert observed["timeout"] == 5


def test_stop_worker_reports_one_result_for_injected_force_kill_success() -> None:
    game = FakeProcess(1001)
    forced: list[int] = []
    observed = []

    def terminate_without_exit() -> None:
        game.terminate_calls += 1

    game.terminate = terminate_without_exit

    def force_kill(process: FakeProcess) -> bool:
        forced.append(process.pid)
        process.return_code = 9
        return True

    worker = ServiceStopWorker(
        game,
        None,
        game_graceful_timeout_sec=0.01,
        poll_interval_sec=0,
        force_kill_fn=force_kill,
        graceful_game_stop_fn=request_terminate,
        clock_fn=iter((0.0, 1.0, 1.0)).__next__,
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert forced == [1001]
    assert len(observed) == 1
    assert observed[0].game_stopped is True
    assert observed[0].game_error == (
        "Game service stopped without verified graceful cleanup; persisted state "
        "may be incomplete."
    )
    assert observed[0].succeeded is False


def test_stop_worker_reports_one_result_for_injected_force_kill_failure() -> None:
    game = FakeProcess(1001)
    observed = []

    def terminate_without_exit() -> None:
        game.terminate_calls += 1

    game.terminate = terminate_without_exit
    worker = ServiceStopWorker(
        game,
        None,
        game_graceful_timeout_sec=0.01,
        poll_interval_sec=0,
        force_kill_fn=lambda _process: False,
        graceful_game_stop_fn=request_terminate,
        clock_fn=iter((0.0, 1.0, 1.0)).__next__,
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert len(observed) == 1
    assert observed[0].game_stopped is False
    assert observed[0].game_error == "Forced service shutdown failed."


@pytest.mark.parametrize(
    ("command_seconds", "signal_after", "settled"),
    [(0.2, 0.4, True), (4.8, 4.95, True), (4.8, 5.05, False), (4.8, None, False)],
)
def test_accepted_force_and_owned_exit_share_the_existing_shutdown_budget(
    command_seconds: float, signal_after: float | None, settled: bool,
) -> None:
    now = [100.0]
    force_starts: list[float] = []
    results = []

    class SettlingProcess(FakeProcess):
        def poll(self) -> int | None:
            if force_starts and signal_after is not None and now[0] >= force_starts[0] + signal_after:
                return 1
            return None

    game = SettlingProcess(4242)

    def sleep(seconds: float) -> None:
        now[0] += seconds

    def force(owned: FakeProcess) -> bool:
        assert owned is game
        force_starts.append(now[0])
        now[0] += command_seconds
        return True

    worker = ServiceStopWorker(
        game,
        None,
        game_graceful_timeout_sec=2.0,
        poll_interval_sec=0.25,
        graceful_game_stop_fn=lambda _process: True,
        force_kill_fn=force,
        clock_fn=lambda: now[0],
        sleep_fn=sleep,
    )
    worker.completed.connect(results.append)

    worker.run()

    assert force_starts == [102.0]
    assert len(results) == 1
    assert results[0].game_stopped is settled
    assert results[0].succeeded is False
    elapsed = now[0] - force_starts[0]
    if settled:
        assert signal_after is not None and signal_after <= elapsed <= 5.0
        assert results[0].game_error == (
            "Game service stopped without verified graceful cleanup; persisted state may be incomplete."
        )
    else:
        assert elapsed == pytest.approx(5.0)
        assert results[0].game_error == "Service did not exit after forced shutdown."


def test_stop_worker_uses_graceful_request_only_for_game_process() -> None:
    events: list[str] = []

    class OrderedProcess(FakeProcess):
        def __init__(self, pid: int, name: str) -> None:
            super().__init__(pid)
            self.name = name

        def terminate(self) -> None:
            events.append(f"terminate:{self.name}")
            super().terminate()

    game = OrderedProcess(1001, "game")
    market = OrderedProcess(1002, "market")

    def request_game(process: FakeProcess) -> bool:
        events.append(f"ctrl-break:{process.pid}")
        process.return_code = 0
        return True

    worker = ServiceStopWorker(
        game,
        market,
        graceful_game_stop_fn=request_game,
    )
    worker.run()

    assert events == ["ctrl-break:1001", "terminate:market"]
    assert game.terminate_calls == 0
    assert market.terminate_calls == 1


def test_stop_worker_force_kills_exact_process_when_graceful_request_fails() -> None:
    game = FakeProcess(4242)
    forced: list[int] = []

    def force_kill(process: FakeProcess) -> bool:
        forced.append(process.pid)
        process.return_code = 9
        return True

    observed = []
    worker = ServiceStopWorker(
        game,
        None,
        graceful_game_stop_fn=lambda _process: False,
        force_kill_fn=force_kill,
    )
    worker.completed.connect(observed.append)
    worker.run()

    assert forced == [4242]
    assert game.terminate_calls == 0
    assert observed[0].game_stopped is True
    assert observed[0].game_error == (
        "Game service stopped without verified graceful cleanup; persisted state "
        "may be incomplete."
    )
    assert observed[0].succeeded is False


def test_stop_worker_never_force_kills_when_operation_disallows_it() -> None:
    game = FakeProcess(4242)
    forced: list[int] = []
    observed = []
    worker = ServiceStopWorker(
        game,
        None,
        graceful_game_stop_fn=lambda _process: False,
        force_kill_fn=lambda process: forced.append(process.pid) is None,
        allow_force_game_kill=False,
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert forced == []
    assert game.poll() is None
    assert observed[0].game_stopped is False
    assert observed[0].game_error == (
        "Service rejected the graceful shutdown request."
    )


def test_stop_worker_never_force_kills_after_mod_restart_timeout() -> None:
    game = FakeProcess(4242)
    forced: list[int] = []
    observed = []
    worker = ServiceStopWorker(
        game,
        None,
        game_graceful_timeout_sec=0.01,
        poll_interval_sec=0,
        graceful_game_stop_fn=lambda _process: True,
        force_kill_fn=lambda process: forced.append(process.pid) is None,
        allow_force_game_kill=False,
        clock_fn=iter((0.0, 1.0)).__next__,
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert forced == []
    assert game.poll() is None
    assert observed[0].game_stopped is False
    assert observed[0].game_error == (
        "Service did not exit before the graceful shutdown deadline; "
        "forced shutdown is disabled for this operation."
    )


def test_stop_worker_allows_game_cleanup_to_finish_after_full_hook_budget() -> None:
    game = FakeProcess(4242)
    now = [0.0]
    forced: list[int] = []
    observed = []

    def poll() -> int | None:
        return 0 if now[0] >= 90 else None

    def sleep(seconds: float) -> None:
        now[0] += seconds

    game.poll = poll
    worker = ServiceStopWorker(
        game,
        None,
        poll_interval_sec=10,
        graceful_game_stop_fn=lambda _process: True,
        force_kill_fn=lambda process: forced.append(process.pid) is None,
        sleep_fn=sleep,
        clock_fn=lambda: now[0],
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert now[0] == 90
    assert forced == []
    assert observed[0].game_stopped is True
    assert observed[0].game_error is None
    assert observed[0].succeeded is True


def test_stop_worker_reports_nonzero_graceful_game_exit_but_clears_ownership() -> None:
    game = FakeProcess(4242)
    forced: list[int] = []
    observed = []

    def request_game(process: FakeProcess) -> bool:
        process.return_code = 17
        return True

    worker = ServiceStopWorker(
        game,
        None,
        graceful_game_stop_fn=request_game,
        force_kill_fn=lambda process: forced.append(process.pid) is None,
    )
    worker.completed.connect(observed.append)

    worker.run()

    assert forced == []
    assert len(observed) == 1
    assert observed[0].game_stopped is True
    assert observed[0].game_error == (
        "Game service exited with code 17 during graceful shutdown."
    )
    assert observed[0].succeeded is False
