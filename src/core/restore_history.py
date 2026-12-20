"""Read the old transaction receipts without following links or selecting by timestamp."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat


def _unique(items):
    values = dict(items)
    if len(values) != len(items):
        raise ValueError("Duplicate key in restore record.")
    return values


def _plain(path, kind):
    item = path.lstat()
    if not kind(item.st_mode) or getattr(item, "st_file_attributes", 0) & 0x400:
        raise ValueError("Unverified restore record path.")
    return item


def _receipt(path):
    item = _plain(path, stat.S_ISREG)
    if item.st_nlink != 1 or item.st_size > 65536:
        raise ValueError("Invalid restore record.")
    with path.open("rb") as handle:
        if not os.path.samestat(item, os.fstat(handle.fileno())):
            raise ValueError("Restore record replaced.")
        data = handle.read(65537)
        if len(data) != item.st_size:
            raise ValueError("Restore record changed.")
    return data


def restore_state(root):
    """Return a state and optional receipt identity. Only clear permits launch."""
    area = Path(root) / ".evejs-launcher/save-restores"
    try:
        try:
            _plain(area.parent, stat.S_ISDIR)
            _plain(area, stat.S_ISDIR)
        except FileNotFoundError:
            return "clear", None
        try:
            (area / "restore.pending").lstat()
            return "current", None
        except FileNotFoundError:
            pass
        found = None
        with os.scandir(area) as entries:
            for index, entry in enumerate(entries):
                if index >= 512 or not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}", entry.name):
                    return "manual", None
                folder = Path(entry)
                _plain(folder, stat.S_ISDIR)
                raw = _receipt(folder / "restore.json")
                record = json.loads(raw, object_pairs_hook=_unique)
                if not isinstance(record, dict):
                    return "manual", None
                if record.get("state") in ("restored", "recovered"):
                    continue
                if (found or record.get("state") != "ready"
                        or set(record) != {"version", "backup", "previous", "state"}):
                    return "manual", None
                found = (entry.name, hashlib.sha256(raw).hexdigest())
        if found is not None:
            return "legacy", found
        return "clear", None
    except (OSError, ValueError, RecursionError, TypeError):
        return "manual", None
