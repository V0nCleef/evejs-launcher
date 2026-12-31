"""One checked, launcher-managed Docker generation in a multi-world LU update."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
import hashlib
import logging
import os
from pathlib import Path
from threading import Event

from .lu_archive_review import _read
from .lu_docker_update import DockerWorldUpdater
from .lu_docker_update_journal import canonical_key, legacy_pending, read_profile_record
from .lu_installation import InstallCancelled, resolve_linux_parent
from .lu_release_archive import LUReleaseAsset
from .lu_review_workspace import ReviewWorkspace
from .lu_upgrade_mods import carry, review
from .lu_world_update import read_world_version
from .mod_lifecycle_lock import acquire_mod_lifecycle_lock
from .mod_preload_review import require_lu_market_isolation

log = logging.getLogger(__name__)


def _selected(root, settings, profile_id):
    if (not root.is_absolute() or ".." in root.parts or settings.get("installation_kind") != "living_universe"
            or settings.get("runtime_backend") != "docker_compose"
            or settings.get("docker_control_policy") != "managed"
            or not settings.get("evejs_root") or canonical_key(settings["evejs_root"]) != canonical_key(root)):
        raise ValueError("Select a launcher-managed Living Universe Docker playthrough.")
    return {**settings, "active_installation_profile": profile_id}


def check_eligible(root, settings, offer, *, profile_id, journal_dir):
    """Check only the pending records, never contact Docker from the selection list."""
    root = resolve_linux_parent(Path(root))
    selected = _selected(root, settings, profile_id)
    blocked = "Recover the interrupted Docker update before changing this playthrough."
    record = read_profile_record(journal_dir, profile_id)
    if record and not record.names_root(root):
        raise ValueError(blocked)
    folders = (root,) if record is None else (record.source_root, record.candidate_root)
    if any(legacy_pending(folder) for folder in folders):
        raise ValueError(blocked)
    for path in journal_dir.glob("*.json"):
        if path.stem != profile_id:
            other = read_profile_record(journal_dir, path.stem)
            if other and any(other.names_root(folder) for folder in folders):
                raise ValueError(blocked)
    if record is None:
        return ""
    if (record.state != "ready" or not record.mount_digest
            or record.candidate_version.get("lu") != offer.version
            or record.candidate_version.get("commit") != offer.commit):
        raise ValueError(blocked)
    updater = DockerWorldUpdater(root, selected, profile_id=profile_id, journal_dir=journal_dir)
    _require_offer(record, offer)
    if updater.can_resume:
        updater._require_source(record)
        return "resume"
    if updater.can_return and asdict(read_world_version(root)) == record.candidate_version:
        return "finish"
    raise ValueError(blocked)


def _require_offer(record, offer):
    # A tag can be repackaged without a new commit. Do not silently resume an
    # older artifact just because its version string and commit still match.
    from .lu_docker_update import load_download
    offer.check_contents(read_world_version(record.candidate_root), load_download(record.candidate_root))


def _verify_client(record, settings, progress):
    """Use the existing TQ and CA. Never install a new certificate during update."""
    from . import lu_docker_update as docker
    from .discovery import resolve_client_tq_path
    from .host import IS_LINUX
    from .lu_client_guard import check_start
    from .lu_docker import _check_proton_ca
    from .lu_numbered_receipt import verify_managed
    from .lu_setup_pair import require_pair

    root = record.candidate_root
    progress("Verifying the updated Docker installation and the selected EVE client…")
    verify_managed(root)
    check_start({**settings, "evejs_root": str(root)})
    client = resolve_client_tq_path(settings.get("client_path", ""))
    if not client or not require_pair(root, client):
        raise ValueError("Check the selected LU client before activating this update.")
    project = docker._existing_world(root)
    require_lu_market_isolation(root)
    _check_loaders(project)
    runner = docker._require_local(docker.DockerCommandRunner(), root)
    project.require_offline(runner)
    docker._require_volume(runner, project)
    if docker._image_id(runner, project) != record.candidate_image:
        raise ValueError("The Docker image changed before activation. Both worlds were kept.")
    if IS_LINUX:
        from .linux_client import require_client_trust
        from .linux_installation import LinuxInstallation
        from .lu_installation import same_directory

        setup = settings.get("linux_setup_root")
        if not setup:
            raise ValueError("Check the Proton client setup for this Docker playthrough.")
        donor = LinuxInstallation.load(setup)
        if (not same_directory(client, donor.client)
                or _read(root / "_local/certs/xmpp-ca-cert.pem", 65536)[0] !=
                   _read(donor.root / "_local/certs/xmpp-ca-cert.pem", 65536)[0]):
            raise ValueError("The Docker world and Proton setup use different client certificates.")
        require_client_trust(donor)
        _check_proton_ca(root, project.project, runner)
    else:
        from .lu_windows_client import prepare_certificate_tools
        from .stock_client_3724492 import check_stock_certificate

        prepare_certificate_tools(root, progress)
        check_stock_certificate(root, client)


def _loaders(root):
    from .local_mod_packages import LocalModPackages
    from .mod_manifest import active_loader_names, scan_mods
    from .mod_relationships import plan_mod_order

    mods = LocalModPackages(root).sort_mods_for_runtime(scan_mods(root))
    ordered = plan_mod_order(mods, backend="docker")
    selected = tuple(m for m in ordered.mods if m.active and m.supports_backend("docker"))
    ordered.require_valid(selected)
    return active_loader_names(selected)


def mod_identity(root):
    """Pin installed packages and the launcher-owned override, never old runtime IDs."""
    from .runtime.docker_mods import docker_mod_override_path

    snapshot = review(root, docker=True)
    if not snapshot.has_mods:
        return None
    path = docker_mod_override_path(root)
    override = None
    if os.path.lexists(path):
        from .lu_archive_review import _identity
        _identity(path.parent)
        content, _ = _read(path, 1024 * 1024)
        override = hashlib.sha256(content).hexdigest()
    return snapshot.digest, override


def _check_loaders(world):
    from .runtime.docker_mods import (attach_docker_mod_override, build_docker_mod_override,
                                      docker_mod_override_path)
    from .shared_mod_menu import capture_shared_menu

    selected = _loaders(world.root)
    target = attach_docker_mod_override(world.target)
    path = docker_mod_override_path(world.root)
    if not selected and not target.override_files:
        return selected
    menu = capture_shared_menu(world.root, selected)
    expected = build_docker_mod_override(world.root, selected, shared_menu_digest=menu.digest if menu else None)
    if (target.override_files != (path,) or
            _read(path, 1024 * 1024)[0] != expected.content.encode("utf-8")):
        raise ValueError("Apply the selected Docker mods before updating this playthrough.")
    return selected


def carry_mods(source, candidate, expected):
    """Regenerate absolute mounts, shared menus and loader order only in the new project."""
    from .runtime.docker_mods import apply_docker_mod_override, finalize_docker_mod_override
    from .service_status import DockerControlPolicy

    selected = _check_loaders(source)
    carry(source.root, candidate.root, expected, docker=True)
    require_lu_market_isolation(candidate.root)
    with acquire_mod_lifecycle_lock(candidate.root):
        if _loaders(candidate.root) != selected:
            raise ValueError("The Docker mod load order changed. The original world was kept.")
        if selected:
            policy = DockerControlPolicy.MANAGED
            result = apply_docker_mod_override(candidate.root, selected, policy=policy)
            finalize_docker_mod_override(result, policy=policy)
        if _check_loaders(candidate) != selected:
            raise ValueError("The Docker mod mounts could not be verified. The original world was kept.")


def _candidate(updater, archive, offer, progress, cancel, checkpoint, confirm_selection):
    if updater.interrupted:
        record = updater._record()
        if (not updater.can_resume or record.candidate_version.get("lu") != offer.version
                or record.candidate_version.get("commit") != offer.commit):
            raise ValueError("Recover the interrupted Docker update before changing this playthrough.")
        progress("Rechecking the previously prepared Docker copy…")
        return updater.resume(progress=progress)

    if archive is None:
        raise ValueError("The prepared Docker update changed. Check for updates again.")
    current = read_world_version(updater.root)
    if not offer.is_newer_than(current.lu, current.commit):
        raise ValueError("The selected LU package is not newer than this Docker world.")
    require_lu_market_isolation(updater.root)
    updater.mod_review = review(updater.root, docker=True)
    _check_loaders(updater.world)
    owner = ReviewWorkspace(docker_parent=updater.root.parent)
    updater.review_created = owner.created
    updater.review_transferred = lambda: setattr(owner, "transferred", True)
    transaction = None

    def reserve(record):
        nonlocal transaction
        checkpoint()
        transaction = record.transaction_id

    def stage(message):
        progress(message)
        if cancel.is_set():
            raise InstallCancelled("Update cancelled. Your original Docker world is still selected.")

    updater.before_reserve = reserve
    try:
        # The batch owns archive and its checksum. Only this verified extraction
        # can move into this project's newly reserved generation.
        plan = updater.preview(archive, owner.release, progress=progress, offer=offer, cancel=cancel)
        checkpoint()
        try:
            return updater.apply(plan, progress=stage)
        except InstallCancelled:
            # Stages are interruptible only between Docker commands. The apply
            # finally block first joins and stops any trial jobs it did launch.
            if transaction:
                record = updater._record()
                if (record is None or record.transaction_id != transaction
                        or record.state not in {"reserved", "preparing"}):
                    raise ValueError("The Docker update review changed. Both worlds were kept.")
                confirm_selection()
                updater.confirm_persisted_selection = confirm_selection
                updater.recover(expected=record)
            raise
    finally:
        updater.review_created = updater.review_transferred = updater.before_reserve = None
        try:
            owner.remove()
        except (OSError, ValueError):
            # An interrupted partial transfer must not lose unrecognized files.
            log.warning("Kept Docker review files for recovery in %s", owner.path, exc_info=True)


def upgrade(root: Path, settings: dict, archive: Path | None, offer: LUReleaseAsset,
            progress: Callable[[str], None], cancel: Event, *,
            profile_id: str, journal_dir: Path, confirm_selection: Callable[[], None],
            activate: Callable[[dict], Callable[[], None]]) -> dict:
    """Commit one offline playthrough. Both callbacks verify the same registry row.

    The caller persists only the selected row (plus its mirror if active).
    After that write, it returns a read-back check for the durable handoff.
    """
    root = resolve_linux_parent(Path(root))
    selected = _selected(root, settings, profile_id)
    offer.check_offer()

    def checkpoint():
        if cancel.is_set():
            raise InstallCancelled("Update cancelled. The original Docker playthrough is still selected.")
        confirm_selection()

    checkpoint()
    # Do not change the user's active global selection just to service an inactive row.
    check_eligible(root, settings, offer, profile_id=profile_id, journal_dir=journal_dir)
    updater = DockerWorldUpdater(root, selected, profile_id=profile_id, journal_dir=journal_dir)
    with acquire_mod_lifecycle_lock(root):
        checkpoint()
        guarded = updater._record()
        if updater.can_return:
            # Crash after saving the profile but before retiring its journal.
            if (guarded.candidate_version.get("lu") != offer.version
                    or guarded.candidate_version.get("commit") != offer.commit):
                raise ValueError("Finish recovering the selected Docker world before updating again.")
            updater._require_inputs(guarded)
            _require_offer(guarded, offer)
            _verify_client(guarded, selected, progress)
            updater.confirm_persisted_selection = confirm_selection
            updater.recover(expected=guarded)
            return updater._activation_settings(guarded, updater.world)
        change = _candidate(updater, archive, offer, progress, cancel, checkpoint, confirm_selection)
        target = Path(change["evejs_root"])
        token = change["lu_docker_transaction_id"]
        if (change.get("lu_docker_previous_root") != str(root) or not change.get("lu_docker_previous_image")
                or target.parent != root.parent or target == root):
            raise ValueError("The Docker rollback target could not be verified. Both worlds were kept.")
        updater.validate_activation(target, token)
        record = updater._record()
        updater._check_ready_identity(record, target, token)
        if not cancel.is_set():
            _require_offer(record, offer)
            _verify_client(record, selected, progress)
            updater._require_inputs(record)
            progress("Saving the verified Docker playthrough and keeping the previous world for rollback…")
        if cancel.is_set():
            # No profile write has started. Retire only this verified transaction
            # after checking the original image, volume and stopped services again.
            confirm_selection()
            updater.confirm_persisted_selection = confirm_selection
            updater.recover(expected=record)
            raise InstallCancelled("Update cancelled. Your original Docker world is still selected.")
        confirm_selection()
        # Cancellation is deferred across save + durable journal finalization.
        # A failed persistence check keeps the interlock and both generations.
        persisted = activate(dict(change))
        if not callable(persisted):
            raise ValueError("The launcher could not confirm the saved Docker playthrough. Recover the update.")
        persisted()
        updater.confirm_persisted_selection = persisted
        updater.finalize_activation(target, token)
        return change
