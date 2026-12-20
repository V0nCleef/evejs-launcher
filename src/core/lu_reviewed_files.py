"""Identity of an extracted LU archive between review and handoff."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import stat

from .lu_installation import MAX_EXPANDED_BYTES


_CHANGED = ("The reviewed Living Universe files changed or could not be verified. "
            "Choose the original archive and review it again before continuing.")


def _identity(path: Path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError(_CHANGED)
    return (info.st_dev, info.st_ino)


def _snapshot(path: Path) -> str:
    """Compare names, types, permissions and contents, regardless of timestamp."""
    for parent in path.parents:
        _identity(parent)
    stack = [path]
    remaining = MAX_EXPANDED_BYTES + 65536  # The launcher may add its receipt.
    digest = hashlib.sha256()
    while stack:
        folder = stack.pop()
        directory_id = _identity(folder)
        with os.scandir(folder) as listing:
            paths = sorted(Path(entry) for entry in listing)
        for file in paths:
            record = file.lstat()
            if getattr(record, "st_file_attributes", 0) & 0x400:
                raise ValueError(_CHANGED)
            metadata = (file.relative_to(path).as_posix(), record.st_mode)
            digest.update(json.dumps(metadata, ensure_ascii=True).encode("ascii") + b"\n")
            if stat.S_ISDIR(record.st_mode):
                stack.append(file)
                continue
            if (not stat.S_ISREG(record.st_mode) or record.st_nlink != 1
                    or record.st_size > remaining):
                raise ValueError(_CHANGED)
            remaining -= record.st_size
            with file.open("rb") as stream:
                if not os.path.samestat(record, os.fstat(stream.fileno())):
                    raise ValueError(_CHANGED)
                size = record.st_size
                body = hashlib.sha256()
                while size:
                    chunk = stream.read(min(size, 512 * 1024))
                    if not chunk:
                        raise ValueError(_CHANGED)
                    body.update(chunk)
                    size -= len(chunk)
                latest = os.fstat(stream.fileno())
                if (stream.read(1) or latest.st_mtime_ns != record.st_mtime_ns
                        or latest.st_nlink != 1 or not os.path.samestat(latest, file.lstat())):
                    raise ValueError(_CHANGED)
                digest.update(body.digest())
        if _identity(folder) != directory_id:
            raise ValueError(_CHANGED)
    return digest.hexdigest()


@dataclass(frozen=True)
class ReviewedFiles:
    path: Path
    directory: tuple[int, int]
    digest: str

    @classmethod
    def capture(cls, path: Path):
        try:
            if not path.is_absolute() or ".." in path.parts:
                raise ValueError(_CHANGED)
            before = _identity(path)
            digest = _snapshot(path)
            if _identity(path) != before:
                raise ValueError(_CHANGED)
            return cls(path, before, digest)
        except OSError as exc:
            raise ValueError(_CHANGED) from exc

    def verify(self, path: Path):
        if self.path != path or self != self.capture(path):
            raise ValueError(_CHANGED)
