"""Explicit, offline stock-only Market copy. No donor writes or automatic restore."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from . import market_engine as engine
from . import new_playthrough as factory
from .market_engine import require, UnsafeMarket


def _identity(settings):
    root=factory._source(settings)
    version=factory.source_version(settings)
    info=root.stat()
    mode=settings["runtime_backend"]
    project=settings.get("docker_project_name","") if mode=="docker_compose" else ""
    return {"version":version,"root":str(root),"backend":mode,"project":project,
            "device":info.st_dev,"inode":info.st_ino}


def _key(identity):
    return hashlib.sha256(os.path.normcase(identity["root"]).encode()).hexdigest()


def _area(identity,config_dir,create=False):
    base=factory._directory(Path(config_dir))
    parent=base/"MarketForks"
    lane=parent/_key(identity)
    root=Path(identity["root"])
    require(not root.is_relative_to(parent) and not base.is_relative_to(root),
            "The pending Market needs a separate private configuration folder.")
    if create:
        parent.mkdir(mode=0o700,exist_ok=True)
    if os.path.lexists(parent):
        factory._directory(parent)
    if os.path.lexists(lane):
        factory._directory(lane)
    return lane


def _sync(folder):
    if os.name!="nt":
        fd=os.open(folder,os.O_DIRECTORY|os.O_NOFOLLOW|os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _write(folder,data):
    name=folder/"review.json"
    with tempfile.NamedTemporaryFile(mode="wb",dir=folder,delete=False) as f:
        f.write(json.dumps(data,sort_keys=True,allow_nan=False).encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,name)
    _sync(folder)


def _definitions(identity):
    version=identity["version"]
    root=Path(identity["root"])
    common="externalservices/market-server/crates/market-common/src/lib.rs"
    for key in ("externalservices/market-server/src/state.rs", "server/src/gameStore/shared-schema/version.js",
                "externalservices/market-server/config/market-server.local.toml"):
        factory._stock(root,key,version)
    src=factory._stock(root,common,version).decode("utf8").replace("\r\n","\n")
    ddl=src.split('pub const SCHEMA_SQL: &str = r#"',1)[1].split('"#;',1)[0]
    require(hashlib.sha256(ddl.encode()).hexdigest()==engine.DDL,"Unsupported stock Market definition.")
    return ddl


def _docker(store, version, ddl, folder, expected, recovery):
    from .save_migration_storage import _mount_string
    from .pilot_docker_store import _stream
    capture=expected is None
    data=store.storage.mounts[0].source
    if not capture:
        require(data==store.storage.project+"-data","This is not a new launcher-created Docker volume.")

    def args(write):
        prefix=["run","--rm","-i","--pull","never","--network","none","--read-only",
                "--label","evejs.market-fork="+store.storage.project,
                "--security-opt","no-new-privileges","--cap-drop","ALL","--user","node",
                "--entrypoint","/usr/bin/python3","--workdir","/",
                "--mount",_mount_string("volume",data,"/var/lib/evejs",read_only=True)]
        if write:
            prefix+=["--mount",_mount_string("volume",data,"/market-write")+",volume-subpath=market"]
        return (*prefix,store.storage.node,"-I","-B","-S","-c",_WORKER)

    def verify():
        store.require_offline()
        request=dict(operation="check",capture=capture,version=version)
        code, result=store.storage.runner.run_with_input_parsed(args(False),cwd=store.storage.root,
            parser=lambda text,status:(status,json.loads(text) if status==0 else None),
            input_bytes=json.dumps(request).encode(),timeout=3600)
        require(not code and type(result) is dict and type(result.get("cursor")) is int,
                f"Docker refused the stopped Game and Market check (status {code}). Verify setup and open trades.")
        return result

    before=verify()
    book=folder/"book"
    if capture:
        inventory=store.inventory()
        require(inventory["market"] and not any(v for k,v in inventory.items() if "-" in k),
                "Finish Market setup and close both services cleanly before copying.")
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            local=Path(temp)/"source"
            with local.open("xb") as target:
                store._transfer(dict(operation="capture",member="market",digest=inventory["market"]),target=target)
            require(engine.digest(local)==before["digest"])
            result=engine.build(None,local,book,version,ddl,checked_cursor=before["cursor"])
        require(store.inventory()==inventory and verify()==before,"The stopped source changed.")
        return result
    require(before["digest"] is None or recovery and before["digest"]==expected["sha256"],
            "A Market already exists in this installation.")
    with engine.read(book) as db:
        stats,_=engine.inspect_market(db,ddl,0)
        require(all(stats[k]==expected[k] for k in engine.COUNT[:3]) and not any(stats[k] for k in engine.COUNT[3:]))
    request=dict(operation="publish",version=version,expected=expected,recovery=recovery)
    command=(store._runner.executable,"--host",store._endpoint,*args(True),json.dumps(request,separators=(",",":")))
    store.require_offline()
    with book.open("rb") as source:
        require(os.path.samestat(engine.ordinary(book),os.fstat(source.fileno())))
        code=_stream(command,store.storage.root,source=source)
    require(not code, "Docker could not publish this Market. Verify the empty Market directory and keep services stopped.")
    require(verify()["digest"]==expected["sha256"])
    return {"sha256":expected["sha256"]}


def _process(settings,identity,folder,expected=None,recovery=False):
    root=Path(identity["root"])
    ddl=_definitions(identity)
    version=identity["version"]
    require(_identity(settings)==identity,"The selected installation changed.")
    if identity["backend"]=="docker_compose":
        from .pilot_docker_store import PilotDockerStore
        store=PilotDockerStore(root,settings)
        require(not expected or store.storage.project==identity["project"])
        result=_docker(store,version,ddl,folder,expected,recovery)
    else:
        from .save_migration_storage import resolve_storage
        storage=resolve_storage(root,settings)
        storage.require_offline()
        game=storage.files["game"]
        market=storage.files["market"]
        require(market==root/"externalservices/market-server/data/generated/market.sqlite"
                and game==root/"_local/gameStore/gamestore.sqlite",
                "Only the installation’s own stock paths can be used.")
        if expected is None:
            result=engine.build(game,market,folder/"book",version,ddl)
        else:
            require(not any(os.path.lexists(str(market)+s) for s in ("-wal","-shm","-journal")))
            if not recovery:
                require(not os.path.lexists(market),"The new playthrough already has a Market.")
            engine.stamp(game)
            engine.game_status(game,version,True)
            parent=factory._directory(root/"externalservices/market-server")
            for part in ("data","generated"):
                parent/=part
                parent.mkdir(exist_ok=True)
                engine.ordinary(parent,True)
            storage.require_offline()
            result=engine.publish(game,market,folder/"book",version,ddl,expected,recovery)
        storage.require_offline()
    require(_identity(settings)==identity, "The installation changed. Keep it stopped for review.")
    return result


def _receipt(folder,identity):
    data=json.loads(factory._read(folder/"review.json",8192))
    require(isinstance(data,dict) and data.get("schema")==1 and data.get("destination")==identity
            and data.get("status") in ("pending","publishing","installed"),
            "The pending Market belongs to a different installation. Do not start Market.")
    info=data["summary"]
    require(isinstance(info,dict) and set(info)=={*engine.COUNT,"sha256","version"}
            and all(type(info[k]) is int and info[k]>=0 for k in engine.COUNT)
            and info["version"]==identity["version"] and re.fullmatch("[0-9a-f]{64}",info["sha256"]))
    return data


def pending(destination_settings: dict, config_dir: Path):
    """Lightweight pending review. Actual book hash is verified again during restore."""
    path=destination_settings.get("evejs_root")
    if not path or not Path(path).is_absolute():
        return None
    folder=_area({"root":path},config_dir)
    if not os.path.lexists(folder):
        return None
    identity=_identity(destination_settings)
    data=_receipt(folder,identity)
    return None if data["status"]=="installed" else dict(data["summary"])


def capture(source_settings: dict, destination_settings: dict, config_dir: Path) -> dict:
    """Prepare a filtered stock snapshot only after the new directory is provisioned."""
    source=_identity(source_settings)
    dest=_identity(destination_settings)
    a,b=Path(source["root"]),Path(dest["root"])
    require(source["version"]==dest["version"] and source["backend"]==dest["backend"]
            and not a.is_relative_to(b) and not b.is_relative_to(a) and not a.samefile(b),
            "Choose independent installations on the same supported version and backend.")
    project=dest["project"]
    if dest["backend"]=="docker_compose":
        require(factory.PROJECT.fullmatch(project) and project!=source["project"])
    factory._verify(b,project,dest["version"])
    require(not Path(config_dir).resolve().is_relative_to(a),"Do not stage a Market inside its source.")
    dest_area=_area(dest,config_dir,True)
    require(not os.path.lexists(dest_area),"A pending or completed Market copy already exists here.")
    with tempfile.TemporaryDirectory(prefix=".capture-",dir=dest_area.parent) as temp:
        folder=Path(temp)
        result=_process(source_settings,source,folder)
        require(_identity(destination_settings)==dest and not os.path.lexists(b/"_local"))
        require(result.get("sha256")==engine.digest(folder/"book"))
        result["version"]=dest["version"]
        _write(folder,dict(schema=1,destination=dest,status="pending",summary=result))
        _receipt(folder,dest)
        factory._publish(folder,dest_area)
        _sync(dest_area.parent)
    return result


def restore(destination_settings: dict, config_dir: Path, *, confirmed=False) -> dict:
    """Publish exactly one non-overwriting file. Interrupted verification is idempotent."""
    require(confirmed is True,"Review and confirm this independent Market copy first.")
    dest=_identity(destination_settings)
    folder=_area(dest,config_dir)
    from .mod_lifecycle_lock import acquire_mod_lifecycle_lease
    root=Path(dest["root"])
    factory._directory(root/"_local")
    with acquire_mod_lifecycle_lease(root):
        data=_receipt(folder,dest)
        require(data["status"]!="installed","This Market copy was already restored.")
        summary=data["summary"]
        require(engine.digest(folder/"book")==summary["sha256"],"The pending Market changed.")
        recovery=data["status"]=="publishing"
        _write(folder,{**data,"status":"publishing"})
        result=_process(destination_settings,dest,folder,summary,recovery)
        require(result["sha256"]==summary["sha256"])
        _write(folder,{**data,"status":"installed"})
        if engine.digest(folder/"book")==summary["sha256"]:
            (folder/"book").unlink()
            _sync(folder)
        return summary


_WORKER = '"""Stock market projection shared by Native and the isolated container helper."""\nfrom contextlib import closing\nimport ctypes\nimport hashlib\nimport json\nimport os\nfrom pathlib import Path\nimport shutil\nimport sqlite3\nimport stat\nimport tempfile\n\nGAME = {\n    "261126.2": (35, "01230834449e5e2c1fa72917348bfdbe15dc405fd1015d152cd41ab45c3ca5de"),\n    "261130.2": (36, "40ff605e4e7ec3fdae5b7cb1fe19380563ac1195e9266a69bbef815fc9e32cc8"),\n}\nDDL = "89c70e1ed415708b97ddd93126e0781b8fc271c5d74f742911d0837656233757"\nCOUNT = ("sell_rows", "buy_rows", "history_rows", "excluded_orders", "excluded_events", "excluded_receipts")\nRUNTIME = {"_persistence_owners", "_persistence_outbox", "_persistence_rejected_rows", "_migrations"}\nRECEIPT = """CREATE TABLE market_fill_receipts (\n                idempotency_key TEXT PRIMARY KEY,\n                order_id INTEGER NOT NULL,\n                fill_quantity INTEGER NOT NULL,\n                response_json TEXT NOT NULL,\n                created_at TEXT NOT NULL\n              )"""\n\n\nclass UnsafeMarket(ValueError):\n    pass\n\n\ndef require(ok, message="Cannot verify the stopped stock Market and Game pair."):\n    if not ok:\n        raise UnsafeMarket(message)\n\n\ndef ordinary(path, directory=False):\n    st = path.lstat()\n    require(not getattr(st, "st_file_attributes", 0) & 0x400)\n    require(stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1)\n    return st\n\n\ndef safe_parent(path):\n    require(path.is_absolute() and ".." not in path.parts)\n    for ancestor in reversed(path.parents):\n        ordinary(ancestor, True)\n    require(path.parent.resolve() == path.parent)\n\n\ndef stamp(file):\n    safe_parent(file)\n    require(not any(os.path.lexists(str(file) + s) for s in ("-wal", "-shm", "-journal")),\n            "Close Game and Market cleanly. SQLite companions remain. Do not remove them manually.")\n    st = ordinary(file)\n    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns\n\n\ndef digest(path):\n    before = stamp(path)\n    h = hashlib.sha256()\n    with path.open("rb") as stream:\n        require(os.path.samestat(os.fstat(stream.fileno()), ordinary(path)))\n        while chunk := stream.read(1024**2):\n            h.update(chunk)\n    require(before == stamp(path))\n    return h.hexdigest()\n\n\ndef read(path):\n    db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0)\n    db.execute("PRAGMA trusted_schema=OFF")\n    db.execute("PRAGMA query_only=ON")\n    db.execute("PRAGMA temp_store=MEMORY")\n    return closing(db)\n\n\ndef valid(db):\n    require(db.execute("PRAGMA integrity_check(1)").fetchone() == ("ok",)\n            and db.execute("PRAGMA foreign_key_check").fetchone() is None, "A database failed integrity checks.")\n\n\ndef docker_game(game, version, fresh):\n    # Debian 3.40.1 cannot parse stock json_group_array(... ORDER BY ...).\n    # Use the shipped modern SQLite on a read-only mount. Emit only the numeric cursor.\n    import subprocess\n    script = r"""\nconst Sqlite=require(\'/app/server/node_modules/better-sqlite3\'),crypto=require(\'node:crypto\')\nconst [file,n,pin,fresh]=process.argv.slice(1)\nfunction requireOk(ok){if(!ok)throw Error(\'refused\')}\nconst db=new Sqlite(file,{readonly:true,fileMustExist:true,timeout:0})\ndb.pragma(\'trusted_schema=OFF\')\ndb.pragma(\'temp_store=MEMORY\')\nconst one=sql=>db.prepare(sql).pluck().get()\nrequireOk(one(\'PRAGMA application_id\')===0x45564744 && one(\'PRAGMA user_version\')===Number(n))\nconst runtime=new Set(),rows=[]\nfor(const row of db.prepare("SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT GLOB \'sqlite_*\' ORDER BY 1,2").raw().iterate()){\n if(row[0]===\'table\' && [\'_migrations\',\'_persistence_owners\',\'_persistence_outbox\',\'_persistence_rejected_rows\'].includes(row[1])){\n   requireOk(row[3].startsWith(\'CREATE TABLE \') && !row[3].toUpperCase().includes(\'REFERENCES\'))\n   runtime.add(row[1])\n }else rows.push(row)\n}\nrequireOk(runtime.has(\'_migrations\') && crypto.createHash(\'sha256\').update(JSON.stringify(rows)).digest(\'hex\')===pin)\nrequireOk(one(\'PRAGMA integrity_check(1)\')===\'ok\' && one(\'PRAGMA foreign_key_check\')===undefined)\nfor(const [table,condition] of [[\'_persistence_owners\',\'active IS NOT 0 OR lease_expires_at IS NOT 0 OR released_at IS NULL\'],\n    [\'_persistence_outbox\',"state IS NOT \'applied\'"],[\'_persistence_rejected_rows\',\'1\']]){\n if(runtime.has(table))requireOk(!one(\'SELECT 1 FROM \'+table+\' WHERE \'+condition+\' LIMIT 1\'))\n}\nlet empty=[\'market_escrows\',\'market_fill_operations\',\'market_fill_item_legs\',\'market_terminal_holds\']\nif(fresh===\'yes\')empty.push(\'login_accounts\',\'character_records\',\'inventory_items\',\'character_wallets\',\n    \'character_market_transactions\',\'corporation_wallet_owners\',\'market_event_cursors\')\nfor(const name of empty)requireOk(!one(\'SELECT 1 FROM \'+name+\' LIMIT 1\'))\nrequireOk(!one(\'SELECT 1 FROM inventory_items WHERE location_id>9200000000 AND location_id<9300000000 LIMIT 1\'))\nconst cursor=one(\'SELECT last_processed_event_id FROM market_event_progress\')\nrequireOk(Number.isSafeInteger(cursor) && cursor>=0 && (fresh!==\'yes\'||cursor===0))\ndb.close()\nprocess.stdout.write(String(cursor))\n"""\n    schema,pin=GAME[version]\n    reply=subprocess.run(["/usr/local/bin/node","-e",script,str(game),str(schema),pin,"yes" if fresh else "no"],\n                         timeout=1200,env={"PATH":"/usr/local/bin:/usr/bin:/bin"},stdout=subprocess.PIPE,\n                         stderr=subprocess.DEVNULL,check=False)\n    require(reply.returncode==0 and reply.stdout.isdigit())\n    return int(reply.stdout)\n\n\ndef game_status(game, version, fresh):\n    if __name__=="__main__":\n        return docker_game(game,version,fresh)\n    schema, pin = GAME[version]\n    with read(game) as db:\n        require(db.execute("PRAGMA application_id").fetchone() == (0x45564744,)\n                and db.execute("PRAGMA user_version").fetchone() == (schema,))\n        rows = []\n        runtime = set()\n        for row in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema "\n                              "WHERE name NOT GLOB \'sqlite_*\' ORDER BY 1,2"):\n            if row[0] == "table" and row[1] in RUNTIME:\n                require(row[3].startswith("CREATE TABLE ") and "REFERENCES" not in row[3].upper())\n                runtime.add(row[1])\n            else:\n                rows.append(row)\n        raw = json.dumps(rows, separators=(",", ":"), ensure_ascii=False).encode()\n        require(hashlib.sha256(raw).hexdigest() == pin and "_migrations" in runtime,\n                "This game layout differs from the supported stock schema.")\n        valid(db)\n        for table, clause in (("_persistence_owners", "active IS NOT 0 OR lease_expires_at IS NOT 0 OR released_at IS NULL"),\n                              ("_persistence_outbox", "state IS NOT \'applied\'"), ("_persistence_rejected_rows", "1")):\n            if table in runtime:\n                require(not db.execute(f"SELECT 1 FROM {table} WHERE {clause} LIMIT 1").fetchone(),\n                        "The game has an active writer or unfinished work.")\n        for table in ("market_escrows", "market_fill_operations", "market_fill_item_legs", "market_terminal_holds"):\n            require(not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone(),\n                    "Unsettled escrow, fills or held claims block a Market copy.")\n        require(not db.execute("SELECT 1 FROM inventory_items WHERE location_id>9200000000 AND location_id<9300000000 LIMIT 1").fetchone(),\n                "Held inventory blocks a Market copy.")\n        cursor = db.execute("SELECT last_processed_event_id FROM market_event_progress").fetchone()[0]\n        if fresh:\n            for table in ("login_accounts", "character_records", "inventory_items", "character_wallets",\n                          "character_market_transactions", "corporation_wallet_owners", "market_event_cursors"):\n                require(not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone(),\n                        "Restore only into a newly prepared, unplayed world with no accounts or assets.")\n            require(cursor == 0)\n        return cursor\n\n\ndef schema(db):\n    return [(kind, name, tbl, sql.replace("\\r\\n","\\n") if sql else sql)\n            for kind, name, tbl, sql in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema "\n                                                  "WHERE name NOT GLOB \'sqlite_*\' ORDER BY 1,2")]\n\n\ndef clean_manifest(db):\n    records = db.execute("SELECT key,value FROM manifest LIMIT 2").fetchall()\n    require(len(records)==1 and records[0][0]=="manifest_json" and len(records[0][1]) < 4*1024**2,\n            "The Market has additional or unknown metadata.")\n    def unique(pairs):\n        obj = dict(pairs)\n        require(len(obj)==len(pairs))\n        return obj\n    data = json.loads(records[0][1], object_pairs_hook=unique)\n    text = ("generated_at","static_data_dir","database_path","selection_mode","selection_label")\n    counts = ("schema_version","region_count","solar_system_count","station_count","market_type_count",\n              "seed_row_count","default_quantity_per_station_type","history_days_seeded")\n    numeric = ("seed_markup_percent","station_jitter_percent","region_jitter_percent")\n    fields = (*text,*counts,*numeric,"seed_buy_orders_enabled","selected_solar_system_ids","selected_solar_system_names")\n    require(isinstance(data,dict) and set(data)==set(fields) and data["schema_version"]==1\n            and all(type(data[k]) is str for k in text)\n            and all(type(data[k]) is int and data[k]>=0 for k in counts)\n            and all(type(data[k]) in (float,int) for k in numeric)\n            and type(data["seed_buy_orders_enabled"]) is bool\n            and type(data["selected_solar_system_ids"]) is list\n            and type(data["selected_solar_system_names"]) is list\n            and all(type(v) is int and v>0 for v in data["selected_solar_system_ids"])\n            and all(type(v) is str for v in data["selected_solar_system_names"]),\n            "The selected Market is not a recognized stock seed.")\n    data.update(static_data_dir="", database_path="market.sqlite")\n    return json.dumps(data, separators=(",", ":"), allow_nan=False)\n\n\ndef inspect_market(db, ddl, cursor):\n    require(hashlib.sha256(ddl.encode()).hexdigest()==DDL)\n    actual = schema(db)\n    with closing(sqlite3.connect(":memory:")) as reference:\n        reference.executescript(ddl)\n        if any(row[1]=="market_fill_receipts" for row in actual):\n            reference.execute(RECEIPT)\n        stock = schema(reference)\n        # Official market-seed::runtime_index_statements emits eleven single-line\n        # definitions. First daemon startup adds the other two station indexes.\n        station = {"idx_seed_stock_station_type_price", "idx_seed_buy_orders_station_type_price"}\n        rebuilt = [(kind, name, table, sql.replace("\\n  ", " ") if kind=="index" and name not in station and sql else sql)\n                   for kind,name,table,sql in stock]\n        seeded = [row for row in rebuilt if row[1] not in station]\n        require(actual in (stock, rebuilt, seeded), "Unknown Market tables or indexes. Only stock markets can be isolated.")\n    valid(db)\n    counts = {}\n    tables = ["seed_stock","seed_buy_orders","price_history","market_orders","market_order_events"]\n    if any(row[1]=="market_fill_receipts" for row in actual):\n        tables.append("market_fill_receipts")\n    for key,table in zip(COUNT,tables):\n        counts[key] = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]\n    counts.setdefault("excluded_receipts",0)\n    require(counts["sell_rows"]+counts["buy_rows"]>0, "This Market is empty.")\n    require(not db.execute("""SELECT 1 FROM market_orders WHERE source<>\'player\' OR owner_id<=0 OR escrow<>0\n        OR state NOT IN (\'cancelled\',\'filled\',\'expired\') OR (state=\'filled\' AND vol_remaining<>0) LIMIT 1""").fetchone(),\n        "Open orders, escrow or ambiguous ownership block this copy.")\n    require(not db.execute("""SELECT 1 FROM market_order_events e LEFT JOIN market_orders o ON o.order_id=e.order_id\n        WHERE o.order_id IS NULL OR e.source<>o.source OR e.owner_id<>o.owner_id OR e.is_corp<>o.is_corp\n        OR e.type_id<>o.type_id OR e.station_id<>o.station_id OR e.bid<>o.bid LIMIT 1""").fetchone(),\n        "An order event has ambiguous ownership.")\n    high = db.execute("""SELECT max(coalesce((SELECT max(event_id) FROM market_order_events),0),\n                        coalesce((SELECT seq FROM sqlite_sequence WHERE name=\'market_order_events\'),0))""").fetchone()[0]\n    require(cursor==high, "The Game and Market event positions differ. Finish pending trades before copying.")\n    if counts["excluded_receipts"]:\n        require(not db.execute("""SELECT 1 FROM market_fill_receipts r LEFT JOIN market_orders o ON r.order_id=o.order_id\n            WHERE r.fill_quantity<=0 OR o.order_id IS NULL LIMIT 1""").fetchone(),\n            "A fill receipt cannot be linked to a settled player order.")\n    for name in ("seed_stock","seed_buy_orders"):\n        require(not db.execute(f"""SELECT 1 FROM {name} s LEFT JOIN stations st ON s.station_id=st.station_id\n            LEFT JOIN market_types t ON t.type_id=s.type_id WHERE st.station_id IS NULL OR t.type_id IS NULL\n            OR s.region_id<>st.region_id OR s.solar_system_id<>st.solar_system_id OR s.constellation_id<>st.constellation_id\n            OR typeof(s.quantity)<>\'integer\' OR typeof(s.initial_quantity)<>\'integer\' OR s.quantity<0 OR s.initial_quantity<0\n            OR typeof(s.price_version)<>\'integer\' OR s.price_version<1\n            OR typeof(s.price)<>\'real\' OR s.price<=0 OR s.price>1e30 LIMIT 1""").fetchone(),\n            "Market seed rows contain invalid quantities, prices or station references.")\n    require(not db.execute("""SELECT 1 FROM price_history p LEFT JOIN market_types t ON p.type_id=t.type_id\n        WHERE t.type_id IS NULL OR typeof(p.day)<>\'text\' OR length(p.day)<>10 OR date(p.day,\'+0 days\') IS NOT p.day\n        OR typeof(p.low_price)<>\'real\' OR typeof(p.high_price)<>\'real\' OR typeof(p.avg_price)<>\'real\'\n        OR p.low_price<=0 OR p.high_price>1e30 OR p.avg_price NOT BETWEEN p.low_price AND p.high_price\n        OR typeof(p.volume)<>\'integer\' OR p.volume<0 OR typeof(p.order_count)<>\'integer\' OR p.order_count<0 LIMIT 1""").fetchone(),\n        "Market history contains invalid prices, dates, types or quantities.")\n    return counts,clean_manifest(db)\n\n\ndef _summaries(db):\n    for scope, table in (("region_id","region_summaries"),("solar_system_id","system_seed_summaries")):\n        db.execute(f"""INSERT INTO {table}\n            WITH orders AS (\n                SELECT {scope} place,type_id,station_id,price,quantity,0 side,updated_at FROM seed_stock WHERE quantity>0\n                UNION ALL\n                SELECT {scope},type_id,station_id,price,quantity,1,updated_at FROM seed_buy_orders WHERE quantity>0\n            ), ranked AS (\n                SELECT *,row_number() OVER (PARTITION BY place,type_id,side\n                      ORDER BY CASE side WHEN 1 THEN -price ELSE price END,station_id) rank FROM orders\n            )\n            SELECT place,type_id,\n              max(CASE WHEN side=0 AND rank=1 THEN price END),sum(CASE WHEN side=0 THEN quantity ELSE 0 END),\n              max(CASE WHEN side=0 AND rank=1 THEN station_id END),\n              max(CASE WHEN side=1 AND rank=1 THEN price END),sum(CASE WHEN side=1 THEN quantity ELSE 0 END),\n              max(CASE WHEN side=1 AND rank=1 THEN station_id END), max(updated_at)\n            FROM ranked GROUP BY place,type_id""")\n\n\ndef build(game, market, output, version, ddl, *, checked_cursor=None):\n    safe_parent(output)\n    require(not any(os.path.lexists(str(output)+s) for s in ("","-wal","-shm","-journal")))\n    identities = stamp(game) if game else None, stamp(market)\n    cursor = game_status(game,version,False) if game else checked_cursor\n    require(type(cursor) is int and cursor >= 0)\n    with read(market) as db:\n        stats,manifest = inspect_market(db,ddl,cursor)\n    require(shutil.disk_usage(output.parent).free > identities[1][2]*2 + 16*1024**2,\n            "Free more space for the pending Market.")\n    with output.open("xb"):\n        pass\n    with closing(sqlite3.connect(output.as_uri()+"?mode=rw",uri=True)) as db:\n        db.execute("PRAGMA trusted_schema=OFF")\n        db.execute("PRAGMA synchronous=FULL")\n        db.execute("PRAGMA journal_mode=DELETE")\n        db.execute("PRAGMA temp_store=MEMORY")\n        db.executescript(ddl)\n        db.execute("ATTACH DATABASE ? AS src",(market.as_uri()+"?mode=ro&immutable=1",))\n        db.execute("BEGIN IMMEDIATE")\n        db.execute("INSERT INTO main.manifest VALUES (\'manifest_json\',?)",(manifest,))\n        for table in ("regions","solar_systems","stations","market_types","seed_stock","seed_buy_orders","price_history"):\n            db.execute(f"INSERT INTO main.{table} SELECT * FROM src.{table}")\n        _summaries(db)\n        db.commit()\n    with read(output) as db:\n        clean,_ = inspect_market(db,ddl,0)\n        require(all(clean[k]==stats[k] for k in COUNT[:3]) and not any(clean[k] for k in COUNT[3:]))\n    require(identities==(stamp(game) if game else None,stamp(market)), "The source changed during capture.")\n    return {**stats,"sha256":digest(output)}\n\n\ndef publish(game, target, incoming, version, ddl, expected, recovery):\n    if incoming is not None:\n        require(digest(incoming)==expected["sha256"], "The pending Market changed.")\n        with read(incoming) as db:\n            stats,_ = inspect_market(db,ddl,0)\n            require(all(stats[k]==expected[k] for k in COUNT[:3]) and not any(stats[k] for k in COUNT[3:]))\n    initial=stamp(game)\n    game_status(game,version,True)\n    safe_parent(target)\n    if os.path.lexists(target) and recovery:\n        require(digest(target)==expected["sha256"],"The destination Market already exists and differs.")\n        return {"sha256":expected["sha256"]}\n    require(not any(os.path.lexists(str(target)+s) for s in ("","-wal","-shm","-journal")),\n            "The destination already has Market files. No replacement was attempted.")\n    fd,name=tempfile.mkstemp(prefix=".market-fork-",dir=target.parent)\n    staged=Path(name)\n    identity=os.fstat(fd)\n    installed=False\n    try:\n        with os.fdopen(fd,"wb") as stream:\n            if incoming is None:\n                import sys\n                shutil.copyfileobj(sys.stdin.buffer,stream,1024**2)\n            else:\n                with incoming.open("rb") as source:\n                    shutil.copyfileobj(source,stream,1024**2)\n            stream.flush()\n            os.fsync(stream.fileno())\n        require(digest(staged)==expected["sha256"] and stamp(game)==initial)\n        require(not any(os.path.lexists(str(target)+s) for s in ("","-wal","-shm","-journal")))\n        require(os.path.samestat(ordinary(staged),identity))\n        if os.name=="nt":\n            staged.rename(target)\n        else:\n            rename=getattr(ctypes.CDLL(None,use_errno=True),"renameat2",None)\n            require(rename and not rename(-100,os.fsencode(staged),-100,os.fsencode(target),1),\n                    "The filesystem refused safe no-overwrite publication.")\n        installed=True\n        if os.name!="nt":\n            directory=os.open(target.parent,os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)\n            try:\n                os.fsync(directory)\n            finally:\n                os.close(directory)\n        require(os.path.samestat(identity,ordinary(target)) and digest(target)==expected["sha256"] and initial==stamp(game))\n        return {"sha256":expected["sha256"]}\n    finally:\n        if not installed and os.path.lexists(staged) and os.path.samestat(ordinary(staged),identity):\n            staged.unlink()\n\n\ndef container(request):\n    data=Path("/var/lib/evejs")\n    game=data/"gameStore/gamestore.sqlite"\n    market=data/"market/market.sqlite"\n    require(os.statvfs(data).f_flag & os.ST_RDONLY)\n    before=stamp(game)\n    if request["operation"]=="check":\n        cursor=game_status(game,request["version"],not request["capture"])\n        require(before==stamp(game))\n        return {"cursor":cursor,"digest":digest(market) if os.path.lexists(market) else None}\n    require(request["operation"]=="publish")\n    folder=Path("/market-write")\n    require(folder.samefile(market.parent) and os.getuid()!=0 and not os.statvfs(folder).f_flag & os.ST_RDONLY)\n    require(ordinary(folder,True).st_uid==os.getuid())\n    return publish(game,folder/"market.sqlite",None,request["version"],None,\n                   request["expected"],request["recovery"])\n\n\nif __name__=="__main__":\n    import sys\n    try:\n        print(json.dumps(container(json.loads(sys.argv[1]) if len(sys.argv)>1 else json.load(sys.stdin))))\n    except UnsafeMarket:\n        sys.exit(12)\n    except sqlite3.Error as exc:\n        if "unsafe use" in str(exc):\n            sys.exit(15)\n        if "no such" in str(exc):\n            sys.exit(16)\n        sys.exit(13)\n    except OSError:\n        sys.exit(14)\n'
