"""Stock market projection shared by Native and the isolated container helper."""
from contextlib import closing
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import tempfile

GAME = {
    "261126.2": (35, "01230834449e5e2c1fa72917348bfdbe15dc405fd1015d152cd41ab45c3ca5de"),
    "261130.2": (36, "40ff605e4e7ec3fdae5b7cb1fe19380563ac1195e9266a69bbef815fc9e32cc8"),
}
DDL = "89c70e1ed415708b97ddd93126e0781b8fc271c5d74f742911d0837656233757"
COUNT = ("sell_rows", "buy_rows", "history_rows", "excluded_orders", "excluded_events", "excluded_receipts")
RUNTIME = {"_persistence_owners", "_persistence_outbox", "_persistence_rejected_rows", "_migrations"}
RECEIPT = """CREATE TABLE market_fill_receipts (
                idempotency_key TEXT PRIMARY KEY,
                order_id INTEGER NOT NULL,
                fill_quantity INTEGER NOT NULL,
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL
              )"""


class UnsafeMarket(ValueError):
    pass


def require(ok, message="Cannot verify the stopped stock Market and Game pair."):
    if not ok:
        raise UnsafeMarket(message)


def ordinary(path, directory=False):
    st = path.lstat()
    require(not getattr(st, "st_file_attributes", 0) & 0x400)
    require(stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
    return st


def safe_parent(path):
    require(path.is_absolute() and ".." not in path.parts)
    for ancestor in reversed(path.parents):
        ordinary(ancestor, True)
    require(path.parent.resolve() == path.parent)


def stamp(file):
    safe_parent(file)
    require(not any(os.path.lexists(str(file) + s) for s in ("-wal", "-shm", "-journal")),
            "Close Game and Market cleanly. SQLite companions remain. Do not remove them manually.")
    st = ordinary(file)
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def digest(path):
    before = stamp(path)
    h = hashlib.sha256()
    with path.open("rb") as stream:
        require(os.path.samestat(os.fstat(stream.fileno()), ordinary(path)))
        while chunk := stream.read(1024**2):
            h.update(chunk)
    require(before == stamp(path))
    return h.hexdigest()


def read(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    return closing(db)


def valid(db):
    require(db.execute("PRAGMA integrity_check(1)").fetchone() == ("ok",)
            and db.execute("PRAGMA foreign_key_check").fetchone() is None, "A database failed integrity checks.")


def docker_game(game, version, fresh):
    # Debian 3.40.1 cannot parse stock json_group_array(... ORDER BY ...).
    # Use the shipped modern SQLite on a read-only mount. Emit only the numeric cursor.
    import subprocess
    script = r"""
const Sqlite=require('/app/server/node_modules/better-sqlite3'),crypto=require('node:crypto')
const [file,n,pin,fresh]=process.argv.slice(1)
function requireOk(ok){if(!ok)throw Error('refused')}
const db=new Sqlite(file,{readonly:true,fileMustExist:true,timeout:0})
db.pragma('trusted_schema=OFF')
db.pragma('temp_store=MEMORY')
const one=sql=>db.prepare(sql).pluck().get()
requireOk(one('PRAGMA application_id')===0x45564744 && one('PRAGMA user_version')===Number(n))
const runtime=new Set(),rows=[]
for(const row of db.prepare("SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' ORDER BY 1,2").raw().iterate()){
 if(row[0]==='table' && ['_migrations','_persistence_owners','_persistence_outbox','_persistence_rejected_rows'].includes(row[1])){
   requireOk(row[3].startsWith('CREATE TABLE ') && !row[3].toUpperCase().includes('REFERENCES'))
   runtime.add(row[1])
 }else rows.push(row)
}
requireOk(runtime.has('_migrations') && crypto.createHash('sha256').update(JSON.stringify(rows)).digest('hex')===pin)
requireOk(one('PRAGMA integrity_check(1)')==='ok' && one('PRAGMA foreign_key_check')===undefined)
for(const [table,condition] of [['_persistence_owners','active IS NOT 0 OR lease_expires_at IS NOT 0 OR released_at IS NULL'],
    ['_persistence_outbox',"state IS NOT 'applied'"],['_persistence_rejected_rows','1']]){
 if(runtime.has(table))requireOk(!one('SELECT 1 FROM '+table+' WHERE '+condition+' LIMIT 1'))
}
let empty=['market_escrows','market_fill_operations','market_fill_item_legs','market_terminal_holds']
if(fresh==='yes')empty.push('login_accounts','character_records','inventory_items','character_wallets',
    'character_market_transactions','corporation_wallet_owners','market_event_cursors')
for(const name of empty)requireOk(!one('SELECT 1 FROM '+name+' LIMIT 1'))
requireOk(!one('SELECT 1 FROM inventory_items WHERE location_id>9200000000 AND location_id<9300000000 LIMIT 1'))
const cursor=one('SELECT last_processed_event_id FROM market_event_progress')
requireOk(Number.isSafeInteger(cursor) && cursor>=0 && (fresh!=='yes'||cursor===0))
db.close()
process.stdout.write(String(cursor))
"""
    schema,pin=GAME[version]
    reply=subprocess.run(["/usr/local/bin/node","-e",script,str(game),str(schema),pin,"yes" if fresh else "no"],
                         timeout=1200,env={"PATH":"/usr/local/bin:/usr/bin:/bin"},stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL,check=False)
    require(reply.returncode==0 and reply.stdout.isdigit())
    return int(reply.stdout)


def game_status(game, version, fresh):
    if __name__=="__main__":
        return docker_game(game,version,fresh)
    schema, pin = GAME[version]
    with read(game) as db:
        require(db.execute("PRAGMA application_id").fetchone() == (0x45564744,)
                and db.execute("PRAGMA user_version").fetchone() == (schema,))
        rows = []
        runtime = set()
        for row in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema "
                              "WHERE name NOT GLOB 'sqlite_*' ORDER BY 1,2"):
            if row[0] == "table" and row[1] in RUNTIME:
                require(row[3].startswith("CREATE TABLE ") and "REFERENCES" not in row[3].upper())
                runtime.add(row[1])
            else:
                rows.append(row)
        raw = json.dumps(rows, separators=(",", ":"), ensure_ascii=False).encode()
        require(hashlib.sha256(raw).hexdigest() == pin and "_migrations" in runtime,
                "This game layout differs from the supported stock schema.")
        valid(db)
        for table, clause in (("_persistence_owners", "active IS NOT 0 OR lease_expires_at IS NOT 0 OR released_at IS NULL"),
                              ("_persistence_outbox", "state IS NOT 'applied'"), ("_persistence_rejected_rows", "1")):
            if table in runtime:
                require(not db.execute(f"SELECT 1 FROM {table} WHERE {clause} LIMIT 1").fetchone(),
                        "The game has an active writer or unfinished work.")
        for table in ("market_escrows", "market_fill_operations", "market_fill_item_legs", "market_terminal_holds"):
            require(not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone(),
                    "Unsettled escrow, fills or held claims block a Market copy.")
        require(not db.execute("SELECT 1 FROM inventory_items WHERE location_id>9200000000 AND location_id<9300000000 LIMIT 1").fetchone(),
                "Held inventory blocks a Market copy.")
        cursor = db.execute("SELECT last_processed_event_id FROM market_event_progress").fetchone()[0]
        if fresh:
            for table in ("login_accounts", "character_records", "inventory_items", "character_wallets",
                          "character_market_transactions", "corporation_wallet_owners", "market_event_cursors"):
                require(not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone(),
                        "Restore only into a newly prepared, unplayed world with no accounts or assets.")
            require(cursor == 0)
        return cursor


def schema(db):
    return [(kind, name, tbl, sql.replace("\r\n","\n") if sql else sql)
            for kind, name, tbl, sql in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema "
                                                  "WHERE name NOT GLOB 'sqlite_*' ORDER BY 1,2")]


def clean_manifest(db):
    records = db.execute("SELECT key,value FROM manifest LIMIT 2").fetchall()
    require(len(records)==1 and records[0][0]=="manifest_json" and len(records[0][1]) < 4*1024**2,
            "The Market has additional or unknown metadata.")
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj)==len(pairs))
        return obj
    data = json.loads(records[0][1], object_pairs_hook=unique)
    text = ("generated_at","static_data_dir","database_path","selection_mode","selection_label")
    counts = ("schema_version","region_count","solar_system_count","station_count","market_type_count",
              "seed_row_count","default_quantity_per_station_type","history_days_seeded")
    numeric = ("seed_markup_percent","station_jitter_percent","region_jitter_percent")
    fields = (*text,*counts,*numeric,"seed_buy_orders_enabled","selected_solar_system_ids","selected_solar_system_names")
    require(isinstance(data,dict) and set(data)==set(fields) and data["schema_version"]==1
            and all(type(data[k]) is str for k in text)
            and all(type(data[k]) is int and data[k]>=0 for k in counts)
            and all(type(data[k]) in (float,int) for k in numeric)
            and type(data["seed_buy_orders_enabled"]) is bool
            and type(data["selected_solar_system_ids"]) is list
            and type(data["selected_solar_system_names"]) is list
            and all(type(v) is int and v>0 for v in data["selected_solar_system_ids"])
            and all(type(v) is str for v in data["selected_solar_system_names"]),
            "The selected Market is not a recognized stock seed.")
    data.update(static_data_dir="", database_path="market.sqlite")
    return json.dumps(data, separators=(",", ":"), allow_nan=False)


def inspect_market(db, ddl, cursor):
    require(hashlib.sha256(ddl.encode()).hexdigest()==DDL)
    actual = schema(db)
    with closing(sqlite3.connect(":memory:")) as reference:
        reference.executescript(ddl)
        if any(row[1]=="market_fill_receipts" for row in actual):
            reference.execute(RECEIPT)
        stock = schema(reference)
        # Official market-seed::runtime_index_statements emits eleven single-line
        # definitions. First daemon startup adds the other two station indexes.
        station = {"idx_seed_stock_station_type_price", "idx_seed_buy_orders_station_type_price"}
        rebuilt = [(kind, name, table, sql.replace("\n  ", " ") if kind=="index" and name not in station and sql else sql)
                   for kind,name,table,sql in stock]
        seeded = [row for row in rebuilt if row[1] not in station]
        require(actual in (stock, rebuilt, seeded), "Unknown Market tables or indexes. Only stock markets can be isolated.")
    valid(db)
    counts = {}
    tables = ["seed_stock","seed_buy_orders","price_history","market_orders","market_order_events"]
    if any(row[1]=="market_fill_receipts" for row in actual):
        tables.append("market_fill_receipts")
    for key,table in zip(COUNT,tables):
        counts[key] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    counts.setdefault("excluded_receipts",0)
    require(counts["sell_rows"]+counts["buy_rows"]>0, "This Market is empty.")
    require(not db.execute("""SELECT 1 FROM market_orders WHERE source<>'player' OR owner_id<=0 OR escrow<>0
        OR state NOT IN ('cancelled','filled','expired') OR (state='filled' AND vol_remaining<>0) LIMIT 1""").fetchone(),
        "Open orders, escrow or ambiguous ownership block this copy.")
    require(not db.execute("""SELECT 1 FROM market_order_events e LEFT JOIN market_orders o ON o.order_id=e.order_id
        WHERE o.order_id IS NULL OR e.source<>o.source OR e.owner_id<>o.owner_id OR e.is_corp<>o.is_corp
        OR e.type_id<>o.type_id OR e.station_id<>o.station_id OR e.bid<>o.bid LIMIT 1""").fetchone(),
        "An order event has ambiguous ownership.")
    high = db.execute("""SELECT max(coalesce((SELECT max(event_id) FROM market_order_events),0),
                        coalesce((SELECT seq FROM sqlite_sequence WHERE name='market_order_events'),0))""").fetchone()[0]
    require(cursor==high, "The Game and Market event positions differ. Finish pending trades before copying.")
    if counts["excluded_receipts"]:
        require(not db.execute("""SELECT 1 FROM market_fill_receipts r LEFT JOIN market_orders o ON r.order_id=o.order_id
            WHERE r.fill_quantity<=0 OR o.order_id IS NULL LIMIT 1""").fetchone(),
            "A fill receipt cannot be linked to a settled player order.")
    for name in ("seed_stock","seed_buy_orders"):
        require(not db.execute(f"""SELECT 1 FROM {name} s LEFT JOIN stations st ON s.station_id=st.station_id
            LEFT JOIN market_types t ON t.type_id=s.type_id WHERE st.station_id IS NULL OR t.type_id IS NULL
            OR s.region_id<>st.region_id OR s.solar_system_id<>st.solar_system_id OR s.constellation_id<>st.constellation_id
            OR typeof(s.quantity)<>'integer' OR typeof(s.initial_quantity)<>'integer' OR s.quantity<0 OR s.initial_quantity<0
            OR typeof(s.price_version)<>'integer' OR s.price_version<1
            OR typeof(s.price)<>'real' OR s.price<=0 OR s.price>1e30 LIMIT 1""").fetchone(),
            "Market seed rows contain invalid quantities, prices or station references.")
    require(not db.execute("""SELECT 1 FROM price_history p LEFT JOIN market_types t ON p.type_id=t.type_id
        WHERE t.type_id IS NULL OR typeof(p.day)<>'text' OR length(p.day)<>10 OR date(p.day,'+0 days') IS NOT p.day
        OR typeof(p.low_price)<>'real' OR typeof(p.high_price)<>'real' OR typeof(p.avg_price)<>'real'
        OR p.low_price<=0 OR p.high_price>1e30 OR p.avg_price NOT BETWEEN p.low_price AND p.high_price
        OR typeof(p.volume)<>'integer' OR p.volume<0 OR typeof(p.order_count)<>'integer' OR p.order_count<0 LIMIT 1""").fetchone(),
        "Market history contains invalid prices, dates, types or quantities.")
    return counts,clean_manifest(db)


def _summaries(db):
    for scope, table in (("region_id","region_summaries"),("solar_system_id","system_seed_summaries")):
        db.execute(f"""INSERT INTO {table}
            WITH orders AS (
                SELECT {scope} place,type_id,station_id,price,quantity,0 side,updated_at FROM seed_stock WHERE quantity>0
                UNION ALL
                SELECT {scope},type_id,station_id,price,quantity,1,updated_at FROM seed_buy_orders WHERE quantity>0
            ), ranked AS (
                SELECT *,row_number() OVER (PARTITION BY place,type_id,side
                      ORDER BY CASE side WHEN 1 THEN -price ELSE price END,station_id) rank FROM orders
            )
            SELECT place,type_id,
              max(CASE WHEN side=0 AND rank=1 THEN price END),sum(CASE WHEN side=0 THEN quantity ELSE 0 END),
              max(CASE WHEN side=0 AND rank=1 THEN station_id END),
              max(CASE WHEN side=1 AND rank=1 THEN price END),sum(CASE WHEN side=1 THEN quantity ELSE 0 END),
              max(CASE WHEN side=1 AND rank=1 THEN station_id END), max(updated_at)
            FROM ranked GROUP BY place,type_id""")


def build(game, market, output, version, ddl, *, checked_cursor=None):
    safe_parent(output)
    require(not any(os.path.lexists(str(output)+s) for s in ("","-wal","-shm","-journal")))
    identities = stamp(game) if game else None, stamp(market)
    cursor = game_status(game,version,False) if game else checked_cursor
    require(type(cursor) is int and cursor >= 0)
    with read(market) as db:
        stats,manifest = inspect_market(db,ddl,cursor)
    require(shutil.disk_usage(output.parent).free > identities[1][2]*2 + 16*1024**2,
            "Free more space for the pending Market.")
    with output.open("xb"):
        pass
    with closing(sqlite3.connect(output.as_uri()+"?mode=rw",uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA journal_mode=DELETE")
        db.execute("PRAGMA temp_store=MEMORY")
        db.executescript(ddl)
        db.execute("ATTACH DATABASE ? AS src",(market.as_uri()+"?mode=ro&immutable=1",))
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO main.manifest VALUES ('manifest_json',?)",(manifest,))
        for table in ("regions","solar_systems","stations","market_types","seed_stock","seed_buy_orders","price_history"):
            db.execute(f"INSERT INTO main.{table} SELECT * FROM src.{table}")
        _summaries(db)
        db.commit()
    with read(output) as db:
        clean,_ = inspect_market(db,ddl,0)
        require(all(clean[k]==stats[k] for k in COUNT[:3]) and not any(clean[k] for k in COUNT[3:]))
    require(identities==(stamp(game) if game else None,stamp(market)), "The source changed during capture.")
    return {**stats,"sha256":digest(output)}


def publish(game, target, incoming, version, ddl, expected, recovery):
    if incoming is not None:
        require(digest(incoming)==expected["sha256"], "The pending Market changed.")
        with read(incoming) as db:
            stats,_ = inspect_market(db,ddl,0)
            require(all(stats[k]==expected[k] for k in COUNT[:3]) and not any(stats[k] for k in COUNT[3:]))
    initial=stamp(game)
    game_status(game,version,True)
    safe_parent(target)
    if os.path.lexists(target) and recovery:
        require(digest(target)==expected["sha256"],"The destination Market already exists and differs.")
        return {"sha256":expected["sha256"]}
    require(not any(os.path.lexists(str(target)+s) for s in ("","-wal","-shm","-journal")),
            "The destination already has Market files. No replacement was attempted.")
    fd,name=tempfile.mkstemp(prefix=".market-fork-",dir=target.parent)
    staged=Path(name)
    identity=os.fstat(fd)
    installed=False
    try:
        with os.fdopen(fd,"wb") as stream:
            if incoming is None:
                import sys
                shutil.copyfileobj(sys.stdin.buffer,stream,1024**2)
            else:
                with incoming.open("rb") as source:
                    shutil.copyfileobj(source,stream,1024**2)
            stream.flush()
            os.fsync(stream.fileno())
        require(digest(staged)==expected["sha256"] and stamp(game)==initial)
        require(not any(os.path.lexists(str(target)+s) for s in ("","-wal","-shm","-journal")))
        require(os.path.samestat(ordinary(staged),identity))
        if os.name=="nt":
            staged.rename(target)
        else:
            rename=getattr(ctypes.CDLL(None,use_errno=True),"renameat2",None)
            require(rename and not rename(-100,os.fsencode(staged),-100,os.fsencode(target),1),
                    "The filesystem refused safe no-overwrite publication.")
        installed=True
        if os.name!="nt":
            directory=os.open(target.parent,os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        require(os.path.samestat(identity,ordinary(target)) and digest(target)==expected["sha256"] and initial==stamp(game))
        return {"sha256":expected["sha256"]}
    finally:
        if not installed and os.path.lexists(staged) and os.path.samestat(ordinary(staged),identity):
            staged.unlink()


def container(request):
    data=Path("/var/lib/evejs")
    game=data/"gameStore/gamestore.sqlite"
    market=data/"market/market.sqlite"
    require(os.statvfs(data).f_flag & os.ST_RDONLY)
    before=stamp(game)
    if request["operation"]=="check":
        cursor=game_status(game,request["version"],not request["capture"])
        require(before==stamp(game))
        return {"cursor":cursor,"digest":digest(market) if os.path.lexists(market) else None}
    require(request["operation"]=="publish")
    folder=Path("/market-write")
    require(folder.samefile(market.parent) and os.getuid()!=0 and not os.statvfs(folder).f_flag & os.ST_RDONLY)
    require(ordinary(folder,True).st_uid==os.getuid())
    return publish(game,folder/"market.sqlite",None,request["version"],None,
                   request["expected"],request["recovery"])


if __name__=="__main__":
    import sys
    try:
        print(json.dumps(container(json.loads(sys.argv[1]) if len(sys.argv)>1 else json.load(sys.stdin))))
    except UnsafeMarket:
        sys.exit(12)
    except sqlite3.Error as exc:
        if "unsafe use" in str(exc):
            sys.exit(15)
        if "no such" in str(exc):
            sys.exit(16)
        sys.exit(13)
    except OSError:
        sys.exit(14)
