"""Read-only inventory for the Mods page, suitable for a background worker."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .dlss5 import discover_dlss5_client_mod
from .local_mod_packages import (
    LocalModPackages, LocalModRecord, LocalModRegistryConflict,
    RegistryRelocationPreview, RegistryRepairPreview,
)
from .mod_activation_state import ModActivationState, read_mod_activation_state
from .mod_api_runtime import public_package_owns_legacy_folder
from .mod_management import (
    ManagedModRegistration, ModManagementError, ModNotManagedError,
    managed_mod_registry_path, read_managed_mod_registration,
)
from . import mod_management
from .mod_manifest import ActivationKind, Mod, scan_mods
from .mod_relationships import plan_mod_order


def folder_key(mod: Mod) -> str:
    return str(mod.path.resolve()).casefold()


@dataclass(frozen=True)
class ModInventory:
    root: str
    mods: tuple[Mod, ...] = ()
    activation_state: ModActivationState | None = None
    state_error: str = ""
    management: dict[str, ManagedModRegistration] = field(default_factory=dict)
    management_errors: dict[str, str] = field(default_factory=dict)
    local_records: dict[str, LocalModRecord] = field(default_factory=dict)
    local_removable: frozenset[str] = frozenset()
    quarantined: tuple[LocalModRecord, ...] = ()
    registry_error: str = ""
    recovery_pending: bool = False
    update_recovery_pending: bool = False
    evejs_version: str | None = None
    relocation_preview: RegistryRelocationPreview | None = None
    updater_warning: str = ""
    # Informational only: never blocks Apply. Names registered mods whose
    # folder vanished while the same mod id appeared in another folder.
    moved_mod_notice: str = ""
    registry_conflict: bool = False
    registry_repair_preview: RegistryRepairPreview | None = None
    registry_repair_error: str = ""
    preload_reviews: dict = field(default_factory=dict)


def load_mod_inventory(root: str, *, selected_lu: bool = False) -> ModInventory:
    if not root.strip() or not Path(root).is_dir():
        return ModInventory(root)
    mods = scan_mods(root)
    from .mod_evejs_compatibility import installed_evejs_version
    evejs_version = installed_evejs_version(root)
    if not public_package_owns_legacy_folder(root, "mods/DLSS5", mods=mods):
        legacy_client = discover_dlss5_client_mod(root)
        if legacy_client is not None:
            mods.append(legacy_client)
    state, state_error, registry_error = None, "", ""
    try:
        state = read_mod_activation_state(root)
    except (OSError, ValueError) as exc:
        state_error = str(exc)
    management, errors, local = {}, {}, {}
    removable, quarantined = set(), ()
    pending = False
    update_pending = False
    relocation_preview = None
    relocation_preview_error = ""
    relocation_conflict = False
    moved_mod_notice = ""
    registry_conflict = False
    registry_repair_preview = None
    registry_repair_error = ""
    try:
        from .mod_updates import pending_updates
        update_pending = bool(pending_updates(root))
    except (OSError, ValueError, RuntimeError) as exc:
        registry_error = str(exc)
        update_pending = True
    try:
        packages = LocalModPackages(root)
        try:
            relocation_preview = packages.relocation_preview()
        except (OSError, ValueError, RuntimeError) as exc:
            # Ordinary roots, invalid copied registries, and unsafe/pending
            # copies all continue through the normal strict ownership path.
            relocation_preview = None
            relocation_preview_error = str(exc)
            relocation_conflict = isinstance(exc, LocalModRegistryConflict)
        if relocation_preview is None:
            mods = packages.sort_mods(mods)
        else:
            # A valid copied registry can supply ordering for display, but
            # its records do not grant removal ownership before confirmation.
            mods = packages.sort_mods_for_runtime(mods)
        plan = plan_mod_order(mods)
        mods = list(plan.mods)
        if plan.issues:
            state_error = "\n".join(filter(None, [state_error, *(issue.message for issue in plan.issues)]))
        records = () if relocation_preview is not None else packages.records()
        local = {str((Path(root) / record.relative_path).resolve()).casefold(): record
                 for record in records if record.status == "installed"}
        quarantined = tuple(record for record in records if record.status == "quarantined")
        pending = any(record.transaction is not None for record in records)
        moved_mod_notice = _moved_mod_notice(root, records, mods)
        if moved_mod_notice and not (pending or update_pending):
            try:
                registry_repair_preview = packages.registry_repair_preview()
            except (OSError, ValueError, RuntimeError):
                # Missing files with recovery state remain visible in the
                # notice and cannot be forgotten from the inventory.
                pass
        for mod in mods:
            if packages.can_manage(mod):
                removable.add(folder_key(mod))
    except (OSError, ValueError, RuntimeError) as exc:
        # Strict ownership rejects foreign roots. When preview found a more
        # useful reason (such as pending recovery), keep that diagnostic.
        failure = (
            relocation_preview_error
            if relocation_preview_error
            and "belongs to another EveJS root" in str(exc)
            else str(exc)
        )
        details = [message for message in (registry_error, failure) if message]
        registry_error = "\n".join(dict.fromkeys(details))
        relocation_preview = None
        if isinstance(exc, LocalModRegistryConflict) or relocation_conflict:
            registry_conflict = True
            try:
                registry_repair_preview = packages.registry_repair_preview()
            except (OSError, ValueError, RuntimeError) as repair_exc:
                registry_repair_error = str(repair_exc)
    for mod in mods:
        key = folder_key(mod)
        if mod.activation_kind is ActivationKind.CLIENT_PACKAGE:
            continue
        try:
            managed_mod_registry_path(mod.id)
        except ModManagementError:
            continue
        try:
            management[key] = mod_management.read_managed_mod_registration(mod)
        except ModNotManagedError:
            pass
        except ModManagementError as exc:
            errors[key] = str(exc)
    from .mod_preload_review import inspect_preload, review_subject
    reviews = {folder_key(m): review for m in mods if m.valid
               and (review := inspect_preload(review_subject(m), selected_lu=selected_lu)) is not None}
    return ModInventory(root, tuple(mods), state, state_error, management, errors,
                        local, frozenset(removable), quarantined, registry_error, pending, update_pending,
                        evejs_version, relocation_preview, moved_mod_notice=moved_mod_notice,
                        registry_conflict=registry_conflict, registry_repair_preview=registry_repair_preview,
                        registry_repair_error=registry_repair_error, preload_reviews=reviews)


def _moved_mod_notice(root: str, records, mods) -> str:
    """Explain missing registrations without guessing or changing ownership."""
    base = Path(root).resolve()
    mods_root = base / "mods"
    lines = []
    def label(value):
        text = "".join(" " if ch.isspace() else ch for ch in str(value))
        return text[:160] + ("..." if len(text) > 160 else "")
    for record in records:
        if record.status != "installed":
            continue
        try:
            original = base / record.relative_path
            if (not original.resolve().is_relative_to(mods_root)
                    or original.exists() or original.is_symlink() or original.is_junction()):
                continue
            if len(lines) == 5:
                lines.append("More missing registered folders need review.")
                break
            moved = set()
            for mod in mods:
                if mod.id.casefold() != record.mod_id.casefold() or not getattr(mod, "valid", True):
                    continue
                path = mod.path.resolve()
                if path.is_relative_to(mods_root) and path.is_dir():
                    moved.add(path.relative_to(base).as_posix())
        except (OSError, RuntimeError):
            # This optional notice must not turn an inventory read into failure.
            continue
        message = f"Registered folder {label(record.relative_path)} is missing. "
        if len(moved) == 1:
            message += f"The same mod ID is present in {label(next(iter(moved)))}. "
        # Legacy loader IDs change with their folder name; a missing-folder
        # notice still helps without inventing a mapping to another package.
        lines.append(message + "Review the mod setup before applying.")
    return "\n".join(lines)
