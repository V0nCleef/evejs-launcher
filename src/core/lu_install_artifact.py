"""Track setup folders so cancellation only removes files created by that run."""
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import stat

from .lu_installation import _check_plain


def _redirected(info):
    return (stat.S_ISLNK(info.st_mode)
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _fingerprint(info):
    identity = (info.st_dev, info.st_ino, info.st_mode)
    return identity if stat.S_ISDIR(info.st_mode) and not _redirected(info) else (
        *identity, info.st_size, info.st_mtime_ns,
    )


def _tree(root, shared_assets):
    for parent in (root, *root.parents):
        _check_plain(parent)
    pending = [Path('.')]
    entries = {}
    while pending:
        relative = pending.pop()
        path = root / relative
        info = path.lstat()
        if shared_assets and relative == Path('ResFiles'):
            if not (path.is_symlink() or path.is_junction()):
                raise ValueError('The shared game asset link changed.')
        elif _redirected(info):
            raise ValueError('The folder contains an unexpected link.')
        elif stat.S_ISDIR(info.st_mode):
            pending.extend(relative / item.name for item in path.iterdir())
        elif not stat.S_ISREG(info.st_mode):
            raise ValueError('The folder contains an unexpected file type.')
        entries[relative] = _fingerprint(info)
    return entries


@dataclass(frozen=True)
class InstallArtifact:
    path: Path
    entries: dict
    shared_assets: bool = False
    restore_empty: bool = False

    @classmethod
    def capture(cls, staged, destination, *, shared_assets=False, restore_empty=False):
        """Capture ownership before the producer publishes the staged folder."""
        return cls(destination, _tree(staged, shared_assets), shared_assets, restore_empty)

    def with_prepared_files(self, relative_paths):
        """Record only files written by native preparation, never an entire new tree."""
        for parent in (self.path, *self.path.parents):
            _check_plain(parent)
        if _fingerprint(self.path.lstat()) != self.entries[Path('.')]:
            raise ValueError('The installation folder was replaced during preparation.')
        entries = self.entries.copy()
        for relative in map(Path, relative_paths):
            path = self.path / relative
            for parent in (path, *path.parents):
                _check_plain(parent)
            if path.is_file():
                entries[relative] = _fingerprint(path.lstat())
        return InstallArtifact(self.path, entries, self.shared_assets, self.restore_empty)

    def remove(self):
        if not os.path.lexists(self.path):
            return
        if _tree(self.path, self.shared_assets) != self.entries:
            raise ValueError('The folder changed after the launcher created it.')
        if self.shared_assets:
            link = self.path / 'ResFiles'
            if link.is_junction():
                link.rmdir()
            elif link.is_symlink():
                link.unlink()
            else:
                raise ValueError('The shared asset link changed.')
        if self.restore_empty:
            # Keep the user's selected directory for another attempt.
            for entry in self.path.iterdir():
                if entry.is_dir():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
        else:
            shutil.rmtree(self.path)
