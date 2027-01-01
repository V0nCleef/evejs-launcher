"""Durable ownership records for launcher-managed Docker generation updates."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from .lu_installation import _check_plain, resolve_linux_parent
from .lu_world_update import _read_json


PENDING = ".lu-public-docker-update.json"  # Legacy marker on the source world.
CANDIDATE_STAMP = ".lu-public-docker-generation.json"
_PROFILE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_TRANSACTION = re.compile(r"[0-9a-f]{32}")
_IMAGE = re.compile(r"sha256:[0-9a-f]{64}")


def canonical_key(root: Path) -> str:
    return os.path.normcase(str(resolve_linux_parent(Path(root))))


@dataclass(frozen=True)
class DockerUpdateRecord:
    profile_id: str
    transaction_id: str
    source: str
    source_image: str
    source_version: dict
    candidate_version: dict
    market_steps: list[str]
    state: str = "reserved"
    candidate_image: str = ""
    mount_digest: str = ""
    source_mount_digest: str = ""
    candidate_mount_digest: str = ""

    @property
    def source_root(self):
        return Path(self.source)

    @property
    def candidate_root(self):
        return self.source_root.with_name("LU-" + self.transaction_id[:12])

    def names_root(self, root):
        return canonical_key(root) in {canonical_key(self.source_root), canonical_key(self.candidate_root)}


def profile_record_path(directory: Path, profile_id: str) -> Path:
    if not isinstance(profile_id, str) or not _PROFILE.fullmatch(profile_id):
        raise ValueError("Invalid installation profile for the Docker update.")
    _check_plain(directory.parent)
    _check_plain(directory)
    path = directory / (profile_id + ".json")
    _check_plain(path)
    return path


def _read_record(path: Path, states: set[str]) -> DockerUpdateRecord:
    payload = _read_json(path.parent, path.name)
    version = payload.pop("format", None)
    if type(version) is not int or version != 1:
        raise ValueError("The Docker update record format is unsupported.")
    try:
        record = DockerUpdateRecord(**payload)
        source = record.source_root
        if (not _PROFILE.fullmatch(record.profile_id) or not _TRANSACTION.fullmatch(record.transaction_id)
                or not source.is_absolute() or not source.name or ".." in source.parts
                or source.drive.startswith("\\\\") or canonical_key(source) == canonical_key(record.candidate_root)
                or not _IMAGE.fullmatch(record.source_image) or record.state not in states
                or not isinstance(record.source_version, dict) or not isinstance(record.candidate_version, dict)
                or not re.fullmatch(r"[0-9a-f]{40}", record.candidate_version.get("commit", ""))
                or not isinstance(record.market_steps, list)
                or any(not isinstance(step, str) or not re.fullmatch(r"[0-9]{4}-[A-Za-z0-9][A-Za-z0-9_-]*", step)
                       for step in record.market_steps)
                or any(not isinstance(value, str) or (value and not re.fullmatch(r"[a-f0-9]{64}", value))
                       for value in (record.source_mount_digest, record.candidate_mount_digest))
                or bool(record.source_mount_digest) != bool(record.candidate_mount_digest)
                or not isinstance(record.mount_digest, str)
                or (record.mount_digest and not re.fullmatch(r"[a-f0-9]{64}", record.mount_digest))
                or (record.candidate_image != "" and not _IMAGE.fullmatch(record.candidate_image))
                or (record.state in {"ready", "activated"} and not record.candidate_image)):
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise ValueError("The saved Docker update record is invalid. The worlds were kept.") from exc
    return record


def read_profile_record(directory: Path, profile_id: str) -> DockerUpdateRecord | None:
    path = profile_record_path(directory, profile_id)
    if not path.exists():
        return None
    record = _read_record(path, {"reserved", "preparing", "ready"})
    if record.profile_id != profile_id:
        raise ValueError("The Docker update record belongs to a different profile.")
    return record


def legacy_pending(root: Path) -> bool:
    path = Path(root) / PENDING
    _check_plain(path)
    return path.exists()


def docker_update_pending(root: Path, directory: Path) -> bool:
    """Block operations on either world until the profile's update is resolved."""
    if legacy_pending(root):
        return True
    _check_plain(directory.parent)
    _check_plain(directory)
    for path in directory.glob("*.json"):
        record = read_profile_record(directory, path.stem)
        if record is not None and record.names_root(root):
            return True
    return False


def sync_directory(directory: Path):
    if os.name != "nt":
        descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _write_json(path: Path, payload: dict):
    _check_plain(path.parent)
    _check_plain(path)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                prefix=path.name + ".", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
        sync_directory(path.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_profile_record(directory: Path, record: DockerUpdateRecord):
    _write_json(profile_record_path(directory, record.profile_id), {"format": 1, **asdict(record)})


def finish_record(directory: Path, record: DockerUpdateRecord, state: str):
    # Retain an explicit ownership receipt before removing the startup interlock.
    receipts = directory / "receipts"
    _check_plain(receipts)
    receipts.mkdir(exist_ok=True)
    _write_json(receipts / (record.transaction_id + ".json"), {**asdict(record), "format": 1, "state": state})
    sync_directory(directory)
    profile_record_path(directory, record.profile_id).unlink()
    sync_directory(directory)


def activated_record(directory: Path, profile_id: str, candidate: Path, transaction_id: str) -> DockerUpdateRecord | None:
    if not isinstance(transaction_id, str) or not _TRANSACTION.fullmatch(transaction_id):
        raise ValueError("Invalid Docker update transaction.")
    path = directory / "receipts" / (transaction_id + ".json")
    _check_plain(path.parent)
    _check_plain(path)
    if not path.exists():
        return None
    record = _read_record(path, {"activated", "retained"})
    if (record.state == "activated" and record.profile_id == profile_id
            and record.transaction_id == transaction_id
            and canonical_key(candidate) == canonical_key(record.candidate_root)):
        return record
    return None


def activation_finished(directory: Path, profile_id: str, candidate: Path, transaction_id: str) -> bool:
    return activated_record(directory, profile_id, candidate, transaction_id) is not None


def write_candidate_stamp(record: DockerUpdateRecord):
    stamp = record.candidate_root / CANDIDATE_STAMP
    with stamp.open("x", encoding="utf-8") as stream:
        json.dump({"profile_id": record.profile_id, "transaction_id": record.transaction_id}, stream)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(record.candidate_root)


def require_candidate_stamp(record: DockerUpdateRecord):
    identity = _read_json(record.candidate_root, CANDIDATE_STAMP)
    if identity != {"profile_id": record.profile_id, "transaction_id": record.transaction_id}:
        raise ValueError("The Docker update folder no longer matches its ownership record.")
