"""Non-destructive pilot copies. Each gets its own signed Hangar slot."""
import hashlib
import hmac
import json
from pathlib import Path
import tempfile
from uuid import uuid4

from . import hangar_capsule as capsule
from . import pilot_hangar_store as hs
from . import pilot_transaction as tx
from .pilot_transaction import need


def caption(row):
    if row.slot.startswith('copy-'):
        return row.name+'   ·   Copy '+row.slot.split('-')[1]
    return row.name


def _insert(db,summary,blob,photo):
    info=capsule.describe(blob)
    need(all(info[k]==summary[k] for k in info),'The pilot details no longer match the stored data.')
    previous=0
    for key,text in db.execute("SELECT id,detail FROM slots WHERE id LIKE 'copy-%'"):
        if json.loads(text)['name'].casefold()==info['name'].casefold():
            previous=max(previous,int(key.split('-')[1]))
    slot='copy-'+str(previous+1)+'-'+uuid4().hex
    detail=json.dumps(summary,sort_keys=True)
    seal=hs._seal(slot,detail,blob,photo)
    db.execute("INSERT INTO slots VALUES (?,?,?,?,?)",(slot,detail,blob,photo,seal))
    need(hs._get(db,slot)[1]==blob,'The Hangar copy failed verification.')
    return slot


def clone(row):
    need(not tx.recovery_required(),'Restart the launcher to recover the interrupted operation.')
    with hs._catalog(write=True) as db:
        summary,blob,photo,seal=hs._get(db,row.slot)
        need(hmac.compare_digest(seal,row.seal) and summary['pilot_id']==row.char_id and summary['name']==row.name,
             'This pilot changed. Refresh the Hangar.')
        slot=_insert(db,summary,blob,photo)
        need(not tx.recovery_required(),'A save operation began. Try again after recovery.')
        db.commit()
        return slot


def copy_from_world(entry,pilots,approved=None,progress=lambda _:None):
    need(pilots and len({p.char_id for p in pilots})==len(pilots),'Choose distinct pilots.')
    need(not tx.recovery_required(),'Restart the launcher to recover the interrupted operation.')
    progress('Checking the playthrough and the selected pilots…')
    with tx.locked_worlds(entry) as (stores,ids,versions):
        source=stores[0]
        parent=tx.area()
        parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent,prefix='copy-review-') as name:
            folder=Path(name)
            before=source.capture(folder)
            tx.validate(before)
            game,market=folder/'game',folder/'market'
            for path in (game,market):tx.database_ok(path)
            photos=hs._photos(entry,pilots)
            rows=[]
            data=[]
            seals=[]
            progress('Verifying personal assets and outstanding orders…')
            for p in pilots:
                try:
                    # Only this disposable snapshot loses a pilot. There is no replace() here.
                    info,blob=capsule.store(game,market,version=versions[0],pilot_id=p.char_id,account_id=p.account)
                    need(info['pilot_id']==p.char_id and info['name']==p.name and info['source_account_id']==p.account,
                         'The pilot or account changed. Refresh and retry.')
                    photo=photos.get(p.char_id,b'')
                    seals.append((hashlib.sha256(blob).hexdigest(),hashlib.sha256(photo).hexdigest()))
                    rows.append(info)
                    data.append((dict(info,origin=entry['name']),blob,photo))
                except (ValueError,RuntimeError) as exc:
                    raise tx.SaveMigrationError(f"{p.name} · {versions[0]}\n{exc}") from exc
            need(source.inventory()==before,'The original save changed. Start over.')
            review=tx.Review(tx.signature(['copy',ids,entry['name'],before,rows,seals]),tuple(rows),tuple(versions),False)
            if approved is None:return review
            need(review==approved,'The approved copy changed. Review again.')
            with hs._catalog(write=True,create=True) as db:
                slots=tuple(_insert(db,*row) for row in data)
                need(not tx.recovery_required() and source.inventory()==before,'Save changed before storing copies.')
                db.commit()
                return slots
