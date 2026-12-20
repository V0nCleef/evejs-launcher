"""Policy-gated managed Docker Compose lifecycle operations."""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
import hashlib
import json
import logging
import re
import socket
from threading import Event
import time
import uuid
from typing import Any, Callable, Mapping

from src.core.evejs_compatibility import (
    EveJSSetupRequired,
    SHARED_STORE_EVEJS_VERSIONS,
    require_completed_evejs_setup,
)
from src.core.mod_evejs_compatibility import installed_evejs_version
from src.core.runtime.docker_cli import (
    DockerCommandError,
    redact_docker_diagnostic,
)
from src.core.runtime.docker_compose import (
    ComposeConfig,
    ComposeTarget,
    ContainerRecord,
    PERSISTENCE_OWNER_LEASE_ENV,
    docker_container_runtime_identity,
)
from src.core.runtime.data import docker_project_identity
from src.core.runtime.endpoints import Endpoint, RuntimeEndpoints
from src.core.runtime.game_readiness import probe_game_greeting
from src.core.service_status import DockerControlPolicy, ServiceState

log = logging.getLogger(__name__)


def probe_docker_game(endpoint: Endpoint) -> bool:
    return probe_game_greeting(endpoint.host, endpoint.port)


def _probe_docker_health_http(endpoint: Endpoint, *, market: bool) -> bool:
    """Read a bounded health response from an attested host publication."""
    timeout = 1.0
    deadline = time.monotonic() + timeout
    try:
        with socket.create_connection((endpoint.host, endpoint.port), timeout=timeout) as connection:
            connection.sendall(b"GET /health HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n")
            response = bytearray()
            while len(response) < 8192:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                connection.settimeout(remaining)
                chunk = connection.recv(8192 - len(response))
                if not chunk:
                    break
                response.extend(chunk)
            header, separator, body = response.partition(b"\r\n\r\n")
            status = header.split(b"\r\n", 1)[0].split()
            if not separator or len(status) < 2 or not status[0].startswith(b"HTTP/") or not 200 <= int(status[1]) < 300:
                return False
            if not market:
                return True
            result = json.loads(body)
            data = result.get("data") if isinstance(result, dict) else None
            return isinstance(data, dict) and result.get("ok") is True and data.get("status") == "ok"
    except (OSError, ValueError):
        return False


def probe_docker_proxy(endpoint: Endpoint) -> bool:
    return _probe_docker_health_http(endpoint, market=False)


def probe_docker_market(endpoint: Endpoint) -> bool:
    return _probe_docker_health_http(endpoint, market=True)


def probe_bound_service_endpoints(target, inspector, record, endpoints, *, game_probe, http_probe, market_probe) -> bool:
    """Verify both the semantic service and its association with this container."""
    if not isinstance(endpoints, RuntimeEndpoints) or record.raw_state != "running":
        return False
    try:
        engine_endpoint = inspector.local_publication_endpoint(target)
        if engine_endpoint is None:
            return False
        runtime = inspector.container_runtime_id_and_identity(target, record)
        if runtime is None:
            return False
        publications = inspector.container_tcp_publications(target, record, runtime[0])
        if record.service == "server":
            healthy = (endpoints.game in publications and endpoints.proxy in publications
                       and game_probe(endpoints.game) and http_probe(endpoints.proxy))
        elif record.service == "market":
            healthy = endpoints.market in publications and market_probe(endpoints.market)
        else:
            return False
        return (healthy and inspector.container_runtime_id_and_identity(target, record) == runtime
                and inspector.local_publication_endpoint(target) == engine_endpoint)
    except (DockerCommandError, OSError, ValueError):
        return False


class DockerLifecycleAction(Enum):
    """The only ordinary Compose lifecycle actions exposed by the launcher."""

    START_MARKET = "start_market"
    START_GAME = "start_game"
    START_STACK = "start_stack"
    STOP_GAME = "stop_game"
    STOP_MARKET = "stop_market"
    STOP_ALL = "stop_all"
    RESTART_GAME = "restart_game"
    RECREATE_GAME = "recreate_game"
    RECREATE_STACK = "recreate_stack"


_COMMANDS: Mapping[DockerLifecycleAction, tuple[str, ...]] = {
    DockerLifecycleAction.RECREATE_STACK: ("up", "-d", "--force-recreate", "market", "server"),
    DockerLifecycleAction.START_MARKET: ("up", "-d", "market"),
    DockerLifecycleAction.START_GAME: ("up", "-d", "server"),
    DockerLifecycleAction.START_STACK: ("up", "-d", "server"),
    DockerLifecycleAction.STOP_GAME: ("stop", "server"),
    DockerLifecycleAction.STOP_MARKET: ("stop", "market"),
    DockerLifecycleAction.STOP_ALL: ("stop", "server", "market"),
    DockerLifecycleAction.RESTART_GAME: ("restart", "server"),
    DockerLifecycleAction.RECREATE_GAME: (
        "up", "-d", "--no-deps", "--force-recreate", "server",
    ),
}
# Deliberately separate from readiness: initial up and Compose grace periods can
# exceed ordinary observation bounds. Callers can inject only these fixed actions.
_COMMAND_TIMEOUTS: Mapping[DockerLifecycleAction, float] = {
    DockerLifecycleAction.RECREATE_STACK: 180.0,
    DockerLifecycleAction.START_MARKET: 180.0,
    DockerLifecycleAction.START_GAME: 180.0,
    DockerLifecycleAction.START_STACK: 180.0,
    DockerLifecycleAction.STOP_GAME: 75.0,
    DockerLifecycleAction.STOP_MARKET: 60.0,
    DockerLifecycleAction.STOP_ALL: 75.0,
    DockerLifecycleAction.RESTART_GAME: 75.0,
    DockerLifecycleAction.RECREATE_GAME: 180.0,
}
_MOD_RUNTIME_INSPECT_FORMAT = (
    "{{.Id}}\t{{.State.StartedAt}}\t{{.State.Running}}\t{{json .Config.Env}}"
)
_GAME_START_ACTIONS = frozenset({
    DockerLifecycleAction.START_GAME, DockerLifecycleAction.START_STACK,
    DockerLifecycleAction.RESTART_GAME, DockerLifecycleAction.RECREATE_GAME,
    DockerLifecycleAction.RECREATE_STACK,
})
_STARTUP_SERVICES = {
    DockerLifecycleAction.START_MARKET: ("market",),
    DockerLifecycleAction.START_GAME: ("server", "market"),
    DockerLifecycleAction.START_STACK: ("server", "market"),
    DockerLifecycleAction.RESTART_GAME: ("server",),
    DockerLifecycleAction.RECREATE_GAME: ("server", "market"),
    DockerLifecycleAction.RECREATE_STACK: ("server", "market"),
}
_STOP_SERVICES = {
    DockerLifecycleAction.STOP_GAME: ("server",),
    DockerLifecycleAction.STOP_MARKET: ("market",),
    DockerLifecycleAction.STOP_ALL: ("server", "market"),
}
_STARTUP_POLL_INTERVAL_SEC = 2.0
_LU_CANCEL_BOOT_TIMEOUT_SEC = 600.0
# Docker may step its guest clock during startup. The shared GameStore's
# supported lease setting keeps its ownership fence intact across those steps.
_GAME_LEASE_OVERRIDE = json.dumps({"services": {"server": {"environment": {
    PERSISTENCE_OWNER_LEASE_ENV: "${" + PERSISTENCE_OWNER_LEASE_ENV + ":-300000}",
}}}}).encode("utf-8")
_GAME_ATTEMPT_FORMAT = (
    "{{.Id}}\t{{.State.StartedAt}}\t{{.State.Status}}\t{{.State.ExitCode}}\t{{.State.OOMKilled}}"
)
_WORLD_LEASE_FAILURE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}T[0-9:.]{8,18}Z) [ \t]*"
    r"code: 'PERSISTENCE_OWNER_(?:LEASE_LOST|STALE)',\r?\n\S+ [ \t]*ownerRole: 'world',",
    re.MULTILINE,
)


@dataclass(frozen=True)
class _GameAttempt:
    container_id: str
    started_at: str
    status: str
    exit_code: int
    oom_killed: bool


class _StartupRuntimeChanged(RuntimeError):
    """The Docker runtime no longer matches this startup attempt."""


@dataclass(frozen=True)
class DockerLifecycleResult:
    """Bounded lifecycle outcome for the GUI worker boundary."""

    action: DockerLifecycleAction
    succeeded: bool
    records: Mapping[str, ContainerRecord] | None = None
    error: str | None = None
    target_identity: str | None = None
    server_node_options_sha256: str | None = None
    game_runtime_identity: str | None = None
    diagnostic_code: str | None = None
    immutable_images: tuple[tuple[str, str], ...] = ()
    pending: bool = False
    cancelled: bool = False
    sample_started_monotonic_ns: int | None = None
    startup_runtimes: tuple[tuple[str, str], ...] = ()


class ManagedComposeController:
    """Execute the narrowly allowlisted managed Compose lifecycle contract."""

    def __init__(
        self, target: ComposeTarget, inspector: Any, runner: Any, *,
        policy: DockerControlPolicy, readiness_timeout_sec: float = 60.0,
        command_timeouts: Mapping[DockerLifecycleAction, float] | None = None,
        poll_interval_sec: float = 0.25, clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
        endpoint_probe: Callable[[Endpoint], bool] = probe_docker_game,
        http_probe: Callable[[Endpoint], bool] = probe_docker_proxy,
        market_probe: Callable[[Endpoint], bool] = probe_docker_market,
        expected_target_identity: str | None = None,
        expected_stop_runtimes: Mapping[str, str] | None = None,
        before_game_start=None,
        preload_review=None,
        lifecycle_lease=None,
        verification_only: bool = False,
        installation_profile_id: str | None = None,
        lu_selected: bool = False,
    ) -> None:
        if policy is not DockerControlPolicy.MANAGED:
            raise PermissionError("Docker lifecycle requires Managed control policy.")
        self._target, self._inspector, self._runner = target, inspector, runner
        self._timeout = max(0.01, float(readiness_timeout_sec))
        supplied = command_timeouts or {}
        self._command_timeouts = {
            action: max(0.01, float(supplied.get(action, timeout)))
            for action, timeout in _COMMAND_TIMEOUTS.items()
        }
        self._interval, self._clock, self._sleep = max(0.0, float(poll_interval_sec)), clock_fn, sleep_fn
        self._endpoint_probe = endpoint_probe
        self._http_probe = http_probe
        self._market_probe = market_probe
        self._expected_target_identity = expected_target_identity
        self._expected_stop_runtimes = dict(expected_stop_runtimes or {})
        self._config: Any | None = None
        self._before_game_start = before_game_start
        self._preload_review = preload_review
        self._lifecycle_lease = lifecycle_lease
        self._verification_only = verification_only
        self._lu_selected = lu_selected
        self._lu_probe = None
        self._profile_id = (installation_profile_id if isinstance(installation_profile_id, str)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", installation_profile_id) else "unassigned")
        self._operation_id = ""
        self._started = time.monotonic()
        self._startup_progress: Callable[[DockerLifecycleResult], None] | None = None
        self._startup_cancellation: Event | None = None
        self._startup_identities: dict[str, tuple[str, str]] = {}
        self._startup_stop_roles: set[str] = set()

    def watch_startup(self, progress: Callable[[DockerLifecycleResult], None], cancellation: Event) -> None:
        """Let the lifecycle worker own an ordinary start until ready or cancelled."""
        self._startup_progress, self._startup_cancellation = progress, cancellation

    def _startup_cancelled(
        self, action: DockerLifecycleAction, target_identity: str | None,
        records: Mapping[str, ContainerRecord] | None = None,
    ) -> DockerLifecycleResult | None:
        cancellation = self._startup_cancellation
        if not self._verification_only and action in _STARTUP_SERVICES and cancellation is not None and cancellation.is_set():
            return self._cancelled_result(action, target_identity, records)
        return None

    def _cancelled_result(self, action, target_identity, records) -> DockerLifecycleResult:
        return DockerLifecycleResult(action, False, records=records, target_identity=target_identity,
                                     diagnostic_code="startup_cancelled", cancelled=True,
                                     startup_runtimes=tuple((role, identity) for role, (_, identity)
                                         in self._startup_identities.items() if role in self._startup_stop_roles))

    def _lu_cancelling(self) -> bool:
        return (self._lu_probe is not None and self._startup_cancellation is not None
                and self._startup_cancellation.is_set())

    def _trace(self, action, stage, *, target=None, records=None, reason=""):
        states = ",".join(f"{name}:{record.state.value}:{record.short_id or 'absent'}"
            for name, record in sorted((records or {}).items()) if name in {"server", "market"})
        log.info("Docker lifecycle operation=%s installation=%s action=%s stage=%s elapsed=%.2f "
                 "readiness_budget=%.1f read_only=%s target=%s states=%s reason=%s",
                 self._operation_id, self._profile_id, action.value, stage,
                 time.monotonic() - self._started, self._timeout, self._verification_only,
                 target or self._expected_target_identity or "unresolved", states or "unobserved", reason or "none")

    def execute(self, action: DockerLifecycleAction) -> DockerLifecycleResult:
        """Preflight, mutate once, then poll authoritative Compose state."""
        if not isinstance(action, DockerLifecycleAction):
            raise ValueError("Docker lifecycle action is not allowed.")
        self._operation_id, self._started = uuid.uuid4().hex, time.monotonic()
        self._startup_identities.clear()
        self._startup_stop_roles.clear()
        self._trace(action, "preflight")
        result = None
        runner, inspector = self._runner, self._inspector
        try:
            if action in _STARTUP_SERVICES and not self._verification_only:
                from ..lu_stopped_volume import Gate, Refused, pinned, selected
                if selected(self._target, self._lu_selected):
                    from .docker_compose import ComposeInspector
                    try:
                        self._runner = pinned(runner, self._target)
                    except Refused as error:
                        result = DockerLifecycleResult(action,False,error=str(error),
                            target_identity=self._expected_target_identity,diagnostic_code="lu_world_held")
                        return result
                    self._inspector = ComposeInspector(self._runner)
                    self._lu_probe = Gate(self._runner,self._target)
            if self._lu_probe is None:
                result = self._execute_with_lease(action)
            else:
                # A roster query may already own a Compose one-off and touch
                # Game's SQLite index. Drain it on the worker before preflight.
                from ..mod_lifecycle_lock import DockerOfflineExportBusyError, pause_docker_offline_exports
                try:
                    with pause_docker_offline_exports(self._target.project_directory):
                        result = self._execute_with_lease(action)
                except DockerOfflineExportBusyError:
                    result = DockerLifecycleResult(
                        action, False, error="The launcher is still reading the pilot list. Wait for it to finish and try again.",
                        target_identity=self._expected_target_identity, diagnostic_code="lu_roster_busy",
                    )
            if (self._lu_cancelling() and self._startup_stop_roles and not result.succeeded
                    and not result.cancelled and result.diagnostic_code != "cancel_unverified"):
                # Cancellation may race a failed CLI command or an inspection
                # failure. A deferred window close must not issue Stop All.
                result = replace(result, diagnostic_code="cancel_unverified", startup_runtimes=(),
                    error=(result.error or "LU Docker startup could not be verified.")
                          + " Automatic stop was withheld. Check the service consoles before retrying.")
            return result
        finally:
            self._runner, self._inspector, self._lu_probe = runner, inspector, None
            self._trace(action, "finished", target=getattr(result, "target_identity", None),
                records=getattr(result, "records", None), reason=(
                    "verified" if result is not None and result.succeeded else
                    getattr(result, "diagnostic_code", None) or "operation_failed"))

    def _check_lu_mods(self):
        if self._lu_probe is not None or self._lu_selected:
            from ..mod_preload_review import require_lu_market_isolation
            require_lu_market_isolation(self._target.project_directory)

    def _execute_with_lease(self, action):
        if self._before_game_start is None and self._preload_review is None:
            return self._execute(action)
        from src.core.mod_lifecycle_lock import acquire_mod_lifecycle_lock
        if self._lifecycle_lease is not None:
            if self._lifecycle_lease.released or self._lifecycle_lease.root != self._target.project_directory.resolve():
                raise RuntimeError("The retained Docker preparation lease no longer owns this root.")
            return self._execute(action)
        with acquire_mod_lifecycle_lock(self._target.project_directory):
            return self._execute(action)

    def _execute(self, action: DockerLifecycleAction) -> DockerLifecycleResult:
        if not isinstance(action, DockerLifecycleAction):
            raise ValueError("Docker lifecycle action is not allowed.")
        cancelled = self._startup_cancelled(action, None)
        if cancelled is not None:
            return cancelled
        if action not in (DockerLifecycleAction.STOP_GAME, DockerLifecycleAction.STOP_MARKET, DockerLifecycleAction.STOP_ALL):
            try:
                require_completed_evejs_setup(self._target.project_directory)
            except EveJSSetupRequired as exc:
                return DockerLifecycleResult(
                    action, False, error=str(exc), target_identity=self._expected_target_identity,
                    diagnostic_code="evejs_setup_required",
                )
        preflight = self._inspector.preflight(self._target)
        if not preflight.ok or preflight.records is None:
            return DockerLifecycleResult(
                action,
                False,
                error=_diagnostic(preflight.diagnostics),
                target_identity=self._expected_target_identity,
            )
        self._config = getattr(preflight, "config", None)
        services = getattr(self._config, "services", {})
        if action in {DockerLifecycleAction.START_GAME, DockerLifecycleAction.START_MARKET,
                      DockerLifecycleAction.START_STACK, DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK,
                      DockerLifecycleAction.RESTART_GAME}:
            self._timeout = min(900.0, max(self._timeout, *(float(getattr(service, "readiness_budget_sec", 0.0))
                                                        for service in services.values()))) if services else self._timeout
        target_identity = docker_project_identity(
            self._target,
            getattr(self._config, "project_name", None),
            config=self._config,
        )
        if (
            self._expected_target_identity is not None
            and target_identity != self._expected_target_identity
        ):
            return DockerLifecycleResult(
                action,
                False,
                error="Docker target changed before the lifecycle operation could run.",
                target_identity=target_identity,
            )
        if action is DockerLifecycleAction.STOP_MARKET and not _safely_stopped(preflight.records.get("server")):
            return DockerLifecycleResult(action, False, records=preflight.records,
                                         error="Server state is not safely stopped; Market was not stopped.",
                                         target_identity=target_identity)
        if docker_project_identity(
            self._target,
            getattr(self._config, "project_name", None),
            config=self._config,
        ) != target_identity:
            return DockerLifecycleResult(
                action,
                False,
                error="Docker target changed before the lifecycle operation could run.",
                target_identity=target_identity,
            )
        if action not in {DockerLifecycleAction.STOP_GAME,DockerLifecycleAction.STOP_MARKET,DockerLifecycleAction.STOP_ALL}:
            from .docker_mod_images import require_current_image_bases
            try:
                require_current_image_bases(self._target,self._inspector,self._runner)
            except (DockerCommandError,OSError,ValueError) as exc:
                return DockerLifecycleResult(action,False,records=preflight.records,
                    error=_diagnostic(exc),target_identity=target_identity,diagnostic_code="base_image_changed")
        if self._verification_only:
            self._trace(action, "read_only_verification", target=target_identity)
            return self._poll(action, target_identity)
        cancelled = self._startup_cancelled(action, None, preflight.records)
        if cancelled is not None:
            return cancelled
        previous_runtime = None
        last_command_started = False
        try:
            if (self._startup_progress is not None and action in _STARTUP_SERVICES
                    and isinstance(self._config, ComposeConfig)
                    and self._inspector.local_publication_endpoint(self._target) is None):
                return DockerLifecycleResult(action, False, target_identity=target_identity,
                    error="Select a local Docker engine before starting the managed project.",
                    diagnostic_code="docker_engine_not_local")
            # A plain restart reuses the old container's mounts. Compose
            # config alone is not proof of what that container actually sees.
            review = self._preload_review if action in _STARTUP_SERVICES else None
            if action in _STARTUP_SERVICES:
                self._check_lu_mods()
            fresh_binds = action in {DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK} or (
                action is not DockerLifecycleAction.RESTART_GAME
                and not getattr(preflight.records.get("server"), "exists", False)
            )
            if review:
                # A reused container cannot prove fresh project binds. Still
                # enforce package safety before reusing a prepared runtime.
                review(self._config if fresh_binds else None, self._inspector)
            command = _COMMANDS[action]
            if action in (DockerLifecycleAction.STOP_GAME, DockerLifecycleAction.STOP_ALL):
                from ..lu_stopped_volume import selected
                lu = selected(self._target, self._lu_selected)
                if action is DockerLifecycleAction.STOP_ALL and (self._expected_stop_runtimes or lu):
                    return self._stop_stack_in_order(preflight.records, target_identity, lu=lu)
                if lu and action is DockerLifecycleAction.STOP_GAME:
                    if self._expected_stop_runtimes and self._expected_stop_runtimes.keys() != {"server"}:
                        raise ValueError("The requested stop does not match the cancelled startup services.")
                    if self._expected_stop_runtimes or not _safely_stopped(preflight.records.get("server")):
                        self._stop_lu_game(self._stop_binding("server", preflight.records), target_identity)
                    return self._poll(action, target_identity)
            if self._expected_stop_runtimes:
                roles = _STOP_SERVICES.get(action, ())
                if len(roles) != 1 or self._expected_stop_runtimes.keys() != set(roles):
                    raise ValueError("The requested stop does not match the cancelled startup services.")
                binding = self._stop_binding(roles[0], preflight.records)
                if action is DockerLifecycleAction.STOP_MARKET:
                    self._stop_checked_market(binding, target_identity)
                    return self._poll(action, target_identity)
                if not self._target_matches(target_identity):
                    raise ValueError("The Docker project changed before the selected runtime could be stopped.")
                self._runner.run(("stop", binding[0]), cwd=self._target.project_directory,
                                 timeout=self._command_timeouts[action])
                return self._poll(action, target_identity)
            self._trace(action, "command", target=target_identity,
                reason="explicit_stop" if action in {DockerLifecycleAction.STOP_GAME, DockerLifecycleAction.STOP_MARKET,
                    DockerLifecycleAction.STOP_ALL} else "authorized_start_or_restart")
            preparing = self._before_game_start is not None and action in _GAME_START_ACTIONS
            replace_game = action in {DockerLifecycleAction.RESTART_GAME, DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK}
            stop_game = action is DockerLifecycleAction.RECREATE_STACK or (
                preparing and replace_game and not _safely_stopped(preflight.records.get("server")))
            if self._lu_probe is not None:
                expected = None
                game_record = preflight.records.get("server")
                if stop_game and not _safely_stopped(game_record):
                    observed = self._game_attempt(game_record)
                    if observed is None or observed.status != "running":
                        raise ValueError("The LU Game runtime changed. Stop All before retrying.")
                    expected = (observed.container_id, observed.started_at)
                exact_server = self._lu_probe.verify(stop_runtime=expected)
                if action is DockerLifecycleAction.RECREATE_STACK and (
                        exact_server or self._lu_probe.has_running_market()
                        or any(not _safely_stopped(preflight.records.get(k)) for k in ("market","server"))):
                    raise ValueError("Choose Stop All, wait for Game and Market to stop, then retry stack recreation.")
                cancelled = self._startup_cancelled(action, None, preflight.records)
                if cancelled is not None:
                    return cancelled
                if exact_server and not self._target_matches(target_identity):
                    raise ValueError("The LU Docker project changed before stopping Game.")
            if stop_game:
                # The authorized mod-image transition stops only Game before
                # replacing Market, then Compose honors normal health dependencies.
                self._trace(action, "stop_game", target=target_identity, reason="authorized_mod_recreation")
                if self._lu_probe is None:
                    self._runner.run(self._target.compose_args(self._runner.executable, "stop", "server"),
                                     cwd=self._target.project_directory, timeout=75.0)
                elif exact_server:
                    epoch = docker_container_runtime_identity(exact_server, expected[1],
                                                              expected_short_id=game_record.short_id)
                    self._stop_lu_game((exact_server, epoch), target_identity)
                stopped = self._inspector.status(self._target)
                if not _safely_stopped(stopped.get("server")):
                    raise ValueError("Game did not stop; mod preparation was refused.")
                if self._lu_probe is not None and exact_server:
                    self._lu_probe.verify()
            start_market = action is DockerLifecycleAction.RECREATE_STACK or (
                (preparing or action is DockerLifecycleAction.RECREATE_GAME
                 or (self._startup_cancellation is not None and action in {
                     DockerLifecycleAction.START_GAME, DockerLifecycleAction.START_STACK,
                 }))
                and not self._service_ready("market", preflight.records.get("market"))
            )
            retained_init = False
            if (self._lu_probe is not None and not exact_server
                    and action in {DockerLifecycleAction.START_GAME, DockerLifecycleAction.START_STACK,
                                   DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK}
                    and all(preflight.records.get(k) and preflight.records[k].raw_state=="exited"
                            for k in ("init","market","server"))):
                retained_init = self._lu_probe.retain_init(preflight.records)
            if start_market or retained_init:
                start_market = True
                market_command = (("up","-d","--force-recreate","market") if action is DockerLifecycleAction.RECREATE_STACK
                                  else ("up","-d","market"))
                if retained_init:
                    if not self._target_matches(target_identity):
                        raise ValueError("The LU Docker project changed before starting Market.")
                    cancelled = self._startup_cancelled(action, None, preflight.records)
                    if cancelled is not None:
                        return cancelled
                    market_command = (*market_command[:2],"--no-deps",*market_command[2:])
                if _safely_stopped(preflight.records.get("market")):
                    self._startup_stop_roles.add("market")
                try:
                    self._check_lu_mods()
                    if self._lu_probe is not None:
                        cancelled = self._startup_cancelled(action, None, preflight.records)
                        if cancelled is not None:
                            return cancelled
                    self._runner.run(self._target.compose_args(self._runner.executable,*market_command),
                                     cwd=self._target.project_directory,timeout=180.0)
                except DockerCommandError as exc:
                    replaced_market = (preflight.records.get("market")
                                       if action is DockerLifecycleAction.RECREATE_STACK else None)
                    if not self._startup_command_still_running(action, ("market",), exc, replaced=replaced_market):
                        raise
                market_result = self._poll(DockerLifecycleAction.START_MARKET, target_identity, startup_action=action)
                if not market_result.succeeded:
                    return replace(market_result,action=action)
                if action is DockerLifecycleAction.RECREATE_STACK:
                    command = _COMMANDS[DockerLifecycleAction.RECREATE_GAME]
                if retained_init or (self._lu_probe is not None and "market" in self._startup_stop_roles):
                    # Bind the actual Market start and avoid running init twice.
                    # Its first run can open and update the timestamp on Game's WAL index.
                    market_record = (market_result.records or {}).get("market")
                    epoch = self._inspector.container_runtime_id_and_identity(self._target, market_record) if market_record else None
                    if (not epoch or self._startup_identities.get("market",(None,epoch[1]))[1]!=epoch[1]):
                        raise ValueError("The selected LU Market changed while starting.")
                    self._lu_probe.started_market = epoch
                    if action in {DockerLifecycleAction.START_GAME, DockerLifecycleAction.START_STACK}:
                        command = ("up","-d","--no-deps","server")
            prepare_game = preparing and (replace_game or _safely_stopped(preflight.records.get("server")))
            if self._lu_probe is not None and prepare_game:
                cancelled = self._startup_cancelled(action, target_identity if start_market else None)
                if cancelled is not None:
                    return cancelled
            if prepare_game:
                self._trace(action, "prepare_server", target=target_identity)
                self._before_game_start()
                if action is DockerLifecycleAction.RESTART_GAME:
                    command = ("up", "-d", "server")
            if prepare_game or (start_market and action is DockerLifecycleAction.RECREATE_GAME):
                fresh = self._inspector.preflight(self._target)
                if not fresh.ok or fresh.config is None or docker_project_identity(self._target, fresh.config.project_name, config=fresh.config) != target_identity:
                    raise ValueError("Docker authority changed during server preparation.")
            game = preflight.records.get("server")
            shared_store = (
                action in _GAME_START_ACTIONS
                and installed_evejs_version(self._target.project_directory) in SHARED_STORE_EVEJS_VERSIONS
            )
            starts_game = replace_game or _safely_stopped(game)
            apply_lease_default = shared_store and not getattr(self._config, "server_owner_lease_configured", True)
            can_recover = shared_store and starts_game
            prior_attempt = self._game_attempt(game) if can_recover else None
            if game is not None and game.exists and prior_attempt is None:
                can_recover = False
            prior_markers = self._world_lease_markers(prior_attempt.container_id) if prior_attempt else None
            if (action is DockerLifecycleAction.RESTART_GAME and self._startup_cancellation is not None
                    and game is not None and game.raw_state == "running"):
                previous_runtime = self._inspector.container_runtime_identity(self._target, game)
                if previous_runtime is None:
                    raise ValueError("The pre-restart server identity could not be verified.")
            cancelled = self._startup_cancelled(action, target_identity if start_market else None)
            if cancelled is not None:
                return cancelled
            if action in _STARTUP_SERVICES:
                self._startup_stop_roles.update(role for role in _STARTUP_SERVICES[action]
                    if _safely_stopped(preflight.records.get(role)) or role == "server" and replace_game)
            if review and (fresh_binds or prepare_game or (
                    command[0] == "restart" and apply_lease_default and starts_game)):
                review(self._config, self._inspector)
            if self._lu_probe is not None and action in _GAME_START_ACTIONS:
                self._lu_probe.verify()
                if self._lu_probe.started_market is not None:
                    record = self._inspector.status(self._target).get("market")
                    if (not self._service_ready("market", record)
                            or self._inspector.container_runtime_id_and_identity(self._target,record)!=epoch):
                        raise ValueError("The selected LU Market changed before Game startup.")
                if not self._target_matches(target_identity):
                    raise ValueError("The LU Docker target changed during inspection.")
            if action in _STARTUP_SERVICES:
                self._check_lu_mods()
            if self._lu_probe is not None:
                cancelled = self._startup_cancelled(action, target_identity if start_market else None)
                if cancelled is not None:
                    return cancelled
            last_command_started = True
            if apply_lease_default and starts_game:
                if command[0] == "restart":
                    command = ("up", "-d", "--no-deps", "--force-recreate", "server")
                self._runner.run_with_input(
                    self._target.compose_args(self._runner.executable, "-f", "-", *command),
                    cwd=self._target.project_directory,
                    input_bytes=_GAME_LEASE_OVERRIDE,
                    timeout=self._command_timeouts[action],
                )
            else:
                if apply_lease_default:
                    # The running Game may already have the launcher's lease.
                    # A Start request must not recreate it using the base file.
                    command = ("up", "-d", "--no-recreate", "server")
                self._runner.run(
                    self._target.compose_args(self._runner.executable, *command),
                    cwd=self._target.project_directory,
                    timeout=self._command_timeouts[action],
                )
        except DockerCommandError as exc:
            replaced_game = (preflight.records.get("server") if action in {
                DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK,
            } else None)
            if not last_command_started or not self._startup_command_still_running(
                action, _STARTUP_SERVICES.get(action, ()), exc, previous_runtime=previous_runtime,
                replaced=replaced_game,
            ):
                return DockerLifecycleResult(action, False, error=_diagnostic(exc),
                                             target_identity=target_identity)
        except (OSError, ValueError) as exc:
            return DockerLifecycleResult(action, False,
                                         error=_diagnostic(f"Docker lifecycle command failed: {exc}"),
                                         target_identity=target_identity)
        result = self._poll(action, target_identity, previous_runtime=previous_runtime)
        if can_recover and result.diagnostic_code == "container_exited" and not self._lu_cancelling():
            return self._recover_game_start(result, prior_attempt, prior_markers)
        return result

    def _stop_binding(self, role, records) -> tuple[str, str]:
        record = records.get(role)
        if (record is None or record.service != role or record.one_off
                or not record.exists or record.raw_state != "running"):
            raise ValueError(f"The selected Docker {role} is not a confirmed running service.")
        binding = self._inspector.container_runtime_id_and_identity(self._target, record)
        if binding is None or (self._expected_stop_runtimes and binding[1] != self._expected_stop_runtimes[role]):
            raise ValueError(f"The selected Docker {role} changed before it could be stopped.")
        return binding

    def _stop_checked_market(self, binding, target_identity):
        # Inspecting the Market epoch takes another CLI round trip. Game
        # could have restarted in the meantime, even in a Market-only cancel.
        latest = self._inspector.status(self._target)
        market = latest.get("market")
        if ("server" not in latest or not _safely_stopped(latest["server"])
                or not market or not market.exists or market.raw_state != "running"
                or not market.short_id or not binding[0].startswith(market.short_id)
                or not self._target_matches(target_identity)):
            raise ValueError("Docker services changed after stopping Game. Market was not stopped.")
        self._runner.run(("stop", binding[0]), cwd=self._target.project_directory,
                         timeout=self._command_timeouts[DockerLifecycleAction.STOP_MARKET])

    def _stop_lu_game(self, binding, target_identity):
        from ..lu_docker_stop import stop_lu_game
        stop_lu_game(self._runner, self._target, binding, pinned=self._lu_probe is not None,
                     target_matches=lambda: self._target_matches(target_identity))

    def _stop_stack_in_order(self, records, target_identity, *, lu):
        """Never dispatch a Market stop while Game could still be writing to it."""
        action = DockerLifecycleAction.STOP_ALL
        guarded = bool(self._expected_stop_runtimes)
        if guarded and self._expected_stop_runtimes.keys() != set(_STOP_SERVICES[action]):
            raise ValueError("The requested stop does not match the cancelled startup services.")
        # Validate both identities before changing either. A cancelled start
        # owns only the two exact epochs captured by the startup worker.
        market = None
        if guarded or not _safely_stopped(records.get("market")):
            market = self._stop_binding("market", records)
        if guarded or not _safely_stopped(records.get("server")):
            game = self._stop_binding("server", records)
            if not self._target_matches(target_identity):
                raise ValueError("The Docker project changed before Game could be stopped.")
            if lu:
                self._stop_lu_game(game, target_identity)
            else:
                self._runner.run(("stop", game[0]), cwd=self._target.project_directory,
                                 timeout=self._command_timeouts[DockerLifecycleAction.STOP_GAME])

        if market is not None:
            # A stop can take a full grace period. Re-read effective Compose
            # configuration, then check again after inspecting the Market epoch.
            fresh = self._inspector.preflight(self._target)
            config = getattr(fresh, "config", None)
            if (not fresh.ok or fresh.records is None
                    or docker_project_identity(self._target, getattr(config, "project_name", None),
                                               config=config) != target_identity):
                raise ValueError("The Docker project could not be confirmed. Market was left running.")
            if "server" not in fresh.records or not _safely_stopped(fresh.records["server"]):
                raise ValueError("Game did not stop. Market was left running.")
            if not _safely_stopped(fresh.records.get("market")):
                if self._stop_binding("market", fresh.records) != market:
                    raise ValueError("The Docker Market runtime changed before it could be stopped.")
                self._stop_checked_market(market, target_identity)
        return self._poll(action, target_identity)

    def _startup_command_still_running(
        self, action, roles, error, *, previous_runtime=None, replaced: ContainerRecord | None = None,
    ) -> bool:
        if (not error.result.timed_out or self._startup_progress is None or not roles
                or action not in _STARTUP_SERVICES):
            return False
        # A bounded CLI call can expire after the engine already started its
        # containers. Continue observation only for a running command target.
        try:
            records = self._inspector.status(self._target)
            if replaced is not None and replaced.exists:
                observed = records.get(replaced.service)
                # A force-recreate timeout can leave the old container serving.
                # That container is neither a new startup nor ours to cancel.
                if observed is None or not replaced.short_id or observed.short_id == replaced.short_id:
                    return False
            return self._capture_startup_runtimes(roles, records, previous_runtime)
        except (DockerCommandError, OSError, ValueError, _StartupRuntimeChanged):
            return False

    def _game_attempt(self, record: ContainerRecord | None) -> _GameAttempt | None:
        if record is None or not record.short_id:
            return None

        def parse(stdout: str) -> _GameAttempt:
            full_id, started_at, status, exit_code, oom_killed = stdout.strip().split("\t")
            docker_container_runtime_identity(full_id, started_at, expected_short_id=record.short_id)
            if oom_killed not in {"true", "false"}:
                raise ValueError("Invalid Docker OOM state.")
            return _GameAttempt(full_id, started_at, status, int(exit_code), oom_killed == "true")

        try:
            return self._runner.run_parsed(
                ("inspect", "--type", "container", "--format", _GAME_ATTEMPT_FORMAT, record.short_id),
                cwd=self._target.project_directory, parser=parse, timeout=10.0,
            )
        except (DockerCommandError, OSError, ValueError):
            return None

    def _world_lease_markers(self, container_id: str) -> frozenset[str] | None:
        # A wall-clock correction can put new entries before StartedAt. Use the
        # append-ordered tail and compare with the tail before starting Game.
        try:
            logs = self._runner.run(
                ("logs", "--tail", "80", "--timestamps", container_id),
                cwd=self._target.project_directory, timeout=10.0,
            )
        except (DockerCommandError, OSError, ValueError):
            return None
        if logs.truncated:
            return None
        return frozenset(_WORLD_LEASE_FAILURE.findall(logs.stdout) + _WORLD_LEASE_FAILURE.findall(logs.stderr))

    def _recover_game_start(
        self, result: DockerLifecycleResult, previous: _GameAttempt | None, prior_markers: frozenset[str] | None,
    ) -> DockerLifecycleResult:
        """Retry a newly exited Game once without replacing containers or bypassing EveJS's fence."""
        records = result.records or {}
        if not self._service_ready("market", records.get("market")):
            return result
        attempt = self._game_attempt(records.get("server"))
        if (
            attempt is None or attempt.status != "exited" or attempt.exit_code != 1 or attempt.oom_killed
            or (previous is not None and attempt.container_id == previous.container_id
                and (attempt.started_at == previous.started_at or prior_markers is None))
        ):
            return result

        markers = self._world_lease_markers(attempt.container_id)
        if not markers or not markers.difference(prior_markers or ()):
            return result
        try:
            fresh = self._inspector.preflight(self._target)
            if (
                not fresh.ok or fresh.config is None or fresh.records is None
                or docker_project_identity(self._target, fresh.config.project_name, config=fresh.config) != result.target_identity
                or not self._service_ready("market", fresh.records.get("market"))
                or self._game_attempt(fresh.records.get("server")) != attempt
            ):
                return result
            require_completed_evejs_setup(self._target.project_directory)
            cancelled = self._startup_cancelled(result.action, result.target_identity, records)
            if cancelled is not None:
                return cancelled
            self._trace(result.action, "retry_game_start", target=result.target_identity, reason="world_lease_lost")
            if self._lu_probe is not None:
                self._lu_probe.verify(retry=(attempt.container_id,attempt.started_at))
            self._check_lu_mods()
            if self._lu_probe is not None:
                cancelled = self._startup_cancelled(result.action, result.target_identity, records)
                if cancelled is not None:
                    return cancelled
            self._runner.run(("start", attempt.container_id), cwd=self._target.project_directory, timeout=75.0)
        except (DockerCommandError, EveJSSetupRequired, OSError, ValueError):
            return result

        self._startup_identities.pop("server", None)
        recovered = self._poll(result.action, result.target_identity)
        if not recovered.succeeded and recovered.diagnostic_code == "container_exited":
            return replace(recovered, error="Game lost its save lease during startup and could not restart. Open Game Console for details.")
        return recovered

    def _cancel_lu_start(self, action, target_identity, roles, previous_runtime) -> DockerLifecycleResult:
        """Hold the startup lease until World has finished opening its store.

        A running container is not a ready Game. Signalling during genesis
        can close the store before the last startup save. Only return stop
        authority for the original epochs after a bound readiness probe.
        """
        deadline = self._clock() + _LU_CANCEL_BOOT_TIMEOUT_SEC
        game_started = "server" in roles
        if game_started:
            self._trace(action, "cancel_waiting_for_game", target=target_identity)
            self._startup_progress(DockerLifecycleResult(
                action, False, pending=True, target_identity=target_identity,
                diagnostic_code="cancel_waiting_for_game",
            ))

        def inspect():
            if not self._target_matches(target_identity):
                raise _StartupRuntimeChanged("The selected LU Docker project changed.")
            records = self._inspector.status(self._target)
            for role in roles:
                record = records.get(role)
                if (not record or not record.exists or record.one_off or record.service != role
                        or record.raw_state != "running"):
                    raise _StartupRuntimeChanged(f"The selected Docker {role} is no longer running.")
            if not self._capture_startup_runtimes(roles, records, previous_runtime):
                raise _StartupRuntimeChanged("The new LU Docker runtime could not be confirmed.")
            return records

        reason = "LU Game did not confirm readiness within 10 minutes."
        while self._clock() < deadline:
            try:
                records = inspect()
                # A click during Compose up can precede the first sample.
                # Pin the new Market once, without waiting or launching Game.
                if not game_started or self._service_ready("server", records["server"]):
                    fresh = inspect() if game_started else records
                    if not self._target_matches(target_identity):
                        raise _StartupRuntimeChanged("The selected LU Docker project changed.")
                    if self._clock() < deadline:
                        return self._cancelled_result(action, target_identity, fresh)
            except _StartupRuntimeChanged as exc:
                reason = str(exc)
                break
            except (DockerCommandError, OSError, ValueError):
                # Retry temporary inspection failures only while we already
                # own the runtime. Never adopt a later, unrelated container.
                if not game_started or not all(name in self._startup_identities for name in roles):
                    reason = "The original LU Docker startup could not be verified."
                    break
            # The cancellation Event is already set. Waiting on it would spin.
            remaining = deadline - self._clock()
            if remaining > 0:
                self._sleep(min(remaining, _STARTUP_POLL_INTERVAL_SEC))
        return DockerLifecycleResult(
            action, False, target_identity=target_identity, diagnostic_code="cancel_unverified",
            error=f"{reason} No stop was sent. Check the Game console and use Stop All once Game is ready.",
        )

    def _poll(
        self,
        action: DockerLifecycleAction,
        target_identity: str,
        *,
        startup_action: DockerLifecycleAction | None = None,
        previous_runtime: str | None = None,
    ) -> DockerLifecycleResult:
        deadline, last_records = self._clock() + self._timeout, None
        self._trace(action, "observe", target=target_identity)
        startup_action = startup_action or action
        continuing = (self._startup_progress is not None and not self._verification_only
                      and startup_action in _STARTUP_SERVICES)
        launch_role = "market" if action is DockerLifecycleAction.START_MARKET else "server"
        lu_owned_start = (continuing and (self._lu_probe is not None or self._lu_selected)
                          and launch_role in self._startup_stop_roles)
        required_roles = _STARTUP_SERVICES.get(action, ("server", "market"))
        inspection_error = None
        previous_states = None
        previous_progress = None
        while True:
            cancelled = self._startup_cancelled(startup_action, target_identity, last_records)
            if cancelled is not None:
                if lu_owned_start:
                    return self._cancel_lu_start(startup_action, target_identity, required_roles, previous_runtime)
                return cancelled
            sample_started = time.monotonic_ns()
            if continuing and not self._target_matches(target_identity):
                return DockerLifecycleResult(action, False, records=last_records,
                    error="Docker target changed while services were starting. Check the selected project before retrying.",
                    target_identity=target_identity, diagnostic_code="runtime_changed")
            try:
                last_records = self._inspector.status(self._target)
                inspection_error = None
                states = tuple((name, record.state, record.short_id) for name, record in sorted(last_records.items())
                               if name in {"server", "market"})
                if states != previous_states:
                    self._trace(action, "health", target=target_identity, records=last_records)
                    previous_states = states
            except (DockerCommandError, OSError, ValueError) as exc:
                inspection_error = _diagnostic(f"Docker state inspection is unavailable: {exc}")
            current_runtime = False
            if inspection_error is None:
                if action not in {DockerLifecycleAction.STOP_GAME, DockerLifecycleAction.STOP_MARKET, DockerLifecycleAction.STOP_ALL}:
                    for role in required_roles:
                        record = last_records.get(role)
                        if record is not None and record.raw_state in {"exited", "dead"} and (
                            continuing or record.exit_code not in {None, 0, 143}
                        ):
                            exit_reason = "exited" if record.exit_code is None else f"exited with code {record.exit_code}"
                            return DockerLifecycleResult(action,False,records=last_records,
                                error=f"Docker {role} {exit_reason}. Open the service console for details.",
                                target_identity=target_identity,diagnostic_code="container_exited")
                if continuing:
                    try:
                        current_runtime = self._capture_startup_runtimes(required_roles, last_records, previous_runtime)
                    except (DockerCommandError, OSError, ValueError) as exc:
                        inspection_error = _diagnostic(f"Docker runtime inspection is unavailable: {exc}")
                    except _StartupRuntimeChanged as exc:
                        return DockerLifecycleResult(action, False, records=last_records, error=str(exc),
                            target_identity=target_identity, diagnostic_code="runtime_changed")
            if lu_owned_start and self._startup_cancellation.is_set():
                continue
            if inspection_error is None and (not continuing or current_runtime) and self._desired(action, last_records):
                if lu_owned_start and self._startup_cancellation.is_set():
                    # The request arrived inside a health or greeting probe.
                    # Skip launch attestation and recheck only stop authority.
                    continue
                node_options_sha256 = getattr(
                    self._config,
                    "server_node_options_sha256",
                    None,
                )
                game_runtime_identity = None
                if action in {DockerLifecycleAction.RECREATE_GAME, DockerLifecycleAction.RECREATE_STACK}:
                    try:
                        (
                            node_options_sha256,
                            game_runtime_identity,
                        ) = self._inspect_recreated_game_runtime(
                            last_records.get("server")
                        )
                    except (DockerCommandError, OSError, TypeError, ValueError):
                        return DockerLifecycleResult(
                            action,
                            False,
                            records=last_records,
                            error=(
                                "The recreated server reached readiness, but its "
                                "effective mod environment could not be verified."
                            ),
                            target_identity=target_identity,
                        )
                try:
                    immutable_images = ()
                    if action not in {DockerLifecycleAction.STOP_GAME, DockerLifecycleAction.STOP_MARKET, DockerLifecycleAction.STOP_ALL}:
                        immutable_images = self._verify_immutable_images(last_records,
                            roles={"market"} if action is DockerLifecycleAction.START_MARKET else {"server", "market"})
                except (DockerCommandError, OSError, ValueError):
                    return DockerLifecycleResult(action, False, records=last_records,
                        error="Service health is ready, but its declared mod image could not be attested. Containers were left running.",
                        target_identity=target_identity, diagnostic_code="image_unverified")
                verified_ready = True
                if continuing or immutable_images or game_runtime_identity:
                    try:
                        fresh = self._inspector.status(self._target)
                        roles = {name for name, _image in immutable_images}
                        if game_runtime_identity:
                            roles.add("server")
                        if continuing:
                            roles.update(required_roles)
                        if not self._target_matches(target_identity) or any(
                            name not in fresh or name not in last_records
                            or fresh[name].short_id != last_records[name].short_id for name in roles
                        ):
                            raise _StartupRuntimeChanged("Docker project or services changed during runtime attestation.")
                        verified_ready = self._desired(action, fresh) and all(
                            self._service_ready(name, fresh.get(name)) for name in roles if name not in required_roles
                        )
                        if not continuing and not verified_ready:
                            raise _StartupRuntimeChanged("Docker services changed during runtime attestation.")
                        if continuing and verified_ready:
                            self._capture_startup_runtimes(required_roles, fresh, previous_runtime)
                        last_records = fresh
                    except _StartupRuntimeChanged:
                        return DockerLifecycleResult(action, False, records=last_records,
                            error="Docker services changed or could not be observed after attestation. Retry verification; containers were left running.",
                            target_identity=target_identity, diagnostic_code="runtime_changed")
                    except (DockerCommandError, OSError, ValueError) as exc:
                        if not continuing:
                            return DockerLifecycleResult(action, False, records=last_records,
                                error="Docker services changed or could not be observed after attestation. Retry verification; containers were left running.",
                                target_identity=target_identity, diagnostic_code="runtime_changed")
                        verified_ready = False
                        inspection_error = _diagnostic(f"Docker runtime inspection is unavailable: {exc}")
                if verified_ready:
                    cancelled = self._startup_cancelled(startup_action, target_identity, last_records)
                    if cancelled is not None:
                        return cancelled
                    if continuing:
                        last_records = {**last_records, **{name: replace(last_records[name], state=ServiceState.ONLINE)
                                        for name in required_roles}}
                        game_runtime_identity = self._startup_identities.get("server", (None, None))[1]
                    return DockerLifecycleResult(
                        action, True, records=last_records, target_identity=target_identity,
                        server_node_options_sha256=node_options_sha256,
                        game_runtime_identity=game_runtime_identity, immutable_images=immutable_images,
                        sample_started_monotonic_ns=sample_started,
                    )
            deadline_reached = self._clock() >= deadline
            if continuing:
                code = "inspection_unavailable" if inspection_error else "still_starting" if deadline_reached else "starting"
                progress = (code, states if inspection_error is None else None, inspection_error)
                if progress != previous_progress:
                    self._startup_progress(DockerLifecycleResult(
                        startup_action, False, records=last_records if inspection_error is None else None,
                        error=inspection_error, target_identity=target_identity, diagnostic_code=code,
                        pending=True, sample_started_monotonic_ns=sample_started,
                    ))
                    previous_progress = progress
                wait = max(self._interval, _STARTUP_POLL_INTERVAL_SEC)
                if self._sleep is time.sleep:
                    self._startup_cancellation.wait(wait)
                else:
                    self._sleep(wait)
                continue
            if deadline_reached:
                log.warning("Docker lifecycle remains unverified action=%s target=%s; no stop requested", action.value, target_identity)
                return DockerLifecycleResult(action, False, records=last_records,
                    error=inspection_error or "Docker lifecycle operation did not reach its desired state before the timeout. Containers were left unchanged.",
                    target_identity=target_identity,
                    diagnostic_code="inspection_unavailable" if inspection_error else "readiness_timeout")
            self._sleep(self._interval)

    def _target_matches(self, identity: str) -> bool:
        return docker_project_identity(self._target, getattr(self._config, "project_name", None),
                                       config=self._config) == identity

    def _capture_startup_runtimes(self, roles, records, previous_runtime) -> bool:
        for name in roles:
            record = records.get(name)
            existing = self._startup_identities.get(name)
            if record is None or not record.exists:
                if existing is not None:
                    raise _StartupRuntimeChanged(f"The selected Docker {name} was removed during startup.")
                return False
            if existing is not None and record.short_id != existing[0]:
                raise _StartupRuntimeChanged(f"The selected Docker {name} was replaced during startup.")
            if record.raw_state == "running":
                identity = self._inspector.container_runtime_identity(self._target, record)
                if identity is None:
                    raise ValueError(f"The selected Docker {name} runtime is unavailable.")
                if existing is not None and identity != existing[1]:
                    raise _StartupRuntimeChanged(f"The selected Docker {name} restarted during startup.")
                if name == "server" and identity == previous_runtime:
                    continue
                self._startup_identities[name] = (record.short_id, identity)
        return all(name in self._startup_identities for name in roles)

    def _verify_immutable_images(self, records, *, roles):
        verified = []
        for name, service in getattr(self._config, "services", {}).items():
            image = getattr(service, "image", None)
            if name not in roles or not isinstance(image, str) or not image.startswith("sha256:"):
                continue
            record = records.get(name)
            if record is None or not record.short_id or record.raw_state != "running":
                raise ValueError("The image-owning service is not running.")
            actual = self._runner.run_parsed(("inspect", "--type", "container", "--format", "{{.Image}}", record.short_id),
                cwd=self._target.project_directory, parser=lambda text: text.strip(), timeout=15.0)
            if actual != image:
                raise ValueError("The current service is not using its declared immutable image.")
            verified.append((name, actual))
        return tuple(sorted(verified))

    def _inspect_recreated_game_runtime(
        self,
        record: ContainerRecord | None,
    ) -> tuple[str | None, str]:
        """Bind mod evidence to the recreated container's actual environment."""

        short_id = getattr(record, "short_id", None)
        if not isinstance(short_id, str) or not short_id:
            raise ValueError("The recreated server container id is unavailable.")
        return self._runner.run_parsed(
            (
                "inspect",
                "--type",
                "container",
                "--format",
                _MOD_RUNTIME_INSPECT_FORMAT,
                short_id,
            ),
            cwd=self._target.project_directory,
            parser=lambda stdout: _parse_recreated_game_runtime(
                stdout,
                expected_short_id=short_id,
            ),
            timeout=15.0,
        )

    def _desired(
        self,
        action: DockerLifecycleAction,
        records: Mapping[str, ContainerRecord],
    ) -> bool:
        game, market = records.get("server"), records.get("market")
        if action is DockerLifecycleAction.START_MARKET:
            return self._service_ready("market", market)
        if action in {
            DockerLifecycleAction.START_GAME,
            DockerLifecycleAction.START_STACK,
            DockerLifecycleAction.RECREATE_GAME,
            DockerLifecycleAction.RECREATE_STACK,
        }:
            return (
                self._service_ready("server", game)
                and self._service_ready("market", market)
            )
        if action is DockerLifecycleAction.RESTART_GAME:
            return self._service_ready("server", game)
        if action is DockerLifecycleAction.STOP_GAME:
            return _safely_stopped(game)
        if action is DockerLifecycleAction.STOP_MARKET:
            return _safely_stopped(market)
        return _safely_stopped(game) and _safely_stopped(market)

    def _service_ready(
        self,
        service: str,
        record: ContainerRecord | None,
    ) -> bool:
        """Require health evidence or the service's semantic endpoints."""
        if record is None or record.raw_state != "running":
            return False
        services = getattr(self._config, "services", None)
        service_config = (
            services.get(service)
            if isinstance(services, Mapping)
            else None
        )
        has_healthcheck = bool(getattr(service_config, "has_healthcheck", True))
        if has_healthcheck and record.state is not ServiceState.ONLINE:
            return False
        # Effective Compose config and publications are the production path.
        # A custom reported health state is useful, but cannot by itself prove
        # that an EveJS service answers the selected client endpoint.
        if has_healthcheck and not isinstance(self._config, ComposeConfig):
            return record.state is ServiceState.ONLINE

        return probe_bound_service_endpoints(
            self._target, self._inspector, record, getattr(self._config, "endpoints", None),
            game_probe=self._endpoint_probe, http_probe=self._http_probe, market_probe=self._market_probe,
        )


def _safely_stopped(record: ContainerRecord | None) -> bool:
    """Fail closed: absent, created, exited, and dead are the only stop states."""
    return record is None or not record.exists or record.raw_state in {"created", "exited", "dead"}


def _parse_recreated_game_runtime(
    stdout: str,
    *,
    expected_short_id: str,
) -> tuple[str | None, str]:
    """Project secret-bearing inspect JSON into digests inside the runner."""

    parts = stdout.rstrip("\r\n").split("\t", 3)
    if len(parts) != 4:
        raise ValueError("The recreated server inspection is malformed.")
    full_id, started_at, running, raw_environment = parts
    if running != "true":
        raise ValueError("The recreated server identity is malformed.")
    environment = json.loads(raw_environment)
    if not isinstance(environment, list) or not all(
        isinstance(item, str) for item in environment
    ):
        raise ValueError("The recreated server environment is malformed.")
    node_options = [
        item[len("NODE_OPTIONS=") :]
        for item in environment
        if item.startswith("NODE_OPTIONS=")
    ]
    if len(node_options) > 1:
        raise ValueError("The recreated server NODE_OPTIONS is ambiguous.")
    node_options_sha256 = (
        hashlib.sha256(node_options[0].encode("utf-8")).hexdigest()
        if node_options
        else None
    )
    runtime_identity = docker_container_runtime_identity(
        full_id,
        started_at,
        expected_short_id=expected_short_id,
    )
    return node_options_sha256, runtime_identity


def _diagnostic(values: object) -> str:
    if isinstance(values, DockerCommandError):
        detail = values.result.stderr.strip()
        return redact_docker_diagnostic(f"{values} {detail}" if detail else str(values))
    if isinstance(values, tuple) and values:
        return redact_docker_diagnostic(values[0])
    return redact_docker_diagnostic(values) if values else "Docker lifecycle preflight failed."
