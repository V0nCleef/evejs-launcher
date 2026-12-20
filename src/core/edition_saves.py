"""Regular playthrough paths and explicit save boundaries."""
import os
from pathlib import Path
from .save_migration_storage import plain, SaveMigrationError

def hangar_home():
    from .. import config
    return plain(config.CONFIG_DIR)


def living(settings):
    from .lu_authors import is_lu_installation
    value=settings.get('evejs_root')
    return settings.get('installation_kind') == 'living_universe' or bool(
        value and Path(value).is_absolute() and is_lu_installation(settings,Path(value)))

def require_stock(settings):
    from .lu_authors import native_selection
    root=settings.get('evejs_root')
    if not root or settings.get("installation_kind","evejs")!="evejs" or native_selection(root)[-1]:
        raise SaveMigrationError("This operation needs an EveJS Classic save. Living Universe stores extra world data. Its save format has not been verified for this operation.")

def title(entry,version,clean):
    settings=entry["settings"]
    name=clean(entry["name"])
    base=version(entry)
    if not living(settings):
        return " · ".join(("EveJS Classic",name,base))
    from .lu_world_update import read_world_version
    label="dev"
    try:
        root=Path(settings['evejs_root'])
        if root.is_absolute():
            stamp=read_world_version(root)
            if stamp.lu:label='v'+stamp.lu
            elif stamp.commit:label='dev '+stamp.commit[:8]
            base=stamp.evejs
    except (OSError,ValueError,TypeError,RuntimeError,KeyError):
        label='version unknown'
    return f"Living Universe {label} · {name}  ·  Built on EveJS {base}"
