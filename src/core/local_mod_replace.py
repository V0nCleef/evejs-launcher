"""User-selected ZIP replacements for standalone loaders only.

The registry owns the folder and order, which stay put. Staging normalizes
the loader name before comparison. No package code or cleanup hooks run.
"""
from contextlib import contextmanager
from dataclasses import dataclass, replace
import logging
from pathlib import Path
import shutil
import uuid

from . import mod_updates as updates
from .local_mod_packages import LocalModPackages, REGISTRY_DIRECTORY, _component, _fingerprint, _ordinary
from .mod_evejs_compatibility import installed_evejs_version, supports_evejs
from .mod_lifecycle_lock import acquire_mod_lifecycle_lock
from .mod_manifest import ActivationKind, MANIFEST_FILENAME, Mod, scan_mods, set_mod_active_locked
from .mod_api_manifest import read_api_manifest
from .mod_activation_state import read_mod_activation_state, rebind_pending_activation, ActivationPhase
from .mod_runtime_state import mod_contract_sha256, mod_state_key
from .mod_preload_review import is_buyers, require_candidate
from .mod_relationships import plan_mod_order
from .mod_settings_schema import parse_settings_schema
from .mod_update_source import ModUpdateError, Version


@dataclass(frozen=True)
class ZipReplacement:
    root: Path
    source: Path
    folder: str
    mod_id: str
    name: str
    old_version: str
    new_version: str
    enabled: bool
    original: str
    candidate: str
    docker_identity: str | None
    record_id: str | None

    @property
    def downgrade(self):
        try:
            return Version.parse(self.new_version) < Version.parse(self.old_version)
        except ModUpdateError:
            return False


_SPECIAL = ("This mod needs its own installation or cleanup steps. "
            "Use Check mod updates or the author's installer.")
_CHANGED = "The ZIP or installed mod changed. Select the ZIP again to review it."


def _check_loader(descriptor, operation):
    if descriptor is None:
        return
    if (descriptor.kind != "loader" or descriptor.activation_strategy != "loader_rename"
            or descriptor.launcher_api or descriptor.docker or is_buyers(descriptor)):
        raise ModUpdateError(_SPECIAL)
    if operation.backend not in descriptor.supported_backends:
        raise ModUpdateError("This mod does not support the selected backend.")


def _docker_identity(operation):
    if operation.backend == "native":
        return None
    if operation.backend != "docker" or operation.docker_control_policy != "managed":
        raise ModUpdateError("Local ZIP updates require Native or managed Docker mode.")
    # A cold Docker Desktop or WSL engine can take longer than the CLI's
    # ten-second default. Use the same bounded wait as other host updates.
    return updates._offline_docker_update_identity(operation, host_update=True)


def _installed(packages, mod, operation):
    registry = packages._load()
    packages._no_pending(registry)
    if (not mod.valid or mod.descriptor_error or mod.activation_kind != ActivationKind.LOADER_RENAME
            or is_buyers(mod)):
        raise ModUpdateError(_SPECIAL)
    _check_loader(mod.api_descriptor, operation)
    record = packages._standalone_mod(mod, registry)
    if record and (record.cleanup or record.package_kind != "loader"
                   or record.public_descriptor != bool(mod.api_descriptor)):
        raise ModUpdateError(_SPECIAL)
    return record.record_id if record else None


@contextmanager
def _stage(packages, preview, mod, operation):
    stage = packages._path(REGISTRY_DIRECTORY / "staging" / uuid.uuid4().hex)
    stage.parent.mkdir(parents=True, exist_ok=True)
    try:
        packages._copy_package(preview, stage)
        packages._standalone_files(stage)
        candidate = read_api_manifest(packages.root, stage) if (stage / MANIFEST_FILENAME).exists() else None
        if bool(candidate) != bool(mod.api_descriptor) or (candidate and candidate.id != mod.id):
            raise ModUpdateError("The ZIP and installed mod have different identities.")
        _check_loader(candidate, operation)
        if candidate:
            if candidate.settings:
                parse_settings_schema(candidate.settings)
            if not supports_evejs(candidate.evejs_versions, installed_evejs_version(packages.root)):
                raise ModUpdateError("This ZIP does not declare support for the installed EveJS version.")
            require_candidate(candidate, operation)
        set_mod_active_locked(Mod(mod.name, stage, preview.active, evejs_root=packages.root), mod.active)
        proposed = replace(mod, api_descriptor=candidate, version=candidate.version if candidate else "")
        plan_mod_order([proposed if m.path == mod.path else m for m in scan_mods(packages.root)],
                       backend=operation.backend).require_valid([proposed])
        yield stage, proposed.version
    finally:
        if stage.exists():
            packages._discard_stage(stage)


def _match(packages, preview, operation):
    if updates.pending_updates(packages.root):
        raise ModUpdateError("Recover the interrupted mod update before adding another ZIP.")
    matches = [m for m in scan_mods(packages.root)
               if m.id.casefold() == preview.mod_id.casefold()
               or m.path.name.casefold() == preview.folder_name.casefold()]
    if not matches:
        return None
    if len(matches) != 1 or matches[0].id != preview.mod_id:
        raise ModUpdateError("The ZIP does not match exactly one installed mod. No files were replaced.")
    mod = matches[0]
    if (not preview.has_loader or preview.package_kind != "loader"
            or preview.public_descriptor != bool(mod.api_descriptor)):
        raise ModUpdateError(_SPECIAL)
    if preview.source.is_relative_to(mod.path):
        raise ModUpdateError("Move the ZIP outside the mod folder before replacing it.")
    record_id = _installed(packages, mod, operation)
    intent = read_mod_activation_state(packages.root).for_mod(mod_state_key(mod))
    if intent and (intent.phase is not ActivationPhase.PENDING_RESTART or intent.desired != mod.active
                   or intent.contract_sha256 != mod_contract_sha256(mod)):
        raise ModUpdateError("Resolve the pending activation error before replacing this mod.")
    return mod, record_id


def review_zip(preview, operation):
    """Return None for a first install. Leave no staged files across the prompt."""
    packages = LocalModPackages(operation.evejs_root)
    with acquire_mod_lifecycle_lock(packages.root):
        match = _match(packages, preview, operation)
        if not match:
            return None
        mod, record_id = match
        with _stage(packages, preview, mod, operation) as (stage, version):
            old = _fingerprint(mod.path, packages.limits)
            new = _fingerprint(stage, packages.limits)
            if old == new:
                raise ModUpdateError("This exact mod is already installed. No files were changed.")
            return ZipReplacement(packages.root, preview.source, mod.path.name, mod.id, mod.name,
                                  mod.version, version, mod.active, old, new, _docker_identity(operation), record_id)


def _finish(journal, data, phase, packages, obsolete, digest):
    # Older launchers can read terminal records, but must refuse an unfinished swap.
    updates._save(journal, dict(data, schemaVersion=1, phase=phase))
    try:
        if obsolete.exists() and _fingerprint(obsolete, packages.limits) == digest:
            shutil.rmtree(obsolete)
    except (OSError, RuntimeError, ValueError):
        logging.getLogger(__name__).warning("Retained temporary mod folder at %s", obsolete)


def _rollback(journal, data, packages, operation, *, immediate=False):
    folder = _component(data["folder"])
    target = packages._path(Path("mods") / folder)
    previous = packages._path(journal.parent.relative_to(packages.root) / "previous")
    rejected = packages._path(journal.parent.relative_to(packages.root) / "rejected")
    old, new = data["oldFingerprint"], data["newFingerprint"]
    if (not all(updates.sha256_hex(h) for h in (old, new)) or old == new
            or type(data["enabled"]) is not bool or not data["modId"]):
        raise ModUpdateError("Invalid local ZIP recovery record.")
    if previous.exists():
        if _fingerprint(previous, packages.limits) != old:
            raise ModUpdateError("The original backup changed. Keep both folders for manual recovery.")
        packages._standalone_files(previous)
        descriptor = read_api_manifest(packages.root, previous) if (previous / MANIFEST_FILENAME).exists() else None
        _check_loader(descriptor, operation)
        if (descriptor.id if descriptor else folder) != data["modId"]:
            raise ModUpdateError("The backup belongs to a different mod.")
        if target.exists():
            if rejected.exists() or _fingerprint(target, packages.limits) != new:
                raise ModUpdateError("The current folder changed. Keep both folders for manual recovery.")
            if not immediate:
                current = updates._current(packages.root, target)
                if (current.id != data["modId"] or _installed(packages, current, operation) != data["recordId"]):
                    raise ModUpdateError("The installed mod no longer matches the recovery record.")
            target.rename(rejected)
        previous.rename(target)
    restored = updates._current(packages.root, target)
    if (restored.id != data["modId"] or restored.active != data["enabled"]
            or _fingerprint(target, packages.limits) != old
            or _installed(packages, restored, operation) != data["recordId"]):
        raise ModUpdateError("The original mod could not be verified. Keep the recovery files.")
    if "newContract" in data:
        rebind_pending_activation(restored, data["newContract"])
    _finish(journal, data, "rolled_back", packages, rejected, new)


def recover_local_zip(journal, data, operation, guard):
    packages = LocalModPackages(operation.evejs_root)
    with acquire_mod_lifecycle_lock(packages.root):
        if data["dockerTargetIdentity"] != _docker_identity(operation):
            raise ModUpdateError("Return to the original runtime and Docker project to recover this mod.")
        guard()
        _rollback(journal, data, packages, operation)


def replace_zip(review, operation, *, guard):
    packages = LocalModPackages(operation.evejs_root)
    if review.root != packages.root:
        raise ModUpdateError(_CHANGED)
    guard()
    with updates._update_lease(packages.root), acquire_mod_lifecycle_lock(packages.root):
        _ordinary(review.source, directory=False)
        preview = packages.inspect(review.source)
        match = _match(packages, preview, operation)
        if not match:
            raise ModUpdateError(_CHANGED)
        mod, record_id = match
        if (mod.path.name, mod.id, mod.active, record_id) != (
                review.folder, review.mod_id, review.enabled, review.record_id):
            raise ModUpdateError(_CHANGED)
        with _stage(packages, preview, mod, operation) as (stage, version):
            if (_docker_identity(operation) != review.docker_identity or version != review.new_version
                    or _fingerprint(stage, packages.limits) != review.candidate
                    or _fingerprint(mod.path, packages.limits) != review.original):
                raise ModUpdateError(_CHANGED)
            guard()
            job = packages._path(updates.UPDATE_ROOT / uuid.uuid4().hex)
            job.mkdir(parents=True)
            journal, backup = job / "update.json", job / "previous"
            data = dict(schemaVersion=updates.LOCAL_ZIP_SCHEMA, phase="swapping", packageKind="loader",
                        folder=review.folder, modId=review.mod_id, recordId=record_id, enabled=review.enabled,
                        dockerTargetIdentity=review.docker_identity, oldFingerprint=review.original,
                        newFingerprint=review.candidate, oldVersion=review.old_version, newVersion=version)
            previous_contract = mod_contract_sha256(mod)
            updates._save(journal, data)
            try:
                mod.path.rename(backup)
                stage.rename(mod.path)
                installed = updates._current(packages.root, mod.path)
                if (installed.id != review.mod_id or installed.active != review.enabled
                        or installed.version != version or _installed(packages, installed, operation) != record_id
                        or _fingerprint(mod.path, packages.limits) != review.candidate):
                    raise ModUpdateError("Could not verify the installed mod.")
                data["newContract"] = mod_contract_sha256(installed)
                if data["newContract"] != previous_contract:
                    updates._save(journal, data)
                    rebind_pending_activation(installed, previous_contract)
                _finish(journal, data, "complete", packages, backup, review.original)
            except Exception as error:
                try:
                    _rollback(journal, data, packages, operation, immediate=True)
                except Exception as recovery_error:
                    logging.getLogger(__name__).exception("Local mod recovery pending at %s", journal)
                    raise ModUpdateError("Replacement failed. Keep the mod and backup folders. "
                                         "Use Recover mod update in Mods before retrying.") from recovery_error
                raise ModUpdateError(f"The original mod is back in place. {error}") from error
