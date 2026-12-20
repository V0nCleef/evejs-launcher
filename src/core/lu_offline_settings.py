"""Offline, single-world Sandbox preferences. Does not launch LU or open a database."""
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import tempfile

from .living_universe import (_DISPLAY_KEYS, _DISPLAY_FILES, _display_file, _display_summary,
                              _invalid_constant, _unique_pairs, inspect_installation, inspect_path)
from .lu_archive_review import _identity, _object, _read
from .lu_world_update import recovery_pending
from .lu_docker_update_journal import docker_update_pending, sync_directory
from .host import config_directory

KEYS = tuple(row[2] for row in _DISPLAY_KEYS)
ENV = dict((row[2], row[3]) for row in _DISPLAY_KEYS)
SIZES = (5000, 10000, 15000, 20000)
STALE = "The selected world or its settings changed. Reopen Universe overview."
STOP = "Stop Game and Market and close EVE clients before editing this world."
UNAVAILABLE = "Open a prepared Living Universe playthrough to edit its settings."
LOCAL = _DISPLAY_FILES[-1]


@dataclass(frozen=True)
class Review:
    root: Path
    folder: tuple
    profile: str
    docker: bool
    target: Path
    original: bytes | None = field(repr=False)
    sources: tuple = field(repr=False)
    values: tuple
    locked: tuple
    identity: tuple


def _need(ok, message=STALE):
    if not ok:
        raise ValueError(message)


def _values(raw):
    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant)
    _need(isinstance(obj, dict))
    return obj


def _validate(key, value):
    _need(key in KEYS)
    if key == KEYS[0]:
        _need(type(value) is int and value in SIZES)
    else:
        _need(type(value) is bool)


def overrides(document):
    """Only these well-typed variables may differ from the stock Compose template."""
    env = document["services"]["server"]["environment"]
    result = {}
    for key, name in ENV.items():
        if name in env:
            raw = env[name]
            allowed = {str(n): n for n in SIZES} if key == KEYS[0] else {"true": True, "false": False}
            _need(isinstance(raw, str) and raw in allowed)
            result[key] = allowed[raw]
    return result


def apply_compose(document, changes, sandbox_id):
    from .lu_docker_sandbox import entrypoint
    server = document["services"]["server"]
    for key, value in changes.items():
        if value is None:
            server["environment"].pop(ENV[key], None)
        else:
            _validate(key, value)
            server["environment"][ENV[key]] = str(value).lower()
    if sandbox_id:
        server["entrypoint"] = entrypoint(sandbox_id)
        if ENV[KEYS[0]] in server["environment"]:
            # Keep the existing persisted seed/Monitor record intact. Only permit
            # this exact launcher override, with the original lock and checks.
            original = "need(process.env.EVEJS_LIVING_UNIVERSE_POPULATION_SIZE===undefined);"
            script = server["entrypoint"][5]
            _need(script.count(original) == 1)
            server["entrypoint"][5] = script.replace(original,
                "need(process.env.EVEJS_LIVING_UNIVERSE_POPULATION_SIZE==='" + server["environment"][ENV[KEYS[0]]] + "');")


def configured_compose(result):
    """Show declared overrides for next boot, never infer live container values."""
    from dataclasses import replace
    from .lu_docker_update import _existing_world
    try:
        target = _existing_world(Path(result.root)).target.compose_file
        values = overrides(_object(_read(target, 65536)[0]))
    except (OSError,ValueError,TypeError,KeyError,RuntimeError):
        return result
    origins = tuple("Compose" if k in values else "container" for k in KEYS)
    return replace(result, population=values.get(KEYS[0]), population_source=origins[0],
                   features=tuple((row[0],values.get(row[2])) for row in _DISPLAY_KEYS[1:]),
                   feature_sources=origins[1:])


def _managed(root, cfg):
    from .lu_docker_update import _existing_world
    world = _existing_world(root)
    _need(cfg.get("docker_control_policy") == "managed" and
          Path(cfg.get("docker_compose_file", "")) == world.target.compose_file and
          cfg.get("docker_project_name") == world.project, "Use a launcher-managed Docker project.")
    _need(not docker_update_pending(root, config_directory() / "lu-docker-updates"))
    return world


def require_docker_offline(world):
    from .lu_docker_update import DockerCommandRunner, _require_local, _require_volume
    runner = _require_local(DockerCommandRunner(), world.root)
    _require_volume(runner, world)
    world.require_offline(runner)


def review(cfg):
    root = Path(cfg.get("evejs_root", ""))
    profile = cfg.get("active_installation_profile")
    backend = cfg.get("runtime_backend")
    _need(profile and backend in ("native", "docker_compose") and
          cfg.get("installation_kind") == "living_universe" and root.is_absolute(), UNAVAILABLE)
    folder = _identity(root)
    _need(not recovery_pending(root), "Finish LU update recovery before editing settings.")
    docker = backend == "docker_compose"
    result = inspect_installation(str(root), backend=backend)
    _need(result.kind == "current" and result.documents, UNAVAILABLE)
    manager = _read(inspect_path(root, "server/src/config/manager.js"), 2**20)[0]
    schema = _read(inspect_path(root, "server/src/config/schema/xeve.js"), 2**20)[0]
    _need(LOCAL.encode() in manager and all(k.encode() in schema and ENV[k].encode() in schema for k in KEYS),
          "This release does not declare all five sandbox settings.")
    sources = tuple(hashlib.sha256(item).digest() for item in (manager, schema))
    if docker:
        from . import lu_docker_sandbox as sandbox
        world = _managed(root, cfg)
        target = world.target.compose_file
        original, _ = _read(target, 65536)
        explicit = overrides(_object(original))
        uid = sandbox.profile(root)
        record = _read(root/"config"/sandbox.RECORD, 1024)[0] if uid else None
        # A stored Monitor count is not an environment override.
        sources += (uid, record)
        values = tuple(explicit.get(k) for k in KEYS)
        locked = (False,) * len(KEYS)
    else:
        from .lu_docker import COMPOSE_NAME
        _need(not os.path.lexists(root / COMPOSE_NAME), "Open this world as Managed Docker.")
        target = root / LOCAL
        layers = tuple(_display_file(root, name) for name in _DISPLAY_FILES)
        original = layers[-1]
        fields = _display_summary(root, result.documents[0].text)
        values = tuple(v for v, _ in fields)
        locked = tuple(name in os.environ or value is None for name,value in zip(ENV.values(),values))
        sources += layers
    fid = _read(target, 262144) if original is not None else (None, ())
    _need(fid[0] == original and _identity(root) == folder)
    return Review(root, folder, profile, docker, target, original, sources, values, locked, fid[1])


def _commit(path, payload, check):
    # Same-directory replacement, with a second identity check after fsync.
    fd, name = tempfile.mkstemp(prefix=".lu-options-", dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        check()
        os.replace(name, path)
        sync_directory(path.parent)
    finally:
        if os.path.lexists(name):
            os.unlink(name)


def save(before, changes, current_settings, stopped):
    if not changes:
        return
    for key, value in changes.items():
        if not (before.docker and value is None):
            _validate(key,value)
        _need(not before.locked[KEYS.index(key)], "This value is controlled outside the launcher.")
    def validate():
        stopped()
        _need(review(current_settings()) == before)
    validate()
    obj = _values(before.original or b"{}")
    if before.docker:
        world = _managed(before.root,current_settings())
        require_docker_offline(world)
        apply_compose(obj, changes, before.sources[2])
    else:
        obj.update(changes)
    payload = (json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)+"\n").encode()
    _need(len(payload) <= (65536 if before.docker else 262144))
    if before.original is not None:
        base = config_directory()
        _identity(base)
        backup = base/"sandbox-backups"
        backup.mkdir(mode=0o700,exist_ok=True)
        _identity(backup)
        previous = backup/(hashlib.sha256(str(before.root).encode()).hexdigest()+".previous")
        if os.path.lexists(previous):
            _read(previous,262144)
        _commit(previous,before.original,validate)
    _commit(before.target,payload,validate)
