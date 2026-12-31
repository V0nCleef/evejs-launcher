"""Stable public LU packages only. Do not send an Authors token or consult a private feed."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib, json, os, re, urllib.request, urllib.parse
from pathlib import Path
from .lu_archive_review import _object
REPO="Daghie/living-universe"
API="https://api.github.com/repos/"+REPO
WEB="https://github.com/"+REPO
PAGE=WEB+"/releases/latest"
MAX=512*1024**2
STAMP="config/lu-version.json"
MARKET="externalservices/market-server/standard-market/market.sqlite"

def require(ok, message="The public Living Universe release could not be verified."):
    if not ok: raise ValueError(message)

def allowed(url):
    u=urllib.parse.urlsplit(url)
    return (u.scheme=="https" and u.netloc in ("api.github.com","github.com","release-assets.githubusercontent.com","objects.githubusercontent.com")
            and not u.fragment)

class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        require(allowed(newurl))
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def response(url):
    require(allowed(url))
    req=urllib.request.Request(url,headers={"User-Agent":"EveJS-Launcher/2.0", "Cache-Control":"no-cache"})
    from src.updater.tls import update_ssl_context
    https = urllib.request.HTTPSHandler(context=update_ssl_context())
    return urllib.request.build_opener(Redirect(), https).open(req, timeout=40)

def fetch(url,limit=1048576):
    with response(url) as r:
        raw=r.read(limit+1)
        require(len(raw)<=limit)
        return raw

@dataclass(frozen=True)
class Release:
    version:str
    name:str
    commit:str
    digest:str
    size:int
    url:str

def latest():
    return _release(_object(fetch(API+"/releases/latest")))


def update_target():
    """The stable migration release was published before GitHub's Latest pointer moved."""
    current = latest()
    if current.version != "261223.1":
        return current
    from .public_install import KNOWN_ARCHIVES
    migration = _release(_object(fetch(API + "/releases/tags/v261229.3")))
    require(migration.version == "261229.3" and migration.digest == KNOWN_ARCHIVES.get(migration.name),
            "The public LU migration release changed. Check its release notes before continuing.")
    return migration


def _release(raw):
    tag=raw["tag_name"]
    require(raw.get("draft") is False and raw.get("prerelease") is False and
            re.fullmatch(r"v(?:\d{6}\.\d+|\d+\.\d+\.\d+)",tag) and raw.get("html_url")==WEB+"/releases/tag/"+tag)
    name="LU-"+tag[1:]+".tar.zst"
    def asset(filename):
        entry,=[a for a in raw["assets"] if a["name"]==filename]
        url=WEB+"/releases/download/"+tag+"/"+filename
        require(entry['browser_download_url']==url and entry['state']=='uploaded' and
                type(entry['size']) is int and 0<entry['size']<=MAX and re.fullmatch('sha256:[a-f0-9]{64}',entry.get('digest') or ''))
        return entry["size"],entry["digest"][7:],url
    size,digest,url=asset(name)
    length,h,sums=asset(name+".sha256")
    raw=fetch(sums,4096)
    require(len(raw)==length and hashlib.sha256(raw).hexdigest()==h and
            raw.decode('ascii').strip().split() in ([digest,name],[digest,'*'+name]))
    ref=_object(fetch(API+'/git/ref/tags/'+tag))['object']
    if ref["type"]=="tag" and re.fullmatch("[a-f0-9]{40}",ref["sha"]):
        ref=_object(fetch(API+'/git/tags/'+ref['sha']))['object']
    require(ref["type"]=="commit" and re.fullmatch("[a-f0-9]{40}",ref["sha"]))
    return Release(tag[1:],name,ref['sha'],digest,size,url)

def download(release,path,progress,cancel, *, transfer=None):
    # A cancelled transfer may be invisible to the review workspace. Retire
    # only a partial file we exclusively created, never a later replacement.
    created = None
    try:
        with response(release.url) as r, path.open("xb") as f:
            created = os.fstat(f.fileno())
            _receive(release, r, f, progress, cancel, transfer)
    except Exception:
        if created and created.st_ino:
            try:
                if os.path.samestat(created, path.lstat()):
                    path.unlink()
            except OSError:
                pass
        raise

def _receive(release, r, f, progress, cancel, transfer):
    from .lu_installation import _cancelled
    digest=hashlib.sha256()
    while chunk:=r.read(512*1024):
        _cancelled(cancel)
        require(f.tell()+len(chunk)<=release.size)
        f.write(chunk)
        digest.update(chunk)
        if transfer is None:
            progress(f"Downloading LU {release.version}   ·   {f.tell()*100//release.size}%")
        else:
            transfer(f.tell(), release.size)
    _cancelled(cancel)
    require(f.tell()==release.size and digest.hexdigest()==release.digest, "The LU archive failed checksum verification.")
