"""Single-pilot custody on detached snapshots only.

The host binds these bytes to an authenticated inventory entry and its source
world. It owns stopped-world checks, backup, review, exclusive publication,
single use and restart recovery. A local checksum detects damage only.
"""
from __future__ import annotations

from contextlib import ExitStack, closing
from decimal import Decimal
from functools import wraps
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from . import pilot_mapping as mapping

MAX_BYTES = 16 * 1024 * 1024
_FORMAT = "evejs-pilot-1"
_VIEWS = frozenset({"characters", "walletAuthorityState", "items", "skills", "mail"})
_LOGIN = "account_id,legacy_key,is_gm,banned,role_mask,chat_role_mask"
_INVALID = "Invalid or damaged Character Hangar record. Keep the backup."
_check = mapping._require


def _safe(method):
    @wraps(method)
    def checked(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except mapping.MappingError:
            raise
        except (OSError, sqlite3.Error, ValueError, TypeError, RuntimeError,
                KeyError, AttributeError, IndexError, ArithmeticError):
            raise mapping.MappingError(_INVALID) from None
    return checked


def _encode(value):
    return mapping._json(value).encode("utf-8")


def _hash(value):
    return sha256(_encode(value)).hexdigest()


def _is_digest(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _identity(row):
    # A numeric ID is local to one world. Match the exact name and privilege
    # tuple, without carrying names, passwords or account documents in custody.
    return _hash([_FORMAT, "account", row[1:]])


def _without_credentials(value):
    # Stock accounts are excluded by construction. Also reject unexpected
    # credential fields in extension documents instead of silently stripping them.
    if type(value) is list:
        for child in value:
            _without_credentials(child)
    if type(value) is dict:
        for key, child in value.items():
            field = key.casefold().replace("_", "").replace("-", "")
            _check(child is None or field not in {
                "passwordhash", "password", "generalpassword", "configurationpassword",
                "accesstoken", "refreshtoken", "sessiontoken", "privatekey", "secretkey",
            }, "A protected personal record cannot enter the Character Hangar.")
            _without_credentials(child)


def _empty(stack, verified, account, owner):
    """Build fresh tables solely from stock DDL verified in the open transaction."""
    db = stack.enter_context(closing(sqlite3.connect(":memory:", isolation_level=None)))
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    db.execute("BEGIN")
    for kind in ("table", "index", "view", "trigger"):
        for name, sql in verified.execute(
                "SELECT name,sql FROM sqlite_schema WHERE type=? AND name NOT GLOB 'sqlite_*' ORDER BY name",
                (kind,)):
            # _open intentionally ignores runtime tables in its stock hash.
            # Do not execute their DDL or copy any rows from the installation.
            if kind == "table" and (name in mapping.RUNTIME or name == "_migrations"):
                continue
            db.execute(sql)
    _, key, gm, banned, role, chat = account
    value = {"id": owner, "isGM": bool(gm), "banned": bool(banned), "role": str(role)}
    if chat is not None:
        value["chatRole"] = str(chat)
    db.execute("INSERT INTO accounts(key,json) VALUES(?,?)", (key, mapping._json(value)))
    saved = db.execute(f"SELECT {_LOGIN} FROM login_accounts").fetchone()
    _check(saved == (owner, *account[1:]), "Cannot preserve the account privileges.")
    return db


def _records(db, other, pilot):
    ids = {n for n, in db.execute("SELECT item_key FROM inventory_items WHERE owner_id=?", (pilot,))}
    rows = []
    for view, key in mapping._related(db, pilot, ids):
        _check(view in _VIEWS, "Additional personal records require a direct playthrough move.")
        rows.append([view, key, mapping._fetch(db, view, key)])
    rows.extend(list(row) for row in mapping._welcome(db, other, pilot))
    return rows


def _sites(rows):
    items = {v["itemID"]: v for view, _, v in rows if view == "items"}
    character, = [v for view, _, v in rows if view == "characters"]
    stations = {v["locationID"] for v in items.values() if v["locationID"] not in items}
    stations.update(character[k] for k in ("stationID", "homeStationID", "cloneStationID")
                    if character.get(k))
    return sorted(stations)


def _stations(market, rows):
    sites = []
    for station in _sites(rows):
        record = market.execute("SELECT solar_system_id FROM stations WHERE station_id=?", (station,)).fetchone()
        system = record[0] if record else mapping.STATIONS.get(station)
        _check(mapping._positive(system), "Cannot verify the original station.")
        sites.append([station, system])
    return sites


def _validate(body):
    _check(type(body) is dict and list(body) == ["format", "details", "identity", "stations", "rows"]
           and body["format"] == _FORMAT and _is_digest(body["identity"]), _INVALID)
    d, rows = body["details"], body["rows"]
    _check(type(d) is dict and set(d) == {
        "origin_version", "version", "pilot_id", "account_id", "source_account_id", "name",
        "items", "ships", "skills", "skill_points", "wallet_cents", "move", "digest"
    }, _INVALID)
    pid, owner = d["pilot_id"], d["source_account_id"]
    _check(d["version"] == d["origin_version"] and (d["version"] in mapping.GAME or d["version"] == "261223.2")
           and all(mapping._positive(d[k]) for k in
                   ("pilot_id", "account_id", "source_account_id", "items", "ships", "skills"))
           and d["account_id"] == owner and d["move"] is True and _is_digest(d["digest"])
           and type(d["name"]) is str and 0 < len(d["name"].strip()) <= 37
           and type(rows) is list and 3 <= len(rows) <= 50005, _INVALID)
    by_key = {}
    assets = {}
    for entry in rows:
        _check(type(entry) is list and len(entry) == 3, _INVALID)
        view, key, value = entry
        _check(view in _VIEWS and type(key) is str and type(value) is dict
               and (view, key) not in by_key, _INVALID)
        _without_credentials(value)
        by_key[view, key] = value
        if view == "items":
            item = value["itemID"]
            _check(mapping._positive(item) and key == str(item) and item != pid
                   and value["ownerID"] == pid, _INVALID)
            assets[item] = value
        elif view == "walletAuthorityState":
            _check(key == f"character:{pid}" and value["characterID"] == pid, _INVALID)
        elif view == "mail":
            if key.startswith("messages\x1f"):
                _check(key == "messages\x1f" + str(value["messageID"])
                       and value["toCharacterIDs"] == [pid], _INVALID)
            else:
                _check(key == "mailboxes\x1f" + str(pid), _INVALID)
        else:
            _check(key == str(pid), _INVALID)
    pilot = by_key["characters", str(pid)]
    skills = by_key["skills", str(pid)]
    wallet = by_key.get(("walletAuthorityState", f"character:{pid}"))
    cents = Decimal(str(wallet["balance"])) * 100 if wallet is not None else mapping._starter_balance(pilot, pid)
    _check(type(d["wallet_cents"]) is int and 0 <= d["wallet_cents"] <= mapping.MAX
           and d["wallet_cents"] == cents == Decimal(str(pilot["balance"])) * 100
           and pilot.get("characterID", pid) == pid and pilot.get("charID", pid) == pid
           and pilot["accountId"] == owner and pilot["characterName"] == d["name"]
           and pilot["shipID"] in assets and len(assets) == d["items"]
           and sum(v["categoryID"] == 6 for v in assets.values()) == d["ships"]
           and len(skills) == d["skills"] and type(d["skill_points"]) is int
           and d["skill_points"] == pilot["skillPoints"] == mapping._skills(skills, pid, set(assets)), _INVALID)
    stations = body["stations"]
    _check(type(stations) is list and all(type(pair) is list and len(pair) == 2
           and all(mapping._positive(v) for v in pair) for pair in stations)
           and [s for s, _ in stations] == _sites(rows), _INVALID)


def _read(capsule):
    _check(type(capsule) is bytes and 0 < len(capsule) <= MAX_BYTES, _INVALID)
    envelope = json.loads(capsule.decode("utf-8"), object_pairs_hook=mapping._object)
    _check(type(envelope) is list and len(envelope) == 2 and _is_digest(envelope[0])
           and envelope[0] == _hash(envelope[1]) and _encode(envelope) == capsule, _INVALID)
    _validate(envelope[1])
    return envelope[1]


@_safe
def describe(capsule: bytes) -> dict:
    """Return display facts only. Eligibility always requires a fresh restore review."""
    return _read(capsule)["details"]


@_safe
def store(game: Path, market: Path, *, version: str, pilot_id: int, account_id: int, lu_template=False) -> tuple[dict, bytes]:
    _check((version in mapping.GAME or (lu_template and version == "261223.2"))
           and mapping._positive(pilot_id) and mapping._positive(account_id),
           "Select an existing pilot and account in a supported playthrough.")
    with ExitStack() as stack:
        game, market = mapping._paths(game, market)
        source = mapping._open(stack, game, writer=True, version=version, lu_template=lu_template)
        book = mapping._open(stack, market, market=True, lu_template=lu_template)
        account = source.execute(f"SELECT {_LOGIN} FROM login_accounts WHERE account_id=?", (account_id,)).fetchone()
        _check(account, "The selected account is missing.")
        stage = _empty(stack, source, account, account_id)
        # Both endpoints of this operation use the same verified read-only book.
        # The capsule is not a second economy.
        details = mapping._map(source, stage, (book, book), version, version, pilot_id, account_id, True)
        _check(details["source_account_id"] == account_id, "The pilot changed accounts.")
        details.update(origin_version=version, version=version)
        rows = _records(stage, source, pilot_id)
        body = dict(format=_FORMAT, details=details, identity=_identity(account),
                    stations=_stations(book, rows), rows=rows)
        capsule = _encode([_hash(body), body])
        _check(len(capsule) <= MAX_BYTES, "This pilot exceeds the Character Hangar record limit.")
        _check(describe(capsule) == details, _INVALID)
        source.commit()
    mapping._paths(game, market)
    return details, capsule


@_safe
def restore(game: Path, market: Path, capsule: bytes, *, version: str, lu_template=False) -> dict:
    _check(version in mapping.GAME or (lu_template and version == "261223.2"),
           "Select a supported destination playthrough.")
    body = _read(capsule)
    d = body["details"]
    origin, owner, pilot = d["origin_version"], d["source_account_id"], d["pilot_id"]
    with ExitStack() as stack:
        game, market = mapping._paths(game, market)
        dest = mapping._open(stack, game, writer=True, version=version, lu_template=lu_template)
        book = mapping._open(stack, market, market=True, lu_template=lu_template)
        matches = [row for row in dest.execute(f"SELECT {_LOGIN} FROM login_accounts")
                   if _identity(row) == body["identity"]]
        _check(len(matches) == 1, "Use the same existing login with identical privileges in the destination.")
        receiver = matches[0]
        _check(mapping._positive(receiver[0]), "Invalid destination account.")
        for station, system in body["stations"]:
            mapping._site(station, (book,), system)
        stage = _empty(stack, dest, receiver, owner)
        for view, key, value in body["rows"]:
            _check(view in _VIEWS, _INVALID)
            stage.execute(f'INSERT INTO "{view}"(key,json) VALUES(?,?)', (key, mapping._json(value)))
        mapping._valid(stage)
        _check(_records(stage, dest, pilot) == body["rows"],
               "The destination cannot preserve every stored record exactly.")
        result = mapping._map(stage, dest, (book, book), origin, version, pilot, receiver[0], True)
        _check(all(result[k] == d[k] for k in ("pilot_id", "source_account_id", "name", "items",
               "ships", "skills", "skill_points", "wallet_cents")), _INVALID)
        result.update(origin_version=origin, version=origin)
        dest.commit()
    mapping._paths(game, market)
    return result
