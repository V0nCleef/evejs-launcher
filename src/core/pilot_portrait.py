"""Numbered portraits only, from the exact selected Game store. No fallback cache."""
import base64
import hashlib
import os
from pathlib import Path
import stat

from .runtime.portraits import MAX_PORTRAIT_BYTES, _decode_image, PortraitLoadError


def _identity(meta):
    if (meta.st_nlink!=1 or not stat.S_ISREG(meta.st_mode) or
            not 0<meta.st_size<=MAX_PORTRAIT_BYTES or getattr(meta,"st_file_attributes",0)&1024):
        raise ValueError("Invalid image member")
    return meta.st_dev,meta.st_ino,meta.st_size,meta.st_mtime_ns


def _read(file):
    before=_identity(file.lstat())
    fd=os.open(file,os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0))
    with os.fdopen(fd,"rb") as stream:
        if _identity(os.fstat(stream.fileno()))!=before:
            return None
        payload=stream.read(MAX_PORTRAIT_BYTES+1)
        if len(payload)!=before[2] or _identity(os.fstat(stream.fileno()))!=before:
            return None
    if _identity(file.lstat())!=before or file.resolve(strict=True)!=file:
        return None
    return payload


def native(root,cid):
    try:
        folder=Path(root)/"images"/"Character"
        if not folder.is_absolute() or folder.resolve(strict=True)!=folder:
            return None
        for parent in (*folder.parents,folder):
            meta=parent.lstat()
            if stat.S_ISLNK(meta.st_mode) or getattr(meta,"st_file_attributes",0)&1024:
                return None
        for name in candidates(cid):
            try:
                payload=_read(folder/name)
            except FileNotFoundError:
                continue
            if payload is None:
                return None
            return checked(payload,name)
    except (OSError,ValueError,RuntimeError,OverflowError):
        return None
    return None


def candidates(cid):
    if type(cid) is not int or not 1<=cid<=9007199254740991:
        return ()
    return tuple(f"{cid}_{n}.{ext}" for n in (128,256,512,64,1024,32) for ext in ("jpg","png"))


def checked(payload,name):
    try:
        image=_decode_image(payload,expected_size=None,exact_size=True,
                            expected_mime="image/jpeg" if name.endswith(".jpg") else "image/png")
        return image.scaledToWidth(80)
    except PortraitLoadError:
        return None


def projected(member,cid):
    if member is None:
        return None
    if type(member) is not list or len(member)!=3 or not all(type(v) is str for v in member):
        return None
    name,digest,content=member
    if name not in candidates(cid) or len(content)>4*((MAX_PORTRAIT_BYTES+2)//3):
        return None
    try:
        payload=base64.b64decode(content,validate=True)
    except ValueError:
        return None
    if len(payload)>MAX_PORTRAIT_BYTES or hashlib.sha256(payload).hexdigest()!=digest:
        return None
    return checked(payload,name)


NODE = """
    function readPilotBytes(fd,bytes) {
      // Mounted files may return only a part of a successful positional read.
      let offset = 0;
      while (offset < bytes.length) {
        const left = bytes.length - offset;
        const got = fs.readSync(fd,bytes,offset,left,offset);
        if (!Number.isSafeInteger(got) || got <= 0 || got > left) return false;
        offset += got;
      }
      return true;
    }
    function portrait() {
      const fileRoot = root + '/images/Character';
      if (fs.realpathSync.native(fileRoot)!==fileRoot) return null;
      for (const n of [128,256,512,64,1024,32]) for(const ext of ['jpg','png']) {
        const name = id + '_' + n + '.' + ext, file = fileRoot + '/' + name;
        const before = fs.lstatSync(file,{throwIfNoEntry:false,bigint:true});
        if (!before) continue;
        if (!before.isFile() || before.nlink!==1n || before.size<1n || before.size>4194304n) return null;
        const fd = fs.openSync(file,fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW|fs.constants.O_NONBLOCK);
        function same(now) {
          return ['dev','ino','size','mtimeNs','nlink'].every(k=>now[k]===before[k]);
        }
        try {
          if (!same(fs.fstatSync(fd,{bigint:true}))) return null;
          const bytes = Buffer.alloc(Number(before.size));
          if (!readPilotBytes(fd,bytes) ||
              !same(fs.fstatSync(fd,{bigint:true})) ||
              !same(fs.lstatSync(file,{bigint:true})) || fs.realpathSync.native(file)!==file) return null;
          return [name,sha(bytes),bytes.toString('base64')];
        } finally { fs.closeSync(fd); }
      }
      return null;
    }
    try { training.photo = portrait(); } catch (_) { training.photo = null; }
"""

