"""Stopped Managed Docker worlds. Caller owns both locks, validation and recovery journal."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from contextlib import closing

from . import platform
from .host import IS_LINUX, external_process_environment
from .runtime.docker_cli import DockerCommandRunner
from .runtime.docker_compose import parse_compose_config
from .runtime.docker_setup import DockerSetupDraft, build_compose_target
from .save_migration_storage import (
    SaveMigrationError, SaveStorage, bundle_inventory, plain, _compose_layout, _mount_string,
    _local_connection, _verify_image_definitions, _GAME_DEFINITIONS, _MARKET_DEFINITIONS, _ID,
)

GAME = ("game", "game-wal", "game-shm", "game-journal")
MARKET = ("market", "market-wal", "market-shm", "market-journal")
FILES = GAME + MARKET
_DATA = "/var/lib/evejs"
_UPGRADE = "Update Docker Engine and its CLI for volume-subpath support before transferring pilots."
_REVIEW = "Keep both worlds stopped. Recheck the Game and Market files against the transfer backups."
_SIDECARS = ("Game has SQLite sidecars. Start the affected installation and stop it cleanly, "
             "then review again. Never remove sidecar files manually.")


def _require(condition, message):
    if not condition:
        raise SaveMigrationError(message)


def _checked(values):
    _require(type(values) is dict and set(values) == set(FILES)
             and all(v is None or (type(v) is str and re.fullmatch("[0-9a-f]{64}", v)) for v in values.values())
             and values["game"] and values["market"],
             "Initialize Game and Market in each playthrough and stop both cleanly before transferring.")
    return dict(values)


def _config(raw, root):
    doc = json.loads(raw)
    config = parse_compose_config(doc)
    project, images, mounts, files = _compose_layout(doc, shared=True, root=root)
    if (len(mounts) != 1 or mounts[0].kind != "volume" or not re.fullmatch("[a-z0-9][a-z0-9_-]*", project)
            or any(not v or v.startswith("-") for v in images)):
        raise ValueError()
    aliases = [k for k, v in doc["volumes"].items() if v["name"] == mounts[0].source]
    alias, = aliases
    declared = doc["volumes"][alias]
    if declared.get("external") or declared.get("driver_opts") or declared.get("driver", "local") != "local":
        raise ValueError()
    for name in ("server", "market"):
        service = doc["services"][name]
        data, = [v for v in service["volumes"] if v["target"] == _DATA]
        if (data["type"] != "volume" or data["source"] != alias or data.get("read_only")
                or (data.get("volume") or {}).get("subpath")):
            raise ValueError()
        for v in service["volumes"]:
            if v["target"] == _DATA:
                continue
            if (v["target"] == "/" or v["target"] in ("/var", "/var/lib")
                    or v["target"].startswith((_DATA + "/market", _DATA + "/gameStore"))
                    or (v["type"] == "volume" and v["source"] == alias)):
                raise ValueError()
    return project, images, mounts, files, alias, config.effective_config_digest


def _volume(raw, name, project, alias):
    item, = json.loads(raw)
    labels = item.get("Labels") or {}
    if (item["Name"] != name or item["Driver"] != "local" or item["Scope"] != "local" or item.get("Options")
            or labels.get("com.docker.compose.project") != project
            or labels.get("com.docker.compose.volume") != alias
            or not item["Mountpoint"] or not item["CreatedAt"]):
        raise ValueError()
    return item["Mountpoint"], item["CreatedAt"], labels.get("com.docker.compose.config-hash")


def _supports_subpath(raw):
    parts = raw.split("|")
    return len(parts) == 2 and all(re.fullmatch(r"\d+\.\d+", v)
                                  and tuple(map(int, v.split("."))) >= (1, 45) for v in parts)


@dataclass(frozen=True)
class _Plan:
    identity: str
    storage: SaveStorage
    images: tuple[str, str]


def _plan(runner, root, target):
    def one(*args):
        # A cold Docker engine can take longer to answer its first identity probe.
        reply = runner.run(args, cwd=root, timeout=45 if args[0] == "info" else 10)
        _require(not reply.truncated, "Incomplete Docker identity response.")
        return reply.stdout.strip()

    engine = one("info", "--format", "{{.ID}}")
    _require(re.fullmatch(r"[a-zA-Z0-9:-]{16,128}", engine), "Cannot identify the selected Docker engine.")
    _require(_supports_subpath(one("version", "--format", "{{.Client.APIVersion}}|{{.Server.APIVersion}}")),
             _UPGRADE)
    project, refs, mounts, paths, alias, digest = runner.run_parsed(
        target.compose_args(runner.executable, "config", "--format", "json"), cwd=root,
        parser=lambda raw: _config(raw, root))
    _require(not target.project_name or target.project_name == project, "The selected Compose project changed.")
    ids = tuple(one("image", "inspect", "--format", "{{.Id}}", ref) for ref in refs)
    _require(all(_ID.fullmatch(v) for v in ids), "Set up both Docker images before transferring.")
    name = mounts[0].source
    volume = runner.run_parsed(("volume", "inspect", name), cwd=root,
                               parser=lambda raw: _volume(raw, name, project, alias))
    storage = SaveStorage(root, paths, ids[0], runner=runner, project=project, mounts=mounts)
    # A different project's stopped consumer is a shared world, too.
    consumers = one("ps", "--all", "--filter", "volume=" + name, "--format",
                    '{{.State}}\t{{.Label "com.docker.compose.project"}}')
    _require(all(line in ("exited\t" + project, "created\t" + project)
                 for line in consumers.splitlines()),
             "The selected Docker data is active or shared. Stop all consumers and verify ownership.")
    storage.require_offline()
    key = [str(root), str(target.compose_file), project, digest, engine, ids, name, volume]
    return _Plan(hashlib.sha256(json.dumps(key, separators=(",", ":")).encode()).hexdigest(), storage, ids)


def _verified_game(path):
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            _require({"login_accounts", "character_records", "inventory_items"} <= tables
                     and db.execute("PRAGMA application_id").fetchone() == (0x45564744,)
                     and db.execute("PRAGMA user_version").fetchone()[0] in (35, 36)
                     and db.execute("PRAGMA integrity_check(1)").fetchone() == ("ok",)
                     and not db.execute("PRAGMA foreign_key_check").fetchone(),
                     "The detached Game database failed verification.")
            if "_persistence_outbox" in tables:
                _require(not db.execute("SELECT 1 FROM _persistence_outbox LIMIT 1").fetchone(),
                         "The Game database has pending writes. Start Game and stop it cleanly before retrying.")
            if "_persistence_owners" in tables:
                _require(not db.execute("SELECT 1 FROM _persistence_owners WHERE active<>0 LIMIT 1").fetchone(),
                         "The Game database still has an active writer. Stop Game cleanly and review again.")
    except sqlite3.Error:
        raise SaveMigrationError("The detached Game database could not be verified.") from None


def _reply(raw, status):
    if status != 0:
        return None
    return _checked(json.loads(raw))


def _stream(argv, root, *, source=subprocess.DEVNULL, target=subprocess.DEVNULL):
    """Keep arbitrary SQLite bytes out of both diagnostics and the CLI text parser."""
    process = subprocess.Popen(
        argv, shell=False, cwd=root, stdin=source, stdout=target, stderr=subprocess.DEVNULL,
        env=external_process_environment(), **platform.get_suspended_hidden_process_flags())
    job = None
    try:
        if IS_LINUX:
            from .linux_process import OwnedServiceProcess
            process = OwnedServiceProcess(process)
            job = process
        else:
            handle = getattr(process, "_handle", None)
            _require(isinstance(handle, int) and handle > 0, "Docker process handle unavailable.")
            job = platform.create_kill_on_close_job(handle)
            _require(job is not None and platform.resume_process(handle), "Cannot contain the Docker helper.")
        return process.wait(timeout=1800)
    finally:
        try:
            if process.poll() is None:
                if job is not None:
                    platform.terminate_job(job)
                else:
                    process.kill()
                process.wait(timeout=3)
        finally:
            if job is not None:
                platform.close_job(job)


class PilotDockerStore:
    """Freshly bind one managed world. Compare identity to the reviewed value before commit or recovery."""

    def __init__(self, root: Path, settings: dict):
        self._root = plain(root)
        _require(settings.get("runtime_backend") == "docker_compose"
                 and settings.get("docker_control_policy") == "managed"
                 and Path(settings.get("evejs_root", root)) == root,
                 "Choose a registered Managed Docker playthrough for pilot transfer.")
        compose = plain(Path(settings.get("docker_compose_file") or root / "compose.yaml"))
        _require(compose.parent == root, "Use the Compose file in the registered installation.")
        self._target = build_compose_target(DockerSetupDraft(
            str(root), str(compose), settings.get("docker_project_name", ""), "managed",
            settings.get("docker_keep_running_on_exit", True), settings.get("client_path", "")))
        runner = DockerCommandRunner()
        self._endpoint, self._runner = _local_connection(runner, root)
        self._plan = self._inspect()
        for image, definitions in zip(self._plan.images, (_GAME_DEFINITIONS, _MARKET_DEFINITIONS)):
            _verify_image_definitions(self._runner, root, image, definitions)
        self.require_offline()

    @property
    def storage(self):
        return self._plan.storage

    @property
    def identity(self):
        return self._plan.identity

    def _inspect(self):
        try:
            plain(self._root)
            plain(self._target.compose_file)
            return _plan(self._runner, self._root, self._target)
        except SaveMigrationError:
            raise
        except (OSError, RuntimeError, ValueError):
            raise SaveMigrationError(
                "Cannot verify a local project-owned Docker volume. Check setup and stop both services.") from None

    def require_offline(self):
        _require(self._inspect().identity == self.identity, "Docker storage changed. Review the transfer again.")

    def _args(self, write):
        name = self.storage.mounts[0].source
        # The stock image declares VOLUME /var/lib/evejs. Cover it explicitly, read-only.
        args = ["run", "--rm", "-i", "--pull", "never", "--network", "none", "--read-only",
                "--security-opt", "no-new-privileges", "--user", "node", "--cap-drop", "ALL",
                "--entrypoint", "/usr/bin/python3", "--workdir", "/",
                "--mount", _mount_string("volume", name, _DATA, read_only=True)]
        if write:
            args += ["--mount", _mount_string("volume", name, "/pilot-game") + ",volume-subpath=gameStore"]
        args += [self.storage.node, "-I", "-B", "-S", "-c", _PROGRAM]
        return tuple(args)

    def _transfer(self, request, **pipes):
        argv = (self._runner.executable, "--host", self._endpoint, *self._args(request["operation"] == "replace"),
                json.dumps(request, separators=(",", ":")))
        try:
            code = _stream(argv, self._root, **pipes)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            raise SaveMigrationError(_REVIEW) from None
        _require(code == 0, _REVIEW)

    def inventory(self):
        self.require_offline()
        try:
            result = self._runner.run_with_input_parsed(
                self._args(False), cwd=self._root, parser=_reply,
                input_bytes=b'{"operation":"inventory"}', timeout=1800)
        except (OSError, RuntimeError, ValueError):
            raise SaveMigrationError(_REVIEW) from None
        _require(result is not None,
                 "Cannot read the stopped Game and Market databases. Check setup, file ownership and free space.")
        self.require_offline()
        return result

    def capture(self, bundle: Path):
        _require(plain(bundle).is_dir() and not any(bundle.iterdir())
                 and not bundle.is_relative_to(self._root), "Choose an empty private backup folder outside the game.")
        result = self.inventory()
        for key in FILES:
            if result[key] is not None:
                with plain(bundle / key).open("xb") as target:
                    self._transfer(dict(operation="capture", member=key, digest=result[key]), target=target)
                    target.flush()
                    os.fsync(target.fileno())
        if IS_LINUX:
            fd = os.open(bundle, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        _require(result == bundle_inventory(bundle, FILES) == self.inventory(),
                 "The Docker pilot backup did not verify.")
        return result

    def replace(self, bundle: Path, *, expected: dict, incoming: dict):
        """One atomic Game publication. Restore with backup bytes and expected/incoming reversed."""
        expected, incoming = _checked(expected), _checked(incoming)
        _require(not any(t[k] for t in (expected, incoming) for k in GAME[1:]), _SIDECARS)
        _require(all(expected[k] == incoming[k] for k in MARKET), "A pilot transfer cannot replace Market files.")
        _require(plain(bundle / "game").is_file() and not bundle.is_relative_to(self._root)
                 and bundle_inventory(bundle, GAME) == {k: incoming[k] for k in GAME},
                 "The staged Game database changed. Review it again.")
        _verified_game(bundle / "game")
        _require(self.inventory() == expected, "The Docker save changed. Review the transfer again.")
        with plain(bundle / "game").open("rb") as source:
            info = os.fstat(source.fileno())
            _require(info.st_nlink == 1 and os.path.samestat((bundle / "game").lstat(), info), _REVIEW)
            self._transfer(dict(operation="replace", expected=expected, incoming=incoming, size=info.st_size),
                           source=source)
        _require(self.inventory() == incoming, _REVIEW)
        return incoming


_PROGRAM = '"""Embedded via overlay.py. Runs isolated as the stock image\'s Python interpreter."""\nimport hashlib\nimport json\nimport os\nfrom pathlib import Path\nimport stat\nimport sys\nimport tempfile\n\n\ndef check(ok):\n    if not ok:\n        raise ValueError()\n\n\ndef verified(path):\n    info = path.lstat()\n    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)\n    return info\n\n\ndef fingerprint(path, dest=None):\n    info = verified(path)\n    digest = hashlib.sha256(json.dumps(["", "file", info.st_size], separators=(",", ":")).encode())\n    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as source:\n        opened = os.fstat(source.fileno())\n        check(os.path.samestat(info, opened) and opened.st_size == info.st_size)\n        while data := source.read(1024 * 1024):\n            digest.update(data)\n            if dest is not None:\n                check(dest.write(data) == len(data))\n        now = os.fstat(source.fileno())\n        check(opened.st_size == now.st_size and opened.st_mtime_ns == now.st_mtime_ns\n              and opened.st_ctime_ns == now.st_ctime_ns and os.path.samestat(now, verified(path)))\n    return digest.hexdigest()\n\n\ndef sync_directory(path):\n    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)\n    try:\n        os.fsync(fd)\n    finally:\n        os.close(fd)\n\n\ndef readonly(path):\n    return bool(os.statvfs(path).f_flag & os.ST_RDONLY)\n\n\ndef execute(request):\n    data = Path("/var/lib/evejs")\n    game = data / "gameStore"\n    market = data / "market"\n    writable = Path("/pilot-game")\n    check(readonly(data))\n    for directory in (data, game, market, game / "data"):\n        check(stat.S_ISDIR(directory.lstat().st_mode))\n    files = {key + suffix: db.parent / (db.name + suffix)\n             for key, db in (("game", game / "gamestore.sqlite"), ("market", market / "market.sqlite"))\n             for suffix in ("", "-wal", "-shm", "-journal")}\n\n    def inventory():\n        result = {}\n        for key, path in files.items():\n            try:\n                path.lstat()\n            except FileNotFoundError:\n                check("-" in key)\n                result[key] = None\n            else:\n                result[key] = fingerprint(path)\n        return result\n\n    if request["operation"] == "capture":\n        name = request["member"]\n        check(fingerprint(files[name], sys.stdout.buffer) == request["digest"])\n        sys.stdout.buffer.flush()\n        return None\n    before = inventory()\n    if request["operation"] == "inventory":\n        return before\n\n    after = request["incoming"]\n    check(request["operation"] == "replace" and request["expected"] == before)\n    check(all(before[k] is None for k in before if k.startswith("game-")))\n    check(after == {**before, "game": after["game"]})\n    check(not readonly(writable))\n    check(stat.S_ISDIR(writable.lstat().st_mode) and writable.samefile(game))\n    live = writable / "gamestore.sqlite"\n    original = verified(live)\n    check(os.path.samestat(original, verified(files["game"])))\n    check(original.st_uid == os.getuid() != 0 and original.st_gid == os.getgid()\n          and stat.S_IMODE(original.st_mode) & ~0o666 == 0 and original.st_mode & 0o600 == 0o600)\n    fd, name = tempfile.mkstemp(prefix=".pilot-", dir=writable)\n    temp = Path(name)\n    staged = os.fstat(fd)\n    published = False\n    try:\n        with os.fdopen(fd, "wb") as target:\n            remaining = request["size"]\n            while remaining:\n                data = sys.stdin.buffer.read(min(remaining, 1024 * 1024))\n                check(data and target.write(data) == len(data))\n                remaining -= len(data)\n            check(not sys.stdin.buffer.read(1))\n            target.flush()\n            os.fchmod(fd, stat.S_IMODE(original.st_mode))\n            os.fsync(fd)\n        check(fingerprint(temp) == after["game"])\n        check(inventory() == before)\n        check(os.path.samestat(original, verified(live)) and os.path.samestat(staged, verified(temp)))\n        check(verified(temp).st_gid == original.st_gid)\n        # One same-directory replacement. Never move the original aside or delete its companions.\n        os.replace(temp, live)\n        published = True\n        sync_directory(writable)\n        check(inventory() == after)\n        return after\n    finally:\n        if not published and os.path.samestat(staged, verified(temp)):\n            temp.unlink()\n\n\ntry:\n    result = execute(json.loads(sys.argv[1]) if len(sys.argv) > 1 else json.load(sys.stdin))\nexcept Exception:\n    sys.exit(1)\nif result is not None:\n    print(json.dumps(result, separators=(",", ":")))\n'
