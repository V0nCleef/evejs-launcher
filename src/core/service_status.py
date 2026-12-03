"""Pure runtime status model shared by every launcher presentation surface."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Protocol

from src.core.runtime.endpoints import RuntimeEndpoints


class ServiceState(Enum):
    """Lifecycle state for a reachable launcher service."""

    OFFLINE = "offline"
    STARTING = "starting"
    ONLINE = "online"
    STOPPING = "stopping"
    FAILED = "failed"
    UNKNOWN = "unknown"


class RuntimeBackend(Enum):
    """Persisted runtime implementation selected by the user."""

    NATIVE = "native"
    DOCKER_COMPOSE = "docker_compose"


class DockerControlPolicy(Enum):
    """Docker control capability selected by the user."""

    CONNECT_ONLY = "connect_only"
    MANAGED = "managed"


class ProcessLike(Protocol):
    """Minimal subprocess interface needed by the pure status derivation."""

    pid: int

    def poll(self) -> int | None: ...


@dataclass(frozen=True)
class RuntimeSnapshot:
    """One authoritative observation fanned out to Home, nav, and footer."""

    game: ServiceState
    market: ServiceState
    running_clients: int
    game_pid: int | None = None
    market_pid: int | None = None
    game_owned: bool = False
    market_owned: bool = False
    game_error: str | None = None
    market_error: str | None = None
    backend: RuntimeBackend = RuntimeBackend.NATIVE
    docker_control_policy: DockerControlPolicy | None = None
    game_container: str | None = None
    market_container: str | None = None
    game_health: str | None = None
    market_health: str | None = None
    endpoints: RuntimeEndpoints | None = None
    target_identity: str | None = None
    settings_identity: str | None = None
    monitor_generation: int | None = None
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    # Privacy-safe SHA-256 of Docker's full container ID plus StartedAt.
    # Raw container identity/timestamps never cross the inspection boundary.
    game_runtime_identity: str | None = None
    # Status may remain observable while the selected mod setup is unusable.
    # Such an observation is presentation, not mod/client/data authority.
    docker_mod_error: str | None = None
    startup_started_ns: int | None = None
    startup_delayed: bool = False
    startup_can_cancel: bool = False

    def is_native_external(self, role: str) -> bool:
        """The endpoint answered, but no Launcher-owned process binds it to this installation."""
        return (
            self.backend is RuntimeBackend.NATIVE
            and getattr(self, role) is ServiceState.ONLINE
            and not getattr(self, f"{role}_owned")
            and getattr(self, f"{role}_pid") is None
        )


def derive_service_state(
    *,
    reachable: bool,
    process: ProcessLike | None,
    intent: ServiceState | None = None,
    last_error: str | None = None,
) -> tuple[ServiceState, int | None, str | None]:
    """Derive state, owned PID, and diagnostic from one service observation.

    Reachability remains authoritative for services started outside the launcher.
    A queued start remains starting while its worker owns the process handle, and
    an owned live process that is not reachable is also still starting.  If that
    process exits before readiness, the failed state is retained for diagnosis.
    """

    return_code: int | None = None
    alive = False
    pid: int | None = None
    if process is not None:
        return_code = process.poll()
        alive = return_code is None
        if alive:
            pid = int(process.pid)

    if intent is ServiceState.STOPPING:
        return ServiceState.STOPPING, pid, last_error
    if reachable:
        return ServiceState.ONLINE, pid, None
    if last_error:
        return ServiceState.FAILED, pid, last_error
    if alive:
        return ServiceState.STARTING, pid, last_error
    if process is not None and intent is ServiceState.STARTING:
        diagnostic = last_error or f"Process exited before readiness (code {return_code})"
        return ServiceState.FAILED, None, diagnostic
    if intent is ServiceState.STARTING:
        return ServiceState.STARTING, None, None
    return ServiceState.OFFLINE, None, None
