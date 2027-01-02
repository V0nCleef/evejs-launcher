"""Runtime-selected Native and Docker character data providers.

Docker volume rosters and shared-store details use bounded read-only SQLite
projections. Legacy details retain the allowlisted Config Editor export.
A verified host bind can use the native SQLite reader.
"""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass, replace
import hashlib
import json
import logging
import math
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Callable, Mapping, Protocol

from src.core import db
from src.core.db import Account, Character
from src.core.evejs_compatibility import SHARED_STORE_EVEJS_VERSIONS
from src.core.mod_evejs_compatibility import installed_evejs_version
from src.core.mod_lifecycle_lock import DockerOfflineExportBusyError, docker_offline_export
from src.core.runtime.character_display import DISPLAY_SCRIPT
from src.core.runtime.character_roster import ROSTER_IDENTITIES_SCRIPT, ROSTER_SCRIPT
from src.core.runtime.data_diagnostics import DataDiagnostic, value_kind
from src.core.runtime.docker_cli import (
    DockerCommandError,
    DockerCommandRunner,
    DockerStructuredOutputError,
)
from src.core.runtime.docker_compose import (
    ComposeConfig,
    ComposeInspector,
    ComposeTarget,
    ContainerRecord,
    RuntimeEndpoints,
    resolve_mount,
)
from src.core.service_status import DockerControlPolicy


_GAME_STORE_TARGET = "/var/lib/evejs/gameStore"
_LU_COMPOSE_FILE = "compose.lu-public.json"
_CONFIG_PROXY_ENV = "EVEJS_CONFIG_CLI_DOCKER_PROXY=1"
_CONFIG_CLI_PATH = "/app/tools/ConfigEditor/config-manager-cli.js"
_EXPORT_COMMAND = "database-export"
_DEFAULT_TIMEOUT = 20.0
_DEFAULT_OUTPUT_LIMIT = 8 * 1024 * 1024
_MAX_PLAYERS = 10_000
_MAX_TEXT_LENGTH = 256
# Bounded number of stdout positions probed for the export document before the
# response is treated as malformed.
_MAX_DOCUMENT_OFFSETS = 32


log = logging.getLogger(__name__)


class DataSourceError(RuntimeError):
    """Private-safe runtime data failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str, *, diagnostic: DataDiagnostic | None = None) -> None:
        self.code = code
        self.diagnostic = diagnostic
        super().__init__(message[:160])


class RuntimeDataSource(Protocol):
    """Backend-neutral account and character-detail interface."""

    def load_accounts(self) -> list[Account]:
        """Return every account and its characters."""

    def get_character_detail(self, char_id: int) -> dict | None:
        """Return one backend-neutral character detail object."""


@dataclass(frozen=True)
class RuntimeDataSelection:
    """Data provider plus target-specific endpoints and cache identity."""

    data_source: RuntimeDataSource
    endpoints: RuntimeEndpoints | None
    target_identity: str
    settings_identity: str | None = None
    monitor_generation: int | None = None
    group_identity: str | None = None


@dataclass(frozen=True)
class _ExportProjection:
    """Secret-free result crossing the structured Docker parser boundary."""

    status: str
    value: object | None = None
    diagnostic: DataDiagnostic | None = None
    warnings: tuple[DataDiagnostic, ...] = ()


class NativeDataSource:
    """Preserve the launcher's existing host ``_local`` SQLite behavior."""

    def __init__(
        self,
        evejs_root: str,
        *,
        accounts_loader: Callable[[str], list[Account]] | None = None,
        detail_loader: Callable[[str, int], dict | None] | None = None,
    ) -> None:
        self.evejs_root = evejs_root
        self._accounts_loader = accounts_loader or db.load_accounts
        self._detail_loader = detail_loader or db.get_character_detail

    def load_accounts(self) -> list[Account]:
        return self._accounts_loader(self.evejs_root)

    def load_accounts_progressively(self, publish_roster: db.RosterPublisher) -> list[Account]:
        if self._accounts_loader is db.load_accounts:
            return db.load_accounts(self.evejs_root, publish_roster=publish_roster)
        return self.load_accounts()

    def get_character_detail(self, char_id: int) -> dict | None:
        return self._detail_loader(self.evejs_root, char_id)


class SqliteGameStoreDataSource:
    """Read a verified Docker gameStore bind through the native SQLite model."""

    def __init__(self, game_store_path: Path) -> None:
        self.game_store_path = game_store_path.resolve()

    def load_accounts(self) -> list[Account]:
        return db.load_accounts_from_game_store(self.game_store_path)

    def load_accounts_progressively(self, publish_roster: db.RosterPublisher) -> list[Account]:
        return db.load_accounts_from_game_store(self.game_store_path, publish_roster=publish_roster)

    def get_character_detail(self, char_id: int) -> dict | None:
        return db.get_character_detail_from_game_store(self.game_store_path, char_id)


class DockerExportDataSource:
    """Read volume-backed Docker data through one exact CLI export contract."""

    def __init__(
        self,
        target: ComposeTarget,
        server_record: ContainerRecord,
        runner: object,
        target_identity: str,
        *,
        control_policy: DockerControlPolicy,
        timeout: float = _DEFAULT_TIMEOUT,
        output_limit: int = _DEFAULT_OUTPUT_LIMIT,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if output_limit <= 0:
            raise ValueError("output_limit must be positive")
        self.target = target
        self.server_record = server_record
        self.runner = runner
        self.target_identity = target_identity
        self.control_policy = control_policy
        self.timeout = float(timeout)
        self.output_limit = int(output_limit)
        self.warnings: tuple[DataDiagnostic, ...] = ()

    def _warn(self, diagnostic: DataDiagnostic) -> None:
        if diagnostic not in self.warnings and len(self.warnings) < 32:
            self.warnings = (*self.warnings, diagnostic)
            log.warning("Docker character data degraded %s", diagnostic.summary())

    def load_accounts(self) -> list[Account]:
        return self.load_accounts_progressively()

    def load_accounts_progressively(self, publish_roster: db.RosterPublisher | None = None) -> list[Account]:
        self.warnings = ()
        roster_script = ROSTER_SCRIPT if publish_roster is None else ROSTER_IDENTITIES_SCRIPT
        value = self._load_export(None, _map_roster_accounts, roster_script=roster_script)
        if not isinstance(value, list):
            raise DataSourceError(
                "malformed_export",
                "Docker character export returned an invalid account projection.",
            )
        if publish_roster is not None:
            for account in value:
                for character in account.characters:
                    character.statistics_available = False
            if not publish_roster(value):
                return value
        try:
            display = self._load_export(None, _map_display_values, display=True)
        except DataSourceError as error:
            self._warn(error.diagnostic or DataDiagnostic("display", "parser_rejected"))
            return value

        def enrich(character):
            current = display.get(character.char_id)
            if current is None:
                return character
            return replace(
                character,
                isk=current.get("balance", character.isk),
                skill_points=int(current.get("skillPoints", character.skill_points)),
                ship_name=current.get("shipName") or character.ship_name,
                ship_type_id=current.get("shipTypeID", character.ship_type_id),
                security_status=current.get("securityStatus", character.security_status),
                location=current.get("solarSystemName", character.location),
                statistics_available=True,
            )

        return [replace(account, characters=[enrich(character) for character in account.characters]) for account in value]

    def get_character_detail(self, char_id: int) -> dict | None:
        self.warnings = ()
        requested_id = _positive_id(char_id)
        try:
            release = installed_evejs_version(self.target.project_directory)
        except OSError:
            release = None
        # LU images do not ship the legacy Config Editor. A missing or
        # newer base-version record must never send LU to database-export.
        if (release in SHARED_STORE_EVEJS_VERSIONS
                or self.target.lu_link or self.target.compose_file.name.casefold() == _LU_COMPOSE_FILE):
            from .. import pilot_skills
            if pilot_skills.wanted(requested_id):
                def checked(payload):
                    try:
                        return pilot_skills.projected(payload, requested_id, _map_display_values)
                    except (TypeError, ValueError, OverflowError) as error:
                        raise DataSourceError("malformed_export", "Invalid pilot details.") from error
                with pilot_skills.shared_display(requested_id):
                    return self._load_export(requested_id, checked, display=True).get(requested_id)
            display = self._load_export(requested_id, _map_display_values, display=True)
            return display.get(requested_id)
        value = self._load_export(
            requested_id,
            lambda payload: _map_export_detail(payload, requested_id),
        )
        if value is not None and not isinstance(value, dict):
            raise DataSourceError(
                "malformed_export",
                "Docker character export returned an invalid character projection.",
            )
        if value is not None:
            try:
                display = self._load_export(requested_id, _map_display_values, display=True)
            except DataSourceError as error:
                self._warn(error.diagnostic or DataDiagnostic("display", "parser_rejected"))
                display = {}
            value.update(display.get(requested_id, {}))
        return value

    def _load_export(
        self,
        char_id: int | None,
        projector: Callable[[Mapping[str, object]], object],
        *, display: bool = False, roster_script: str | None = None,
    ) -> object | None:
        stage = "display" if display else "roster" if roster_script else "detail"
        command = self._command(char_id, display=display, roster_script=roster_script)
        args = self.target.compose_args(self.runner.executable, *command)
        self._assert_allowlisted(args, char_id, display=display, roster_script=roster_script)
        try:
            with docker_offline_export(self.target.project_directory) if command[0] == "run" else nullcontext():
                projection = self.runner.run_parsed(
                    args,
                    cwd=self.target.project_directory,
                    parser=lambda stdout: _project_export_stdout(
                        stdout,
                        output_limit=self.output_limit,
                        projector=projector,
                        stage=stage,
                    ),
                    timeout=self.timeout,
                )
        except DockerOfflineExportBusyError as exc:
            raise DataSourceError(
                "mod_lifecycle_busy", str(exc), diagnostic=DataDiagnostic(stage, "mod_lifecycle_busy"),
            ) from None
        except FileNotFoundError as exc:
            raise DataSourceError(
                "docker_cli_unavailable",
                "Docker character data is unavailable because the Docker CLI was not found.",
                diagnostic=DataDiagnostic(stage, "command_unavailable"),
            ) from exc
        except DockerCommandError as exc:
            error = _command_failure(exc)
            error.diagnostic = DataDiagnostic(stage, "command_timeout" if exc.result.timed_out else "command_failed")
            raise error from None
        except DockerStructuredOutputError as exc:
            if exc.code == "too_large":
                raise DataSourceError(
                    "export_too_large",
                    "Docker character export exceeded the safe response limit.",
                    diagnostic=DataDiagnostic(stage, "too_large"),
                ) from None
            raise DataSourceError(
                "malformed_export",
                "Docker character export returned malformed JSON.",
                diagnostic=DataDiagnostic(stage, "parser_rejected"),
            ) from None
        except OSError as exc:
            raise DataSourceError(
                "docker_cli_unavailable",
                "Docker character data is unavailable because the Docker CLI could not start.",
                diagnostic=DataDiagnostic(stage, "command_unavailable"),
            ) from exc

        if not isinstance(projection, _ExportProjection):
            raise DataSourceError(
                "export_failed",
                "Docker character export returned an unsupported parsed result.",
                diagnostic=DataDiagnostic(stage, "unsupported_result"),
            )
        if projection.status == "too_large":
            raise DataSourceError(
                "export_too_large",
                "Docker character export exceeded the safe response limit.",
                diagnostic=DataDiagnostic(stage, "too_large"),
            )
        if projection.status != "ok":
            raise DataSourceError(
                "malformed_export",
                f"Docker {stage} data could not be validated ({(projection.diagnostic or DataDiagnostic()).reason}).",
                diagnostic=(projection.diagnostic or DataDiagnostic(reason="parser_rejected")).at(stage),
            )
        for warning in projection.warnings:
            self._warn(warning.at(stage))
        return projection.value

    def _command(
        self, char_id: int | None, *, display: bool = False, roster_script: str | None = None,
    ) -> tuple[str, ...]:
        raw_state = (self.server_record.raw_state or "").casefold()
        if not self.server_record.exists:
            raise DataSourceError(
                "container_unavailable",
                "Docker character data is unavailable until the Server container exists.",
            )
        if raw_state == "running":
            prefix = ("exec", "-T")
        elif raw_state in {"created", "exited", "dead"}:
            if self.control_policy is DockerControlPolicy.CONNECT_ONLY:
                raise DataSourceError(
                    "connect_only_stopped",
                    "Docker character data requires a running Server container in Connect-only mode.",
                )
            prefix = self._offline_export_prefix()
        else:
            raise DataSourceError(
                "container_busy",
                "Docker character data is unavailable while the Server container changes state.",
            )
        if display or roster_script is not None:
            if roster_script is not None and (
                display or char_id is not None or roster_script not in (ROSTER_SCRIPT, ROSTER_IDENTITIES_SCRIPT)
            ):
                raise ValueError("Invalid Docker roster query.")
            from .. import pilot_skills
            script = roster_script or DISPLAY_SCRIPT
            if display and pilot_skills.for_display(char_id):
                script = pilot_skills.display_script(DISPLAY_SCRIPT)
            command = (*prefix, "-e", "NODE_OPTIONS=", "server", "node", "-e", script)
            return command if char_id is None else (*command, str(char_id))
        if self.target.lu_link or self.target.compose_file.name.casefold() == _LU_COMPOSE_FILE:
            raise DataSourceError("export_unsupported", "Use the Living Universe read-only character query.")
        command = (
            *prefix,
            "-e",
            _CONFIG_PROXY_ENV,
            "server",
            "node",
            _CONFIG_CLI_PATH,
            _EXPORT_COMMAND,
        )
        return command if char_id is None else (*command, str(char_id))

    def _offline_export_prefix(self) -> tuple[str, ...]:
        prefix = ("run", "--rm", "--no-deps", "-T")
        if self.target.compose_file.name.casefold() != _LU_COMPOSE_FILE:
            return prefix

        # Compose run replaces CMD but inherits the Sandbox entrypoint. That
        # supervisor accepts only "server" and owns Game's settings journal.
        # A read-only query needs the image's original entrypoint, including
        # its version and recovery guards, without entering the Game wrapper.
        from .. import lu_docker_sandbox
        from ..lu_docker_update import _existing_world
        root = self.target.project_directory
        try:
            if _existing_world(root).target != self.target:
                raise ValueError("Unexpected LU project or Compose overrides.")
            if lu_docker_sandbox.profile(root) is None:
                return prefix
        except (OSError, RuntimeError, ValueError, TypeError, KeyError):
            raise DataSourceError(
                "unsupported_layout",
                "The stopped LU Docker project could not be verified. Check its Sandbox settings and last clean shutdown.",
            ) from None
        return (*prefix, "--pull", "never", "--entrypoint", "/app/docker/entrypoint.sh")

    def _assert_allowlisted(
        self,
        args: tuple[str, ...],
        char_id: int | None,
        *, display: bool = False, roster_script: str | None = None,
    ) -> None:
        expected = self.target.compose_args(
            self.runner.executable,
            *self._command(char_id, display=display, roster_script=roster_script),
        )
        if args != expected:
            raise RuntimeError("Docker data command is outside the exact export allowlist.")


def native_data_selection(
    evejs_root: str,
    *,
    accounts_loader: Callable[[str], list[Account]] | None = None,
    detail_loader: Callable[[str, int], dict | None] | None = None,
) -> RuntimeDataSelection:
    """Create the unchanged Native provider with a root-specific cache identity."""
    return RuntimeDataSelection(
        NativeDataSource(
            evejs_root,
            accounts_loader=accounts_loader,
            detail_loader=detail_loader,
        ),
        None,
        _target_digest("native", evejs_root),
    )


def select_docker_data_source(
    target: ComposeTarget,
    config: ComposeConfig,
    records: Mapping[str, ContainerRecord],
    runner: object,
    *,
    control_policy: DockerControlPolicy,
    settings_identity: str | None = None,
    monitor_generation: int | None = None,
) -> RuntimeDataSelection:
    """Select the authoritative bind or in-container Docker data contract."""
    server = config.services.get("server")
    if server is None:
        raise DataSourceError(
            "unsupported_layout",
            "The selected Docker project has no supported Server data layout.",
        )
    try:
        mount = resolve_mount(server.mounts, _GAME_STORE_TARGET)
    except ValueError as exc:
        raise DataSourceError(
            "unsupported_layout",
            "The selected Docker project has an ambiguous Server data layout.",
        ) from exc
    if mount is None:
        raise DataSourceError(
            "unsupported_layout",
            "The selected Docker project does not expose a supported Server data layout.",
        )

    identity = docker_project_identity(target, config.project_name, config=config)
    if mount.type.casefold() == "bind":
        # resolve_mount returns the owning mount, which may cover the whole
        # data root rather than gameStore itself. Preserve its relative suffix.
        suffix = PurePosixPath(_GAME_STORE_TARGET).relative_to(mount.target)
        game_store_path = _resolve_bind_source(target, mount.source).joinpath(*suffix.parts)
        if not (game_store_path / "gamestore.sqlite").is_file():
            raise DataSourceError(
                "bind_unavailable",
                "The selected Docker project's authoritative game data is not initialized.",
            )
        source: RuntimeDataSource = SqliteGameStoreDataSource(game_store_path)
    elif mount.type.casefold() == "volume":
        source = DockerExportDataSource(
            target,
            records.get("server", ContainerRecord.absent("server")),
            runner,
            identity,
            control_policy=control_policy,
        )
    else:
        raise DataSourceError(
            "unsupported_layout",
            "The selected Docker project uses an unsupported Server data mount.",
        )
    return RuntimeDataSelection(
        source,
        config.endpoints,
        identity,
        settings_identity,
        monitor_generation,
        config.game_store_identity,
    )


def resolve_docker_data_target(
    target_factory: Callable[[], ComposeTarget],
) -> ComposeTarget:
    """Resolve the mod-attached target, naming a stale mod state precisely.

    The mod bridge fails closed on a missing loader folder or an unfinished
    transaction.  That is a fixable mod state, not an unexpected fault, so it
    crosses the worker boundary as its own redacted, user-actionable code.
    """
    from src.core.runtime.data_diagnostics import DOCKER_MODS_UNAVAILABLE_MESSAGE
    from src.core.runtime.docker_mod_images import DockerModImageError
    from src.core.runtime.docker_mods import DockerModBridgeError

    try:
        return target_factory()
    except (DockerModBridgeError, DockerModImageError):
        raise DataSourceError(
            "docker_mods_unavailable",
            DOCKER_MODS_UNAVAILABLE_MESSAGE,
            diagnostic=DataDiagnostic(stage="mods", reason="mods_unavailable"),
        ) from None


def inspect_docker_data_source(
    target: ComposeTarget,
    *,
    control_policy: DockerControlPolicy,
    settings_identity: str | None = None,
    monitor_generation: int | None = None,
    runner_factory: Callable[[], object] | None = None,
    inspector_factory: Callable[[object], object] | None = None,
) -> RuntimeDataSelection:
    """Inspect and select Docker data entirely within the caller's worker."""
    make_runner = runner_factory or (
        lambda: DockerCommandRunner(output_limit=_DEFAULT_OUTPUT_LIMIT)
    )
    make_inspector = inspector_factory or ComposeInspector
    try:
        runner = make_runner()
        inspector = make_inspector(runner)
        report = inspector.preflight(target)
    except FileNotFoundError as exc:
        raise DataSourceError(
            "docker_cli_unavailable",
            "Docker character data is unavailable because the Docker CLI was not found.",
        ) from exc
    except (OSError, TypeError, ValueError) as exc:
        raise DataSourceError(
            "docker_preflight_failed",
            "Docker character data could not be inspected safely.",
        ) from exc

    if not report.ok or report.config is None or report.records is None:
        raise DataSourceError(
            "docker_preflight_failed",
            "The selected Docker project did not pass safe character-data inspection.",
        )
    return select_docker_data_source(
        target,
        report.config,
        report.records,
        runner,
        control_policy=control_policy,
        settings_identity=settings_identity,
        monitor_generation=monitor_generation,
    )


def docker_project_identity(
    target: ComposeTarget,
    effective_project_name: str | None,
    *,
    config: ComposeConfig | None = None,
) -> str:
    """Return a private-safe identity for the exact effective Compose target.

    Mutating workers must be invalidated when either the ordered file chain or
    any Compose file changes in place.  Hashing the bytes here keeps paths and
    configuration private while letting a fresh preflight detect drift from a
    monitor observation made against older content.
    """
    compose_files = (target.compose_file, *target.override_files)
    compose_material: list[str] = []
    for path in compose_files:
        try:
            content_digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            content_digest = "unreadable"
        compose_material.extend((str(path), content_digest))
    effective_material = ""
    if isinstance(config, ComposeConfig):
        services = []
        for service_name in sorted(config.services):
            service = config.services[service_name]
            services.append(
                {
                    "name": service_name,
                    "image": service.image,
                    "pullPolicy": service.pull_policy,
                    "healthcheck": service.has_healthcheck,
                    "dependencies": sorted(service.dependencies),
                    "stopGracePeriod": service.stop_grace_period,
                    "mounts": [
                        {
                            "type": mount.type,
                            "source": mount.source,
                            "target": mount.target,
                        }
                        for mount in service.mounts
                    ],
                }
            )
        endpoints = (
            {
                name: {
                    "service": endpoint.service,
                    "host": endpoint.host,
                    "port": endpoint.port,
                    "target": endpoint.target,
                    "protocol": endpoint.protocol,
                }
                for name, endpoint in sorted(vars(config.endpoints).items())
            }
            if isinstance(config.endpoints, RuntimeEndpoints)
            else {}
        )
        effective_material = json.dumps(
            {
                "services": services,
                "endpoints": endpoints,
                "capabilities": {
                    "init": config.capabilities.init,
                    "marketTools": config.capabilities.market_tools,
                },
                "effectiveConfigDigest": config.effective_config_digest,
            },
            separators=(",", ":"),
            sort_keys=True,
        )
    return _target_digest(
        "docker",
        str(target.project_directory),
        target.project_name or "",
        effective_project_name or "",
        effective_material,
        *compose_material,
    )


def docker_settings_identity(
    project_root: str,
    compose_file: str,
    project_name: str | None,
) -> str:
    """Return a private-safe identity for the selected monitor settings."""
    return _target_digest(
        "docker-settings",
        str(project_root),
        str(compose_file),
        project_name or "",
    )


def _target_digest(kind: str, *parts: str) -> str:
    material = "\0".join((kind, *parts)).encode("utf-8", errors="surrogatepass")
    return f"{kind}:{hashlib.sha256(material).hexdigest()}"


def _resolve_bind_source(target: ComposeTarget, source: str) -> Path:
    candidate = Path(source)
    if not candidate.is_absolute() and not PureWindowsPath(source).is_absolute():
        candidate = target.project_directory / candidate
    return candidate.resolve()


def _command_failure(error: DockerCommandError) -> DataSourceError:
    result = error.result
    if result.timed_out:
        return DataSourceError(
            "export_timeout",
            "Docker character export timed out before returning safe data.",
        )
    if result.returncode == 127:
        return DataSourceError(
            "export_unsupported",
            "The selected EveJS image does not support character export.",
        )
    if result.returncode is None:
        return DataSourceError(
            "docker_cli_unavailable",
            "Docker character data is unavailable because the Docker CLI could not start.",
        )
    return DataSourceError(
        "export_failed",
        "Docker character export did not complete successfully.",
    )


def _document_offsets(stdout: str) -> list[int]:
    """Return bounded candidate start positions for the export document."""
    offsets: list[int] = []
    position = 0
    while position <= len(stdout) and len(offsets) < _MAX_DOCUMENT_OFFSETS:
        if stdout.startswith("{", position):
            offsets.append(position)
        newline = stdout.find("\n", position)
        if newline < 0:
            break
        position = newline + 1
        while stdout.startswith((" ", "\t", "\r"), position):
            position += 1
    return offsets


def _project_export_stdout(
    stdout: str,
    *,
    output_limit: int,
    projector: Callable[[Mapping[str, object]], object],
    stage: str = "unknown",
) -> _ExportProjection:
    """Parse raw export JSON and release only its validated safe projection."""

    if len(stdout.encode("utf-8")) > output_limit:
        return _ExportProjection("too_large")
    warnings = []
    payload = None
    try:
        payload = _decode_export_payload(stdout)
        value = _map_roster_accounts(payload, warnings=warnings) if projector is _map_roster_accounts else projector(payload)
    except DataSourceError as error:
        diagnostic = error.diagnostic or DataDiagnostic(reason="invalid_collection")
        if payload is not None:
            diagnostic = replace(diagnostic, **{
                key: len(payload[key]) if isinstance(payload.get(key), list) else None
                for key in ("accounts", "players")})
        return _ExportProjection("invalid", diagnostic=diagnostic.at(stage))
    return _ExportProjection("ok", value, warnings=tuple(warnings))


def _decode_export_payload(stdout: str) -> Mapping[str, object]:
    """Decode the export document from a stream that may carry other output.

    Anything the container loads before the CLI — a mod preload hook attached
    through ``NODE_OPTIONS``, a Node deprecation warning — writes to the same
    stdout the export uses.  The document is the first complete JSON object
    that carries the export's own player collection, so decode from there
    instead of requiring the whole buffer to be the payload.
    """
    decoder = json.JSONDecoder()
    for offset in _document_offsets(stdout):
        try:
            payload, _end = decoder.raw_decode(stdout, offset)
        except (ValueError, UnicodeError):
            continue
        if isinstance(payload, Mapping) and isinstance(payload.get("players"), list):
            return payload
    raise DataSourceError(
        "malformed_export",
        "Docker character export returned malformed JSON.",
        diagnostic=DataDiagnostic(reason="invalid_json"),
    )


def _parse_export_player(
    player: object,
) -> tuple[str, int, str, bool, Character] | None:
    """Map one exported record, or ``None`` when it is not a live character.

    A character biomassed in game keeps its row with ``accountId`` cleared, so
    the export still lists it under a placeholder account.  The Native SQLite
    reader skips exactly those rows; skipping them here holds both readers to
    one contract instead of letting a retired pilot invalidate the roster.
    """
    if not isinstance(player, Mapping) or "accountId" not in player:
        raise ValueError
    if player["accountId"] is None:
        return None
    char_id = _checked("characterId", player.get("characterId"), _positive_id)
    username = _checked("accountName", player.get("accountName"), _account_name)
    account_id = _checked("accountId", player.get("accountId"), _nonnegative_int)
    banned = _checked("banned", player.get("banned"), _strict_bool)
    role = "gm" if _checked("isGM", player.get("isGM"), _strict_bool) else "0"
    character = Character(
        char_id=char_id,
        name=_checked("characterName", player.get("characterName"), _required_text),
        needs_appearance=player.get("needsAppearance") is True,
        isk=_number_as_int(player.get("balance", 0)),
        skill_points=_number_as_int(player.get("skillPoints", 0)),
        ship_name=_optional_text(player.get("shipName"), "—"),
        ship_type_id=_number_as_int(player.get("shipTypeID", 0)),
        location=_optional_text(player.get("solarSystemName"), "—"),
        security_status=_finite_float(player.get("securityStatus") if player.get("securityStatus") is not None else player.get("securityRating", 0.0)),
    )
    return username, account_id, role, banned, character


def _invalid(reason, field="unknown", value=None):
    raise DataSourceError("malformed_export", "Docker character data failed validation.",
                          diagnostic=DataDiagnostic(reason=reason, field=field, value_type=value_kind(value))) from None


def _checked(field, value, validator):
    try:
        return validator(value)
    except (TypeError, ValueError, OverflowError):
        _invalid("invalid_field", field, value)


def _account_name(value):
    """Validate an account key without changing the server's exact identity."""
    if (not isinstance(value, str) or not value.strip() or len(value) > _MAX_TEXT_LENGTH
            or any(ord(character) < 32 for character in value)):
        raise ValueError
    value.encode("utf-8")  # Reject malformed Unicode before profile-key hashing.
    return value


def _roster_display(player, warnings):
    """Discard only unusable optional display values; never relax identities."""
    result = dict(player)
    for field, validator, default in (
        ("balance", _number_as_int, 0), ("skillPoints", _number_as_int, 0),
        ("shipTypeID", _number_as_int, 0), ("securityStatus", _finite_float, 0.0),
        ("shipName", lambda value: _optional_text(value, "—"), "—"),
        ("solarSystemName", lambda value: _optional_text(value, "—"), "—"),
    ):
        value = result.get(field, result.get("securityRating", default) if field == "securityStatus" else default)
        try:
            result[field] = validator(value)
        except (ValueError, TypeError, OverflowError):
            diagnostic = DataDiagnostic(reason="invalid_field", field=field, value_type=value_kind(value))
            if diagnostic not in warnings and len(warnings) < 16:
                warnings.append(diagnostic)
            result[field] = default
    return result


def _map_roster_accounts(payload: Mapping[str, object], *, warnings=None, tolerate_display=True) -> list[Account]:
    warnings = [] if warnings is None else warnings
    accounts, players = payload.get("accounts"), payload.get("players")
    if not isinstance(accounts, list) or len(accounts) > _MAX_PLAYERS or not isinstance(players, list) or len(players) > _MAX_PLAYERS:
        _invalid("invalid_collection", "accounts" if not isinstance(accounts, list) or len(accounts) > _MAX_PLAYERS else "players")
    identities = {}
    names = set()
    try:
        for account in accounts:
            if not isinstance(account, Mapping):
                raise ValueError
            identity = _checked("accountId", account.get("accountId"), _nonnegative_int)
            name = _checked("accountName", account.get("accountName"), _account_name)
            banned = _checked("banned", account.get("banned", False), _strict_bool)
            gm = _checked("isGM", account.get("isGM", False), _strict_bool)
            role = "gm" if gm else _checked("role", account.get("role", "0"), _required_text)
            if identity in identities:
                _invalid("duplicate_identity", "accountId", identity)
            if name in names:
                _invalid("duplicate_identity", "accountName", name)
            names.add(name)
            identities[identity] = Account(name, identity, role, banned)
        valid = []
        for player in players:
            if not isinstance(player, Mapping) or "accountId" not in player:
                raise ValueError
            identity = player.get("accountId")
            if identity is None:
                continue
            identity = _checked("accountId", identity, _nonnegative_int)
            if identity not in identities:
                continue
            account = identities[identity]
            if player.get("accountName") != account.username:
                _invalid("account_mismatch", "accountName", player.get("accountName"))
            for field, expected in (("banned", account.banned), ("isGM", account.role == "gm")):
                if _checked(field, player.get(field), _strict_bool) is not expected:
                    _invalid("account_mismatch", field, player.get(field))
            # Account membership and account flags come from the account table.
            current = dict(player, banned=account.banned, isGM=account.role == "gm")
            valid.append(_roster_display(current, warnings) if tolerate_display else current)
        mapped = _map_export_accounts({"players":valid})
        for account in mapped:
            identities[account.account_id].characters = account.characters
        skipped = len(players) - len(valid) + _nonnegative_int(payload.get("skippedRecords", 0))
        if skipped:
            log.info("Docker roster omitted %s unmatched or retired records", skipped)
        return sorted(identities.values(),key=lambda account:account.username.casefold())
    except (TypeError, ValueError, OverflowError):
        _invalid("inconsistent_identity")


def _map_export_accounts(payload: Mapping[str, object]) -> list[Account]:
    players = payload.get("players")
    if not isinstance(players, list) or len(players) > _MAX_PLAYERS:
        raise DataSourceError(
            "malformed_export",
            "Docker character export contains an invalid player collection.",
        )

    accounts: dict[tuple[str, int], Account] = {}
    character_ids: set[int] = set()
    retired = 0
    try:
        for player in players:
            parsed = _parse_export_player(player)
            if parsed is None:
                retired += 1
                continue
            username, account_id, role, banned, character = parsed
            if character.char_id in character_ids:
                _invalid("duplicate_identity", "characterId")
            key = (username, account_id)
            account = accounts.get(key)
            if account is None:
                account = Account(username, account_id, role, banned)
                accounts[key] = account
            elif account.role != role or account.banned is not banned:
                raise ValueError
            character_ids.add(character.char_id)
            account.characters.append(character)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DataSourceError(
            "malformed_export",
            "Docker character export contains invalid player data.",
        ) from exc

    if retired:
        # Counts only — an export record can carry private character data.
        log.info(
            "Skipped %s of %s retired exported character records",
            retired,
            len(players),
        )

    result = sorted(accounts.values(), key=lambda account: account.username.casefold())
    for account in result:
        account.characters.sort(key=lambda character: character.name.casefold())
    return result


def _map_display_values(payload: Mapping[str, object]) -> dict[int, dict]:
    rows = payload.get("players")
    if not isinstance(rows, list) or len(rows) > _MAX_PLAYERS:
        _invalid("invalid_collection", "players")
    result = {}
    try:
        for row in rows:
            if not isinstance(row, Mapping):
                raise ValueError
            char_id = _checked("characterId", row.get("characterId"), _positive_id)
            if char_id in result:
                _invalid("duplicate_identity", "characterId")
            current = {}
            for key in ("balance", "securityStatus", "skillPoints"):
                if key in row:
                    current[key] = _checked(key, row[key], _finite_float)
            if "shipName" in row:
                current["shipName"] = _checked("shipName", row["shipName"], lambda value: _optional_text(value, ""))
            if "shipTypeID" in row:
                current["shipTypeID"] = _checked("shipTypeID", row["shipTypeID"], _nonnegative_int)
            if "solarSystemName" in row:
                name = _checked("solarSystemName", row["solarSystemName"], _required_text)
                security = _checked("solarSystemSecurity", row["solarSystemSecurity"], _finite_float) if "solarSystemSecurity" in row else None
                current["solarSystemName"] = db._location_label(name, security)
            result[char_id] = current
    except (TypeError, ValueError, OverflowError) as exc:
        _invalid("invalid_field")
    return result


def _map_export_detail(
    payload: Mapping[str, object],
    requested_id: int,
) -> dict | None:
    selected_id = payload.get("selectedCharacterId")
    selected_player = payload.get("selectedPlayer")
    if selected_player is None:
        return None
    try:
        if _positive_id(selected_id) != requested_id:
            raise ValueError
        if not isinstance(selected_player, Mapping):
            raise ValueError
        if _positive_id(selected_player.get("characterId")) != requested_id:
            raise ValueError
        character = selected_player.get("character")
        if not isinstance(character, Mapping):
            raise ValueError
        return dict(character)
    except (TypeError, ValueError, OverflowError) as exc:
        raise DataSourceError(
            "malformed_export",
            "Docker character export contains invalid selected-player data.",
        ) from exc


def _required_text(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError
    text = value.strip()
    if not text or len(text) > _MAX_TEXT_LENGTH or any(ord(char) < 32 for char in text):
        raise ValueError
    return text


def _optional_text(value: object, default: str) -> str:
    if value in (None, ""):
        return default
    return _required_text(value)


def _positive_id(value: object) -> int:
    number = _integer(value)
    if number <= 0:
        raise ValueError
    return number


def _nonnegative_int(value: object) -> int:
    number = _integer(value)
    if number < 0:
        raise ValueError
    return number


def _number_as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError
    if not math.isfinite(float(value)):
        raise ValueError
    return int(value)


def _integer(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError
    text = str(value)
    if not text.isdigit() or len(text) > 19:
        raise ValueError
    return int(text)


def _strict_bool(value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError
    return value


def _finite_float(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError
    number = float(value)
    if not math.isfinite(number):
        raise ValueError
    return number
