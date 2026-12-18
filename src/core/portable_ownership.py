"""Portable app proof. No file mutations, no network and no trusting in-tree receipts."""
from dataclasses import dataclass,asdict
import hashlib,json,os,re,stat
from pathlib import Path,PurePosixPath

class Refused(ValueError):
    pass

def require(value, reason):
    if not value:
        raise Refused(reason)

def plain(p,directory=True):
    s=p.lstat()
    require(not (getattr(s,'st_file_attributes',0)&0x400 or stat.S_ISLNK(s.st_mode)),'redirected')
    require(stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink==1,'wrong-kind-or-shared')
    require(bool(s.st_ino),'no-identity')
    return s

def lineage(p):
    require(isinstance(p,Path) and p.is_absolute() and p!=p.parent and '..' not in p.parts,'invalid-path')
    require(not str(p).startswith(('\\\\','//')),'nonlocal')
    ids=[]
    for part in reversed((*p.parents,)):
        s=plain(part)
        ids.append((s.st_dev,s.st_ino))
    return tuple(ids)

def stamp(s):
    return (s.st_dev,s.st_ino,s.st_uid,s.st_mode,s.st_nlink,s.st_size,s.st_mtime_ns,s.st_ctime_ns)

@dataclass(frozen=True)
class Proof:
    edition:str
    build:str
    path:str
    ancestors:tuple
    # Relative name, identity and SHA-256. A directory has no digest.
    members:tuple
    @property
    def digest(self):
        return hashlib.sha256(json.dumps(asdict(self),sort_keys=True).encode()).hexdigest()

def inspect(root,edition,build,manifest,protected):
    """manifest is pinned outside the app by the caller, never read from a chosen path."""
    root=Path(root)
    require(type(edition) is str and bool(edition) and re.fullmatch('[a-f0-9]{64}',build),'unknown-build')
    require(type(manifest) is dict and 0<len(manifest)<=32768,'no-manifest')
    parents=lineage(root)
    require(protected and all(isinstance(p,Path) and p.is_absolute() and '..' not in p.parts and
        not p.is_relative_to(root) and not root.is_relative_to(p) for p in protected),'protected')
    dirs={''}
    for rel,entry in manifest.items():
        require(type(rel) is str and re.fullmatch(r'[\w. +@()/-]+',rel) and len(rel)<=512,'invalid-name')
        parts=rel.split('/')
        require(len(parts)<32 and all(x and x.rstrip('. ')==x and x not in ('.','..') for x in parts),'invalid-name')
        require(type(entry) is tuple and len(entry)==2 and type(entry[0]) is int and
                0<=entry[0]<=2**31 and re.fullmatch('[a-f0-9]{64}',entry[1]),'invalid-manifest')
        dirs.update('/'.join(parts[:i]) for i in range(1,len(parts)))
    names=dirs|manifest.keys()
    require(len(names)==len(dirs)+len(manifest) and len({x.casefold() for x in names})==len(names),'aliases')
    require(sum(v[0] for v in manifest.values())<=3*2**30,'oversize')
    root_info=plain(root)
    require(root_info.st_dev==parents[-1][0] and not root.is_mount(),'mount')
    found={}
    pending=['']
    while pending:
        rel=pending.pop()
        node=root/PurePosixPath(rel)
        info=plain(node)
        require(info.st_dev==root_info.st_dev and not node.is_mount(),'mount')
        found[rel]=(stamp(info),'')
        with os.scandir(node) as entries:
            for e in entries:
                name=rel+'/'+e.name if rel else e.name
                require(name in names and name not in found,'mixed-folder')
                p=node/e.name
                if name in dirs:
                    plain(p)
                    pending.append(name)
                    continue
                size,expected=manifest[name]
                s=plain(p,False)
                require(s.st_dev==root_info.st_dev and s.st_size==size,'size-or-device')
                with os.fdopen(os.open(p,os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)|
                                      getattr(os,'O_NONBLOCK',0)),'rb') as f:
                    actual=os.fstat(f.fileno())
                    require((s.st_dev,s.st_ino)==(actual.st_dev,actual.st_ino) and actual.st_nlink==1,'changed')
                    value=hashlib.file_digest(f,'sha256').hexdigest()
                require(value==expected and stamp(s)==stamp(plain(p,False)),'content')
                found[name]=(stamp(s),value)
        require(stamp(info)==stamp(plain(node)),'changed')
    require(names==found.keys() and parents==lineage(root),'incomplete')
    return Proof(edition,build,str(root),parents,tuple((n,*found[n]) for n in sorted(found)))

def relocated(original,current):
    """The one directory rename can change only the root directory's change timestamp."""
    require(original.edition==current.edition and original.build==current.build and
            original.ancestors==current.ancestors and len(original.members)==len(current.members),'changed')
    for old,new in zip(original.members,current.members):
        if old[0]=='':
            require(new[0]=='' and old[1][:-1]==new[1][:-1],'changed-root')
        else:
            require(old==new,'changed-member')
