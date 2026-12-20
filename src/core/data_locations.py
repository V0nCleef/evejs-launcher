"""Read-only inventory. No remove, update, subprocess, Docker client or service operations."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
import tomllib

_ID=re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
_VOLUME=re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')
_LABEL=re.compile(r'^[^/\\:@?=#\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]{1,80}$')
_BAD=re.compile(r'[\u0080-\u009f\u2028\u2029\ufeff]|[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]|://|@|[?#]|(?:password|token|key|secret)\s*=',re.I)
FAMILY=('', '-wal', '-shm', '-journal')


@dataclass(frozen=True)
class Roots:
    app: Path | None
    config: Path
    state: Path
    cache: Path


@dataclass(frozen=True)
class Location:
    group: str
    kind: str
    path: str
    status: str
    scope: str
    stamp: tuple=()


@dataclass(frozen=True)
class Inventory:
    rows: tuple[Location,...]
    busy: bool


def local_path(value):
    if not isinstance(value,(str,Path)) or not str(value).strip():
        return None
    raw=str(value)
    if len(raw)>4096 or _BAD.search(raw) or raw.startswith(('//','\\\\')) or '..' in Path(raw).parts:
        return None
    p=Path(raw)
    if not p.is_absolute() or p.parent==p:
        return None
    if os.name=='nt' and (not re.fullmatch('[a-zA-Z]:',p.drive) or ':' in raw[2:]
                          or any(s!=s.rstrip('. ') for s in p.parts[1:])):
        return None
    return p


def check_path(path,*,parents=None):
    """Classify a bounded list of named paths. Never walk directory contents."""
    ids=[]
    if path is None:
        return 'unknown',()
    try:
        for part in reversed((path,*path.parents)):
            info=parents.get(part) if parents is not None and part!=path else None
            if info is None:
                info=part.lstat()
                if parents is not None and stat.S_ISDIR(info.st_mode):
                    parents[part]=info
            if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400:
                return 'redirected',()
            if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                return 'unknown',()
            if stat.S_ISREG(info.st_mode) and info.st_nlink!=1:
                return 'shared',()
            ids.append((info.st_dev,info.st_ino))
        if not info.st_ino:
            return 'unknown',()
        return 'present',(*ids,info.st_mtime_ns,info.st_size)
    except FileNotFoundError:
        return 'absent',tuple(ids)
    except (OSError,ValueError,RuntimeError):
        return 'unknown',()


def _market(root,observe):
    folder=root/'externalservices/market-server'
    override=folder/'config/market-server.local.toml'
    state,stamp=observe(override)
    if state=='absent':
        return folder/'data/generated/market.sqlite'
    if state!='present':
        return None
    try:
        flags=os.O_RDONLY | getattr(os,'O_NOFOLLOW',0) | getattr(os,'O_BINARY',0) | getattr(os,'O_NONBLOCK',0)
        with os.fdopen(os.open(override,flags),'rb') as f:
            info=os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>65536:
                return None
            if not stamp or stamp[-3:]!=((info.st_dev,info.st_ino),info.st_mtime_ns,info.st_size):
                return None
            raw=f.read(65537)
        if len(raw)>65536 or observe(override)!=('present',stamp):
            return None
        storage=tomllib.loads(raw.decode('utf-8-sig')).get('storage',{})
        name=storage.get('database_path','data/generated/market.sqlite')
        if type(name) is not str or not name.strip() or name.startswith(('//','\\\\')):
            return None
        return local_path(folder/name)
    except (OSError,ValueError,AttributeError,TypeError):
        return None


def inventory(roots,config,*,busy=False,extra_config=(),extra_world=(),observe=check_path):
    """Use only the current launcher's saved registry. Never scan other accounts or drives."""
    records=[]
    # One cache per inventory, never shared across refreshes or used for file reads.
    uncached=observe
    if observe is check_path:
        parents={}
        observe=lambda p:check_path(p,parents=parents)
    home=local_path(roots.config)
    cache=local_path(roots.cache)
    state=local_path(roots.state)
    app=local_path(roots.app)
    def add(group,kind,path,scope='protected',tag=None):
        p=local_path(path)
        # Externally managed targets are never probed from a launcher preference.
        status,stamp=(observe(p) if p and not tag else ('unknown',()))
        status=tag if p and tag else status
        if status in ('unknown','shared','external','redirected','absent'):
            scope='protected'
        records.append(Location(group,kind,str(p) if p else '',status,scope,stamp))
    def family(group,kind,db,scope):
        if not db:
            add(group,kind,None)
            return
        for suffix in FAMILY:
            add(group,kind,str(db)+suffix,scope,'external' if scope=='protected' else None)
    def under(path,name):
        return path/name if path else None
    add('','portable',app,'program')
    add('','settings',home)
    for kind,name in (
        ('settings','config.json'),('settings','orbit.ini'),('settings','groups.json'),
        ('settings','character-order.json'),('profiles','Profiles'),('profiles','Installations'),
        ('profiles','P'),('profiles','Profiles-exact-accounts'),('profiles','SharedProfiles'),
        ('profiles','SharedSettings'),('profiles','client-sessions'),('profiles','overview_bridge.json'),
        ('profiles','overview_bridge'),('portraits','cache/portraits'),('logs','logs'),('backup','backups'),
        ('scripts','startup_scripts.json'),('mods','mod_activation_state'),('mods','mod-client-preparation'),
        ('mods','mod-client-delivery'),('runtime','update-runtime'),*extra_config):
        add('',kind,under(home,name),'protected' if kind in ('backup','profiles','runtime') else 'launcher')
    if type(config) is dict and config.get('_portable_review') is True:
        add('', 'logs', under(state, 'logs/launcher.log'))
        for kind,name in (
            ('logs','logs/native'), ('logs','logs/native_mod_status'),
            ('backup','backups/docker_character_creation'),
            ('backup','config.json.before-installation-profiles'),
        ):
            add('',kind,under(home,name))
    if state!=home:
        add('','logs',under(state,'logs'),'launcher')
    if os.name!='nt':
        add('','runtime',under(state,'service-supervisors'))
    add('','cache',cache)
    for name in ('updates','linux-setup') if os.name!='nt' else ():
        add('','cache',under(cache,name),'launcher')
    for kind in ('exports','stored','protected'):
        records.append(Location('',kind,'','unknown' if kind in ('favorites','stored') else 'external','protected'))
    config=config if type(config) is dict else {}
    if config.get('_has_favorites_setting') is True:
        add('','favorites',under(home,'config.json'))
    else:
        records.append(Location('','favorites','','unknown','protected'))
    entries=config.get('installation_profiles')
    if entries is None and config.get('evejs_root'):
        entries=[dict(id='default',name='Default',settings=config)]
    if not isinstance(entries,list) or len(entries)>64 or not entries:
        add('','world',None)
        entries=[]
    seen=set()
    worlds=[]
    for n,entry in enumerate(entries,1):
        if type(entry) is not dict:
            add(str(n),'world',None)
            continue
        key=entry.get('id')
        label=entry.get('name')
        group=f'{n:02}   '+(label if type(label) is str and _LABEL.fullmatch(label) and not _BAD.search(label) else '—')
        s=entry.get('settings')
        if type(s) is not dict or type(key) is not str or not _ID.fullmatch(key) or key in seen:
            add(group,'world',None)
            continue
        seen.add(key)
        if s.get('runtime_backend')=='native':
            group+='    ·    Native'
        elif s.get('runtime_backend')=='docker_compose':
            group+='    ·    Docker'
        root=local_path(s.get('evejs_root'))
        worlds.append((group,key,root,s))
    def overlap(a,b):
        return a is not None and b is not None and (a.is_relative_to(b) or b.is_relative_to(a))
    protected=[local_path(s.get(k)) for _,_,_,s in worlds for k in ('client_path','shared_settings_folder')]
    for group,key,root,s in worlds:
        overlaps_data=any(overlap(root,x) for _,other,x,_ in worlds if other!=key) or any(
            overlap(root,x) for x in [home,state,cache,*protected])
        shared=overlaps_data or overlap(root,app)
        start=len(records)
        folder=home if key=='default' else under(home,'Installations/'+key)
        add(group,'profiles',under(folder,'Profiles'))
        if key!='default':
            add(group,'profiles',under(folder,'Profiles-exact-accounts'))
            add(group,'profiles',under(folder,'SharedProfiles'))
        add(group,'profiles',s.get('shared_settings_folder') or under(folder,'SharedSettings'),'protected','external')
        if s.get('client_path'):
            add(group,'client',s.get('client_path'),'protected','external')
        # A profile is a reference. Even a single reference can also be used by another app.
        if s.get('lu_docker_previous_root'):
            add(group,'world',s.get('lu_docker_previous_root'),'protected','external')
        add(group,'world',root)
        portable=config.get('_portable_review') is True
        if not root:
            if portable and s.get('runtime_backend')=='docker_compose':
                add(group,'compose',s.get('docker_compose_file'),'protected','external')
                records.append(Location(group,'volume','','unknown','protected'))
            continue
        for kind,name in (('mods','mods'),('mods','_local/launcher-mods'),('backup','.evejs-launcher/save-migrations'),
                          ('backup','.evejs-launcher/save-restores'),('protected','_local/certs'),*extra_world):
            add(group,kind,root/name)
        if os.name!='nt':
            add(group,'runtime',root/'.evejs-linux.conf')
            add(group,'runtime',root/'.evejs-linux-tools')
            if portable:
                add(group,'runtime',root.parent/'.evejs-linux-runtime','protected','external')
        backend=s.get('runtime_backend')
        if backend=='native':
            if portable and home and uncached(root)[0]=='present':
                import hashlib
                # Match the launcher’s per-world native log name, without resolving a saved path.
                identity=hashlib.sha256(os.path.normcase(str(root)).encode('utf-8')).hexdigest()
                for name in ('server_console.log','market_console.log'):
                    add(group,'logs',home/'logs/native'/identity/name)
                add(group,'logs',home/'logs/native_mod_status'/(identity+'.log'))
            store=root/'_local/gameStore'
            add(group,'world',store)
            family(group,'game',store/'gamestore.sqlite','world')
            add(group,'portraits',store/'images','world')
            add(group,'world',root/'_local/skinr/designs','world')
            add(group,'world',root/'_local/newDatabase')
            add(group,'market',root/'externalservices/market-server/config/market-server.local.toml')
            # A portable launcher can sit beside its server/ and client/ folders.
            # Keep everything protected. Only the read-only review may look up
            # the validated local TOML under a distinct, nested server root.
            nested=portable and app is not None and app in root.parents and not overlaps_data
            db=None if (shared and not nested) or uncached(root)[0]!='present' else _market(root,uncached)
            family(group,'market',db,'world' if db and db.is_relative_to(root/'externalservices/market-server') else 'protected')
        elif backend=='docker_compose':
            add(group,'compose',s.get('docker_compose_file'),'protected','external')
            status='external' if s.get('docker_control_policy')=='connect_only' else 'unknown'
            records.append(Location(group,'volume','',status,'protected'))
        else:
            add(group,'runtime',None)
        for i in range(start,len(records)):
            row=records[i]
            if row.scope=='world':
                records[i]=Location(group,row.kind,row.path,'unverified','protected',row.stamp)
        if shared:
            for i in range(start,len(records)):
                row=records[i]
                if row.status=='present':
                    records[i]=Location(group,row.kind,row.path,'shared','protected',row.stamp)
    # A launcher or configuration directory inside a known protected root is never exclusive.
    for i,row in enumerate(records):
        if row.group or row.status!='present':
            continue
        p=Path(row.path)
        if any(overlap(p,x) for x in [*protected,*(w[2] for w in worlds)]) or (
            row.scope=='program' and any(overlap(p,x) for x in (home,state,cache))):
            records[i]=Location('',row.kind,row.path,'shared','protected',row.stamp)
    # Locations never confer permission to remove anything.
    return Inventory(tuple(Location(r.group,r.kind,r.path,r.status,'protected',r.stamp)
                           for r in records),busy is not False)
