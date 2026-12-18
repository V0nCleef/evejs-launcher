"""One connected EveJS session per OS user, in addition to stock profile activation."""
from contextlib import contextmanager
import os
from pathlib import Path
import sys


def _lock_path():
    # EveJS redirects APPDATA, HOME and XDG paths for its private test profiles.
    # Ask the OS for this user's own directory, independent of those overrides.
    if os.name == "nt":
        import ctypes
        folder = ctypes.create_unicode_buffer(260)
        # CSIDL_LOCAL_APPDATA, current user, without CSIDL_FLAG_CREATE.
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x001c, None, 0, folder) != 0:
            raise RuntimeError("Cannot locate the user's local application data.")
        directory = Path(folder.value)
    else:
        import pwd
        directory = Path(pwd.getpwuid(os.getuid()).pw_dir)
    if not directory.is_absolute() or not directory.is_dir():
        raise RuntimeError("Cannot locate a local EveJS lock directory.")
    return directory / ".evejs-orbit-connected.lock"


@contextmanager
def install():
    """Scope to connected bootstrap only. Stock owns same-profile reactivation."""
    from PyQt6.QtCore import QLockFile
    from src.ui import launcher_instance

    stock = launcher_instance.LauncherInstance
    if getattr(stock, "_orbit_connected_guard", False):
        yield
        return

    class ConnectedInstance(stock):
        _orbit_connected_guard = True
        _orbit_lock = None

        def __enter__(self):
            # A second launch of this profile forwards to the original window
            # before the cross-profile lock is consulted.
            super().__enter__()
            if not self.primary:
                return self
            try:
                lock = QLockFile(str(_lock_path()))
                lock.setStaleLockTime(0)
                if lock.tryLock():
                    self._orbit_lock = lock
                    return self
                if lock.error() != QLockFile.LockError.LockFailedError:
                    raise RuntimeError("Cannot acquire the connected EveJS session lock.")
            except BaseException:
                super().__exit__(*sys.exc_info())
                raise
            # Another connected profile owns the session. Do not retain our
            # temporary profile server or take focus from that other profile.
            super().__exit__(None, None, None)
            self.primary = False
            return self

        def __exit__(self, *exc_info):
            lock = self._orbit_lock
            if lock is None:
                return
            try:
                return super().__exit__(*exc_info)
            finally:
                lock.unlock()
                self._orbit_lock = None

    launcher_instance.LauncherInstance = ConnectedInstance
    try:
        yield
    finally:
        if launcher_instance.LauncherInstance is ConnectedInstance:
            launcher_instance.LauncherInstance = stock
