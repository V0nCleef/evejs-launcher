"""Read the current launcher's attributed display roster. No save writer or transfer route."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import re
from pathlib import Path
from uuid import uuid4

from .. import config
from .application_operations import active_mutations
from .runtime.data import native_data_selection
from .mod_evejs_compatibility import installed_evejs_version

PREFERENCE = "character_hangar_favorites"
FIELDS = ("evejs_root", "runtime_backend", "docker_compose_file", "docker_project_name", "docker_control_policy")


def edition(settings):
    return {"living_universe": "Living Universe", "evejs": "EveJS Classic"}.get(
        settings.get("installation_kind", "evejs"), "—")


def key(*parts):
    return sha256(json.dumps(parts, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def positive(value):
    return type(value) is int and 0 < value <= 2**63 - 1


def text(value):
    if (type(value) is not str or not value.strip() or value != value.strip()
            or len(value) > 256 or not value.isprintable()):
        raise ValueError("Invalid name")
    return value


def number(value):
    return (type(value) is int and 0 <= value < 2**63 or
            type(value) is float and math.isfinite(value) and 0 <= value < 2**63)


def clean(value):
    try:
        return text(value)
    except ValueError:
        return "—"


def favorites(settings):
    raw = settings.get(PREFERENCE, [])
    if (type(raw) is not list or any(type(i) is not str or not re.fullmatch("[0-9a-f]{64}", i)
                                     for i in raw) or len(set(raw)) != len(raw)):
        raise ValueError("Invalid favorites")
    return frozenset(raw)


def toggle(window, identity):
    # Persist only non-reversible scope keys alongside other private launcher preferences.
    # Do not call any client, save, archive or installation API.
    current = favorites(window._cfg)
    if window._cfg.get("installation_profile_error") or not re.fullmatch("[0-9a-f]{64}", identity):
        raise ValueError("Unavailable preferences")
    updated = dict(window._cfg, **{PREFERENCE: sorted(current ^ {identity})})
    config.save(updated)
    window._cfg.update(updated)


def heading(entry):
    from .edition_saves import title
    return title(entry,version,clean)


def version(entry):
    if entry is None:
        return ""
    try:
        value = installed_evejs_version(Path(entry["settings"]["evejs_root"]))
        if value and re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,4}", str(value)):
            return str(value)
    except (OSError, RuntimeError, TypeError, ValueError):
        pass
    return "—"


@dataclass(frozen=True)
class Pilot:
    identity: str
    account: int
    username: str
    char_id: int
    name: str
    ship: str
    location: str
    issue: str
    isk: int | float | None = None
    points: int | None = None


def scope(window, entry):
    cfg = window._cfg
    if (entry is None or window._close_in_progress or cfg.get("installation_profile_error")
            or window._data_load_error or cfg.get("active_installation_profile") != entry["id"]
            or not cfg.get("evejs_root") or edition(cfg) != edition(entry["settings"])
            or any(cfg.get(field) != entry["settings"].get(field) for field in FIELDS)):
        raise ValueError("Wrong selection")
    token = window._last_roster_token
    selection = window._data_selection
    if (selection is None or token is None or not window._data_token_is_current(token)
            or not text(selection.target_identity)):
        raise ValueError("Missing or stale roster")
    if window._docker_mode():
        if (token.target_identity != selection.target_identity
                or not window._docker_data_selection_is_current(selection)):
            raise ValueError("Stale target")
    elif (cfg["runtime_backend"] != "native" or
          native_data_selection(str(cfg["evejs_root"])).target_identity != selection.target_identity):
        raise ValueError("Stale target")
    return key(entry["id"], edition(cfg), cfg["runtime_backend"],
               text(selection.group_identity or selection.target_identity))


def read(window, entry):
    identity = scope(window, entry)
    accounts = Counter()
    usernames = Counter()
    ids = Counter()
    names = Counter()
    for account in window._accounts:
        accounts[account.account_id] += 1
        usernames[text(account.username)] += 1
        for c in account.characters:
            ids[c.char_id] += 1
            names[text(c.name).casefold()] += 1
    pilots = []
    # Apply exactly the launcher's hidden-character rules. Never expose a hidden name.
    for a in window._picker_accounts():
        if not positive(a.account_id) or accounts[a.account_id] != 1 or usernames[a.username] != 1:
            raise ValueError("Uncertain account")
        for c in a.characters:
            if not positive(c.char_id) or ids[c.char_id] != 1:
                raise ValueError("Uncertain pilot")
            if names[c.name.casefold()] > 1:
                issue = "duplicate"
            elif (a.banned is not False or getattr(a,"hangar_privileged",False)
                  or a.role not in ("0", "player", "user")):
                issue = "restricted"
            elif window._data_load_warning or c.statistics_available is not True:
                issue = "incomplete"
            else:
                issue = ""
            balance = getattr(c, "isk", None)
            points = getattr(c, "skill_points", None)
            if not c.statistics_available or not number(balance):
                balance = None
            if not c.statistics_available or not number(points) or int(points) != points:
                points = None
            pilots.append(Pilot(key(identity, a.account_id, c.char_id), a.account_id, a.username, c.char_id,
                                c.name, clean(c.ship_name), clean(c.location), issue, balance, int(points) if points is not None else None))
    return tuple(pilots)


def detail(pilot, raw, *, display_only=False):
    """Discard credentials, role masks, wallet history and all undeclared fields."""
    if type(raw) is not dict:
        raise ValueError
    if display_only:
        # Docker's shared store intentionally exports only public display statistics.
        # This is never proof of wallet authority, asset ownership or eligibility.
        allowed = {"balance","skillPoints","shipName","shipTypeID","securityStatus","solarSystemName"}
        if not raw or not set(raw).issubset(allowed):
            raise ValueError
    else:
        account = raw.get("accountId", raw.get("accountID"))
        if not positive(account) or account != pilot.account or text(raw.get("characterName")) != pilot.name:
            raise ValueError
    for name in ("characterId", "characterID", "accountId", "accountID"):
        if name in raw and (not positive(raw[name]) or raw[name] != (
                pilot.account if name.startswith("account") else pilot.char_id)):
            raise ValueError
    balance = raw.get("balance")
    points = raw.get("skillPoints")
    if type(points) is float and number(points) and points.is_integer():
        points = int(points)
    corp = raw.get("corporationID", raw.get("corporationId"))
    station = raw.get("stationID")
    ship = raw.get("shipTypeID")
    return (
        ("ship", clean(raw.get("shipName", pilot.ship)), str(ship) if positive(ship) else "—"),
        ("location", clean(raw.get("solarSystemName", pilot.location)), str(station) if positive(station) else "—"),
        ("stats", f"{balance:,.2f}" if number(balance) else "—",
         f"{points:,}" if type(points) is int and number(points) else "—"),
        ("corp", str(corp) if positive(corp) else "—", ""),
    )


def available(window):
    return not (active_mutations(window) or getattr(window, "_pending_settings_intent", None)
                or getattr(window, "_close_in_progress", True))


def target_current(window,source,target):
    # This can only reject an advisory review. It cannot certify independent storage.
    if target is None:
        return True
    try:
        current, = (e for e in window._cfg["installation_profiles"] if e["id"] == target["id"])
        if (target["name"] != current["name"] or edition(target["settings"]) != edition(current["settings"])
                or any(current["settings"].get(k) != target["settings"].get(k) for k in FIELDS)):
            return False
        a,b = (Path(w["settings"]["evejs_root"]) for w in (source,target))
        return (a.is_absolute() and b.is_absolute() and a.is_dir() and b.is_dir()
                and a.resolve(strict=True) == a and b.resolve(strict=True) == b and not a.samefile(b))
    except (ValueError,TypeError,KeyError,OSError,RuntimeError):
        return False


def assess(pilots, source, target, busy):
    """A missing destination represents storage for later, never a playable world."""
    issue = "storage" if target is None else "unverified"
    if busy:
        issue = "busy"
    elif target is not None:
        left, right = source["settings"], target["settings"]
        if (Path(left["evejs_root"]) == Path(right["evejs_root"]) or source["id"] == target["id"]):
            issue = "same"
        elif any(s["runtime_backend"] == "docker_compose" and
                 s.get("docker_control_policy") != "managed" for s in (left,right)):
            issue = "connect"
        else:
            from .pilot_transaction import VERSIONS
            if version(source) not in VERSIONS or version(target) not in VERSIONS:
                issue = "version"
            else:
                issue = "review"
    return tuple((pilot.name, pilot.issue, issue) for pilot in pilots)


def report(issues, source, target, findings):
    """Redacted text for local inspection. Do not copy raw config, names, IDs or exceptions."""
    def endpoint(entry):
        if entry is None:
            return {"type":"storage"}
        settings = entry["settings"]
        return {"edition":edition(settings), "version":version(entry),
                "backend":"Docker" if settings["runtime_backend"] == "docker_compose" else "Native"}

    return json.dumps({
        "reference":uuid4().hex[:12], "stage":"review", "source":endpoint(source),
        "destination":endpoint(target), "mapping":"not_approved",
        "outcome":"held", "recovery":"no_transfer_started",
        "market":"not_verified", "ownership":"not_verified",
        "rows":[{"pilot":"P"+str(i), "issue":issue or "unverified", "route":route,"inspection":findings[i-1]}
                for i,(_, issue, route) in enumerate(issues,1)]
    }, ensure_ascii=False, indent=2)

