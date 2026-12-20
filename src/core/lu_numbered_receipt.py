"""Native LU. Verify an upstream receipt transition without writing either receipt."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from .living_universe import inspect_path
from .lu_archive_review import _backup_program, _identity, _object, _read
from .lu_installation import RECEIPT_FILE, SETUP_SCRIPT, load_download, resolve_linux_parent

_CHANGED = ("The installed LU source and setup receipt do not match. "
            "Keep this installation and its backup. Review the LU update log before starting.")
_UPDATED = "This LU folder was updated. Open the existing installation instead of running setup again."
_HANDOFF = ("LU returned from the update, but the new setup receipt or its original backup "
            "could not be verified. Keep the installation and its backup. Review the update log.")
_BACKUPS = "_backup/lu-data"


@dataclass(frozen=True)
class Snapshot:
    folder: tuple
    receipt: tuple
    script: tuple
    raw: bytes


def _setup(root):
    data, identity = _read(inspect_path(root, SETUP_SCRIPT), 16 * 1024 * 1024)
    return hashlib.sha256(data).hexdigest(), identity


def _lineage(data, version):
    record = data["lu_update"]
    if (not isinstance(record, dict) or version.bundle <= 0 or version.commit != data["commit"]
            or record.get("release") != version.lu
            or not re.fullmatch("[0-9a-f]{40}", record.get("previousCommit", ""))
            or not re.fullmatch("[0-9a-f]{64}", record.get("previousSetupSha256", ""))):
        raise ValueError(_CHANGED)
    datetime.strptime(record["updatedAt"], "%Y-%m-%dT%H:%M:%S.%fZ")


# First numbered updater. Bundle 27 recorded the transition in program.json,
# before LU began rewriting the source receipt. Both revisions ship the
# same setup script. Never reinterpret this as approval to rerun setup.
_LEGACY_SOURCE = "7ba73f2846c2f0a657199fa3ab43e2530feb3ad2"
_LEGACY_STAMP = dict(format=1, luRelease="0.0.27", bundle=27,
                     commit="979bf6488f28e005e9694268679e2915b8bac009",
                     evejsVersion="261115.2", worldDataLevel=0)
_LEGACY_FILES = {
    SETUP_SCRIPT: "231a1ceaa66e506dcf8ad8de7c0154d1e72a0c3f5fd2f1a445d7e5790cc4253d",
    "tools/lu-update.js": "08aa67f9d468636b67bd424f7fc1af27f4f53e7f0d1ecca29ba8f8dba3c0eb42",
    "tools/lu-update/update.js": "9c661bcf95d9352acbad4fab4c215521a9dec70a892112cded190804db5340c2",
    "server/src/config/manager.js": "ad93807d72a08bebb78eef5ccf3676cc463b2ecc0c09c1dbb1d5971edeac3299",
    "server/src/config/schema/xeve.js": "c2f3cbb332a3bb23730cc93d6d32dfc4a8820972773dfef4b7cd6164cb6dbf3d",
}


def _legacy_proof(root, data):
    from .lu_world_update import STAMP, validate_numbered_world
    def read(rel):
        raw, _ = _read(inspect_path(root, rel), 2 * 1024 * 1024)
        return _object(raw)
    def exact(value, expected):
        return json.dumps(value, sort_keys=True) == json.dumps(expected, sort_keys=True)
    if (data.get("commit") != _LEGACY_SOURCE or "lu_update" in data
            or data.get("archive_sha256") != "d511ce90cdd11b63f55ed1c6319c76b397ad5f5ee0533147f5b3787d87bf87d4"
            or data.get("author_setup_exit_code") != 0
            or not exact(read(STAMP), _LEGACY_STAMP) or not validate_numbered_world(root)):
        raise ValueError(_CHANGED)
    index = read(".evejs-installed-files.json")
    files = index.get("files")
    if (index.get("schema") != "evejs.installed-files.v1" or index.get("version") != "261115.2"
            or type(files) is not list or not set(_LEGACY_FILES).issubset(files)):
        raise ValueError(_CHANGED)
    for name, expected in _LEGACY_FILES.items():
        raw, _ = _read(inspect_path(root, name), 2 * 1024 * 1024)
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(_CHANGED)
    prior = dict(_LEGACY_STAMP, luRelease=None, bundle=0, commit=None)
    matches = []
    for name in sorted(_names(root)):
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}-pre-update(?:-[0-9]+)?", name):
            continue
        rel = f"{_BACKUPS}/{name}/"
        meta = read(rel+"program.json")
        if not exact(meta.get("to"), _LEGACY_STAMP):
            continue
        check = read(rel+"verify.json")
        if (meta.get("format") != 1 or meta.get("committed") is not True
                or not exact(meta.get("stampWritten"), _LEGACY_STAMP)
                or not exact(meta.get("from"), prior) or check.get("ok") is not True
                or check.get("problems") != [] or not check.get("checked")):
            raise ValueError(_CHANGED)
        matches.append((name, meta.get("committedAt")))
    if len(matches) != 1:
        raise ValueError(_CHANGED)
    return matches[0]


def verify_managed(root, *, for_setup=False):
    """No steady-state dependency on the presence of pre-update backups."""
    from .lu_world_update import STAMP, read_world_version, validate_numbered_world
    try:
        root = resolve_linux_parent(root)
        folder = _identity(root)
        raw, identity = _read(inspect_path(root, RECEIPT_FILE), 65536)
        data = _object(raw)
        digest, script = _setup(root)
        downloaded = load_download(root)
        if digest != data["setup_sha256"] or downloaded.commit != data["commit"]:
            raise ValueError(_CHANGED)
        if "lu_update" in data or (root / STAMP).exists():
            _object(_read(inspect_path(root, STAMP), 65536)[0])
            version = read_world_version(root)
            if version.bundle > 0 and version.commit is not None and version.commit != downloaded.commit:
                if for_setup:
                    raise ValueError(_CHANGED)
                _legacy_proof(root, data)
            if "lu_update" in data:
                if not validate_numbered_world(root):
                    raise ValueError(_CHANGED)
                _lineage(data, version)
        if (_identity(root) != folder or _read(inspect_path(root, RECEIPT_FILE), 65536) != (raw, identity)
                or _setup(root) != (digest, script)):
            raise ValueError(_CHANGED)
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
        raise ValueError(_CHANGED) from error
    if for_setup and "lu_update" in data:
        raise ValueError(_UPDATED)
    return downloaded, Snapshot(folder, identity, script, raw)


def snapshot(root):
    try:
        (root / RECEIPT_FILE).lstat()
    except FileNotFoundError:
        return None  # The upstream tool identifies unmanaged installations.
    return verify_managed(root)[1]


def _names(root):
    try:
        folder = inspect_path(root, _BACKUPS, directory=True)
    except FileNotFoundError:
        return set()
    return {entry.name for entry in folder.iterdir() if "-pre-update" in entry.name}


def before_apply(root, release, expected):
    if snapshot(root) != expected:
        raise ValueError("The LU source or setup receipt changed after preview. Review the update again.")
    if expected is not None:
        return _names(root), _setup(release)[0]
    return None


def _retained(root, plan, old_names, raw):
    # Both upstream fast and full updates pin this snapshot until first start.
    # Do not search historical backups, or read them on subsequent launches.
    new_names = _names(root) - old_names
    if len(new_names) != 1:
        return False
    name = new_names.pop()
    backup = root / _BACKUPS / name
    meta, _ = _backup_program(root, {"backupPath": str(backup), "backup": name})
    if (meta.get("committed") is not True or Path(meta["packageRoot"]) != plan.release
            or meta["to"]["commit"] != plan.candidate.commit or meta["to"]["bundle"] != plan.candidate.bundle
            or meta["to"]["luRelease"] != plan.candidate.lu):
        return False
    row, = [item for item in meta["files"] if item["path"] == RECEIPT_FILE]
    path = inspect_path(root, f"{_BACKUPS}/{name}/program/{RECEIPT_FILE}")
    return (row["sha256"] == hashlib.sha256(raw).hexdigest() and row["size"] == len(raw)
            and _read(path, 65536)[0] == raw)


def after_apply(root, plan, previous, handoff):
    try:
        current = snapshot(root)
        if previous is None and current is None:
            return
        if previous is None or current is None or current.folder != previous.folder:
            raise ValueError(_HANDOFF)
        names, setup = handoff
        old, new = _object(previous.raw), _object(current.raw)
        chain = new["lu_update"]
        if (chain["previousCommit"] != old["commit"] or chain["previousSetupSha256"] != old["setup_sha256"]
                or new["commit"] != plan.candidate.commit or new["setup_sha256"] != setup):
            raise ValueError(_HANDOFF)
        expected = dict(old, commit=plan.candidate.commit, setup_sha256=setup, lu_update=chain)
        if (json.dumps(new, sort_keys=True) != json.dumps(expected, sort_keys=True)
                or not _retained(root, plan, names, previous.raw)):
            raise ValueError(_HANDOFF)
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as error:
        raise ValueError(_HANDOFF) from error
