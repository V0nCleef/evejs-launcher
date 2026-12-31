"""Two stopped worlds. Review detached copies, then revalidate on explicit consent."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from uuid import uuid4
from contextlib import contextmanager, ExitStack, closing
from dataclasses import dataclass

from .mod_lifecycle_lock import acquire_mod_lifecycle_lease
from .mod_evejs_compatibility import installed_evejs_version
from .save_migration_storage import plain, bundle_inventory, resolve_storage, SaveMigrationError

VERSIONS = frozenset(("261126.2", "261130.2"))
KEYS = tuple(k+s for k in ("game", "market") for s in ("", "-wal", "-shm", "-journal"))


def need(test, message):
    if not test:
        raise SaveMigrationError(message)


def signature(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def sync_dir(folder):
    if os.name == 'posix':
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def write_record(path, data):
    tmp = path.with_name(uuid4().hex+".tmp")
    with tmp.open("xb") as f:
        f.write(json.dumps(data, sort_keys=True).encode())
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    sync_dir(path.parent)


def checked_copy(src, dst):
    plain(src)
    plain(dst)
    before = src.lstat()
    need(src.is_file() and before.st_nlink == 1, "Save file is not independent.")
    with src.open("rb") as a, dst.open("xb") as b:
        need(os.path.samestat(before, os.fstat(a.fileno())), "Save changed during backup.")
        shutil.copyfileobj(a, b, 1024*1024)
        b.flush()
        os.fsync(b.fileno())
    info = src.lstat()
    need(os.path.samestat(before,info) and (info.st_size,info.st_mtime_ns)==(before.st_size,before.st_mtime_ns),
         "Save changed during backup.")


def file_digest(path):
    if not os.path.lexists(path):
        return None
    plain(path)
    st = path.lstat()
    need(path.is_file() and st.st_nlink == 1, "A database is linked or redirected.")
    h = hashlib.sha256(json.dumps(["", "file", st.st_size],separators=(",",":")).encode())
    with path.open('rb') as f:
        need(os.path.samestat(st,os.fstat(f.fileno())), "Database changed while reading.")
        for block in iter(lambda:f.read(1024*1024),b''):
            h.update(block)
    end = path.lstat()
    need(os.path.samestat(st,end) and (st.st_size,st.st_mtime_ns)==(end.st_size,end.st_mtime_ns),
         "Database changed while reading.")
    return h.hexdigest()


class Native:
    def __init__(self,root,settings):
        self.storage = resolve_storage(root, settings)
        self.paths = {k:self.storage.files[k] for k in KEYS}
        self.identity = signature({k:str(v) for k,v in self.paths.items()})

    def inventory(self):
        self.storage.require_offline()
        return {k:file_digest(p) for k,p in self.paths.items()}

    def capture(self,bundle):
        start = self.inventory()
        validate(start)
        for k in ('game','market'):
            checked_copy(self.paths[k],bundle/k)
        sync_dir(bundle)
        need(start == bundle_inventory(bundle,KEYS) == self.inventory(), "Save changed during capture.")
        return start

    def replace(self,bundle,*,expected,incoming):
        validate(expected)
        validate(incoming)
        need(all(expected[k]==incoming[k] for k in KEYS if k!='game'), "Only the game save may change.")
        path = self.paths['game']
        tmp = path.with_name('.pilot-'+uuid4().hex)
        try:
            checked_copy(bundle/'game',tmp)
            need(file_digest(tmp)==incoming['game'], "Transfer copy failed verification.")
            os.chmod(tmp,path.stat().st_mode & 0o777)
            need(self.inventory()==expected, "Save changed before installation.")
            os.replace(tmp, path)
            sync_dir(path.parent)
        finally:
            if tmp.exists():
                tmp.unlink()
        actual = self.inventory()
        need(actual==incoming, "Installed game failed verification.")
        return actual


def validate(inv):
    need(set(inv)==set(KEYS) and inv['game'] and inv['market'],
         "Start Game and Market in each playthrough once, then stop both cleanly.")
    need(all(inv[k] is None for k in KEYS if '-' in k),
         "A database has a pending journal. Close clients, then start and stop both services cleanly. Do not remove any files.")


def database_ok(path):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        need(db.execute("PRAGMA quick_check").fetchall()==[('ok',)] and db.execute("PRAGMA foreign_key_check").fetchone() is None,
             "A save failed its integrity checks.")
        tables={x[0] for x in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if '_persistence_outbox' in tables:
            need(not db.execute("SELECT 1 FROM _persistence_outbox WHERE state IS NOT 'applied' LIMIT 1").fetchone(),"Game has pending writes.")
        if '_persistence_owners' in tables:
            need(not db.execute("SELECT 1 FROM _persistence_owners WHERE active<>0 LIMIT 1").fetchone(),"A writer still owns this database.")
        if 'store_writer_leases' in tables:
            need(not db.execute("SELECT 1 FROM store_writer_leases WHERE active<>0 LIMIT 1").fetchone(),"Market has not released this database.")


@contextmanager
def pair(left,right):
    need(left['id']!=right['id'],"Choose two different playthroughs.")
    with locked_worlds(left,right) as result:
        yield result


@contextmanager
def locked_worlds(*entries, template=False):
    from . import market_transaction
    need(not market_transaction.pending(),"Restart the launcher to recover the interrupted Market rebuild.")
    need(len(entries) in (1,2),"Choose a playthrough.")
    roots = tuple(plain(Path(e['settings']['evejs_root'])) for e in entries)
    need(all(r.is_dir() for r in roots),"Check the playthrough's EveJS folder.")
    if len(roots)==2:
        a,b=roots
        need(not a.samefile(b) and not a.is_relative_to(b) and not b.is_relative_to(a),
             "Use separate, non-nested installations.")
    with ExitStack() as locks:
        for root in sorted(roots):
            locks.enter_context(acquire_mod_lifecycle_lease(root))
        stores=[]
        identities=[]
        versions=[]
        for e,root in zip(entries,roots):
            s=e['settings']
            from .edition_saves import require_stock, living
            lu_template = template and len(entries) == 1 and living(s)
            if lu_template:
                from .lu_compatibility import supported
                from .lu_world_update import read_world_version
                stamp=read_world_version(root)
                need(s.get("installation_kind")=="living_universe" and
                     supported(stamp.evejs, stamp.world_data_level) and stamp.lu,
                     "Use a registered Living Universe release with a matching EveJS version and world level.")
            else:
                require_stock(s)
            v=installed_evejs_version(root)
            need(v == stamp.evejs if lu_template else v in VERSIONS,
                 f"{e['name']} • EveJS {v or 'unknown'} has no verified pilot transfer adapter.")
            if s.get('runtime_backend')=='docker_compose':
                need(s.get('docker_control_policy')=='managed',"Connect-only installations cannot receive or send pilots.")
                from .pilot_docker_store import PilotDockerStore
                store=PilotDockerStore(root,s)
            else:
                store=Native(root,s)
            store.storage.require_offline()
            st=root.stat()
            stores.append(store)
            versions.append(v)
            identities.append(signature([e['id'],str(root),st.st_dev,st.st_ino,v,store.identity,s.get("runtime_backend")]))
        if len(stores)==2:
            need(not stores[0].storage.shares_save_storage(stores[1].storage),"Both worlds use the same save storage.")
            need(not stores[0].storage.project or stores[0].storage.project!=stores[1].storage.project,"Use separate Compose projects.")
        yield stores,identities,versions


@dataclass(frozen=True)
class Review:
    key:str
    details:tuple
    versions:tuple
    move:bool


def area():
    from .. import config
    return plain(config.CONFIG_DIR / 'pilot-transfers')


def pending():
    return os.path.lexists(area()/'pending.json')


def recovery_required():
    from . import market_transaction
    return pending() or market_transaction.pending()


def revert(stores,record,base):
    # Recover the source first. Never remove the new pilot if its source cannot be restored.
    before,after=record['before'],record['after']
    actual=[s.inventory() for s in stores]
    for i,inv in enumerate(actual):
        need(inv in (before[i],after[i]),"A playthrough changed. Automatic rollback stopped to protect new progress.")
        need(bundle_inventory(base/str(i),KEYS)==before[i],"A backup changed. Leave both worlds stopped.")
    for i,store in enumerate(stores):
        if actual[i]!=before[i]:
            store.replace(base/str(i),expected=after[i],incoming=before[i])
    need([s.inventory() for s in stores]==before,"Rollback could not be verified.")
    write_record(base/'status.json',{'state':'restored'})
    (area()/'pending.json').unlink()
    sync_dir(area())


def recover(entries):
    data=json.loads(plain(area()/'pending.json').read_bytes())
    token=data['token']
    need(isinstance(token,str) and len(token)==32 and all(c in '0123456789abcdef' for c in token),"Invalid transfer record.")
    base=plain(area()/token)
    record=json.loads(plain(base/'transaction.json').read_bytes())
    need(signature(record)==data['record'] and record['token']==token,"Transfer evidence changed.")
    worlds=[next(e for e in entries if e['id']==key) for key in record['worlds']]
    if record.get('kind')=='hangar':
        from .pilot_hangar_store import recover as recover_hangar
        return recover_hangar(worlds,base,record)
    with pair(*worlds) as (stores,ids,_):
        need(ids==record['identities'],"The original worlds must be selected for recovery.")
        if [s.inventory() for s in stores]==record['after']:
            write_record(base/'status.json',{'state':'verified'})
            (area()/'pending.json').unlink()
            sync_dir(area())
            return 'verified'
        revert(stores,record,base)
        return 'restored'


def process(left,right,pilots,*,move=True,approved=None,progress=lambda _:None,checkpoint=lambda _:None):
    from .pilot_mapping import transfer, resolve_account
    need(pilots and len({p.char_id for p in pilots})==len(pilots), "Select distinct pilots.")
    need(not pending(),"A previous transfer requires recovery. Restart the launcher.")
    progress("Checking that both installations are stopped…")
    with pair(left,right) as (stores,ids,versions):
        parent=area()
        parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent,prefix='review-') as name:
            folder=Path(name)
            old=[folder/str(i) for i in range(2)]
            new=[folder/('stage'+str(i)) for i in range(2)]
            before=[]
            progress("Backing up and verifying the playthrough and market…")
            for store,original,working in zip(stores,old,new):
                original.mkdir(mode=0o700)
                working.mkdir(mode=0o700)
                inv=store.capture(original)
                validate(inv)
                need(inv==bundle_inventory(original,KEYS),"Backup did not match the game and Market files.")
                database_ok(original/'game')
                database_ok(original/'market')
                checked_copy(original/'game',working/'game')
                before.append(inv)
            progress("Checking the game and market formats…")
            details=[]
            for pilot in pilots:
                try:
                    account,target=resolve_account(new[0]/'game',new[1]/'game',pilot.char_id)
                    need(account==pilot.account,"Selected pilot changed accounts.")
                    row=transfer(new[0]/'game',new[1]/'game',old[0]/'market',old[1]/'market',
                                 source_version=versions[0],target_version=versions[1],
                                 pilot_id=pilot.char_id,account_id=target,move=move)
                    need(row["name"]==pilot.name and row['pilot_id']==pilot.char_id,"The pilot identity changed.")
                    details.append(row)
                except (ValueError,RuntimeError,sqlite3.Error) as e:
                    raise SaveMigrationError(f"{pilot.name} • {versions[0]} → {versions[1]}\n{e}") from e
            after=[]
            for i,working in enumerate(new):
                database_ok(working/'game')
                changed=bundle_inventory(working,KEYS)
                inv=dict(before[i],game=changed['game'])
                need(all(not changed[k] for k in KEYS if k!='game'),"The prepared database is not closed.")
                validate(inv)
                need(bundle_inventory(old[i],KEYS)==before[i],"Backup files changed.")
                after.append(inv)
            need(after[1]!=before[1] and (after[0]!=before[0])==move,"Unexpected set of modified worlds.")
            key=signature([ids,before,details,move,versions])
            review=Review(key,tuple(details),tuple(versions),move)
            if approved is None:
                return review
            need(approved==review,"The selection or save changed. Review the pilots again.")
            need(not pending() and [s.inventory() for s in stores]==before,"Playthrough changed during review.")
            token=uuid4().hex
            base=parent/token
            base.mkdir(mode=0o700)
            for i,original in enumerate(old):
                os.replace(original,base/str(i))
            record=dict(token=token,worlds=[left['id'],right['id']],identities=ids,before=before,after=after)
            write_record(base/'transaction.json',record)
            sync_dir(parent)
            pointer=parent/'pending.json'
            with pointer.open('xb') as f:
                f.write(json.dumps(dict(token=token,record=signature(record))).encode())
                f.flush()
                os.fsync(f.fileno())
            sync_dir(parent)
            try:
                progress("Installing the verified save at the destination…")
                stores[1].replace(new[1],expected=before[1],incoming=after[1])
                checkpoint('destination')
                need(stores[1].inventory()==after[1],"Destination changed before source removal.")
                if move:
                    progress("Moving the verified pilots out of the source playthrough…")
                    stores[0].replace(new[0],expected=before[0],incoming=after[0])
                need([s.inventory() for s in stores]==after,"Final verification failed.")
                write_record(base/'status.json',{'state':'verified'})
            except Exception:
                revert(stores,record,base)
                raise
            pointer.unlink()
            sync_dir(parent)
            return base
