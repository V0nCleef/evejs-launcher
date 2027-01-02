"""Link an existing local LU Compose pair. No setup, lifecycle or volume creation."""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from .host import IS_LINUX
from .living_universe import inspect_path
from .lu_authors import ExistingLU, native_selection, verify_existing_lu_contents
from .lu_docker import COMPOSE_NAME, DATA_ROOT
from .lu_setup_hold import LinkLine
from .lu_stopped_volume import _host_path, pinned
from .runtime.docker_cli import DockerCommandRunner
from .runtime.docker_compose import (
    ComposeInspector, ComposeTarget, ComposeValidationError, game_store_identity, resolve_mount,
)

_ROLES = ("server", "market")
_DBS = ("gameStore/gamestore.sqlite", "market/market.sqlite")
_STORE_FILES = tuple(db + suffix for db in _DBS for suffix in ("", "-wal", "-shm", "-journal"))
_LABEL = "com.docker.compose."
# Do not request the image environment or command line (which may contain secrets).
_INSPECT = ('{"Id":{{json .Id}},"Config":{"Labels":{{json .Config.Labels}}},'
            '"Mounts":{{json .Mounts}}}')
# Open existing files with O_RDONLY, without invoking SQLite, checkpointing or creating sidecars.
_HEADER = """const fs=require('fs');
for (const path of process.argv.slice(1)) {
  const fd=fs.openSync(path,fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW|fs.constants.O_NONBLOCK);
  const b=Buffer.alloc(16);
  if (!fs.fstatSync(fd).isFile() || fs.readSync(fd,b,0,16,0)!==16 ||
      b.toString('hex')!=='53514c69746520666f726d6174203300') process.exit(1);
  fs.closeSync(fd);
}
process.stdout.write('ok');"""


def _require(ok, key="dockerMismatch"):
    if not ok:
        raise ValueError(LinkLine(key))


def _digest(*parts):
    return sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def _roots(target):
    return (DATA_ROOT,) if target.compose_file.name == COMPOSE_NAME else (DATA_ROOT, "/app/_local")


def _storage(target, config):
    """Match the effective Game mount to a declared physical volume, never a project-name guess."""
    _require(config.project_name == target.project_name and "init" in config.services)
    names = [name for kind, name in config.resource_keys if kind == "volume"
             and game_store_identity("volume", name, "gameStore") == config.game_store_identity]
    _require(len(names) == 1 and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", names[0]))
    alias = "world" if target.compose_file.name == COMPOSE_NAME else "evejs-data"
    for role in (*_ROLES, "init"):
        for base in _roots(target):
            for db in _STORE_FILES:
                mount = resolve_mount(config.services[role].mounts, base + "/" + db)
                _require(mount and (mount.type, mount.target, mount.source) == ("volume", base, alias))
    return names[0]


def _container(row, target, role, cid, volume):
    labels = row["Config"]["Labels"]
    _require(row["Id"].startswith(cid) and re.fullmatch("[a-f0-9]{64}", row["Id"])
             and labels[_LABEL+"project"] == target.project_name and labels[_LABEL+"service"] == role
             and _host_path(labels[_LABEL+"project.working_dir"], target.project_directory)
             and _host_path(labels[_LABEL+"project.config_files"], target.compose_file))
    for base in _roots(target):
        mounts = [m for m in row["Mounts"] if m["Destination"] == base]
        _require(len(mounts) == 1 and mounts[0]["Type"] == "volume" and mounts[0]["Name"] == volume)
        for m in row["Mounts"]:
            path = m["Destination"].rstrip("/")
            if path.startswith(base + "/"):
                _require(not any((base+"/"+db+"/").startswith(path+"/") for db in _STORE_FILES))
    return row["Id"]


def _proof(runner, target, records, volume, *, linking):
    root = target.project_directory
    owner = runner.run_parsed(("volume", "inspect", volume), cwd=root,
        parser=lambda raw: _volume(json.loads(raw), target, volume))
    engine = runner.run(("info", "--format", "{{.ID}}"), cwd=root).stdout.strip()
    _require(engine)
    pin = volume + ":" + _digest(engine, owner, str(root), target.compose_file.name, target.project_name)
    if not linking:
        _require(pin == target.lu_link)
        if all(not records[r].exists for r in _ROLES):
            return pin  # Compose down, with the original volume still present.
    members = [records[r] for r in _ROLES]
    _require(all(m.exists and m.raw_state in ("running", "exited") for m in members), "dockerMissing")
    _require(not any(k not in _ROLES and v.exists and v.raw_state != "exited"
                     for k, v in records.items()), "dockerBusy")
    ids = [m.short_id for m in members]
    _require(all(re.fullmatch("[a-f0-9]{12,64}", cid or "") for cid in ids))
    def inspect(raw):
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        _require(len(rows) == 2)
        return tuple(_container(row, target, role, cid, volume)
                     for row, role, cid in zip(rows, _ROLES, ids))
    server, market = runner.run_parsed(("container", "inspect", "--format", _INSPECT, *ids),
                                       cwd=root, parser=inspect)
    _require(server != market)
    if linking:
        _require(all(m.raw_state == "exited" for m in members)
                 or all(m.raw_state == "running" and m.health == "healthy" for m in members), "dockerBusy")
    if all(m.raw_state == "running" for m in members):
        _require(all(m.health for m in members))
    if all(m.raw_state == "running" and m.health == "healthy" for m in members):
        args = ("exec", "-e", "NODE_OPTIONS=", server, "node", "-e", _HEADER,
                *(DATA_ROOT + "/" + db for db in _DBS))
        _require(runner.run(args, cwd=root).stdout.strip() == "ok")
    return pin


def _volume(rows, target, volume):
    row, = rows
    labels = row["Labels"]
    alias = "world" if target.compose_file.name == COMPOSE_NAME else "evejs-data"
    _require(row["Name"] == volume and row["Driver"] == "local" and not row.get("Options")
             and labels[_LABEL+"project"] == target.project_name and labels[_LABEL+"volume"] == alias
             and row["CreatedAt"])
    return row["CreatedAt"]


def check_runtime(inspector, runner, target, records):
    """Recheck the linked store when containers appear, change or become healthy."""
    key = target, tuple(sorted((k, v.short_id, v.raw_state, v.health) for k, v in records.items()))
    if getattr(inspector, "_lu_verified", None) == key:
        return
    inspector._lu_verified = None
    try:
        _require(not target.override_files and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*:[0-9a-f]{64}", target.lu_link))
        runner = pinned(runner, target)
        _proof(runner, target, records, target.lu_link.split(":")[0], linking=False)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
        raise ComposeValidationError("Cannot verify the original LU Docker volume and service pair.") from error
    inspector._lu_verified = key


def _file(path, *, allow_empty=False):
    stat = path.stat()
    _require(stat.st_ino and (allow_empty or stat.st_size))
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def _stamp(root, client, setup):
    from .lu_client_guard import check_world
    from .lu_world_update import read_world_version, recovery_pending
    from .lu_compatibility import supported
    from .public_context import needs_public_install
    from .evejs_compatibility import require_completed_evejs_setup
    folder = Path(root)
    source = native_selection(root)
    require_completed_evejs_setup(folder)
    _require(not recovery_pending(folder))
    version = read_world_version(folder)
    _require(source[-1] and not needs_public_install(root) and version.lu
             and supported(version.evejs, version.world_data_level))
    compose = COMPOSE_NAME if os.path.lexists(folder / COMPOSE_NAME) else "compose.yaml"
    cfg = inspect_path(folder, compose)
    files = [_file(cfg), _file(inspect_path(folder, "config/version.json"))]
    if os.path.lexists(folder / ".env"):
        files.append(_file(inspect_path(folder, ".env"), allow_empty=True))
    cache = None
    cdn = 443
    if IS_LINUX:
        from .linux_installation import LinuxInstallation
        installation = LinuxInstallation.load(setup)
        _require(installation.client == Path(client).resolve(strict=True), "dockerLinux")
        files.append(_file(inspect_path(Path(setup), ".evejs-linux.conf")))
        cache, cdn = installation.cache, installation.cdn_port
    check_world(folder, client, cache=cache)
    files.extend(_file(inspect_path(Path(client), f)) for f in ("start.ini", "bin64/exefile.exe"))
    return cfg, source, version, tuple(files), cdn


@dataclass(frozen=True)
class DockerReview:
    selection: ExistingLU
    setup: str
    stamp: tuple
    project: str
    pin: str
    game: int
    proxy: int

    def recheck(self, root, client):
        _require(self.selection == ExistingLU(root, client) and self.stamp == _stamp(root, client, self.setup),
                 "changed")

    def settings(self, registry):
        for entry in registry["installation_profiles"]:
            other = entry["settings"]
            if other["runtime_backend"] == "docker_compose":
                _require(other["docker_project_name"] != self.project
                         and Path(other["docker_compose_file"]) != self.stamp[0]
                         and other.get("lu_docker_link", "").partition(":")[0] != self.pin.partition(":")[0],
                         "dockerConflict")
        return dict(runtime_backend="docker_compose", docker_compose_file=str(self.stamp[0]),
                    docker_project_name=self.project, docker_control_policy="connect_only",
                    docker_keep_running_on_exit=True, lu_docker_link=self.pin,
                    game_port=self.game, proxy_url=f"http://127.0.0.1:{self.proxy}",
                    **({"linux_setup_root": self.setup} if IS_LINUX else {}))


def review(root, client):
    from .discovery import resolve_client_tq_path
    folder = Path(root)
    setup = ""
    if IS_LINUX:
        from .linux_installation import LinuxInstallation
        selected = Path(client) if client else folder
        donor = next((p for p in (selected, selected.parent, folder)
                      if p.is_absolute() and (p / ".evejs-linux.conf").is_file()), None)
        _require(donor, "dockerLinux")
        installation = LinuxInstallation.load(donor)
        setup = str(installation.root)
        tq = installation.client if donor == selected else resolve_client_tq_path(client)
    else:
        tq = resolve_client_tq_path(client)
    _require(tq, "clientNeeded")
    selection = ExistingLU(root, str(tq))
    stamp = _stamp(root, str(tq), setup)
    verify_existing_lu_contents(root)
    if stamp[0].name == COMPOSE_NAME:
        from .lu_docker_update import _existing_world
        managed = _existing_world(folder)
        _require(managed.ports["cdn"] == stamp[-1], "dockerCdn")
        target = managed.target
    else:
        target = ComposeTarget(stamp[0], folder)
    try:
        runner = pinned(DockerCommandRunner(), target)
        inspector = ComposeInspector(runner)
        report = inspector.preflight(target)
    except (ValueError, RuntimeError, OSError):
        raise ValueError(LinkLine("dockerEngine")) from None
    _require(report.ok and report.config and report.records, "dockerEngine")
    config = report.config
    _require(config.project_name)
    _require(all(config.services[r].has_healthcheck for r in _ROLES))
    target = replace(target, project_name=config.project_name)
    volume = _storage(target, config)
    if stamp[0].name != COMPOSE_NAME:
        _require(config.endpoints.assets.port == stamp[-1], "dockerCdn")
    pin = _proof(runner, target, report.records, volume, linking=True)
    result = DockerReview(selection, setup, stamp, target.project_name, pin,
                          config.endpoints.game.port, config.endpoints.proxy.port)
    result.recheck(root, str(tq))
    return result
