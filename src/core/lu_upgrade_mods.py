"""Preserve checked local packages across LU generations without running mod code.

The caller owns the stopped source and the unpublished destination. Runtime
receipts, activation journals, helpers and old host/image bindings are never
adopted. The ordinary startup gates still run on the new installation.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat

from .lu_archive_review import _identity
from .local_mod_packages import LocalModPackages
from .mod_activation_state import ActivationPhase
from .mod_inventory import load_mod_inventory
from .mod_preload_review import active_reviews
from .mod_runtime_state import mod_contract_sha256, mod_state_key
from .path_identity import entry_info

_REGISTRY = "_local/launcher-mods/registry.json"
_CHANGED = "The installed mods or their settings changed. Stop the playthrough and check for updates again."
_UNSAFE = "The mod data contains a link, unsafe file or conflicting destination. The original installation was kept."
_RESERVED = {"certs", "gamestore", "sde", "logs", "downloads", "images", "skinr", "chat",
             "lumonitor", "client-records", "lu-install", "lu-update", "launcher-mods", "launcher-mod-updates",
             "lu-launcher-setup", "launcher-updater-preservation", "managed-host-update-lock"}


@dataclass(frozen=True)
class ModSnapshot:
    digest: str
    has_mods: bool
    files: tuple[tuple[str, str], ...]
    states: tuple[tuple, ...]


def _file(path):
    info = entry_info(path)
    if (getattr(info, "st_file_attributes", 0) & 0x400 or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1 or not info.st_ino):
        raise ValueError(_UNSAFE)
    return info


def _digest(path, destination=None):
    info = _file(path)
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError(_CHANGED)
        if destination is not None:
            with destination.open("xb") as out:
                shutil.copyfileobj(stream, out, length=1024 * 1024)
            shutil.copymode(path, destination, follow_symlinks=False)
        else:
            result = hashlib.file_digest(stream, "sha256").hexdigest()
    after = _file(path)
    if (not os.path.samestat(info, after) or info.st_mtime_ns != after.st_mtime_ns
            or info.st_size != after.st_size):
        raise ValueError(_CHANGED)
    return _digest(destination) if destination is not None else result


def _tree(root, start):
    if not os.path.lexists(start):
        return
    stack = [start]
    while stack:
        path = stack.pop()
        _identity(path.parent)
        if stat.S_ISDIR(entry_info(path).st_mode):
            _identity(path)
            stack.extend(path.iterdir())
        else:
            yield path.relative_to(root).as_posix(), _digest(path)


def _inventory(root, docker):
    inventory = load_mod_inventory(str(root), selected_lu=True)
    if (inventory.registry_error or inventory.state_error or inventory.recovery_pending or
            inventory.update_recovery_pending or inventory.relocation_preview or inventory.quarantined
            or inventory.registry_conflict or inventory.management_errors or inventory.management
            or inventory.moved_mod_notice):
        raise ValueError("Finish pending mod changes or repair the mod registry before updating this playthrough.")
    # A fully committed toggle may still be awaiting a runtime confirmation.
    # Carry the actual loader/config bytes, never the old activation journal.
    if inventory.activation_state and inventory.activation_state.intents:
        by_key = {mod_state_key(m): m for m in inventory.mods if m.valid}
        for intent in inventory.activation_state.intents:
            mod = by_key.get(intent.id)
            if (not mod or intent.phase is not ActivationPhase.PENDING_RESTART or intent.error_code
                    or intent.desired is not mod.active or intent.contract_sha256 != mod_contract_sha256(mod)):
                raise ValueError("Resolve the pending mod activation before updating this playthrough.")
    backend = "docker" if docker else "native"
    for mod in inventory.mods:
        if not mod.valid or mod.descriptor_error or mod.path.parent != root / "mods":
            raise ValueError(f"Check the package and location of {mod.name} before updating.")
        desc = mod.api_descriptor
        if mod.active and backend not in mod.supported_backends:
            raise ValueError(f"{mod.name} is enabled for a different backend. Check this mod before updating.")
        if docker and desc and desc.docker and desc.docker.image is not None:
            raise ValueError(f"{mod.name} needs a new Docker image binding. Update it separately first.")
    for item in active_reviews(inventory.mods, backend, selected_lu=True):
        if item.conflicts or item.restriction:
            raise ValueError(item.describe(docker))
    return inventory


def _settings(root, mods, docker):
    from .mod_settings_schema import parse_settings_schema
    from .mod_updater_preservation import AUTOMINING_LEGACY

    for mod in mods:
        name = mod.id.lower()
        owned = re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,63}", name) and name not in _RESERVED
        if not docker and owned:
            yield root / "_local" / name
        if name == "automining":
            for path in AUTOMINING_LEGACY:
                yield root / path
        desc = mod.api_descriptor
        paths = []
        if mod.config_path:
            paths.append(mod.config_path)
        if desc and desc.settings:
            paths.extend(root / f.path for f in parse_settings_schema(desc.settings).files if f.base == "evejs")
        for path in paths:
            if path.is_relative_to(root / "mods"):
                continue
            if owned and path.is_relative_to(root / "_local" / name):
                continue  # Docker carries the entire data volume.
            if (owned and path.parent == root / "config" and path.suffix.casefold() == ".json"
                    and path.stem.casefold().split(".")[0] == name and not name.startswith(("xeve", "version", "lu-version"))):
                yield path
            elif os.path.lexists(path):
                raise ValueError(f"{mod.name} has external settings that cannot be moved automatically.")


def review(root: Path, *, docker: bool) -> ModSnapshot:
    root = Path(root)
    _identity(root)
    files = dict(_tree(root, root / "mods"))
    registry = root / _REGISTRY
    if os.path.lexists(registry):
        _identity(registry.parent)
        files[_REGISTRY] = _digest(registry)
    inventory = _inventory(root, docker)
    for path in set(_settings(root, inventory.mods, docker)):
        files.update(_tree(root, path))
    states = tuple((m.id, m.version, m.path.name, m.active) for m in inventory.mods)
    entries = tuple(sorted(files.items()))
    digest = hashlib.sha256(json.dumps([entries, states], ensure_ascii=True).encode()).hexdigest()
    return ModSnapshot(digest, bool(files or states), entries, states)


def carry(source: Path, target: Path, expected: ModSnapshot, *, docker: bool) -> None:
    source, target = Path(source), Path(target)
    if (_identity(source) == _identity(target) or source in target.parents or target in source.parents
            or review(source, docker=docker) != expected):
        raise ValueError(_CHANGED)
    for name, digest in expected.files:
        old, new = source / name, target / name
        _identity(old.parent)
        for directory in reversed(new.parents):
            if directory.is_relative_to(target):
                directory.mkdir(exist_ok=True, mode=0o700)
                _identity(directory)
        if os.path.lexists(new):
            if name == _REGISTRY or _digest(new) != digest:
                raise ValueError(_UNSAFE)
        elif _digest(old, new) != digest:
            raise ValueError(_CHANGED)
    if _REGISTRY in dict(expected.files):
        packages = LocalModPackages(target)
        plan = packages.relocation_preview()
        if plan.registry_sha256 != dict(expected.files)[_REGISTRY] or Path(plan.saved_root) != source:
            raise ValueError(_CHANGED)
        packages.relocate_registry(plan.registry_sha256)
    result = review(target, docker=docker)
    copied = dict(result.files)
    if (result.states != expected.states or review(source, docker=docker) != expected
            or any(copied.get(name) != digest for name, digest in expected.files if name != _REGISTRY)):
        raise ValueError(_CHANGED)
