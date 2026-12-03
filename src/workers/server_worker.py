"""Background lifecycle and semantic endpoint workers for EveJS services.

Workers own blocking readiness and termination waits.  ``MainWindow`` remains
the only owner of process handles and all widget updates.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import ssl
import time
import threading
from typing import Protocol

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal, pyqtSlot

from ..constants import Ports
from ..core import server_launcher
from ..core.evejs_compatibility import SHARED_GAME_STORE_RELEASES
from ..core.mod_evejs_compatibility import installed_evejs_version
from ..core.native_readiness import game_ready as native_game_ready, market_ready as native_market_ready
from ..core.platform import request_graceful_server_shutdown
from ..core.runtime.endpoints import validate_port

GAME_GRACEFUL_SHUTDOWN_TIMEOUT_SEC = 120.0
FORCED_SHUTDOWN_TIMEOUT_SEC = 5.0
SHARED_GAME_READINESS_TIMEOUT_SEC = 300.0
MARKET_GRACEFUL_SHUTDOWN_TIMEOUT_SEC = 15.0
MARKET_READINESS_TIMEOUT_SEC = 300.0


@dataclass(frozen=True)
class ServiceProbe:
    """Reachability observation for the two independently monitored services."""

    game_reachable: bool
    market_reachable: bool
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    game_pid: int | None = None
    market_pid: int | None = None
    sample_started_ns: int = field(default_factory=time.monotonic_ns)


class ManagedProcess(Protocol):
    """Minimal process API required by lifecycle workers."""

    pid: int

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...


@dataclass(frozen=True)
class ServiceStartResult:
    """Outcome of one ordered Market/Game start sequence."""

    market_process: ManagedProcess | None = None
    game_process: ManagedProcess | None = None
    market_ready: bool = False
    game_ready: bool = False
    market_error: str | None = None
    game_error: str | None = None
    mod_runtime_snapshot: object | None = None
    mod_runtime_error: str | None = None
    market_preflight: server_launcher.NativeMarketDatabaseResult | None = None
    cancelled: bool = False

    @property
    def succeeded(self) -> bool:
        return (
            not self.cancelled
            and self.market_error is None
            and self.game_error is None
            and self.mod_runtime_error is None
        )


@dataclass(frozen=True)
class ServiceStopResult:
    """Outcome of stopping launcher-owned Game then Market processes."""

    game_stopped: bool
    market_stopped: bool
    game_error: str | None = None
    market_error: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.game_error is None and self.market_error is None


class ServiceStartWorker(QObject):
    """Start requested services and wait for readiness outside the GUI thread."""

    phase_changed = pyqtSignal(str, str)
    completed = pyqtSignal(object)

    def __init__(
        self,
        evejs_root: str,
        *,
        mode: str | None,
        start_market: bool,
        start_game: bool,
        game_port: int = int(Ports.GAME_TCP),
        readiness_timeout_sec: float | None = None,
        market_readiness_timeout_sec: float | None = None,
        continue_game_after_market_failure: bool = False,
        poll_interval_sec: float = 0.25,
        probe: Callable[[int], bool] | None = None,
        start_market_fn: Callable[[str], ManagedProcess] | None = None,
        market_preflight_fn: Callable[[str], server_launcher.NativeMarketDatabaseResult] | None = None,
        start_game_fn: Callable[[str], ManagedProcess] | None = None,
        game_runtime_validator: Callable[[ManagedProcess], object] | None = None,
        prepare_server_fn: Callable[[str], None] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.monotonic,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._evejs_root = evejs_root
        self._mode = mode
        self._start_market = start_market
        self._start_game = start_game
        self._game_port = validate_port(game_port, label="Game service")
        self._default_game_timeout = readiness_timeout_sec is None
        if readiness_timeout_sec is None:
            from ..core.host import IS_LINUX
            readiness_timeout_sec = 300 if IS_LINUX else 120
        self._readiness_timeout_sec = max(0.01, float(readiness_timeout_sec))
        self._market_readiness_timeout_sec = (
            self._readiness_timeout_sec
            if market_readiness_timeout_sec is None
            else max(0.01, float(market_readiness_timeout_sec))
        )
        self._continue_game_after_market_failure = bool(
            continue_game_after_market_failure
        )
        self._poll_interval_sec = max(0.0, float(poll_interval_sec))
        self._probe = probe
        self._start_market_fn = start_market_fn or server_launcher.start_market_server
        self._market_preflight_fn = market_preflight_fn
        self._market_preflight_result: server_launcher.NativeMarketDatabaseResult | None = None
        self._start_game_fn = start_game_fn or server_launcher.start_game_server
        self._game_runtime_validator = game_runtime_validator
        self._prepare_server_fn = prepare_server_fn
        self._sleep = sleep_fn
        self._clock = clock_fn
        self._cancel_requested = threading.Event()

    def request_start_cancellation(self) -> None:
        """Ask the worker to hand its owned processes to normal shutdown."""
        self._cancel_requested.set()

    def _pause_before_retry(self, *, delayed: bool, minimum: float = 0.25) -> None:
        if self._sleep is time.sleep:
            self._cancel_requested.wait(max(2.0 if delayed else minimum, self._poll_interval_sec))
        else:
            self._sleep(self._poll_interval_sec)

    def _game_readiness_timeout(self) -> float:
        if self._default_game_timeout and self._readiness_timeout_sec < SHARED_GAME_READINESS_TIMEOUT_SEC:
            try:
                if installed_evejs_version(Path(self._evejs_root)) in SHARED_GAME_STORE_RELEASES:
                    return SHARED_GAME_READINESS_TIMEOUT_SEC
            except OSError:
                pass
        return self._readiness_timeout_sec

    def _wait_for_ports(
        self,
        process: ManagedProcess,
        ports: tuple[int, ...],
        service_name: str,
        *,
        timeout_sec: float,
        role: str,
    ) -> tuple[bool, str | None]:
        still_starting_at = self._clock() + timeout_sec
        delayed_reported = False
        while not self._cancel_requested.is_set():
            return_code = process.poll()
            if return_code is not None:
                return False, f"{service_name} exited before readiness (code {return_code})."
            try:
                if self._probe is not None:
                    ready = all(self._probe(port) for port in ports)
                elif role == "game":
                    ready = native_game_ready(self._game_port, pid=process.pid)
                else:
                    ready = native_market_ready(pid=process.pid)
            except (OSError, ValueError):
                ready = False
            if ready and process.poll() is None and not self._cancel_requested.is_set():
                return True, None
            if not delayed_reported and self._clock() >= still_starting_at:
                self.phase_changed.emit(role, "still_starting")
                delayed_reported = True
            self._pause_before_retry(delayed=delayed_reported)
        return False, None

    def _wait_for_linux_tls(
        self, process: ManagedProcess, installation,
    ) -> tuple[bool, str | None]:
        from ..core.linux_client import require_backend_tls
        from ..core.linux_installation import LinuxSetupError

        still_starting_at = self._clock() + 45
        delayed_reported = False
        while not self._cancel_requested.is_set():
            return_code = process.poll()
            if return_code is not None:
                return False, f"Game service exited before readiness (code {return_code})."
            try:
                require_backend_tls(
                    installation, self._game_port, deadline=self._clock() + 6, clock=self._clock,
                )
            except LinuxSetupError as exc:
                if isinstance(exc.__cause__, ssl.SSLCertVerificationError):
                    return False, str(exc)
            except (OSError, ValueError) as exc:
                return False, str(exc)
            else:
                return_code = process.poll()
                if return_code is not None:
                    return False, f"Game service exited before readiness (code {return_code})."
                if not self._cancel_requested.is_set() and (
                    self._probe is not None or native_game_ready(self._game_port, pid=process.pid)
                ):
                    return True, None
            if not delayed_reported and self._clock() >= still_starting_at:
                self.phase_changed.emit("game", "still_starting")
                delayed_reported = True
            self._pause_before_retry(delayed=delayed_reported, minimum=1.0)
        return False, None

    @pyqtSlot()
    def run(self) -> None:
        """Run Market → Game startup and emit one terminal result."""
        market_process: ManagedProcess | None = None
        game_process: ManagedProcess | None = None
        market_ready = False
        market_error: str | None = None
        mod_runtime_snapshot: object | None = None
        mod_runtime_error: str | None = None

        from ..core.host import IS_LINUX
        linux_installation = None
        if IS_LINUX:
            from ..core.linux_installation import LinuxInstallation
            try:
                linux_installation = LinuxInstallation.load(self._evejs_root)
                linux_installation.require_supported_mods()
            except (OSError, ValueError) as exc:
                self.completed.emit(self._result(
                    market_error=str(exc) if self._start_market else None,
                    game_error=str(exc) if self._start_game else None))
                return
            self._continue_game_after_market_failure = False

        if self._prepare_server_fn is not None:
            self.phase_changed.emit("market" if self._start_market else "game", "checking")
            try:
                self._prepare_server_fn(self._evejs_root)
            except Exception as exc:
                error = f"Server mod preparation failed: {exc}"
                self.completed.emit(self._result(
                    market_error=error if self._start_market else None,
                    game_error=error if self._start_game else None,
                ))
                return

        if linux_installation is not None:
            # An EveJS update may restore stock sources. Let the owning mod's
            # preparation hook repair its files before checking their binding,
            # then require that verification before either service can spawn.
            try:
                linux_installation.verified_market_binary()
            except (OSError, ValueError) as exc:
                self.completed.emit(self._result(
                    market_error=str(exc) if self._start_market else None,
                    game_error=str(exc) if self._start_game else None))
                return

        if self._start_market and self._market_preflight_fn is not None:
            self.phase_changed.emit("market", "checking")
            try:
                checked = self._market_preflight_fn(self._evejs_root)
                if not isinstance(checked, server_launcher.NativeMarketDatabaseResult):
                    raise TypeError("Market preflight returned an invalid result.")
                self._market_preflight_result = checked
            except Exception as exc:
                self._market_preflight_result = server_launcher.NativeMarketDatabaseResult(
                    server_launcher.NativeMarketDatabaseState.INVALID,
                    str(exc) or "The Market database could not be inspected.",
                )
            if not self._market_preflight_result.available:
                self.phase_changed.emit("market", "skipped")

        if self._start_market and (
            self._market_preflight_result is None or self._market_preflight_result.available
        ):
            if self._cancel_requested.is_set():
                self.completed.emit(self._result())
                return
            self.phase_changed.emit("market", "starting")
            try:
                market_process = self._start_market_fn(self._evejs_root)
            except Exception as exc:  # noqa: BLE001 - propagated as UI state
                market_error = f"Unable to start Market service: {exc}"
                if not (
                    self._start_game
                    and self._continue_game_after_market_failure
                ):
                    self.completed.emit(
                        self._result(
                            market_error=market_error,
                            game_error=(
                                "Game start skipped because Market did not start."
                                if self._start_game
                                else None
                            ),
                        )
                    )
                    return
            else:
                self.phase_changed.emit("market", "waiting")
                market_ready, market_error = self._wait_for_ports(
                    market_process,
                    (int(Ports.MARKET_HTTP), int(Ports.MARKET_RPC)),
                    "Market service",
                    timeout_sec=self._market_readiness_timeout_sec,
                    role="market",
                )
                if self._cancel_requested.is_set():
                    self.completed.emit(self._result(market_process=market_process))
                    return
                if not market_ready and not (
                    self._start_game
                    and self._continue_game_after_market_failure
                ):
                    self.completed.emit(
                        self._result(
                            market_process=market_process,
                            market_error=market_error,
                            game_error=(
                                "Game start skipped because Market did not become ready."
                                if self._start_game
                                else None
                            ),
                        )
                    )
                    return
                if market_ready:
                    self.phase_changed.emit("market", "ready")

        if self._start_game:
            if self._cancel_requested.is_set():
                self.completed.emit(self._result(market_process=market_process))
                return
            if self._mode is None:
                self.completed.emit(
                    self._result(
                        market_process=market_process,
                        market_ready=market_ready,
                        market_error=market_error,
                        game_error="Game start requires a resolved server mode.",
                    )
                )
                return
            self.phase_changed.emit("game", "starting")
            try:
                game_process = self._start_game_fn(self._evejs_root, mode=self._mode)
            except Exception as exc:  # noqa: BLE001 - propagated as UI state
                self.completed.emit(
                    self._result(
                        market_process=market_process,
                        market_ready=market_ready,
                        market_error=market_error,
                        game_error=f"Unable to start Game service: {exc}",
                    )
                )
                return
            self.phase_changed.emit("game", "waiting")
            game_ready, game_error = self._wait_for_ports(
                game_process,
                ((self._game_port, 26001, 26002, 26003, 5222, 26400, linux_installation.cdn_port)
                 if linux_installation is not None else (self._game_port,)),
                "Game service",
                timeout_sec=self._game_readiness_timeout(),
                role="game",
            )
            if game_ready and linux_installation is not None:
                game_ready, game_error = self._wait_for_linux_tls(game_process, linux_installation)
            if not game_ready:
                self.completed.emit(
                    self._result(
                        market_process=market_process,
                        game_process=game_process,
                        market_ready=market_ready,
                        market_error=market_error,
                        game_error=game_error,
                    )
                )
                return
            if self._game_runtime_validator is not None:
                self.phase_changed.emit("game", "verifying_mods")
                try:
                    mod_runtime_snapshot = self._game_runtime_validator(game_process)
                    if mod_runtime_snapshot is None:
                        raise RuntimeError(
                            "The mod runtime validator returned no evidence."
                        )
                except Exception as exc:  # noqa: BLE001 - reported as lifecycle state
                    mod_runtime_error = f"Mod runtime verification failed: {exc}"
                    self.phase_changed.emit("game", "verification_failed")
            if mod_runtime_error is None:
                self.phase_changed.emit("game", "ready")

        self.completed.emit(
            self._result(
                market_process=market_process,
                game_process=game_process,
                market_ready=market_ready,
                game_ready=game_process is not None,
                market_error=market_error,
                mod_runtime_snapshot=mod_runtime_snapshot,
                mod_runtime_error=mod_runtime_error,
            )
        )

    def _result(self, **values: object) -> ServiceStartResult:
        return ServiceStartResult(
            market_preflight=self._market_preflight_result,
            cancelled=self._cancel_requested.is_set(),
            **values,
        )


class ServiceStopWorker(QObject):
    """Stop launcher-owned Game then Market processes outside the GUI thread."""

    completed = pyqtSignal(object)

    def __init__(
        self,
        game_process: ManagedProcess | None,
        market_process: ManagedProcess | None,
        *,
        game_graceful_timeout_sec: float = GAME_GRACEFUL_SHUTDOWN_TIMEOUT_SEC,
        market_graceful_timeout_sec: float = MARKET_GRACEFUL_SHUTDOWN_TIMEOUT_SEC,
        poll_interval_sec: float = 0.25,
        force_kill_fn: Callable[[ManagedProcess], bool] | None = None,
        graceful_game_stop_fn: Callable[[ManagedProcess], bool] | None = None,
        allow_force_game_kill: bool = True,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.monotonic,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._game_process = game_process
        self._market_process = market_process
        # EveJS currently permits seven sequential 10-second hooks, then a
        # 10-second persistence-worker drain and a 1-second close, before final
        # flush/release overhead.  Two minutes covers that full server bound;
        # Market retains its existing 15-second bound.
        self._game_graceful_timeout_sec = max(
            0.01,
            float(game_graceful_timeout_sec),
        )
        self._market_graceful_timeout_sec = max(
            0.01,
            float(market_graceful_timeout_sec),
        )
        self._poll_interval_sec = max(0.0, float(poll_interval_sec))
        self._force_kill = force_kill_fn or self._default_force_kill
        self._graceful_game_stop = (
            graceful_game_stop_fn or self._default_graceful_game_stop
        )
        self._allow_force_game_kill = bool(allow_force_game_kill)
        self._sleep = sleep_fn
        self._clock = clock_fn

    @staticmethod
    def _default_force_kill(process: ManagedProcess) -> bool:
        from ..core.host import IS_LINUX
        if IS_LINUX:
            from ..core.platform import terminate_process_tree
            return terminate_process_tree(process.pid)
        from ..core.platform import get_hidden_process_flags
        result = subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=FORCED_SHUTDOWN_TIMEOUT_SEC,
            **get_hidden_process_flags(),
        )
        return result.returncode == 0

    @staticmethod
    def _default_graceful_game_stop(process: ManagedProcess) -> bool:
        return request_graceful_server_shutdown(process.pid)

    def _request_terminate(self, process: ManagedProcess) -> bool:
        if getattr(process, "market_cargo_wrapper", False):
            # Killing only Cargo can orphan a running Market or compiler child.
            return self._force_kill(process)
        process.terminate()
        return True

    def _stop_process(
        self,
        process: ManagedProcess | None,
        request_stop: Callable[[ManagedProcess], bool],
        *,
        graceful_timeout_sec: float,
        require_clean_exit: bool = False,
        forced_shutdown_error: str | None = None,
        allow_force_kill: bool = True,
    ) -> tuple[bool, str | None]:
        if process is None or process.poll() is not None:
            return True, None
        request_error: str | None = None
        try:
            requested = request_stop(process)
        except Exception as exc:  # noqa: BLE001 - process adapters can vary
            requested = False
            request_error = f"Failed to request service shutdown: {exc}"

        if requested:
            deadline = self._clock() + graceful_timeout_sec
            while self._clock() < deadline:
                return_code = process.poll()
                if return_code is not None:
                    if require_clean_exit and return_code != 0:
                        return (
                            True,
                            "Game service exited with code "
                            f"{return_code} during graceful shutdown.",
                        )
                    return True, None
                self._sleep(self._poll_interval_sec)
            return_code = process.poll()
            if return_code is not None:
                if require_clean_exit and return_code != 0:
                    return (
                        True,
                        "Game service exited with code "
                        f"{return_code} during graceful shutdown.",
                    )
                return True, None
        elif request_error is None:
            request_error = "Service rejected the graceful shutdown request."

        if process.poll() is not None:
            return True, forced_shutdown_error or request_error

        if not allow_force_kill:
            if request_error:
                return False, request_error
            return (
                False,
                "Service did not exit before the graceful shutdown deadline; "
                "forced shutdown is disabled for this operation.",
            )

        # The force request and the owned handle settling share one budget.
        force_deadline = self._clock() + FORCED_SHUTDOWN_TIMEOUT_SEC
        try:
            forced = self._force_kill(process)
        except Exception as exc:  # noqa: BLE001 - process adapters can vary
            if process.poll() is not None:
                return True, forced_shutdown_error or request_error
            message = f"Forced service shutdown failed: {exc}"
            return False, f"{request_error} {message}" if request_error else message
        if not forced:
            if process.poll() is not None:
                return True, forced_shutdown_error or request_error
            message = "Forced service shutdown failed."
            return False, f"{request_error} {message}" if request_error else message
        while process.poll() is None:
            remaining = force_deadline - self._clock()
            if remaining <= 0:
                return False, "Service did not exit after forced shutdown."
            self._sleep(min(max(0.01, self._poll_interval_sec), remaining))
        return True, forced_shutdown_error

    @pyqtSlot()
    def run(self) -> None:
        """Stop Game before Market and emit one terminal result."""
        game_stopped, game_error = self._stop_process(
            self._game_process,
            self._graceful_game_stop,
            graceful_timeout_sec=self._game_graceful_timeout_sec,
            require_clean_exit=True,
            forced_shutdown_error=(
                "Game service stopped without verified graceful cleanup; "
                "persisted state may be incomplete."
            ),
            allow_force_kill=self._allow_force_game_kill,
        )
        market_stopped, market_error = self._stop_process(
            self._market_process,
            self._request_terminate,
            graceful_timeout_sec=self._market_graceful_timeout_sec,
        )
        self.completed.emit(
            ServiceStopResult(
                game_stopped=game_stopped,
                market_stopped=market_stopped,
                game_error=game_error,
                market_error=market_error,
            )
        )


class ServiceMonitor(QObject):
    """Probe Game and Market endpoints in its owning thread."""

    probe_observed = pyqtSignal(object)
    probe_changed = pyqtSignal(object)

    def __init__(
        self,
        interval_ms: int = 5_000,
        parent: QObject | None = None,
        *,
        game_port: int = int(Ports.GAME_TCP),
        linux_root: str = "",
    ) -> None:
        super().__init__(parent)
        self._interval_ms = max(250, int(interval_ms))
        self._game_port = validate_port(game_port, label="Game service")
        self._linux_root = linux_root
        self._shutdown_requested = threading.Event()
        self._startup_timer: QTimer | None = None
        self._timer: QTimer | None = None
        self._last_reachability: tuple[bool, bool, int | None, int | None] | None = None
        self._ownership_lock = threading.Lock()
        self._owned_pids: tuple[int | None, int | None] = (None, None)

    def request_shutdown(self) -> None:
        """Record a cross-thread shutdown intent without touching Qt objects."""
        self._shutdown_requested.set()

    def set_owned_processes(self, game_pid: int | None, market_pid: int | None) -> None:
        """Update process identity without queueing behind an in-flight probe."""
        with self._ownership_lock:
            self._owned_pids = (game_pid, market_pid)

    @pyqtSlot()
    def start(self) -> None:
        """Defer monitor activation until the owning event loop is running."""
        if self._startup_timer is None:
            self._startup_timer = QTimer(self)
            self._startup_timer.setSingleShot(True)
            self._startup_timer.timeout.connect(self._begin_monitoring)
        self._startup_timer.start(0)

    @pyqtSlot()
    def _begin_monitoring(self) -> None:
        """Start periodic work or quit when shutdown won the startup race."""
        startup_timer = self._startup_timer
        self._startup_timer = None
        if startup_timer is not None:
            startup_timer.stop()
            startup_timer.deleteLater()
        if self._shutdown_requested.is_set():
            QThread.currentThread().quit()
            return
        if self._timer is None:
            self._timer = QTimer(self)
            self._timer.setInterval(self._interval_ms)
            self._timer.timeout.connect(self.probe_now)
        if not self._timer.isActive():
            self._timer.start()
        self.probe_now()

    @pyqtSlot()
    def probe_now(self) -> None:
        """Probe endpoints, publishing every observation and changed state."""
        if self._shutdown_requested.is_set():
            return
        sample_started_ns = time.monotonic_ns()
        with self._ownership_lock:
            game_pid, market_pid = self._owned_pids
        game_reachable = native_game_ready(self._game_port, pid=game_pid)
        if game_reachable and self._linux_root:
            from ..core.linux_client import require_backend_tls
            from ..core.linux_installation import LinuxInstallation
            try:
                installation = LinuxInstallation.load(self._linux_root)
                require_backend_tls(
                    installation, self._game_port, deadline=time.monotonic() + 6,
                )
            except (OSError, ValueError):
                game_reachable = False
        market_reachable = native_market_ready(pid=market_pid)
        if self._shutdown_requested.is_set():
            return
        reachability = (game_reachable, market_reachable, game_pid, market_pid)
        probe = ServiceProbe(
            game_reachable=game_reachable,
            market_reachable=market_reachable,
            game_pid=game_pid,
            market_pid=market_pid,
            sample_started_ns=sample_started_ns,
        )
        # Runtime identity can change while reachability remains stable (for
        # example, an externally replaced process binds the same port).  Keep
        # the de-duplicated status signal, but expose every completed probe so
        # the GUI owner can periodically validate its process-bound evidence.
        self.probe_observed.emit(probe)
        if reachability == self._last_reachability:
            return
        self._last_reachability = reachability
        self.probe_changed.emit(probe)

    @pyqtSlot()
    def stop(self) -> None:
        """Record shutdown intent and release the periodic worker timer."""
        self.request_shutdown()
        if self._timer is None:
            return
        self._timer.stop()
        self._timer.deleteLater()
        self._timer = None
