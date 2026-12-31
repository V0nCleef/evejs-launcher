"""Read the stopped Game through a private, independently indexed SQLite copy."""
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile
from time import monotonic

from .path_identity import entry_info

_SECONDS = 20
_BLOCK = 1024 * 1024
_DISK_BYTES_PER_SECOND = 16 * _BLOCK
_MAX_DISK_SECONDS = 20 * 60


class SnapshotTimeout(ValueError):
    """A slow private copy is distinct from a missing or invalid store."""


class _Budget:
    """One absolute deadline for the copy, checksum, private read and recheck."""
    def __init__(self, cancelled):
        self.base = self.limit = monotonic() + _SECONDS
        self.cancelled = cancelled

    def include_files(self, database_size, log_size):
        # Account for the source read, private write and second source read.
        # The WAL also needs an independent pass over its committed frames.
        # Base the limit on the start time, never on the latest progress.
        self()
        traffic = 3 * database_size + 4 * log_size
        self.limit = self.base + min(_MAX_DISK_SECONDS, traffic / _DISK_BYTES_PER_SECOND)

    def __call__(self):
        _wal_check(self.cancelled is None or not self.cancelled())
        if monotonic() >= self.limit:
            raise SnapshotTimeout("The private database check exceeded its time limit.")


def budget(cancelled):
    return _Budget(cancelled)


def _stamp(info, folder=False):
    _wal_check(info.st_ino and not getattr(info, "st_file_attributes", 0) & 0x400)
    if folder:
        _wal_check(stat.S_ISDIR(info.st_mode))
        return info.st_dev, info.st_ino
    _wal_check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 <= info.st_size <= 0x7fffffffffffffff)
    # CPython 3.12 exposes change time via fstat() and creation time via
    # lstat() on Windows. The explicit birth time is consistent on both.
    clock = getattr(info, "st_birthtime_ns", info.st_ctime_ns) if os.name == "nt" else info.st_ctime_ns
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, clock, info.st_mode)


def _parents(path):
    _wal_check(path.is_absolute() and ".." not in path.parts)
    return tuple(_stamp(entry_info(folder), True) for folder in reversed(path.parents))


def _maybe(path):
    try:
        info = entry_info(path)
    except FileNotFoundError:
        return None
    return _stamp(info)


class StoreInUse(ValueError):
    """The stopped-store path must never be used on an open SQLite writer."""


def _unlocked(fd):
    if os.name == "posix":
        import fcntl
        # Ask the kernel about conflicting locks without acquiring SQLite's
        # byte range or writing to its index. Same ABI as the volume verifier.
        _wal_check(sys.platform == "linux" and os.uname().machine == "x86_64")
        shape = "@hhqqi4x"
        request = struct.pack(shape, fcntl.F_WRLCK, os.SEEK_SET, 0, 0, 0)
        if struct.unpack(shape, fcntl.fcntl(fd, fcntl.F_GETLK, request))[0] != fcntl.F_UNLCK:
            raise StoreInUse


@contextmanager
def stopped_store(path):
    """Hold read handles during review. Never open a world for write."""
    # Closing any descriptor for a SQLite file on Linux can release the
    # process's other POSIX locks. Check our own open file IDs first. F_GETLK
    # alone only reports locks held by *other* processes.
    if sys.platform == "linux":
        ids = {identity[:2] for suffix in ("", "-wal", "-shm", "-journal")
               if (identity := _maybe(Path(str(path) + suffix)))}
        for entry in os.listdir("/proc/self/fd"):
            try:
                current = os.fstat(int(entry))
            except OSError:
                continue  # The descriptor was closed during enumeration.
            if (current.st_dev, current.st_ino) in ids:
                raise StoreInUse
    with ExitStack() as stack:
        handles = []
        for suffix in ("", "-wal", "-shm", "-journal"):
            member = Path(str(path) + suffix)
            stamp = _maybe(member)
            if stamp is None:
                _wal_check(suffix != "")
                continue
            if os.name == "nt":
                import ctypes
                from ctypes import wintypes as w
                kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                create = kernel.CreateFileW
                create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
                create.restype = w.HANDLE
                close = kernel.CloseHandle
                close.argtypes = [w.HANDLE]
                close.restype = w.BOOL
                # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING, OPEN_REPARSE_POINT.
                handle = create(str(member), 0x80000000, 1, None, 3, 0x00200000, None)
                if handle == w.HANDLE(-1).value:
                    error = ctypes.get_last_error()
                    if error in (32, 33):
                        raise StoreInUse
                    raise ctypes.WinError(error)
                stack.callback(close, handle)
            else:
                stream = stack.enter_context(_open(member, stamp))
                _unlocked(stream.fileno())
                handles.append(stream)
            _wal_check(_maybe(member) == stamp)
        yield
        for stream in handles:
            _unlocked(stream.fileno())


def _open(path, stamp):
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    # A Linux read on a writable mount can otherwise update the access time.
    if os.name == "posix":
        flags |= os.O_NONBLOCK
    try:
        fd = os.open(path, flags | getattr(os, "O_NOATIME", 0))
    except PermissionError:
        if not getattr(os, "O_NOATIME", 0):
            raise
        fd = os.open(path, flags)
    f = os.fdopen(fd, "rb")
    try:
        _wal_check(_stamp(os.fstat(f.fileno())) == stamp)
        return f
    except BaseException:
        f.close()
        raise


def read_config(path):
    parents = _parents(path)
    stamp = _stamp(entry_info(path))
    _wal_check(stamp[2] <= 65536)
    with _open(path, stamp) as f:
        data = f.read(65537)
        _wal_check(len(data) == stamp[2] and _stamp(os.fstat(f.fileno())) == stamp)
    _wal_check(_parents(path) == parents and _stamp(entry_info(path)) == stamp)
    return (stamp, sha256(data).digest(), parents), data


def _stream(source, stamp, target, poll):
    source.seek(0)
    h = sha256()
    remaining = stamp[2]
    while remaining:
        poll()
        data = source.read(min(_BLOCK, remaining))
        _wal_check(data)
        remaining -= len(data)
        h.update(data)
        if target is not None:
            _wal_check(target.write(data) == len(data))
    _wal_check(not source.read(1) and _stamp(os.fstat(source.fileno())) == stamp)
    return h.digest()


@contextmanager
def snapshot(path, poll, *, app_id=0x45564744):
    """No SQLite connection to any Game source. Never copy or adopt a live index."""
    poll()
    family = tuple(Path(str(path)+suffix) for suffix in ("", "-wal", "-shm", "-journal"))
    def stamp():
        return _parents(path), tuple(_maybe(p) for p in family)
    folders, markers = stamp()
    main, wal, shm, journal = markers
    _wal_check(main and main[2] >= 512 and (not journal or not journal[2]))
    has_wal = bool(wal and wal[2])
    with ExitStack() as stack:
        streams = [stack.enter_context(_open(p, item)) if item else None for p,item in zip(family, markers)]
        header = streams[0].read(100)
        _wal_check(header[:16] == b"SQLite format 3\0" and int.from_bytes(header[68:72], 'big') == app_id)
        page_size = int.from_bytes(header[16:18], "big")
        if page_size == 1:
            page_size = 65536
        _wal_check(512 <= page_size <= 65536 and not page_size & (page_size-1) and main[2] % page_size == 0)
        if has_wal:
            _wal_check(header[18:20] == b"\x02\x02")
        elif shm and shm[2]:
            _wal_check(wal is not None and shm[2] == 32768)
            check_idle_index(streams[2].read(100), header)
        base = Path(tempfile.gettempdir())
        _parents(base/"test")
        _wal_check(base != path.parent and path.parent not in base.parents)
        free = shutil.disk_usage(base).free
        wal_size = wal[2] if has_wal else 0
        if isinstance(poll, _Budget):
            poll.include_files(main[2], wal_size)
        # The private index needs one 32 KiB block per ~4k frames.
        needed = main[2] + wal_size + 32768*(2+wal_size//((page_size+24)*4096))
        _wal_check(needed + (16 << 20) <= free)
        scratch = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="lu-read-",dir=base)))
        clone = scratch/"game.sqlite"
        _parents(clone)
        hashes = []
        for i,(source,item) in enumerate(zip(streams,markers)):
            if not item:
                hashes.append(None)
            elif i == 0 or i == 1 and has_wal:
                with Path(str(clone)+("", "-wal")[i]).open("xb") as target:
                    hashes.append(_stream(source,item,target,poll))
            else:
                hashes.append(_stream(source,item,None,poll))
        committed = None
        if has_wal:
            head = None
            if shm and shm[2]:
                _wal_check(shm[2] >= 32768 and shm[2] % 32768 == 0)
                streams[2].seek(0)
                head = streams[2].read(100)
            with Path(str(clone)+"-wal").open("rb") as f:
                committed = wal_committed(f,wal_size,page_size,poll,index_header=head)
        poll()
        _wal_check(stamp() == (folders, markers))
        try:
            yield clone, (folders, markers, tuple(hashes)), page_size, committed
        except sqlite3.OperationalError as error:
            # SQLite translates exceptions in the progress callback into
            # SQLITE_INTERRUPT. Recover the reason if the check timed out.
            if isinstance(poll, _Budget) and getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_INTERRUPT:
                poll()
            raise
        for source,item,expected in zip(streams,markers,hashes):
            if item:
                _wal_check(_stream(source,item,None,poll) == expected)
        _wal_check(stamp() == (folders, markers))
        poll()


def verify_private(db, clone, page_size, committed, tables, poll, *, app_id=0x45564744):
    """Check the pages SQLite really chose, before reading any policy row."""
    poll()
    db.set_progress_handler(lambda: poll() or 0, 10000)
    _wal_check(db.execute("PRAGMA application_id").fetchone() == (app_id,))
    _wal_check(db.execute("PRAGMA page_size").fetchone() == (page_size,))
    if committed:
        _wal_check(db.execute("PRAGMA page_count").fetchone() == (committed[1],))
        with Path(str(clone)+"-shm").open("rb") as index:
            check_index(index.read(100),page_size,committed)
    # Only the ordinary policy tables are in scope. No world-defined views,
    # player inventories or unrelated extension tables are queried.
    for table in tables:
        poll()
        _wal_check(db.execute("PRAGMA quick_check('" + table + "')").fetchone() == ("ok",))
    poll()


"""SQLite WAL storage checks for a quiescent, independently pinned file family."""
import struct
import sys


def _wal_check(condition):
    if not condition:
        raise ValueError("Unverified Game WAL")


def _checksum(data, order, state=(0, 0)):
    first, second = state
    for a, b in struct.iter_unpack(order + "II", data):
        first = (first + second + a) & 0xFFFFFFFF
        second = (second + first + b) & 0xFFFFFFFF
    return first, second


def check_idle_index(head, database):
    """A read-only SQLite connection can create an empty WAL and an initialized
    index even when no transaction was written. Only accept that precise state.
    Never discard an orphaned index, a missing WAL or evidence of any frames.
    """
    _wal_check(database[18:20] == b"\x02\x02" and len(head) == 100)
    _wal_check(head[:48] == head[48:96])
    native = "<" if sys.byteorder == "little" else ">"
    version, unused, change, ready, order, page, frames, pages, a, b = struct.unpack_from(native+"3IBBH4I", head)
    _wal_check(version == 3007000 and ready == 1 and order in (0, 1))
    _wal_check(_checksum(head[:40], native) == struct.unpack_from(native+"II", head, 40))
    _wal_check(frames == 0 and not any(head[96:100]))
    if page:
        _wal_check(page == int.from_bytes(database[16:18], "big"))
        _wal_check(pages == int.from_bytes(database[28:32], "big"))
    else:
        _wal_check(not any((unused, change, pages, a, b)) and not any(head[32:40]))


def wal_committed(stream, size, page_size, poll, *, index_header=None):
    """Check current frames, tolerating recycled capacity after a genuine commit."""
    poll()
    _wal_check(512 <= page_size <= 65536 and not page_size & (page_size - 1))
    frame_size = 24 + page_size
    _wal_check(32 + frame_size <= size <= 0x7FFFFFFFFFFFFFFF)
    stream.seek(0)
    header = stream.read(32)
    _wal_check(len(header) == 32)
    magic, version, page, sequence, generation, salt2, a, b = struct.unpack(">8I", header)
    _wal_check(magic in (0x377F0682, 0x377F0683) and version == 3007000 and page == page_size)
    order = ">" if magic & 1 else "<"
    state = _checksum(header[:24], order)
    _wal_check(state == (a, b))
    salts = header[16:24]
    frames = pages = 0
    left = size - 32
    recycled = zero_tail = False
    last_age = 0
    last_salts = None
    while left:
        poll()
        data = stream.read(min(frame_size, left))
        _wal_check(len(data) == min(frame_size, left))
        left -= len(data)
        if len(data) < 24:
            _wal_check(recycled or not any(data))
            break
        if data[8:16] != salts:
            # Sequence can restart across sessions while recycled capacity
            # still holds older generations. Accept only a committed prefix
            # and ordered, strictly older epochs (salt-1 wraps at 32 bits).
            _wal_check(frames and pages)
            recycled = True
            if not any(data):
                zero_tail = True
                continue
            number, count, older = struct.unpack_from(">III", data)
            age = (generation - older) & 0xFFFFFFFF
            _wal_check(sequence and not zero_tail and 0 < age < 0x80000000)
            _wal_check(0 < number < 0xFFFFFFFF and count != 0xFFFFFFFF)
            _wal_check(age > last_age or (age == last_age and data[8:16] == last_salts))
            last_age, last_salts = age, data[8:16]
            continue
        _wal_check(not recycled and len(data) == frame_size)
        number, pages = struct.unpack_from(">II", data)
        _wal_check(0 < number < 0xFFFFFFFF and pages < 0xFFFFFFFF)
        state = _checksum(memoryview(data)[24:], order, _checksum(data[:8], order, state))
        _wal_check(state == struct.unpack_from(">II", data, 16))
        frames += 1
    _wal_check(frames and pages and not stream.read(1))
    committed = frames, pages, salts, state
    # Crossing the sequence boundary needs the *original* matching pair
    # of wal-index heads. A rebuilt index alone cannot establish this.
    if last_age > sequence:
        _wal_check(index_header is not None)
    if index_header is not None:
        check_index(index_header, page_size, committed)
        _wal_check(index_header[13] == (magic & 1))
    return committed


def check_index(header, page_size, committed):
    """Verify both native-order WAL index heads against the checked log."""
    _wal_check(len(header) >= 100 and header[:48] == header[48:96])
    native = "<" if sys.byteorder == "little" else ">"
    version, _, _, ready, order, page, frames, pages, a, b = struct.unpack_from(native+"3IBBH4I",header)
    _wal_check(version == 3007000 and ready == 1 and order in (0, 1))
    _wal_check((65536 if page == 1 else page) == page_size)
    _wal_check(_checksum(header[:40], native) == struct.unpack_from(native+"II",header,40))
    _wal_check((frames,pages,header[32:40],(a,b)) == committed)
    _wal_check(struct.unpack_from(native+"I",header,96)[0] <= frames)
