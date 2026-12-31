"""Preserve launcher Sandbox choices the vendor world transfer does not copy."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import lu_sandbox
from .lu_archive_review import _identity, _object, _read


def options(root: Path) -> dict:
    # move-world carries xeve.json, evejs.config.x-eve.json and the local
    # profile. Preserve just the supported overrides outside those documents,
    # never the old release's whole stock gameplay/mining configuration.
    _identity(root / "config")
    values = {}
    files = {}
    for key, (relative, group) in lu_sandbox._PATH.items():
        if relative not in {"config/gameplay.json", "config/mining.json"}:
            continue
        if relative not in files:
            try:
                raw, _ = _read(root / relative, 1024**2)
            except FileNotFoundError:
                files[relative] = {}
            else:
                files[relative] = _object(raw)
        section = files[relative].get(group, {})
        if not isinstance(section, dict):
            raise ValueError(f"Check the {group} Sandbox settings in {relative}.")
        if key in section:
            values[key] = section[key]
    return lu_sandbox.validate(values)


def carry_docker(source: Path, candidate: Path):
    """Apply supported gameplay/mining overrides in a reserved, verified new project."""
    from .lu_offline_settings import _commit
    changes = options(source)
    if not changes:
        return
    directory = _identity(candidate / "config")
    files = {lu_sandbox._PATH[key][0] for key in changes}
    original = {name: lu_sandbox._snapshot(candidate / name) for name in files}
    for name, payload in lu_sandbox._plan(original, changes, False).items():
        path = candidate / name
        def verify():
            if (_identity(candidate / "config") != directory
                    or lu_sandbox._snapshot(path) != original[name]):
                raise ValueError("The new Sandbox configuration changed. The previous world was kept.")
        _commit(path, payload, verify)
    if options(source) != changes or options(candidate) != changes:
        raise ValueError("Could not verify the transferred Sandbox settings. The previous world was kept.")


@dataclass(frozen=True)
class FreshOptions:
    backend: str
    changes: dict

    def apply(self, source: Path, target: Path, commit: str):
        # The existing Docker seed/profile belongs to the old, verified
        # project and is inherited separately. Do not generate a new seed.
        if self.changes:
            lu_sandbox.apply_fresh(source, self.changes)
