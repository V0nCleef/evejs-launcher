"""Temporary LU review files. Only the creating dialog can retire this workspace."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat
import tempfile

from .lu_install_artifact import _fingerprint, _redirected
from .lu_installation import RECEIPT_FILE, resolve_linux_parent


_CHANGED = "The temporary update folder changed. Check the files before removing anything."


def _identity(path):
    item = path.lstat()
    if (_redirected(item) or not item.st_ino or
            not (stat.S_ISDIR(item.st_mode) or stat.S_ISREG(item.st_mode) and item.st_nlink == 1)):
        raise ValueError(_CHANGED)
    return _fingerprint(item)


def _file_hash(path, expected):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        # Windows infers executable bits from a filename, but not a handle.
        if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                or (opened.st_dev, opened.st_ino) != expected[:2]
                or (opened.st_size, opened.st_mtime_ns) != expected[3:]):
            raise ValueError(_CHANGED)
        left = opened.st_size
        while left:
            chunk = stream.read(min(left, 512 * 1024))
            if not chunk:
                raise ValueError(_CHANGED)
            digest.update(chunk)
            left -= len(chunk)
        if stream.read(1) or _identity(path) != expected:
            raise ValueError(_CHANGED)
    return digest.hexdigest()


class ReviewWorkspace:
    """Track only newly created files supplied by the downloader and extractor.

    Never adopt files from a previous session or take ownership by scanning an
    existing folder at cleanup time. Keep unrecognized and interrupted work.
    """

    def __init__(self, *, docker_parent=None):
        self.docker = docker_parent is not None
        self.transferred = False
        name = ".lu-review-" if self.docker else "lu-up-"
        self.path = resolve_linux_parent(Path(tempfile.mkdtemp(prefix=name, dir=docker_parent)))
        self.release = self.path / "release"
        self._parents = {p: _identity(p) for p in reversed(self.path.parents)}
        self._entries = {self.path: _identity(self.path)}
        self._hashes = {}
        self._children = {self.path: set()}
        self._check()

    def _record(self, path, expected, digest=None):
        if (path.parent not in self._children or path in self._entries
                or path.name in ("", ".", "..") or _identity(path) != expected
                or expected[0] != self._entries[self.path][0]):
            raise ValueError(_CHANGED)
        if stat.S_ISDIR(expected[2]):
            self._children[path] = set()
        else:
            actual = _file_hash(path, expected)
            if digest is not None and digest != actual:
                raise ValueError(_CHANGED)
            self._hashes[path] = actual
        self._children[path.parent].add(path.name)
        self._entries[path] = expected

    def downloaded(self, archive, offer):
        offer.check_offer()
        if archive != self.path / offer.name:
            raise ValueError(_CHANGED)
        self._check_root()
        digest = offer.digest.removeprefix("sha256:")
        checksum = archive.with_name(archive.name + ".sha256")
        metadata = _identity(archive)
        check = _identity(checksum)
        body = f"{digest}  {offer.name}{os.linesep}".encode("ascii")
        if (not stat.S_ISREG(metadata[2]) or metadata[3] != offer.size
                or not stat.S_ISREG(check[2]) or check[3] != len(body)):
            raise ValueError(_CHANGED)
        self._record(archive, metadata, digest)
        self._record(checksum, check, hashlib.sha256(body).hexdigest())
        self._check()

    def created(self, artifact):
        # The extractor captured these exact identities before publication.
        self._check_root()
        if artifact.path != self.release or artifact.shared_assets:
            raise ValueError(_CHANGED)
        for relative, expected in sorted(artifact.entries.items()):
            self._record(self.release / relative, expected)
        # The producer's own extraction scratch is still beside release
        # during this callback. It must be gone before retirement.
        self._check(publishing=True)

    def _check_root(self):
        for parent, identity in self._parents.items():
            if _identity(parent) != identity:
                raise ValueError(_CHANGED)
        if _identity(self.path) != self._entries[self.path]:
            raise ValueError(_CHANGED)

    def _check(self, *, retiring=False, publishing=False):
        self._check_root()
        # A Native stage intentionally drops its install receipt. A completed
        # Docker handoff moves all members, leaving the same empty release dir.
        moved = False
        for path, names in self._children.items():
            if publishing and path == self.path:
                continue
            if _identity(path) != self._entries[path]:
                raise ValueError(_CHANGED)
            with os.scandir(path) as listing:
                found = {item.name for item in listing}
            if retiring and path == self.release:
                if self.docker and self.transferred and not found:
                    moved = True
                    break
                if not self.docker and RECEIPT_FILE not in found:
                    names = names - {RECEIPT_FILE}
            if found != names:
                raise ValueError(_CHANGED)
        return moved

    def remove(self):
        moved = self._check(retiring=True)
        files = []
        folders = []
        for path, expected in self._entries.items():
            if moved and self.release in path.parents:
                continue
            if (not self.docker and path == self.release / RECEIPT_FILE
                    and not os.path.lexists(path)):
                continue
            if _identity(path) != expected:
                raise ValueError(_CHANGED)
            if path in self._children:
                folders.append(path)
            else:
                if _file_hash(path, expected) != self._hashes[path]:
                    raise ValueError(_CHANGED)
                files.append(path)

        # No recursive deletion. Even late additions cannot become targets.
        self._check(retiring=True)
        for path in (*files, *reversed(folders)):
            for parent in path.parents:
                if parent not in self._entries:
                    break
                if _identity(parent) != self._entries[parent]:
                    raise ValueError(_CHANGED)
            if _identity(path) != self._entries[path]:
                raise ValueError(_CHANGED)
            if path in self._children:
                path.rmdir()
            else:
                path.unlink()
