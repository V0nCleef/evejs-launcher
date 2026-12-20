"""Private settings staging. Never reuse a previous launch's contents."""
from pathlib import Path
import ctypes
import errno
import hashlib
import json
import os
import re
import stat
import sys
import time
import uuid

_PREFIX = ".lu-public-import-v2-"
_MAX = 32 * 1024 * 1024
_LIMIT = 1024 * 1024 * 1024
_JOURNAL = "private-copy.v2"


def _require(ok):
    if not ok:
        raise ValueError("The private import folder or its contents changed.")


def _identity(path, directory=True):
    st = path.lstat()
    _require(st.st_ino and not getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    _require(stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
    if os.name == "posix" and not directory:
        _require(st.st_uid == os.geteuid())
    return [st.st_dev, st.st_ino]


def _parents(path):
    return [_identity(p) for p in (*reversed(path.parents), path)]


def _missing(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


def _signature(path):
    if stat.S_ISDIR(path.lstat().st_mode):
        return _identity(path)
    ident = _identity(path, False)
    _require(path.lstat().st_size <= _MAX)
    with path.open("rb") as f:
        _require(os.fstat(f.fileno()).st_ino == ident[1])
        data = f.read(_MAX + 1)
    _require(len(data) <= _MAX and _identity(path, False) == ident)
    return ident + [len(data), hashlib.sha256(data).hexdigest()]


def _tree(folder, entries, *, remove=False, resuming=False, before_remove=None):
    # Enumerate physical children. Never use a filename read from disk as a path.
    pending = [folder]
    found = []
    size = 0
    while pending:
        path = pending.pop()
        key = path.relative_to(folder).as_posix()
        sig = _signature(path)
        _require(entries.get(key) == sig)
        found.append((path, sig))
        if len(sig) == 2:
            with os.scandir(path) as children:
                for child in children:
                    pending.append(Path(child.path))
                    _require(len(pending) + len(found) <= len(entries))
        else:
            size += sig[2]
            _require(size <= _LIMIT + 2 * _MAX)
    _require(resuming or len(found) == len(entries))
    if remove:
        if before_remove:
            before_remove()
        parents = _parents(folder)
        for path, sig in reversed(found):
            _require(_parents(folder) == parents)
            parent = folder
            for name in path.relative_to(folder).parts[:-1]:
                parent /= name
                _require(_identity(parent) == entries[parent.relative_to(folder).as_posix()])
            _require(_signature(path) == sig)
            if len(sig) == 2:
                path.rmdir()
            else:
                path.unlink()


def _move_new(source, target, parents):
    if sys.platform == "win32":
        source.rename(target)
        return
    move = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if not sys.platform.startswith("linux") or move is None:
        raise OSError(errno.ENOTSUP, "No safe directory publication here.")
    move.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    move.restype = ctypes.c_int
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    dest = os.open(target.parent, flags)
    try:
        origin = os.open(source.parent.name, flags, dir_fd=dest)
        try:
            _require([[s.st_dev, s.st_ino] for s in (os.fstat(dest), os.fstat(origin))] == parents[-2:])
            if move(origin, os.fsencode(source.name), dest, os.fsencode(target.name), 1):
                code = ctypes.get_errno()
                raise OSError(code, os.strerror(code), str(target))
        finally:
            os.close(origin)
    finally:
        os.close(dest)


def _lock(f):
    f.seek(0)
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _line(item):
    return (json.dumps(item, separators=(",", ":")) + "\n").encode("ascii")


class Stage:
    def __init__(self, target, *, prior=None):
        self.target = target
        _require(target.is_absolute())
        self.root = prior or target.parent / (_PREFIX + uuid.uuid4().hex)
        self.folder = self.root / "ready"
        self.log = self.root / _JOURNAL
        self.entries = {}
        self.retiring = False
        self.record = bytearray()
        _parents(target.parent)
        if prior is None:
            self.root.mkdir(mode=0o700)
        self.parents = _parents(self.root)
        if os.name == "posix":
            st = self.root.lstat()
            _require(st.st_uid == os.geteuid() and not st.st_mode & 0o077)
        if prior is not None:
            _identity(self.log, False)
        self.file = self.log.open("x+b" if prior is None else "r+b")
        try:
            _lock(self.file)
            self.log_id = _identity(self.log, False)
            head = ["lu-private-copy/2", self.root.name, target.name, self.parents, self.log_id]
            if prior is None:
                self._append(head)
                self.folder.mkdir(mode=0o700)
                self._own(self.folder, _identity(self.folder))
            else:
                self.file.seek(0)
                data = self.file.read(_MAX + 1)
                _require(len(data) <= _MAX and data.endswith(b"\n"))
                lines = data.splitlines()
                _require(lines and lines[0] == _line(head).rstrip())
                self.record.extend(data)
                for line in lines[1:]:
                    _require(not self.retiring)
                    if line == _line(["retire"]).rstrip():
                        self.retiring = True
                        continue
                    key, sig = json.loads(line)
                    _require(key not in self.entries and _line([key, sig]).rstrip() == line)
                    self.entries[key] = sig
        except BaseException:
            self.file.close()
            raise

    def _append(self, item):
        data = _line(item)
        _require(len(self.record) + len(data) <= _MAX)
        self.file.seek(0, 2)
        _require(self.file.write(data) == len(data))
        self.file.flush()
        self.record.extend(data)

    def _own(self, path, sig):
        key = path.relative_to(self.folder).as_posix()
        _require(key not in self.entries)
        self._append([key, sig])
        self.entries[key] = sig

    def put(self, path, data):
        _require(len(data) <= _MAX and _parents(self.root) == self.parents)
        current = self.folder
        _require(_identity(current) == self.entries["."])
        for name in path.relative_to(self.folder).parts[:-1]:
            _require(name not in (".", ".."))
            current /= name
            if _missing(current):
                current.mkdir(mode=0o700)
                self._own(current, _identity(current))
            _require(_identity(current) == self.entries.get(current.relative_to(self.folder).as_posix()))
        with path.open("xb") as f:
            self._own(path, _identity(path, False) + [len(data), hashlib.sha256(data).hexdigest()])
            _require(f.write(data) == len(data))

    def _verify(self):
        _require(_parents(self.root) == self.parents and _identity(self.log, False) == self.log_id)
        self.file.seek(0)
        _require(self.file.read(len(self.record) + 1) == self.record)
        _require(set(os.listdir(self.root)) <= {_JOURNAL, "ready"})

    def publish(self):
        _require(not self.retiring)
        for delay in (0, .025, .05, .1, .2):
            if delay:
                time.sleep(delay)
            self._verify()
            _tree(self.folder, self.entries)
            _require(_missing(self.target))
            try:
                _move_new(self.folder, self.target, self.parents)
            except OSError as exc:
                transient = (getattr(exc, "winerror", None) in {5, 32, 33} if sys.platform == "win32"
                             else exc.errno in {errno.EBUSY, errno.ETXTBSY})
                if delay == .2 or not transient:
                    raise
            else:
                return

    def undo_client_copy(self):
        _require(_parents(self.target.parent) == self.parents[:-1])
        _tree(self.target, self.entries, remove=True)

    def close(self):
        try:
            self.discard()
        except (OSError, ValueError):
            # A locked staging path can be retried on restart. A changed tree
            # must stay untouched and a published copy must stay committed.
            pass

    def discard(self):
        def begin_retirement():
            # Only permit missing entries after verifying the complete tree
            # and recording deletion intent. A held file can outlive a launch.
            if not self.retiring:
                self._append(["retire"])
                self.retiring = True

        try:
            self._verify()
            if not _missing(self.folder):
                _tree(self.folder, self.entries, remove=True, resuming=self.retiring,
                      before_remove=begin_retirement)
            self._verify()
        finally:
            self.file.close()
        _require(_parents(self.root) == self.parents and _identity(self.log, False) == self.log_id)
        self.log.unlink()
        self.root.rmdir()


def retire_previous(target):
    """Only retire intact, inactive staging. Never adopt it or delete a destination."""
    if not target.is_absolute() or _missing(target.parent):
        return
    _parents(target.parent)
    with os.scandir(target.parent) as siblings:
        for item in siblings:
            if not re.fullmatch(_PREFIX + "[0-9a-f]{32}", item.name):
                continue
            try:
                Stage(target, prior=Path(item.path)).discard()
            except (OSError, ValueError, TypeError, RecursionError):
                # Old formats, active writers, incomplete records and changed files
                # are not ours to delete. None is ever used as launcher input.
                continue
