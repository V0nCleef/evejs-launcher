"""Read-only portable inventory. Never use a structural match alone as removal authority."""
from __future__ import annotations
from dataclasses import dataclass
from contextlib import contextmanager
import hashlib,json,os,re,stat,sys
from pathlib import Path
from .portable_ownership import require,inspect as inspect_plain,stamp



@dataclass(frozen=True)
class ArchiveMatch:
    edition:str
    build:str
    archive:str
    path:str
    ancestors:tuple
    regular:tuple
    aliases:tuple
    @property
    def executable(self):
        return False

def _layout(files,links,platform):
    require(type(files) is dict and type(links) is dict and 0<len(files)<=32768,'invalid-files')
    require(platform in ('windows','linux') and len(links)==(31 if platform=='linux' else 0),'link-count')
    require(not files.keys()&links.keys(),'overlap')
    dirs={''}
    for path in files.keys()|links.keys():
        require(type(path) is str and len(path)<=512 and re.fullmatch(r'[\w. +@()/-]+',path),'path')
        parts=path.split('/')
        require(len(parts)<32 and all(x and x.rstrip('. ')==x and x not in ('.','..') for x in parts),'component')
        dirs.update('/'.join(parts[:i]) for i in range(1,len(parts)))
    for path,entry in files.items():
        require(type(entry) in (list,tuple) and len(entry)==2 and type(entry[0]) is int and
                0<=entry[0]<=2**31 and type(entry[1]) is str and re.fullmatch('[a-f0-9]{64}',entry[1]),'entry')
    for path,target in links.items():
        require(re.fullmatch(r'_internal/lib[A-Za-z0-9_-]+\.so\.[0-9]+',path) and
                target=='PyQt6/Qt6/lib/'+path.split('/')[-1] and '_internal/'+target in files,'invalid-alias')
    paths=files.keys()|links.keys()|dirs
    require(len({x.casefold() for x in paths})==len(files)+len(links)+len(dirs),'conflict')
    children={d:set() for d in dirs}
    for rel in paths-{''}:
        parent,_,name=rel.rpartition('/')
        children[parent].add(name)
    return children

def checked_catalog(catalog,edition,build,platform,catalog_hash):
    require(type(catalog) is dict,'missing')
    raw=(json.dumps(catalog,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()
    c=json.loads(raw)
    require(set(c)=={'edition','build','platform','archive','files','links'} and
            c['edition']==edition and c['build']==build and c['platform']==platform and
            type(c['archive']) is str and catalog_hash==hashlib.sha256(raw).hexdigest(),'untrusted')
    children=_layout(c['files'],c['links'],platform)
    return c,children

def check_link(name,expected,observed,before,after):
    require(stat.S_ISLNK(before.st_mode) and before.st_nlink==1 and before.st_ino and
            stamp(before)==stamp(after) and type(observed) is str and observed==expected,'alias-changed')
    return name,stamp(before),observed

def _mount(fd):
    with open('/proc/self/fdinfo/'+str(fd),encoding='ascii') as f:
        ids=[int(x.split()[1]) for x in f if x.startswith('mnt_id:')]
    require(len(ids)==1,'mount-unknown')
    return ids[0]

@contextmanager
def _opened(parent,name,directory):
    flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK
    if directory:
        flags|=os.O_DIRECTORY
    fd=os.open(name,flags,dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)

def _linux(root,c,children):
    from contextlib import ExitStack
    links=c['links']
    files=c['files']
    ordinary=[]
    aliases=[]
    ancestors=[]
    def visit(fd,rel):
        start=os.fstat(fd)
        require(stat.S_ISDIR(start.st_mode) and start.st_ino and _mount(fd)==mount,'mount-or-directory')
        require(set(os.listdir(fd))==children[rel],'mixed-or-missing')
        ordinary.append((rel,stamp(start),''))
        for base in sorted(children[rel]):
            key=(rel+'/' if rel else '')+base
            s=os.stat(base,dir_fd=fd,follow_symlinks=False)
            require(s.st_dev==start.st_dev and s.st_ino,'device')
            if key in links:
                # The only operation on a link is readlink on the already-held parent.
                require(stat.S_ISLNK(s.st_mode),'expected-alias')
                target=os.readlink(base,dir_fd=fd)
                after=os.stat(base,dir_fd=fd,follow_symlinks=False)
                aliases.append(check_link(key,links[key],target,s,after))
                continue
            directory=key in children
            require(stat.S_ISDIR(s.st_mode) if directory else
                    stat.S_ISREG(s.st_mode) and s.st_nlink==1,'wrong-kind')
            with _opened(fd,base,directory) as child:
                require(stamp(os.fstat(child))==stamp(s) and _mount(child)==mount,'changed-mount')
                if directory:
                    visit(child,key)
                else:
                    size,expected=files[key]
                    require(s.st_size==size,'wrong-size')
                    with os.fdopen(child,'rb',closefd=False) as data:
                        actual=hashlib.file_digest(data,'sha256').hexdigest()
                    require(expected==actual,'content')
                    ordinary.append((key,stamp(s),actual))
                require(stamp(os.fstat(child))==stamp(s),'changed')
            require(stamp(os.stat(base,dir_fd=fd,follow_symlinks=False))==stamp(s),'replaced')
        require(stamp(os.fstat(fd))==stamp(start) and set(os.listdir(fd))==children[rel],'changed-folder')
    with ExitStack() as stack:
        parent=stack.enter_context(_opened(None,'/',True))
        chain=[]
        for component in root.parts[1:]:
            info=os.fstat(parent)
            ancestors.append((info.st_dev,info.st_ino))
            node=stack.enter_context(_opened(parent,component,True))
            chain.append((parent,component,node))
            parent=node
        mount=_mount(chain[-1][0])
        visit(parent,'')
        for fd,base,child in chain:
            require(os.path.samestat(os.stat(base,dir_fd=fd,follow_symlinks=False),os.fstat(child)),'root-changed')
    return tuple(ancestors),tuple(sorted(ordinary)),tuple(sorted(aliases))

def inspect_package(root,edition,build,catalog,protected,*,catalog_hash):
    require(os.name=='nt' or sys.platform=='linux','platform')
    platform='windows' if os.name=='nt' else 'linux'
    c,children=checked_catalog(catalog,edition,build,platform,catalog_hash)
    root=Path(root)
    require(root.is_absolute() and root!=root.parent and '..' not in root.parts and
            not str(root).startswith(('//','\\\\')) and protected and all(
            isinstance(path,Path) and path.is_absolute() and '..' not in path.parts and
            not root.is_relative_to(path) and not path.is_relative_to(root) for path in protected),'protected')
    if platform=='windows':
        base=inspect_plain(root,edition,build,{k:tuple(v) for k,v in c['files'].items()},protected)
        ancestors,regular,aliases=base.ancestors,base.members,()
    else:
        ancestors,regular,aliases=_linux(root,c,children)
    require(len(aliases)==len(c['links']) and len(regular)==len(c['files'])+len(children),'incomplete')
    return ArchiveMatch(edition,build,c['archive'],str(root),ancestors,regular,aliases)
