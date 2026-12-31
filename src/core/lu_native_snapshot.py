"""An offline, disposable input for LU's move-world command.

Only the old layout read by LU 1.0.3 is copied. Never open the original
SQLite files through SQLite, even read-only (it can create a WAL index).
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile

from .lu_archive_review import _identity
from .lu_install_artifact import InstallArtifact, _fingerprint
from .lu_installation import _cancelled
from .lu_world_move import GAME, BOOK
from .lu_world_update import recovery_pending
from .path_identity import entry_info

# tools/lu-update/moveWorld.js checks the old server layout, then reads
# SETTINGS, TREES and the Game and Market stores. Never copy old executables,
# credentials, settings for the launcher itself or regenerated static data.
_REQUIRED = ("server/index.js", "StartServer.bat", "server/src/_secondary/luWriterStartGuard.js",
             "tools/Updater/update-policy.json", "config/version.json",
             "config/lu-version.json", GAME, BOOK)
_OPTIONAL = ("package.json", "_local/lu-update/world-move.json",
             "config/xeve.json", "evejs.config.x-eve.json", "evejs.config.x-eve.local.json",
             "externalservices/market-server/config/market-server.local.toml") + tuple(
                 db + suffix for db in (GAME, BOOK) for suffix in ("-wal", "-shm", "-journal"))
_TREES = ("_local/gameStore/images", "_local/images", "_local/chat", "_local/skinr",
          "server/src/_secondary/image/generated/Character",
          "server/src/_secondary/image/generated/Alliance", "server/src/_secondary/data/chat")
_CHANGED = "The original world changed during the update. Keep both services stopped and try again."
_UNSAFE = "The world backup requires ordinary, unlinked files and folders."


def _info(path):
    info = entry_info(path)
    if (getattr(info, "st_file_attributes", 0) & 0x400 or not info.st_ino or
            not (stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1))):
        raise ValueError(_UNSAFE)
    return info


def _scan(root, cancel):
    _identity(root)
    if os.path.lexists(root / "_backup/lu-data/.run.lock"):
        raise ValueError("This playthrough is still locked. Stop Game and Market before updating it.")
    if recovery_pending(root):
        raise ValueError("Recover the interrupted LU update before moving this world.")
    result = {}
    for rel in (*_REQUIRED, *_OPTIONAL, *_TREES):
        _cancelled(cancel)
        current = root
        try:
            for part in Path(rel).parts:
                current /= part
                info = _info(current)
        except FileNotFoundError:
            if rel in _REQUIRED:
                raise ValueError(f"The original LU folder is missing {rel}.") from None
            continue
        if stat.S_ISDIR(info.st_mode) != (rel in _TREES):
            raise ValueError(_UNSAFE)
        if rel.endswith("-journal") and info.st_size:
            raise ValueError("A database has an unfinished journal. Start and stop the old playthrough cleanly first.")
        stack = [(current, info)]
        while stack:
            _cancelled(cancel)
            path, info = stack.pop()
            result[path.relative_to(root)] = _fingerprint(info)
            if stat.S_ISDIR(info.st_mode):
                stack.extend((child, _info(child)) for child in path.iterdir())
    return result


def _copy_file(src, dest, expected, cancel, account, owned):
    if _fingerprint(_info(src)) != expected:
        raise ValueError(_CHANGED)
    digest = hashlib.sha256()
    created = None
    try:
        with src.open("rb") as reader, dest.open("xb") as writer:
            created = os.fstat(writer.fileno())
            # Windows stat can infer execute bits from a .bat suffix while
            # fstat has no filename. Bind the handle by ID, size and mtime.
            opened = _fingerprint(os.fstat(reader.fileno()))
            if opened[:2] != expected[:2] or opened[3:] != expected[3:]:
                raise ValueError(_CHANGED)
            remaining = expected[3]
            while remaining:
                _cancelled(cancel)
                block = reader.read(min(remaining, 1024 * 1024))
                if not block:
                    raise ValueError(_CHANGED)
                writer.write(block)
                digest.update(block)
                account(len(block))
                remaining -= len(block)
            if reader.read(1):
                raise ValueError(_CHANGED)
    finally:
        # Never adopt a file inserted between mkdir and exclusive creation.
        if created is not None:
            written = _info(dest)
            if not os.path.samestat(created, written):
                raise ValueError(_CHANGED)
            owned.entries[dest.relative_to(owned.path)] = _fingerprint(written)
    with dest.open("rb") as reader:
        if hashlib.file_digest(reader, "sha256").digest() != digest.digest():
            raise ValueError("The temporary world backup failed verification. The original was kept.")


def check_space(root, cancel, *, scanned=None):
    # LU 1.0.3 moveWorld.js reserves 3.4 times the imported data plus 2.2
    # times its own inventory. The launcher's offline copy coexists with both.
    # Reserve 3 GiB for the prepared seed and tables, another 1 GiB for disk
    # activity between preview and apply, and extra setup room before staging.
    # LU still checks its exact inventory on both preview and apply.
    files = _scan(root, cancel) if scanned is None else scanned
    total = sum(st[3] for st in files.values() if stat.S_ISREG(st[2]))
    gib = 1024**3
    needed = (total * 44 + 9) // 10 + (6 if scanned is None else 4) * gib
    free = shutil.disk_usage(root.parent).free
    if free < needed:
        raise ValueError(f"Free up space on {root.anchor} before moving this playthrough. "
                         f"Allow about {needed / gib:.1f} GiB for the backup and transfer. "
                         f"{free / gib:.1f} GiB is available. The original world was kept.")
    return total


@contextmanager
def backup(root: Path, target: Path, progress, cancel):
    """Yield the checked copy. Keep interrupted vendor recovery inputs together."""
    progress("Checking Game, Market, portraits and settings for the backup…")
    old_id = _identity(root)
    files = _scan(root, cancel)
    total = check_space(root, cancel, scanned=files)
    scratch = Path(tempfile.mkdtemp(prefix=".lu-copy-", dir=root.parent))
    owned = InstallArtifact.capture(scratch, scratch)
    copied = last = 0

    def account(count):
        nonlocal copied, last
        copied += count
        if copied - last >= 128 * 1024**2 or copied == total:
            progress(f"Backing up Game and Market… {copied // 1024**2:,} / {total // 1024**2:,} MiB")
            last = copied

    def check_origin():
        if old_id != _identity(root) or _scan(root, cancel) != files:
            raise ValueError(_CHANGED)

    try:
        for rel, expected in files.items():
            _cancelled(cancel)
            dest = scratch / rel
            for directory in reversed(dest.parents):
                if directory.is_relative_to(scratch) and directory.relative_to(scratch) not in owned.entries:
                    directory.mkdir(mode=0o700)
                    owned.entries[directory.relative_to(scratch)] = _fingerprint(_info(directory))
            if stat.S_ISDIR(expected[2]):
                dest.mkdir(mode=0o700)
                owned.entries[rel] = _fingerprint(_info(dest))
            else:
                _copy_file(root / rel, dest, expected, cancel, account, owned)
        if InstallArtifact.capture(scratch, scratch) != owned:
            raise ValueError("The temporary backup changed. Keep the original playthrough stopped.")
        check_origin()
        yield scratch
        check_origin()
    finally:
        if recovery_pending(target):
            progress(f"LU needs the temporary copy for recovery. Keep {scratch}")
        else:
            try:
                owned.remove()
            except (OSError, ValueError):
                progress(f"The temporary copy changed. It was kept at {scratch}")
