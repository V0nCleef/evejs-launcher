"""Cancelable, read-only Docker Compose status monitor."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import threading
import time
from typing import Callable, Mapping

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal, pyqtSlot

from src.core.runtime.data import docker_project_identity, docker_settings_identity
from src.core.runtime.data_diagnostics import DOCKER_MODS_UNAVAILABLE_MESSAGE
from src.core.runtime.docker_compose import (
    ComposeConfig,
    ComposeInspector,
    ComposeTarget,
    ContainerRecord,
    PreflightFailureKind,
    preflight_failure_diagnostic,
)
from src.core.runtime.docker_cli import redact_docker_diagnostic
from src.core.runtime.docker_mod_images import DockerModImageError
from src.core.runtime.docker_mods import DockerModBridgeError
from src.core.runtime.endpoints import Endpoint, RuntimeEndpoints
from src.core.runtime.docker_controller import (
    probe_bound_service_endpoints,
    probe_docker_game,
    probe_docker_market,
    probe_docker_proxy,
)
from src.core.service_status import ServiceState
from src.core.installation_recovery import MissingProject, check_missing_project, navigation_directory


@dataclass(frozen=True)
class DockerObservation:
    """Small immutable presentation observation; never carries a host PID."""

    game: ServiceState
    market: ServiceState
    game_identity: str | None = None
    market_identity: str | None = None
    game_health: str | None = None
    market_health: str | None = None
    game_error: str | None = None
    market_error: str | None = None
    endpoints: RuntimeEndpoints | None = None
    target_identity: str | None = None
    settings_identity: str | None = None
    monitor_generation: int | None = None
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    game_runtime_identity: str | None = None
    sample_started_monotonic_ns: int = field(default_factory=time.monotonic_ns)
    # Set when the launcher-owned mod override is unusable and this sample was
    # taken against the plain project instead. This does not attest to mods;
    # mutating actions still require their own preflight.
    mod_error: str | None = None
    # Chooser-only evidence. An absent project stays UNKNOWN for all operations.
    missing_project: MissingProject | None = None
    navigation_directory: tuple[int, int] | None = None

    def equality_key(self) -> tuple[object, ...]:
        return (self.game, self.market, self.game_identity, self.market_identity,
                self.game_runtime_identity,
                self.game_health, self.market_health, self.game_error,
                self.market_error, self.endpoints, self.target_identity,
                self.settings_identity, self.monitor_generation, self.mod_error)


class DockerMonitor(QObject):
    """Observe in a worker, rechecking mod attachment when fallback is enabled."""

    observation_changed = pyqtSignal(object)
    observation_sampled = pyqtSignal(object)

    def __init__(self, target_factory: Callable[[], ComposeTarget], *,
                 inspector_factory: Callable[[], ComposeInspector],
                 fallback_target_factory: Callable[[], ComposeTarget] | None = None,
                 endpoint_probe: Callable[[Endpoint], bool] = probe_docker_game,
                 http_probe: Callable[[Endpoint], bool] = probe_docker_proxy,
                 market_probe: Callable[[Endpoint], bool] = probe_docker_market,
                 interval_ms: int = 5_000,
                 monitor_generation: int | None = None,
                 settings_identity: str | None = None,
                 missing_selection: tuple[str, str] | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._target_factory = target_factory
        self._fallback_target_factory = fallback_target_factory
        self._mod_error: str | None = None
        self._inspector_factory = inspector_factory
        self._endpoint_probe = endpoint_probe
        self._http_probe = http_probe
        self._market_probe = market_probe
        self._interval_ms = max(250, int(interval_ms))
        self._shutdown_requested = threading.Event()
        self._startup_timer: QTimer | None = None
        self._timer: QTimer | None = None
        self._inspector: ComposeInspector | None = None
        self._target: ComposeTarget | None = None
        self._preflight_ok = False
        self._config = None
        self._endpoints: RuntimeEndpoints | None = None
        self._service_healthchecks = {"server": True, "market": True}
        self._target_identity: str | None = None
        self._settings_identity = settings_identity
        self._missing_selection = missing_selection
        self._monitor_generation = monitor_generation
        self._last_key: tuple[object, ...] | None = None
        self._last_game_runtime: str | None = None

    def request_shutdown(self) -> None:
        self._shutdown_requested.set()

    @pyqtSlot()
    def start(self) -> None:
        if self._shutdown_requested.is_set():
            QThread.currentThread().quit()
            return
        if self._startup_timer is None:
            self._startup_timer = QTimer(self)
            self._startup_timer.setSingleShot(True)
            self._startup_timer.timeout.connect(self._begin_monitoring)
        self._startup_timer.start(0)

    @pyqtSlot()
    def _begin_monitoring(self) -> None:
        if self._shutdown_requested.is_set():
            QThread.currentThread().quit()
            return
        if self._timer is None:
            self._timer = QTimer(self)
            self._timer.setInterval(self._interval_ms)
            self._timer.timeout.connect(self.observe_now)
        self._timer.start()
        self.observe_now()

    @pyqtSlot()
    def observe_now(self) -> None:
        if self._shutdown_requested.is_set():
            return
        sample_started_monotonic_ns = time.monotonic_ns()
        try:
            if self._target is None or self._fallback_target_factory is not None:
                # Recheck attachment even after a healthy poll: external folder
                # changes can invalidate a previously usable override.
                target, mod_error = self._resolve_target()
                if target != self._target or mod_error != self._mod_error:
                    self._target = target
                    self._mod_error = mod_error
                    self._preflight_ok = False
                    self._target_identity = None
                    self._endpoints = None
                    self._last_game_runtime = None
                if isinstance(self._target, ComposeTarget):
                    if self._settings_identity is None:
                        self._settings_identity = docker_settings_identity(
                            str(self._target.project_directory),
                            str(self._target.compose_file),
                            self._target.project_name,
                        )
            if self._inspector is None:
                try:
                    self._inspector = self._inspector_factory()
                except FileNotFoundError:
                    self._emit_unknown(
                        preflight_failure_diagnostic(
                            PreflightFailureKind.CLI_MISSING
                        ),
                        sample_started_monotonic_ns=sample_started_monotonic_ns,
                    )
                    return
            if self._preflight_ok and isinstance(self._target, ComposeTarget):
                self._preflight_ok = self._target_identity == docker_project_identity(
                    self._target, getattr(self._config, "project_name", None), config=self._config,
                )
            if not self._preflight_ok:
                report = self._inspector.preflight(self._target)
                if self._shutdown_requested.is_set():
                    return
                if not report.ok:
                    self._emit_unknown(
                        report.diagnostics[0]
                        if report.diagnostics
                        else "Docker is unavailable.",
                        sample_started_monotonic_ns=sample_started_monotonic_ns,
                    )
                    return
                self._preflight_ok = True
                self._config = report.config
                self._endpoints = (
                    report.config.endpoints
                    if report.config is not None
                    else None
                )
                services = getattr(report.config, "services", None)
                if isinstance(services, Mapping):
                    self._service_healthchecks = {
                        service: bool(
                            getattr(services.get(service), "has_healthcheck", True)
                        )
                        for service in ("server", "market")
                    }
                else:
                    self._service_healthchecks = {"server": True, "market": True}
                if isinstance(self._target, ComposeTarget):
                    self._target_identity = docker_project_identity(
                        self._target,
                        getattr(report.config, "project_name", None),
                        config=report.config,
                    )
                records = report.records or {}
            else:
                records = self._inspector.status(self._target)
            if not self._shutdown_requested.is_set():
                self._emit_records(
                    records,
                    sample_started_monotonic_ns=sample_started_monotonic_ns,
                )
        except Exception as exc:
            if not self._shutdown_requested.is_set():
                self._emit_unknown(
                    _safe_diagnostic(exc),
                    sample_started_monotonic_ns=sample_started_monotonic_ns,
                )

    def _resolve_target(self) -> tuple[ComposeTarget, str | None]:
        """Return the mod-attached target, or the plain project plus why."""
        try:
            return self._target_factory(), None
        except (DockerModBridgeError, DockerModImageError):
            if self._fallback_target_factory is None:
                raise
            return self._fallback_target_factory(), DOCKER_MODS_UNAVAILABLE_MESSAGE

    def _emit_records(
        self,
        records: Mapping[str, ContainerRecord],
        *,
        sample_started_monotonic_ns: int,
    ) -> None:
        game = records.get("server", ContainerRecord.absent("server"))
        market = records.get("market", ContainerRecord.absent("market"))
        game_runtime_identity = self._inspector.container_runtime_identity(
            self._target,
            game,
        )
        if (game_runtime_identity is not None and game_runtime_identity != self._last_game_runtime
                and game.state is ServiceState.ONLINE and game.raw_state == "running"):
            # A Compose health row may describe the epoch immediately before a
            # restart. Re-read it between two inspections of a new epoch.
            fresh = self._inspector.status(self._target)
            new_game = fresh.get("server", ContainerRecord.absent("server"))
            if (new_game.short_id != game.short_id or
                    self._inspector.container_runtime_identity(self._target, new_game) != game_runtime_identity):
                raise ValueError("The selected Docker Server changed during readiness observation.")
            game = new_game
            market = fresh.get("market", ContainerRecord.absent("market"))
        self._last_game_runtime = game_runtime_identity
        game_state, game_probe_error = self._effective_service_state(game)
        market_state, market_probe_error = self._effective_service_state(market)
        self._emit(DockerObservation(game=game_state, market=market_state,
                   game_identity=game.short_id, market_identity=market.short_id,
                   game_runtime_identity=game_runtime_identity,
                   game_health=game.health, market_health=market.health,
                   game_error=game_probe_error or _record_error(game),
                   market_error=market_probe_error or _record_error(market),
                   endpoints=self._endpoints,
                   target_identity=self._target_identity,
                   settings_identity=self._settings_identity,
                   monitor_generation=self._monitor_generation,
                   sample_started_monotonic_ns=sample_started_monotonic_ns,
                   mod_error=self._mod_error))

    def _effective_service_state(
        self,
        record: ContainerRecord,
    ) -> tuple[ServiceState, str | None]:
        """Use in-container health or prove a bound, semantic host response."""
        has_healthcheck = self._service_healthchecks.get(record.service, True)
        if has_healthcheck and (record.state is not ServiceState.ONLINE or not isinstance(self._config, ComposeConfig)):
            return record.state, None
        if record.raw_state != "running":
            return record.state, None
        if probe_bound_service_endpoints(self._target, self._inspector, record, self._endpoints,
                game_probe=self._endpoint_probe, http_probe=self._http_probe, market_probe=self._market_probe):
            return ServiceState.ONLINE, None
        return ServiceState.STARTING, "Waiting for a verified response from the selected Docker service."

    def _emit_unknown(
        self,
        diagnostic: str,
        *,
        sample_started_monotonic_ns: int,
    ) -> None:
        self._preflight_ok = False
        self._endpoints = None
        self._last_game_runtime = None
        missing = None
        directory = None
        if self._missing_selection and not self._shutdown_requested.is_set():
            directory = navigation_directory(self._missing_selection[0])
            missing = check_missing_project(*self._missing_selection, directory=directory)
        self._emit(DockerObservation(ServiceState.UNKNOWN, ServiceState.UNKNOWN,
                   missing_project=missing, navigation_directory=directory,
                   game_error=diagnostic, market_error=diagnostic, endpoints=None,
                   target_identity=self._target_identity,
                   settings_identity=self._settings_identity,
                   monitor_generation=self._monitor_generation,
                   sample_started_monotonic_ns=sample_started_monotonic_ns,
                   mod_error=self._mod_error))

    def _emit(self, observation: DockerObservation) -> None:
        if self._shutdown_requested.is_set():
            return
        key = observation.equality_key()
        if key != self._last_key:
            self._last_key = key
            self.observation_changed.emit(observation)
        # The app can complete verification and begin a corrective lifecycle
        # from this signal. Emit it only after presentation consumed the same
        # sample, so a delayed ``observation_changed`` cannot overwrite the
        # corrective STOPPING transition with the rejected runtime state.
        self.observation_sampled.emit(observation)

    @pyqtSlot()
    def stop(self) -> None:
        self.request_shutdown()
        for timer_name in ("_startup_timer", "_timer"):
            timer = getattr(self, timer_name)
            if timer is not None:
                timer.stop()
                timer.deleteLater()
                setattr(self, timer_name, None)
        QThread.currentThread().quit()


def _safe_diagnostic(exc: Exception) -> str:
    detail = redact_docker_diagnostic(exc, limit=160).splitlines()[0].strip()
    return "Docker observation unavailable." if not detail else f"Docker observation unavailable: {detail[:160]}"


def _record_error(record: ContainerRecord) -> str | None:
    if record.state is ServiceState.FAILED:
        return "Container unhealthy" if record.health == "unhealthy" else "Container exited with an error"
    if record.raw_state == "exited":
        if record.exit_code is not None:
            return f"Container exited with code {record.exit_code}."
        return "Container exited."
    return None
