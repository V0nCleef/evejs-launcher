"""Read-only LU registration and public installation identity."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import json
import platform
import re
import sys

@dataclass(frozen=True)
class ExistingLU:
    root: str
    client: str


def lu_source_registration(root_value: str) -> str | None:
    """Identify managed downloads or existing LU by bounded source metadata only."""
    if not root_value:
        return None
    root = Path(root_value)
    if not root.is_absolute():
        return None
    try:
        # A damaged managed receipt must still pass the managed startup checks.
        if (root / '.evejs-lu-prototype-install.json').is_file():
            return 'downloaded'
        from .living_universe import CURRENT_MARKERS, inspect_path
        for relative in CURRENT_MARKERS:
            inspect_path(root, relative)
        return 'existing'
    except (OSError, ValueError):
        return None


def is_lu_installation(settings: dict, root: Path) -> bool:
    return settings.get('installation_kind') == 'living_universe' or lu_source_registration(str(root)) is not None


def effective_lu_source_mode(settings: dict, root: str | None = None) -> str:
    if settings.get('lu_source_mode') == 'existing':
        return 'existing'
    if (settings.get('installation_kind') != 'living_universe'
            and lu_source_registration(root or settings.get('evejs_root', '')) == 'existing'):
        return 'existing'
    return 'downloaded'


def validate_existing_lu(root_value: str, client_value: str) -> ExistingLU:
    """Only inspect the selected files. Never run setup, seed or write a receipt."""
    from .living_universe import CURRENT_MARKERS, inspect_path
    from .discovery import validate_evejs_root, resolve_client_tq_path
    root = Path(root_value)
    if not root_value or not root.is_absolute():
        raise ValueError('Choose an absolute Living Universe installation folder.')
    from .host import IS_LINUX
    if IS_LINUX:
        # Discovery wraps this same call in a string. Keep the specific
        # validation error and avoid inspecting a large installation twice.
        from .linux_installation import LinuxInstallation
        installation = LinuxInstallation.load(root)
    else:
        valid, reason = validate_evejs_root(str(root))
        if not valid:
            raise ValueError('This LU installation is not ready: ' + reason)
    for relative in CURRENT_MARKERS:
        inspect_path(root, relative)
    if IS_LINUX:
        client=resolve_client_tq_path(client_value) if client_value else installation.client
        if client is None or client.resolve()!=installation.client:
            raise ValueError('Select the client recorded in this Linux installation’s .evejs-linux.conf.')
    else:
        # A previous wizard download is not evidence that setup finished.
        from .lu_installation import RECEIPT_FILE
        if (root / RECEIPT_FILE).is_file() or (root / RECEIPT_FILE).is_symlink():
            from .lu_setup_hold import require_managed_pair
            require_managed_pair(root)
        client = resolve_client_tq_path(client_value)
    if client is None:
        raise ValueError('Choose the EVE client already configured for this LU installation.')
    return ExistingLU(str(root), str(client))


def verify_existing_lu_contents(root_value: str) -> None:
    """Hash files from direct LU deployments on the registration worker only."""
    from .lu_linux_native import binding_kind
    from .lu_direct_record import verify_files
    root = Path(root_value).resolve(strict=True)
    if binding_kind(root) == "lu-update":
        verify_files(root, hashes=True)


# Runtime observation is independent of cached Home labels. Only inexpensive
# path metadata is read here. Save validation remains on the worker thread.
_RUNTIME_CHANGED = ("The selected installation is missing, incomplete or changed before startup. "
                    "Check the selected folder and its edition, then retry.")


def native_selection(root_value):
    from .living_universe import CURRENT_MARKERS, inspect_path
    import stat
    try:
        root = Path(root_value)
        if not root.is_absolute() or '..' in root.parts:
            raise ValueError
        directory = root.stat()
        if not directory.st_ino or not stat.S_ISDIR(directory.st_mode):
            raise ValueError
        def stamp(relative):
            try:
                entry = (root / relative).lstat()
            except FileNotFoundError:
                return None
            if (not entry.st_ino or not stat.S_ISREG(entry.st_mode)
                    or getattr(entry, 'st_file_attributes', 0) & 0x400):
                raise ValueError
            return entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns
        receipt = '.evejs-lu-prototype-install.json'
        from . import lu_direct_record
        unique = (receipt, 'config/lu-version.json', '_local/lu-launcher-setup/linux-native.json',
                  '_local/lu-install/install.json', lu_direct_record.INSTALL, lu_direct_record.MANAGED,
                  'server/src/_secondary/factionMarkets/starterSeedRemoval.js')
        signs = tuple(map(stamp, unique))
        markers = tuple(map(stamp, CURRENT_MARKERS))
        # A partial restore with LU-only files cannot fall back to Classic.
        lu = bool(any(signs) or any(markers))
        if lu:
            for relative in CURRENT_MARKERS:
                inspect_path(root, relative)
            if not all(markers):
                raise ValueError
        return root, directory.st_dev, directory.st_ino, signs, markers, lu
    except (OSError, ValueError, TypeError, RuntimeError) as error:
        raise ValueError(_RUNTIME_CHANGED) from error


def verify_native_selection(root, expected, requires_lu):
    if expected is None:
        # Legacy callers do not have a UI binding. Never dispatch recognized
        # LU sources as stock, even when called outside the normal window.
        if not requires_lu and lu_source_registration(str(root)) is not None:
            raise ValueError(_RUNTIME_CHANGED)
        return
    if native_selection(root) != expected or expected[-1] != requires_lu:
        raise ValueError(_RUNTIME_CHANGED)
