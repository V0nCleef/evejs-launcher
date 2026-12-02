"""Portable saves backed by the same offline storage transaction as Copy or Move."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import sqlite3
import stat
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from .evejs_compatibility import SHARED_GAME_STORE_RELEASES, require_completed_evejs_setup
from .mod_lifecycle_lock import acquire_mod_lifecycle_lease
from .save_migration import (
    _MARKET_CONTRACT, _contract, _copy_sqlite, _is_idle_game, _market_version,
    _read_market, declared_game_tables,
)
from .save_migration_storage import SaveMigrationError, bundle_inventory, plain, resolve_storage


BACKUP_FILTER = "EveJS save backups (*.evejs-save.zip)"
BACKUP_SUFFIX = ".evejs-save.zip"
_FORMAT = "evejs-launcher.save.v1"
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}")
_SHA = re.compile(r"[a-f0-9]{64}")
_MAX_ENTRIES = 100_000
_MAX_BYTES = 64 * 1024**3
_MAX_MANIFEST = 32 * 1024**2
_CHUNK = 1024**2
_DATA = ("game", "market", "images", "skins")


@dataclass(frozen=True)
class BackupInfo:
    version: str
    created: str
    game_schema: int
    market_schema: int
    bytes: int
    fingerprint: str


def suggested_backup_name(installation) -> str:
    name = re.sub(r"[^a-zA-Z0-9_-]+", "-", installation.name).strip("-") or "EveJS"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"{name[:45]}-{stamp}{BACKUP_SUFFIX}"


def _installation_version(installation) -> str:
    root = plain(installation.root)
    if not root.is_dir():
        raise SaveMigrationError("The selected installation folder is unavailable.")
    version = installation.version
    if not version or not _VERSION.fullmatch(version):
        raise SaveMigrationError("The selected installation’s EveJS version could not be verified.")
    require_completed_evejs_setup(root)
    return version


def _definitions(installation, version):
    root = installation.root
    game = ("server/src/gameStore/index.js", "server/src/gameStore/sqliteStore.js")
    if version not in SHARED_GAME_STORE_RELEASES:
        declared_game_tables(root)
    return {"game": _contract(root, game).hex(), "market": _contract(root, _MARKET_CONTRACT).hex()}


def _verify_databases(installation, version, storage, bundle):
    for name in ("game", "market"):
        if not (bundle / name).is_file():
            raise SaveMigrationError("The backup needs a Game and Market database from the same playthrough.")
    if version in SHARED_GAME_STORE_RELEASES:
        storage.verify_shared_bundle(bundle, market=True)
    schemas = {}
    for name in ("game", "market"):
        with closing(sqlite3.connect((bundle / name).as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if db.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",) or db.execute(
                "PRAGMA foreign_key_check"
            ).fetchone():
                raise SaveMigrationError("The backup contained a damaged SQLite database.")
            if name == "game":
                if version not in SHARED_GAME_STORE_RELEASES:
                    _is_idle_game(db)
                schemas[name] = db.execute("PRAGMA user_version").fetchone()[0]
            else:
                schemas[name] = _read_market(db)
                if schemas[name] != _market_version(installation.root):
                    raise SaveMigrationError("The Market schema differs from the selected EveJS version.")
    return schemas


def _archive_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if (path.as_posix() != name or path.is_absolute() or not path.parts
            or any(part in (".", "..") or part.endswith((" ", "."))
                   or PureWindowsPath(part).is_reserved()
                   or any(ord(char) < 32 or char in '\\:<>"|?*' for char in part) for part in path.parts)
            or (len(path.parts) == 1 and name not in ("game", "market"))
            or (len(path.parts) != 1 and path.parts[0] not in ("images", "skins"))):
        raise SaveMigrationError("The save archive has an unsupported file path.")
    return path


def _manifest(archive):
    entries = archive.infolist()
    if len(entries) > _MAX_ENTRIES or sum(item.file_size for item in entries) > _MAX_BYTES:
        raise SaveMigrationError("The save archive exceeds its supported size.")
    names = {item.filename.casefold() for item in entries}
    if len(names) != len(entries) or any(
        item.is_dir() or item.flag_bits & 1
        or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)
        for item in entries
    ):
        raise SaveMigrationError("The save archive contains a duplicate or unsupported entry.")
    header = archive.getinfo("manifest.json")
    if header.file_size > _MAX_MANIFEST:
        raise SaveMigrationError("The save archive manifest is too large.")
    raw = archive.read(header)
    data = json.loads(raw)
    if (data["format"] != _FORMAT or not _VERSION.fullmatch(data["version"])
            or not isinstance(data["created"], str) or len(data["created"]) > 40
            or not all(type(data["schemas"][name]) is int and data["schemas"][name] >= 0
                       and _SHA.fullmatch(data["definitions"][name]) for name in ("game", "market"))):
        raise SaveMigrationError("The save archive manifest is unsupported.")
    datetime.fromisoformat(data["created"])
    files = data["files"]
    if (not isinstance(files, dict) or set(files) != {item.filename for item in entries} - {"manifest.json"}
            or not {"game", "market"} <= files.keys()):
        raise SaveMigrationError("The archive does not contain its declared Game and Market save.")
    for item in entries:
        if item is header:
            continue
        _archive_path(item.filename)
        record = files[item.filename]
        if type(record["bytes"]) is not int or record["bytes"] != item.file_size or not _SHA.fullmatch(record["sha256"]):
            raise SaveMigrationError("The save archive does not match its manifest.")
    info = BackupInfo(data["version"], data["created"], data["schemas"]["game"],
                      data["schemas"]["market"], sum(item["bytes"] for item in files.values()),
                      hashlib.sha256(raw).hexdigest())
    return info, data


def inspect_backup(path: Path) -> BackupInfo:
    try:
        with ZipFile(plain(path)) as archive:
            return _manifest(archive)[0]
    except (BadZipFile, KeyError, TypeError, ValueError, UnicodeError) as error:
        raise SaveMigrationError("Choose a valid EveJS save backup.") from error


def _transfer_archive_file(source, destination) -> str:
    digest = hashlib.sha256()
    while chunk := source.read(_CHUNK):
        digest.update(chunk)
        if destination is not None:
            destination.write(chunk)
    return digest.hexdigest()


def _verify_archive_files(archive, manifest, bundle=None):
    for name, metadata in manifest["files"].items():
        path = _archive_path(name)
        with archive.open(name) as source:
            if bundle is not None:
                output = bundle.joinpath(*path.parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                with output.open("xb") as stream:
                    digest = _transfer_archive_file(source, stream)
            else:
                digest = _transfer_archive_file(source, None)
            if digest != metadata["sha256"]:
                raise SaveMigrationError("A file in the save archive failed its checksum.")


def _write_archive(path, bundle, manifest):
    with ZipFile(path, "x", ZIP_DEFLATED, compresslevel=3) as archive:
        for source in sorted(bundle.rglob("*")):
            if not source.is_file():
                continue
            name = source.relative_to(bundle).as_posix()
            _archive_path(name)
            with source.open("rb") as stream, archive.open(name, "w", force_zip64=True) as entry:
                checksum = _transfer_archive_file(stream, entry)
            manifest["files"][name] = {"sha256": checksum, "bytes": source.stat().st_size}
        archive.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")))
    with ZipFile(path) as archive:
        info, written = _manifest(archive)
        _verify_archive_files(archive, written)
    return info


def backup_save(installation, destination: Path, *, expected_version=None, progress=lambda _: None) -> BackupInfo:
    destination = plain(destination)
    if (not destination.name.lower().endswith(BACKUP_SUFFIX) or not destination.parent.is_dir()
            or destination.exists() or destination.is_relative_to(installation.root)):
        raise SaveMigrationError("Choose a new EveJS backup file outside the installation folder.")
    version = _installation_version(installation)
    if expected_version is not None and version != expected_version:
        raise SaveMigrationError("The installed EveJS version changed. Review the installation again.")
    definitions = _definitions(installation, version)
    progress("Checking that Game and Market are stopped…")
    with acquire_mod_lifecycle_lease(installation.root):
        storage = resolve_storage(installation.root, installation.settings)
        storage.require_offline()
        with TemporaryDirectory(prefix=".evejs-save-", dir=destination.parent) as workspace:
            work = Path(workspace)
            snapshot, bundle = work / "snapshot", work / "bundle"
            snapshot.mkdir()
            bundle.mkdir()
            progress("Capturing Game and Market together…")
            original = storage.action("capture", snapshot)
            for name in ("game", "market"):
                with TemporaryDirectory(dir=work) as stage:
                    _copy_sqlite(snapshot, name, Path(stage), bundle / name)
            for name in _DATA[2:]:
                if (snapshot / name).is_dir():
                    shutil.copytree(snapshot / name, bundle / name)
            schemas = _verify_databases(installation, version, storage, bundle)
            progress("Writing and verifying the save archive…")
            prepared = work / "verified.zip"
            info = _write_archive(prepared, bundle, {
                "format": _FORMAT, "version": version,
                "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "definitions": definitions, "schemas": schemas, "files": {},
            })
            storage.require_offline()
            if (_installation_version(installation) != version or _definitions(installation, version) != definitions
                    or storage.action("inventory") != original):
                raise SaveMigrationError("The playthrough changed during capture. Stop Game and Market and retry.")
            if os.name == "nt":
                prepared.rename(destination)
            else:
                os.link(prepared, destination)
    return info


def restore_save(installation, archive_path: Path, reviewed: BackupInfo, *, progress=lambda _: None) -> Path:
    version = _installation_version(installation)
    if version != reviewed.version:
        raise SaveMigrationError(f"Prepare an installation on EveJS {reviewed.version} to restore this backup.")
    root = installation.root
    with acquire_mod_lifecycle_lease(root):
        storage = resolve_storage(root, installation.settings)
        storage.require_offline()
        progress("Verifying the backup and destination save format…")
        # Stage independently of the destination so a bad archive creates no
        # restore snapshot or receipt inside the installation.
        with TemporaryDirectory(prefix="evejs-save-restore-") as directory:
            bundle = Path(directory)
            try:
                with ZipFile(plain(archive_path)) as archive:
                    info, manifest = _manifest(archive)
                    if info != reviewed or manifest["definitions"] != _definitions(installation, version):
                        raise SaveMigrationError("The backup or the destination’s save format changed. Review it again.")
                    if any(name.split("/")[0] not in storage.files for name in manifest["files"]):
                        raise SaveMigrationError("The destination lacks persistent storage for data in this backup.")
                    _verify_archive_files(archive, manifest, bundle)
            except (BadZipFile, KeyError, TypeError, ValueError, UnicodeError) as error:
                raise SaveMigrationError("The save backup is damaged or unsupported.") from error
            if _verify_databases(installation, version, storage, bundle) != manifest["schemas"]:
                raise SaveMigrationError("The archive databases differ from their declared schemas.")
            progress("Backing up the destination before restore…")
            area = plain(root / ".evejs-launcher/save-restores")
            target_backup = area / (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8])
            target_backup.mkdir(mode=0o700, parents=True)
            rollback = target_backup / "previous"
            rollback.mkdir()
            previous = storage.action("capture", rollback)
            if previous != bundle_inventory(rollback, storage.files):
                raise SaveMigrationError("The destination rollback copy could not be verified.")
            record = {"version": version, "backup": info.fingerprint, "previous": previous}
            receipt = target_backup / "restore.json"
            receipt.write_text(json.dumps(record | {"state": "ready"}), encoding="utf-8")
            try:
                storage.require_offline()
                if (_installation_version(installation) != version
                        or _definitions(installation, version) != manifest["definitions"]):
                    raise SaveMigrationError("The destination changed during restore preparation.")
                progress("Installing the verified Game and Market save…")
                storage.action("replace", bundle, expected=previous, incoming=bundle_inventory(bundle, storage.files))
            except Exception as error:
                raise SaveMigrationError(f"{error}\n\nDestination rollback copy\n{target_backup}") from error
            receipt.write_text(json.dumps(record | {"state": "restored"}), encoding="utf-8")
    return target_backup
