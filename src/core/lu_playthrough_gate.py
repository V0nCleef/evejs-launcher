"""Local, read-only qualification before launching a previously registered LU world."""
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from . import lu_game_snapshot as offline
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat
import tomllib

from .lu_economy_evidence import verify_economy

_MARKET = "externalservices/market-server"
_GAME = "_local/gameStore/gamestore.sqlite"
_OTHER = frozenset({"full_universe", "jita_only", "new_caldari_only", "jita_new_caldari",
    "region_selection", "custom_system_selection", "system_and_region_selection", "preset_plus_custom_systems",
    *("tq_station_seed_liquidity_"+x for x in
      ("iron_man","npc_only","all_station","player_only","market_scope","market_scope_with_npc"))})
_MISSING = ("Cannot verify this Living Universe Game and Market pair. Keep both stores and all their "
            "companion files. Check the selected installation while both services are stopped.")
_OPEN = ("Cannot start this Living Universe world yet: {store} was not closed cleanly ({files} still in use "
         "or not empty). Close LU Monitor and any other program that reads this world, stop both services, "
         "then try again. Do not delete or move these files: they can hold saved changes.")
_HOLD = ("This Living Universe world may still run first-start market cleanup. "
         "V3 stock could be lost. Game start is paused. Keep this world and its Market together.")
_TABLES = ("npc_runtime_scopes","npc_runtime_scope_contents","npc_state_documents","npc_state_values")


class _StoreOpen(ValueError):
    """Same refusal as _MISSING, with the leftover companion files named for the player."""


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


def _closed(path):
    before = _header(path)
    still_open = []
    for ext in ("-wal","-shm","-journal"):
        side = path.with_name(path.name+ext)
        try:
            if _identity(side)[2]:
                still_open.append(ext)
        except FileNotFoundError:
            pass
    if still_open:
        # Same refusal, but say which companion files keep it from starting.
        shown = path.name.isprintable() and len(path.name) <= 80
        store = path.name if shown else "the Market store"
        raise _StoreOpen(_OPEN.format(store=store, files=", ".join(
            (path.name if shown else "its ") + ext for ext in still_open)))
    return before


@contextmanager
def _read(path, required, *, private=None):
    if private is None:
        initial = _closed(path)
    if required == _TABLES:
        # Shared GameStore marker, independent of the launcher / LU release.
        with path.open("rb") as stream:
            stream.seek(68)
            _need(stream.read(4) == b"EVGD")
    uri = path.as_uri()+"?mode=ro"
    if private is None:
        uri += "&immutable=1"
    with closing(sqlite3.connect(uri,uri=True,timeout=0)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        # Always query ordinary storage tables directly. Older SQLite marks
        # JSON column checks unsafe with trusted_schema=OFF.
        if sqlite3.sqlite_version_info >= (3,42):
            db.execute("PRAGMA trusted_schema=OFF")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2*1024*1024)
        if private is not None:
            page_size, committed, poll = private
            for name in required:
                (ddl,), = db.execute("SELECT sql FROM main.sqlite_schema WHERE type='table' AND name=? LIMIT 2",(name,))
                _need(ddl.lstrip().upper().startswith("CREATE TABLE "))
            offline.verify_private(db,path,page_size,committed,required,poll,
                                   app_id=0x45564744 if required == _TABLES else 0)
            remaining = 2000
            def progress():
                nonlocal remaining
                remaining -= 1
                poll()
                return int(remaining <= 0)
            db.set_progress_handler(progress,10000)
        else:
            db.set_progress_handler(lambda:1, 20000000)
        db.set_authorizer(lambda op,table,col,schema,via:
            sqlite3.SQLITE_OK if via is None and (op==sqlite3.SQLITE_SELECT or (
                op==sqlite3.SQLITE_READ and schema=="main" and table in (*required,"sqlite_master")))
            else sqlite3.SQLITE_DENY)
        for name in required:
            (ddl,), = db.execute("SELECT sql FROM main.sqlite_schema WHERE type='table' AND name=? LIMIT 2",(name,))
            _need(ddl.lstrip().upper().startswith("CREATE TABLE "))
        yield db
    if private is None:
        _need(initial == _closed(path))


def _unique(items):
    result = {}
    for key,value in items:
        _need(key not in result)
        result[key] = value
    return result


def _seed(book, private=None):
    with _read(book, ("manifest","seed_stock","seed_buy_orders"), private=private) as db:
        rows=db.execute("""SELECT key,value FROM main.manifest WHERE key COLLATE BINARY IN
            ('seeder','selection_mode','manifest_json','npc_overlay_order_filter') LIMIT 5""")
        meta=_unique(rows)
        _need(isinstance(meta.get("manifest_json"),str))
        doc=json.loads(meta["manifest_json"],object_pairs_hook=_unique)
        _need(isinstance(doc,dict) and type(doc.get("schema_version")) is int and doc["schema_version"]==1)
        mode=doc.get("selection_mode")
        other = (mode in _OTHER and meta.get("selection_mode",mode)==mode
                and "npc_overlay_order_filter" not in meta
                and meta.get("seeder","") in ("","market-seed","market-seederv2"))
        signature = sha256(json.dumps(meta,sort_keys=True,separators=(",",":")).encode()).digest()
        return other, signature


@dataclass(frozen=True)
class Checked:
    roots: tuple
    game: tuple
    book: tuple
    other_seed: bool
    economy: str
    seed_identity: bytes | None
    cancelled: object = field(default=None,compare=False,repr=False)


def _prior_game(game):
    # The pre-shared-store layout has no EVGD application ID. Never read a
    # stale main DB when a nonempty Game journal or WAL is present.
    def stamp():
        return tuple(offline._maybe(Path(str(game)+s)) for s in ("","-wal","-shm","-journal"))
    bound = stamp()
    _need(not any(s and s[2] for s in (bound[1],bound[3])))
    _header(game)
    with closing(sqlite3.connect(game.as_uri()+"?mode=ro&immutable=1",uri=True,timeout=0)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        _need(db.execute("PRAGMA application_id").fetchone()==(0,))
        names = {name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table' LIMIT 4096")}
        _need({"accounts","characters","items","_migrations"} <= names and not set(_TABLES) <= names)
    _need(stamp()==bound)
    return bound


def _verify(root, game_rel, market_rel, config, previous, market_owned, shared, cancelled=None):
    book, book_stamp = _plain(root,market_rel)
    roots = (_identity(root,True)[:2],market_rel,config)
    _need(_header(book)[:2]==book_stamp[:2])
    if previous:
        _need(roots==previous.roots and book_stamp[:2]==previous.book[:2])
    legacy = config is not None and config[-1]=="261115.2" and (root/"config/lu-version.json").is_file()
    if legacy:
        from .lu_numbered_receipt import _LEGACY_STAMP, verify_managed
        from .lu_world_update import read_world_version
        legacy = read_world_version(root).commit == _LEGACY_STAMP["commit"]
        if legacy:
            verify_managed(root)
    if market_owned:
        # Never open an active book, even with immutable=1. Before a cold
        # start, the same worker checked this file while stopped.
        other = bool(previous and previous.other_seed)
        signature = previous.seed_identity if previous else None
    elif legacy:
        poll=offline.budget(cancelled)
        with offline.snapshot(book, poll, app_id=0) as (clone, family, page_size, committed):
            _need(family[1][0][:4]==book_stamp[:4])
            other, signature = _seed(clone,(page_size,committed,poll))
        book_stamp += (family,)
    else:
        other, signature = _seed(book)
        _need(_identity(book)==book_stamp)
    if legacy and shared and other:
        game, initial = _plain(root,game_rel)
        _need(initial[:2]!=book_stamp[:2])
        bound = _prior_game(game)
        _need(previous is None or previous.game==bound)
        return Checked(roots,bound,book_stamp,True,"prior-layout",signature,cancelled)
    if not shared and other:
        return Checked(roots,(),book_stamp,True,"prior-layout",signature,cancelled)
    game, initial = _plain(root,game_rel)
    _need(initial[:2]!=book_stamp[:2])
    def inspect(source, private=None):
        with _read(source,_TABLES,private=private) as db:
            if other:
                return "other-seed"
            try:
                return verify_economy(db)
            except (TypeError, ValueError, sqlite3.Error) as exc:
                raise ValueError(_HOLD) from exc
    if config is not None:
        poll = offline.budget(cancelled)
        with offline.snapshot(game,poll) as (clone, family, page_size, committed):
            _need(family[1][0][:4] == initial[:4])
            bound = initial + (family,)
            _need(previous is None or bound == previous.game)
            outcome = inspect(clone,(page_size,committed,poll))
    else:
        bound = initial
        _need(previous is None or bound == previous.game)
        outcome = inspect(game)
    _need(initial==_plain(root,game_rel)[1] and _plain(root,market_rel)[1][:2]==book_stamp[:2])
    _need(market_owned or _closed(book)==book_stamp)
    return Checked(roots,bound,book_stamp,other,outcome,signature,cancelled)


def before_market(root, checked):
    """Always reread the stopped database. File timestamps cannot grant approval."""
    fresh = check_native(root, previous=checked)
    if fresh != checked:
        raise ValueError(_MISSING)
    return fresh


def _guard(operation):
    try:
        return operation()
    except (OSError,ValueError,TypeError,AttributeError,RecursionError,OverflowError,sqlite3.Error) as error:
        if type(error) is _StoreOpen:
            raise ValueError(error.args[0]) from None
        raise ValueError(_HOLD if error.args==(_HOLD,) else _MISSING) from None


def inspect_stopped_volume(root):
    """External QA only. Caller attests read-only mount, volume identity and quiescence."""
    return _guard(lambda:_verify(Path(root),Path("gameStore/gamestore.sqlite"),Path("market/market.sqlite"),
                                 None,None,False,True)).economy


def check_native(root, *, previous=None, market_owned=False, cancelled=None):
    if cancelled is None and previous is not None:
        cancelled = previous.cancelled
    from .evejs_compatibility import SHARED_STORE_EVEJS_VERSIONS, installed_evejs_version
    root=Path(root)
    def check():
        cfg=Path(_MARKET)/"config/market-server.local.toml"
        path, stamp=_plain(root,cfg)
        _need(cancelled is None or not cancelled())
        checked_cfg, data = offline.read_config(path)
        _need(checked_cfg[0][:4] == stamp[:4])
        name=tomllib.loads(data.decode("utf-8-sig")).get("storage",{}).get("database_path","data/generated/market.sqlite")
        _need(type(name) is str and name and not (Path(name).anchor and not Path(name).is_absolute()))
        selected=(root/_MARKET/name).relative_to(root)
        version=installed_evejs_version(root)
        shared=version in SHARED_STORE_EVEJS_VERSIONS or os.path.lexists(root/_GAME)
        _need(shared or version is not None)
        result=_verify(root,Path(_GAME),selected,checked_cfg+(version,),previous,market_owned,shared,cancelled)
        _need(offline.read_config(path)==(checked_cfg,data) and installed_evejs_version(root)==version)
        _need(cancelled is None or not cancelled())
        return result
    return _guard(check)


# A worker may refresh its own snapshot once, around the managed Windows sync.
# No approval lives on the window, in user settings or across separate starts.
from contextvars import ContextVar

_PREPARATION = ContextVar("lu_market_preflight", default=None)
_DEFAULT_BOOK = Path(_MARKET)/"data/generated/market.sqlite"
_WRONG = ("Windows LU preparation must use this installation's configured "
          "externalservices/market-server/data/generated/market.sqlite. "
          "No other market may be synchronized.")


def preflight(root, checked, callback):
    context = _PREPARATION.set((Path(root), checked, False))
    try:
        result = callback(root)
        return result, _PREPARATION.get()[1]
    finally:
        _PREPARATION.reset(context)


def managed_sync_input(root):
    root = Path(root)
    state = _PREPARATION.get()
    if not state or state[0] != root or state[2] or state[1].roots[1] != _DEFAULT_BOOK:
        raise ValueError(_WRONG)
    baseline = state[1]
    current = check_native(root, previous=baseline)
    if current != baseline:
        raise ValueError(_MISSING)
    return current.roots[2][1].hex()


def checked_preflight_uri(root, selected, original):
    # SQLite's ordinary read-only preflight can create writable SHM metadata.
    # Use immutable only on this checked LU pair inside its own worker.
    state = _PREPARATION.get()
    if not state:
        return original
    expected = state[0]/state[1].roots[1]
    if Path(root)!=state[0] or expected!=selected or original!=expected.resolve(strict=True).as_uri()+"?mode=ro":
        raise ValueError(_MISSING)
    before_market(root,state[1])
    return original+"&immutable=1"


def _topology(book, checked):
    if checked.economy == "prior-layout" and len(checked.book) > 6:
        poll = offline.budget(checked.cancelled)
        with offline.snapshot(book, poll, app_id=0) as (clone, family, page_size, committed):
            _need(checked.book[-1] == family)
            return _topology_read(clone, (page_size, committed, poll))
    return _topology_read(book)


def _topology_read(book, private=None):
    with _read(book,("manifest",),private=private) as db:
        (raw,), = db.execute("SELECT value FROM main.manifest WHERE key COLLATE BINARY=? LIMIT 2",
                             ("living_economy_station_topology",))
        value = json.loads(raw, object_pairs_hook=_unique)
        _need(isinstance(value,dict) and isinstance(value.get("synchronizedAt"),str) and value["synchronizedAt"])
        for key in ("regionCount","solarSystemCount","stationCount","revision"):
            _need(type(value.get(key)) is int and value[key]>0)


def managed_sync_complete(root):
    state = _PREPARATION.get()
    if not state or state[0] != Path(root) or state[2]:
        raise ValueError(_MISSING)
    old = state[1]
    fresh = check_native(root, previous=old)
    # check_native binds config, folder, Game and exact Market file identity.
    # Topology and the file mtime can move. The recorded seed may not change.
    if (fresh.roots[1] != _DEFAULT_BOOK or fresh.seed_identity != old.seed_identity
            or fresh.other_seed != old.other_seed or fresh.economy != old.economy):
        raise ValueError(_MISSING)
    _guard(lambda:_topology(Path(root)/_DEFAULT_BOOK,fresh))
    _PREPARATION.set((state[0],fresh,True))
