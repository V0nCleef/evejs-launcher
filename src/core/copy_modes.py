"""Independent, reviewed copies. No source database is ever a write target."""
import base64
from dataclasses import dataclass
import hmac
from pathlib import Path
from tempfile import TemporaryDirectory
from . import hangar_capsule as capsule,hangar_copy,pilot_hangar_store as hs
from . import pilot_transaction as tx,pilot_template as template,order_copy
from .pilot_transaction import need


@dataclass(frozen=True)
class Snapshot:
    info:dict
    blob:bytes
    photo:bytes
    orders:bytes


def stored(row):
    with hs._catalog() as db:
        d,blob,photo,seal=hs._get(db,row.slot)
        need(hmac.compare_digest(seal,row.seal) and (d['pilot_id'],d['name'])==(row.char_id,row.name),
             "The stored pilot changed. Refresh the Hangar.")
        return Snapshot(d,blob,photo,order_data(d))


def order_data(d):
    raw=base64.b64decode(d.get('orders_b64',''),validate=True)
    if raw:
        order=order_copy.describe(raw)
        need((order['pilot_id'],order['version'])==(d['pilot_id'],d['origin_version']),
             "The stored orders do not belong to this pilot.")
    return raw


def personal(game,market,version,p,photo,origin):
    orders=order_copy.capture(game,market,version=version,pilot_id=p.char_id)
    if orders:order_copy.detach(game,market,orders,version=version)
    d,blob=capsule.store(game,market,version=version,pilot_id=p.char_id,account_id=p.account)
    need((d['pilot_id'],d['source_account_id'],d['name'])==(p.char_id,p.account,p.name),
         'This pilot changed. Refresh and retry.')
    return Snapshot(dict(d,origin=origin),blob,photo,orders)


def _capture(entry,pilots,progress,*,for_template=False):
    need(not tx.recovery_required(),"Finish launcher recovery before copying pilots.")
    if not entry:return tuple(stored(p) for p in pilots)
    progress("Reading the stopped playthrough and checking its Market…")
    with tx.locked_worlds(entry,template=for_template) as (stores,ids,versions):
        parent=tx.area()
        parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with TemporaryDirectory(dir=parent,prefix='pilot-copy-') as name:
            folder=Path(name)
            before=stores[0].capture(folder)
            tx.validate(before)
            game,market=folder/'game',folder/'market'
            for path in (game,market):tx.database_ok(path)
            photos=hs._photos(entry,pilots)
            results=[]
            for p in pilots:
                try:
                    progress("Checking "+p.name+"…")
                    from .edition_saves import living
                    if for_template and living(entry['settings']):
                        info,blob=capsule.store(game,market,version=versions[0],pilot_id=p.char_id,
                                                account_id=p.account,lu_template=True)
                        need(info["name"]==p.name,"Pilot changed. Refresh and retry.")
                        results.append(Snapshot(info,blob,photos.get(p.char_id,b''),b''))
                    else:
                        results.append(personal(game,market,versions[0],p,photos.get(p.char_id,b''),entry['name']))
                except (ValueError,RuntimeError) as exc:raise tx.SaveMigrationError(f"{p.name}\n{exc}") from exc
            need(stores[0].inventory()==before,"The playthrough changed. Start over.")
            return tuple(results)


def _reserved(db):
    if db is not None:
        for slot, in db.execute("SELECT id FROM slots"):
            yield hs._get(db,slot)[1]


def prepare(entry,pilot,progress=lambda _:None):
    snap,=_capture(entry,[pilot],progress,for_template=True)
    with hs._catalog() as db:
        return snap,template.propose(snap.blob,reserved=_reserved(db))


def commit_template(snap,fields):
    need(not tx.recovery_required(),"Restart to recover the interrupted operation first.")
    with hs._catalog(write=True,create=True) as db:
        blob=template.create(snap.blob,reserved=_reserved(db),**fields)
        d=capsule.describe(blob)
        photo=b'' if fields['recustomize'] else snap.photo
        origin="New appearance" if fields['recustomize'] else "Template"
        summary=dict(d,origin=origin,redesign=fields['recustomize'])
        slot=hangar_copy._insert(db,summary,blob,photo)
        seal=hs._get(db,slot)[3]
        need(not tx.recovery_required(),"A save operation began. Try again.")
        db.commit()
        return hs.Stored(slot,d['name'],d['pilot_id'],d['origin_version'],origin,d['ships'],d['items'],
                         d['skill_points'],d['wallet_cents'],b'',seal)


def exact(entry,pilots,approved=None,progress=lambda _:None):
    snapshots=_capture(entry,pilots,progress)
    review=tuple(dict(capsule.describe(s.blob),orders=order_copy.describe(s.orders) if s.orders else None)
                 for s in snapshots)
    import hashlib
    digest=tx.signature([[s.info,*[hashlib.sha256(v).hexdigest() for v in (s.blob,s.photo,s.orders)]] for s in snapshots])
    summary=tx.Review(digest,review,tuple(d['origin_version'] for d in review),False)
    if approved is None:return summary
    need(summary==approved,"The selected pilot or orders changed. Review again.")
    with hs._catalog(write=True,create=True) as db:
        ids=[]
        for s in snapshots:
            details=dict(s.info,orders_b64=base64.b64encode(s.orders).decode('ascii')) if s.orders else s.info
            ids.append(hangar_copy._insert(db,details,s.blob,s.photo))
        need(not tx.recovery_required(),"A save operation began. Try again.")
        db.commit()
        return tuple(ids)


def apply_orders(details,game,market,version,batch):
    data=order_data(details)
    if not data:return None
    plan=order_copy.review(game,market,data,version=version,batch=batch)
    need(not plan['blockers'],' '.join(plan['blockers']))
    # Only staging files are touched. Publication separately checks the exact
    # review, including the loss list and input fingerprints, under lock.
    return order_copy.restore(game,market,data,version=version,approved_losses=plan['key'],batch=batch)


def rollback_pair(db,store,backup,record):
    from . import market_transaction
    before,after=record['before'][0],record['after'][0]
    intermediate=dict(before,game=after['game'])
    now=store.inventory()
    need(now in (before,after,intermediate),"Save changed. Preserve the backup for manual recovery.")
    need(hs.bundle_inventory(backup/'0',tx.KEYS)==before,"The paired backup has changed.")
    if now==after and now!=intermediate:
        market_transaction._replace(store,backup/'0'/'market',now,intermediate)
        now=intermediate
    if now==intermediate and now!=before:
        store.replace(backup/'0',expected=intermediate,incoming=before)
    need(store.inventory()==before,"The paired recovery check failed.")
    tx.write_record(backup/'status.json',{'state':'restored'})
    (tx.area()/'pending.json').unlink()
    tx.sync_dir(tx.area())


def publish_pair(store,working,before,after,checkpoint):
    from . import market_transaction
    intermediate=dict(before,game=after['game'])
    store.replace(working,expected=before,incoming=intermediate)
    checkpoint("game")
    if intermediate!=after:
        market_transaction._replace(store,working/'market',intermediate,after)
        checkpoint("market")
