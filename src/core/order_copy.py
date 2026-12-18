"""Copy live personal orders on DETACHED, stopped stock snapshots only.

Parent verifies the installation, takes and checks backups, seals these bytes to
the pilot capsule, and commits or discards BOTH staged databases together.
There is no service discovery, direct publication, cancellation or refund here.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from functools import wraps
from pathlib import Path
from hashlib import sha256
import json
import sqlite3

from . import pilot_mapping as pm

MAX_BYTES = 4*1024*1024
MAX_ORDERS = 1000
BASE = 9_200_000_000
ORDER = ("order_id","owner_id","is_corp","wallet_division","station_id","solar_system_id",
         "constellation_id","region_id","type_id","price","vol_entered","vol_remaining",
         "min_volume","bid","range_value","duration_days","escrow","state","source",
         "issued_at","last_state_change_at","updated_at")
ESCROW = {"orderId","ownerId","isCorp","walletOwnerId","accountKey","escrowType",
          "typeId","stationId","remainingQuantity","issuedAt","durationDays","createdAt","updatedAt"}
SELL = {"sourceOwnerId","sourceLocationId","sourceFlagId","escrowLocationID","escrowState"}
BUY = {"price","escrowAmount","fillAttemptSequence"}
BOOKS = frozenset((
    # Exact shared-schema DDL, the official builder's compact indexes, and the
    # daemon's station indexes, with and without the stock fill receipt table.
    "8a565a2eb8c86b36083bba7212069e2ef618f028a8a7e0efaca3adfe0591f06b",
    "ddfccf233db7a1aea0a46870349ded90827c733847ecb3b8732bc9aef796a446",
    "1ab8b5dd2f45808ff1f28c2c04ab9e445c17c9285179fa74f073da01d39493ae",
    "3441a72fc6fc7ec39e3199a05be4b068859868ec09808bd6fdf54ffa199bc22e",
    "b83f8db690755fc4c3cd612cbc0a4fd256d676ac87568dd594cc7d61b1580c02",
    "b30a0d4ec74b831ba7cf8f411ceaaa40ea4c62c8e8f616d61ab605e91309a5f7",
))
BAD = "A live order or its escrow is malformed. The original Market must be checked first."


class OrderError(ValueError):
    pass


def _need(ok, reason=BAD):
    if not ok:
        raise OrderError(reason)


def _safe(fn):
    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except OrderError:
            raise
        except pm.MappingError as exc:
            raise OrderError(str(exc)) from None
        except (OSError, sqlite3.Error, ArithmeticError, ValueError, TypeError, KeyError, IndexError, RuntimeError):
            raise OrderError(BAD) from None
    return checked


def _bytes(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(",",":")).encode()


def _hash(value):
    return sha256(_bytes(value)).hexdigest()


def _book(db,attached):
    sql = "SELECT type,name,tbl_name,sql FROM " + ("m." if attached else "") + \
          "sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY 1,2 LIMIT 27"
    rows = [(k,n,t,s.replace("\r\n","\n") if s else s) for k,n,t,s in db.execute(sql)]
    return _hash(rows) in BOOKS


def verify_book(db):
    """Definition check only. Callers must also verify the manifest and integrity."""
    return _book(db,False)


@contextmanager
def _pair(game,market,version,write=False):
    _need(version in pm.GAME, "Only stock EveJS 261126.2 and 261130.2 support order copies.")
    game,market=pm._paths(game,market)
    with ExitStack() as stack:
        db=pm._open(stack,game,writer=write,version=version)
        db.execute("ATTACH DATABASE ? AS m",(market.as_uri()+("?mode=rw" if write else "?mode=ro&immutable=1"),))
        _need(_book(db,True),"Unsupported Market definitions, indexes or receipt format.")
        manifest=db.execute("SELECT value FROM m.manifest WHERE key='manifest_json'").fetchone()
        _need(manifest and json.loads(manifest[0],object_pairs_hook=pm._object)["schema_version"]==1,
              "The Market has no supported stock manifest.")
        _integrity(db)
        yield db
        if write:
            pm._valid(db)
            _integrity(db)
            db.commit()
    pm._paths(game,market)


def _integrity(db):
    _need(db.execute("PRAGMA m.integrity_check(1)").fetchone()==("ok",)
          and not db.execute("PRAGMA m.foreign_key_check").fetchone(),"Market database failed verification.")


def _time(stamp):
    _need(type(stamp) is str and 10<len(stamp)<64)
    value=datetime.fromisoformat(stamp.replace("Z","+00:00"))
    _need(value.tzinfo is not None)
    return value


def _money(value):
    _need(type(value) in (float,int) and value>0)
    cents=Decimal(str(value))*100
    _need(cents==int(cents) and 0<cents<=pm.MAX)
    return int(cents)


def _positive(value):
    return type(value) is int and 0<value<=pm.MAX


def _entry(record,pilot):
    _need(type(record) is dict and set(record) in ({"row","escrow","stack"},{"row","escrow","stack","expiry"}))
    o,e,stack = record["row"],record["escrow"],record["stack"]
    _need(type(o) is dict and set(o)==set(ORDER) and type(e) is dict and type(stack) is list)
    _need(all(_positive(o[k]) for k in ("order_id","owner_id","station_id","solar_system_id","constellation_id",
                                         "region_id","type_id","vol_entered","vol_remaining","min_volume","duration_days")))
    _need(o["order_id"]<100_000_000 and o["owner_id"]==pilot and o["source"]=="player" and o["state"]=="open"
          and type(o["is_corp"]) is int and o["is_corp"]==0 and o["wallet_division"]==1000
          and type(o["wallet_division"]) is int and type(o["escrow"]) in (int,float) and o["escrow"]==0,
          "Only live personal orders with a single pilot wallet are supported.")
    _need(type(o["bid"]) is int and o["bid"] in (0,1) and o["duration_days"] in (1,3,7,14,30,90)
          and type(o["range_value"]) is int and o["range_value"] in (-1,0,1,2,3,4,5,10,20,30,40,32767)
          and 60_000_000<=o["station_id"]<61_000_000,
          "This order uses an unsupported range, duration or structure.")
    _need(o["vol_remaining"]==o["vol_entered"] and o["min_volume"]<=o["vol_remaining"],
          "Partly filled orders require their original settlement history.")
    _time(o["issued_at"])
    _time(o["updated_at"])
    if o["last_state_change_at"] is not None:
        _time(o["last_state_change_at"])
    _need(not any(k in e for k in ("terminalSettlementHold","pendingFill")),
          "An order still has a pending trade or terminal settlement hold.")
    bid=bool(o["bid"])
    _need(set(e)==ESCROW | (BUY if bid else SELL), "Unknown or incomplete order escrow fields.")
    _need(e["ownerId"]==pilot==e["walletOwnerId"] and e["isCorp"] is False and e["accountKey"] is None
          and e["escrowType"]==("buy" if bid else "sell") and e["orderId"]==str(o["order_id"])
          and e["typeId"]==o["type_id"] and e["stationId"]==o["station_id"]
          and e["remainingQuantity"]==o["vol_remaining"] and e["durationDays"]==o["duration_days"]
          and all(_positive(e[k]) for k in ("ownerId","walletOwnerId","typeId","stationId","remainingQuantity","durationDays")),
          "A player order and its escrow disagree about ownership, type, station or volume.")
    for key in ("issuedAt","createdAt","updatedAt"):
        _time(e[key])
    if "expiry" in record:
        expiry=record["expiry"]
        _need(type(expiry) is list and len(expiry)==3 and all(_positive(v) for v in expiry)
              and expiry[1]<=expiry[2] and expiry[0]==_expiry_ms(e)+1000,
              "The scheduled expiry does not match the recorded order.")
    value=_money(o["price"])*o["vol_remaining"]
    _need(value<=pm.MAX)
    if bid:
        _need(not stack and _money(e["price"])==_money(o["price"]) and _money(e["escrowAmount"])==value
              and type(e["fillAttemptSequence"]) is int and e["fillAttemptSequence"]==0,
              "The buy reserve does not exactly match the open order, or a fill was attempted.")
    else:
        _need(e["escrowState"]=="active" and e["sourceOwnerId"]==pilot
              and e["sourceLocationId"]==o["station_id"] and e["sourceFlagId"]==4
              and e["escrowLocationID"]==BASE+o["order_id"]
              and all(_positive(e[k]) for k in ("sourceOwnerId","sourceLocationId","sourceFlagId","escrowLocationID")),
              "Only settled custody from a personal station hangar can be copied.")
        _need(0<len(stack)<=50000 and all(type(pair) is list and len(pair)==3 and _positive(pair[0])
              and _positive(pair[1]) and type(pair[2]) is str and len(pair[2])==64 for pair in stack)
              and sum(pair[1] for pair in stack)==o["vol_remaining"],
              "The listed quantity does not match the held items.")
    return dict(order_id=o["order_id"],side="buy" if bid else "sell",type_id=o["type_id"],
                station_id=o["station_id"],quantity=o["vol_remaining"],reserved_cents=value if bid else 0)


def _describe(body):
    _need(type(body) is dict and set(body)=={"format","version","pilot_id","orders","fingerprint"}
          and body["format"]=="personal-orders-1" and body["version"] in pm.GAME
          and _positive(body["pilot_id"]) and type(body["orders"]) is list and 0<len(body["orders"])<=MAX_ORDERS
          and type(body["fingerprint"]) is str and len(body["fingerprint"])==64)
    details=[_entry(record,body["pilot_id"]) for record in body["orders"]]
    keys=[d["order_id"] for d in details]
    ids=[v[0] for record in body["orders"] for v in record["stack"]]
    _need(keys==sorted(set(keys)) and len(ids)==len(set(ids)),"Duplicate order or held item identity.")
    return dict(pilot_id=body["pilot_id"],version=body["version"],orders=len(details),details=details,
                buy_orders=sum(d["side"]=="buy" for d in details),sell_orders=sum(d["side"]=="sell" for d in details),
                reserved_cents=sum(d["reserved_cents"] for d in details),
                listed_units=sum(d["quantity"] for d in details if d["side"]=="sell"))


def _unpack(blob):
    _need(type(blob) is bytes and 0<len(blob)<=MAX_BYTES)
    key,body=json.loads(blob.decode("utf8"),object_pairs_hook=pm._object)
    _need(key==_hash(body) and _bytes([key,body])==blob,"Order data changed or is incomplete.")
    return body,_describe(body)


@_safe
def describe(blob):
    return _unpack(blob)[1]


def _pilot(db,pilot):
    row=db.execute("""SELECT character_name,balance_cents FROM character_records c JOIN character_wallets w
                    ON c.character_id=w.character_id WHERE c.character_id=? AND coalesce(c.is_deleted,0)=0""",(pilot,)).fetchone()
    _need(row and type(row[0]) is str and type(row[1]) is int and 0<=row[1]<=pm.MAX,
          "The order holder has no verified personal wallet or active character.")
    return _hash([pilot,*row])


def _guards(db,pilot):
    for table in ("market_fill_operations","market_fill_item_legs","market_terminal_holds"):
        _need(not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone(),
              "A market fill or settlement hold is unresolved. Finish settlement and stop both services cleanly.")
    _need(not db.execute("SELECT 1 FROM scheduled_jobs WHERE job_type LIKE 'market-fill.%' LIMIT 1").fetchone(),
          "Market fill recovery is still scheduled.")
    _need(not db.execute("SELECT 1 FROM m.market_order_events WHERE owner_id=? LIMIT 1",(pilot,)).fetchone(),
          "A Market settlement event references this pilot. Its history stays in the source world.")


def _receipt(db,oid):
    return (db.execute("SELECT 1 FROM m.sqlite_schema WHERE name='market_fill_receipts'").fetchone()
            and db.execute("SELECT 1 FROM m.market_fill_receipts WHERE order_id=? LIMIT 1",(oid,)).fetchone())


def _inventory(db,record,pilot,held):
    o=record["row"]
    location=BASE+o["order_id"]
    result=[]
    if held:
        ids=[r[0] for r in db.execute("SELECT item_key FROM inventory_items WHERE location_id=? ORDER BY item_key LIMIT 50001",(location,))]
        _need(not ids or o["bid"]==0,"Unexpected goods are attached to a buy order.")
    else:
        ids=[pair[0] for pair in record["stack"]]
    for iid in ids:
        item=pm._fetch(db,"items",str(iid))
        quantity=item.get("stacksize")
        _need(item.get("ownerID")==pilot and item.get("itemID")==iid and item.get("typeID")==o["type_id"]
              and item.get("locationID")==(location if held else o["station_id"]) and item.get("flagID")==4
              and item.get("singleton")==0 and _positive(quantity) and item.get("quantity")==quantity
              and not db.execute("SELECT 1 FROM inventory_items WHERE location_id=? LIMIT 1",(iid,)).fetchone(),
              "A listed stack changed, contains other items or is in shared custody.")
        item["locationID"]=o["station_id"]
        result.append([iid,quantity,_hash(item)])
    return result


def _expiry_ms(e):
    return int(_time(e["issuedAt"]).timestamp()*1000 + 0.0005)+86_400_000*e["durationDays"]


def _job(db,oid):
    return db.execute("""SELECT job_key,job_type,state,attempts,lease_token,lease_until_unix_ms,payload_json,
        due_unix_ms,created_unix_ms,updated_unix_ms,dead_lettered_unix_ms,last_error
        FROM scheduled_jobs WHERE job_key=? OR job_key=? LIMIT 2""",
        (f"market-order:{oid}:expire",f"market-order:{oid}:terminal")).fetchall()


def _capture(db,version,pilot):
    _need(_positive(pilot))
    rows=db.execute("SELECT "+",".join(ORDER)+" FROM m.market_orders WHERE owner_id=? AND state='open' "
                    "ORDER BY order_id LIMIT 1001",(pilot,)).fetchall()
    keys={r[0] for r in db.execute("SELECT escrow_key FROM market_escrows WHERE actor_character_id=?1 "
                                  "OR wallet_owner_id=?1 OR return_owner_id=?1 LIMIT 1001",(pilot,))}
    _need(keys=={str(row[0]) for row in rows},
          "Live orders and their escrows do not match. Check pending, orphaned or corporate custody.")
    if not rows:return b""
    _guards(db,pilot)
    body=dict(format="personal-orders-1",version=version,pilot_id=pilot,orders=[],fingerprint=_pilot(db,pilot))
    for row in rows:
        oid=row[0]
        entry=dict(row=dict(zip(ORDER,row)),escrow=pm._fetch(db,"marketEscrow",str(oid)))
        entry["stack"]=_inventory(db,entry,pilot,True)
        _entry(entry,pilot)
        _need(not _receipt(db,oid) and not db.execute("SELECT 1 FROM m.market_order_events WHERE order_id=?",(oid,)).fetchone(),
              "A live order already has receipts or settlement events.")
        for key,kind,state,attempts,token,until,payload,due,created,updated,dead,error in _job(db,oid):
            job=json.loads(payload,object_pairs_hook=pm._object)
            _need(key==f"market-order:{oid}:expire" and kind=="market-order.expire" and state=="scheduled"
                  and not attempts and token is None and not until and not dead and error is None
                  and type(job) is dict and set(job)=={"orderID","expiryAtMs"}
                  and job["orderID"]==str(oid) and _positive(job["expiryAtMs"]) and job["expiryAtMs"]==due-1000,
                  "This order has pending expiry recovery or a leased scheduler job.")
            entry["expiry"]=[due,created,updated]
        _need(_catalog(db,entry["row"]), "The source Market cannot identify this order's station or item.")
        body["orders"].append(entry)
    _describe(body)
    blob=_bytes([_hash(body),body])
    _need(len(blob)<=MAX_BYTES, "Orders exceed the supported portable size.")
    return blob


@_safe
def capture(game,market,*,version,pilot_id):
    """Read-only. Empty bytes means use the existing ordinary pilot path."""
    with _pair(game,market,version) as db:
        return _capture(db,version,pilot_id)


def _catalog(db,o):
    station=db.execute("SELECT solar_system_id,constellation_id,region_id FROM m.stations WHERE station_id=?",
                       (o["station_id"],)).fetchone()
    return station==(o["solar_system_id"],o["constellation_id"],o["region_id"]) and bool(
        db.execute("SELECT 1 FROM m.market_types WHERE type_id=? AND published=1",(o["type_id"],)).fetchone())


def _summary(db,record):
    # state.rs::compute_single_summary_row_for_region. System seed summaries
    # do not include player orders. Ties use the lowest station ID.
    o=record["row"]
    region,kind=o["region_id"],o["type_id"]
    cells=[]
    for side,table,sort in ((0,"seed_stock","ASC"),(1,"seed_buy_orders","DESC")):
        result=db.execute(f"""WITH book AS (
            SELECT price,quantity,station_id FROM m.{table}
             WHERE region_id=?1 AND type_id=?2 AND quantity>0
            UNION ALL
            SELECT price,vol_remaining,station_id FROM m.market_orders
             WHERE region_id=?1 AND type_id=?2 AND state='open' AND bid=?3 AND vol_remaining>0
               AND (?3=0 OR source='player'))
            SELECT price,(SELECT sum(quantity) FROM book),station_id
              FROM book ORDER BY price {sort},station_id LIMIT 1""",(region,kind,side)).fetchone()
        cells.extend(result or (None,0,None))
    db.execute("DELETE FROM m.region_summaries WHERE region_id=? AND type_id=?",(region,kind))
    if cells[1] or cells[4]:
        db.execute("INSERT INTO m.region_summaries VALUES (?,?,?,?,?,?,?,?,?)",
                   (region,kind,*cells,datetime.now(timezone.utc).isoformat()))


def _relocate(db,record,pilot,held):
    o=record["row"]
    origin,target=o["station_id"],BASE+o["order_id"]
    if not held:origin,target=target,origin
    for iid,quantity,key in record["stack"]:
        _need(db.execute("""UPDATE inventory_items SET location_id=? WHERE item_key=? AND owner_id=?
            AND location_id=? AND flag_id=4 AND type_id=?""",(target,iid,pilot,origin,o["type_id"])).rowcount==1)
    _need(_inventory(db,record,pilot,held)==record["stack"],"Could not verify the listed stack after staging.")


@_safe
def detach(game,market,blob,*,version):
    """Run ONLY on throw-away input copies before the ordinary capsule.store."""
    body,details=_unpack(blob)
    pilot=body["pilot_id"]
    with _pair(game,market,version,True) as db:
        _need(_capture(db,version,pilot)==blob,"The source order graph changed. Start the copy again.")
        for record in body["orders"]:
            oid=record["row"]["order_id"]
            _relocate(db,record,pilot,False)
            db.execute("DELETE FROM marketEscrow WHERE key=?",(str(oid),))
            db.execute("DELETE FROM scheduled_jobs WHERE job_key=?",(f"market-order:{oid}:expire",))
            _need(db.execute("DELETE FROM m.market_orders WHERE order_id=? AND owner_id=?",(oid,pilot)).rowcount==1)
            _summary(db,record)
        _need(_pilot(db,pilot)==body["fingerprint"] and _capture(db,version,pilot)==b"")
    return details



def _high_water(db):
    allocated=db.execute("SELECT seq FROM m.sqlite_sequence WHERE name='market_orders' LIMIT 2").fetchall()
    top=db.execute("SELECT max(order_id) FROM m.market_orders").fetchone()[0]
    _need(len(allocated)<=1 and (not allocated or (type(allocated[0][0]) is int and allocated[0][0]>=0)),
          "The destination Market has an invalid order allocator.")
    seq=allocated[0][0] if allocated else 0
    _need(top is None or (_positive(top) and top<=seq),
          "The destination order allocator is behind its live book.")
    return seq


def _identity(db,version):
    files={k:v for _,k,v in db.execute("PRAGMA database_list") if k in ("main","m")}
    def identify(name):
        path=Path(files[name]).resolve(strict=True)
        s=path.stat()
        return (path,s.st_dev,s.st_ino)
    return (version,identify("main"),identify("m"))


class _Batch:
    """One in-memory context per staging pass. Never serialize or reconstruct it from pilot data."""
    def __init__(self,db,version):
        self.target=_identity(db,version)
        self.initial=self.expected=_high_water(db)

    def verify(self,db,version):
        _need(self.target==_identity(db,version) and self.expected==_high_water(db),
              "The staging files or destination order allocator changed. Start the batch again.")


@_safe
def begin_batch(game,market,*,version):
    """Call once before the first capsule.restore, only on the two detached destination files."""
    with _pair(game,market,version) as db:
        return _Batch(db,version)


def _collision(db,o,batch):
    oid=o["order_id"]
    if (db.execute("SELECT 1 FROM m.market_orders WHERE order_id=?",(oid,)).fetchone()
            or db.execute("SELECT 1 FROM m.market_order_events WHERE order_id=?",(oid,)).fetchone()
            or _receipt(db,oid) or _job(db,oid)
            or db.execute("SELECT 1 FROM market_escrows WHERE escrow_key=? OR custody_location_id=?",
                          (str(oid),BASE+oid)).fetchone()
            or db.execute("SELECT 1 FROM inventory_items WHERE location_id=?",(BASE+oid,)).fetchone()):
        return "The destination already uses this order ID, its custody location or settlement history."
    if (batch.initial>=oid if batch is not None else
            db.execute("SELECT 1 FROM m.sqlite_sequence WHERE name='market_orders' AND seq>=?",(oid,)).fetchone()):
        return "The destination already allocated this order ID."
    if not _catalog(db,o):
        return "The station or market type is missing or differs in the destination."
    return None


def _review(db,version,body,details,batch):
    if batch is not None:
        _need(type(batch) is _Batch,"A fresh order batch is required.")
        batch.verify(db,version)
    pilot=body["pilot_id"]
    blockers=[]
    losses=[]
    eligible=[]
    _guards(db,pilot)
    if _pilot(db,pilot)!=body["fingerprint"]:
        blockers.append("The restored pilot identity or wallet does not match the order holder.")
    if (db.execute("SELECT 1 FROM m.market_orders WHERE owner_id=?",(pilot,)).fetchone()
            or db.execute("SELECT 1 FROM market_escrows WHERE actor_character_id=?1 OR wallet_owner_id=?1 "
                          "OR return_owner_id=?1",(pilot,)).fetchone()):
        blockers.append("The destination already has orders or escrow for this pilot. Replaying a copy is blocked.")
    now=datetime.now(timezone.utc)
    for record,detail in zip(body["orders"],details["details"]):
        o=record["row"]
        if _inventory(db,record,pilot,False)!=record["stack"]:
            blockers.append("The personal stack needed for this sell order differs.")
        expiry=min(_time(o["issued_at"]),_time(record["escrow"]["issuedAt"])) + timedelta(days=o["duration_days"])
        reason = "This order has expired." if expiry<=now else _collision(db,o,batch)
        if reason:
            losses.append(dict(detail,reason=reason))
        else:
            eligible.append(o["order_id"])
    key=_hash([version,body,blockers,losses,eligible])
    if batch is not None:key=_hash([key,batch.initial,batch.expected])
    return dict(details,key=key,losses=losses,blockers=blockers,eligible=eligible)


@_safe
def review(game,market,blob,*,version,batch=None):
    """After ordinary capsule.restore on staging. No changes, no implicit losses."""
    body,details=_unpack(blob)
    with _pair(game,market,version) as db:
        return _review(db,version,body,details,batch)


@_safe
def restore(game,market,blob,*,version,approved_losses=None,batch=None):
    """Restore only the reviewed subset after the parent binds both endpoint digests."""
    body,details=_unpack(blob)
    with _pair(game,market,version,True) as db:
        plan=_review(db,version,body,details,batch)
        _need(not plan["blockers"]," ".join(plan["blockers"]))
        if plan["losses"] or approved_losses is not None:
            _need(approved_losses==plan["key"],"Review the exact lost orders and reserved ISK before continuing.")
        for record in body["orders"]:
            oid=record["row"]["order_id"]
            if oid not in plan["eligible"]:continue
            row=record["row"]
            db.execute("INSERT INTO m.market_orders("+",".join(ORDER)+") VALUES ("+",".join("?" for _ in ORDER)+")",
                       tuple(row[k] for k in ORDER))
            _relocate(db,record,body["pilot_id"],True)
            db.execute("INSERT INTO marketEscrow(key,json) VALUES(?,?)",(str(oid),pm._json(record["escrow"])))
            if "expiry" in record:
                due,created,updated=record["expiry"]
                payload=pm._json(dict(orderID=str(oid),expiryAtMs=due-1000))
                db.execute("""INSERT INTO scheduled_jobs(job_key,job_type,due_unix_ms,state,attempts,
                     lease_until_unix_ms,dead_lettered_unix_ms,created_unix_ms,updated_unix_ms,payload_json)
                     VALUES(?,'market-order.expire',?,'scheduled',0,0,0,?,?,?)""",
                     (f"market-order:{oid}:expire",due,created,updated,payload))
            _summary(db,record)
        expected=[r for r in body["orders"] if r["row"]["order_id"] in plan["eligible"]]
        actual=_capture(db,version,body["pilot_id"])
        _need((not expected and not actual) or (expected and _unpack(actual)[0]["orders"]==expected),
              "Order or custody records did not round-trip exactly.")
        _need(_pilot(db,body["pilot_id"])==body["fingerprint"],"The pilot wallet changed unexpectedly.")
        if batch is not None:
            next_seq=max([batch.expected,*plan["eligible"]])
            _need(_high_water(db)==next_seq,"Unexpected allocation while restoring a group of orders.")
    if batch is not None:batch.expected=next_seq
    return plan

