"""Fresh, unpublished LU source only. Never import or execute the staged game."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import stat
import uuid

from .path_identity import entry_info

REVISION = "28db1d85fc11fd50aca823baadff24bee020fc61"
PROFILE = "evejs.config.x-eve.local.json"
SHIPPED = "evejs.config.x-eve.json"
POPULATION = "livingUniversePopulationSize"


@dataclass(frozen=True)
class Field:
    key: str
    kind: str
    default: bool | int | float
    minimum: int | float | None = None
    maximum: int | float | None = None
    choices: tuple = ()


FIELDS = (
    Field(POPULATION, "int", 10000, 5000, 20000, (5000, 10000, 15000, 20000)),
    Field("skillTrainingSpeed", "float", 1.0, 0.01, 1000),
    Field("industryJobSpeedMultiplier", "float", 1.0, 0.1, 100),
    Field("sandboxRatLootChanceMultiplier", "float", 1.0, 0.5, 5),
    Field("newCharacterStartingIsk", "float", 2000000.0, 0, 1000000000000),
    Field("livingUniverseSoloPilotPercent", "float", 50.0, 0, 50),
    Field("livingUniverseSoloSplitEnabled", "bool", True),
    Field("livingUniverseNoobMinersEnabled", "bool", True),
    Field("livingUniverseSoloHaulerLandingEnabled", "bool", True),
    Field("livingUniverseOreAnomalyMiningPercent", "float", 50.0, 0, 100),
    Field("miningMissionsStopAtOrderedAmount", "bool", False),
    Field("industrialHirelingOreAnomaliesEnabled", "bool", True),
    Field("industrialHirelingBoosterParkingEnabled", "bool", True),
    Field("industrialHirelingOreCompressionEnabled", "bool", True),
    Field("industrialHirelingGasSitesEnabled", "bool", False),
    Field("fleetOpFoeTagsEnabled", "bool", True),
)

_FIELDS = {v.key: v for v in FIELDS}
_ENV = {k: "EVEJS_" + re.sub(r"(?<!^)([A-Z])", r"_\1", k).upper() for k in _FIELDS}
_PATH = {
    "skillTrainingSpeed": ("config/gameplay.json", "skills"),
    "industryJobSpeedMultiplier": ("config/mining.json", "industry"),
    "sandboxRatLootChanceMultiplier": ("config/gameplay.json", "sandbox"),
    "newCharacterStartingIsk": ("config/gameplay.json", "characters"),
    "miningMissionsStopAtOrderedAmount": ("config/xeve.json", "miningMissions"),
    "fleetOpFoeTagsEnabled": ("config/xeve.json", "playerCorporations"),
    **{k: ("config/xeve.json", "livingUniverse") for k in _FIELDS if k.startswith("livingUniverse")},
    **{k: ("config/xeve.json", "industrialHirelings") for k in _FIELDS if k.startswith("industrialHireling")},
}


def locked_keys() -> frozenset[str]:
    """The reviewed profile pins only population among these keys. Its local override wins."""
    return frozenset(k for k, name in _ENV.items() if name in os.environ)


def validate(changes: dict) -> dict:
    """Return only explicit changes, with exact booleans and no clamping or silent coercion."""
    if type(changes) is not dict or any(type(k) is not str or k not in _FIELDS for k in changes):
        raise ValueError("Unsupported Sandbox option.")
    locked = locked_keys()
    result = {}
    for key, field in _FIELDS.items():
        if key not in changes:
            continue
        value = changes[key]
        if field.kind == "bool":
            valid = type(value) is bool
        else:
            valid = (type(value) in (float, int) and field.minimum <= value <= field.maximum
                     and (field.kind != "int" or type(value) is int)
                     and (not field.choices or value in field.choices))
            if valid and field.kind == "float":
                value = float(value)
                valid = math.isfinite(value)
        if not valid:
            raise ValueError("Invalid Sandbox value for " + key + ".")
        if value != field.default:
            if key in locked:
                raise ValueError("An environment setting overrides " + key + ".")
            result[key] = value
    return result

# Files the Sandbox writer reads or rewrites. Their expected digests are NOT pinned here:
# they come from the verified release itself (public_install.verified_inputs), taken
# from the package stream after its sha256 check passed (LF-normalised).
_INPUT_FILES = (
    "config/server.json",
    "config/gameplay.json",
    "config/world.json",
    "config/mining.json",
    "config/npc.json",
    "config/economy.json",
    "config/xeve.json",
    "config/version.json",
    "evejs.config.x-eve.json",
    "server/src/config/manager.js",
    "server/src/config/schema/index.js",
    "server/src/config/schema/server.js",
    "server/src/config/schema/gameplay.js",
    "server/src/config/schema/world.js",
    "server/src/config/schema/mining.js",
    "server/src/config/schema/npc.js",
    "server/src/config/schema/economy.js",
    "server/src/config/schema/xeve.js",
    "server/src/_secondary/luMonitor/server.js",
    "server/src/_secondary/luMonitor/featureSettings.js",
    "server/src/_secondary/luMonitor/pilotCountChoices.js",
    "server/package.json",
    "tools/Setup/Setup-EvEJS.ps1",
    "SetupEveJS.bat",
    "package.json",
)
INPUTS = _INPUT_FILES
_PENDING = ".evejs-lu-sandbox.pending"
_REFUSE = "Sandbox options require a new, unchanged Living Universe download."
_BOUND = 1024 * 1024


class SandboxPreparationError(ValueError):
    """Keep the failed wizard step identifiable even when the message is translated."""


def _check(ok):
    if not ok:
        raise ValueError(_REFUSE)


def _identity(path, *, directory=False):
    st = entry_info(path)
    _check(not (getattr(st, "st_file_attributes", 0) & 1024) and st.st_ino)
    if directory:
        _check(stat.S_ISDIR(st.st_mode))
        return st.st_dev, st.st_ino
    _check(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and 0 < st.st_size <= _BOUND)
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def _snapshot(path):
    identity = _identity(path)
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        _check(identity[:2] == (opened.st_dev, opened.st_ino))
        data = stream.read(identity[2] + 1)
    _check(len(data) == identity[2] and _identity(path) == identity)
    return identity, data


def _parents(root):
    parents = {root.joinpath(k).parent for k in INPUTS}
    for path in tuple(parents):
        parents.update(path.parents)
    return {path: _identity(path, directory=True) for path in parents}


def _fresh(root):
    _check(isinstance(root, Path) and root.is_absolute() and ".." not in root.parts and
           root.name == "source" and re.fullmatch(r"\.evejs-lu-download-[A-Za-z0-9_-]+", root.parent.name))
    _check(root.resolve(strict=True) == root)
    dirs = _parents(root)
    _check(not any(os.path.lexists(root / name) for name in (
        PROFILE, _PENDING, ".evejs-lu-prototype-install.json", ".evejs-linux.conf", ".git",
        "evejs.config.local.json", "evejs.config.json", ".env", "_local", "server/_local",
        "server/node_modules", "server/data", "externalservices/market-server/data/generated")))
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as children:
            for child in children:
                name = child.name.casefold()
                _check(not child.is_symlink() and (os.name != "nt" or
                       not (child.stat(follow_symlinks=False).st_file_attributes & 1024)))
                if child.is_dir(follow_symlinks=False):
                    _check(name not in ("_local", "node_modules", ".git"))
                    pending.append(Path(child.path))
                else:
                    if Path(child.path) == root / "externalservices/market-server/standard-market/market.sqlite":
                        _check(child.is_file(follow_symlinks=False))
                        continue
                    _check(child.is_file(follow_symlinks=False) and not name.endswith(
                        (".sqlite", ".sqlite3", ".db", "-wal", "-shm", "-journal")))
    from .public_install import verified_inputs
    verified = verified_inputs(root)
    _check(verified is not None and set(verified) == set(INPUTS))
    files = {key: _snapshot(root / key) for key in INPUTS}
    for key, (_, data) in files.items():
        _check(sha256(data.replace(b"\r\n", b"\n")).hexdigest() == verified[key])
    pinned = json.loads(files[SHIPPED][1])
    _check(set(pinned).intersection(_FIELDS) == {POPULATION} and pinned[POPULATION] == 10000)
    _check(_parents(root) == dirs)
    return dirs, files


def _plan(files, diff, docker):
    documents = {}
    local = {}
    for key, value in diff.items():
        if key == POPULATION:
            local[key] = value
        else:
            filename, section = _PATH[key]
            if filename not in documents:
                documents[filename] = json.loads(files[filename][1])
            target = documents[filename][section]
            _check(target.get(key, _FIELDS[key].default) == _FIELDS[key].default)
            target[key] = value
    if local or docker:
        documents[PROFILE] = local
    output = {}
    for key, document in documents.items():
        data = json.dumps(document, indent=2, ensure_ascii=False, allow_nan=False).encode() + b"\n"
        if key in files and b"\r\n" in files[key][1]:
            data = data.replace(b"\n", b"\r\n")
        output[key] = data
    return output


def _write(path, data):
    opened = None
    try:
        with path.open("xb") as stream:
            opened = os.fstat(stream.fileno())
            _check(stream.write(data) == len(data))
            stream.flush()
            os.fsync(stream.fileno())
        snap = _snapshot(path)
        _check(snap[1] == data and snap[0][:2] == (opened.st_dev, opened.st_ino))
        return snap
    except BaseException:
        if opened is not None and os.path.lexists(path):
            current = entry_info(path)
            if os.path.samestat(opened, current) and current.st_nlink == 1 and path.resolve() == path:
                path.unlink()
        raise


def _commit(temp, target, create):
    if create:
        # Never replace a profile which appeared after preflight.
        if os.name == "nt":
            os.rename(temp, target)  # Windows rename never replaces an existing name.
        else:
            os.link(temp, target)
            temp.unlink()
    else:
        os.replace(temp, target)


def _transaction(root, dirs, files, plan, diff):
    # The installer owns the unexposed extraction directory until publication.
    # A crash leaves a rejected stage. No installed path can be resumed here.
    token = uuid.uuid4().hex
    marker = root / _PENDING
    lock = _write(marker, token.encode())
    staging = {}
    attempted = []

    def guard():
        _check(_parents(root) == dirs and _snapshot(marker) == lock)

    def verify():
        guard()
        _check(not os.path.lexists(root / "_local") and
               not os.path.lexists(root / ".evejs-lu-prototype-install.json"))
        for key in (*INPUTS, PROFILE):
            expected = staging[key][1] if key in attempted else files.get(key)
            if expected is None:
                _check(not os.path.lexists(root / key))
            else:
                _check(_snapshot(root / key) == expected)
        _check(validate(diff) == diff)

    def cleanup():
        guard()
        for path, saved in staging.values():
            if os.path.lexists(path):
                _check(_snapshot(path) == saved)
                path.unlink()
        marker.unlink()

    try:
        for i, (key, data) in enumerate(plan.items()):
            guard()
            temp = (root / key).with_name(f".sandbox-{token}-{i}")
            staging[key] = (temp, _write(temp, data))
        for key, (temp, saved) in staging.items():
            verify()
            _check(_snapshot(temp) == saved)
            attempted.append(key)
            _commit(temp, root / key, key == PROFILE)
        verify()
    except BaseException:
        try:
            for key in reversed(attempted):
                guard()
                dest = root / key
                original = files.get(key)
                current = _snapshot(dest) if os.path.lexists(dest) else None
                if current == original:
                    continue
                _check(current == staging[key][1])
                if original is None:
                    dest.unlink()
                else:
                    undo = dest.with_name(".sandbox-undo-" + token)
                    restored = _write(undo, original[1])
                    guard()
                    _check(_snapshot(dest) == current)
                    os.replace(undo, dest)
                    _check(_snapshot(dest) == restored)
            cleanup()
        except BaseException as error:
            raise ValueError("Sandbox stage changed during recovery. Discard the unpublished download.") from error
        raise
    cleanup()


def apply_fresh(root: Path, changes: dict, *, docker: bool = False) -> dict:
    """Apply in _publish_archive after extraction, before receipt, capture or rename.

    The caller must own a new, unshared stage and check the archive commit against
    REVISION. The writer inspects local files only. No settings from played worlds
    are accepted. Docker alone also needs a regular local profile on defaults.
    """
    _check(type(docker) is bool)
    diff = validate(changes)
    try:
        dirs, files = _fresh(root)
        plan = _plan(files, diff, docker)
        if plan:
            _transaction(root, dirs, files, plan, diff)
        return diff
    except OSError as error:
        raise ValueError("The new Sandbox settings could not be staged. Cancel this setup.") from error


