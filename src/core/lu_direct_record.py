"""Read the two LU fullTree.js deployment records without running an updater.

Based on the layout identified by Daghie in evejs-launcher #12. A matching
receipt is local consistency evidence, never authority to bypass setup checks.
"""
from hashlib import sha256
import os
from pathlib import Path
import re
import stat

from .linux_installation import LinuxSetupError
from .living_universe import CURRENT_MARKERS, inspect_path
from .lu_archive_review import _object
from .path_identity import entry_info

INSTALL = "_local/living-universe-direct-deploy/install.json"
MANAGED = "_local/living-universe-direct-deploy/managed-install.json"
_CORE = frozenset((*CURRENT_MARKERS, "tools/lu-update.js", "server/index.js"))
RECORD_ERROR = "The install record of LU's update tool does not match this folder."


class RecordError(LinuxSetupError):
    def __init__(self, path=""):
        self.changed_path = path
        super().__init__(f"An installed LU file differs from its setup record. Check {path}" if path else RECORD_ERROR)


def _require(ok):
    if not ok:
        raise RecordError()


def _read(root, name, limit):
    path = inspect_path(root, name)
    info = entry_info(path)
    _require(info.st_nlink == 1 and 0 < info.st_size <= limit)
    with path.open("rb") as stream:
        _require(os.path.samestat(info, os.fstat(stream.fileno())))
        raw = stream.read(limit + 1)
    _require(len(raw) == info.st_size)
    return _object(raw)


def entries(root):
    try:
        return _entries(root)
    except RecordError:
        raise
    except (OSError, ValueError, TypeError, RecursionError, RuntimeError) as error:
        raise RecordError() from error


def _entries(root):
    from .lu_world_update import read_world_version
    from .lu_compatibility import supported
    deploy = _read(root, INSTALL, 16 * 1024)
    listing = _read(root, MANAGED, 32 * 1024**2)
    version = read_world_version(root)
    source = deploy.get("source")
    path = deploy.get("playableRoot")
    _require(deploy.get("schema") == "living-universe-direct-deployment/2"
             and listing.get("schema") == "living-universe-direct-managed-install/2"
             and isinstance(path, str) and Path(path).is_absolute()
             and Path(path).resolve(strict=True) == root
             and isinstance(source, dict) and version.lu and version.bundle > 0
             and version.commit and source.get("candidateCommit") == version.commit == listing.get("sourceCommit")
             and deploy.get("evejsVersion") == version.evejs and supported(version.evejs, version.world_data_level))
    files = listing.get("files")
    _require(type(files) is list and 0 < len(files) <= 100000 and type(listing.get("fileCount")) is int
             and listing["fileCount"] == len(files))
    managed = set()
    seen = set()
    result = []
    digest = sha256()
    for entry in files:
        _require(type(entry) is dict)
        name = entry.get("path")
        _require(isinstance(name, str) and 0 < len(name) <= 1024 and name.isprintable()
                 and not any(ch in name for ch in "\\:")
                 and all(part not in ("", ".", "..") for part in name.split("/"))
                 and os.path.normcase(name) not in seen)
        seen.add(os.path.normcase(name))
        if entry.get("kind") == "managed":
            size, signature = entry.get("size"), entry.get("sha256")
            _require(type(size) is int and size >= 0 and isinstance(signature, str)
                     and re.fullmatch("[a-fA-F0-9]{64}", signature))
            managed.add(name)
            result.append((name, size, signature.lower()))
        else:
            _require(entry.get("kind") == "seeded-operator-config"
                     and not name.lower().endswith((".js", ".cjs", ".mjs", ".py", ".sh", ".exe")))
            signature = "config"
            result.append((name, None, None))
        digest.update(f"{name}\0{signature}\n".encode("utf-8"))
    # Older upstream updates intentionally omit config/version.json. The file
    # itself is still mandatory and read_world_version checks it against the LU stamp.
    tree = listing.get("sourceTreeSha256")
    _require(isinstance(tree, str) and digest.hexdigest() == tree.lower() and _CORE <= managed)
    return result


def verify_files(root, *, hashes=False):
    """Check all sizes on load and hash managed files on the registration worker."""
    for name, size, expected in entries(root):
        try:
            path = inspect_path(root, name)
            info = entry_info(path)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise RecordError(name)
            if size is not None:
                if info.st_size != size:
                    raise RecordError(name)
                if hashes:
                    from hashlib import file_digest
                    with path.open("rb") as stream:
                        if not os.path.samestat(info, os.fstat(stream.fileno())) or file_digest(stream, "sha256").hexdigest() != expected:
                            raise RecordError(name)
                    after = entry_info(path)
                    if not os.path.samestat(info, after) or info.st_mtime_ns != after.st_mtime_ns:
                        raise RecordError(name)
        except (OSError, ValueError) as error:
            raise RecordError(name) from error
