"""Launcher-owned release identity for an interrupted upstream Native update."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from .host import config_directory
from .living_universe import inspect_path
from .path_identity import entry_info


_STATE = "_backup/lu-data/.lu-update-state.json"
_INVALID = ("The interrupted LU update could not be matched to the original review. "
            "Keep the installation and its backup. Use the original release's recovery instructions.")
_WRONG = ("This is not the archive approved for the interrupted update. "
          "Choose the original archive, including the same file format. Your backup has been kept.")
_OTHER = ("This operation needs the installed LU recovery tool. Refresh the status and try again.")
_PICK = "Choose the original archive and review it again before recovery."
_OLD = ("This installation uses an older restore layout. Keep its temporary files and backup. "
        "Use the recovery instructions for the original LU tool.")
_CHANGED = "The pending operation changed. Check its status and choose Recover again."
_RUNTIME = ("The installed LU recovery tool is missing. Keep the installation and its backup. "
            "Follow the recovery instructions for the original release.")
_RECORD = ("The launcher could not save the update review. Check the launcher data folder and retry. "
           "The update has not started.")


def _identity(folder):
    if not folder.is_absolute() or ".." in folder.parts:
        raise ValueError(_INVALID)
    for directory in (*reversed(folder.parents), folder):
        info = entry_info(directory)
        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(_INVALID)
    if not info.st_ino:
        raise ValueError(_INVALID)
    return (info.st_dev, info.st_ino)


def _directory(create):
    home = config_directory()
    if not home.is_absolute() or ".." in home.parts:
        raise ValueError(_INVALID)
    current = Path(home.anchor)
    for name in (*home.parts[1:], "lu-update-reviews"):
        current = current / name
        if create:
            current.mkdir(mode=0o700, exist_ok=True)
        s = entry_info(current)
        if not stat.S_ISDIR(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400:
            raise ValueError(_INVALID)
    return current


def _identifier(root, stage):
    # The upstream transaction permanently names its initial staging directory.
    paths = [os.path.normcase(str(p)) for p in (root, stage)]
    return hashlib.sha256(json.dumps(paths).encode("ascii")).hexdigest()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(_INVALID)
        result[key] = value
    return result


def _read(path, limit):
    initial = entry_info(path)
    if (not stat.S_ISREG(initial.st_mode) or initial.st_nlink != 1 or initial.st_size > limit
            or getattr(initial, "st_file_attributes", 0) & 0x400):
        raise ValueError(_INVALID)
    with path.open("rb") as stream:
        if not os.path.samestat(initial, os.fstat(stream.fileno())):
            raise ValueError(_INVALID)
        data = stream.read(limit + 1)
        final = os.fstat(stream.fileno())
        if (len(data) != initial.st_size or final.st_size != initial.st_size or final.st_nlink != 1
                or initial.st_mtime_ns != final.st_mtime_ns or not os.path.samestat(final, entry_info(path))):
            raise ValueError(_INVALID)
    return data, (initial.st_dev, initial.st_ino)


def _object(raw):
    obj = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(obj, dict):
        raise ValueError(_INVALID)
    return obj


def _record(root, previous_stage, archive_sha256, reviewed):
    if not isinstance(archive_sha256, str) or not re.fullmatch("[0-9a-f]{64}", archive_sha256) or reviewed is None:
        raise ValueError(_INVALID)
    return json.dumps({"format": 1, "key": _identifier(root, previous_stage),
                       "folder": _identity(root), "archive": archive_sha256, "tree": reviewed.digest},
                      sort_keys=True, separators=(",", ":")).encode("ascii")


@dataclass(frozen=True)
class Review:
    path: Path
    raw: bytes
    file_id: tuple[int, int]

    @classmethod
    def save(cls, root, release, archive_sha256, reviewed):
        try:
            raw = _record(root, release, archive_sha256, reviewed)
            path = _directory(True) / (_identifier(root, release) + ".json")
            # No shared "last update" pointer. Concurrent attempts cannot overwrite one another.
            with path.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
                info = os.fstat(stream.fileno())
            if os.name == "posix":
                fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            claim = cls(path, raw, (info.st_dev, info.st_ino))
            if not claim.unchanged():
                raise ValueError(_INVALID)
            return claim
        except (OSError, ValueError) as error:
            raise ValueError(_RECORD) from error

    def unchanged(self):
        return self.path.parent == _directory(False) and _read(self.path, 4096) == (self.raw, self.file_id)

    def retire(self):
        # A cleanup error must not turn a verified update into an apparent failure.
        try:
            if self.unchanged():
                self.path.unlink()
        except (OSError, ValueError):
            return False
        return True


def _required_path(fields, name):
    text = fields.get(name)
    if not isinstance(text, str) or not text or "\x00" in text:
        raise ValueError(_INVALID)
    path = Path(text)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError(_INVALID)
    return path


def _backup_program(root, state):
    path = _required_path(state, "backupPath")
    if (path.parent != (root / _STATE).parent or path.name != state.get("backup")
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}-pre-update(?:-[0-9]+)?", path.name)):
        raise ValueError(_INVALID)
    program = inspect_path(root, str(path.relative_to(root) / "program.json"))
    contents, _ = _read(program, 64 * 1024 * 1024)
    data = _object(contents)
    if type(data.get("format")) is not int or data["format"] != 1:
        raise ValueError(_INVALID)
    return data, hashlib.sha256(contents).hexdigest()


def _optional_claim(root, state):
    # The installed tool can finish preparation or commit without any
    # archive. Only retire a record that still belongs to this transaction.
    try:
        original = _required_path(state, "packageRoot")
        key = _identifier(root, original)
        path = _directory(False) / (key + ".json")
        raw, stats = _read(path, 4096)
        parts = _object(raw)
        if (set(parts) == {"format", "key", "folder", "archive", "tree"}
                and type(parts["format"]) is int and parts["format"] == 1
                and parts["key"] == key and parts["folder"] == list(_identity(root))
                and all(isinstance(parts[k], str) and re.fullmatch(r"[0-9a-f]{64}", parts[k])
                        for k in ("archive", "tree"))):
            return Review(path, raw, stats)
    except (OSError, RecursionError, ValueError):
        pass
    return None


@dataclass(frozen=True)
class Interruption:
    operation: str
    phase: str
    needs_archive: bool
    world: tuple[int, int]
    journal: tuple[int, int]
    signature: str
    program_signature: str = ""


def _interruption(root):
    root_id = _identity(root)
    state_file = inspect_path(root, _STATE)
    raw, state_id = _read(state_file, 32 * 1024 * 1024)
    state = _object(raw)
    op, phase = state.get("op"), state.get("phase")
    if op == "restore" and "workDir" in state:
        # A legacy shared staging path cannot be attributed to this installation.
        raise ValueError(_OLD)
    if (type(state.get("format")) is not int or state["format"] != 1
            or _required_path(state, "installRoot") != root):
        raise ValueError(_INVALID)
    use_archive = False
    program_signature = ""
    if op == "restore":
        nonce = state.get("localStageId")
        if (phase not in ("prepare", "swapping", "committed") or not isinstance(nonce, str)
                or not re.fullmatch(r"[a-z0-9]+-[a-f0-9]{24}", nonce) or not isinstance(state.get("items"), list)):
            raise ValueError(_INVALID)
    elif op == "undo-update":
        if phase not in ("program", "applying"):
            raise ValueError(_INVALID)
    elif op == "update":
        # Plain data migration has no package. A program update goes through
        # the same 'migrating' phase with its original package recorded.
        if phase in ("applying", "dependencies", "verifying", "rolling-back"):
            use_archive = True
        elif phase == "migrating":
            use_archive = "packageRoot" in state
            if not use_archive:
                # Refuse downgrade of a package update with a missing packageRoot.
                data, program_signature = _backup_program(root, state)
                _required_path(data, "packageRoot")
                if (data.get("dataMigration") is not True or "from" not in data or "to" not in data
                        or data["from"] != data["to"] or any(data.get(k) != [] for k in ("files", "created", "modules"))):
                    raise ValueError(_INVALID)
        elif phase not in ("preparing", "committed"):
            raise ValueError(_INVALID)
    else:
        raise ValueError(_INVALID)
    if use_archive:
        _required_path(state, "packageRoot")
    else:
        try:
            inspect_path(root, "tools/lu-update.js")
        except (ValueError, OSError) as exc:
            raise ValueError(_RUNTIME) from exc
    ticket = Interruption(op, phase, use_archive, root_id, state_id, hashlib.sha256(raw).hexdigest(), program_signature)
    return ticket, state


def read_interruption(root):
    try:
        return _interruption(root)[0]
    except (OSError, RecursionError, ValueError) as error:
        if str(error) in (_INVALID, _OLD, _RUNTIME):
            raise
        raise ValueError(_INVALID) from error


def verify_interruption(root, release, archive_sha256, reviewed, candidate, expected=None):
    try:
        ticket, state = _interruption(root)
        if expected is not None and ticket != expected:
            raise ValueError(_CHANGED)
        if not ticket.needs_archive:
            if release is not None:
                raise ValueError(_OTHER)
            return _optional_claim(root, state) if ticket.operation == "update" else None
        if release is None:
            raise ValueError(_PICK)
        original = _required_path(state, "packageRoot")
        file = _directory(False) / (_identifier(root, original) + ".json")
        content, info = _read(file, 4096)
        claim = Review(file, content, info)
        if _object(content).get("key") != _identifier(root, original):
            raise ValueError(_INVALID)
        if content != _record(root, original, archive_sha256, reviewed):
            raise ValueError(_WRONG)
        data, _ = _backup_program(root, state)
        target = data.get("to")
        if (data.get("dataMigration") is True
                or _required_path(data, "packageRoot") != original or not isinstance(target, dict)
                or type(target.get("bundle")) is not int or target["bundle"] != candidate.bundle
                or target.get("commit") != candidate.commit or target.get("luRelease") != candidate.lu
                or target.get("evejsVersion") != candidate.evejs
                or type(target.get("worldDataLevel")) is not int
                or target["worldDataLevel"] != candidate.world_data_level):
            raise ValueError(_INVALID)
        if not claim.unchanged() or read_interruption(root) != ticket:
            raise ValueError(_INVALID)
        return claim
    except (OSError, RecursionError, ValueError) as error:
        if isinstance(error, ValueError) and str(error) in (_WRONG, _OTHER, _INVALID, _PICK, _OLD, _CHANGED, _RUNTIME):
            raise
        raise ValueError(_INVALID) from error
