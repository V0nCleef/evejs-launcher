"""Numeric-only inventory and custody facts in the selected pilot's read transaction.

This is not a serialization of a save. In particular no account authority, custom
info, container passwords, item labels or wallet events may leave the provider.
"""
from dataclasses import dataclass

LIMIT = 4096  # supplemental view only. Refuse overflow. Never truncate a graph.
MAX_DEPTH = 64
MAX_INT = 9007199254740991
TABLES = {
    "inventory_items": "ef658e9a757c084c3635cff28f35c5976ca57f7d1870f93e0c3a982cacd00768",
    "market_escrows": "990b4f7f7c50335769cfe01b357028df67da761cd955974fe6353292b3d6b8e6",
    "character_wallets": "a8f4d6afe0191aa5ba718c7fdceb851eb9c1558bca08b51e10cab80576b13446",
    "corp_runtime_members": "36ca5ac9f8c056b6b6b3592a24062a477b68b6c3301ded1b4e94c0de5f37c420",
}
CATALOG = """SELECT name,sql FROM main.sqlite_schema WHERE type='table'
  AND name IN ('inventory_items','market_escrows','character_wallets','corp_runtime_members')
  AND length(sql) BETWEEN 1 AND 65536 LIMIT 5"""

# Bind the match in SQL as well as Python. No foreign child data is projected.
# Hold and wallet checks deliberately return booleans. A clear flag is not an
# assertion that the other database or the wider settlement graph is clean.
CONTEXT = """SELECT c.ship_id,c.ship_type_id,c.solar_system_id,
   CASE WHEN a.is_gm=0 AND a.role_mask='0' AND
         (a.chat_role_mask IS NULL OR a.chat_role_mask='0') THEN 0 ELSE 1 END,
   EXISTS(SELECT 1 FROM main.market_escrows WHERE
         c.character_id IN (actor_character_id,wallet_owner_id,return_owner_id)),
   EXISTS(SELECT 1 FROM main.corp_runtime_members WHERE character_id=c.character_id),
   EXISTS(SELECT 1 FROM main.character_wallets WHERE character_id=c.character_id
         AND legacy_key='character:'||c.character_id
         AND typeof(balance_cents)='integer' AND balance_cents BETWEEN 0 AND 9007199254740991)
 FROM main.character_records AS c JOIN main.login_accounts AS a ON c.account_id=a.account_id
 WHERE c.character_id=? LIMIT 2"""

ITEMS = f"""SELECT i.item_key, i.item_id, i.owner_id, i.type_id, i.category_id,
   i.location_id, i.flag_id, i.stack_size, i.encoded_quantity, i.singleton_code,
   EXISTS(SELECT 1 FROM main.inventory_items AS j
          WHERE j.location_id=i.item_key AND j.owner_id IS NOT i.owner_id),
   EXISTS(SELECT 1 FROM main.inventory_items AS p
          WHERE p.item_key=i.location_id AND p.owner_id IS NOT i.owner_id)
 FROM main.inventory_items AS i WHERE i.owner_id=? ORDER BY i.item_key LIMIT {LIMIT+1}"""


@dataclass(frozen=True)
class Item:
    item_id: int
    type_id: int
    category: int
    parent: int
    flag: int
    quantity: int
    depth: int

    @property
    def kind(self):
        if self.category == 6:
            return "shipClass"
        if self.flag == 4:
            return "hangar"
        if self.flag == 5:
            return "cargo"
        if self.flag in (134,182):
            return "ore"
        if self.category == 7 and (11 <= self.flag <= 34 or 92 <= self.flag <= 99):
            return "fitted"
        return "flag"


@dataclass(frozen=True)
class Inventory:
    items: tuple = ()
    issues: tuple = ("unreadable",)
    ship: int | None = None
    system: int | None = None
    station: int | None = None

    @property
    def verified_rows(self):
        return "unreadable" not in self.issues


def whole(x, minimum=1):
    return type(x) is int and minimum <= x <= MAX_INT


def _bit(n):
    if type(n) is not int or n not in (0,1):
        raise ValueError("Invalid flag")
    return n == 1


def _graph(rows, owner, station, system, issues):
    if type(rows) is not list or len(rows) > LIMIT:
        raise ValueError("Inventory size")
    graph = {}
    for entry in rows:
        if type(entry) not in (tuple,list) or len(entry) != 12:
            raise ValueError("Inventory columns")
        key, iid, custodian, tid, cat, parent, flag, stack, quantity, singleton, mixed, foreign = entry
        if not (all(whole(i) for i in (key,iid,custodian,tid,cat,parent,stack))
                and whole(flag,0) and key == iid and custodian == owner
                and key not in graph and key not in (station,system,owner)
                and type(singleton) is int and type(quantity) is int
                and ((singleton == 0 and quantity == stack)
                     or (singleton in (1,2) and quantity == -singleton and stack == 1))):
            raise ValueError("Inconsistent item")
        if _bit(mixed) | _bit(foreign):
            issues.add("shared")
        graph[key] = (iid, tid, cat, parent, flag, stack)

    # Iterative graph walk also handles valid parent IDs higher than child IDs.
    depths = {}
    for iid in graph:
        current, chain = iid, set()
        path = []
        while current in graph and current not in depths:
            if current in chain or len(path) >= MAX_DEPTH:
                raise ValueError("Invalid depth")
            chain.add(current)
            path.append(current)
            current = graph[current][3]
        if current not in depths and current not in (station, system, owner):
            issues.add("unknownRoot")
        depth = depths.get(current, -1)
        for node in reversed(path):
            depth += 1
            if depth >= MAX_DEPTH:
                raise ValueError("Invalid depth")
            depths[node] = depth
    return tuple(Item(*graph[k],depths[k]) for k in sorted(graph,key=lambda i:(depths[i],i)))


def read(owner, station, packet):
    if packet is None:
        return Inventory()
    if type(packet) is not dict or set(packet) != {"context","items"}:
        raise ValueError("Inventory format")
    context = packet["context"]
    if type(context) not in (list,tuple) or len(context) != 7:
        raise ValueError("Inventory context")
    ship, ship_type, system, restricted, escrow, membership, wallet = context
    issues = set()
    if _bit(restricted):
        issues.add("restricted")
    if _bit(escrow):
        issues.add("escrow")
    if _bit(membership):
        issues.add("member")
    if not _bit(wallet):
        issues.add("wallet")
    station = station if whole(station) else None
    system = system if whole(system) else None
    if not station or not system:
        issues.add("notDocked")
    try:
        items = _graph(packet["items"],owner,station,system,issues)
    except ValueError:
        issues.add("unreadable")
        items = ()
    if (not whole(ship) or not whole(ship_type) or
            not any(i.item_id == ship and i.category == 6 and i.type_id == ship_type
                    and i.parent == station and i.quantity == 1 for i in items)):
        issues.add("shipMismatch")
        ship = None
    return Inventory(items,tuple(sorted(issues)),ship,system,station)


def native(connection, char_id, schema, hash_text):
    tables = expected(schema)
    observed = {n:hash_text(sql) for n,sql in connection.execute(CATALOG)}
    if observed.keys()!=tables.keys() or any(observed[k] not in allowed(tables[k]) for k in tables):
        return None
    context, = connection.execute(CONTEXT,(char_id,)).fetchall()
    return dict(context=context,items=connection.execute(ITEMS,(char_id,)).fetchall())


def expected(schema):
    if schema == 36:
        return dict(TABLES,inventory_items=(
            "9bf1777b41e30583934babd201eb3550bf2aaf84d1efa301cd3991ca2af36871",
            TABLES["inventory_items"]))
    return TABLES


def allowed(entry):
    return entry if isinstance(entry,tuple) else (entry,)


def spec():
    return dict(catalog=CATALOG,context=CONTEXT,items=ITEMS,
                tables={v:{k:allowed(d) for k,d in expected(v).items()} for v in (35,36)})


NODE = """
    const inv = scope.inventory;
    const valid = inv.tables[db.pragma("user_version",{simple:true})];
    const objects = db.prepare(inv.catalog).all();
    training.inventory = null;
    if (objects.length === 4 && objects.every(r => valid[r.name].includes(sha(r.sql)))) {
      const row = db.prepare(inv.context).raw().all(id);
      if (row.length !== 1) throw Error("Inventory context");
      training.inventory = {context:row[0],items:db.prepare(inv.items).raw().all(id)};
    }
"""

