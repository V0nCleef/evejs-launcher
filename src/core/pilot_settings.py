"""Session-only preference clipboard. Never copy a login, public cache or save."""
from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from functools import wraps
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
from types import SimpleNamespace
from uuid import uuid4

from . import pilot_transaction as tx
from . import save_migration_client_settings as migration
from . import shared_drone_settings as drone
from .character_visibility import visibility_ids
from .client_autologin import _read_client_build
from .evejs_compatibility import STOCK_CLIENT_BUILD
from .host import IS_LINUX
from .overview_patch import is_eve_client_running
from .save_migration_storage import SaveMigrationError, plain

_SESSION = os.urandom(32)
_GROUPS = ("character", "account")
_FIELDS = ("evejs_root", "runtime_backend", "client_path", "client_settings_mode", "game_port",
           "linux_setup_root", "docker_compose_file", "docker_project_name", "docker_control_policy",
           "docker_keep_running_on_exit", "character_visibility_initialized", "hidden_character_ids",
           "never_hide_character_ids", "hidden_characters", "never_hide_characters", "hide_test_characters")
_CHANGED = "Playthrough, pilot or client settings changed. Review the selection again."
_UNSAFE = "The selected settings must be independent, existing local files in Separate profiles."
_BAD = "Cannot verify the numbered EVE settings. Log in with Separate profiles and close all clients."
_need = tx.need
_QUERY = """
SELECT a.account_id, a.legacy_key, a.banned, c.character_id, c.character_name, c.is_deleted,
       c.embedded_character_id, c.legacy_char_id
FROM login_accounts a LEFT JOIN character_records c ON c.account_id=a.account_id
ORDER BY a.account_id,c.character_id
"""


@dataclass(frozen=True)
class Clipboard:
    name: str
    groups: tuple[str, ...]
    entry_id: str
    _entry: str = field(repr=False)
    _pilot: tuple = field(repr=False)
    _binding: str = field(repr=False)
    _data: tuple[bytes, ...] = field(repr=False)
    _seal: str = field(repr=False)

    @property
    def source_entry(self):
        return json.loads(self._entry)


@dataclass(frozen=True)
class Review:
    names: tuple[str, ...]
    affected: tuple[str, ...]
    groups: tuple[str, ...]
    key: str = field(repr=False)


def _protected(fn):
    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except SaveMigrationError:
            raise
        except (OSError, sqlite3.Error, TypeError, ValueError, RuntimeError,
                KeyError, AttributeError, IndexError, ArithmeticError):
            raise SaveMigrationError(_BAD) from None
    return checked


def _digest(data):
    return sha256(data).hexdigest()


def _seal(value):
    return hmac.digest(_SESSION, tx.signature(value).encode(), "sha256").hex()


def _entry(entry):
    options = entry["settings"]
    _need(options.get("client_settings_mode", "separate") == "separate",
          "Choose Separate client settings in both playthroughs first.")
    _need(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", entry["id"]), _CHANGED)
    return dict(id=entry["id"], name=entry["name"],
                settings={k: options[k] for k in _FIELDS if k in options})


def _check_path(path):
    plain(path)
    _need(not path.drive.startswith("\\\\") and path.resolve(strict=True) == path, _UNSAFE)
    for part in (path, *path.parents):
        _need(not getattr(part.lstat(), "st_file_attributes", 0) & 0x400, _UNSAFE)
    return path


def _directory(folder):
    info = _check_path(folder).lstat()
    _need(stat.S_ISDIR(info.st_mode), _UNSAFE)
    return str(folder), info.st_dev, info.st_ino


def _stamp(path):
    info = _check_path(path).lstat()
    _need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, _UNSAFE)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _read(path):
    where = _directory(path.parent)
    before = _stamp(path)
    _need(7 <= before[2] <= drone.MAX_BYTES, _BAD)
    with path.open("rb") as f:
        info = os.fstat(f.fileno())
        _need((info.st_dev, info.st_ino) == before[:2], _CHANGED)
        data = f.read(before[2] + 1)
    _need(len(data) == before[2] and before == _stamp(path) and where == _directory(path.parent), _CHANGED)
    return (where, before, _digest(data)), data


def _validate(data):
    # Existing bounded data-only parser rejects programs and packed rows.
    # Expansion checks reject cyclic references before traversing drone leaves.
    drone.dumps(drone.loads(data))


def _merge(template, personal):
    # Never carry a source's drone assignments into a new account. The merge
    # helper also preserves the destination's per-ship favourites.
    source = drone.signature(template)
    wanted = drone.signature(personal)
    if source == wanted:
        return template
    if not drone._leaves(personal):
        personal = drone.empty_personal()
        wanted = drone.signature(personal)
    data = drone.merge(template, personal)
    _validate(data)
    _need(drone.signature(data) == wanted, "Cannot preserve the destination's personal drone settings.")
    return data


def _ready(stores):
    _need(not tx.recovery_required(), "Complete the pending launcher recovery first.")
    _need(not is_eve_client_running(), "Close all EVE clients before copying or applying settings.")
    for store in stores:
        getattr(store, "require_offline", store.storage.require_offline)()


def _rows(store, version):
    schema = {"261126.2": 35, "261130.2": 36, "261223.2": 36}[version]
    if store.storage.runner:
        from .inventory_read import _QUERY_SCRIPT, _READER
        # The existing query-only helper verifies the immutable DB, project,
        # version, read-only mount and absence of sidecars. No pictures needed.
        script = "QUERY=" + repr(_QUERY) + "\nSCRIPT=" + repr(_QUERY_SCRIPT) + "\n" + _READER
        rows = store.storage.runner.run_with_input_parsed(
            (*store._args(False)[:-1], script), cwd=store.storage.root,
            input_bytes=json.dumps({"schema": schema, "ids": []}).encode(),
            parser=lambda raw, code: json.loads(raw) if code == 0 else None, timeout=60)
        _need(type(rows) is list and all(len(r) == 9 and r[-1] is None for r in rows), _CHANGED)
        store.require_offline()
        return [r[:-1] for r in rows]
    path = store.storage.files["game"]

    def state():
        _need(not any(os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")),
              "Start and stop the playthrough cleanly before copying client settings.")
        return _stamp(path)

    before = state()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        _need(db.execute("PRAGMA application_id").fetchone() == (0x45564744,)
              and db.execute("PRAGMA user_version").fetchone() == (schema,), _CHANGED)
        rows = db.execute(_QUERY).fetchall()
    _need(state() == before, _CHANGED)
    return rows


def _pilot(p):
    _need(all(type(n) is int and 0 < n < 2**63 for n in (p.account, p.char_id))
          and type(p.name) is str and p.name.strip() and p.name.isprintable(), _CHANGED)
    return p.account, p.char_id, p.name


def _resolve(entry, store, identity, version, selected):
    options = entry["settings"]
    client = Path(options["client_path"])
    client_key = _directory(client)
    ini = client / "start.ini"
    _need(_read_client_build(_check_path(ini)) == int(STOCK_CLIENT_BUILD),
          "Select a supported EVE client in both playthroughs.")
    install = SimpleNamespace(root=Path(options["evejs_root"]), profile_id=entry["id"], settings=options)
    names, roster, counts = {}, {}, {}
    for aid, username, banned, cid, name, deleted, embedded, legacy in _rows(store, version):
        _need(type(aid) is int and 0 < aid < 2**63 and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", username)
              and not username.endswith(".") and names.setdefault(aid, username) == username, _BAD)
        if cid is None:
            continue
        _need(type(cid) is int and 0 < cid < 2**63 and cid not in roster, _CHANGED)
        eligible = banned in (0, None) and deleted in (0, None) and embedded in (None, cid) and legacy in (None, cid)
        roster[cid] = (aid, name, eligible)
        if not deleted:
            counts[aid] = counts.get(aid, 0) + 1
    _need(len(set(names.values())) == len(names), _CHANGED)
    paths = (migration._linux_settings(install, store.storage) if IS_LINUX else
             migration._windows_settings(migration.main_location(install), tuple(names.values())))
    hidden = visibility_ids(options.get("hidden_character_ids", ()))
    shown = visibility_ids(options.get("never_hide_character_ids", ()))
    folders, bound = {}, []
    for aid, cid, name in selected:
        _need(roster.get(cid) == (aid, name, True), _CHANGED)
        test = names[aid].lower().startswith("test") or "gm" in names[aid].lower()
        legacy = not options.get("character_visibility_initialized")
        visible = (aid, cid) not in hidden and not (legacy and name in options.get("hidden_characters", ()))
        if test and options.get("hide_test_characters", True):
            visible &= (aid, cid) in shown or (legacy and name in options.get("never_hide_characters", ()))
        _need(visible, "Refresh the visible pilots before copying settings.")
        folder, = paths(names[aid])
        folders[aid] = folder
        bound.append((aid, cid, name, names[aid], _directory(folder)))
    _need(len(set(folders.values())) == len(folders), _UNSAFE)
    return folders, counts, tx.signature([identity, client_key, _stamp(ini), bound])


def _file(folder, pilot, group):
    aid, cid, _ = pilot
    return folder / (f"core_char_{cid}.dat" if group == "character" else f"core_user_{aid}.dat")


def _clipboard_key(entry, pilot, groups, binding, data):
    return _seal([entry, pilot, groups, binding, [_digest(d) for d in data]])


@_protected
def capture(entry, pilot, groups) -> Clipboard:
    entry = _entry(entry)
    selected = _pilot(pilot)
    groups = tuple(groups)
    _need(groups in (("character",), ("account",), _GROUPS), "Choose character settings, account settings or both.")
    with tx.locked_worlds(entry) as (stores, ids, versions):
        _ready(stores)
        folders, _, binding = _resolve(entry, stores[0], ids[0], versions[0], (selected,))
        data = tuple(_read(_file(folders[pilot.account], selected, group))[1] for group in groups)
        for value in data:
            _validate(value)
        _ready(stores)
        encoded = json.dumps(entry, sort_keys=True, separators=(",", ":"))
        return Clipboard(pilot.name, groups, entry["id"], encoded, selected, binding, data,
                         _clipboard_key(encoded, selected, groups, binding, data))


def _put(path, data, expected):
    _need(_directory(path.parent) == expected[0], _CHANGED)
    fd, name = tempfile.mkstemp(prefix=".pilot-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        _need(_read(path)[0] == expected, _CHANGED)
        os.replace(temporary, path)
        tx.sync_dir(path.parent)
    finally:
        if temporary.exists():
            temporary.unlink()


def _apply(changes, review, stores):
    folder = plain(tx.area().parent / "pilot-settings" / uuid4().hex)
    folder.mkdir(mode=0o700, parents=True)
    _directory(folder)
    files = []
    for path, (stamp, before, after) in changes.items():
        dest = folder / f"{len(files)}.dat"
        with dest.open("xb") as f:
            f.write(before)
            f.flush()
            os.fsync(f.fileno())
        _need(_read(dest)[1] == before, "Client settings backup could not be verified.")
        files.append(dict(path=str(path), backup=dest.name, before=_digest(before), after=_digest(after)))
    record = dict(review=review.key, files=files, state="prepared")
    manifest = folder / "manifest.json"
    tx.write_record(manifest, record)
    _need(json.loads(_check_path(manifest).read_bytes()) == record, "Client settings backup is incomplete.")
    applied = []
    try:
        _ready(stores)
        for path, (stamp, _, after) in changes.items():
            _need(not is_eve_client_running(), "Close all clients first.")
            applied.append(path)
            _put(path, after, stamp)
        _ready(stores)
        for path, (_, _, after) in changes.items():
            _need(_read(path)[1] == after, "Client settings did not verify.")
        tx.write_record(manifest, dict(record, state="verified"))
        return folder
    except Exception:
        failed = False
        for path in reversed(applied):
            stamp, before, after = changes[path]
            try:
                current, actual = _read(path)
                if actual != before:
                    _need(actual == after and current[0] == stamp[0], _CHANGED)
                    _put(path, before, current)
                _need(_read(path)[1] == before, _CHANGED)
            except Exception:
                failed = True
        state = "recovery-required" if failed else "rolled-back"
        tx.write_record(manifest, dict(record, state=state))
        message = "Check your client settings backup" if failed else "Settings unchanged or restored. Backup"
        raise SaveMigrationError(f"{message} • {folder}") from None


@_protected
def paste(entry, pilots, clipboard: Clipboard, approved=None, *, source_entry=None) -> Review | Path:
    target = _entry(entry)
    clip = clipboard
    _need(type(clip) is Clipboard and clip.entry_id == clip.source_entry["id"] and clip.name == clip._pilot[2]
          and hmac.compare_digest(clip._seal, _clipboard_key(clip._entry, clip._pilot, clip.groups, clip._binding, clip._data)),
          "Copy settings again in this launcher session.")
    same = target["id"] == clip.entry_id
    _need(same or source_entry is not None, "Select the original registered playthrough again.")
    source = target if same else _entry(source_entry)
    _need(source["id"] == clip.entry_id, _CHANGED)
    selected = tuple(sorted(_pilot(p) for p in pilots))
    _need(selected and len({p[1] for p in selected}) == len(selected), "Choose distinct target pilots.")
    _need(not same or clip._pilot not in selected, "Leave the source pilot out of the destination selection.")
    with tx.locked_worlds(*([source] if same else [source, target])) as (stores, ids, versions):
        _ready(stores)
        origin, _, source_key = _resolve(source, stores[0], ids[0], versions[0], (clip._pilot,))
        _need(source_key == clip._binding, _CHANGED)
        folders, counts, target_key = _resolve(target, stores[-1], ids[-1], versions[-1], selected)
        source_folder = origin[clip._pilot[0]]
        changes, touched, seals = {}, {}, []
        total = 0
        for pilot in selected:
            aid, _, name = pilot
            own = same and aid == clip._pilot[0]
            _need(own or not folders[aid].samefile(source_folder), _UNSAFE)
            for group, value in zip(clip.groups, clip._data, strict=True):
                if group == "account" and own:
                    continue
                path = _file(folders[aid], pilot, group)
                if path in changes:
                    _need(group == "account" and aid in touched, _UNSAFE)
                    continue
                stamp, before = _read(path)
                _validate(before)
                after = _merge(value, before) if group == "account" else value
                seals.append((str(path), stamp, _digest(after)))
                if before == after:
                    continue
                total += len(before) + len(after)
                _need(total <= 128 * 1024**2, "Select fewer pilots for one operation.")
                changes[path] = stamp, before, after
                if group == "account":
                    touched[aid] = name
        _need(changes, "These settings already match or belong to the same account.")
        affected = tuple(f"{name} • {counts[aid]} " + ("pilot" if counts[aid] == 1 else "pilots")
                         for aid, name in touched.items())
        review = Review(tuple(p[2] for p in selected), affected, clip.groups,
                        _seal([clip._seal, ids, versions, target_key, seals, affected]))
        _ready(stores)
        if approved is None:
            return review
        _need(type(approved) is Review and approved == review, _CHANGED)
        return _apply(changes, review, stores)
