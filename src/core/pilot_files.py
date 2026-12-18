"""Portable pilot copies. Imports only append new slots to the launcher Hangar."""
from dataclasses import dataclass
import hmac
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import hangar_capsule as capsule, hangar_copy, pilot_hangar_store as hs
from . import pilot_transaction as tx, pilot_archive as codec
from .save_migration_storage import plain


@dataclass(frozen=True)
class Result:
    item:str
    success:bool
    detail:str
    stored:hs.Stored|None=None


def _failure(label,error):
    text=str(error).strip() or type(error).__name__
    return Result(label,False,' '.join(text.split())[:400])


def _safe_path(path):
    if os.name=='nt':
        tx.need(not path.drive.startswith('\\') and not any(':' in i for i in path.parts[1:]),
                "Choose a local file or folder.")
    return plain(path)


def _read(path):
    path=_safe_path(path)
    tx.need(path.suffix.lower()=='.zip',"Select a pilot ZIP file.")
    st=path.lstat()
    tx.need(stat.S_ISREG(st.st_mode) and st.st_nlink==1,"Choose a regular file, not a link.")
    tx.need(0<st.st_size<=codec.MAX_BYTES,"The ZIP is empty or exceeds the pilot archive size limit.")
    with path.open('rb') as f:
        tx.need(os.path.samestat(st,os.fstat(f.fileno())),"The ZIP changed before it could be read.")
        raw=f.read(codec.MAX_BYTES+1)
        end=os.fstat(f.fileno())
    tx.need(len(raw)==st.st_size==end.st_size and st.st_mtime_ns==end.st_mtime_ns,
            "The ZIP changed during import. Select it again.")
    return raw


def import_files(paths,progress=lambda _:None):
    results=[]
    for i,path in enumerate(map(Path,paths),1):
        progress(f"Checking pilot ZIP {i} of {len(paths)}…")
        try:
            tx.need(not tx.recovery_required(),"Finish launcher recovery before importing.")
            blob,photo=codec.decode(_read(path))
            d=capsule.describe(blob)
            origin='Imported ZIP'
            with hs._catalog(write=True,create=True) as db:
                slot=hangar_copy._insert(db,dict(d,origin=origin),blob,photo)
                _,_,_,seal=hs._get(db,slot)
                row=hs.Stored(slot,d['name'],d['pilot_id'],d['origin_version'],origin,d['ships'],
                              d['items'],d['skill_points'],d['wallet_cents'],b'',seal)
                tx.need(not tx.recovery_required(),"Finish launcher recovery before importing.")
                db.commit()
            results.append(Result(path.name,True,f"{row.name} · EveJS {row.version}",row))
        except Exception as exc:
            results.append(_failure(path.name,exc))
    return tuple(results)


def _publish(folder,name,blob,photo):
    folder=_safe_path(Path(folder))
    tx.need(folder.is_dir(),"Choose an existing folder.")
    raw=codec.encode(blob,photo)
    check,_=codec.decode(raw)
    tx.need(capsule.describe(check)['name']==name,"Export verification failed.")
    stem=re.sub(r'[^\w .-]+','_',name).strip(' .')[:40] or 'Character'
    # Exclusive creation also protects existing exports if names collide.
    for attempt in range(1001):
        suffix='' if not attempt else f' ({attempt+1})' if attempt<1000 else '-'+uuid4().hex
        path=_safe_path(folder/f'EveJS - {stem}{suffix}.zip')
        try:
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_BINARY',0),0o600)
        except FileExistsError:continue
        with os.fdopen(fd,'wb') as out:
            owned=os.fstat(out.fileno())
            try:
                out.write(raw)
                out.flush()
                os.fsync(out.fileno())
                out.close()
                tx.need(_read(path)==raw,"Could not verify the exported ZIP.")
                tx.sync_dir(folder)
            except Exception:
                out.close()
                if os.path.samestat(owned,plain(path).lstat()):path.unlink()
                raise
        return Result(name,True,path.name)
    raise ValueError("Choose another folder.")


def export_stored(folder,rows,progress=lambda _:None):
    results=[]
    for i,row in enumerate(rows,1):
        progress(f"Exporting stored pilot {i} of {len(rows)}…")
        try:
            tx.need(not tx.recovery_required(),"Finish launcher recovery before exporting.")
            with hs._catalog() as db:
                d,blob,photo,seal=hs._get(db,row.slot)
            tx.need(hmac.compare_digest(seal,row.seal) and d['pilot_id']==row.char_id,
                    "This pilot changed. Refresh the Hangar and try again.")
            tx.need(not d.get('orders_b64'),"Portable ZIPs cannot carry live market orders. Your exact copy remains in the Hangar.")
            results.append(_publish(folder,row.name,blob,photo))
        except Exception as exc:
            results.append(_failure(row.name,exc))
    return tuple(results)


def export_world(folder,entry,pilots,progress=lambda _:None):
    tx.need(pilots and len({p.char_id for p in pilots})==len(pilots),"Choose distinct pilots.")
    tx.need(not tx.recovery_required(),"Restart the launcher to recover the interrupted operation.")
    results=[]
    progress("Checking the stopped playthrough…")
    with tx.locked_worlds(entry) as (stores,_,versions):
        source=stores[0]
        parent=tx.area()
        parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with TemporaryDirectory(dir=parent,prefix='pilot-export-') as name:
            path=Path(name)
            before=source.capture(path)
            tx.validate(before)
            game,market=path/'game',path/'market'
            for item in (game,market):tx.database_ok(item)
            tx.need(source.inventory()==before,"The save changed during capture. Review the pilots again.")
            for i,row in enumerate(pilots,1):
                progress(f"Exporting pilot {i} of {len(pilots)}…")
                try:
                    photo=hs._photos(entry,(row,)).get(row.char_id,b'')
                    # The normal mapper removes the pilot from its input. Give each
                    # pilot an independent disposable copy, even after a bad row.
                    with TemporaryDirectory(dir=path) as staging:
                        detached=Path(staging)/'game'
                        tx.checked_copy(game,detached)
                        d,blob=capsule.store(detached,market,version=versions[0],pilot_id=row.char_id,account_id=row.account)
                    tx.need((d['pilot_id'],d['source_account_id'],d['name'])==(row.char_id,row.account,row.name),
                            "This pilot changed. Refresh the inventory.")
                    results.append(_publish(folder,row.name,blob,photo))
                except Exception as exc:
                    results.append(_failure(row.name,exc))
    return tuple(results)
