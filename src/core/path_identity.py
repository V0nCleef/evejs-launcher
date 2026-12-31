"""File identity for writable clients, launcher profiles and staged worlds."""
import os
from pathlib import Path
import stat


def handle_info(path, *, follow_links=False):
    """Get a consistent Windows file or directory ID even when path stat lacks one."""
    if os.name != 'nt':
        return path.stat() if follow_links else path.lstat()
    import ctypes
    from ctypes import wintypes
    import msvcrt

    # Metadata only, share read/write/delete. Staging must inspect the link
    # itself. Comparisons of already selected folders need its target instead.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file = kernel.CreateFileW
    open_file.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                          ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    open_file.restype = wintypes.HANDLE
    # OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT
    flags = 0x02000000 if follow_links else 0x02200000
    handle = open_file(str(path), 0, 7, None, 3, flags, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_NOINHERIT)
    except BaseException:
        kernel.CloseHandle(wintypes.HANDLE(handle))
        raise
    try:
        return os.fstat(fd)
    finally:
        os.close(fd)


def same_directory(first, second):
    """Compare the actual folders, including aliases. Two missing IDs never prove a match."""
    def identity(path):
        info = handle_info(Path(path), follow_links=True)
        if not stat.S_ISDIR(info.st_mode) or not info.st_ino:
            raise ValueError("Cannot verify the selected folder. Check drive access and try again.")
        return info.st_dev, info.st_ino

    return identity(first) == identity(second)


def entry_info(path: Path):
    """Like lstat, with a second, non-following lookup for incomplete Windows IDs."""
    info = path.lstat()
    if os.name == "nt" and not info.st_ino and not (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        info = handle_info(path)
        if not info.st_ino:
            raise ValueError("Windows could not verify the selected file or folder.")
    return info
