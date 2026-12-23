"""Verify an EveJS release bundle and open its original Windows updater."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import tomllib
from zipfile import BadZipFile, ZipFile

from .evejs_compatibility import require_completed_evejs_setup
from .lu_authors import is_lu_installation
from .mod_evejs_compatibility import installed_evejs_version
from .mod_inventory import load_mod_inventory
from .mod_updater_preservation import updater_policy_with_mods
from .runtime.docker_cli import DockerCommandRunner, local_docker_endpoint, pin_docker_runner
from .runtime.docker_setup import DockerSetupDraft, build_compose_target


UPSTREAM_SUPPORT_URL = "https://discord.gg/HVTfKeqX3t"

# A checksum inside a ZIP cannot establish where that ZIP came from. Verify
# the two exact upstream payloads before handing executable content to Windows.
REVIEWED_PAYLOADS = {
    "261125.3": (
        "81d90c5ca06f3298a34d6649ba642a5625264c26ebee7c0c5d7edcaecce57af4",
        "fadb9b1c379ed3f9a76f28441cef4916c72001989e69437e6927b66dc9d3ff52",
    ),
    "261126.2": (
        "caf74b9ce38164ad4aa3ab3733434ff059884c84821352267616c56801ef98e2",
        "04cab8394814a0a96268fb5e8cbe4a55fb184a4cb9029ec45bc7859aaf70b548",
    ),
    "261130.2": (
        "28a94955024ed488ddf862975422614a6d06e0208276575fffeaa3d2b90b4ddb",
        "55b8eefca7f6cddf7e84633ecedd9e50c48844c34d3dc676516e4a38449b533a",
    ),
}
_UPDATER_FILES = frozenset({
    "UpdateEveJS.bat", "Update-EvEJS.ps1", "update-policy.json", "SetupState.ps1",
    "DockerDeployment.ps1", "Full guide - UPDATING.md", "READ ME FIRST.txt",
})
_RESOURCE_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*")
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}")
_MIB = 1024 * 1024


class UpdateHandoffError(RuntimeError):
    """A launcher preflight could not safely open the upstream updater."""


@dataclass(frozen=True)
class PreparedRelease:
    version: str
    server_zip: Path
    updater_directory: Path
    compose: Path


@dataclass(frozen=True)
class UpdateTarget:
    root: Path
    current_version: str
    backend: str
    game_port: int
    docker: DockerSetupDraft | None = None


def _plain(root: Path, relative: str) -> Path:
    path = root
    for part in Path(relative).parts:
        path /= part
        try:
            attributes = getattr(path.lstat(), "st_file_attributes", 0)
        except FileNotFoundError:
            continue
        if path.is_symlink() or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise UpdateHandoffError("The selected installation contains a linked update path.")
    return path


def _read_local(path: Path) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(_MIB + 1)
    if len(data) > _MIB:
        raise UpdateHandoffError("The installed update metadata is too large.")
    return data


def snapshot_target(cfg: dict, docker: DockerSetupDraft | None) -> UpdateTarget:
    if not cfg.get("evejs_root"):
        raise UpdateHandoffError("Select an EveJS installation first.")
    root = Path(cfg["evejs_root"]).resolve(strict=True)
    if is_lu_installation(cfg, root):
        raise UpdateHandoffError("Use the Living Universe tab to update or roll back this world.")
    for marker in ("server/index.js", "StartServer.bat", "config/version.json"):
        if not _plain(root, marker).is_file():
            raise UpdateHandoffError("The selected folder is missing a stock EveJS installation.")
    checkout = root / ".git"
    if checkout.exists() or checkout.is_symlink():
        raise UpdateHandoffError("Update this EveJS Git checkout through Git.")
    version = installed_evejs_version(root)
    if not version or not _VERSION.fullmatch(version):
        raise UpdateHandoffError("The installed EveJS version could not be verified.")
    backend = cfg.get("runtime_backend", "native")
    if backend != "native" and (backend != "docker_compose" or not docker
                                or docker.control_policy != "managed"):
        raise UpdateHandoffError("Select Native or a local Managed Docker installation.")
    port = cfg.get("game_port", 26000)
    if type(port) is not int or not 1 <= port <= 65535:
        raise UpdateHandoffError("The selected Game port is invalid.")
    return UpdateTarget(root, version, backend, port, docker)


def _zip_members(zipped: ZipFile, maximum: int) -> dict:
    members = zipped.infolist()
    files = {item.filename: item for item in members}
    if len(files) != len(members):
        raise UpdateHandoffError("The release ZIP contains duplicate entries. Download the original ZIP again.")
    if any(item.flag_bits & 1 for item in members):
        raise UpdateHandoffError("The release ZIP contains encrypted entries. Select the original EveJS ZIP.")
    if len(members) > maximum:
        raise UpdateHandoffError("This ZIP layout is not supported. Select the original EveJS release ZIP "
                                 "without extracting or repacking it, or check for a launcher update.")
    return files


def _standalone_release(raw: bytes, stage: Path) -> PreparedRelease:
    """261223.2 ships its Windows updater inside the pinned server ZIP."""
    import io
    from .new_playthrough import DECEMBER_RELEASE, DECEMBER_SHA256
    if hashlib.sha256(raw).hexdigest() != DECEMBER_SHA256:
        raise UpdateHandoffError("This standalone ZIP does not match the reviewed EveJS 261223.2 release. "
                                 "Use the original ZIP or check for a launcher update.")
    server = stage / f"EveJS-{DECEMBER_RELEASE}.zip"
    with server.open("xb") as out:
        out.write(raw)
    updater = stage / "EvEJS-Updater"
    updater.mkdir()
    with ZipFile(io.BytesIO(raw)) as package:
        for relative in ("tools/Updater/Update-EvEJS.ps1", "tools/Updater/update-policy.json",
                         "tools/Setup/SetupState.ps1", "tools/Setup/DockerDeployment.ps1"):
            (updater / Path(relative).name).write_bytes(package.read(relative))
        compose = stage / "compose.yaml"
        compose.write_bytes(package.read("compose.yaml"))
    return PreparedRelease(DECEMBER_RELEASE, server, updater, compose)


def prepare_release(archive: Path, stage: Path) -> PreparedRelease:
    """Extract only the known payloads, and only after their published hashes match."""
    try:
        with archive.open("rb") as source:
            if os.fstat(source.fileno()).st_size > 512 * _MIB:
                raise UpdateHandoffError("The selected EveJS release ZIP is too large.")
            with ZipFile(source) as wrapper:
                if "config/version.json" in wrapper.namelist():
                    source.seek(0)
                    return _standalone_release(source.read(40 * _MIB + 1), stage)
                members = _zip_members(wrapper, 4)
                versions = [
                    version for version in REVIEWED_PAYLOADS
                    if f"EveJS-{version}/EveJS-{version}.zip" in members
                ]
                if len(versions) != 1:
                    raise UpdateHandoffError(
                        "This ZIP is outside the launcher’s reviewed EveJS releases. "
                        "Use the official EveJS updater manually for this release."
                    )
                version = versions[0]
                folder = f"EveJS-{version}"
                server_name, updater_name = f"{folder}.zip", "EvEJS-Updater.zip"
                names = (server_name, updater_name)
                required = {f"{folder}/{name}" for name in (*names, "SHA256SUMS.txt")}
                if required != set(members) - {f"{folder}/"}:
                    raise UpdateHandoffError("The EveJS release ZIP layout is unexpected.")
                sums_member = members[f"{folder}/SHA256SUMS.txt"]
                if sums_member.file_size > 4096:
                    raise UpdateHandoffError("The release checksum list is invalid.")
                sums = wrapper.read(sums_member).decode("utf-8-sig").splitlines()
                expected = REVIEWED_PAYLOADS[version]
                entries = [line.split() for line in sums if line.strip()]
                if (len(entries) != 2 or any(len(entry) != 2 for entry in entries)
                        or {name: digest for digest, name in entries} != dict(zip(names, expected))):
                    raise UpdateHandoffError("The release checksum list does not match the reviewed EveJS bundle.")
                server_zip, updater_zip = (stage / name for name in names)
                for destination, digest, maximum in (
                    (server_zip, expected[0], 512 * _MIB), (updater_zip, expected[1], 2 * _MIB),
                ):
                    item = members[f"{folder}/{destination.name}"]
                    if item.file_size > maximum or item.is_dir():
                        raise UpdateHandoffError("A nested EveJS ZIP exceeds its expected size.")
                    checksum = hashlib.sha256()
                    with wrapper.open(item) as nested, destination.open("xb") as output:
                        while chunk := nested.read(_MIB):
                            checksum.update(chunk)
                            output.write(chunk)
                    if checksum.hexdigest() != digest:
                        raise UpdateHandoffError("A nested ZIP differs from the reviewed EveJS release.")
        updater = stage / "EvEJS-Updater"
        with ZipFile(updater_zip) as zipped:
            if set(_zip_members(zipped, len(_UPDATER_FILES))) != {
                f"EvEJS-Updater/{name}" for name in _UPDATER_FILES
            }:
                raise UpdateHandoffError("The reviewed updater ZIP layout is unexpected.")
            updater.mkdir()
            for name in _UPDATER_FILES:
                (updater / name).write_bytes(zipped.read(f"EvEJS-Updater/{name}"))
        updater_zip.unlink()
        compose = stage / "compose.yaml"
        with ZipFile(server_zip) as zipped:
            if json.loads(zipped.read("config/version.json"))["evejsVersion"] != version:
                raise UpdateHandoffError("The archive version and server release differ.")
            compose.write_bytes(zipped.read("compose.yaml"))
    except (BadZipFile, UnicodeError, KeyError) as exc:
        raise UpdateHandoffError("The selected file is not a readable EveJS release ZIP.") from exc
    return PreparedRelease(version, server_zip, updater, compose)


def _native_idle(target: UpdateTarget) -> None:
    game, gateway, market, market_rpc = 26000, 26002, 40110, 40111
    for name in ("config/server.json", "config/server.local.json"):
        path = _plain(target.root, name)
        if path.is_file():
            config = json.loads(_read_local(path))
            game = config.get("network", {}).get("serverPort", game)
            gateway = config.get("gateway", {}).get("microservicesPort", gateway)
    path = _plain(target.root, "externalservices/market-server/config/market-server.local.toml")
    if path.is_file():
        config = tomllib.loads(_read_local(path).decode("utf-8-sig"))
        market = config.get("network", {}).get("port", market)
        market_rpc = config.get("rpc", {}).get("port", market_rpc)
    ports = (target.game_port, game, gateway, market, market_rpc)
    if any(type(port) is not int or not 1 <= port <= 65535 for port in ports):
        raise UpdateHandoffError("The Native Game or Market ports could not be verified.")
    for port in sorted(set(ports)):
        with socket.socket() as probe:
            if os.name == "nt":
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                probe.bind(("127.0.0.1", port))
            except OSError as exc:
                raise UpdateHandoffError(
                    f"Stop Game and Market first. The launcher could not reserve local port {port}."
                ) from exc


@dataclass(frozen=True)
class _DockerScope:
    project: str
    data: str
    logs: str
    networks: tuple[str, ...]


def _docker_scope(raw: str, root: Path) -> _DockerScope:
    document = json.loads(raw)
    services = document["services"]
    definitions = document["volumes"]
    data_keys = set()
    for service in ("init", "server", "market"):
        service_config = services[service]
        mounts = service_config["volumes"]
        environment = service_config.get("environment") or {}
        for key, expected in {
            "EVEJS_DATA_ROOT": "/var/lib/evejs",
            "EVEJS_GAMESTORE_DATA_DIR": "/var/lib/evejs/gameStore/data",
            "EVEJS_GAMESTORE_SQLITE_PATH": "/var/lib/evejs/gameStore/gamestore.sqlite",
        }.items():
            if environment.get(key) not in (None, "", expected):
                raise ValueError("The installation redirects Docker world storage.")
        world = [mount for mount in mounts if mount["target"] == "/var/lib/evejs"]
        if len(world) != 1 or world[0]["type"] != "volume":
            raise ValueError("A shared named data volume is required.")
        data_keys.add(world[0]["source"])
        for mount in mounts:
            destination = mount["target"]
            if not destination.startswith("/var/lib/evejs/"):
                continue
            if service == "server" and destination == "/var/lib/evejs/logs" and mount["type"] == "volume":
                continue
            if (service == "server" and destination == "/var/lib/evejs/certs" and mount["type"] == "bind"
                    and Path(mount["source"]).resolve() == _plain(root, "_local/certs")):
                continue
            raise ValueError("The installation overrides Docker world storage.")
    logs = [mount["source"] for mount in services["server"]["volumes"]
            if mount["target"] == "/var/lib/evejs/logs" and mount["type"] == "volume"]
    if len(data_keys) != 1 or len(logs) != 1:
        raise ValueError("Docker world or logs storage is ambiguous.")
    keys = [data_keys.pop(), logs[0]]
    if any(definitions[key].get("external") or definitions[key].get("driver_opts")
           or definitions[key].get("driver", "local") != "local" for key in keys):
        raise ValueError("Managed local volumes are required.")
    names = [definitions[key]["name"] for key in keys]
    networks = tuple(sorted(item["name"] for item in document["networks"].values()))
    if (len(set(names)) != 2 or not networks
            or not all(_RESOURCE_NAME.fullmatch(name) for name in (document["name"], *names, *networks))):
        raise ValueError("Docker resources are ambiguous.")
    return _DockerScope(document["name"], *names, networks)


def _docker_environment(target: UpdateTarget, release: PreparedRelease) -> dict[str, str]:
    root = target.root
    if target.docker is None:
        raise UpdateHandoffError("Select a local Managed Docker installation.")
    selected = build_compose_target(target.docker)
    compose = _plain(root, "compose.yaml")
    if selected.compose_file != compose or selected.project_directory != root:
        raise UpdateHandoffError("The official updater needs the installation’s standard compose.yaml.")
    runner = DockerCommandRunner()
    endpoint = local_docker_endpoint(runner, root)
    if endpoint is None or not endpoint.startswith("npipe://"):
        raise UpdateHandoffError("The official updater needs the local Docker Desktop engine.")
    runner = pin_docker_runner(runner, endpoint)
    if runner.run(("version", "--format", "{{.Server.Os}}"), cwd=root).stdout.strip() != "linux":
        raise UpdateHandoffError("Switch Docker Desktop to Linux containers first.")
    args = ("config", "--format", "json")
    def scope_from_config(raw: str) -> _DockerScope:
        return _docker_scope(raw, root)

    scope = runner.run_parsed(selected.compose_args(runner.executable, *args), cwd=root, parser=scope_from_config)
    # Pin the project name and the exact stock/override files for all of the
    # upstream script's implicit Compose calls, including its Setup child.
    overrides = tuple(path for name in ("compose.override.yaml", "compose.override.yml")
                      if (path := _plain(root, name)).is_file())
    if len(overrides) > 1:
        raise UpdateHandoffError("Keep only one standard Compose override for the updater.")
    for base in (compose, release.compose):
        files = tuple(arg for path in (base, *overrides) for arg in ("-f", str(path)))
        resolved = runner.run_parsed(
            ("compose", *files, "--project-directory", str(root), "-p", scope.project, *args),
            cwd=root, parser=scope_from_config,
        )
        if resolved != scope:
            raise UpdateHandoffError("The update would change the selected Docker project’s storage or network.")
    _require_stopped_project(runner, root, scope)
    if any(";" in str(path) for path in (compose, *overrides)):
        raise UpdateHandoffError("The Compose file path cannot contain a semicolon.")
    return {
        "DOCKER_HOST": endpoint,
        "COMPOSE_PROJECT_NAME": scope.project,
        "COMPOSE_PATH_SEPARATOR": ";",
        "COMPOSE_FILE": ";".join(str(path) for path in (compose, *overrides)),
    }


def _require_stopped_project(runner, root: Path, scope: _DockerScope) -> None:
    # User-defined Docker results can include secrets. Retain only ownership
    # and state booleans from inspect output.
    ids = runner.run(("ps", "-aq", "--filter", f"label=com.docker.compose.project={scope.project}"),
                     cwd=root).stdout.split()
    if ids:
        def verify_containers(raw: str) -> bool:
            return all(
                Path(item["Config"]["Labels"]["com.docker.compose.project.working_dir"]).resolve() == root
                and item["State"]["Status"] in {"created", "exited", "dead"}
                for item in json.loads(raw)
            )

        if not runner.run_parsed(("inspect", *ids), cwd=root, parser=verify_containers):
            raise UpdateHandoffError("Stop the selected Docker services and helpers. Check the project’s ownership.")
    for volume in (scope.data, scope.logs):
        attached = runner.run(("ps", "-aq", "--filter", f"volume={volume}"), cwd=root).stdout.split()
        if set(attached) - set(ids):
            raise UpdateHandoffError("Another Docker project is using the selected storage.")
        if volume == scope.logs and not attached:
            existing = runner.run(("volume", "ls", "--format", "{{.Name}}"), cwd=root).stdout.splitlines()
            if volume not in existing:
                continue
        if not runner.run_parsed(
            ("volume", "inspect", volume), cwd=root,
            parser=lambda raw: all(
                item["Driver"] == "local" and not item["Options"]
                and (item["Labels"] or {}).get("com.docker.compose.project") == scope.project
                for item in json.loads(raw)
            ),
        ):
            raise UpdateHandoffError("The selected Docker storage belongs to another project.")
    for network in scope.networks:
        existing_ids = runner.run(("network", "ls", "--filter", f"name=^{network}$",
                                   "--format", "{{.ID}}"), cwd=root).stdout.split()
        if existing_ids and not runner.run_parsed(
            ("network", "inspect", *existing_ids), cwd=root,
            parser=lambda raw: all(
                (item["Labels"] or {}).get("com.docker.compose.project") == scope.project
                for item in json.loads(raw)
            ),
        ):
            raise UpdateHandoffError("The selected Docker network belongs to another project.")


def open_windows_updater(target: UpdateTarget, release: PreparedRelease) -> int:
    """Open the official window and wait for it to close. No update flags are passed."""
    if os.name != "nt":
        raise UpdateHandoffError("Use the launcher’s Linux update option.")
    if installed_evejs_version(target.root) != target.current_version:
        raise UpdateHandoffError("The selected EveJS version changed. Select the ZIP again.")
    if tuple(map(int, release.version.split("."))) < tuple(map(int, target.current_version.split("."))):
        raise UpdateHandoffError("Choose this installation’s EveJS version or a newer release.")
    require_completed_evejs_setup(target.root)
    state_file = _plain(target.root, "_local/setup-state.json")
    expected_mode = "docker" if target.docker else "native"
    if state_file.is_file():
        state = json.loads(_read_local(state_file))
        if not isinstance(state, dict) or state.get("mode") != expected_mode:
            raise UpdateHandoffError("The selected backend differs from EveJS Setup’s recorded backend.")
    env = os.environ.copy()
    if target.docker:
        env.pop("DOCKER_CONTEXT", None)
        env.update(_docker_environment(target, release))
    else:
        _native_idle(target)
    inventory = load_mod_inventory(str(target.root))
    if (inventory.registry_error or inventory.relocation_preview is not None
            or inventory.recovery_pending or inventory.update_recovery_pending
            or any(not mod.valid for mod in inventory.mods)):
        raise UpdateHandoffError("Resolve the selected installation’s mod inventory or recovery warnings first.")
    from .mod_preload_review import preload_update_warning
    warning = preload_update_warning(inventory.mods, release.version)
    if warning:
        raise UpdateHandoffError(warning)
    policy = release.updater_directory / "update-policy.json"
    original = policy.read_bytes()
    policy.write_bytes(updater_policy_with_mods(
        original, target.root, inventory.mods, keep_native_market_config=expected_mode == "native",
    ))
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return subprocess.run(
        [str(shell), "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File",
         str(release.updater_directory / "Update-EvEJS.ps1"),
         "-InstallPath", str(target.root), "-ZipPath", str(release.server_zip)],
        cwd=release.updater_directory, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
        check=False,
    ).returncode


def apply_linux_update(target: UpdateTarget, archive: Path, release_version: str) -> int:
    """Apply only the release already approved in the launcher dialog."""
    from .linux_maintenance import LinuxMaintenanceAction, LinuxMaintenanceRequest, run_maintenance
    if target.backend != "native":
        raise UpdateHandoffError("Select a Native Classic server for this update.")
    if installed_evejs_version(target.root) != target.current_version:
        raise UpdateHandoffError("The selected EveJS version changed. Select the ZIP again.")
    require_completed_evejs_setup(target.root)
    _native_idle(target)
    run_maintenance(LinuxMaintenanceRequest(LinuxMaintenanceAction.UPDATE, target.root,
                                           release_zip=archive, expected_release=release_version,
                                           expected_installed=target.current_version))
    return 0
