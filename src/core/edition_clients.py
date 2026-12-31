"""Client discovery for playthroughs. A client is never inherited across editions."""
from dataclasses import dataclass
from pathlib import Path

from .discovery import resolve_client_tq_path
from .edition_saves import living
from .host import IS_LINUX
from .installation_profiles import ensure_profiles
from .lu_client_guard import check_client, world_build
from .lu_installation import same_directory


@dataclass(frozen=True)
class Choice:
    name: str
    root: str
    tq: str
    setup: str
    build: str

    @property
    def title(self):
        return f"{self.name}  ·  EVE {self.build}"

    @property
    def selection(self):
        return self.setup if IS_LINUX else self.tq


@dataclass(frozen=True)
class SuppliedLUClient:
    """An explicitly selected, already prepared client outside this registry."""
    selection: str
    name: str = "Existing Living Universe client"

    @property
    def root(self):
        # Linux Setup includes the client binding. No Windows server is implied.
        return self.selection if IS_LINUX else ""


def choices(cfg, lu):
    profiles = ensure_profiles(cfg)
    active = profiles["active_installation_profile"]
    rows = sorted(profiles["installation_profiles"], key=lambda p:p["id"] != active)
    result = []
    for row in rows:
        try:
            s = row["settings"]
            root = s["evejs_root"]
            if not root or not s["client_path"] or living(s) != lu:
                continue
            client = resolve_client_tq_path(s["client_path"], root)
            if not client or not client.is_absolute():
                continue
            build = world_build(Path(root))
            setup = s.get("linux_setup_root") or root
            cache = None
            if IS_LINUX:
                from .linux_installation import LinuxInstallation
                donor = LinuxInstallation.load(setup)
                if not same_directory(donor.client, client):
                    continue
                cache = donor.cache
            check_client(client, build, cache)
            if not any(same_directory(client, c.tq) for c in result):
                result.append(Choice(row["name"], root, str(client), setup, build))
        except (ValueError, RuntimeError, TypeError, OSError, AttributeError):
            continue
    return tuple(result)


def validate_reuse(choice, client, required, *, cache=None):
    if type(choice) is SuppliedLUClient:
        if not Path(choice.selection).is_absolute():
            raise ValueError("Choose the full path to your existing LU client.")
        if IS_LINUX:
            from .linux_installation import LinuxInstallation
            setup = LinuxInstallation.load(choice.selection)
            selected, cache = setup.client, setup.cache
        else:
            selected = resolve_client_tq_path(choice.selection)
        if not selected or not same_directory(selected, client):
            raise ValueError("The LU client changed. Select it again.")
        check_client(client, required, cache)
        return
    if (type(choice) is not Choice or choice.build != required
            or world_build(Path(choice.root)) != required or not same_directory(choice.tq, client)):
        raise ValueError("The playthrough or EVE client changed. Select a matching client again.")
    check_client(client, required, cache)


def reject_other_edition(cfg, client, lu):
    for row in ensure_profiles(cfg)['installation_profiles']:
        settings = row['settings']
        if not settings['client_path'] or living(settings) == lu:
            continue
        path = resolve_client_tq_path(settings['client_path'], settings.get('evejs_root',''))
        if path and same_directory(client, path):
            from .lu_setup_hold import LinkLine
            kind = "Living Universe" if living(settings) else "Classic"
            raise ValueError(LinkLine("luCrossClient", kind=kind, name=str(row["name"])[:80]))
