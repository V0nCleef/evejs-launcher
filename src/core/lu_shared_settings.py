"""Carry a playthrough's explicit settings source across a verified LU move."""
from __future__ import annotations

import logging
from pathlib import Path

from src import config
from .lu_installation import resolve_linux_parent

log = logging.getLogger(__name__)


def shared_source_move(settings: dict, previous_root: Path, new_root: Path) -> dict:
    """Derive a settings change from the saved profile, never from updater input."""
    if (settings.get("installation_kind") != "living_universe" or previous_root == new_root
            or not previous_root.is_absolute() or not new_root.is_absolute()):
        return {}
    saved = settings.get("shared_settings_source")
    source = config.normalize_shared_settings_source(saved)
    if not source or source != saved:
        return {}
    # The settings page stores the resolved server folder. Only canonicalize
    # the vetted installation, never the path of a potentially unrelated source.
    bound = Path(source["evejs_root"])
    if bound != previous_root and bound != resolve_linux_parent(previous_root):
        return {}
    return {"shared_settings_source": {**source, "evejs_root": str(new_root)}}


def _docker_predecessor(settings, profile, root):
    from .lu_docker import COMPOSE_NAME, _project
    from .lu_docker_update_journal import (
        activated_record, CANDIDATE_STAMP, docker_update_pending, read_profile_record, require_candidate_stamp,
    )
    from .lu_world_update import _read_json

    directory = config.CONFIG_DIR / "lu-docker-updates"
    previous = Path(settings["lu_docker_previous_root"])
    if (not previous.is_absolute() or previous.drive.startswith("\\\\") or ".." in previous.parts
            or settings.get("docker_control_policy") != "managed"
            or settings.get("docker_project_name") != _project(root)
            or Path(settings["docker_compose_file"]) != root / COMPOSE_NAME
            or read_profile_record(directory, profile) is not None
            or docker_update_pending(root, directory) or docker_update_pending(previous, directory)):
        return None
    tx = settings["lu_docker_transaction_id"]
    if tx:
        candidate, source = root, previous
    else:
        # A normal rollback drops the transaction ID. Prove the reverse
        # relationship using the candidate stamp and the completed receipt.
        candidate, source = previous, root
        tx = _read_json(previous, CANDIDATE_STAMP)["transaction_id"]
    record = activated_record(directory, profile, candidate, tx)
    if (record is None or record.source_root != source
            or settings["lu_docker_previous_image"] !=
               (record.source_image if candidate == root else record.candidate_image)):
        return None
    require_candidate_stamp(record)
    return previous


def verified_previous_root(settings: dict) -> Path | None:
    """Prove the last LU switch. A matching pilot or a similar path is not a receipt."""
    if (settings.get("installation_kind") != "living_universe" or settings.get("installation_profile_error")
            or "lu_recovery_return" in settings):
        return None
    try:
        from .lu_batch import _HISTORY, _identity, _overlap
        from .lu_world_update import read_world_version, recovery_pending

        profile = settings["active_installation_profile"]
        root = Path(settings["evejs_root"])
        if not root.is_absolute() or root.drive.startswith("\\\\") or ".." in root.parts:
            return None
        if settings["runtime_backend"] == "native":
            record = settings.get(_HISTORY, {}).get(profile)
            if not isinstance(record, dict) or Path(record["current"]) != root:
                return None
            previous = Path(record["restore"]["evejs_root"])
            if (not previous.is_absolute() or previous.drive.startswith("\\\\") or ".." in previous.parts
                    or list(_identity(root)) != record["current_id"]
                    or list(_identity(previous)) != record["previous_id"]
                    or not record["version"] or read_world_version(previous).lu != record["version"]
                    or not read_world_version(root).lu):
                return None
        elif settings["runtime_backend"] == "docker_compose" and settings.get("lu_docker_previous_root"):
            previous = _docker_predecessor(settings, profile, root)
            if previous is None:
                return None
            _identity(previous)
            _identity(root)
        else:
            return None
        if _overlap(previous, root) or recovery_pending(root) or recovery_pending(previous):
            return None
        active = []
        for entry in settings["installation_profiles"]:
            registered = entry["settings"]["evejs_root"]
            if entry["id"] == profile:
                active.append(entry["settings"])
            elif registered and (_overlap(previous, Path(registered)) or _overlap(root, Path(registered))):
                return None
        if len(active) != 1 or any(active[0][key] != settings[key]
                                   for key in ("evejs_root", "installation_kind", "runtime_backend")):
            return None
        return previous
    except (AttributeError, KeyError, TypeError, OSError, ValueError, RuntimeError):
        # An absent/replaced previous world cannot authorize a reassignment.
        return None


def previous_profile_for_launch(settings, selection):
    """Keep the former client namespace available only to its own updated world."""
    from dataclasses import replace
    from .groups import installation_group_identity
    from .lu_batch import _HISTORY
    from .lu_docker import _project
    from .runtime.data import RuntimeDataSelection
    from .runtime.docker_compose import game_store_identity
    from .shared_settings_profile import PreviousProfile

    previous = verified_previous_root(settings)
    if previous is None:
        return None
    if settings["runtime_backend"] == "native":
        saved = settings[_HISTORY][settings["active_installation_profile"]]["restore"]
        client = settings.get("client_path")
        if (not isinstance(client, str) or not Path(client).is_absolute()
                or not isinstance(saved.get("client_path"), str) or Path(saved["client_path"]) != Path(client)):
            return None
        return PreviousProfile(str(previous))

    def store(root):
        return game_store_identity("volume", _project(root) + "-world", "gameStore")

    if (not isinstance(selection, RuntimeDataSelection)
            or selection.group_identity != store(Path(settings["evejs_root"]))
            or not isinstance(selection.target_identity, str) or not selection.target_identity.startswith("docker:")):
        return None
    old = replace(selection, group_identity=store(previous))
    return PreviousProfile(str(previous), storage_identity=installation_group_identity(settings, old))


def recover_shared_source(settings: dict, accounts) -> dict | None:
    """Repair older launcher selections only after the current roster was accepted."""
    saved = settings.get("shared_settings_source")
    if settings.get("installation_kind") != "living_universe" or not saved:
        return None
    source = config.normalize_shared_settings_source(saved)
    if not source or source != saved or Path(source["evejs_root"]) == Path(settings["evejs_root"]):
        return None
    owners = [(account.account_id, account.username) for account in accounts for pilot in account.characters
              if pilot.char_id == source["character_id"]]
    if owners != [(source["account_id"], source["username"])]:
        return None
    previous = verified_previous_root(settings)
    if previous is None:
        return None
    change = shared_source_move(settings, previous, Path(settings["evejs_root"]))
    if not change:
        return None
    from .lu_batch import _disk
    try:
        # The updater may have saved another generation while the roster loaded.
        # Re-read both the registry and its mirror. Never save a stale GUI draft.
        current = _disk(settings)
        if current.get("shared_settings_source") != saved or current.get("evejs_root") != settings["evejs_root"]:
            return None
        current.update(change)
        config.save(current)
    except (KeyError, OSError, TypeError, ValueError, StopIteration):
        log.warning("Could not verify the saved LU profile after the update. Select it in Settings > Client.")
        return None
    log.info("Restored the selected character profile after a verified Living Universe update.")
    return current
