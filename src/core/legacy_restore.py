"""Explicit recovery of an interrupted pre-journal restore. No startup writes."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

from . import save_backup as backup
from .mod_lifecycle_lock import acquire_mod_lifecycle_lease
from .restore_history import restore_state
from .save_migration_storage import SaveMigrationError, bundle_inventory, plain, resolve_storage


@dataclass(frozen=True)
class Review:
    token: str
    receipt: str
    runtime: str
    needs_archive: bool
    same: bool


def _check(condition, detail):
    if not condition:
        raise SaveMigrationError(detail)


def _fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _archive(installation, path, storage, record, definitions):
    with TemporaryDirectory(prefix="evejs-legacy-incoming-") as work:
        bundle = Path(work)
        with ZipFile(plain(path)) as archive:
            info, manifest = backup._manifest(archive)
            _check(info.fingerprint == record["backup"] and info.version == record["version"]
                   and manifest["definitions"] == definitions
                   and all(f.split("/")[0] in storage.files for f in manifest["files"]),
                   "Choose the same save backup used in the interrupted restore.")
            backup._verify_archive_files(archive, manifest, bundle)
        _check(backup._verify_databases(installation, info.version, storage, bundle) == manifest["schemas"],
               "The incoming Game and Market do not match the archive.")
        return bundle_inventory(bundle, storage.files)


def _review(installation, identity, archive, progress):
    root = plain(installation.root)
    _check(identity and restore_state(root) == ("legacy", identity), "The restore record changed.")
    name, receipt_hash = identity
    directory = plain(root / ".evejs-launcher/save-restores" / name)
    receipt = directory / "restore.json"
    raw = backup._read_record(receipt)
    _check(hashlib.sha256(raw).hexdigest() == receipt_hash, "The restore record changed.")
    data = json.loads(raw)
    version = backup._installation_version(installation, recovering=True)
    _check(data["version"] == version and isinstance(data["backup"], str)
           and backup._SHA.fullmatch(data["backup"]), "The previous restore cannot be identified.")
    definitions = backup._definitions(installation, version)
    storage = resolve_storage(root, installation.settings)
    storage.require_offline()
    layout = backup._layout(storage)
    previous = data["previous"]
    _check(isinstance(previous, dict) and set(previous) == set(storage.files)
           and all(h is None or isinstance(h, str) and backup._SHA.fullmatch(h) for h in previous.values())
           and previous.get("game") and previous.get("market"),
           "This backup does not identify a complete Game and Market pair.")
    snapshot = plain(directory / "previous")
    _check({f.name for f in snapshot.iterdir()} == {k for k, h in previous.items() if h}
           and bundle_inventory(snapshot, storage.files) == previous, "The previous save has changed.")
    progress("Checking the original backup and the selected playthrough…")
    current = storage.action("inventory")
    same = current == previous
    record = dict(version=version, backup=data["backup"], previous=previous, incoming=current,
                  root=str(root), layout=layout, target=name, definitions=definitions, legacy=receipt_hash)
    review = Review(_fingerprint([record, installation.name, installation.settings]), name,
                    storage.project or "Native", not same and archive is None, same)
    if not review.needs_archive:
        # Validate a detached, consolidated copy only. Preserve every original sidecar.
        with TemporaryDirectory(prefix="evejs-legacy-check-") as work:
            for key in ("game", "market"):
                with TemporaryDirectory(dir=work) as stage:
                    backup._copy_sqlite(snapshot, key, Path(stage), Path(work) / key)
            backup._verify_databases(installation, version, storage, Path(work))
        if not same:
            intended = _archive(installation, archive, storage, data, definitions)
            evidence = storage.action("legacy", expected=previous, incoming=intended)
            _check(current == evidence, "The partial swap could not be verified.")
    storage.require_offline()
    _check(restore_state(root) == ("legacy", identity) and backup._layout(storage) == layout
           and backup._definitions(installation, version) == definitions
           and backup._installation_version(installation, recovering=True) == version
           and bundle_inventory(snapshot, storage.files) == previous and storage.action("inventory") == current,
           "The storage or files changed during the review.")
    return review, record, storage, directory, raw


def inspect_legacy(installation, identity, archive=None, *, progress=lambda _: None):
    with acquire_mod_lifecycle_lease(installation.root):
        return _review(installation, identity, archive, progress)[0]


def verify_plan(directory, plan):
    saved = plain(directory / ("review-" + plan["legacy"]))
    allowed = {k + suffix for k in ("game", "market") for suffix in ("", "-wal", "-shm", "-journal")}
    allowed.update(("images", "skins"))
    _check(isinstance(plan["incoming"], dict) and set(plan["incoming"]) <= allowed
           and set(plan["incoming"]) >= {"game", "market"}, "Invalid recovery files.")
    original = backup._read_record(saved / "original.json")
    _check(hashlib.sha256(original).hexdigest() == plan["legacy"]
           and json.loads(original) == dict(state="ready", backup=plan["backup"], version=plan["version"],
                                           previous=plan["previous"])
           and json.loads(backup._read_record(saved / "plan.json")) == plan,
           "The approved recovery plan changed.")
    current = backup._read_record(directory / "restore.json")
    _check(hashlib.sha256(current).hexdigest() == plan["legacy"]
           or json.loads(current) == dict(plan, state="recovered"), "The old restore record changed.")
    _check(bundle_inventory(plain(saved / "interrupted"), plan["incoming"]) == plan["incoming"],
           "The saved copy of the interrupted files has changed.")


def apply_legacy(installation, identity, archive, accepted, *, progress=lambda _: None):
    with acquire_mod_lifecycle_lease(installation.root):
        checked, plan, storage, directory, raw = _review(installation, identity, archive, progress)
        _check(not checked.needs_archive and checked == accepted, "The reviewed playthrough changed.")
        pending = directory.parent / "restore.pending"
        saved = directory / ("review-" + plan["legacy"])
        if not saved.exists():
            stage = directory / ("evidence-" + uuid4().hex)
            stage.mkdir(mode=0o700)
            with (stage / "original.json").open("xb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            backup._begin(stage / "plan.json", plan)
            (stage / "interrupted").mkdir()
            _check(storage.action("capture", stage / "interrupted") == plan["incoming"],
                   "The playthrough changed while making a safety copy.")
            _check(not saved.exists() and not saved.is_symlink(), "The safety copy already exists.")
            stage.rename(saved)
            backup._sync(directory)
        verify_plan(directory, plan)
        storage.require_offline()
        _check(restore_state(installation.root) == ("legacy", identity)
               and backup._layout(storage) == plan["layout"]
               and storage.action("inventory") == plan["incoming"]
               and bundle_inventory(directory / "previous", storage.files) == plan["previous"],
               "The playthrough changed before recovery.")
        token = backup._begin(pending, plan)
        backup._sync(pending.parent)
    return backup.recover_previous(installation, token, progress=progress)
