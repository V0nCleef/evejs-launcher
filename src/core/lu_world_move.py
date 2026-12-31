"""Move a stopped Native backup into a new LU installation using its own importer."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat

from .living_universe import inspect_path
from .lu_archive_review import _identity
from .lu_compatibility import needs_move
from .lu_installation import resolve_linux_parent
from .path_identity import entry_info
from .lu_world_update import (
    LUWorldUpdater, RECOVERY_STATE, WorldUpdateError, _installed_tool,
    read_world_version, recovery_pending,
)
from .mod_lifecycle_lock import acquire_mod_lifecycle_lease
from .public_install import BOOK

GAME = "_local/gameStore/gamestore.sqlite"
_CHANGED = "The world, market or migration files changed. Check both folders and preview again."


@dataclass(frozen=True)
class MovePlan:
    source: Path
    target: Path
    report: str
    resume: bool
    verify_only: bool


def _signature(root, names):
    """Bind the preview to the two stores, including any pending SQLite writes."""
    rows = [_identity(root), read_world_version(root)]
    for name in names:
        path = root / name
        if not os.path.lexists(path):
            rows.append(None)
            continue
        file = inspect_path(root, name)
        info = entry_info(file)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Choose a separate backup with ordinary, unlinked database files.")
        with file.open('rb') as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())):
                raise ValueError(_CHANGED)
            digest = hashlib.file_digest(stream, "sha256").digest()
        after = entry_info(file)
        if not os.path.samestat(info, after) or info.st_mtime_ns != after.st_mtime_ns:
            raise ValueError(_CHANGED)
        rows.append((info.st_dev, info.st_ino, digest))
    return tuple(rows)


_FILES = tuple(db + ext for db in (GAME, BOOK) for ext in ("", "-wal", "-journal")) + (
    "config/xeve.json", "evejs.config.x-eve.json", "evejs.config.x-eve.local.json",
    "externalservices/market-server/config/market-server.local.toml",
    RECOVERY_STATE,
)


def _result(raw):
    try:
        doc = json.loads(raw)
    except ValueError:
        return {}
    return doc if isinstance(doc, dict) else {}


def _report(doc):
    def entries(field):
        value = doc.get(field)
        return value if isinstance(value, list) else ()
    lines = [text for field in ("lines", "warnings") for text in entries(field) if isinstance(text, str)]
    for issue in entries("refusals"):
        if isinstance(issue, dict):
            lines.extend(str(issue[k]) for k in ("message", "next") if issue.get(k))
    return "\n".join(lines)


def _verify(root, level):
    if recovery_pending(root):
        raise ValueError("LU still has an unfinished migration. Keep both folders and resume the move.")
    for name in (GAME, BOOK):
        path = inspect_path(root, name)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if db.execute("PRAGMA quick_check(1)").fetchall() != [("ok",)]:
                raise ValueError(f"LU could not verify {name}. Keep both folders and do not start Game.")
            if name == GAME and db.execute("SELECT id,level FROM _lu_world_level").fetchall() != [(1, level)]:
                raise ValueError("The save did not reach the new LU data level. Keep both folders.")


class NativeWorldMove:
    def __init__(self, target):
        self.updater = LUWorldUpdater(Path(target), "native")
        self.target = self.updater.root
        self._approval = None

    def _inspect(self, source):
        target = self.target
        if _identity(source) == _identity(target) or source in target.parents or target in source.parents:
            raise ValueError("Choose two separate server folders. Neither can be inside the other.")
        for root in (source, target):
            if os.path.lexists(root / "compose.lu-public.json"):
                raise ValueError("For Docker use Update or roll back world. Your data lives in a volume.")
        if recovery_pending(source):
            raise ValueError("Recover the interrupted operation in the old world before copying it.")
        if not needs_move(read_world_version(source), read_world_version(target)):
            raise ValueError("Choose a Native LU 1.0.2 backup and a fresh LU 1.0.3 installation.")
        for name in (GAME, BOOK):
            inspect_path(source, name)
        inspect_path(target, "tools/lu-update/moveWorld.js")
        self.updater._check_update_receipt()
        return _signature(source, _FILES), _signature(target, _FILES), _installed_tool(target)

    def _invoke(self, source, preview):
        try:
            out = self.updater._run(self.target, "move-world", "--from", str(source),
                                    "--dry-run" if preview else "--yes", "--json")
        except WorldUpdateError as error:
            doc = _result(error.report)
            issues = doc.get("refusals")
            # Only the vendor can establish whether this journal belongs to this source.
            if (preview and recovery_pending(self.target) and isinstance(issues, list)
                    and len(issues) == 1 and isinstance(issues[0], dict)
                    and issues[0].get("code") == "MOVE_UNFINISHED"):
                return "resume", "LU found an interrupted move from this backup. Resume it in the same folder."
            raise WorldUpdateError(error.code, _report(doc) or error.report) from error
        doc = _result(out)
        action = doc.get("action")
        expected = ("planned", "already-moved") if preview else ("moved", "already-moved")
        if doc.get("ok") is not True or action not in expected or doc.get("refusals"):
            raise ValueError(_report(doc) or "The LU tool did not confirm the requested migration step.")
        return action, _report(doc)

    def preview(self, folder):
        self._approval = None
        source = resolve_linux_parent(Path(folder))
        _identity(self.target)
        with acquire_mod_lifecycle_lease(self.target):
            before = self._inspect(source)
            action, detail = self._invoke(source, True)
            if before != self._inspect(source):
                raise ValueError(_CHANGED)
            plan = MovePlan(source, self.target, detail, action == "resume", action == "already-moved")
            self._approval = (plan, before)
            return plan

    def apply(self, plan):
        approval, self._approval = self._approval, None
        if not approval or approval[0] is not plan or self.target != plan.target:
            raise ValueError(_CHANGED)
        _identity(self.target)
        with acquire_mod_lifecycle_lease(self.target):
            before = self._inspect(plan.source)
            if before != approval[1]:
                raise ValueError(_CHANGED)
        # LU takes its own exclusive run lock and checks for active writers.
        # Its backup copies _local, including our lease file. Holding that byte
        # lock across the vendor backup makes Windows CopyFile fail with EBUSY.
        if plan.verify_only:
            report = plan.report
        else:
            _, report = self._invoke(plan.source, False)
        if (before[0] != _signature(plan.source, _FILES)
                or before[1][1] != read_world_version(self.target)):
            raise ValueError(_CHANGED)
        _verify(self.target, before[1][1].world_data_level)
        return report
