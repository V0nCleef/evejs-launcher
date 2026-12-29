"""Only publish over a folder explicitly selected while it was empty."""
from contextlib import contextmanager
import os
from pathlib import Path
import stat

_CHANGED = "The destination changed. Choose an empty folder and check the paths again."


def empty_folder(path):
    """None means the name must stay absent. An existing empty folder is pinned."""
    from .lu_installation import _check_plain, _directory_info

    if not path.is_absolute() or not path.name or ".." in path.parts:
        raise ValueError("Choose an absolute folder for this installation.")
    for part in (path, *path.parents):
        _check_plain(part)
    if not os.path.lexists(path):
        return None
    info = _directory_info(path)
    if (not stat.S_ISDIR(info.st_mode) or not info.st_ino or path.is_mount()
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or path == Path.home() or next(path.iterdir(), None) is not None):
        raise ValueError("Choose a new or empty folder. Existing files and worlds are never overwritten.")
    return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_mode


def suggested_folder(selection, name):
    """Use a selected empty leaf as-is, otherwise propose a child of the parent."""
    path = Path(selection)
    try:
        if empty_folder(path) is not None:
            return path
    except (OSError, ValueError):
        pass
    return path / name


def check_folder(path, expected):
    if empty_folder(path) != expected:
        raise ValueError(_CHANGED)


@contextmanager
def publish_name(path, expected):
    """Release just the verified empty leaf, immediately before no-replace rename."""
    check_folder(path, expected)
    if expected is not None:
        path.rmdir()  # refuses non-empty directories, including hidden files
    try:
        yield
    except BaseException:
        if expected is not None and not os.path.lexists(path):
            path.mkdir(mode=stat.S_IMODE(expected[-1]) & 0o777)
        raise
