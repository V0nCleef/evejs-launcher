"""Local, read-only qualification before launching a previously registered LU world."""
from contextlib import closing, contextmanager, ExitStack
from contextvars import ContextVar
import logging
from dataclasses import dataclass, field
from . import lu_game_snapshot as offline
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat
import tomllib
from time import time

from .lu_economy_evidence import verify_economy
from .path_identity import entry_info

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
_IN_USE = ("Game still has an active save session for this Living Universe world. "
           "Stop Game and wait for its save session to close before starting again. Keep both stores together.")
_MARKET_IN_USE = ("Market still has an active save session for this Living Universe world. "
                  "Stop Market and wait for its save session to close before starting again. Keep both stores together.")
_TABLES = ("npc_runtime_scopes","npc_runtime_scope_contents","npc_state_documents","npc_state_values")


def _need(ok):
    if not ok:
        raise ValueError(_MISSING)


def _identity(path, directory=False):
    info = entry_info(path)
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
    files = tuple(Path(str(path)+suffix) for suffix in ("-wal", "-shm", "-journal"))
    wal, shm, journal = markers = tuple(offline._maybe(f) for f in files)
    _need(not (wal and wal[2] or journal and journal[2]))
    if shm and shm[2]:
        _need(wal is not None and shm[2] == 32768)
        with offline._open(files[1], shm) as stream, path.open("rb") as database:
            offline.check_idle_index(stream.read(100), database.read(100))
    _need(before == _identity(path) and markers == tuple(offline._maybe(f) for f in files))
    return before + (markers,)


def _clean_fingerprint(path, poll):
    """Bind the stopped Market contents without duplicating a multi-GB database."""
    poll()
    closed = _closed(path)
    folders = offline._parents(path)
    hashes = []
    for ext in ("", "-wal", "-shm", "-journal"):
        member = Path(str(path) + ext)
        stamp = offline._maybe(member)
        if stamp is None:
            hashes.append(None)
        else:
            with offline._open(member, stamp) as source:
                hashes.append(offline._stream(source, stamp, None, poll))
    _need(_closed(path) == closed and folders == offline._parents(path))
    return closed + ((folders, tuple(hashes)),)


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
def _read(path, required, *, private=None, poll=None):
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
        identity = 0x45564744 if required == _TABLES else 0
        if private is not None:
            page_size, committed, poll = private
        elif poll is None:
            poll = offline.budget(None)
        db.set_progress_handler(lambda: poll() or 0, 10000)
        tables = _policy_tables(db, required)
        if private is not None:
            offline.verify_private(db, path, page_size, committed, tables, poll, app_id=identity)
        else:
            _need(db.execute("PRAGMA application_id").fetchone() == (identity,))
            for table in tables:
                poll()
                _need(db.execute("PRAGMA quick_check('" + table + "')").fetchone() == ("ok",))
        remaining = 2000

        def progress():
            nonlocal remaining
            remaining -= 1
            poll()
            return int(remaining <= 0)

        db.set_progress_handler(progress, 10000)
        allowed = (*required, "sqlite_master", "_persistence_owners")
        db.set_authorizer(lambda op,table,col,schema,via:
            sqlite3.SQLITE_OK if via is None and (op==sqlite3.SQLITE_SELECT or (
                op==sqlite3.SQLITE_READ and schema=="main" and table in allowed))
            else sqlite3.SQLITE_DENY)
        # Inspect the committed owner record, including releases in the WAL.
        if "_persistence_owners" in tables:
            if db.execute("SELECT active FROM main._persistence_owners "
                          "WHERE active=1 AND lease_expires_at>? LIMIT 1", (int(time()*1000),)).fetchone():
                raise ValueError(_IN_USE if required == _TABLES else _MARKET_IN_USE)
        yield db
    if private is None:
        _need(initial == _closed(path))


def _unique(items):
    result = {}
    for key,value in items:
        _need(key not in result)
        result[key] = value
    return result


def _seed(book, private=None, *, poll=None):
    with _read(book, ("manifest","seed_stock","seed_buy_orders"), private=private, poll=poll) as db:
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


_STAGE = ContextVar("lu_review_stage", default="configuration")


def _verify(root, game_rel, market_rel, config, previous, market_owned, shared, cancelled=None):
    with ExitStack() as review:
        if config is not None:
            if not market_owned:
                _STAGE.set("Market file access")
                book, _ = _plain(root, market_rel)
                review.enter_context(offline.stopped_store(book))
            if shared:
                _STAGE.set("Game file access")
                game, _ = _plain(root, game_rel)
                review.enter_context(offline.stopped_store(game))
        _STAGE.set("Market identity and seed")
        return _verify_pair(root, game_rel, market_rel, config, previous, market_owned, shared, cancelled)


def _verify_pair(root, game_rel, market_rel, config, previous, market_owned, shared, cancelled):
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
    elif legacy or (config is not None and (log := offline._maybe(Path(str(book)+"-wal"))) and log[2]):
        poll=offline.budget(cancelled)
        with offline.snapshot(book, poll, app_id=0) as (clone, family, page_size, committed):
            _need(family[1][0][:4]==book_stamp[:4])
            other, signature = _seed(clone,(page_size,committed,poll))
        book_stamp += ("snapshot", family)
    else:
        poll = offline.budget(cancelled)
        poll.include_files(book_stamp[2], 0)
        closed = _clean_fingerprint(book, poll)
        _need(closed[:5] == book_stamp)
        other, signature = _seed(book, poll=poll)
        _need(_clean_fingerprint(book, poll) == closed)
        book_stamp = closed
    _STAGE.set("Game snapshot and economy")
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
    _STAGE.set("Market stability")
    if not market_owned:
        if _private_market(book_stamp):
            _need(tuple(offline._maybe(Path(str(book)+ext)) for ext in ("", "-wal", "-shm", "-journal"))
                  == book_stamp[-1][1])
        else:
            _need(_closed(book) == book_stamp[:6])
    return Checked(roots,bound,book_stamp,other,outcome,signature,cancelled)


def _private_market(stamp):
    # A private copy binds the entire file family and its content hashes.
    # A clean immutable read binds the family directly with no scratch copy.
    return len(stamp) == 7 and stamp[-2] == "snapshot"


def before_market(root, checked):
    """Always reread the stopped database. File timestamps cannot grant approval."""
    fresh = check_native(root, previous=checked)
    if fresh != checked:
        raise ValueError(_MISSING)
    return fresh


def _guard(operation, *, native=False, market_path=None):
    marker = _STAGE.set("configuration")
    try:
        return operation()
    except offline.SnapshotTimeout:
        name = "Game" if _STAGE.get().startswith("Game") else "Market"
        logging.getLogger(__name__).warning("LU %s database verification timed out at %s", name, _STAGE.get())
        raise ValueError(f"Checking the Living Universe {name} database took too long. "
                         "Keep Game and Market stopped and retry when the drive is less busy. "
                         "Keep all database files together.") from None
    except offline.StoreInUse:
        name = "Game" if _STAGE.get().startswith("Game") else "Market"
        raise ValueError(f"The Living Universe {name} database is open in another process or launcher task. "
                         "Stop Game and Market, close any database viewer and try again. "
                         "Keep all database files together.") from None
    except (OSError,ValueError,TypeError,AttributeError,RecursionError,OverflowError,sqlite3.Error) as error:
        # Report known relative paths only. OS errors and custom database
        # locations can include private usernames or other configuration.
        stage = _STAGE.get()
        location = ""
        if native:
            if stage.startswith("Game"):
                location = _GAME
            elif stage.startswith("Market"):
                location = (_DEFAULT_BOOK.as_posix() if market_path and market_path() == _DEFAULT_BOOK
                            else "the database set by market-server.local.toml [storage] database_path")
            else:
                location = _MARKET + "/config/market-server.local.toml"
        detail = ""
        if isinstance(error, FileNotFoundError):
            detail = "A required file or folder was not found."
        elif isinstance(error, PermissionError):
            detail = "Access was denied."
        elif isinstance(error, tomllib.TOMLDecodeError):
            detail = "The Market configuration is not valid TOML."
        logging.getLogger(__name__).warning("LU pair review stopped at %s (%s) %s %s",
                                            stage, type(error).__name__, location, detail)
        if error.args in ((_HOLD,), (_IN_USE,), (_MARKET_IN_USE,)):
            raise ValueError(error.args[0]) from None
        if stage.startswith("Market"):
            hint = " Check the selected Market database and its -wal, -shm and -journal files. Do not delete them."
        elif stage.startswith("Game"):
            hint = " Check gamestore.sqlite and its -wal, -shm and -journal files. Do not delete them."
        else:
            hint = " Check the Market database location in the selected server configuration."
        if native:
            hint = f" Check {location}. {detail}".rstrip()
            if stage.startswith(("Game", "Market")):
                hint += " Keep the -wal, -shm and -journal files in place."
        raise ValueError(_MISSING + hint) from None
    finally:
        _STAGE.reset(marker)


def inspect_stopped_volume(root):
    """External QA only. Caller attests read-only mount, volume identity and quiescence."""
    return _guard(lambda:_verify(Path(root),Path("gameStore/gamestore.sqlite"),Path("market/market.sqlite"),
                                 None,None,False,True)).economy


def check_native(root, *, previous=None, market_owned=False, cancelled=None):
    if cancelled is None and previous is not None:
        cancelled = previous.cancelled
    from .evejs_compatibility import SHARED_STORE_EVEJS_VERSIONS, installed_evejs_version
    root=Path(root)
    selected=None
    def check():
        nonlocal selected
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
        _STAGE.set("configuration recheck")
        _need(offline.read_config(path)==(checked_cfg,data) and installed_evejs_version(root)==version)
        _need(cancelled is None or not cancelled())
        return result
    return _guard(check, native=True, market_path=lambda: selected)


# A worker may refresh its own snapshot once, around the managed Windows sync.
# No approval lives on the window, in user settings or across separate starts.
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
    if _private_market(state[1].book):
        # _seed already read the required manifest from the checked WAL
        # snapshot. An immutable connection here would see stale main pages.
        return None
    return original+"&immutable=1"


def _topology(book, checked):
    if _private_market(checked.book):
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


def _same_game_after_build(before, after):
    """The Windows Market build probes Game SQLite and can touch SHM's mtime.

    Only the managed build gets this exception. Both reads independently
    verified every page and the WAL. Keep all four content hashes, file IDs,
    parent IDs, lengths, creation times and permissions bound.
    """
    if before == after:
        return True
    if len(before) != 6 or before[:5] != after[:5] or len(after) != 6:
        return False
    folders, markers, hashes = before[-1]
    new_folders, current, new_hashes = after[-1]
    if (folders != new_folders or hashes != new_hashes or markers[:2] != current[:2]
            or markers[3:] != current[3:] or not markers[2] or not current[2]):
        return False
    left, right = markers[2], current[2]
    return left[:3] == right[:3] and left[4:] == right[4:]


def managed_sync_complete(root):
    state = _PREPARATION.get()
    if not state or state[0] != Path(root) or state[2]:
        raise ValueError(_MISSING)
    old = state[1]
    fresh = check_native(root, cancelled=old.cancelled)
    if (fresh.roots != old.roots or fresh.book[:2] != old.book[:2]
            or not _same_game_after_build(old.game, fresh.game)
            or fresh.roots[1] != _DEFAULT_BOOK or fresh.seed_identity != old.seed_identity
            or fresh.other_seed != old.other_seed or fresh.economy != old.economy):
        raise ValueError(_MISSING)
    _guard(lambda:_topology(Path(root)/_DEFAULT_BOOK,fresh))
    _PREPARATION.set((state[0],fresh,True))
