"""Optional read-only comparison. An archive and checksum give no removal authority."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import tarfile
import zipfile

from .data_locations import local_path, check_path, inventory
from .packaged_ownership import _layout, inspect_package
from .portable_ownership import plain, lineage, require, stamp


# Populated by the edition-specific assembly. No discovery from the chosen file.
EDITION = 'classic'
PACKAGES = {'windows': ('EveJS-Launcher-V1', 'EveJS-Launcher-V1.exe', '.zip'), 'linux': ('EveJS-Launcher-Linux-x86_64', 'evejs-launcher', '.tar.gz')}
MAX_ENTRIES = 4096
MAX_COMPRESSED = 1024 * 1024 * 1024
MAX_PLAIN = 2 * MAX_COMPRESSED
BLOCK = 256 * 1024


def _overlap(a, b):
    return a.is_relative_to(b) or b.is_relative_to(a)


def _path(raw):
    require(type(raw) is str and raw.strip()==raw and not re.search(
            r'[\u0080-\u009f\u2028\u2029\ufeff]', raw), 'invalid')
    path=local_path(raw)
    require(path and str(path)==raw and not path.is_reserved(), 'invalid')
    return path


def program(snapshot, current):
    roots, settings, options = snapshot
    require(current.busy is False and options.get('busy') is False and
            current==inventory(roots,settings,**options), 'stale')
    app=roots.app
    require(app and _path(str(app))==app and
            any(r.kind=='portable' and r.status=='present' and r.path==str(app)
                for r in current.rows), 'unknown')
    require(settings.get('_invalid_registry') is not True, 'invalid-settings')
    exclusions = {roots.config, roots.cache, roots.state}
    for r in current.rows:
        if r.kind in ('portable','volume'):
            continue
        if r.path:
            exclusions.add(_path(r.path))
        if r.kind=='world' and r.group and r.status=='unknown':
            raise ValueError('unknown-world')
    require(all(p.is_absolute() and not _overlap(app,p) for p in exclusions), 'overlap')
    return app,tuple(exclusions)


def _digest(stream, size, cancel):
    hashed=hashlib.sha256()
    remaining=size
    while remaining:
        require(not cancel.is_set(), 'cancelled')
        piece=stream.read(min(remaining,BLOCK))
        require(piece and len(piece)<=remaining, 'truncated')
        hashed.update(piece)
        remaining-=len(piece)
    require(not stream.read(1), 'growing')
    return hashed.hexdigest()


class _BoundedTar(tarfile.TarInfo):
    @classmethod
    def frombuf(cls,buf,encoding,errors):
        m=super().frombuf(buf,encoding,errors)
        require(m.type in (tarfile.DIRTYPE,tarfile.REGTYPE,tarfile.AREGTYPE,
                           tarfile.SYMTYPE,tarfile.XHDTYPE), 'unsupported-header')
        if m.type==tarfile.XHDTYPE:
            require(0<m.size<=16384, 'long-header')
        require(0<=m.size<=MAX_COMPRESSED, 'size')
        return m


class _Stream:
    def __init__(self, source, cancel):
        self.source=source
        self.cancel=cancel
        self.limit=MAX_PLAIN+32*1024**2

    def read(self, size):
        require(not self.cancel.is_set() and 0<=size<=self.limit, 'limit')
        part=self.source.read(size)
        self.limit-=len(part)
        return part


def _zip_limit(stream):
    stream.seek(-22,os.SEEK_END)
    offset=stream.tell()
    ident,disk,start,local,count,size,table,comment=struct.unpack('<4s4H2LH',stream.read(22))
    require(ident==b'PK\x05\x06' and disk==start==comment==0 and 1<=count==local<=MAX_ENTRIES
            and size<=4*1024**2 and size+table==offset, 'central-directory')
    stream.seek(0)


def _catalog(stream, expected, version, cancel):
    platform='windows' if sys.platform=='win32' else 'linux'
    require(sys.platform in ('win32','linux'),'platform')
    prefix, executable, suffix = PACKAGES[platform]
    files, links, dirs, names, meta = {},{},set(),set(),{}
    total=0

    def accept(path,directory,alias,size,opener):
        nonlocal total
        require(not cancel.is_set() and len(names)<MAX_ENTRIES and len(path)<=600,'limit')
        parts=path.removesuffix('/').split('/')
        require(parts[0]==prefix and all(part not in ('','.','..') and part.rstrip('. ')==part
                and re.fullmatch(r'[\w. +@()-]+',part) for part in parts), 'unsupported-name')
        rel='/'.join(parts[1:])
        require(rel.casefold() not in names and 0<=size<=MAX_COMPRESSED, 'duplicate')
        names.add(rel.casefold())
        if directory:
            require(not alias and size==0,'bad-dir')
            dirs.add(rel)
        elif alias:
            require(rel and size==0 and platform=='linux','bad-link')
            links[rel]=alias
        else:
            total+=size
            require(rel and total<=MAX_PLAIN, 'size')
            with opener() as entry:
                if rel in ('_internal/VERSION','_internal/ORBIT-LOCAL.json'):
                    require(1<=size<=4096,'invalid-marker')
                    data=entry.read(size+1)
                    require(len(data)==size, 'bad-marker')
                    meta[rel]=data
                    value=hashlib.sha256(data).hexdigest()
                else:
                    value=_digest(entry,size,cancel)
                files[rel]=[size,value]

    if platform=='windows':
        _zip_limit(stream)
        with zipfile.ZipFile(stream,allowZip64=False) as archive:
            for m in archive.infolist():
                require(m.filename==m.orig_filename and not m.flag_bits&1 and
                        m.compress_type in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED) and
                        stat.S_IFMT(m.external_attr>>16) in (0,stat.S_IFDIR if m.is_dir() else stat.S_IFREG),
                        'bad-entry')
                accept(m.filename,m.is_dir(),None,m.file_size,lambda:archive.open(m))
    else:
        with gzip.GzipFile(fileobj=stream,mode='rb') as raw:
            with tarfile.open(fileobj=_Stream(raw,cancel), mode='r|', tarinfo=_BoundedTar) as archive:
                for m in archive:
                    require(not m.issparse() and (not m.issym() or m.linkname), 'unsupported-entry')
                    accept(m.name,m.isdir(),m.linkname if m.issym() else None,
                           m.size,lambda:archive.extractfile(m))
    children=_layout(files,links,platform)
    require(dirs<=children.keys() and executable in files and files[executable][0]>0 and
            meta['_internal/VERSION'].decode('utf-8-sig').strip()==version, 'wrong-build')
    marker=meta.get('_internal/ORBIT-LOCAL.json')
    if marker:
        require(json.loads(marker)['edition']==EDITION, 'wrong-edition')
    # Bucket only this exact comparison. No embedded marker acts as a trust root.
    return dict(edition=EDITION,build=expected,archive=expected,platform=platform,files=files,links=links)


def compare(raw_path, expected, snapshot, current, version, cancel):
    """Compare every regular file and only the permitted aliases, without extraction."""
    require(type(expected) is str and re.fullmatch(r'[0-9a-f]{64}',expected),'checksum')
    path=_path(raw_path)
    root, protected=program(snapshot,current)
    platform='windows' if sys.platform=='win32' else 'linux'
    require(path.name.lower().endswith(PACKAGES[platform][2]) and
            not any(_overlap(path, p) for p in (root,*protected)), 'protected-path')
    parents=lineage(path)
    before=plain(path,False)
    require(22<before.st_size<=MAX_COMPRESSED and check_path(path)[0]=='present','invalid-file')
    flags=os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)
    with os.fdopen(os.open(path,flags),'rb') as archive:
        # Windows path and descriptor metadata can differ.
        # Compare stable identities across both, then recheck each separately.
        opened=os.fstat(archive.fileno())
        require(os.path.samestat(before,opened) and stat.S_ISREG(opened.st_mode) and
                opened.st_nlink==1 and opened.st_size==before.st_size and
                opened.st_mtime_ns==before.st_mtime_ns, 'changed-file')
        require(_digest(archive,before.st_size,cancel)==expected,'wrong-archive')
        archive.seek(0)
        catalog=_catalog(archive,expected,version,cancel)
        require(stamp(opened)==stamp(os.fstat(archive.fileno())),'archive-changed')
    require(parents==lineage(path) and stamp(before)==stamp(plain(path,False)), 'archive-changed')
    digest=hashlib.sha256((json.dumps(catalog,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()).hexdigest()
    require(not cancel.is_set(),'cancelled')
    match=inspect_package(root,EDITION,expected,catalog,protected,catalog_hash=digest)
    require(not cancel.is_set() and stamp(before)==stamp(plain(path,False)) and
            parents==lineage(path) and program(snapshot,current)[0]==root,'changed')
    return len(catalog['files']),len(match.aliases)
