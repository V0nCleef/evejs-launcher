"""Keep regular launcher setup separate from other worlds."""
import os
from pathlib import Path


def needs_public_install(folder):
    """Recognize an LU checkout without executing its scripts or adopting its data."""
    from .living_universe import CURRENT_MARKERS, inspect_path
    from .lu_installation import RECEIPT_FILE, read_download_receipt
    from .lu_world_update import read_world_version
    folder = Path(folder)
    try:
        for rel in CURRENT_MARKERS:
            inspect_path(folder, rel)
    except (OSError, ValueError):
        return False
    if os.path.lexists(folder / ".git"):
        return True
    try:
        if os.path.lexists(folder / RECEIPT_FILE):
            read_download_receipt(folder)
        return not read_world_version(folder).lu
    except (OSError, TypeError, KeyError, ValueError):
        return True


def check_destination(target, inputs, previous=None):
    """Reject nesting before even a temporary source folder can be created."""
    target = Path(target).resolve()
    for folder in ([previous] + [root for _, root in inputs.regular_evejs_clients]
                   + [root for _, _, root in inputs.living_universe_clients]):
        if folder:
            root = Path(folder).resolve()
            if root.is_relative_to(target) or target.is_relative_to(root):
                raise ValueError("Choose a new server folder outside all existing playthroughs.")
    from .living_universe import CURRENT_MARKERS
    for parent in target.parents:
        if all((parent / marker).is_file() for marker in CURRENT_MARKERS):
            raise ValueError("Choose a folder outside the existing LU installation.")


def check_location(path):
    resolved = Path(path).resolve()
    for entry in os.environ.get("EVEJS_PUBLIC_PROTECTED", "").split(os.pathsep):
        if entry:
            forbidden = Path(entry).resolve()
            if resolved.is_relative_to(forbidden) or forbidden.is_relative_to(resolved):
                raise ValueError("This folder belongs to a different installation. Choose a separate folder for public LU.")
