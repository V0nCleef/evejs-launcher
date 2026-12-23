"""Display-only roster for one selected, stopped playthrough. Never authorizes a transfer."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sqlite3
import stat

from PyQt6.QtGui import QImage

from . import pilot_portrait
from .character_visibility import visibility_ids
from .mod_evejs_compatibility import installed_evejs_version
from .pilot_roster import clean, number, positive, text
from .pilot_docker_store import _plan
from .runtime.docker_cli import DockerCommandRunner, pin_docker_runner
from .runtime.docker_setup import DockerSetupDraft, build_compose_target
from .save_migration_storage import _mount_string, _require_local, plain


@dataclass(frozen=True)
class Row:
    char_id: int
    name: str
    ship: str
    isk: float | None
    points: int | None
    account: int
    photo: QImage | None = None


class Unavailable(RuntimeError):
    pass


_VERSION = {"261126.2": 35, "261130.2": 36, "261223.2": 36}
_LIMIT = 24 * 1024 * 1024
# Project the test-account predicate instead of reading usernames or authentication data.
_SQL = """
SELECT c.character_id,c.account_id,c.character_name,c.ship_name,w.balance_cents,
       COALESCE(s.points,c.legacy_skill_points),
       CASE WHEN lower(a.legacy_key) LIKE 'test%' OR instr(lower(a.legacy_key),'gm')>0 THEN 1 ELSE 0 END
FROM character_records c JOIN login_accounts a ON c.account_id=a.account_id
LEFT JOIN character_wallets w ON w.character_id=c.character_id
LEFT JOIN (
    SELECT owner_id,SUM(trained_skill_points) AS points FROM character_skills GROUP BY owner_id
) s ON s.owner_id=c.character_id
WHERE COALESCE(c.is_deleted,0)=0 AND COALESCE(a.banned,0)=0
ORDER BY lower(a.legacy_key), lower(c.character_name), c.character_id
"""

# The stock image's Python SQLite cannot parse ORDER BY inside the Game
# schema's json_group_array. Use the bundled Node runtime's newer SQLite,
# with the same immutable URL and query. Do not execute server modules.
_QUERY_SCRIPT = r"""
const {DatabaseSync} = require('node:sqlite');
const db = new DatabaseSync('file:///var/lib/evejs/gameStore/gamestore.sqlite?mode=ro&immutable=1',
                            {readOnly:true,allowExtension:false});
try {
    db.exec('PRAGMA trusted_schema=OFF; PRAGMA temp_store=MEMORY; PRAGMA query_only=ON');
    if (db.prepare('PRAGMA application_id').get().application_id !== 0x45564744 ||
        db.prepare('PRAGMA user_version').get().user_version !== Number(process.argv[1])) {
        throw Error('Unsupported game store');
    }
    const query = db.prepare(require('node:fs').readFileSync(0,'utf8'));
    query.setReturnArrays(true);
    query.setReadBigInts(true);
    const encode = (key,v) => typeof v === 'bigint' ? JSON.rawJSON(String(v)) : v;
    let remaining = 8388608;
    let first = true;
    process.stdout.write('[');
    for (const row of query.iterate()) {
        const line = (first ? '' : ',') + JSON.stringify(row,encode);
        remaining -= Buffer.byteLength(line);
        if (remaining < 2) throw Error('Roster too large');
        process.stdout.write(line);
        first = false;
    }
    process.stdout.write(']');
} finally {
    db.close();
}
"""

_READER = r'''
import base64, hashlib, json, os, stat, subprocess, sys
from pathlib import Path

def require(test):
    if not test: raise ValueError()

def stamp(file):
    s=file.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and file.resolve(strict=True)==file)
    return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)

def photo(root, cid):
    directory=root/"images/Character"
    if not directory.is_dir() or directory.resolve()!=directory: return None
    for size in (128,256,512,64,1024,32):
        for ext in ("jpg","png"):
            file=directory/f"{cid}_{size}.{ext}"
            try:
                before=stamp(file)
            except FileNotFoundError:
                continue
            require(0 < before[2] <= 4194304)
            with os.fdopen(os.open(file,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
                s=os.fstat(f.fileno())
                require((s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)==before)
                data=f.read(4194305)
            require(len(data)==before[2] and before==stamp(file))
            return [file.name,hashlib.sha256(data).hexdigest(),base64.b64encode(data).decode("ascii")]

def read():
    request=json.load(sys.stdin)
    ids=set(request["ids"])
    root=Path("/var/lib/evejs/gameStore")
    database=root/"gamestore.sqlite"
    require(os.statvfs(root).f_flag & os.ST_RDONLY)
    def state():
        require(not any(os.path.lexists(str(database)+s) for s in ("-wal","-shm","-journal")))
        return stamp(database)
    before=state()
    payload=subprocess.check_output(
        ["/usr/local/bin/node","--no-warnings","-e",SCRIPT,str(request["schema"])],
        input=QUERY.encode("utf8"),stderr=subprocess.DEVNULL,timeout=40,env={})
    rows=json.loads(payload)
    result=[]
    left=16*1024*1024
    for row in rows:
        member=None
        if row[0] in ids and left>0:
            try: member=photo(root,row[0])
            except (OSError,ValueError): pass
            if member:
                if len(member[2])>left: member=None
                else: left-=len(member[2])
        result.append([*row,member])
    require(state()==before)
    print(json.dumps(result,separators=(",",":"),allow_nan=False))

try: read()
except Exception: sys.exit(1)
'''


def _native(root, schema, ids):
    folder = root / "_local/gameStore"
    path = plain(folder / "gamestore.sqlite")

    def state():
        if any(os.path.lexists(str(path) + s) for s in ("-wal", "-shm", "-journal")):
            raise ValueError()
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or getattr(info, "st_file_attributes", 0) & 1024 or path.resolve(strict=True) != path):
            raise ValueError()
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns

    before = state()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        if (db.execute("PRAGMA application_id").fetchone() != (0x45564744,)
                or db.execute("PRAGMA user_version").fetchone() != (schema,)):
            raise ValueError()
        result = [(*row, None) for row in db.execute(_SQL)]
    if state() != before:
        raise ValueError()
    return result


def _docker(root, settings, schema, ids):
    if settings.get("docker_control_policy") != "managed":
        raise ValueError()
    compose = plain(Path(settings.get("docker_compose_file") or root / "compose.yaml"))
    if compose.parent != root:
        raise ValueError()
    target = build_compose_target(DockerSetupDraft(
        str(root), str(compose), settings.get("docker_project_name", ""), "managed",
        settings.get("docker_keep_running_on_exit", True), settings.get("client_path", "")))
    client = DockerCommandRunner(output_limit=_LIMIT)
    runner = pin_docker_runner(client, _require_local(client, root))
    plan = _plan(runner, root, target)
    # The standard text runner has a smaller output ceiling than an image batch.
    images = DockerCommandRunner(runner.executable, execute_input=runner._execute_input, output_limit=_LIMIT)
    args = ("run", "--rm", "-i", "--pull", "never", "--network", "none", "--read-only",
            "--security-opt", "no-new-privileges", "--user", "node", "--cap-drop", "ALL",
            "--entrypoint", "/usr/bin/python3", "--workdir", "/",
            "--mount", _mount_string("volume", plan.storage.mounts[0].source, "/var/lib/evejs", read_only=True),
            plan.storage.node, "-I", "-B", "-S", "-c",
            "QUERY=" + repr(_SQL) + "\nSCRIPT=" + repr(_QUERY_SCRIPT) + "\n" + _READER)
    values = images.run_with_input_parsed(
        args, cwd=root, input_bytes=json.dumps({"schema": schema, "ids": sorted(ids)}).encode(),
        parser=lambda raw, code: json.loads(raw) if code == 0 else None, timeout=60)
    if type(values) is not list or _plan(runner, root, target).identity != plan.identity:
        raise ValueError()
    return values


def _load(entry, ids):
    settings = entry["settings"]
    root = plain(Path(settings["evejs_root"]))
    schema = _VERSION[installed_evejs_version(root)]
    hidden = visibility_ids(settings.get("hidden_character_ids", ()))
    shown = visibility_ids(settings.get("never_hide_character_ids", ()))
    legacy = not settings.get("character_visibility_initialized", False)
    names = set(settings.get("hidden_characters", ())) if legacy else set()
    overrides = set(settings.get("never_hide_characters", ())) if legacy else set()
    if settings.get("runtime_backend", "native") == "native":
        raw = _native(root, schema, ids)
    elif settings["runtime_backend"] == "docker_compose":
        raw = _docker(root, settings, schema, ids)
    else:
        raise ValueError()
    result = []
    seen = set()
    for cid, account, name, ship, cents, points, test, member in raw:
        if (not positive(cid) or not positive(account) or cid in seen
                or type(test) is not int or test not in (0, 1)):
            raise ValueError()
        seen.add(cid)
        text(name)
        pair = account, cid
        if pair in hidden or name in names:
            continue
        if test and settings.get("hide_test_characters", True) and pair not in shown and name not in overrides:
            continue
        photo = None
        if cid in ids:
            if settings.get("runtime_backend", "native") == "native":
                photo = pilot_portrait.native(root / "_local/gameStore", cid)
            else:
                photo = pilot_portrait.projected(member, cid)
        result.append(Row(cid, name, clean(ship), cents / 100 if type(cents) is int else None,
                          int(points) if number(points) and int(points) == points else None, account, photo))
    return tuple(result)


def load(entry: dict) -> tuple[Row, ...]:
    """Roster metadata only. Hydrate visible cards with one batched load_photos call."""
    try:
        return _load(entry, set())
    except (OSError, RuntimeError, sqlite3.Error, TypeError, ValueError, KeyError, OverflowError):
        pass
    raise Unavailable("Cannot verify this pilot roster. Check setup and stop the selected playthrough cleanly.")


def load_photos(entry: dict, ids) -> dict[int, QImage]:
    """No generic or cross-installation fallback. Missing images stay absent."""
    try:
        keys = {value for value in ids if positive(value)}
        if not keys:
            return {}
        return {r.char_id: r.photo for r in _load(entry, keys) if r.photo is not None}
    except (OSError, RuntimeError, sqlite3.Error, TypeError, ValueError, KeyError, OverflowError):
        return {}

from .pilot_docker_store import re,hashlib,SaveStorage,_require,_supports_subpath,_UPGRADE,_config,_ID,_volume,_Plan
def _portrait_plan(runner, root, target):
    def one(*args):
        reply = runner.run(args, cwd=root)
        _require(not reply.truncated, "Incomplete Docker identity response.")
        return reply.stdout.strip()

    engine = one("info", "--format", "{{.ID}}")
    _require(re.fullmatch(r"[a-zA-Z0-9:-]{16,128}", engine), "Cannot identify the selected Docker engine.")
    _require(_supports_subpath(one("version", "--format", "{{.Client.APIVersion}}|{{.Server.APIVersion}}")),
             _UPGRADE)
    project, refs, mounts, paths, alias, digest = runner.run_parsed(
        target.compose_args(runner.executable, "config", "--format", "json"), cwd=root,
        parser=lambda raw: _config(raw, root))
    _require(not target.project_name or target.project_name == project, "The selected Compose project changed.")
    ids = tuple(one("image", "inspect", "--format", "{{.Id}}", ref) for ref in refs)
    _require(all(_ID.fullmatch(v) for v in ids), "Set up both Docker images before transferring.")
    name = mounts[0].source
    volume = runner.run_parsed(("volume", "inspect", name), cwd=root,
                               parser=lambda raw: _volume(raw, name, project, alias))
    storage = SaveStorage(root, paths, ids[0], runner=runner, project=project, mounts=mounts)
    # A different project's stopped consumer is a shared world, too.
    consumers = one("ps", "--all", "--filter", "volume=" + name, "--format",
                    '{{.State}}\t{{.Label "com.docker.compose.project"}}')
    _require(all(line in ("exited\t" + project, "created\t" + project, "running\t" + project)
                 for line in consumers.splitlines()),
             "The selected Docker data is active or shared. Stop all consumers and verify ownership.")
    
    key = [str(root), str(target.compose_file), project, digest, engine, ids, name, volume]
    return _Plan(hashlib.sha256(json.dumps(key, separators=(",", ":")).encode()).hexdigest(), storage, ids)


def _photos_only(root, settings, schema, ids):
    if settings.get("docker_control_policy") != "managed":
        raise ValueError()
    compose = plain(Path(settings.get("docker_compose_file") or root / "compose.yaml"))
    if compose.parent != root:
        raise ValueError()
    target = build_compose_target(DockerSetupDraft(
        str(root), str(compose), settings.get("docker_project_name", ""), "managed",
        settings.get("docker_keep_running_on_exit", True), settings.get("client_path", "")))
    client = DockerCommandRunner(output_limit=_LIMIT)
    runner = pin_docker_runner(client, _require_local(client, root))
    plan = _portrait_plan(runner, root, target)
    # The standard text runner has a smaller output ceiling than an image batch.
    images = DockerCommandRunner(runner.executable, execute_input=runner._execute_input, output_limit=_LIMIT)
    args = ("run", "--rm", "-i", "--pull", "never", "--network", "none", "--read-only",
            "--security-opt", "no-new-privileges", "--user", "node", "--cap-drop", "ALL",
            "--entrypoint", "/usr/bin/python3", "--workdir", "/",
            "--mount", _mount_string("volume", plan.storage.mounts[0].source, "/var/lib/evejs", read_only=True),
            plan.storage.node, "-I", "-B", "-S", "-c",
            _PICTURES)
    values = images.run_with_input_parsed(
        args, cwd=root, input_bytes=json.dumps({"schema": schema, "ids": sorted(ids)}).encode(),
        parser=lambda raw, code: json.loads(raw) if code == 0 else None, timeout=60)
    if type(values) is not list or _portrait_plan(runner, root, target).identity != plan.identity:
        raise ValueError()
    return values



_PICTURES=_READER.split("def read():")[0]+"""
root=Path("/var/lib/evejs/gameStore")
require(root.resolve()==root and os.statvfs(root).f_flag & os.ST_RDONLY)
request=json.load(sys.stdin)
items=[]
size=0
for cid in request['ids']:
    require(type(cid) is int and 0<cid<2**63)
    try: member=photo(root,cid)
    except (ValueError,OSError): member=None
    if member:
        size+=len(member[2])
        if size>20*1024*1024:break
        items.append([cid,member])
print(json.dumps(items))
"""

def visible_portraits(entry,ids):
    """Call only for visible IDs from this exact playthrough. No anonymous or HTTP fallback."""
    keys={cid for cid in ids if positive(cid)}
    if not keys:return {}
    settings=entry['settings']
    root=plain(Path(settings['evejs_root']))
    if settings.get("runtime_backend","native")=="native":
        return {key:pilot_portrait.native(root/"_local/gameStore",key) for key in keys}
    if settings.get("runtime_backend")!="docker_compose":return {}
    data=_photos_only(root,settings,_VERSION[installed_evejs_version(root)],keys)
    return {cid:pilot_portrait.projected(member,cid) for cid,member in data if type(cid) is int and cid in keys}
