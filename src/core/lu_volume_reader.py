"""Source of the isolated, read-only SQLite reviewer sent over Docker stdin."""

SOURCE = r'''"""Read only LU economy records. No vendor, player or character inventory reads."""
_SEP = "\x1f"
_COLLECTIONS = {
    # Runtime counter prefix: (stored key suffix, row identity).
    "stationTrades": ("StationTradesV2", "tradeID"), "jobs": ("JobsV2", "jobID"),
    "miningDeposits": ("DepositsV2", "depositID"), "industryJobs": ("IndustryJobsV2", "jobID"),
    "industryDailyTotals": ("IndustryDailyTotalsV1", "totalID"),
    "industryPilots": ("IndustryPilotsV2", "pilotID"),
    "industryBlueprints": ("IndustryBlueprintsV2", "blueprintAssetID"),
    "replacementDemands": ("ReplacementDemandsV2", "demandID"),
    "campaignDemands": ("CampaignDemandsV2", "demandID"), "salvageSites": ("SalvageSitesV2", "siteID"),
    "salvageJobs": ("SalvageJobsV2", "jobID"), "procurementOrders": ("ProcurementOrdersV2", "orderID"),
    "npcRestockLines": ("NpcRestockLinesV1", "lineKey"), "tradeWarCampaigns": ("TradeWarCampaignsV1", "id"),
    "reprocessingRuns": ("ReprocessingRunsV2", ""), "miningDemands": ("MiningDemandsV2", ""),
    "industryT1AccessGrants": ("T1AccessGrantsV2", ""), "refineEarmarks": ("RefineEarmarksV2", ""),
    "miningDemandWatch": ("MiningDemandWatchV2", ""), "eventChunks": ("EventChunkV1", ""),
}
_FINAL = {"removed", "database_in_use", "unsupported_scope", "daemon_too_old", "failed", "receipt_save_failed"}


def _require(test):
    if not test:
        raise ValueError("The saved Living Economy could not be verified.")


def _timestamp(value):
    return type(value) is int and 0 < value <= 9007199254740991


# npcRuntimeState is a generated view. The host SQLite may predate JSONB. Read
# the underlying four ordinary tables and the exact scope.value object instead
# of executing a world's SQL views, invoking Node or loading a native extension.
_SCOPE = """
 SELECT s.legacy_key,d.row_id,v.node_id,v.value_kind
 FROM main.npc_runtime_scopes s
 LEFT JOIN main.npc_runtime_scope_contents c ON c.parent_id=s.row_id
 LEFT JOIN main.npc_state_documents d ON d.legacy_key=c.snapshot_key
 LEFT JOIN main.npc_state_values t ON t.document_id=d.row_id AND t.parent_node_id IS NULL AND t.value_kind='object'
 LEFT JOIN main.npc_state_values v ON v.document_id=d.row_id AND v.parent_node_id=t.node_id AND v.member_key='value'
"""


class _Row:
    def __init__(self, db, doc, node):
        self.db, self.doc, self.node = db, doc, node

    def get(self, name, default=None):
        rows = self.db.execute("""SELECT node_id,value_kind,integer_value,text_value
            FROM main.npc_state_values WHERE document_id=? AND parent_node_id=? AND member_key=? LIMIT 2""",
            (self.doc, self.node, name)).fetchall()
        if not rows:
            return default
        (node, kind, number, text), = rows
        if kind == "object":
            return _Row(self.db, self.doc, node)
        if kind == "integer":
            return number
        if kind == "text":
            return text
        if kind in ("true", "false"):
            return kind == "true"
        raise ValueError("Unexpected economy field.")


def _row(db, suffix):
    rows = db.execute(_SCOPE+" WHERE s.legacy_key=? LIMIT 2", ("livingEconomy"+suffix,)).fetchall()
    if not rows:
        return None
    (_, document, node, kind), = rows
    _require(kind == "object")
    return _Row(db, document, node)


def _safe(row):
    # This is the runtime's "new world" discriminator, not first pilot login.
    _require(_timestamp(row.get("createdAtMs")))
    policy = row.get("localPricingPolicy")
    if policy is None:
        return "prior-economy"
    _require(isinstance(policy, _Row))
    if policy.get("enabled") is False and policy.get("opening") == "existing-world-preserved":
        return "preserved"
    _require(policy.get("enabled") is True and policy.get("opening") == "new-world")
    revision = policy.get("starterSeedRemovalRevision")
    if revision is None:
        _require(policy.get("starterSeedRemoval") is None)
        return "prior-policy"
    item = policy.get("starterSeedRemoval")
    _require(type(revision) is int and revision == 1 and isinstance(item, _Row))
    _require(type(item.get("revision")) is int and item.get("revision") == revision
             and _timestamp(item.get("atMs")) and item.get("status") in _FINAL)
    # A recorded failure prevents a retry too. It is not proof of seed preservation.
    return "recorded-attempt"


def _collection_count(db, suffix, field):
    name = "livingEconomy"+suffix
    sep = ":" if suffix == "EventChunkV1" else _SEP
    prefix = name+sep
    ids = set()
    def add(key, row):
        _require(isinstance(key, str) and key and "/" not in key and _SEP not in key
                 and key not in {"__proto__", "prototype", "constructor"} and len(ids)<250000)
        if field:
            saved = row.get(field)
            _require(type(saved) in (str,int) and str(saved) == key)
        ids.add(key)
    container = _row(db, suffix)
    if container is not None:
        for node, key, kind in db.execute("""SELECT node_id,member_key,value_kind FROM main.npc_state_values
                WHERE document_id=? AND parent_node_id=?""", (container.doc,container.node)):
            _require(kind=="object")
            add(key, _Row(db,container.doc,node))
    hi = name+chr(ord(sep)+1)
    for key, doc, node, kind in db.execute(_SCOPE+" WHERE s.legacy_key>=? AND s.legacy_key<?", (prefix, hi)):
        _require(kind=="object" and key.startswith(prefix))
        add(key[len(prefix):],_Row(db, doc, node))
    return len(ids)


def verify_economy(db):
    legacy = _row(db, "")
    manifest = _row(db, "StorageV2")
    meta = _row(db, "MetaV2")
    if not manifest and not meta:
        _require(legacy is not None)
        return _safe(legacy)
    _require(manifest and meta and manifest.get("status") == "complete")
    version = manifest.get("storageSchemaVersion")
    _require(type(version) is int and version in (2,3,4,5))
    _require(_timestamp(manifest.get("snapshotUpdatedAtMs")))
    revision = meta.get("rowSplitRevision")
    if revision is not None:
        _require(type(revision) is int and revision in (1,2) and revision == manifest.get("rowSplitRevision"))
    if revision == 2:
        for suffix in ("CareerCoverageV2","StockInputWatchV2","ProcurementV2"):
            _require(_row(db,suffix))
    if meta.get("metaHotLayout") is not None:
        _require(meta.get("metaHotLayout")==1)
        for suffix in ("MetaHotV1","MetricsV1","IndustryHistoryV1","FactionMarketsV1","StationTradingV1"):
            _require(_row(db,suffix))
    authoritative = manifest.get("countsAuthoritative",False)
    _require(type(authoritative) is bool)
    for index,(key,(suffix,field)) in enumerate(_COLLECTIONS.items()):
        count = _collection_count(db,suffix,field)
        if authoritative:
            expected = manifest.get(key+"Count")
            if expected is None and index >= 12 and not count:
                continue
            _require(type(expected) is int and expected == count)
    # The newer legacy document may win, and a damaged split can fall back
    # to legacy. Require both possible authorities to be safe when both exist.
    if legacy:
        _safe(legacy)
    return _safe(meta)

"""Local, read-only qualification before launching a previously registered LU world."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat
import tomllib



_MARKET = "externalservices/market-server"
_GAME = "_local/gameStore/gamestore.sqlite"
_OTHER = frozenset({"full_universe", "jita_only", "new_caldari_only", "jita_new_caldari",
    "region_selection", "custom_system_selection", "system_and_region_selection", "preset_plus_custom_systems",
    *("tq_station_seed_liquidity_"+x for x in
      ("iron_man","npc_only","all_station","player_only","market_scope","market_scope_with_npc"))})
_MISSING = ("Cannot verify this Living Universe Game and Market pair. Keep both stores and all their "
            "companion files. Check the selected installation while both services are stopped.")
_HOLD = ("This Living Universe world may still run first-start market cleanup. "
         "V3 stock could be lost. Game start is paused. Keep this world and its Market together.")
_TABLES = ("npc_runtime_scopes","npc_runtime_scope_contents","npc_state_documents","npc_state_values")


def _need(ok):
    if not ok:
        raise ValueError(_MISSING)


def _identity(path, directory=False):
    info = path.lstat()
    _need(info.st_ino and not getattr(info, "st_file_attributes", 0) & 0x400)
    if directory:
        _need(stat.S_ISDIR(info.st_mode))
    else:
        _need(stat.S_ISREG(info.st_mode) and info.st_nlink==1)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _plain(root, rel):
    _need(root.is_absolute() and ".." not in root.parts and rel.parts and not rel.anchor and ".." not in rel.parts)
    path = root / rel
    for part in reversed(path.parents):
        _identity(part, True)
    return path, _identity(path)


def _header(path):
    identity = _identity(path)
    _need(identity[2]>=512)
    with path.open("rb") as source:
        info = os.fstat(source.fileno())
        _need((info.st_dev,info.st_ino)==identity[:2] and source.read(16)==b"SQLite format 3\x00")
    return identity


def check_idle_index(head, database):
    """A read-only SQLite connection can create an empty WAL and an initialized
    index even when no transaction was written. Only accept that precise state.
    Never discard an orphaned index, a missing WAL or evidence of any frames.
    """
    _wal_check(database[18:20] == b"\x02\x02" and len(head) == 100)
    _wal_check(head[:48] == head[48:96])
    native = "<" if sys.byteorder == "little" else ">"
    version, unused, change, ready, order, page, frames, pages, a, b = struct.unpack_from(native+"3IBBH4I", head)
    _wal_check(version == 3007000 and ready == 1 and order in (0, 1))
    _wal_check(_checksum(head[:40], native) == struct.unpack_from(native+"II", head, 40))
    _wal_check(frames == 0 and not any(head[96:100]))
    if page:
        _wal_check(page == int.from_bytes(database[16:18], "big"))
        _wal_check(pages == int.from_bytes(database[28:32], "big"))
    else:
        _wal_check(not any((unused, change, pages, a, b)) and not any(head[32:40]))


def _closed(path):
    before = _header(path)
    files = tuple(_side(path, ext) for ext in ("-wal", "-shm", "-journal"))
    def stamp(p):
        try:
            return _identity(p)
        except FileNotFoundError:
            return None
    wal, shm, journal = markers = tuple(stamp(f) for f in files)
    _need(not (wal and wal[2] or journal and journal[2]))
    if shm and shm[2]:
        _need(wal is not None and shm[2] == 32768)
        with _opened(files[1], shm) as stream, _opened(path, before) as database:
            check_idle_index(stream.read(100), database.read(100))
    _need(before == _identity(path) and markers == tuple(stamp(f) for f in files))
    return before + (markers,)


def _policy_tables(db, required):
    # Only ordinary tables named by the launcher are eligible for integrity
    # checks. Older worlds need not have the lease or event tables.
    optional = ("_persistence_owners",)
    if required != _TABLES:
        optional += ("market_orders", "market_order_events", "price_history")
    tables = []
    for name in (*required, *optional):
        rows = db.execute("SELECT type,sql FROM main.sqlite_schema WHERE name=? LIMIT 2", (name,)).fetchall()
        if not rows and name in optional:
            continue
        _need(len(rows) == 1 and rows[0][0] == "table" and rows[0][1].lstrip().upper().startswith("CREATE TABLE "))
        tables.append(name)
    return tuple(tables)


@contextmanager
def _read(path, required):
    initial,pages = _snapshot(path,required)
    if required == _TABLES:
        # Shared GameStore marker, independent of the launcher / LU release.
        with path.open("rb") as stream:
            stream.seek(68)
            _need(stream.read(4) == b"EVGD")
    if required==_TABLES and sqlite3.sqlite_version_info < (3,45,0):
        with _modern(path,pages) as db:
            yield db
        _need(_stamp(path,pages)==initial)
        return
    suffix="?mode=ro" if pages is not None else "?mode=ro&immutable=1"
    with closing(sqlite3.connect(path.as_uri()+suffix,uri=True,timeout=0)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        if pages is not None:
            db.execute("BEGIN")
            _need(db.execute("PRAGMA journal_mode").fetchone()==("wal",))
            _need(db.execute("PRAGMA page_count").fetchone()==(pages,))
        if sqlite3.sqlite_version_info >= (3,42):
            db.execute("PRAGMA trusted_schema=OFF")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2*1024*1024)
        identity = 0x45564744 if required == _TABLES else 0
        _need(db.execute("PRAGMA application_id").fetchone()==(identity,))
        tables = _policy_tables(db, required)
        for table in tables:
            _need(db.execute("PRAGMA quick_check('" + table + "')").fetchone()==("ok",))
        db.set_progress_handler(lambda:1, 20000000)
        allowed=(*required,"sqlite_master","_persistence_owners")
        db.set_authorizer(lambda op,table,col,schema,via:
            sqlite3.SQLITE_OK if via is None and (op==sqlite3.SQLITE_SELECT or (
                op==sqlite3.SQLITE_READ and schema=="main" and table in allowed))
            else sqlite3.SQLITE_DENY)
        if "_persistence_owners" in tables:
            if db.execute("SELECT active FROM main._persistence_owners WHERE active=1 AND lease_expires_at>? LIMIT 1",
                          (int(time()*1000),)).fetchone():
                raise _ActiveOwner("Game" if required == _TABLES else "Market")
        yield db
    _need(_stamp(path,pages)==initial)


def _unique(items):
    result = {}
    for key,value in items:
        _need(key not in result)
        result[key] = value
    return result


def _known_other(book):
    with _read(book, ("manifest","seed_stock","seed_buy_orders")) as db:
        rows=db.execute("""SELECT key,value FROM main.manifest WHERE key COLLATE BINARY IN
            ('seeder','selection_mode','manifest_json','npc_overlay_order_filter') LIMIT 5""")
        meta=_unique(rows)
        _need(isinstance(meta.get("manifest_json"),str))
        doc=json.loads(meta["manifest_json"],object_pairs_hook=_unique)
        _need(isinstance(doc,dict) and type(doc.get("schema_version")) is int and doc["schema_version"]==1)
        mode=doc.get("selection_mode")
        return (mode in _OTHER and meta.get("selection_mode",mode)==mode
                and "npc_overlay_order_filter" not in meta
                and meta.get("seeder","") in ("","market-seed","market-seederv2"))


@dataclass(frozen=True)
class Checked:
    roots: tuple
    game: tuple
    book: tuple
    other_seed: bool
    economy: str


def _verify(root, game_rel, market_rel, config, previous, market_owned, shared):
    book, book_stamp = _plain(root,market_rel)
    roots = (_identity(root,True)[:2],market_rel,config)
    _need(_header(book)[:2]==book_stamp[:2])
    if previous:
        _need(roots==previous.roots and book_stamp[:2]==previous.book[:2])
    if market_owned:
        # Never open an active book, even with immutable=1. Before a cold
        # start, the same worker checked this file while stopped.
        other = bool(previous and previous.other_seed)
    else:
        other = _known_other(book)
        _need(_identity(book)==book_stamp)
    if not shared and other:
        return Checked(roots,(),book_stamp,True,"prior-layout")
    game, initial = _plain(root,game_rel)
    _need(initial[:2]!=book_stamp[:2])
    if previous:
        _need(initial==previous.game)
    with _read(game,_TABLES) as db:
        if other:
            outcome="other-seed"
        else:
            try:
                outcome=verify_economy(db)
            except (TypeError, ValueError, sqlite3.Error) as exc:
                raise ValueError(_HOLD) from exc
    _need(initial==_plain(root,game_rel)[1] and _plain(root,market_rel)[1][:2]==book_stamp[:2])
    return Checked(roots,initial,book_stamp,other,outcome)



def inspect_stopped_volume(root):
    return _verify(root,Path("gameStore/gamestore.sqlite"),Path("market/market.sqlite"),None,None,False,True).economy

def container_read(root, active, prior):
    # A mount at this exact path must be read only, with no child mount
    # redirecting all or part of the selected world.
    where = str(root)
    with open("/proc/self/mountinfo", encoding="ascii",errors="replace") as stream:
        mounts = [line.split()[4:6] for line in stream if len(line.split()) >= 6]
    below = [(name,flags) for name,flags in mounts if name==where or name.startswith(where+"/")]
    _need(len(below)==1 and below[0][0]==where and "ro" in below[0][1].split(","))
    _need(os.statvfs(root).f_flag & os.ST_RDONLY)
    _mount_user()
    return bound(root, active, prior)


def bound(root, active, prior):
    game,gid=_plain(root,Path("gameStore/gamestore.sqlite"))
    market,mid=_plain(root,Path("market/market.sqlite"))
    family=_family(game)
    _need(family[1][0]==gid)
    def key(files):
        return sha256(repr((_identity(root,True)[:2],files,mid[:2])).encode()).hexdigest()
    signature=key(family)
    # A verified init can touch index timestamps or rebuild an oversized
    # index to fit the committed frames. Both reads validate the WAL and
    # complete page map. Keep the same inode, mode, owner and durable bytes.
    handoff=signature
    if family[3]:
        ident,digest=family[3]
        info=_side(game,"-shm").lstat()
        marker=(ident[:3],digest,info.st_mode,info.st_uid,info.st_gid)
        handoff=key((*family[:3],marker,family[4]))
        if family[2] and family[2][0][2]>32:
            with _opened(_side(game,"-shm"),ident) as index:
                frames=struct.unpack_from("=I",index.read(20),16)[0]
            # First region has 4062 usable slots, each subsequent one 4096.
            required=((frames+34+4095)//4096)*32768
            compact=key((*family[:3],(ident[:2],frames,*marker[2:]),family[4]))
            if frames and ident[2]>required:
                handoff+="."+compact
            elif (frames and ident[2]==required and active and prior and len(prior)==4
                  and prior[3].partition(".")[2]==compact):
                handoff=prior[3]
    if prior:
        _need(prior[0]==signature or (active and len(prior)==4 and prior[3]==handoff))
    market_digest='live'
    if active:
        # Never connect to live Market SQLite. Allow a cold alternate-seed
        # result only across this one checked Market handoff.
        _need(_header(market)[:2]==mid[:2] and gid[:2]!=mid[:2])
        with _read(game,_TABLES) as db:
            result = "other-seed" if prior and prior[1]=="other-seed" else verify_economy(db)
    else:
        market_family=_family(market)
        _need(market_family[1][0]==mid)
        market_digest=sha256(repr(market_family).encode()).hexdigest()
        if prior:
            _need(prior[2]==market_digest)
        result=inspect_stopped_volume(root)
        _need(_family(market)==market_family)
    _need(_plain(root,Path("gameStore/gamestore.sqlite"))[1]==gid
          and _plain(root,Path("market/market.sqlite"))[1][:2]==mid[:2])
    _need(_family(game)==family)
    return signature,result,market_digest,handoff

"""SQLite WAL storage checks for a quiescent, independently pinned file family."""
import struct
import sys


def _wal_check(condition):
    if not condition:
        raise ValueError("Unverified Game WAL")


def _checksum(data, order, state=(0, 0)):
    first, second = state
    for a, b in struct.iter_unpack(order + "II", data):
        first = (first + second + a) & 0xFFFFFFFF
        second = (second + first + b) & 0xFFFFFFFF
    return first, second


def wal_committed(stream, size, page_size, poll, *, index_header=None):
    """Check current frames, tolerating recycled capacity after a genuine commit."""
    poll()
    _wal_check(512 <= page_size <= 65536 and not page_size & (page_size - 1))
    frame_size = 24 + page_size
    _wal_check(32 + frame_size <= size <= 0x7FFFFFFFFFFFFFFF)
    stream.seek(0)
    header = stream.read(32)
    _wal_check(len(header) == 32)
    magic, version, page, sequence, generation, salt2, a, b = struct.unpack(">8I", header)
    _wal_check(magic in (0x377F0682, 0x377F0683) and version == 3007000 and page == page_size)
    order = ">" if magic & 1 else "<"
    state = _checksum(header[:24], order)
    _wal_check(state == (a, b))
    salts = header[16:24]
    frames = pages = 0
    left = size - 32
    recycled = zero_tail = False
    last_age = 0
    last_salts = None
    while left:
        poll()
        data = stream.read(min(frame_size, left))
        _wal_check(len(data) == min(frame_size, left))
        left -= len(data)
        if len(data) < 24:
            _wal_check(recycled or not any(data))
            break
        if data[8:16] != salts:
            # Sequence can restart across sessions while recycled capacity
            # still holds older generations. Accept only a committed prefix
            # and ordered, strictly older epochs (salt-1 wraps at 32 bits).
            _wal_check(frames and pages)
            recycled = True
            if not any(data):
                zero_tail = True
                continue
            number, count, older = struct.unpack_from(">III", data)
            age = (generation - older) & 0xFFFFFFFF
            _wal_check(sequence and not zero_tail and 0 < age < 0x80000000)
            _wal_check(0 < number < 0xFFFFFFFF and count != 0xFFFFFFFF)
            _wal_check(age > last_age or (age == last_age and data[8:16] == last_salts))
            last_age, last_salts = age, data[8:16]
            continue
        _wal_check(not recycled and len(data) == frame_size)
        number, pages = struct.unpack_from(">II", data)
        _wal_check(0 < number < 0xFFFFFFFF and pages < 0xFFFFFFFF)
        state = _checksum(memoryview(data)[24:], order, _checksum(data[:8], order, state))
        _wal_check(state == struct.unpack_from(">II", data, 16))
        frames += 1
    _wal_check(frames and pages and not stream.read(1))
    committed = frames, pages, salts, state
    # Crossing the sequence boundary needs the *original* matching pair
    # of wal-index heads. A rebuilt index alone cannot establish this.
    if last_age > sequence:
        _wal_check(index_header is not None)
    if index_header is not None:
        check_index(index_header, page_size, committed)
        _wal_check(index_header[13] == (magic & 1))
    return committed


def check_index(header, page_size, committed):
    """Verify both native-order WAL index heads against the checked log."""
    _wal_check(len(header) >= 100 and header[:48] == header[48:96])
    native = "<" if sys.byteorder == "little" else ">"
    version, _, _, ready, order, page, frames, pages, a, b = struct.unpack_from(native+"3IBBH4I",header)
    _wal_check(version == 3007000 and ready == 1 and order in (0, 1))
    _wal_check((65536 if page == 1 else page) == page_size)
    _wal_check(_checksum(header[:40], native) == struct.unpack_from(native+"II",header,40))
    _wal_check((frames,pages,header[32:40],(a,b)) == committed)
    _wal_check(struct.unpack_from(native+"I",header,96)[0] <= frames)

"""Additional stdin probe for a stopped Game on a private read-only LU volume."""
from time import monotonic, time

class _ActiveOwner(Exception): pass
from contextlib import contextmanager


def _side(path,suffix):
    return path.with_name(path.name+suffix)


def _unlocked(fd):
    # F_GETLK only asks about conflicting locks. No attempt to claim or
    # release a lock, and no open for write. Limit this ABI to Linux x64.
    import fcntl
    _need(sys.platform=='linux' and os.uname().machine=='x86_64')
    shape='@hhqqi4x'
    data=struct.pack(shape,fcntl.F_WRLCK,os.SEEK_SET,0,0,0)
    answer=fcntl.fcntl(fd,fcntl.F_GETLK,data)
    _need(struct.unpack(shape,answer)[0]==fcntl.F_UNLCK)


@contextmanager
def _opened(path,identity):
    with path.open('rb') as stream:
        fd=stream.fileno()
        info=os.fstat(fd)
        _need((info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns)==identity[:4])
        _unlocked(fd)
        yield stream
        _unlocked(fd)
        _need(os.fstat(fd).st_ctime_ns==info.st_ctime_ns)
        _need(_identity(path)==identity)


class _GameLogTooLarge(ValueError):
    pass

_GAME_LOG_MAX=2<<30

def _family(game):
    members=[]
    for suffix in ('','-wal','-shm','-journal'):
        path=_side(game,suffix)
        try:
            member=_identity(path)
        except FileNotFoundError:
            _need(suffix!='')
            members.append(None)
            continue
        # Check each stopped store independently in fixed-size chunks and
        # verify the whole family a second time after the read transaction.
        if suffix=='-wal' and member[2]>_GAME_LOG_MAX:
            raise _GameLogTooLarge
        _need(member[2] <= {'':8<<30,'-wal':_GAME_LOG_MAX,'-shm':16<<20,'-journal':0}[suffix])
        h=sha256()
        with _opened(path,member) as stream:
            left=member[2]
            while left:
                data=stream.read(min(left,1<<20))
                _need(data)
                h.update(data)
                left-=len(data)
            _need(not stream.read(1))
        members.append((member,h.digest()))
    return (_identity(game.parent,True)[:2],*members)


def _map_check(wal,index,page,count,tick):
    # SQLite's first 32 KiB wal-index region reserves 136 bytes for
    # headers, checkpoint data and locks. Later regions have 4096 slots.
    # Check every committed frame's page map and linear-probe chain.
    wal.seek(32)
    index.seek(0)
    pending=count
    offset=136
    while pending:
        block=index.read(32768)
        _need(len(block)==32768)
        take=min(pending,4096-offset//4)
        slots=bytearray(16384)
        # Exact SQLite linear probing. Each block starts with 8192 vacant
        # slots. Skip occupied runs in one bit operation, even for a hot page.
        free=(1<<8192)-1
        for i in range(take):
            if not (i & 255):
                tick()
            number,=struct.unpack('>I',wal.read(4))
            wal.seek(page+20,1)
            _need(struct.unpack_from('=I',block,offset+4*i)[0]==number)
            start=(number*383)&8191
            candidates=(free & (-1<<start)) or free
            bit=candidates & -candidates
            free ^= bit
            slot=bit.bit_length()-1
            struct.pack_into('=H',slots,slot*2,i+1)
        _need(block[16384:]==slots)
        offset=0
        pending-=take


def _pages(game, identity):
    wal=_side(game,'-wal')
    try:
        log=_identity(wal)
    except FileNotFoundError:
        log=None
    if not log or not log[2]:
        _closed(game)
        return None
    shm=_side(game,'-shm')
    ident=_identity(shm)
    _need(ident[2]>=32768 and ident[2]%32768==0)
    with _opened(game,_header(game)) as db:
        top=db.read(100)
        _need(top[18:20]==b'\x02\x02' and top[68:72]==identity)
        page=int.from_bytes(top[16:18],'big')
        if page==1: page=65536
        _need(page and os.fstat(db.fileno()).st_size%page==0)
    # Fixed work plus one second per complete 16 MiB. Never reset on a
    # read, index block, lock or retry. Bounded by 2 GiB and 137 s for the log.
    _need(0 < log[2] <= _GAME_LOG_MAX)
    deadline=monotonic()+9+(log[2]>>24)
    def tick():
        if monotonic() >= deadline:
            raise TimeoutError("SQLite log verification timed out")
    with _opened(wal,log) as stream, _opened(shm,ident) as index:
        head=index.read(100)
        result=wal_committed(stream,log[2],page,tick,index_header=head)
        _map_check(stream,index,page,result[0],tick)
        tick()
    return result[1]


def _stamp(path,pages):
    # For fully checkpointed stores include the idle companion files in
    # BOTH stamps, including when Node reads for an older Python SQLite.
    return _header(path) if pages is not None else _closed(path)


def _snapshot(path,required):
    # Verify both committed logs against the index on this read-only volume.
    # An active Market never reaches this function.
    pages = _pages(path, b'EVGD' if required == _TABLES else bytes(4))
    return _stamp(path,pages), pages


def _mount_user():
    _need(os.getuid()==os.geteuid()==os.getgid()==os.getegid()==1000)

_SCRIPT=r"""'use strict';
// node:sqlite is used only when the image's Python SQLite predates ordered
// aggregate arguments / JSONB. No SQL or paths arrive from the selected world.
const ensure=ok=>{if (!ok) throw new Error('Rejected');};
function minimum(actual,expected){
  const values=actual.split('.').map(Number);
  ensure(values.length===3 && values.every(Number.isSafeInteger));
  for (let i=0;i<3;i++) if (values[i]!==expected[i]) return values[i]>expected[i];
  return true;
}
ensure(minimum(process.versions.node,[26,13,1]) && minimum(process.versions.sqlite,[3,45,0]));
const {DatabaseSync,StatementSync,constants:k}=require('node:sqlite');
const readline=require('node:readline');
const fs=require('node:fs');
for (const name of ['setAuthorizer','enableDefensive','prepare','exec','close','location'])
  ensure(typeof DatabaseSync.prototype[name]==='function');
for (const name of ['iterate','setReturnArrays','setReadBigInts','close'])
  ensure(typeof StatementSync.prototype[name]==='function');
ensure(k.SQLITE_OK===0 && k.SQLITE_DENY===1 && k.SQLITE_SELECT===21 && k.SQLITE_READ===20);
const target=process.argv[1];
const pages=Number(process.argv[2]);
ensure(Number.isSafeInteger(pages) && pages>=0 && process.argv.length===3);
let budget=12*1024*1024;
function send(row){
  const line=JSON.stringify(row)+'\n';
  const size=Buffer.byteLength(line);
  budget-=size;
  ensure(size<=65536 && budget>=0 && fs.writeSync(1,line)===size);
}
function decode(x){
  if (typeof x==='bigint'){
    const n=Number(x);
    ensure(Number.isSafeInteger(n));
    return n;
  }
  ensure(x===null || (typeof x==='string' && !x.includes('\ufffd') && x.length<16384));
  return x;
}
async function inspect(){
  const name=pages ? target : require('node:url').pathToFileURL(target).href+'?mode=ro&immutable=1';
  const db=new DatabaseSync(name,{readOnly:true,allowExtension:false,enableDoubleQuotedStringLiterals:false,timeout:0});
  try {
    ensure(db.location()===target);
    db.enableDefensive(true);
    db.exec('PRAGMA trusted_schema=OFF; PRAGMA query_only=ON; PRAGMA temp_store=MEMORY; PRAGMA cache_size=-2048; BEGIN');
    function scalar(query){
      const stmt=db.prepare(query);
      try {
        stmt.setReturnArrays(true);
        return stmt.get()[0];
      } finally { stmt.close(); }
    }
    ensure(scalar('PRAGMA trusted_schema')===0 && scalar('PRAGMA query_only')===1);
    ensure(scalar('PRAGMA application_id')===0x45564744);
    if (pages) ensure(scalar('PRAGMA journal_mode')==='wal' && scalar('PRAGMA page_count')===pages);
    let hasOwner = false;
    const definitions = db.prepare("SELECT type,sql FROM main.sqlite_schema WHERE name=? LIMIT 2");
    try {
      for (const table of [...tables,'_persistence_owners']){
        const rows=definitions.all(table);
        if (!rows.length && table==='_persistence_owners') continue;
        if (table==='_persistence_owners') hasOwner=true;
        ensure(rows.length===1 && rows[0].type==='table' && /^CREATE TABLE /i.test(rows[0].sql.trimStart()));
        ensure(scalar("PRAGMA quick_check('"+table+"')")==='ok');
      }
    } finally {definitions.close();}
    db.setAuthorizer((op,name,column,schema,via)=>{
      if (via!==null) return k.SQLITE_DENY;
      if (op===k.SQLITE_SELECT) return k.SQLITE_OK;
      if (op===k.SQLITE_READ && schema==='main' && (name==='sqlite_master' || name==='_persistence_owners' || tables.includes(name))) return k.SQLITE_OK;
      return k.SQLITE_DENY;
    });
    if (hasOwner &&
        db.prepare('SELECT active FROM main._persistence_owners WHERE active=1 AND lease_expires_at>? LIMIT 1').get(Date.now())) {
      send('busy');
      return;
    }
    const stmts=queries.map(sql=>{
      const stmt=db.prepare(sql);
      stmt.setReadBigInts(true);
      stmt.setReturnArrays(true);
      return stmt;
    });
    send("ready");
    const input=readline.createInterface({input:process.stdin,crlfDelay:Infinity});
    for await(const line of input){
      ensure(line.length<65536);
      const [id,args]=JSON.parse(line);
      ensure(Number.isInteger(id) && id>=0 && id<stmts.length && Array.isArray(args));
      ensure(args.every(x=>typeof x==='string'||Number.isSafeInteger(x)));
      for(const row of stmts[id].iterate(...args)) send(row.map(decode));
      send(null);
    }
    for (const stmt of stmts)stmt.close();
    db.setAuthorizer(null);
  } finally { db.close(); }
  send("done");
}
inspect().catch(()=>process.exit(2));
"""
"""Small pipe adapter to the exact same typed Python economy reader."""
import subprocess

_NODE='/usr/local/bin/node'
_STATEMENTS=(
    _SCOPE+" WHERE s.legacy_key=? LIMIT 2",
    _SCOPE+" WHERE s.legacy_key>=? AND s.legacy_key<?",
    "SELECT node_id,value_kind,integer_value,text_value FROM main.npc_state_values WHERE document_id=? AND parent_node_id=? AND member_key=? LIMIT 2",
    "SELECT node_id,member_key,value_kind FROM main.npc_state_values WHERE document_id=? AND parent_node_id=?",
)
_SIZES=(4,4,4,3)
_CANON=tuple(" ".join(s.split()) for s in _STATEMENTS)


class _Result(list):
    def fetchall(self):
        return self


class _Pipe:
    def __init__(self,process):
        self.proc=process
        self.left=12*1024**2
        self.requests=0

    def recv(self):
        chunk=self.proc.stdout.readline(65537)
        self.left-=len(chunk)
        _need(chunk.endswith(b"\n") and len(chunk)<=65536 and self.left>=0)
        return json.loads(chunk)

    def execute(self,statement,parameters):
        i=_CANON.index(" ".join(statement.split()))
        self.requests+=1
        _need(self.requests<=32768 and all(type(v) in (str,int) for v in parameters))
        request=json.dumps((i,parameters),separators=(',',':')).encode()+b"\n"
        _need(len(request)<=65536)
        self.proc.stdin.write(request)
        self.proc.stdin.flush()
        result=_Result()
        while True:
            row=self.recv()
            if row is None:return result
            _need(type(row) is list and len(row)==_SIZES[i] and len(result)<100000)
            _need(all(v is None or type(v) in (str,int) for v in row))
            result.append(tuple(row))


@contextmanager
def _modern(path,pages):
    code="'use strict';const tables="+json.dumps(_TABLES)+",queries="+json.dumps(_STATEMENTS)+";\n"+_SCRIPT
    args=[_NODE,"--no-addons","--disable-warning=ExperimentalWarning","--max-old-space-size=32",
          "--max-semi-space-size=2","--v8-pool-size=1","-e",code,str(path),str(pages or 0)]
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          cwd=str(path.anchor),env={"UV_THREADPOOL_SIZE":"1","HOME":"/nonexistent"}) as proc:
        try:
            channel=_Pipe(proc)
            state=channel.recv()
            if state=="busy":raise _ActiveOwner
            _need(state=="ready")
            yield channel
            proc.stdin.close()
            _need(channel.recv()=="done" and proc.wait(timeout=2)==0 and proc.stdout.read(1)==b"")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=2)

import signal
signal.alarm(156)
try:
    verdict=container_read(Path("/var/lib/evejs"),ACTIVE,PRIOR)
except _ActiveOwner as error:
    print("MARKETBUSY" if error.args==("Market",) else "BUSY",NONCE)
    raise SystemExit(2)
except _GameLogTooLarge:
    print("LIMIT",NONCE)
    raise SystemExit(2)
except TimeoutError:
    print("TIMEOUT",NONCE)
    raise SystemExit(2)
except Exception:
    print("HELD",NONCE)
    raise SystemExit(2)
print("VERIFIED",NONCE,*verdict)
'''
