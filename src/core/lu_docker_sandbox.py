"""Managed LU Compose settings. The root file is the original image seed only."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets

from .lu_archive_review import _identity, _object, _read


PROFILE = "evejs.config.x-eve.local.json"
RECORD = ".lu-sandbox.v1.json"
RUNNING = ".lu-sandbox.pending"
KEY = "livingUniversePopulationSize"
CHOICES = (5000, 10000, 15000, 20000)
PROBLEM = ("Cannot verify the LU Docker Sandbox settings. Keep the existing container and config "
           "folder together. Check the last clean shutdown before starting, rebuilding or updating.")


def _need(condition):
    if not condition:
        raise ValueError(PROBLEM)


def _count(value):
    _need(value is None or type(value) is int and value in CHOICES)
    return value


def _seed(raw):
    obj = _object(raw)
    if not obj:
        return None
    _need(set(obj) == {KEY} and obj[KEY] is not None)
    return _count(obj[KEY])


def _encode(identity, seed, pilots):
    data = {"format": 1, "id": identity, "seed": seed, "pilots": pilots}
    dump = lambda value: json.dumps(value, separators=(",", ":")).encode("ascii")
    data["sha256"] = hashlib.sha256(dump(data)).hexdigest()
    return dump(data) + b"\n"


def _write(path, raw):
    with path.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    _need(_read(path, 1024)[0] == raw)


def _exists(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _folder(root):
    root = Path(root)
    _need(root.is_absolute() and not str(root).startswith(("//", "\\\\")))
    return _identity(root), _identity(root / "config")


def prepare_profile(source: Path):
    """Call only on fresh unpublished Docker staging, after validated Sandbox changes."""
    _need(source.name == "source" and re.fullmatch(r"\.evejs-lu-download-[A-Za-z0-9_-]+", source.parent.name))
    before = _folder(source)
    for name in (".evejs-lu-prototype-install.json", ".lu-public-docker.lock",
                 "compose.lu-public.json", "_local", "config/" + RECORD, "config/" + RUNNING):
        _need(not _exists(source / name))
    initial = _seed(_read(source / PROFILE, 1024)[0])
    identity = secrets.token_hex(16)
    _need(_folder(source) == before)
    _write(source / "config" / RECORD, _encode(identity, initial, initial))
    _need(_folder(source) == before and profile(source, required=True) == identity)


def profile(root, *, required=False, running=False):
    """Validate managed settings without adopting or rewriting a legacy world."""
    root = Path(root)
    before = _identity(root)
    folder = root / "config"
    if not _exists(folder):
        _need(not required)
        return None
    pair = _folder(root)
    _need(pair[0] == before)
    path, marker = folder / RECORD, folder / RUNNING
    if not _exists(path):
        _need(not required and not _exists(marker))
        return None
    raw, fid = _read(path, 1024)
    d = _object(raw)
    uid = d.get("id")
    _need(isinstance(uid, str) and re.fullmatch("[a-f0-9]{32}", uid))
    initial, pilots = _count(d.get("seed")), _count(d.get("pilots"))
    _need(raw == _encode(uid, initial, pilots))
    _need(initial is None or pilots is not None)
    _need(initial == _seed(_read(root / PROFILE, 1024)[0]))
    if _exists(marker):
        _need(running and _read(marker, 128)[0] == (uid + "\n").encode())
    _need(pair == _folder(root) and _read(path, 1024) == (raw, fid))
    return uid


def inherit_seed(original: Path, candidate: Path):
    """Call before copying the config tree. Existing release settings cannot be overwritten."""
    identity = profile(original)
    _folder(candidate)
    for key in (RECORD, RUNNING):
        _need(not _exists(candidate / "config" / key))
    if identity is not None:
        _need(not _exists(candidate / PROFILE))
        _write(candidate / PROFILE, _read(original / PROFILE, 1024)[0])
    return identity


def entrypoint(identity):
    _need(isinstance(identity, str) and re.fullmatch("[a-f0-9]{32}", identity))
    return ["/usr/bin/tini", "-g", "--", "node", "-e", SUPERVISE, "--", identity]


# No interpolation of paths, options or JSON into executable code. Tini sends
# termination signals to the entire foreground process group, as upstream does.
SUPERVISE = r"""
'use strict';
const fs = require('node:fs'), crypto = require('node:crypto'), cp = require('node:child_process');
const [id, role] = process.argv.slice(1);
const home='/app/config', record=home+'/.lu-sandbox.v1.json', lock=home+'/.lu-sandbox.pending';
const local='/app/evejs.config.x-eve.local.json', key='livingUniversePopulationSize';
const warn=()=>console.error('LU Sandbox settings could not be verified. Preserve this container and its config folder.');
function need(ok){if(!ok) throw Error('Sandbox verification failed');}
function valid(value){need(value===null || [5000,10000,15000,20000].includes(value));return value;}
function read(name) {
  const fd=fs.openSync(name,fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW|fs.constants.O_NONBLOCK);
  try {
    const a=fs.fstatSync(fd,{bigint:true});
    need(a.isFile() && a.nlink===1n && a.size>0n && a.size<=1024n);
    const data=Buffer.alloc(1025);
    let at=0,n;
    do {n=fs.readSync(fd,data,at,data.length-at,null);at+=n;} while(n && at<1025);
    const b=fs.lstatSync(name,{bigint:true});
    need(BigInt(at)===a.size && b.isFile() && b.nlink===1n && a.ino===b.ino && a.dev===b.dev &&
         a.size===b.size && a.mtimeNs===b.mtimeNs);
    return data.subarray(0,at).toString('utf8');
  } finally {fs.closeSync(fd);}
}
function sync(folder) {
  const fd=fs.openSync(folder,fs.constants.O_RDONLY|fs.constants.O_DIRECTORY|fs.constants.O_NOFOLLOW);
  try {fs.fsyncSync(fd);} finally {fs.closeSync(fd);}
}
function create(name,raw) {
  const fd=fs.openSync(name,'wx',0o644);
  try {fs.writeFileSync(fd,raw);fs.fsyncSync(fd);} finally {fs.closeSync(fd);}
  need(read(name)===raw);
}
function replace(name,was,raw,folder) {
  if(was===raw) return;
  const temp=name+'.'+crypto.randomBytes(12).toString('hex')+'.tmp';
  create(temp,raw);
  need(read(name)===was && read(temp)===raw);
  fs.renameSync(temp,name);
  sync(folder);
  need(read(name)===raw);
}
function state(seed,pilots) {
  const obj={format:1,id,seed:valid(seed),pilots:valid(pilots)};
  need(seed===null || pilots!==null);
  obj.sha256=crypto.createHash('sha256').update(JSON.stringify(obj)).digest('hex');
  return JSON.stringify(obj)+'\n';
}
function count(text) {
  const data=JSON.parse(text);
  need(/^\s*\{\s*(?:"livingUniversePopulationSize"\s*:\s*(?:5000|10000|15000|20000)\s*)?\}\s*/.exec(text)?.[0]===text);
  return valid(data[key]??null);
}
function main(probe) {
  need(process.argv.length===3 && role==='server' && id.length===32 && /^[a-f0-9]{32}/.test(id));
  need(process.cwd()==='/app' && fs.lstatSync(home).isDirectory() &&
    fs.readFileSync('/proc/self/mountinfo','utf8').split('\n').some(x=>x.split(' ')[4]===home));
  need(process.env.EVEJS_LIVING_UNIVERSE_POPULATION_SIZE===undefined);
  let snapshot=read(record);
  const {seed,pilots}=JSON.parse(snapshot);
  need(snapshot===state(seed,pilots));
  const initial=read(local), value=count(initial);
  need(value===seed || value===pilots);
  const witness=id+'\n';
  create(lock,witness);
  sync(home);
  need(read(record)===snapshot);
  const body=JSON.stringify(pilots===null ? {} : {[key]:pilots},null,2)+'\n';
  if(probe) {
    need(value===seed && read(lock)===witness);
    fs.unlinkSync(lock);
    sync(home);
    return;
  }
  replace(local,initial,body,'/app');
  need(read(local)===body && read(record)===snapshot && read(lock)===witness);
  let interrupted=false,failed=false;
  for(const s of ['SIGTERM','SIGINT']) process.on(s,()=>{interrupted=true;});
  function save() {
    need(read(lock)===witness && read(record)===snapshot);
    const current=count(read(local));
    need(current!==null || pilots===null && JSON.parse(snapshot).pilots===null);
    const next=state(seed,current);
    replace(record,snapshot,next,home);
    snapshot=next;
  }
  const game=cp.spawn('/app/docker/entrypoint.sh',['server'],{stdio:'inherit',shell:false});
  function fail() {
    if(!failed) warn();
    failed=true;
    process.exitCode=78;
  }
  game.once('error',fail);
  const timer=setInterval(()=>{
    if(!failed) try{save();}catch(e){fail();}
  },500);
  game.once('close',(code,signal)=>{
    clearInterval(timer);
    try {
      need(!failed && (code===0 || interrupted && ['SIGINT','SIGTERM'].includes(signal)));
      save();
      need(read(record)===snapshot && read(lock)===witness);
      fs.unlinkSync(lock);
      sync(home);
    } catch(e) {fail();}
  });
}
try {main(false);} catch(e) {warn();process.exitCode=78;}
""".strip()

PROBE = SUPERVISE.replace("main(false)", "main(true)")
