"""Provision a clean stock program tree. Only open_setup can invoke external tools."""
from __future__ import annotations

import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import uuid
from zipfile import ZipFile

from .playthrough_catalog import CLASSIC_261223, FILES, PREVIOUS
from .host import IS_WINDOWS, IS_LINUX, external_process_environment

VERSION = "261130.2"
OLDER = "261126.2"
INNER = "28a94955024ed488ddf862975422614a6d06e0208276575fffeaa3d2b90b4ddb"
OUTER = "ec284dbf1497fb03bce432364de33d67d94c3252ae6e1ff177db6b8ac89399fa"
DECEMBER_RELEASE = "261223.2"
DECEMBER_SHA256 = "33c9794dd58407f16d9972de68eba634adb48c489ec5ecba51f2fe86b0b9d417"
RELEASES = {
    DECEMBER_RELEASE: (CLASSIC_261223, DECEMBER_SHA256, None),
    VERSION: (FILES, INNER, OUTER),
    OLDER: (PREVIOUS, "caf74b9ce38164ad4aa3ab3733434ff059884c84821352267616c56801ef98e2",
            "5ad34e798d4ddd1e375bfb57f33ae3dd41996de44502d3d625aa817faab19511"),
}
PROJECT = re.compile(r"evejs-[a-f0-9]{32}")
ENTRY = "tools/Setup/Setup-EvEJS.ps1"
_MKDIR = b"mkdir -p /var/lib/evejs/logs/node-reports"
_FRESH = _MKDIR + b" /var/lib/evejs/market"


class ArchiveRequired(ValueError):
    """The selected installation is missing at least one pristine program file."""


def _plain(path, *, folder=False):
    item = path.lstat()
    valid = stat.S_ISDIR(item.st_mode) if folder else stat.S_ISREG(item.st_mode) and item.st_nlink == 1
    if not valid or getattr(item, "st_file_attributes", 0) & 0x400:
        raise ValueError(f"Linked, shared or unexpected entry: {path.name}")
    return item


def _directory(path):
    if (not path.is_absolute() or ".." in path.parts or path.anchor.startswith(("\\\\", "//"))
            or any(ord(char) < 32 for char in str(path))):
        raise ValueError("Choose an absolute local path without traversal.")
    for ancestor in (*reversed(path.parents), path):
        _plain(ancestor, folder=True)
    if path.resolve(strict=True) != path:
        raise ValueError("Redirected directories cannot be used.")
    return path


class _SizeError(ValueError):
    pass


def _read(path, limit):
    before = _plain(path)
    if before.st_size > limit:
        raise _SizeError(f"Unexpected file size: {path.name}")
    with path.open("rb") as stream:
        if not os.path.samestat(before, os.fstat(stream.fileno())):
            raise ValueError("The chosen file changed during the operation.")
        body = stream.read(limit + 1)
    if len(body) != before.st_size:
        raise ValueError("The chosen file changed during the operation.")
    return body


def _member(root, key, limit):
    current = root
    for part in key.split("/")[:-1]:
        current /= part
        _plain(current, folder=True)
    return _read(root / key, limit)


def _matches(body, key, catalog=FILES):
    size, digest = catalog[key]
    return len(body) == size and hashlib.sha256(body).hexdigest() == digest


def _stock(root, key, version=VERSION, project=""):
    catalog = RELEASES[version][0]
    try:
        body = _member(root, key, catalog[key][0] + (2048 if key in ("compose.yaml","Dockerfile") else 0))
        if key == "Dockerfile" and PROJECT.fullmatch(project):
            body = body.replace(_FRESH, _MKDIR)
        if key == "compose.yaml" and PROJECT.fullmatch(project):
            original = _original_compose(body, project, catalog)
            if original is not None:
                return original
        if _matches(body, key, catalog):
            return body
    except (FileNotFoundError, NotADirectoryError, _SizeError):
        pass
    raise ArchiveRequired(f"Some installed files differ from stock. Choose the original EveJS {version} ZIP.")


def source_version(settings):
    from .edition_saves import require_stock
    require_stock(settings)
    root = _directory(Path(settings["evejs_root"]))
    data = _member(root, "config/version.json", 65536)
    for version, (catalog, _, _) in RELEASES.items():
        if _matches(data, "config/version.json", catalog):
            return version
    raise ValueError("Choose an installed stock EveJS 261223.2, 261130.2 or 261126.2 server.")


def _source(settings):
    root = _directory(Path(settings["evejs_root"]))
    version = source_version(settings)
    backend = settings.get("runtime_backend")
    if backend != "native" and not (backend == "docker_compose" and settings.get("docker_control_policy") == "managed"):
        raise ValueError("Select Native or a Managed Docker installation.")
    # A fallback ZIP is never allowed to upgrade or change the registered donor version.
    for key in ("config/version.json", "package.json", "server/package.json", "server/index.js"):
        try:
            _stock(root, key, version)
        except ArchiveRequired:
            raise ValueError(f"Choose an installed stock EveJS {version} server.") from None
    if os.path.lexists(root / "_local"):
        _plain(root / "_local", folder=True)
        if os.path.lexists(root / "_local/setup-state.json"):
            state = json.loads(_member(root, "_local/setup-state.json", 1048576))
            mode = "native" if backend == "native" else "docker"
            if (not isinstance(state, dict) or state.get("schema") != 1
                    or state.get("pendingVersion") != "" or state.get("mode") != mode):
                raise ValueError("Finish the selected installation's setup first.")
    return root


def release_version(path):
    """Identify a stock Classic setup source, never a playthrough or LU update."""
    if path.is_dir():
        _directory(path)
        metadata = _member(path, "config/version.json", 65536)
        for version, (catalog, _, _) in RELEASES.items():
            if _matches(metadata, "config/version.json", catalog):
                return version
    else:
        _directory(path.parent)
        digest = hashlib.sha256(_read(path, 40 * 1024**2)).hexdigest()
        for version, (_, inner, outer) in RELEASES.items():
            if digest in (inner, outer):
                return version
    raise ValueError("Select an original, reviewed EveJS Classic ZIP or extracted release folder.")


def _archive(value, version=VERSION):
    _, inner_pin, outer_pin = RELEASES[version]
    path = Path(value)
    _directory(path.parent)
    raw = _read(path, 40 * 1024**2)
    if hashlib.sha256(raw).hexdigest() == outer_pin:
        with ZipFile(io.BytesIO(raw)) as outer:
            raw = outer.read(f"EveJS-{version}/EveJS-{version}.zip")
    if hashlib.sha256(raw).hexdigest() != inner_pin:
        raise ValueError(f"That file does not match the reviewed EveJS {version} ZIP.")
    return ZipFile(io.BytesIO(raw))


def _linux_compose_edits(port, newline="\r\n"):
    """The Classic gateway and Proton CDN are two distinct TLS listeners."""
    if port not in (443, 8443):
        raise ValueError("Invalid local CDN port.")
    yield b'EVEJS_PROXY_LOOPBACK_CDN_LISTEN_PORT: "26003"', b'EVEJS_PROXY_LOOPBACK_CDN_LISTEN_PORT: "8443"'
    yield b'"127.0.0.1:443:26003"', (
        f'"127.0.0.1:26003:26003"{newline}      - "127.0.0.1:{port}:8443"'.encode())
    # Only the new project's own folders may be labelled. Never relabel
    # a source client, a resource cache or an existing installation.
    for source, target in (
        ("_local/client-records", "/opt/evejs-client-records:ro"),
        ("config", "/app/config"),
        ("server/src/_secondary/image/generated/Alliance", "/app/server/src/_secondary/image/generated/Alliance"),
        ("_local/certs", "/var/lib/evejs/certs"),
        ("server/certs", "/app/server/certs:ro"),
        ("server/src/_secondary/express/certs", "/app/server/src/_secondary/express/certs:ro"),
    ):
        old = f"./{source}:{target}".encode()
        yield old, old + (b",z" if target.endswith(":ro") else b":Z")


def _original_compose(body, project, catalog):
    """Verify every generated byte against the stock release, including older layouts."""
    for port in (None, 8443, 443):
        source = body.replace(project.encode(), b"evejs")
        if port is not None:
            for old, new in _linux_compose_edits(port, "\r\n" if b"\r\n" in body else "\n"):
                source = source.replace(new, old)
        if _matches(source, "compose.yaml", catalog) and body == _compose(source, project, cdn_port=port):
            return source
    return None


def _compose(body, project, *, cdn_port=None):
    if not PROJECT.fullmatch(project):
        raise ValueError("Invalid new project identity.")
    newline = "\r\n" if b"\r\n" in body else "\n"
    for old, new, count in (
        ("name: evejs" + newline, f"name: {project}" + newline, 1),
        ("image: evejs-local", f"image: {project}-local", 6),
        ("name: evejs-net", f"name: {project}-net", 1),
        ("name: evejs-data", f"name: {project}-data", 1),
        ("name: evejs-logs", f"name: {project}-logs", 1),
    ):
        if body.count(old.encode()) != count:
            raise ValueError("Unexpected stock Compose layout.")
        body = body.replace(old.encode(), new.encode())
    if cdn_port is not None:
        for old, new in _linux_compose_edits(cdn_port, newline):
            if body.count(old) != 1:
                raise ValueError("Unexpected Classic Linux Compose layout.")
            body = body.replace(old, new)
    return body


def _validate_target(settings, destination, name):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or any(ord(c) < 32 for c in name):
        raise ValueError("Choose a playthrough name of 1–80 characters.")
    if (not destination.name or destination.name in {".", ".."} or destination.is_reserved()
            or destination.name.endswith((" ", ".")) or destination.anchor.startswith(("//", "\\\\"))
            or any(c in str(destination)[len(destination.anchor):] for c in '<>:"|*?!%&;^')
            or any(ord(c) < 32 for c in str(destination))):
        raise ValueError("Choose a simple new folder name. Spaces are supported.")
    _directory(destination.parent)
    if os.path.lexists(destination):
        raise ValueError("Choose a new folder that does not exist yet.")
    profiles = settings.get("installation_profiles", [])
    if len(profiles) >= 64:
        raise ValueError("At most 64 playthroughs are supported.")
    if profiles:
        active = [p for p in profiles if p["id"] == settings.get("active_installation_profile")]
        keys = ["evejs_root", "runtime_backend"]
        if settings["runtime_backend"] == "docker_compose":
            keys.append("docker_control_policy")
        if len(active) != 1 or any(active[0]["settings"].get(k) != settings.get(k) for k in keys):
            raise ValueError("The selected playthrough changed. Select it again.")
    if any(p["name"].casefold() == name.strip().casefold() for p in profiles):
        raise ValueError("This playthrough name is already in use.")
    for config in (settings, *(p["settings"] for p in profiles)):
        for field in ("evejs_root", "client_path", "linux_setup_root", "shared_settings_folder"):
            if config.get(field):
                other = Path(config[field]).resolve(strict=False)
                if destination.is_relative_to(other) or other.is_relative_to(destination):
                    raise ValueError("Choose a folder separate from every installation, client and settings folder.")
    for folder in destination.parents:
        if os.path.lexists(folder / "server/index.js") or os.path.lexists(folder / "config/version.json"):
            raise ValueError("Do not nest a playthrough inside another installation.")


def _publish(stage, destination):
    if IS_WINDOWS:
        stage.rename(destination)  # Windows refuses an existing destination.
    else:
        rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
        if not rename or rename(-100, os.fsencode(stage), -100, os.fsencode(destination), 1):
            raise OSError("Unable to publish without overwriting. Choose a new folder on a local Linux filesystem.")


def _cleanup(stage, created):
    # No recursive tree removal. Only entries created by this invocation, in reverse order.
    for path, identity, folder in reversed(created):
        if path != stage and not path.is_relative_to(stage):
            raise OSError("Staging boundary changed.")
        _directory(path.parent)
        if not os.path.samestat(identity, _plain(path, folder=folder)):
            raise OSError("Staging ownership changed.")
        path.rmdir() if folder else path.unlink()


def provision(settings: dict, destination: Path, name: str) -> dict:
    """Worker operation. Never run setup or save preferences during this step."""
    destination = Path(destination)
    root = _source(settings)
    version = source_version(settings)
    catalog = RELEASES[version][0]
    _validate_target(settings, destination, name)
    if shutil.disk_usage(destination.parent).free < sum(v[0] for v in catalog.values()) + 64 * 1024**2:
        raise OSError("Insufficient space for a new server. Setup needs additional space.")
    docker = settings["runtime_backend"] == "docker_compose"
    project = "evejs-" + uuid.uuid4().hex
    result = dict(evejs_root=str(destination), client_path="", runtime_backend=settings["runtime_backend"],
                  docker_control_policy="managed" if docker else "connect_only",
                  docker_compose_file=str(destination / "compose.yaml") if docker else "",
                  docker_project_name=project if docker else "", server_mode="vanilla",
                  server_start_preference="ask", auto_start_server=False, auto_start_market=False,
                  auto_login_enabled=settings.get("auto_login_enabled", True) is True, client_settings_mode="separate")
    if IS_LINUX:
        result["linux_setup_root"] = ""
    package = _archive(settings["playthrough_archive"], version) if settings.get("playthrough_archive") else None
    stage = None
    created = []
    try:
        stage = Path(tempfile.mkdtemp(dir=destination.parent, prefix=".new-"))
        created.append((stage, _plain(stage, folder=True), True))
        directories = {stage: created[0][1]}
        for key in catalog:
            body = package.read(key) if package else _stock(root, key, version, settings.get("docker_project_name", ""))
            if package and not _matches(body, key, catalog):
                raise ValueError("Unexpected release content.")
            if key == "compose.yaml" and docker:
                body = _compose(body, project, cdn_port=8443 if IS_LINUX else None)
            if key == "Dockerfile" and docker:
                # Let Docker populate an empty subdirectory owned by node, so later
                # Market restoration needs only a volume-subpath mount.
                if body.count(_MKDIR) != 1:
                    raise ValueError("Unexpected Docker image layout.")
                body = body.replace(_MKDIR, _FRESH)
            path = stage / key
            parent = stage
            for part in key.split("/")[:-1]:
                parent /= part
                if parent not in directories:
                    parent.mkdir()
                    directories[parent] = _plain(parent, folder=True)
                    created.append((parent, directories[parent], True))
                elif not os.path.samestat(directories[parent], _plain(parent, folder=True)):
                    raise ValueError("Staging directory changed.")
            with path.open("xb") as stream:
                created.append((path, os.fstat(stream.fileno()), False))
                stream.write(body)
            if IS_LINUX and key.endswith(".sh"):
                path.chmod(0o755)
        if _source(settings) != root or source_version(settings) != version:
            raise ValueError("Source changed during preparation.")
        _validate_target(settings, destination, name)
        if not os.path.samestat(directories[stage], _plain(stage, folder=True)):
            raise ValueError("Staging folder changed.")
        _verify(stage, project if docker else "", version)
        _publish(stage, destination)
        stage = None
        return result
    finally:
        if package:
            package.close()
        if stage is not None:
            _cleanup(stage, created)


def _verify(root, project, version=VERSION):
    """No local overrides, extra files, custom scripts, altered stock code or existing data."""
    _directory(root)
    catalog = RELEASES[version][0]
    expected_dirs = {part for key in catalog for part in Path(key).parents}
    seen = set()
    remaining = [root]
    while remaining:
        folder = remaining.pop()
        _plain(folder, folder=True)
        for path in folder.iterdir():
            relative = path.relative_to(root)
            if relative in expected_dirs:
                _plain(path, folder=True)
                remaining.append(path)
                continue
            key = relative.as_posix()
            if key not in catalog or key in seen:
                raise ValueError("The new folder is no longer pristine. Inspect it before using Setup manually.")
            body = _read(path, catalog[key][0] + 2048)
            if project and key == "compose.yaml":
                if not PROJECT.fullmatch(project):
                    raise ValueError("Invalid Compose project.")
                if _original_compose(body, project, catalog) is None:
                    raise ValueError("The new Compose project was changed.")
            elif project and key == "Dockerfile":
                if body.count(_FRESH) != 1 or not _matches(body.replace(_FRESH,_MKDIR),key,catalog):
                    raise ValueError("The new image recipe was changed.")
            elif not _matches(body, key, catalog):
                raise ValueError("The new installation was changed.")
            seen.add(key)
    if seen != catalog.keys():
        raise ValueError("The new installation is incomplete.")


def setup_instructions(settings: dict) -> str:
    docker = settings["runtime_backend"] == "docker_compose"
    if IS_WINDOWS:
        mode = "docker" if docker else "native"
        return (
            "Stop other EveJS services first. Run backend Setup to build new game data, a v1 Market (Jita + New Caldari) and certificates. "
            "Setup may download dependencies and take several minutes. "
            "It uses your existing client only for static records. "
            f"Then run SetupEveJS.bat -Mode {mode} in the new folder with a separate copied client. "
            "Select that client in Settings before playing."
        )
    return ("Stop other EveJS services. Run Classic setup here in the launcher to prepare the new "
            "world with the matching Classic client, shared ResFiles and separate server data. "
            + ("Check the new Managed Docker project in Settings afterwards." if docker else
               "The new world has its own Game and Market files."))


def _docker_setup_environment(root, project):
    from .runtime.docker_cli import DockerCommandRunner, local_docker_endpoint, pin_docker_runner
    runner = DockerCommandRunner()
    endpoint = local_docker_endpoint(runner, root)
    if not endpoint or not re.fullmatch(r"npipe:////\./pipe/[a-zA-Z0-9._-]+", endpoint):
        raise ValueError("Use the local Docker Desktop Linux engine for this setup.")
    runner = pin_docker_runner(runner, endpoint)

    def lines(*args):
        reply = runner.run(tuple(args), cwd=root)
        if reply.truncated:
            raise ValueError("Docker inventory could not be verified.")
        return reply.stdout.splitlines()

    if lines("version", "--format", "{{.Server.Os}}") != ["linux"]:
        raise ValueError("Switch Docker Desktop to Linux containers first.")
    if (lines("ps", "-aq", "--filter", f"label=com.docker.compose.project={project}")
            or {project + "-data", project + "-logs"}.intersection(lines("volume", "ls", "--format", "{{.Name}}"))
            or project + "-net" in lines("network", "ls", "--format", "{{.Name}}")
            or project + "-local" in lines("image", "ls", "--format", "{{.Repository}}")):
        raise ValueError("Existing Docker resources match the new project. Setup stopped.")
    return dict(DOCKER_HOST=endpoint, COMPOSE_PROJECT_NAME=project, COMPOSE_FILE=str(root / "compose.yaml"))


def open_setup(settings: dict, source_settings: dict | None = None, *, skip_market=False) -> None:
    """Explicit, one-time user consent only. Open the reviewed backend installer, never a client installer."""
    if type(skip_market) is not bool:
        raise ValueError("Choose whether Setup should build a new Market.")
    root = _source(settings)
    if not source_settings or source_settings.get("runtime_backend") != settings["runtime_backend"]:
        raise ValueError("The original installation is required for read-only client record extraction.")
    source = _source(source_settings)
    version = source_version(source_settings)
    if source_version(settings) != version:
        raise ValueError("The chosen EveJS versions no longer match.")
    if source.is_relative_to(root) or root.is_relative_to(source):
        raise ValueError("Choose distinct installations.")
    docker = settings["runtime_backend"] == "docker_compose"
    if IS_LINUX:
        from .linux_maintenance import LinuxSetupMode, LinuxSetupRequest, run_installer
        project = settings.get("docker_project_name", "") if docker else ""
        if docker and (not PROJECT.fullmatch(project) or source_settings.get("docker_project_name") == project):
            raise ValueError("The new Docker target is invalid.")
        _verify(root, project, version)
        client_root = source_settings.get("linux_setup_root") or source
        run_installer(LinuxSetupRequest(LinuxSetupMode.PREPARE, root, client_root=Path(client_root),
                                        skip_market=skip_market, version=version, docker=docker, project=project))
        return
    project = settings.get("docker_project_name", "")
    if docker and (not PROJECT.fullmatch(project) or settings.get("docker_compose_file") != str(root / "compose.yaml")
                   or source_settings.get("docker_project_name") == project):
        raise ValueError("The new Docker target is invalid.")
    client = source_settings.get("client_path", "")
    if not client or not Path(client).is_absolute() or any(c in str(client) for c in '%!&^"<>|'):
        raise ValueError("A matching copied client is needed to extract static records.")
    client = _directory(Path(client))
    _plain(client / "bin64", folder=True)
    _plain(client / "bin64/exefile.exe")
    ini = _read(client / "start.ini", 65536).decode("utf-8-sig", "replace")
    if re.findall(r"(?im)^\s*build\s*=\s*(.*?)\s*$", ini) != ["3724492"]:
        raise ValueError("Select a prepared build 3724492 client first.")
    environment = {k: v for k, v in external_process_environment().items()
                   if not k.upper().startswith(("EVEJS_", "COMPOSE_", "DOCKER_", "NODE_", "NPM_CONFIG_", "PYTHON"))}
    environment["EVEJS_DATABASE_CLIENT_ROOT"] = str(client)
    if docker:
        environment.update(_docker_setup_environment(root, project))
    _verify(root, project if docker else "", version)
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    args = [str(powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(root / ENTRY),
            "-Mode", "docker" if docker else "native", "-SkipClient"]
    if not skip_market:
        # Without a named seed Native setup defaults to skipping the Market.
        args.extend(("-MarketSeed", "v1"))
    if docker:
        args.extend(("-Skip", "market,up" if skip_market else "up"))
    elif skip_market:
        args.append("-SkipMarket")
    subprocess.Popen(args, cwd=str(root), env=environment, creationflags=subprocess.CREATE_NEW_CONSOLE)


def validate_ready(settings: dict) -> None:
    """Native setup evidence only. Managed projects require live launcher preflight instead."""
    root = _source(settings)
    if settings["runtime_backend"] == "docker_compose":
        raise ValueError("Run the Managed Docker preflight in Settings.")
    from .discovery import validate_evejs_root
    ok, problem = validate_evejs_root(str(root))
    if not ok:
        raise ValueError(problem)
    for entry in ("_local/gameStore/gamestore.sqlite", "_local/gameStore/manifest.json",
                  "_local/certs/xmpp-ca-cert.pem"):
        path = root / entry
        _directory(path.parent)
        if not _plain(path).st_size:
            raise ValueError("Complete the installation in EveJS Setup.")
