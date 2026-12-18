"""Read-only exact scope. A package match by itself never proves ownership or authorizes disposal."""
from __future__ import annotations
from dataclasses import dataclass,asdict
import hashlib,json
from pathlib import Path
from .portable_ownership import require

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=True,allow_nan=False,
        sort_keys=True,separators=(',',':')).encode()).hexdigest()

@dataclass(frozen=True)
class Unit:
    kind:str
    path:str
    owners:tuple
    ancestors:tuple
    regular:tuple
    aliases:tuple=()
    @property
    def names(self):
        return tuple(path for path,_,value in self.regular if value)+tuple(row[0] for row in self.aliases)

@dataclass(frozen=True)
class Review:
    edition:str
    build:str
    archive:str
    inventory:str
    erase:bool
    targets:tuple
    retained:tuple
    @property
    def digest(self):
        return fingerprint(asdict(self))

def propose(package,account,app_owners,inventory,*,data=(),protected,erase=False,offline=False,complete=False):
    require(type(erase) is bool and type(account) is str and account.strip() and
            offline is True and inventory.busy is False,'busy-or-unproven')
    app=Unit('portable',package.path,app_owners,package.ancestors,package.regular,package.aliases)
    require(any(r.kind=='portable' and r.status=='present' and r.path==app.path for r in inventory.rows),'app-unverified')
    units=(app,)
    if erase:
        require(complete is True and type(data) is tuple and len(data)>=2 and
                sum(u.kind=='settings' for u in data)==1 and any(u.kind=='world' for u in data),
                'incomplete-grants')
        require(not any(r.kind in ('volume','compose') or
                        (r.group and r.kind=='world' and r.status in ('unknown','shared','redirected'))
                        for r in inventory.rows),'unsupported-or-shared')
        require(all(u.kind in ('world','settings') and not u.aliases for u in data),'unsupported-target')
        units+=data
    roots=tuple(Path(u.path) for u in units)
    require(type(protected) is tuple and protected,'missing-protected-roots')
    avoid=list(protected)
    for r in inventory.rows:
        if not r.path or r.kind=='volume':
            continue
        if r.kind=='client' or (r.kind in ('backup','protected','mods','runtime') and r.status!='absent') or r.status in ('shared','redirected') or (
            r.status=='external' and (r.kind!='profiles' or not any(
                u.kind=='settings' and Path(r.path)==Path(u.path)/'SharedSettings' for u in data))) or (
            not erase and r.kind!='portable' and r.status!='absent'):
            avoid.append(Path(r.path))
    if not erase:
        avoid.extend(Path(u.path) for u in data)
    def overlaps(p,q):
        return p.is_relative_to(q) or q.is_relative_to(p)
    for p in (*roots,*avoid):
        require(isinstance(p,Path) and p.is_absolute() and p!=p.parent and '..' not in p.parts,'bad-root')
    for i,(p,u) in enumerate(zip(roots,units)):
        require(u.owners==(account,) and u.ancestors and u.names and not any(
            overlaps(p,q) for q in (*roots[i+1:],*avoid)),'not-exclusive')
        require(any(r.kind==u.kind and r.path==u.path and r.status=='present' for r in inventory.rows),
                'location-not-reviewed')
    if erase:
        worlds={u.path for u in data if u.kind=='world'}
        for u in data:
            if u.kind=='world':
                pair={'_local/gameStore/gamestore.sqlite','externalservices/market-server/data/generated/market.sqlite'}
                require(pair<=set(u.names)<={path+s for path in pair for s in ('','-shm','-wal','-journal')},'unpaired')
            else:
                require('config.json' in u.names and set(u.names)<={'config.json','orbit.ini','groups.json','character-order.json','logs/launcher.log','logs/server_console.log','logs/market_console.log'},'unverified-settings')
        # All named game data, including each companion actually present, must land
        # inside an exact cohort. Missing, changed or remote storage stays blocked.
        seen=set()
        members={str(Path(u.path)/n) for u in data for n in u.names}
        for row in inventory.rows:
            if row.kind in ('market','game') and row.status!='absent':
                require(row.path in members and row.status in ('present','unverified'),'incomplete-family')
            if row.kind=='world' and row.group and row.path in worlds:
                seen.add(row.group)
                require(any(r.group==row.group and r.kind=='game' and r.path in members for r in inventory.rows),'no-game')
        require(len(seen)==len(worlds) and seen=={r.group for r in inventory.rows if r.group},'missing-world')
    return Review(package.edition,package.build,package.archive,inventory.fingerprint,
                  erase,units,tuple(sorted({str(x) for x in avoid})))
