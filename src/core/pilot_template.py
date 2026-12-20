"""Build a new pilot from one checked personal graph, without publishing any data.

Only local Hangar records or previously decoded pilot archives are inputs.
An optional target must be an offline Game snapshot. Suggestions are never
leases. Final eligibility always comes from a fresh hangar_capsule.restore.
"""
from __future__ import annotations

from contextlib import ExitStack
from functools import wraps
import math
import re
import sqlite3
import unicodedata

from . import hangar_capsule as capsule
from . import pilot_archive as archive

MIN_ID = 140000005  # The first four IDs belong to the stock canonical fixtures.
MAX_ID = 199999998
MAX_CENTS = 999999999999999
_MIN_ITEM = 1990000000
_MAX_ITEM = 2**31 - 2
# When no world has been chosen yet, stay clear of small ordinary rosters
# and the early blocks of 128 item IDs allocated by the stock server.
_PILOT_HINT = 140010001
_ITEM_HINT = 1990100000
_map = capsule.mapping
_check = _map._require
_BAD = "This pilot contains unsupported or ambiguous template records."


def _safe(fn):
    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except _map.MappingError:
            raise
        except (ValueError, KeyError, TypeError, IndexError, AttributeError,
                RuntimeError, ArithmeticError, OSError, sqlite3.Error):
            raise _map.MappingError(_BAD) from None
    return checked


def _fold(name):
    value = unicodedata.normalize("NFKC", name)
    return re.sub(r"[\s\ufeff]+", " ", value).strip(" ").casefold()


def _seal(body):
    body["details"]["digest"] = archive._graph_hash(body["details"], body["rows"])
    return capsule._encode([capsule._hash(body), body])


_DOLL_ROWS = frozenset(
    "eve.common.script.paperDoll.paperDollDefinitions." + name
    for name in ("AppearanceRow", "ColorSelectionRow", "ModifierRow", "SculptingRow")
)


def _doll(value, forbidden, *, appearance=False):
    """Extra local-only appearance fields. Reject identity references and executables."""
    if type(value) is list:
        for part in value:
            _doll(part, forbidden, appearance=appearance)
    elif type(value) is dict:
        # EveJS serializes the row class as a literal type token. Only this
        # header can carry it. All data fields still pass the identity checks.
        if appearance and value.get("type") == "objectex2":
            header = value.get("header")
            _check(set(value) == {"type", "header", "list", "dict"}
                   and value["list"] == [] and value["dict"] == []
                   and type(header) is list and len(header) == 1
                   and type(header[0]) is list and len(header[0]) > 1, _BAD)
            tag = header[0][0]
            _check(type(tag) is dict and set(tag) == {"type", "value"}
                   and tag["type"] == "token" and type(tag["value"]) is str
                   and tag["value"] in _DOLL_ROWS, _BAD)
            _doll(header[0][1:], forbidden)
            return
        for key, part in value.items():
            _doll(key, forbidden)
            _doll(part, forbidden, appearance=appearance)
    elif type(value) is str:
        _check(len(value) <= 160 and re.fullmatch(r"[a-zA-Z0-9_ .:-]*", value)
               and not re.search(r"characterid|charid|owner|account|pilotid|shipid|itemid|token|password|"
                                 r"secret|credential|constructor|prototype|__proto__", value, re.I)
               and not (value.isdigit() and int(value) in forbidden), _BAD)
    elif value is not None and type(value) is not bool:
        _check(type(value) in (float, int) and math.isfinite(value) and abs(value) <= 2**31
               and value not in forbidden, _BAD)


def _records(body):
    rows = body["rows"]
    character = rows[0][2]
    book, = (value for view, _, value in rows if view == "skills")
    assets = {value["itemID"]: value for view, _, value in rows if view == "items"}
    return character, book, assets


def _validated(blob):
    # Every transferable field must pass the same narrow allowlist as ZIPs.
    # A populated local doll is checked separately and never admitted into a ZIP.
    body = archive._bounded(blob)
    capsule.describe(blob)
    d = body["details"]
    _check(d["digest"] == archive._graph_hash(d, body["rows"]), _BAD)
    character, skills, assets = _records(body)
    local = {}
    forbidden = set(assets) | {d["pilot_id"]} | {s["itemID"] for s in skills.values()}
    for key in ("appearanceInfo", "portraitInfo"):
        value = character.get(key)
        if value is not None:
            _check(type(value) in (dict, list) and value and len(capsule._encode(value)) <= 512 * 1024, _BAD)
            _doll(value, forbidden, appearance=key == "appearanceInfo")
            local[key] = value
            character[key] = None
    if local:
        _check("appearanceInfo" in local and character.get("paperDollState") == 0, _BAD)
    _check(character.get("paperDollState", 2) in (0, 2), "Finish the pending appearance change first.")
    # Preferences and cached photo file receipts belong to the old identity.
    # A new owner never claims an earlier upload, even if keeping its doll.
    for key in ("settings", "characterSettings", "droneSettings"):
        if key in character:
            _check(type(character.pop(key)) in (dict, type(None)), _BAD)
    for key in ("portraitByteLength", "portraitSizes", "portraitUploadedAt"):
        character.pop(key, None)
    # Local stock ship IDs may exceed 32 bits. Only the newly allocated
    # template IDs are written to the destination. ZIP checks stay separate.
    archive._portable(_seal(body), False, local_template=True)
    character.update(local)
    return body


class _Reservations:
    def __init__(self, source, target, reserved):
        self.ids = set()
        self.names = set()
        self.next_item = _MIN_ITEM
        self.next_pilot = MIN_ID
        self._include(source)
        for other in reserved:
            self._include(capsule._read(other))
        if target is not None:
            with ExitStack() as stack:
                path, = _map._paths(target)
                db = _map._open(stack, path)
                for pid, name in db.execute("SELECT character_id,character_name FROM character_records"):
                    self.ids.add(pid)
                    if name:
                        self.names.add(_fold(name))
                    if type(pid) is int and MIN_ID <= pid <= MAX_ID:
                        self.next_pilot = max(self.next_pilot, pid + 1)
                for kind, floor in db.execute("SELECT namespace,next_id FROM identity_counters"):
                    if kind == "character":
                        self.next_pilot = max(self.next_pilot, floor)
                    elif kind == "item":
                        self.next_item = max(self.next_item, floor)
                for sql in ("SELECT max(item_id) FROM inventory_items",
                            "SELECT max(item_key) FROM inventory_items",
                            "SELECT max(item_id) FROM character_skills WHERE item_id < 2147483647"):
                    self.next_item = max(self.next_item, (db.execute(sql).fetchone()[0] or 0) + 1)

    def _include(self, body):
        _, skills, assets = _records(body)
        d = body["details"]
        self.ids.add(d["pilot_id"])
        self.names.add(_fold(d["name"]))
        self.ids.update(assets)
        self.ids.update(s["itemID"] for s in skills.values())

    def item(self):
        while self.next_item in self.ids:
            self.next_item += 1
        value = self.next_item
        _check(value <= _MAX_ITEM, "No free item IDs remain for the template.")
        self.next_item += 1
        return value


@_safe
def propose(blob: bytes, target=None, *, reserved=()) -> int:
    """Suggest a free pilot ID. Include previous Hangar capsule bytes in reserved."""
    used = _Reservations(_validated(blob), target, reserved)
    candidate = used.next_pilot if target is not None else _PILOT_HINT
    while candidate in used.ids:
        candidate += 1
    _check(candidate <= MAX_ID, "No free character IDs remain for this template.")
    return candidate


def _editable(skill):
    rank = skill.get("skillRank")
    level = skill["trainedSkillLevel"]
    return (type(rank) in (int, float) and 1 <= rank <= 1000 and int(rank) == rank
            and skill["skillLevel"] == level and skill.get("effectiveSkillLevel", level) == level
            and skill.get("virtualSkillLevel") is None and skill.get("published", True))


@_safe
def skill_options(blob: bytes) -> tuple:
    _, skills, _ = _records(_validated(blob))
    return tuple((s["typeID"], s.get("itemName") or str(s["typeID"]), s["trainedSkillLevel"])
                 for s in skills.values() if _editable(s))


@_safe
def asset_options(blob: bytes) -> tuple:
    """Return original item ID, name, units, required parent ID and active-ship flag."""
    char, _, assets = _records(_validated(blob))
    return tuple((key, asset.get("itemName") or asset.get("shipName") or str(asset["typeID"]),
                  asset["stacksize"], asset["locationID"] if asset["locationID"] in assets else None,
                  key == char["shipID"]) for key, asset in assets.items())


def _training(skills, edits, new, used):
    _check(type(edits) is dict and all(type(k) is int and str(k) in skills
           and type(v) is int and 0 <= v <= 5 for k, v in edits.items()),
           "Use levels 0 through 5 for existing editable skills.")
    for skill in skills.values():
        tid = skill["typeID"]
        # The stock skill allocator uses a pilot-specific virtual item.
        _check(0 < tid < 100000, "This skill cannot be given a unique template identity.")
        synthetic = new * 100000 + tid
        _check(synthetic not in used.ids, "A reserved skill item uses this new pilot ID.")
        skill.update(ownerID=new, locationID=new, itemID=synthetic)
        if tid not in edits:
            continue
        _check(_editable(skill), "Skill rank or active level is not verified.")
        level = edits[tid]
        if level == skill["trainedSkillLevel"]:
            continue  # Keep partially trained SP on unchanged levels.
        # Both supported stock skillState.js revisions use the ceiling curve.
        points = math.ceil(skill["skillRank"] * 250 * 2 ** (2.5 * (level - 1))) if level else 0
        for key in ("trainedSkillLevel", "skillLevel", "effectiveSkillLevel"):
            if key in skill:
                skill[key] = level
        for key in ("skillPoints", "trainedSkillPoints", "trainingStartSP", "trainingDestinationSP"):
            if key in skill:
                skill[key] = points
    return _map._skills(skills, new, set())


def _inventory(assets, new, used, active, selected):
    if selected is not None:
        _check(type(selected) in (list, tuple, set, frozenset) and all(type(k) is int and k in assets for k in selected)
               and len(set(selected)) == len(selected) and active in selected,
               "Keep the active ship and select each existing item only once.")
        keys = set(selected)
        _check(all(assets[k]["locationID"] not in assets or assets[k]["locationID"] in keys for k in keys),
               "Select the parent ship or container with each nested item.")
    else:
        keys = assets.keys()
    ids = {old: used.item() for old in sorted(keys)}
    result = []
    for old, iid in ids.items():
        item = assets[old]
        item.update(itemID=iid, ownerID=new, locationID=ids.get(item["locationID"], item["locationID"]))
        if "shipID" in item:
            item["shipID"] = iid
        if item.get("careerBoundCharacterID"):
            item["careerBoundCharacterID"] = new
        result.append(["items", str(iid), item])
    return ids[active], result


@_safe
def create(blob: bytes, *, name: str, character_id: int, wallet_cents=None, skill_levels=None,
           target=None, reserved=(), recustomize=False, gender=None, item_ids=None) -> bytes:
    """Return one deterministic local capsule for subsequent review and restore."""
    body = _validated(blob)
    d = body["details"]
    old, new = d["pilot_id"], character_id
    used = _Reservations(body, target, reserved)
    _check(type(new) is int and used.next_pilot <= new <= MAX_ID and new not in used.ids,
           "Choose a new, unused pilot ID.")
    if target is None:
        # Distinct preferred starting blocks for neighbouring pilot IDs.
        # Only the later stock restore may decide actual availability.
        used.next_item = _ITEM_HINT + 128 * ((new - _PILOT_HINT) % 8192)
    _check(type(name) is str and re.fullmatch(r"[A-Za-z0-9' -]{3,37}", name)
           and name == " ".join(name.split()) and name.count(" ") <= 2
           and not name.lower().startswith(("gm ", "ccp ", "isd "))
           and name.lower() not in ("elysian", "john elysian") and _fold(name) not in used.names,
           "Choose a distinct, available pilot name with 3 to 37 valid characters.")
    cents = d["wallet_cents"] if wallet_cents is None else wallet_cents
    _check(type(cents) is int and 0 <= cents <= MAX_CENTS, "Invalid template ISK amount.")
    char, skills, assets = _records(body)
    _check(type(recustomize) is bool and (gender is None or recustomize and type(gender) is int
           and gender in (0, 1)), "Select a valid starting sex for a new appearance.")
    if recustomize:
        _check(all(char.get(k) for k in ("raceID", "typeID", "bloodlineID", "ancestryID")),
               "The original pilot has no verified character creation profile.")
        char.pop("appearance", None)
        char.update(appearanceInfo=None, portraitInfo=None, paperDollState=2)
        if gender is not None:
            char["gender"] = gender
    points = _training(skills, {} if skill_levels is None else skill_levels, new, used)
    active, items = _inventory(assets, new, used, char["shipID"], item_ids)
    for key in ("characterID", "charID"):
        if key in char:
            char[key] = new
    for relations in char.get("standingData", {}).values():
        for pair in relations:
            for key in ("fromID", "toID"):
                if pair[key] == old:
                    pair[key] = new
    # Fresh wallet. Never duplicate grants, PLEX, messages, orders or receipts.
    for key in ("walletJournal", "plexVaultTransactions", "marketTransactions"):
        char.pop(key, None)
    if "plexBalance" in char:
        char["plexBalance"] = 0
    char.update(characterName=name, shipID=active, balance=cents / 100, skillPoints=float(points))
    rows = [["characters", str(new), char],
            ["walletAuthorityState", f"character:{new}", {"characterID": new, "balance": cents / 100}],
            ["skills", str(new), skills], *items]
    d.update(pilot_id=new, name=name, wallet_cents=cents, skill_points=points, items=len(items),
             ships=sum(v["categoryID"] == 6 for _, _, v in items))
    body["rows"] = rows
    sites = set(capsule._sites(rows))
    body["stations"] = [pair for pair in body["stations"] if pair[0] in sites]
    result = _seal(body)
    _validated(result)
    return result
