"""Transfer a closed personal graph between *detached*, stopped stock snapshots.

The caller owns release verification, immutable snapshot custody, review binding,
portraits, backups, publication and dual-world recovery. Discard both staging
files on ANY failure. This module never opens an installed world by discovery.
"""
from __future__ import annotations

import hashlib
import json
from contextlib import ExitStack, closing
from pathlib import Path
import re
import sqlite3
import stat
import unicodedata


class MappingError(ValueError):
    """Safe for presentation. Never include SQL, raw rows or credentials."""


GAME = {
    "261126.2": (35, "01230834449e5e2c1fa72917348bfdbe15dc405fd1015d152cd41ab45c3ca5de"),
    "261130.2": (36, "40ff605e4e7ec3fdae5b7cb1fe19380563ac1195e9266a69bbef815fc9e32cc8"),
}
BOOK = "8a565a2eb8c86b36083bba7212069e2ef618f028a8a7e0efaca3adfe0591f06b"
RUNTIME = {"_persistence_owners", "_persistence_outbox", "_persistence_rejected_rows"}
MAX = 9007199254740991
# Baseline stations in the stock catalog. Other locations need both Market catalogs.
STATIONS = {60003760:30000142, 60008494:30002187, 60011866:30002659,
            60004588:30002510, 60005686:30002053, 60015249:30100032}


def _require(ok, reason):
    if not ok:
        raise MappingError(reason)


def _positive(n):
    return type(n) is int and 0 < n < MAX


def _json(x):
    return json.dumps(x, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _object(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs), "Duplicate fields in a pilot record.")
    return result


def _paths(*paths):
    found = []
    for path in paths:
        f = Path(path).absolute()
        _require(f.resolve(strict=True) == f and all(
            not getattr(p.lstat(), "st_file_attributes", 0) & 0x400
            for p in (f, *f.parents)), "Redirected snapshot.")
        meta = f.stat()
        _require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1
                 and not any(f.samefile(other) for other in found),
                 "Use separate, unlinked database snapshots.")
        _require(not any(Path(str(f)+suffix).exists() or Path(str(f)+suffix).is_symlink()
                         for suffix in ("-wal", "-shm", "-journal")),
                 "Consolidate and close all snapshots first.")
        found.append(f)
    return found


def _valid(db):
    _require(db.execute("PRAGMA integrity_check(1)").fetchone()[0] == "ok"
             and db.execute("PRAGMA foreign_key_check").fetchone() is None,
             "SQLite consistency check failed.")


def _open(stack, path, *, writer=False, market=False, version=None, lu_template=False):
    query = "?mode=rw" if writer else "?mode=ro&immutable=1"
    db = stack.enter_context(closing(sqlite3.connect(path.as_uri()+query, uri=True,
                                    isolation_level=None, timeout=0)))
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    if writer:
        _require(db.execute("PRAGMA journal_mode").fetchone()[0] in ("delete","wal"),
                 "Use an ordinary closed SQLite snapshot.")
        db.execute("BEGIN IMMEDIATE")
    else:
        db.execute("BEGIN")
    if market:
        expected = BOOK
    else:
        schema = db.execute("PRAGMA user_version").fetchone()[0]
        if version is None:
            version = {v[0]: k for k,v in GAME.items()}.get(schema)
        # Both reviewed LU releases use typed store 36. Never grant the
        # Classic transfer adapter on the strength of the LU schema.
        adapter = "261130.2" if lu_template and version == "261223.2" else version
        _require(adapter in GAME and schema == GAME[adapter][0]
                 and db.execute("PRAGMA application_id").fetchone()[0] == 0x45564744,
                 "Use matching stock Game files for 261126.2 or 261130.2.")
        expected = GAME[adapter][1]
    # Verify tables, indexes, views and their entire write programs before invoking any.
    h = hashlib.sha256(b"[")
    runtime = set()
    first = True
    for row in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema "
                          "WHERE name NOT GLOB 'sqlite_*' ORDER BY 1,2"):
        kind, name, _, sql = row
        if not market and kind == "table" and name in RUNTIME | {"_migrations"}:
            _require(sql.startswith("CREATE TABLE ") and "REFERENCES" not in sql.upper(),
                     "Unexpected runtime schema.")
            runtime.add(name)
            continue
        if not first:
            h.update(b",")
        first = False
        h.update(_json(row).encode())
    h.update(b"]")
    verified=h.hexdigest()==expected
    if lu_template:
        # A separate, closed allowlist. Include the writer tables and triggers
        # too, since the base EveJS version alone cannot certify an LU save.
        definitions = db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema "
                                 "WHERE name NOT GLOB 'sqlite_*' ORDER BY 1,2").fetchall()
        fingerprint = hashlib.sha256(_json(definitions).encode()).hexdigest()
        expected_lu = ("52481bae47be7d2b51847a754da87ff999b6d23783163937a186d5e82d251398" if market else
                       "c1d64f88f51bfd1d6e8b5fa63426c0ab797493d15080b9f6fb248013a213edeb")
        allowed = {expected_lu}
        if not market:
            # The pristine typed store has no upgrade history. Both releases
            # create the same definitions, with a different level row below.
            allowed.add("9d01371b528d7c65a0febaf8bc1c62d36b77821cdbfbea169cce55cd2d5c60ac")
        if not market and version == "261223.2":
            # Verified level-2 move-world result, including _lu_world_upgrades.
            allowed.add("bdd8abf8c216aea67af331a7544e1f21e08eb352c429efff0f24215abce555a2")
        _require(fingerprint in allowed,
                 "Unverified Living Universe save format. Keep the template in the Hangar.")
        if market:
            _require(not writer and not db.execute("SELECT 1 FROM _persistence_owners "
                     "WHERE active IS NOT 0 OR lease_expires_at IS NOT 0 OR released_at IS NULL").fetchone(),
                     "Stop Living Universe Market cleanly before using a template.")
        else:
            from .lu_compatibility import WORLD_LEVELS
            _require(version in WORLD_LEVELS and db.execute("SELECT id,level FROM _lu_world_level").fetchall()
                     == [(1, WORLD_LEVELS[version])],
                     "This Living Universe world needs a supported data level.")
        verified=True
    elif market and not verified:
        from .order_copy import verify_book
        verified=verify_book(db)
    _require(verified, "Unrecognized Market schema." if market else
             "The Game schema or its write rules differ from the supported stock build.")
    if market:
        manifest = db.execute("SELECT value FROM manifest WHERE key='manifest_json'").fetchone()
        _require(manifest and json.loads(manifest[0], object_pairs_hook=_object).get("schema_version") == 1,
                 "Unverified Market manifest.")
    else:
        _require("_migrations" in runtime, "Missing Game migration metadata.")
        for table, where in [("_persistence_owners", "active IS NOT 0 OR lease_expires_at IS NOT 0 OR released_at IS NULL"),
                             ("_persistence_outbox", "state IS NOT 'applied'"),
                             ("_persistence_rejected_rows", "1")]:
            if table in runtime:
                _require(not db.execute(f"SELECT 1 FROM {table} WHERE {where} LIMIT 1").fetchone(),
                         "Existing writer, pending or rejected Game writes.")
    _valid(db)
    return db


def _account(a, b, pilot, receiver=None):
    _require(_positive(pilot), "Invalid pilot selection.")
    cols = "account_id, legacy_key, is_gm, banned, role_mask, chat_role_mask"
    x = a.execute(f"SELECT {cols} FROM login_accounts WHERE account_id="
                  "(SELECT account_id FROM character_records WHERE character_id=? AND coalesce(is_deleted,0)=0)",
                  (pilot,)).fetchone()
    _require(x and x[1] and _positive(x[0]), "No active source pilot and account.")
    where, key = ("legacy_key=?", x[1]) if receiver is None else ("account_id=?", receiver)
    y = b.execute(f"SELECT {cols} FROM login_accounts WHERE {where}", (key,)).fetchone()
    _require(y and _positive(y[0]), "Log in once with the same account in the destination, then stop both worlds. Leave the pilot slot empty.")
    _require(y[1] == x[1], "Select the same exact login in both worlds.")
    def player(z):
        return z[2:5] == (0,0,0) and z[5] in (None,0,538968064)
    _require((player(x) and player(y)) or
             (x[1:] == y[1:] and x[2:4] == (1,0) and _positive_role(x[4])),
             "Use two ordinary accounts or the same existing GM login with identical privileges.")
    return x[0], y[0]


def _positive_role(x):
    return type(x) is int and x > 0


def resolve_account(source_game, target_game, pilot_id):
    """Match the exact case-sensitive login key without reading a password."""
    try:
        with ExitStack() as stack:
            a,b = [_open(stack, p) for p in _paths(source_game, target_game)]
            return _account(a,b,pilot_id)
    except MappingError:
        raise
    except (OSError, sqlite3.Error, ValueError, TypeError, RuntimeError):
        raise MappingError("Cannot verify receiving account on these snapshots.") from None


def _fetch(db, view, key):
    rows = db.execute(f'SELECT json FROM "{view}" WHERE key=? LIMIT 2',(key,)).fetchall()
    _require(len(rows)==1 and rows[0][0] is not None, "A personal record is missing or ambiguous.")
    return json.loads(rows[0][0],object_pairs_hook=_object)


def _site(station, markets, system=None):
    _require(_positive(station) and 60000000 <= station < 61000000,
             "Dock the pilot and store all items at supported NPC stations.")
    systems = set()
    for db in markets:
        row = db.execute("SELECT solar_system_id FROM stations WHERE station_id=?", (station,)).fetchone()
        systems.add(row[0] if row else STATIONS.get(station))
    _require(len(systems)==1 and None not in systems and (system is None or system in systems),
             "Cannot verify an NPC station in both games.")


def _assets(a, pilot, record, markets):
    items = {}
    for key, in a.execute("SELECT item_key FROM inventory_items WHERE owner_id=? ORDER BY item_key LIMIT 50001",(pilot,)):
        _require(len(items)<50000, "Too many items for one transfer. No partial transfer was made.")
        item = _fetch(a,"items",str(key))
        q,s,n = (item.get(k) for k in ("quantity","stacksize","singleton"))
        _require(all(_positive(item.get(k)) for k in ("itemID","locationID","typeID","groupID","categoryID"))
                 and item["itemID"] == key and item.get("ownerID")==pilot
                 and item.get("careerBoundCharacterID") in (None,0,pilot)
                 and type(item.get("flagID")) is int and item["flagID"]>=0 and _positive(s)
                 and type(n) is int and type(q) is int
                 and ((n==0 and q==s) or (n in (1,2) and q==-n and s==1))
                 and not item.get("spaceState") and not item.get("plasticWrapVolume"),
                 "Unsupported inventory, quantity, ownership or custody.")
        items[key] = item
    roots = set()
    for key,item in items.items():
        seen = set()
        top = item
        while top["locationID"] in items:
            _require(top["itemID"] not in seen and len(seen)<64, "Cyclic or over-deep inventory.")
            seen.add(top["itemID"])
            top = items[top["locationID"]]
        _require(top["flagID"] == 4, "An asset is outside a personal station hangar.")
        roots.add(top["locationID"])
    for station in roots:
        _site(station,markets)
    ship = items.get(record.get("shipID"))
    _require(ship and ship["categoryID"]==6 and ship["locationID"]==record["stationID"]
             and ship["typeID"]==record.get("shipTypeID"), "Missing or inconsistent active ship.")
    return items


def _skills(skills, pilot, reserved):
    _require(type(skills) is dict and skills, "No verified skill book.")
    points = 0
    for key, skill in skills.items():
        iid = skill.get("itemID")
        amount = skill.get("trainedSkillPoints")
        _require(_positive(iid) and iid not in reserved and _positive(skill.get("typeID"))
                 and key == str(skill["typeID"]) and skill.get("ownerID")==pilot
                 and skill.get("locationID")==pilot and not skill.get("inTraining")
                 and type(amount) is int and 0 <= amount < MAX
                 and skill.get("skillPoints")==amount and 0<=skill["trainedSkillLevel"]<=5,
                 "Unsupported skills or training. Pause training and check skill IDs.")
        reserved.add(iid)
        points += amount
    _require(points <= MAX, "Invalid trained SP.")
    return points

_PERSONAL = {
    "character_records":("character_id","characters"),
    "character_wallets":("character_id","walletAuthorityState"),
    "character_skill_owners":("character_id","skills"),
    "skill_training_queues":("character_id","skillQueues"),
    "personal_skill_plan_owners":("character_id","skillPlans"),
    "character_skill_trading":("character_id","skillTradingState"),
    "character_skin_owners":("character_id","shipCosmetics"),
    "character_loyalty_wallets":("owner_id","lpWallets"),
    "saved_fitting_owners":("owner_id","savedFittings"),
    "expert_system_owners":("character_id","characterExpertSystems"),
    "inventory_items":("owner_id","items"),
}
_EQUIPMENT = {
    "ship_dirt_by_item":("item_id","shipDirt"),
    "ship_skin_applications":("ship_key","shipCosmetics"),
    "ship_logo_owners":("ship_id","shipLogoFittings"),
    "ship_weapon_bank_state":("ship_key","moduleGroupingState"),
    "ship_kill_counters":("ship_key","shipKillCounters"),
    "industry_blueprints":("item_key","industryBlueprintState"),
}


def _related(db, pilot, items):
    owned = _json(list(items))
    for table,(column,view) in {**_PERSONAL,**_EQUIPMENT}.items():
        if table in _PERSONAL:
            where, value = f"{column}=?", pilot
        else:
            where,value = f"{column} IN (SELECT value FROM json_each(?))", owned
        for key, in db.execute(f"SELECT legacy_key FROM {table} WHERE {where} ORDER BY legacy_key", (value,)):
            yield view,key
    if db.execute("SELECT 1 FROM character_energy WHERE character_id=?",(pilot,)).fetchone():
        yield "characterEnergyState","characters\x1f"+str(pilot)


def _closed(db, market, pilot, ids, target):
    _require(not market.execute("SELECT 1 FROM market_orders WHERE owner_id=? AND "
        "(state NOT IN ('closed','expired','cancelled','filled') OR vol_remaining>0 OR escrow>0) LIMIT 1",
        (pilot,)).fetchone(), "A Market order or escrow still belongs to this pilot.")
    _require(not market.execute("SELECT 1 FROM market_order_events WHERE owner_id=? LIMIT 1",(pilot,)).fetchone(),
             "Market events reference this pilot.")
    # Check holds and foreign ownership at BOTH ends, including item-only reservations.
    numbers = _json(sorted(ids|{pilot}))
    tests = [
        ("market_escrows","actor_character_id wallet_owner_id return_owner_id custody_location_id return_location_id"),
        ("market_fill_operations","buyer_character_id buyer_wallet_id seller_character_id seller_wallet_id"),
        ("corp_runtime_members","character_id"),
        ("character_jump_clones","owner_id item_id"),
        ("industry_jobs","owner_id installer_id blueprint_id"),
        ("contracts","issuer_character_id issuer_owner_id assignee_id acceptor_id accepting_character_id package_item_id"),
        ("character_records","character_id ship_id") if target else ("character_records",""),
    ]
    match = " IN (SELECT value FROM json_each(?1))"
    for table,cols in tests:
        if cols:
            where = " OR ".join(c+match for c in cols.split())
            _require(not db.execute(f"SELECT 1 FROM {table} WHERE {where} LIMIT 1",(numbers,)).fetchone(),
                     "Conflicting ownership or outstanding obligation in " + table + ".")
    for table in ("market_terminal_holds","market_fill_item_legs"):
        _require(not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone(),
                 "Unresolved Market settlement or item reservation.")
    for table,fields in (("inventory_items","item_id item_key location_id owner_id career_bound_character_id"),
                         ("character_skills","item_id owner_id location_id"),
                         ("character_records","ship_id embedded_character_id legacy_char_id")):
        owner = "character_id" if table=="character_records" else "owner_id"
        where = " OR ".join(c+match for c in fields.split())
        args = (numbers,)
        if not target:
            where = f"({where}) AND {owner} IS NOT ?2"
            args += (pilot,)
        _require(not db.execute(f"SELECT 1 FROM {table} WHERE {where} LIMIT 1",args).fetchone(),
                 "Existing item ID, ship, character or foreign cargo conflict. Use a world with free IDs.")
    _require(not db.execute("SELECT 1 FROM skill_grant_receipt_owners WHERE member_key=? LIMIT 1",
                            (str(pilot),)).fetchone(), "A shared skill grant receipt references this pilot.")
    # Unknown typed roots with a direct personal or asset dependency are not portable.
    # No generic import of unrelated game tables or external add-on data.
    handled = set(_PERSONAL)|set(_EQUIPMENT)|{"character_energy"}
    for table, fields in db.execute("""
        SELECT s.name,group_concat(f.name) FROM sqlite_schema AS s,pragma_table_xinfo(s.name) AS f
        WHERE s.type='table' AND f.name IN ('character_id','owner_id','item_id','ship_id','pilot_id',
            'beneficiary_id','creator_id','issuer_id','recipient_id','actor_character_id',
            'owner_character_id','source_item_id','destination_item_id','ceo_id','member_id',
            'founder_id','holder_id','player_id','shareholder_id','assignee_id','controller_id')
        AND NOT EXISTS(SELECT 1 FROM pragma_foreign_key_list(s.name))
        GROUP BY s.name"""):
        if table in handled:
            continue
        where = " OR ".join(c+match for c in fields.split(","))
        _require(not db.execute(f'SELECT 1 FROM "{table}" WHERE {where} LIMIT 1',(numbers,)).fetchone(),
                 "Resolve linked records first. Unsupported personal dependency in "+table+".")
    for table in ("notification_mailboxes",):
        _require(not db.execute(f"SELECT 1 FROM {table} WHERE legacy_key=? OR substr(legacy_key,-length(?))=?",
                                (str(pilot),"\x1f"+str(pilot),"\x1f"+str(pilot))).fetchone(),
                 "A mailbox still references this pilot.")
    _require(not db.execute("SELECT 1 FROM scheduled_jobs j,json_tree(j.payload_json) t "
                            "WHERE CAST(t.atom AS INTEGER)"+match+" LIMIT 1",(numbers,)).fetchone(),
             "A scheduled job is linked to these assets.")


def _validate_inventory(a,pilot,items,ids):
    _require(not a.execute("SELECT 1 FROM inventory_items i JOIN inventory_items_containers c "
        "ON i.row_id=c.parent_id WHERE i.owner_id=? AND (c.anchored OR c.legacy_password IS NOT NULL "
        "OR c.general_password IS NOT NULL OR c.configuration_password IS NOT NULL)",(pilot,)).fetchone(),
        "Anchored or password-protected containers cannot transfer.")
    _require(not a.execute("SELECT 1 FROM industry_blueprints WHERE installed_job_id>0 AND "
        "item_key IN (SELECT value FROM json_each(?))",(_json(list(items)),)).fetchone(),
        "An installed blueprint cannot transfer.")
    _require(not a.execute("SELECT 1 FROM skill_training_queues WHERE character_id=? AND active",(pilot,)).fetchone(),
             "Pause training before transfer.")
    _require(not a.execute("SELECT 1 FROM character_skills AS s JOIN character_skill_owners AS o "
        "ON o.row_id=s.parent_id WHERE s.owner_id=? AND o.character_id IS NOT ?",(pilot,pilot)).fetchone(),
        "Skill belongs to another pilot.")
    _require(not a.execute("SELECT 1 FROM inventory_items WHERE owner_id=? AND "
        "(inventory_items_space_kind='object' OR (career_bound_character_id IS NOT NULL AND "
        "career_bound_character_id NOT IN (0,?)))",(pilot,pilot)).fetchone(), "Shared or deployed assets.")
    _require(not a.execute("SELECT 1 FROM ship_skin_applications WHERE (owner_id=?1 OR character_id=?1 "
        "OR ship_key IN (SELECT value FROM json_each(?2))) AND (ship_key NOT IN (SELECT value FROM json_each(?2)) "
        "OR owner_id IS NOT ?1 OR character_id IS NOT ?1)",(pilot,_json(list(items)))).fetchone(),
        "Shared ship cosmetics.")
    _require(not a.execute("SELECT 1 FROM character_records WHERE character_id!=? AND ship_id "
        "IN (SELECT value FROM json_each(?))",(pilot,_json(sorted(ids)))).fetchone(),
        "Another pilot uses this ship.")


def _map(a,b,markets,source_version,target_version,pilot,receiver,move):
    owner,_ = _account(a,b,pilot,receiver)
    character = _fetch(a,"characters",str(pilot))
    name = character["characterName"]
    corp = character.get("corporationID")
    _require(character.get("characterID",pilot)==pilot and character.get("charID",pilot)==pilot and character.get("accountId")==owner
             and _positive(corp) and 1000000 <= corp < 2000000
             and not any(character.get(k) for k in ("isDeleted","structureID","allianceID",
                 "deletedByAccountID","deletePrepareDateTime","deletionPreparedDate","corpRole","rolesAtHQ","rolesAtBase",
                 "rolesAtOther","grantableRoles","jumpClones"))
             and type(name) is str and 1 <= len(name.strip()) <= 37,
             "Only active, independent NPC-corporation pilots without shared roles or jump clones are supported.")
    if source_version != target_version:
        _require(not any("career" in k.lower() for k in character), "Career data has no matching destination format.")
    def folded(s):
        # Match the stock character service's whitespace key, including U+FEFF.
        # Keep the original stricter caseless check for Unicode aliases.
        normalized = unicodedata.normalize("NFKC", s)
        whitespace = r"[\s\ufeff]+"
        return re.sub(whitespace, " ", normalized).strip(" ").casefold()
    _require(not any(row[0]==pilot or (row[1] and folded(row[1])==folded(name))
                     for row in b.execute("SELECT character_id,character_name FROM character_records")),
             "Pilot name or ID already exists. Use a destination with a free identity.")
    _require(_positive(character.get("solarSystemID")), "The pilot must be docked.")
    _site(character.get("stationID"),markets,character["solarSystemID"])
    for key in ("homeStationID","cloneStationID"):
        if character.get(key):
            _site(character[key],markets)
    items = _assets(a,pilot,character,markets)
    ids = set(items)
    skills = _fetch(a,"skills",str(pilot))
    points = _skills(skills,pilot,ids)
    _require(pilot not in ids, "Pilot and item identity overlap.")
    wallet = a.execute("SELECT balance_cents FROM character_wallets WHERE character_id=?", (pilot,)).fetchone()
    cents = wallet[0] if wallet else _starter_balance(character,pilot)
    _require(type(cents) is int and 0<=cents<=MAX,"Missing or invalid personal wallet.")
    _validate_inventory(a,pilot,items,ids)
    _closed(a,markets[0],pilot,ids,False)
    _closed(b,markets[1],pilot,ids,True)
    _require(not list(_related(b,pilot,items)),"Destination contains personal or item records with these IDs.")
    character.update(accountId=receiver,balance=cents/100,skillPoints=points)
    graph = []
    for view,key in _related(a,pilot,items):
        if view=="characters":
            value = character
        elif view=="items":
            value = items[int(key)]
        else:
            value = _fetch(a,view,key)
        _require(not b.execute(f'SELECT 1 FROM "{view}" WHERE key=?',(key,)).fetchone(),
                 "Destination already contains personal records.")
        graph.append((view,key,value))
    welcome = _welcome(a,b,pilot)
    graph.extend(welcome)
    for db in (a,b):
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name='_persistence_owners'").fetchone():
            loaded = {k for k, in db.execute("SELECT table_name FROM _migrations")}
            _require({"identityState","accounts",*(v for v,_,_ in graph)} <= loaded,
                     "Game has not initialized the tables needed by this pilot. Start and cleanly stop both worlds.")
    digest = hashlib.sha256(_json([source_version,target_version,owner,receiver,move,graph]).encode()).hexdigest()
    if welcome:
        _advance_mail(b,welcome[0][2]["messageID"])
    for view,key,value in graph:
        b.execute(f'INSERT INTO "{view}" (key,json) VALUES (?,?)',(key,_json(value)))
    synthetic = {skill["itemID"] for skill in skills.values()
                 if skill["itemID"] == pilot * 100000 + skill["typeID"]}
    allocatable = ids - synthetic
    for kind, floor in (("character",pilot+1),("item",max(max(allocatable)+1,1990000000))):
        b.execute("INSERT INTO identity_counters(namespace,next_id) VALUES(?,?) ON CONFLICT(namespace) "
                  "DO UPDATE SET next_id=max(next_id,excluded.next_id)",(kind,floor))
    for view,key,value in graph:
        _require(_fetch(b,view,key)==value, "Destination changed a record during conversion in "+view+".")
    _require(b.execute("SELECT balance_cents FROM character_wallets WHERE character_id=?", (pilot,)).fetchone()==wallet,
             "Wallet did not survive exact cent conversion.")
    _valid(b)
    if move:
        for view,key,value in reversed(graph):
            a.execute(f'DELETE FROM "{view}" WHERE key=?',(key,))
            _require(not a.execute(f'SELECT 1 FROM "{view}" WHERE key=?',(key,)).fetchone(),
                     "Source removal failed.")
        _require(not list(_related(a,pilot,items)), "Source retained personal records.")
        _valid(a)
    return dict(pilot_id=pilot,account_id=receiver,source_account_id=owner,name=name,items=len(items),
                ships=sum(i["categoryID"]==6 for i in items.values()),skills=len(skills),
                skill_points=points,wallet_cents=cents,move=move,digest=digest)


def transfer(source_game, target_game, source_market, target_market, *, source_version,
             target_version, pilot_id, account_id, move=False, inspect_only=False):
    """Apply one pilot to private staging files. Inspection exercises then rolls back both writes."""
    try:
        _require(source_version in GAME and target_version in GAME and _positive(account_id)
                 and type(move) is bool and type(inspect_only) is bool, "Invalid pilot transfer request.")
        with ExitStack() as stack:
            sg,tg,sm,tm = _paths(source_game,target_game,source_market,target_market)
            a = _open(stack,sg,writer=move,version=source_version)
            b = _open(stack,tg,writer=True,version=target_version)
            markets = [_open(stack,path,market=True) for path in (sm,tm)]
            result = _map(a,b,markets,source_version,target_version,pilot_id,account_id,move)
            if not inspect_only:
                b.commit()
                if move:
                    a.commit()
        _paths(sg,tg,sm,tm)
        return result
    except MappingError:
        raise
    except (OSError, sqlite3.Error, ValueError, TypeError, RuntimeError, KeyError, AttributeError, OverflowError):
        raise MappingError("Cannot verify every record in these detached snapshots. Discard both staging files.") from None


def _starter_balance(character, pilot):
    """Match the two original creation grants. Never synthesize a missing wallet."""
    journal = character.get("walletJournal")
    plex = character.get("plexVaultTransactions")
    _require(character.get("balance")==100000 and character.get("plexBalance")==2222
             and character.get("aurBalance")==0 and character.get("balanceChange")==0
             and not character.get("marketTransactions") and not character.get("walletOperationReceipts")
             and isinstance(journal,list) and len(journal)==1 and isinstance(plex,list) and len(plex)==1,
             "Missing wallet authority or unexpected starting balances.")
    isk, vault = journal[0], plex[0]
    _require(isinstance(character.get("createDateTime"),str) and character["createDateTime"].isdigit()
             and int(character["createDateTime"])>0
             and isk.get("amount")==isk.get("balance")==100000 and isk.get("entryTypeID")==3
             and isk.get("accountKey")==1000 and isk.get("sortValue")==1
             and isk.get("currency")==1 and isk.get("description")=="Initial character creation ISK grant"
             and isk.get("referenceID")==isk.get("ownerID1")==isk.get("ownerID2")==pilot
             and vault.get("reason")=="Initial character creation PLEX grant"
             and vault.get("categoryMessageID")==vault.get("summaryMessageID")==1021282
             and vault.get("summaryText")==vault.get("reason")
             and vault.get("amount")==vault.get("balance")==2222
             and isk.get("transactionDate")==vault.get("transactionDate")==character.get("createDateTime")
             and _positive(isk.get("transactionID")) and _positive(vault.get("transactionID")),
             "Unverified initial ISK or PLEX journal.")
    return 10000000


def _welcome(a,b,pilot):
    """Move only a single unshared stock welcome. Never merge inboxes or renumber mail."""
    key = "mailboxes\x1f"+str(pilot)
    for db in (a,b):
        for table in ("mailing_list_members","mailing_list_access"):
            _require(not db.execute(f"SELECT 1 FROM {table} WHERE member_key=? LIMIT 1",(str(pilot),)).fetchone(),
                     "A mailing list references this pilot.")
        _require(not db.execute("SELECT 1 FROM mail_messages WHERE sender_id=? LIMIT 1",(pilot,)).fetchone(),
                 "Sent mail is linked to this pilot.")
    def records(db):
        rec = db.execute("SELECT parent_id FROM mail_character_recipients WHERE character_id=? LIMIT 2",(pilot,)).fetchall()
        box = db.execute("SELECT 1 FROM mailboxes_by_character WHERE legacy_key=?",(key,)).fetchone()
        return rec,box
    _require(not any(records(b)), "A destination mailbox references this pilot.")
    rec,box = records(a)
    if not rec and not box:
        return []
    _require(len(rec)==1 and box, "Unresolved correspondence. Only personal starter mail is supported.")
    mid, = a.execute("SELECT message_id FROM mail_messages WHERE row_id=?",rec[0]).fetchone()
    _require(_positive(mid) and _positive(mid+1), "Invalid message identity.")
    message = "messages\x1f"+str(mid)
    letter = _fetch(a,"mail",message)
    inbox = _fetch(a,"mail",key)
    _require(letter["messageID"]==mid and letter["senderID"]==140000004 and letter.get("title")=="Welcome to EveJS Elysian"
             and not letter.get("toListID") and not letter.get("toCorpOrAllianceID")
             and letter.get("toCharacterIDs")==[pilot] and list(inbox["statuses"])==[str(mid)]
             and inbox["statuses"][str(mid)]["messageID"]==mid and not inbox.get("labels")
             and a.execute("SELECT count(*) FROM mailbox_message_status WHERE message_id=?",(mid,)).fetchone()==(1,)
             and not b.execute("SELECT 1 FROM mail_messages WHERE message_id=? OR legacy_key=?",(mid,message)).fetchone()
             and not b.execute("SELECT 1 FROM mailbox_message_status WHERE message_id=?",(mid,)).fetchone(),
             "Shared mail or occupied welcome message ID.")
    return [("mail",message,letter),("mail",key,inbox)]


def _advance_mail(db,mid):
    # The allocator belongs to this world. Only advance it, never import the source allocator.
    for key in ("messages","mailboxes","mailingLists"):
        if not db.execute("SELECT 1 FROM mail WHERE key=?",(key,)).fetchone():
            db.execute("INSERT INTO mail(key,json) VALUES(?,'{}')",(key,))
    if db.execute("SELECT 1 FROM mail_allocator").fetchone():
        _require(db.execute("SELECT next_message_id FROM mail_allocator WHERE legacy_key='_meta'").fetchone()[0]>0,
                 "Unverified mail allocator.")
        db.execute("UPDATE mail_allocator SET next_message_id=max(next_message_id,?) WHERE legacy_key='_meta'",(mid+1,))
    else:
        _require(not db.execute("SELECT 1 FROM mail_messages LIMIT 1").fetchone(),"Missing mail allocator.")
        db.execute("INSERT INTO mail(key,json) VALUES('_meta',?)",(_json(dict(nextMessageID=mid+1,nextMailingListID=500000000)),))

