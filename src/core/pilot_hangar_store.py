"""Launcher-local pilot storage. The Game swap and the Hangar commit share a recovery marker."""
from __future__ import annotations
from contextlib import closing,contextmanager
from dataclasses import dataclass
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from uuid import uuid4

from . import pilot_transaction as tx
from .save_migration_storage import plain, bundle_inventory, SaveMigrationError
from .pilot_transaction import need,KEYS


def folder():
    from .. import config
    from .edition_saves import hangar_home
    return plain(hangar_home()/'character-hangar')


def _path(name):
    f=plain(folder()/name)
    if os.path.lexists(f):
        need(f.is_file() and f.lstat().st_nlink==1, "The Character Hangar file is linked or unavailable.")
    return f


def _key():
    key=_path('integrity.key')
    need(key.exists() and key.stat().st_size==32,"The Character Hangar key is missing or damaged. Restore the complete Hangar folder.")
    return key.read_bytes()


@contextmanager
def _catalog(*,write=False,create=False):
    path=_path('pilots.sqlite')
    if not path.exists():
        if not create:
            need(not _path('integrity.key').exists(),"The Character Hangar database is missing. Restore the Hangar folder.")
            yield None
            return
        folder().mkdir(mode=0o700,parents=True,exist_ok=True)
        with _path('integrity.key').open('xb') as f:
            f.write(os.urandom(32))
            f.flush()
            os.fsync(f.fileno())
        tx.sync_dir(folder())
    _key()
    for suffix in ('-wal','-shm','-journal'):
        _path(path.name+suffix)
    mode='rwc' if create else 'rw' if write else 'ro'
    with closing(sqlite3.connect(path.as_uri()+'?mode='+mode,uri=True,timeout=0.6)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        if write:
            need(db.execute('PRAGMA journal_mode').fetchone()==('delete',),'Unexpected Hangar journal mode.')
            db.execute('PRAGMA synchronous=FULL')
            db.execute('PRAGMA secure_delete=ON')
            db.execute('BEGIN IMMEDIATE')
            if create and not db.execute("SELECT 1 FROM sqlite_schema").fetchone():
                db.execute("CREATE TABLE slots (id TEXT PRIMARY KEY, detail TEXT NOT NULL, data BLOB NOT NULL, portrait BLOB NOT NULL, seal TEXT NOT NULL)")
                db.execute("CREATE TABLE transfers (id TEXT PRIMARY KEY, record TEXT NOT NULL)")
                db.commit()
                tx.sync_dir(folder())
                db.execute('BEGIN IMMEDIATE')
            need(db.execute('PRAGMA quick_check').fetchall()==[('ok',)],'The Hangar did not pass its storage check.')
        else:
            db.execute("PRAGMA query_only=ON")
        need(set(db.execute("SELECT type,name FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"))==
             {('table','slots'),('table','transfers')},'Unexpected Character Hangar schema.')
        yield db


def _seal(slot,detail,blob,photo):
    tag=tx.signature([slot,detail,sha256(blob).hexdigest(),sha256(photo).hexdigest()])
    return hmac.digest(_key(),tag.encode(),'sha256').hex()


def _get(db,slot):
    need(db is not None,"This pilot is no longer stored.")
    found=db.execute('SELECT detail,data,portrait,seal FROM slots WHERE id=?',(slot,)).fetchone()
    need(found is not None,"This pilot is no longer stored. Refresh the Character Hangar.")
    detail,blob,photo,seal=found
    need(hmac.compare_digest(seal,_seal(slot,detail,blob,photo)),"The stored pilot has changed. Restore the complete Hangar backup.")
    return json.loads(detail),blob,photo,seal


@dataclass(frozen=True)
class Stored:
    slot:str
    name:str
    char_id:int
    version:str
    origin:str
    ships:int
    items:int
    points:int
    cents:int
    portrait:bytes
    seal:str


def page(offset=0,limit=4,term=''):
    if tx.pending():raise SaveMigrationError('Restart the launcher to recover the interrupted move.')
    with _catalog() as db:
        if db is None:return (),0
        query=term.strip().casefold()
        count=0
        result=[]
        for slot,raw in db.execute('SELECT id,detail FROM slots ORDER BY rowid DESC'):
            d=json.loads(raw)
            if query not in (d['name']+' '+d['origin']).casefold():continue
            if offset<=count<offset+limit:
                d,_,photo,seal=_get(db,slot)
                result.append(Stored(slot,d['name'],d['pilot_id'],d['origin_version'],d['origin'],d['ships'],
                                     d['items'],d['skill_points'],d['wallet_cents'],photo,seal))
            count+=1
        return tuple(result),count


def _photos(entry,pilots):
    from .inventory_read import load_photos
    from PyQt6.QtCore import QBuffer,QIODevice
    result={}
    for cid,img in load_photos(entry,[p.char_id for p in pilots]).items():
        buffer=QBuffer()
        if buffer.open(QIODevice.OpenModeFlag.WriteOnly) and img.save(buffer,'PNG'):
            result[cid]=bytes(buffer.data())
    return result


def _ack(record):
    return hmac.digest(_key(),tx.signature(record).encode(),'sha256').hex()


def _resolve(db,store,backup,record):
    need(db is not None,"Keep the playthrough stopped. Restore the Character Hangar first.")
    ack=db.execute('SELECT record FROM transfers WHERE id=?',(record['token'],)).fetchone()
    if ack:
        need(hmac.compare_digest(ack[0],_ack(record)) and store.inventory()==record['after'][0],
             "The save or Hangar changed. Automatic recovery stopped.")
        for slot,expected in record['slots']:
            if record['storing']:
                need(_get(db,slot)[3]==expected,'A stored pilot changed after the interruption.')
            else:
                need(not db.execute('SELECT 1 FROM slots WHERE id=?',(slot,)).fetchone(),'The restored pilot still exists in storage.')
        tx.write_record(backup/'status.json',{'state':'verified'})
        (tx.area()/'pending.json').unlink()
        tx.sync_dir(tx.area())
        return 'verified'
    for slot,expected in record['slots']:
        if record['storing']:
            need(not db.execute('SELECT 1 FROM slots WHERE id=?',(slot,)).fetchone(),'An unexpected pilot occupies this slot.')
        else:
            need(_get(db,slot)[3]==expected,'The stored pilot changed during recovery.')
    if record['before'][0]['market']!=record['after'][0]['market']:
        from .copy_modes import rollback_pair
        rollback_pair(db,store,backup,record)
    else:
        tx.revert([store],record,backup)
    return 'restored'


def recover(entries,base,record):
    need(len(entries)==1,'Invalid Hangar recovery record.')
    with tx.locked_worlds(*entries,template=record.get('storing') is False) as (stores,ids,_), _catalog(write=True) as db:
        need(ids==record['identities'],"The original playthrough is needed to recover this transfer.")
        return _resolve(db,stores[0],base,record)


def _prepare(db,entry,pilots,storing,version,identity,work,market):
    from . import hangar_capsule as capsule
    rows=[]
    slots=[]
    photos=_photos(entry,pilots) if storing else {}
    batch=None
    if not storing and len(pilots)>1 and any(_get(db,p.slot)[0].get('orders_b64') for p in pilots):
        from .order_copy import begin_batch
        batch=begin_batch(work,market,version=version)
    for p in pilots:
        try:
            if storing:
                slot=tx.signature([identity,p.char_id])
                need(not db.execute('SELECT 1 FROM slots WHERE id=?',(slot,)).fetchone(),
                     'This pilot is already in the Character Hangar.')
                info,blob=capsule.store(work,market,version=version,pilot_id=p.char_id,account_id=p.account)
                detail=json.dumps(dict(info,origin=entry['name']),sort_keys=True)
                photo=photos.get(p.char_id,b'')
                seal=_seal(slot,detail,blob,photo)
                db.execute("INSERT INTO slots VALUES (?,?,?,?,?)",(slot,detail,blob,photo,seal))
                need(_get(db,slot)[1]==blob,'Stored pilot verification failed.')
            else:
                slot=p.slot
                d,blob,photo,seal=_get(db,slot)
                need(hmac.compare_digest(p.seal,seal) and d['origin_version']==p.version,'This stored pilot changed. Refresh and retry.')
                from .edition_saves import living
                lu=living(entry["settings"])
                if lu:
                    from . import pilot_template
                    need(type(d.get("redesign")) is bool and not d.get("orders_b64")
                         and d.get("origin")==("New appearance" if d["redesign"] else "Template"),
                         "For Living Universe, choose Use as template to create a new pilot with a unique ID. Orders stay in the original world.")
                    body=pilot_template._validated(blob)
                    need(all(view in ("characters","skills","walletAuthorityState","items")
                             for view,_,_ in body["rows"]), "Choose a fresh template without mail or orders.")
                info=capsule.restore(work,market,blob,version=version,lu_template=lu)
                if d.get('orders_b64'):
                    from .copy_modes import apply_orders
                    info['orders']=apply_orders(d,work,market,version,batch)
                db.execute("DELETE FROM slots WHERE id=?",(slot,))
            need(info['pilot_id']==p.char_id and info['name']==p.name,'The selected pilot changed.')
            rows.append(info)
            slots.append((slot,seal))
        except (ValueError,RuntimeError,sqlite3.Error) as exc:
            raise SaveMigrationError(f'{p.name} · EveJS {version}\n{exc}') from exc
    return rows,slots


def process(entry,pilots,*,storing,approved=None,progress=lambda _:None,checkpoint=lambda _:None):
    need(type(storing) is bool and pilots and len({p.char_id for p in pilots})==len(pilots),'Choose distinct pilots.')
    need(not tx.pending(),'Restart the launcher before moving another pilot.')
    progress('Checking playthrough and Character Hangar…')
    with tx.locked_worlds(entry,template=not storing) as (stores,ids,versions):
        store=stores[0]
        parent=tx.area()
        parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent,prefix='review-') as name:
            folder_path=Path(name)
            old=folder_path/'0'
            old.mkdir(mode=0o700)
            working=folder_path/'stage'
            working.mkdir(mode=0o700)
            progress('Verifying the stopped game and its Market…')
            before=store.capture(old)
            tx.validate(before)
            need(bundle_inventory(old,KEYS)==before,'The backup does not match this playthrough.')
            for k in ('game','market'):tx.database_ok(old/k)
            tx.checked_copy(old/'game',working/'game')
            progress('Checking ownership, ships, skills, wallet and open orders…')
            with _catalog(write=True,create=storing) as db:
                need(db is not None,'The Character Hangar is empty.')
                paired=not storing and any(_get(db,p.slot)[0].get('orders_b64') for p in pilots)
                if paired:
                    from .edition_saves import living
                    need(not living(entry["settings"]), "Living Universe accepts new templates without market orders only.")
                    from .market_transaction import _stock_mods
                    _stock_mods(Path(entry['settings']['evejs_root']))
                    tx.checked_copy(old/'market',working/'market')
                rows,slots=_prepare(db,entry,pilots,storing,versions[0],ids[0],working/'game',(working if paired else old)/'market')
                if paired:tx.database_ok(working/'market')
                tx.database_ok(working/'game')
                staged=bundle_inventory(working,KEYS)
                need(all(not staged[k] for k in KEYS if k not in ('game','market')) and bool(staged['market'])==paired,'A staged save is still open.')
                need(bundle_inventory(old,KEYS)==before,'Backup changed during review.')
                after=dict(before,game=staged['game'],market=staged['market'] if paired else before['market'])
                tx.validate(after)
                need(after!=before,'The prepared save did not change.')
                review=tx.Review(tx.signature([storing,ids,before,rows,slots]),tuple(rows),tuple(versions),True)
                if approved is None:return review
                need(review==approved,'Save or Hangar contents changed. Review again.')
                need(not tx.pending() and store.inventory()==before,'Save changed after review.')
                token=uuid4().hex
                base=parent/token
                base.mkdir(mode=0o700)
                os.replace(old,base/'0')
                rec=dict(kind='hangar',storing=storing,slots=slots,token=token,worlds=[entry['id']],
                         identities=ids,before=[before],after=[after])
                tx.write_record(base/'transaction.json',rec)
                tx.sync_dir(parent)
                with (parent/'pending.json').open('xb') as stream:
                    stream.write(json.dumps(dict(token=token,record=tx.signature(rec))).encode())
                    stream.flush()
                    os.fsync(stream.fileno())
                tx.sync_dir(parent)
                try:
                    progress('Applying the reviewed move…')
                    db.execute('INSERT INTO transfers VALUES (?,?)',(token,_ack(rec)))
                    from .copy_modes import publish_pair
                    if paired:_stock_mods(Path(entry['settings']['evejs_root']))
                    publish_pair(store,working,before,after,checkpoint)
                    need(store.inventory()==after,'The playthrough changed during the move.')
                    db.commit()
                    checkpoint('hangar')
                except Exception:
                    db.rollback()
                    if _resolve(db,store,base,rec)!='verified':raise
                else:
                    _resolve(db,store,base,rec)
                return base
