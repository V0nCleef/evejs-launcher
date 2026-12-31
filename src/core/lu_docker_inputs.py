"""Pin both LU projects' mounted inputs until the Docker profile switch commits."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path

from .lu_archive_review import _identity, _read
from .lu_docker import COMPOSE_NAME
from .lu_installation import RECEIPT_FILE
from .lu_reviewed_files import ReviewedFiles


_CHANGED = ("The Docker configuration, certificates or installation files changed during the update. "
            "Both worlds were kept. Restore the reviewed files before activating this copy.")
_UNBOUND = ("This older Docker update has no record of the reviewed configuration and certificates. "
            "Both worlds were kept. Keep the original installation and review the update again.")


def _mounts(root):
    # The update owns the review of the project mounts. Do not copy any of
    # their contents or certificate names into launcher settings or diagnostics.
    config = ReviewedFiles.capture(root / "config")
    certs = ReviewedFiles.capture(root / "_local/certs")
    contents = [config.directory, config.digest, certs.directory, certs.digest]
    from .lu_docker_records import RECORDS
    if os.path.lexists(root / RECORDS):
        records = ReviewedFiles.capture(root / RECORDS)
        contents.extend([records.directory, records.digest])
    return contents


def mounted_identity(root: Path, *, include_mods=True) -> str:
    try:
        folder = _identity(root)
        values = [os.path.normcase(str(root)), folder, _mounts(root)]
        if include_mods:
            # Preserve the exact digest format for unmodded legacy journals.
            if (os.path.lexists(root / "mods") or os.path.lexists(root / "server/mods")
                    or os.path.lexists(root / "_local/launcher-mods/registry.json")):
                from .lu_docker_upgrade import mod_identity
                identity = mod_identity(root)
                if identity is not None:
                    values.append(identity)
        for name in (COMPOSE_NAME, RECEIPT_FILE):
            data, _ = _read(root / name, 65536)
            values.append(hashlib.sha256(data).hexdigest())
        if _identity(root) != folder:
            raise ValueError(_CHANGED)
        return hashlib.sha256(json.dumps(values).encode("ascii")).hexdigest()
    except (OSError, ValueError) as error:
        raise ValueError(_CHANGED) from error


def _pair(record, source, candidate):
    parts = (record.transaction_id, record.profile_id, source, candidate)
    return hashlib.sha256(json.dumps(parts).encode("ascii")).hexdigest()


def bind_inputs(record, source_digest):
    if mounted_identity(record.source_root) != source_digest:
        raise ValueError(_CHANGED)
    candidate = mounted_identity(record.candidate_root)
    return replace(record, source_mount_digest=source_digest, candidate_mount_digest=candidate,
                   mount_digest=_pair(record, source_digest, candidate))


def require_original(record):
    changed = "The original installation has changed. Check its files before returning. Both worlds were kept."
    source = mounted_identity(record.source_root)
    if record.source_mount_digest:
        if (source != record.source_mount_digest or (record.mount_digest and
                record.mount_digest != _pair(record, record.source_mount_digest, record.candidate_mount_digest))):
            raise ValueError(changed)
    return source


def require_inputs(record):
    if not record.mount_digest:
        raise ValueError(_UNBOUND)
    source = mounted_identity(record.source_root)
    candidate = mounted_identity(record.candidate_root)
    if (_pair(record, source, candidate) != record.mount_digest or
            (record.source_mount_digest and (source != record.source_mount_digest or
                                             candidate != record.candidate_mount_digest))):
        raise ValueError(_CHANGED)
