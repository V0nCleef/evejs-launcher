"""Selected pilot only. Display evidence is never permission to transfer."""
from contextvars import ContextVar
from . import pilot_inventory as inventory
from dataclasses import dataclass, field
from . import pilot_portrait
from hashlib import sha256
import json
from contextlib import contextmanager

SHARED_STORE_APPLICATION_ID = 0x45564744

_REQUESTED = ContextVar("hangar_detail", default=None)
_DISPLAY = ContextVar("hangar_export", default=None)
FIELD = "_hangarSkillRead"
MAX = 2048  # Guard the supplemental display payload. Never publish a prefix.
COMMON = {
    "character_skills": "9909254cb6d54a7da2602172ca9cd1bf6ab0780a9fbcaa9c5e8698743da24252",
    "character_skill_owners":"686b427fa0e001ae96daeaea24ea7f05a81158c529508f5b27e47925fd94aa9f",
    "login_accounts":"261d6847a05841d3759a4635bdec12075166cf37d994ca0676ec85ec1fbb6aa5",
}
TABLES = {
    35:{**COMMON,"character_records":"e3c9099863cb510f9020b5bfdd1e7120e7f22c61fa83e8e00f2fa3607f9c7a20"},
    36:{**COMMON,"character_records":"1fd2a5f3f8d3e1ee9e7e92f808ffc738599b865558c915514b95adc15b873bae"},
}
CATALOG = """SELECT name, sql FROM main.sqlite_schema WHERE type='table'
             AND name IN ('character_records','character_skills','character_skill_owners','login_accounts')
             AND length(sql) BETWEEN 1 AND 65536 LIMIT 5"""
PERSON = """SELECT c.character_id,c.account_id,c.character_name,a.legacy_key,c.corporation_id,c.station_id
            FROM main.character_records AS c JOIN main.login_accounts AS a ON a.account_id=c.account_id
            WHERE c.character_id=? AND (c.is_deleted=0 OR c.is_deleted IS NULL) AND a.banned=0
              AND (c.embedded_character_id IS NULL OR c.embedded_character_id=c.character_id)
              AND (c.legacy_char_id IS NULL OR c.legacy_char_id=c.character_id)
              AND length(c.character_name) BETWEEN 1 AND 256
              AND length(a.legacy_key) BETWEEN 1 AND 256 LIMIT 2"""
# Only the selected parent. Keep a damaged member in the result for rejection.
ROWS = f"""SELECT s.type_id,s.trained_level,s.trained_skill_points,
                  CASE WHEN s.owner_id=o.character_id AND s.member_key=CAST(s.type_id AS TEXT)
                    THEN 1 ELSE 0 END
           FROM main.character_skill_owners AS o JOIN main.character_skills AS s ON s.parent_id=o.row_id
           WHERE o.character_id=? LIMIT {MAX+1}"""


def loading(provider, char_id, *, hangar):
    """Keep synchronous data access bounded to this worker's one request."""
    handle = _REQUESTED.set(char_id if hangar else None)
    try:
        return provider.get_character_detail(char_id)
    finally:
        _REQUESTED.reset(handle)


def wanted(char_id):
    return type(char_id) is int and char_id > 0 and _REQUESTED.get() == char_id


@contextmanager
def shared_display(char_id):
    handle = _DISPLAY.set(char_id)
    try:
        yield
    finally:
        _DISPLAY.reset(handle)


def for_display(char_id):
    return wanted(char_id) and _DISPLAY.get() == char_id


def hash_text(value):
    return sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Facts:
    identity: tuple
    skills: tuple
    assets: inventory.Inventory
    photo: object = field(default=None,repr=False,compare=False)
    labels: tuple = field(default=(),repr=False,compare=False)


def _positive(value):
    return type(value) is int and 0 < value <= 9007199254740991


def _validated(rows):
    if type(rows) is not list or not 1 <= len(rows) <= MAX:
        return ()
    result = {}
    for row in rows:
        if type(row) not in (list, tuple) or len(row) != 4:
            return ()
        sid,level,points,owned = row
        if not (_positive(sid) and sid not in result and type(level) is int and 0 <= level <= 5
                and type(points) is int and 0 <= points <= 9007199254740991
                and type(owned) is int and owned == 1):
            return ()
        result[sid] = (sid,level,points)
    return tuple(sorted(result.values()))


def _facts(person, rows, char_id, inventory=None, photo=None, root=None, labels=None):
    from .pilot_inventory import read
    if type(person) not in (list, tuple) or len(person) != 6:
        raise ValueError("Missing pilot attribution")
    cid,owner,name,account,corp,station = person
    if not (_positive(cid) and cid == char_id and _positive(owner) and type(name) is str
            and 1 <= len(name) <= 256 and type(account) is str and len(account) == 64):
        raise ValueError("Invalid pilot attribution")
    validated=_validated(rows)
    return Facts((cid,owner,name,account,corp if _positive(corp) else None,
                  station if _positive(station) else None), validated, read(cid,station,inventory),
                 pilot_portrait.native(root,cid) if root is not None else pilot_portrait.projected(photo,cid),
                 skill_labels(root,labels,validated))


def native(connection,char_id,data,root=None):
    if not wanted(char_id):
        return
    # Incoming JSON is untrusted. Never use a field supplied by character data.
    data.pop(FIELD,None)
    if connection.execute("PRAGMA application_id").fetchone()[0] != SHARED_STORE_APPLICATION_ID:
        return
    schema = connection.execute("PRAGMA user_version").fetchone()[0]
    if schema not in TABLES:
        return
    tables = {name:hash_text(sql) for name,sql in connection.execute(CATALOG)}
    if tables != TABLES[schema]:
        raise ValueError("Unverified pilot tables")
    person, = connection.execute(PERSON,(char_id,)).fetchall()
    person = list(person)
    person[3] = hash_text(person[3])
    packet = inventory.native(connection,char_id,schema,hash_text)
    data[FIELD] = _facts(person,connection.execute(ROWS,(char_id,)).fetchall(),char_id,packet,root=root)


def unpack(pilot, raw):
    if type(raw) is not dict:
        raise ValueError
    data = dict(raw)
    facts = data.pop(FIELD,None)
    if facts is None:
        return data,(),None,None
    if type(facts) is not Facts or facts.identity[:4] != (
            pilot.char_id,pilot.account,pilot.name,hash_text(pilot.username)):
        raise ValueError("Pilot changed")
    return data,facts.skills,*facts.identity[4:]


def projected(payload, char_id, mapper):
    """Only numeric skill rows pass the display projector, never raw skill data."""
    result = mapper(payload)
    if not result:
        return result
    if set(result) != {char_id}:
        raise ValueError("Unexpected pilots")
    packet = payload.get("training")
    if type(packet) is not dict or set(packet) != {"person","rows","inventory","photo","labels"}:
        raise ValueError("Missing selected pilot")
    result[char_id][FIELD] = _facts(packet["person"],packet["rows"],char_id,packet["inventory"],packet["photo"],labels=packet["labels"])
    return result


def display_script(base):
    """Variant of the existing allowlisted script. No profile or player input in code."""
    old = "process.stdout.write(JSON.stringify({players}));"
    if base.count(old) != 1:
        raise ValueError("Unknown display program")
    prelude = "const scope = "+json.dumps(dict(app=SHARED_STORE_APPLICATION_ID,catalog=CATALOG,person=PERSON,sql=ROWS,tables=TABLES,inventory=inventory.spec()),
                                             separators=(",",":"))+";\n"
    body = r"""
    if (db.pragma("application_id",{simple:true}) !== scope.app || !id || players.length !== 1)
      throw Error("No selected pilot");
    const sha = value => require("node:crypto").createHash("sha256").update(value).digest("hex");
    const shape = scope.tables[db.pragma("user_version",{simple:true})];
    const ddl = db.prepare(scope.catalog).all();
    if (!shape || ddl.length !== 4 || ddl.some(row => sha(row.sql) !== shape[row.name]))
      throw Error("Unexpected pilot tables");
    const people = db.prepare(scope.person).raw().all(id);
    if (people.length !== 1) throw Error("Uncertain pilot");
    const person = people[0];
    person[3] = sha(person[3]);
    const training = {person,rows:db.prepare(scope.sql).raw().all(id)};
    """+inventory.NODE+pilot_portrait.NODE+CATALOGUE_NODE+"""
    process.stdout.write(JSON.stringify({players,training}));
    """
    return base.replace(old,prelude+body)


# Names are optional. Accept only the reviewed public (type, name, group)
# list. Installation metadata, private labels and unrecognized rows stay local.
CATALOGUE_SHA = "aa1fe97915e44dfdc37cc8ae29ce12d3eccbd69b8b72850de1111c664b487a61"


def skill_labels(root, packet, skills):
    if not skills:
        return ()
    try:
        if root is not None:
            from pathlib import Path
            import stat
            base = Path(root)
            if not base.is_absolute():
                return ()
            location = base / "data" / "skillTypes"
            for d in (*reversed(location.parents),location):
                meta = d.lstat()
                if not stat.S_ISDIR(meta.st_mode) or getattr(meta, "st_file_attributes", 0) & 1024:
                    return ()
            member = location / "data.json"
            if member.lstat().st_size > 512*1024:
                return ()
            raw = pilot_portrait._read(member)
            if not raw or len(raw)>512*1024:
                return ()
            records = json.loads(raw)["skills"]
            if type(records) is not list or len(records)!=590:
                return ()
            packet = sorted([[s["typeID"],s["name"],s["groupName"]] for s in records])
        if type(packet) is not list or len(packet)!=590:
            return ()
        if not all(type(v) is list and len(v)==3 and _positive(v[0]) and
                all(type(s) is str and 0<len(s)<=96 and s.isprintable() for s in v[1:]) for v in packet):
            return ()
        if hash_text(json.dumps(packet,separators=(",",":"),ensure_ascii=False))!=CATALOGUE_SHA:
            return ()
        ids = {row[0] for row in skills}
        return tuple(tuple(r) for r in packet if r[0] in ids)
    except (OSError,ValueError,TypeError,KeyError,OverflowError,RuntimeError):
        return ()


CATALOGUE_NODE = """
    training.labels = null;
    try {
      const path = require('node:path');
      const file = path.join(root,'data','skillTypes','data.json');
      if (fs.realpathSync.native(file)!==file) throw Error();
      const before=fs.lstatSync(file,{bigint:true});
      if(!before.isFile() || before.nlink!==1n || before.size<1n || before.size>524288n) throw Error();
      const fd=fs.openSync(file,fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW|fs.constants.O_NONBLOCK);
      try {
        const same=x=>['dev','ino','size','mtimeNs','nlink'].every(k=>x[k]===before[k]);
        const bytes=Buffer.alloc(Number(before.size));
        if(!same(fs.fstatSync(fd,{bigint:true})) ||
           !readPilotBytes(fd,bytes) ||
           !same(fs.fstatSync(fd,{bigint:true})) || !same(fs.lstatSync(file,{bigint:true})) || fs.realpathSync.native(file)!==file) throw Error();
        const records=JSON.parse(bytes.toString('utf8')).skills;
        if(!Array.isArray(records)||records.length!==590) throw Error();
        const rows=records.map(s=>[s.typeID,s.name,s.groupName]).sort((a,b)=>a[0]-b[0]);
        if(sha(JSON.stringify(rows))==='CATALOGUE_SHA') training.labels=rows;
      } finally { fs.closeSync(fd); }
    } catch (_) { training.labels=null; }
""".replace("CATALOGUE_SHA",CATALOGUE_SHA)

