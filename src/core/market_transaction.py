"""Rebuild one stopped stock Market. Game is backed up and is never writable here."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from uuid import uuid4

from . import market_engine as engine
from . import market_fork as fork
from . import market_rebuild as builder
from . import new_playthrough as factory
from . import pilot_transaction as tx
from .market_engine import require
from .mod_lifecycle_lock import acquire_mod_lifecycle_lease, pause_docker_offline_exports
from .save_migration_storage import bundle_inventory, plain


def area():
    from .. import config
    return plain(config.CONFIG_DIR / "market-rebuilds")


def pending():
    return os.path.lexists(area() / "pending.json")


def _layout(entry, identity):
    from .. import config
    path = area()
    root = Path(identity["root"])
    require(not path.is_relative_to(root) and not root.is_relative_to(path),
            "Use separate launcher and playthrough folders.")
    require(not fork.pending(entry["settings"], config.CONFIG_DIR),
            "Restore the pending Market before starting a rebuild.")
    path.mkdir(mode=0o700, exist_ok=True)
    return factory._directory(path)


@contextmanager
def _locked(entry):
    settings = entry["settings"]
    identity = fork._identity(settings)
    root = Path(identity["root"])
    require(not tx.pending(), "Recover the interrupted pilot move first.")
    _layout(entry, identity)
    with acquire_mod_lifecycle_lease(root), pause_docker_offline_exports(root):
        _stock_mods(root)
        if identity["backend"] == "docker_compose":
            from .pilot_docker_store import PilotDockerStore
            store = PilotDockerStore(root,settings)
        else:
            store = tx.Native(root,settings)
            require(store.paths["market"] == root / "externalservices/market-server/data/generated/market.sqlite"
                    and store.paths["game"] == root / "_local/gameStore/gamestore.sqlite",
                    "Rebuild requires the stock Game and Market locations.")
        require(fork._identity(settings) == identity)
        store.storage.require_offline()
        yield store,identity


def _stock_mods(root):
    # server_mode is a legacy launcher fallback. New clean profiles default to "modded".
    from .mod_manifest import scan_mods
    from .mod_activation_state import read_mod_activation_state
    for folder in (root/"mods",root/"server/mods"):
        if os.path.lexists(folder):
            factory._directory(folder)
    require(not any(m.active or not m.valid or m.error or m.descriptor_error for m in scan_mods(root)),
            "Disable active mods and resolve invalid mod registrations before rebuilding a stock Market.")
    require(not read_mod_activation_state(root).intents,
            "Complete pending mod activation and restart checks first.")


def _inspect(folder, identity, inventory):
    tx.validate(inventory)
    require(bundle_inventory(folder,tx.KEYS) == inventory, "The paired backup has changed.")
    cursor = engine.game_status(folder/"game",identity["version"],False)
    require(cursor == 0, "Previous Market events are recorded in Game. Rebuilding would break settlement.")
    with engine.read(folder/"game") as db:
        require(not db.execute("SELECT 1 FROM market_event_cursors WHERE event_id IS NOT 0 LIMIT 1").fetchone(),
                "Game still tracks previous Market events. Rebuilding is unavailable.")
    ddl = fork._definitions(identity)
    with engine.read(folder/"market") as db:
        for table in ("market_orders","market_order_events","market_fill_receipts"):
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name=?", (table,)).fetchone():
                require(not db.execute("SELECT 1 FROM "+table+" LIMIT 1").fetchone(),
                        "This Market contains player orders, events or fill receipts. Settle open trades first. "
                        "A retained order history also blocks rebuilding to protect wallets and listed items.")
        require(not db.execute("SELECT 1 FROM sqlite_sequence WHERE seq IS NOT 0 LIMIT 1").fetchone(),
                "Previous Market activity prevents safe reuse of the order or event sequence.")
        stats, _ = engine.inspect_market(db,ddl,cursor)
    return stats


@dataclass(frozen=True)
class Review:
    key: str
    version: str
    preset: str
    sells: int
    buys: int
    history: int


def _review(entry,identity,store,preset,inventory,stats):
    require(type(preset) is str and preset in builder.PRESETS, "Select an official preset.")
    builder._sources(identity)
    key = tx.signature([entry["id"],entry["name"],identity,store.identity,preset,inventory,stats])
    return Review(key,identity["version"],preset,*(stats[k] for k in engine.COUNT[:3]))


def review(entry,preset):
    require(not pending(), "Restart the launcher to recover the interrupted Market rebuild.")
    with _locked(entry) as (store,identity), tempfile.TemporaryDirectory(dir=area()) as tmp:
        folder = Path(tmp)
        inventory = store.capture(folder)
        stats = _inspect(folder,identity,inventory)
        return _review(entry,identity,store,preset,inventory,stats)


def _docker_replace(store, source, before, after):
    from .pilot_docker_store import _stream
    from .save_migration_storage import _mount_string
    storage = store.storage
    volume = storage.mounts[0].source
    request = dict(operation="replace",expected=before,incoming=after,size=engine.ordinary(source).st_size)
    args = (store._runner.executable,"--host",store._endpoint,"run","--rm","-i","--pull","never",
            "--network","none","--read-only","--cap-drop","ALL","--security-opt","no-new-privileges",
            "--label","evejs.market-rebuild="+storage.project,"--user","node",
            "--mount",_mount_string("volume",volume,"/var/lib/evejs",read_only=True),
            "--mount",_mount_string("volume",volume,"/market-write")+",volume-subpath=market",
            "--workdir","/","--entrypoint","/usr/bin/python3",storage.node,
            "-I","-B","-S","-c",_WORKER,json.dumps(request,separators=(",",":")))
    store.require_offline()
    with source.open("rb") as stream:
        require(os.path.samestat(engine.ordinary(source),os.fstat(stream.fileno())))
        require(_stream(args,storage.root,source=stream)==0, "Docker could not replace the stopped Market.")


def _replace(store,source,before,after):
    tx.validate(before)
    tx.validate(after)
    require(after == {**before,"market":tx.file_digest(source)} and before["market"] != after["market"],
            "Replacement must change only the Market.")
    require(store.inventory()==before, "Game or Market changed before replacement.")
    if store.storage.runner:
        _docker_replace(store,source,before,after)
    else:
        path = store.paths["market"]
        initial = engine.stamp(path)
        original = engine.ordinary(path)
        tmp = path.with_name(".market-"+uuid4().hex)
        try:
            tx.checked_copy(source,tmp)
            staged = engine.ordinary(tmp)
            if os.name!="nt":
                require((original.st_uid,original.st_gid)==(staged.st_uid,staged.st_gid)
                        and not original.st_mode & 0o7000, "Unexpected Market ownership or permissions.")
            os.chmod(tmp,stat.S_IMODE(original.st_mode))
            require(tx.file_digest(tmp)==after["market"], "The incoming Market changed.")
            require(store.inventory()==before and engine.stamp(path)==initial
                    and os.path.samestat(staged,engine.ordinary(tmp)), "Game or Market changed during staging.")
            store.storage.require_offline()
            os.replace(tmp,path)
            tx.sync_dir(path.parent)
        finally:
            if "staged" in locals() and os.path.lexists(tmp) and os.path.samestat(staged,engine.ordinary(tmp)):
                tmp.unlink()
    require(store.inventory()==after, "The installed Game and Market could not be verified.")


def _journal():
    data = json.loads(factory._read(area()/"pending.json",4096))
    token = data["token"]
    require(type(token) is str and re.fullmatch("[a-f0-9]{32}",token), "Invalid Market recovery ID.")
    base = factory._directory(area()/token)
    record = json.loads(factory._read(base/"transaction.json",16384))
    require(record["token"] == token and record["schema"]==1 and tx.signature(record)==data["signature"],
            "Market recovery evidence changed. Keep this installation stopped.")
    return base,record


def _finish(base,record,state):
    require(_journal()==(base,record))
    tx.write_record(base/"status.json",dict(state=state))
    (area()/"pending.json").unlink()
    tx.sync_dir(area())


def _rollback(store,identity,base,record):
    require(_journal()==(base,record))
    require(identity==record["identity"] and store.identity==record["storage"],
            "Market recovery requires the original installation and storage.")
    before,after = record["before"],record["after"]
    tx.validate(after)
    require(after=={**before,"market":after["market"]})
    _inspect(base,identity,before)
    current = store.inventory()
    require(current in (before,after), "Game or Market changed. Recovery stopped to protect new progress.")
    if current!=before:
        _replace(store,base/"market",after,before)
    require(store.inventory()==before)
    _finish(base,record,"restored")


def recover(entries, *, confirmed=False):
    require(confirmed is True, "Confirm rollback from the paired backup.")
    base,record = _journal()
    found = [e for e in entries if e["id"]==record["profile"]]
    require(len(found)==1, "The original playthrough is unavailable.")
    with _locked(found[0]) as (store,identity):
        _rollback(store,identity,base,record)
    return base


def apply(entry,approved,*,confirmed=False,progress=lambda _:None,checkpoint=lambda _:None):
    require(confirmed is True and type(approved) is Review, "Review and confirm this rebuild first.")
    require(not pending(), "A Market rebuild needs recovery. Restart the launcher.")
    with _locked(entry) as (store,identity):
        progress("Verifying Game and Market backups…")
        with tempfile.TemporaryDirectory(dir=area(),prefix=".backup-") as tmp:
            snapshot = Path(tmp)
            before = store.capture(snapshot)
            stats = _inspect(snapshot,identity,before)
            preset = approved.preset
            require(approved == _review(entry,identity,store,preset,before,stats),
                    "The playthrough changed. Check the Market again.")
            progress("Building a new Market separately with official market-seed…")
            with tempfile.TemporaryDirectory(dir=area(),prefix=".generate-") as tmpout:
                staged = Path(tmpout)/"seed.sqlite"
                report = builder.generate(entry["settings"],staged,preset)
                require(builder._verify(staged,fork._definitions(identity),preset)["sha256"] == report["sha256"])
                after = {**before,"market":tx.file_digest(staged)}
                require(before!=after, "The official seed matches this Market exactly. Nothing changed.")
                progress("Rechecking the stopped playthrough and backup…")
                require(_inspect(snapshot,identity,before)==stats)
                _stock_mods(Path(identity["root"]))
                require(not pending() and not tx.pending() and fork._identity(entry["settings"])==identity
                        and store.inventory()==before, "Game or Market changed while building. Review again.")
                token = uuid4().hex
                base = area()/token
                record = dict(schema=1,token=token,profile=entry["id"],identity=identity,
                              storage=store.identity,before=before,after=after,preset=preset)
                tx.write_record(snapshot/"transaction.json",record)
                factory._publish(snapshot,base)
                tx.sync_dir(area())
                # No-overwrite intent. A simultaneous operation cannot replace an existing journal.
                journal = base/"intent.json"
                tx.write_record(journal,dict(token=token,signature=tx.signature(record)))
                factory._publish(journal,area()/"pending.json")
                tx.sync_dir(area())
                try:
                    checkpoint("armed")
                    require(_journal()==(base,record) and bundle_inventory(base,tx.KEYS)==before)
                    progress("Replacing only the Market and checking both files…")
                    _replace(store,staged,before,after)
                    checkpoint("published")
                    require(store.inventory()==after and bundle_inventory(base,tx.KEYS)==before)
                    _finish(base,record,"verified")
                except Exception as exc:
                    try:
                        _rollback(store,identity,base,record)
                    except Exception as recovery:
                        raise ValueError(f"Keep services stopped. Restart for Market recovery. Backup\n{base}\n{recovery}") from exc
                    raise ValueError(f"Rebuild stopped. The original Game and Market were verified.\n{base}\n{exc}") from exc
                return dict(backup=str(base),report=report)


_WORKER = '"""Embedded via overlay.py. Runs isolated as the stock image\'s Python interpreter."""\nimport hashlib\nimport json\nimport os\nfrom pathlib import Path\nimport stat\nimport sys\nimport tempfile\n\n\ndef check(ok):\n    if not ok:\n        raise ValueError()\n\n\ndef verified(path):\n    info = path.lstat()\n    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)\n    return info\n\n\ndef fingerprint(path, dest=None):\n    info = verified(path)\n    digest = hashlib.sha256(json.dumps(["", "file", info.st_size], separators=(",", ":")).encode())\n    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as source:\n        opened = os.fstat(source.fileno())\n        check(os.path.samestat(info, opened) and opened.st_size == info.st_size)\n        while data := source.read(1024 * 1024):\n            digest.update(data)\n            if dest is not None:\n                check(dest.write(data) == len(data))\n        now = os.fstat(source.fileno())\n        check(opened.st_size == now.st_size and opened.st_mtime_ns == now.st_mtime_ns\n              and opened.st_ctime_ns == now.st_ctime_ns and os.path.samestat(now, verified(path)))\n    return digest.hexdigest()\n\n\ndef sync_directory(path):\n    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)\n    try:\n        os.fsync(fd)\n    finally:\n        os.close(fd)\n\n\ndef readonly(path):\n    return bool(os.statvfs(path).f_flag & os.ST_RDONLY)\n\n\ndef execute(request):\n    data = Path("/var/lib/evejs")\n    game = data / "gameStore"\n    market = data / "market"\n    writable = Path("/market-write")\n    check(readonly(data))\n    for directory in (data, game, market, game / "data"):\n        check(stat.S_ISDIR(directory.lstat().st_mode))\n    files = {key + suffix: db.parent / (db.name + suffix)\n             for key, db in (("game", game / "gamestore.sqlite"), ("market", market / "market.sqlite"))\n             for suffix in ("", "-wal", "-shm", "-journal")}\n\n    def inventory():\n        result = {}\n        for key, path in files.items():\n            try:\n                path.lstat()\n            except FileNotFoundError:\n                check("-" in key)\n                result[key] = None\n            else:\n                result[key] = fingerprint(path)\n        return result\n\n    if request["operation"] == "capture":\n        name = request["member"]\n        check(fingerprint(files[name], sys.stdout.buffer) == request["digest"])\n        sys.stdout.buffer.flush()\n        return None\n    before = inventory()\n    if request["operation"] == "inventory":\n        return before\n\n    after = request["incoming"]\n    check(request["operation"] == "replace" and request["expected"] == before)\n    check(all(before[k] is None for k in before if "-" in k))\n    check(after == {**before, "market": after["market"]})\n    check(not readonly(writable))\n    check(stat.S_ISDIR(writable.lstat().st_mode) and writable.samefile(market))\n    live = writable / "market.sqlite"\n    original = verified(live)\n    check(os.path.samestat(original, verified(files["market"])))\n    check(original.st_uid == os.getuid() != 0 and original.st_gid == os.getgid()\n          and stat.S_IMODE(original.st_mode) & ~0o666 == 0 and original.st_mode & 0o600 == 0o600)\n    fd, name = tempfile.mkstemp(prefix=".market-", dir=writable)\n    temp = Path(name)\n    staged = os.fstat(fd)\n    published = False\n    try:\n        with os.fdopen(fd, "wb") as target:\n            remaining = request["size"]\n            while remaining:\n                data = sys.stdin.buffer.read(min(remaining, 1024 * 1024))\n                check(data and target.write(data) == len(data))\n                remaining -= len(data)\n            check(not sys.stdin.buffer.read(1))\n            target.flush()\n            os.fchmod(fd, stat.S_IMODE(original.st_mode))\n            os.fsync(fd)\n        check(fingerprint(temp) == after["market"])\n        check(inventory() == before)\n        check(os.path.samestat(original, verified(live)) and os.path.samestat(staged, verified(temp)))\n        check(verified(temp).st_gid == original.st_gid)\n        # One same-directory replacement. Never move the original aside or delete its companions.\n        os.replace(temp, live)\n        published = True\n        sync_directory(writable)\n        check(inventory() == after)\n        return after\n    finally:\n        if not published and os.path.samestat(staged, verified(temp)):\n            temp.unlink()\n\n\ntry:\n    result = execute(json.loads(sys.argv[1]) if len(sys.argv) > 1 else json.load(sys.stdin))\nexcept Exception:\n    sys.exit(1)\nif result is not None:\n    print(json.dumps(result, separators=(",", ":")))\n'
