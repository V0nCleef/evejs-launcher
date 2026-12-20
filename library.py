"""Read only an explicitly chosen, digest-pinned local film pack. No download or extraction."""
import hashlib, json, os, re, stat
from pathlib import Path
FLEET={'Amarr':'Punisher','Caldari':'Kestrel','Minmatar':'Rifter','Gallente':'Incursus'}
LIMITS={'.json':32768,'.webp':24<<20,'-last.webp':24<<20,'.mp4':512<<20}
MAX_BYTES=2<<30

def stamp(path):
    item=path.lstat()
    if (not stat.S_ISREG(item.st_mode) or item.st_nlink!=1 or getattr(item,'st_file_attributes',0)&0x400
            or path.resolve(strict=True)!=path):
        raise ValueError('Unsafe file '+path.name)
    return (item.st_dev,item.st_ino,item.st_size,item.st_mtime_ns)

def parse(raw):
    def pairs(seq):
        doc={}
        for k,v in seq:
            if k in doc:raise ValueError('Repeated field')
            doc[k]=v
        return doc
    return json.loads(raw.decode('utf-8-sig'),object_pairs_hook=pairs)

def checked(path,limit,expected):
    before=stamp(path)
    if not 0<before[2]<=limit:raise ValueError('Size '+path.name)
    if type(expected)!=str or not re.fullmatch('[0-9a-f]{64}',expected):raise ValueError('Missing SHA')
    with path.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest()
    if stamp(path)!=before or h!=expected:raise ValueError('Changed '+path.name)
    return before

def read_pack(root,pin,*,selected=None,strict=False):
    """Select a subset by approved hull name. Never infer a film from a folder listing."""
    folder=Path(root)
    if not folder.is_absolute() or folder.resolve(strict=True)!=folder or not folder.is_dir():
        raise ValueError('Expected an absolute local pack folder')
    for parent in (folder,*folder.parents):
        if parent.is_symlink() or getattr(parent.lstat(),'st_file_attributes',0)&0x400:
            raise ValueError('No linked pack folders')
    manifest=folder/'manifest.json'
    checked(manifest,16384,pin)
    data=manifest.read_bytes()
    if hashlib.sha256(data).hexdigest()!=pin:raise ValueError('Manifest changed')
    obj=parse(data)
    if (type(obj)!=dict or set(obj)!={'schema','films'} or type(obj['schema'])!=int or obj['schema']!=1
            or type(obj['films'])!=dict or not obj['films'] or not set(obj['films'])<=FLEET.keys()):
        raise ValueError('Invalid fleet')
    wanted=set(FLEET.values()) if selected is None else set(selected)
    if not wanted<=set(FLEET.values()):raise ValueError('Unknown selection')
    total=0
    catalog={}
    faults={}
    seen=set()
    for race,row in obj['films'].items():
        name=FLEET[race]
        if type(row)!=dict or set(row)!={name} or type(row[name])!=dict or set(row[name])!=set(LIMITS):
            raise ValueError('Unexpected ship or file')
        proof=row[name]
        if any(type(h)!=str or not re.fullmatch('[0-9a-f]{64}',h) for h in proof.values()):raise ValueError('Digest')
        if proof['.mp4'] in seen:raise ValueError('One unique video per frigate')
        seen.add(proof['.mp4'])
        if name not in wanted:continue
        try:
            files={}
            for suffix,limit in LIMITS.items():
                p=folder/(name+suffix)
                identity=checked(p,limit,proof[suffix])
                total+=identity[2]
                files[suffix]=list(identity)
            catalog[race]={name:dict(files=files,hashes=proof)}
        except (OSError,ValueError) as exc:
            if strict:raise
            faults[race]=type(exc).__name__
    if total>MAX_BYTES:raise ValueError('Film pack exceeds 2 GiB')
    if strict and set(catalog)!=set(FLEET):raise ValueError('Incomplete frigate lineup')
    return dict(root=str(folder),catalog=catalog,bytes=total,skipped=faults,manifest=pin)
