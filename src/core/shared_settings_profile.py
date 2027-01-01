"""Copy an explicitly selected EVE UI profile without copying login identity.

The supported client's SettingsSvc selects numeric account and character DAT
files by the authenticated session IDs. Their contents are preference groups;
we preserve those opaque bytes and write them under each destination's own IDs.
Anonymous caches, prefs.ini, credentials, and launch arguments are never copied.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import uuid

from .. import config
from . import platform
from .profiles import _is_directory_link, _path_entry_exists
from .shared_client_settings import SharedSettingsError, SharedClientSettings, _prepare_shared_settings_binding
from . import shared_drone_settings

_MAX_FILE_SIZE = 16 * 1024 * 1024
# The verified client's blue.marshal empty dictionary, not an anonymous cache.
_EMPTY_SETTINGS = bytes.fromhex("7e000000001600")
_SELECT_PROFILE = ("Choose a character profile for the current EveJS server.\n"
                   "Open Settings > Client, select the shared character again and save.")


@dataclass(frozen=True)
class PreviousProfile:
    """Read-only import namespace proven by a completed playthrough transfer."""
    evejs_root: str
    target_identity: str | None = None
    storage_identity: str | None = None

    def namespaces(self):
        """Prefer the playthrough's store, then its pre-2.1.13 Proton key."""
        yield self
        if self.storage_identity is not None and self.target_identity is not None:
            yield replace(self, storage_identity=None)


@dataclass(frozen=True)
class SharedSettingsSource:
    username: str
    account_id: int
    character_id: int
    evejs_root: str

    @classmethod
    def from_config(cls, value: object) -> SharedSettingsSource | None:
        normalized = config.normalize_shared_settings_source(value)
        return cls(**normalized) if normalized else None

    def as_dict(self) -> dict:
        return {"username": self.username, "account_id": self.account_id,
                "character_id": self.character_id, "evejs_root": self.evejs_root}


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_file(path: Path) -> bytes:
    if not path.is_file() or _is_directory_link(path) or path.stat().st_size > _MAX_FILE_SIZE:
        raise SharedSettingsError("The selected character profile is unavailable or unsupported.")
    data = path.read_bytes()
    if len(data) > _MAX_FILE_SIZE:
        raise SharedSettingsError("The selected character profile is unavailable or unsupported.")
    return data


def _atomic_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".shared-profile-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _profile_identity(source: SharedSettingsSource, evejs_root: str,
                      target_identity: str | None, storage_identity: str | None) -> dict:
    if (SharedSettingsSource.from_config(source.as_dict()) != source
            or os.path.normcase(str(Path(source.evejs_root).resolve())) != os.path.normcase(str(Path(evejs_root).resolve()))):
        raise SharedSettingsError(_SELECT_PROFILE)
    if storage_identity is None:
        return {"source": source.as_dict(), "serverRoot": os.path.normcase(str(Path(evejs_root).resolve())),
                "targetIdentity": target_identity}
    _check_storage_identity(storage_identity)
    return {"source": {"username": source.username, "account_id": source.account_id,
                       "character_id": source.character_id}, "storageIdentity": storage_identity}


def _check_storage_identity(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"installation-groups:[0-9a-f]{64}", value):
        raise SharedSettingsError("The shared character settings could not be verified.")


def _storage_root(profile_tq: Path, requested: Path | None) -> Path:
    return Path(requested) if requested is not None else profile_tq.parent.parent.parent / "SharedProfiles"


def _legacy_storage_roots(profile_tq: Path, requested: Path | None) -> tuple[Path, ...]:
    roots = [profile_tq.parent.parent.parent / "SharedProfiles"]
    if requested is not None:
        root = Path(requested)
        roots.extend((root, root.parent / "Profiles-exact-accounts" / "SharedProfiles"))
    return tuple(dict.fromkeys(roots))


def _usable_main(path: Path, source: SharedSettingsSource) -> bool:
    if not path.exists():
        return False
    if _is_directory_link(path) or os.path.normcase(str(path.resolve())) != os.path.normcase(str(path.absolute())):
        raise SharedSettingsError("The shared profile backup folder is redirected.")
    return all((path / name).is_file() for name in
               (f"core_user_{source.account_id}.dat", f"core_char_{source.character_id}.dat"))


def _legacy_main_folders(profile_tq: Path, source: SharedSettingsSource, evejs_root: str,
                         target_identity: str | None, storage_root: Path | None) -> tuple[Path, ...]:
    """Only import the exact current runtime's legacy namespaces, never guessed worlds."""
    identity = _profile_identity(source, evejs_root, target_identity, None)
    folders = []
    for base in _legacy_storage_roots(profile_tq, storage_root):
        path = base / _digest(_json_bytes(identity)) / "main"
        if _usable_main(path, source):
            folders.append(path)
    return tuple(folders)


def _safe_storage(path: Path) -> None:
    if _path_entry_exists(path) and _is_directory_link(path):
        raise SharedSettingsError("The shared profile backup folder is redirected.")
    if os.path.normcase(str(path.resolve())) != os.path.normcase(str(path.absolute())):
        raise SharedSettingsError("The shared profile backup folder is redirected.")
    path.mkdir(parents=True, exist_ok=True)


def _automatic_identity(settings_folder, evejs_root, target_identity, storage_identity):
    folder = os.path.normcase(str(settings_folder.resolve()))
    if storage_identity is not None:
        _check_storage_identity(storage_identity)
        return {"settingsFolder": folder, "storageIdentity": storage_identity}
    return {"settingsFolder": folder, "serverRoot": os.path.normcase(str(Path(evejs_root).resolve())),
            "targetIdentity": target_identity}


def _automatic_marker(storage, identity):
    return storage / ("automatic-source-" + _digest(_json_bytes(identity)) + ".json")


def _read_automatic(marker, identity, *, expected_root=None):
    try:
        data = json.loads(_read_file(marker))
        source = SharedSettingsSource.from_config(data.get("source"))
        if data.get("schemaVersion") != 1 or data.get("identity") != identity or source is None:
            raise ValueError("invalid automatic source")
        if expected_root is not None and Path(source.evejs_root) != Path(expected_root):
            raise ValueError("wrong automatic source")
        return source
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise SharedSettingsError("The saved shared character profile could not be verified.") from exc


def resolve_shared_profile_source(
    profile_tq: Path, settings_folder: Path, requested: SharedSettingsSource | None,
    *, account_id: int, character_id: int, evejs_root: str, custom_folder: bool = False,
    target_identity: str | None = None, initialize: bool = True,
    storage_identity: str | None = None, storage_root: Path | None = None,
    previous: PreviousProfile | None = None,
) -> SharedSettingsSource:
    """Persist the first launched character as the automatic managed source."""
    from .overview_patch import is_eve_client_running

    if requested is not None:
        return requested
    if custom_folder:
        raise SharedSettingsError(_SELECT_PROFILE)
    identity = _automatic_identity(settings_folder, evejs_root, target_identity, storage_identity)
    storage = _storage_root(profile_tq, storage_root)
    with platform.serialize_evejs_client_trust_and_spawn():
        _safe_storage(storage)
        marker = _automatic_marker(storage, identity)
        if _path_entry_exists(marker):
            source = _read_automatic(marker, identity)
            return replace(source, evejs_root=evejs_root) if storage_identity is not None else source
        legacy_source = None
        if storage_identity is not None:
            for legacy in _legacy_storage_roots(profile_tq, storage_root):
                old_identity = {"settingsFolder": os.path.normcase(str((legacy.parent / "SharedSettings").resolve())),
                                "serverRoot": os.path.normcase(str(Path(evejs_root).resolve())),
                                "targetIdentity": target_identity}
                old_marker = legacy / ("automatic-source-" + _digest(_json_bytes(old_identity)) + ".json")
                if not old_marker.exists():
                    continue
                try:
                    if os.path.normcase(str(legacy.resolve())) != os.path.normcase(str(legacy.absolute())):
                        raise ValueError("redirected automatic source")
                    data = json.loads(_read_file(old_marker))
                    saved = SharedSettingsSource.from_config(data.get("source"))
                    if (data.get("schemaVersion") != 1 or data.get("identity") != old_identity or saved is None
                            or os.path.normcase(str(Path(saved.evejs_root).resolve())) != old_identity["serverRoot"]):
                        raise ValueError("invalid automatic source")
                    if legacy_source is not None and legacy_source != saved:
                        raise ValueError("ambiguous automatic source")
                    legacy_source = saved
                except (OSError, ValueError, TypeError, AttributeError) as exc:
                    raise SharedSettingsError("The saved shared character profile could not be verified.") from exc
        if previous is not None and legacy_source is None:
            for prior in previous.namespaces():
                previous_id = _automatic_identity(settings_folder, prior.evejs_root,
                                                  prior.target_identity, prior.storage_identity)
                previous_marker = _automatic_marker(storage, previous_id)
                if _path_entry_exists(previous_marker):
                    saved = _read_automatic(previous_marker, previous_id, expected_root=prior.evejs_root)
                    legacy_source = replace(saved, evejs_root=evejs_root)
                    break
        if legacy_source is not None and not initialize:
            return legacy_source
        if not initialize:
            raise SharedSettingsError(_SELECT_PROFILE)
        if is_eve_client_running():
            raise SharedSettingsError("Close EVE clients before applying the selected shared character profile.")
        source = legacy_source or SharedSettingsSource.from_config({"username": profile_tq.parent.name,
            "account_id": account_id, "character_id": character_id, "evejs_root": evejs_root})
        if source is None:
            raise SharedSettingsError(_SELECT_PROFILE)
        _atomic_bytes(marker, _json_bytes({"schemaVersion": 1, "identity": identity, "source": source.as_dict()}))
        return source


def _verified_numbered_setting(path: Path) -> bytes:
    data = _read_file(path)
    if len(data) < 7 or not data.startswith(b"~"):
        raise SharedSettingsError("The EVE client preference file could not be verified.")
    return data


def copy_missing_numbered_settings(
    source: Path, destination: Path, account_id: int | None, character_id: int | None,
) -> None:
    """Carry saved UI preferences forward to a shorter launch path."""
    if type(account_id) is not int or not 0 < account_id < 2**63 or not source.is_dir():
        return
    _safe_storage(destination)
    names = [f"core_user_{account_id}.dat"]
    if type(character_id) is int and 0 < character_id < 2**63:
        names.append(f"core_char_{character_id}.dat")
    for name in names:
        before, after = source / name, destination / name
        if before.is_file() and not os.path.lexists(after):
            _replace_settings({after: _verified_numbered_setting(before)}, destination / ".evejs-launcher")


def _replace_settings(changes: dict[Path, bytes | None], storage: Path) -> tuple[str, ...]:
    """Back up every changed file before a bounded, recoverable replacement."""
    before: dict[Path, bytes | None] = {}
    for path, wanted in changes.items():
        if _path_entry_exists(path) and (not path.is_file() or _is_directory_link(path)):
            raise SharedSettingsError("The shared character settings could not be verified.")
        existing = _read_file(path) if path.exists() else None
        if existing != wanted:
            before[path] = existing
    if not before:
        return ()
    backups = storage / "backups"
    _safe_storage(backups)
    receipt = {"schemaVersion": 1, "files": []}
    for path, data in before.items():
        digest = _digest(data) if data is not None else None
        if data is not None:
            backup = backups / (digest + ".bin")
            if backup.exists():
                if _read_file(backup) != data:
                    raise SharedSettingsError("The shared profile backup could not be verified.")
            else:
                _atomic_bytes(backup, data)
        receipt["files"].append({"path": str(path), "beforeSha256": digest,
                                 "afterSha256": _digest(changes[path]) if changes[path] is not None else None})
    _atomic_bytes(backups / (uuid.uuid4().hex + ".json"), _json_bytes(receipt))
    applied: list[Path] = []
    try:
        for path in before:
            wanted = changes[path]
            if wanted is None:
                path.unlink(missing_ok=True)
            else:
                _atomic_bytes(path, wanted)
            applied.append(path)
        for path in applied:
            wanted = changes[path]
            if (path.exists() if wanted is None else _read_file(path) != wanted):
                raise SharedSettingsError("The shared character settings could not be verified.")
    except Exception:
        for path in reversed(applied):
            if before[path] is None:
                path.unlink(missing_ok=True)
            else:
                _atomic_bytes(path, before[path])
        raise
    return tuple(path.name for path in applied)


def _load_snapshot(storage: Path, identity: dict) -> tuple[dict[str, bytes], dict] | None:
    manifest = storage / "active.json"
    if not manifest.exists():
        return None
    try:
        data = json.loads(_read_file(manifest))
        revision = data["revision"]
        hashes = data["hashes"]
        allowed = {"character.dat", "account.dat", "core_public__.yaml", "core_public__.dat"}
        if (data.get("schemaVersion") != 1 or data.get("identity") != identity
                or not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision)
                or not isinstance(hashes, dict) or not {"character.dat", "account.dat"} <= hashes.keys()
                or not hashes.keys() <= allowed or len(hashes) > 3
                or _digest(_json_bytes(hashes)) != revision):
            raise ValueError("invalid snapshot")
        folder = storage / revision
        if not folder.is_dir() or _is_directory_link(folder):
            raise ValueError("redirected snapshot")
        files = {name: _read_file(folder / name) for name in hashes}
        if any(_digest(files[name]) != digest for name, digest in hashes.items()):
            raise ValueError("snapshot hash mismatch")
        return files, data
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SharedSettingsError("The saved shared character profile could not be verified.") from exc


def prepare_shared_character_profile(
    profile_tq: Path, settings_folder: Path, source: SharedSettingsSource,
    *, account_id: int, character_id: int, evejs_root: str, custom_folder: bool = False,
    target_identity: str | None = None, automatic_source: bool = False,
    destination_folder: Path | None = None, import_folder: str = "",
    personal_account_settings: bytes | None = None,
    storage_identity: str | None = None, storage_root: Path | None = None,
) -> tuple[str, ...]:
    """Apply a stable source snapshot before this account's client is spawned.

    Refresh the source only with every EVE client closed. Later group launches
    reuse that immutable snapshot and modify only the account being launched.
    """
    from .overview_patch import is_eve_client_running

    if (SharedSettingsSource.from_config(source.as_dict()) != source
            or os.path.normcase(str(Path(source.evejs_root).resolve())) != os.path.normcase(str(Path(evejs_root).resolve()))
            or any(type(identifier) is not int or not 0 < identifier < 2**63 for identifier in (account_id, character_id))):
        raise SharedSettingsError(_SELECT_PROFILE)
    folder = settings_folder.resolve(strict=True)
    destination = destination_folder.resolve(strict=True) if destination_folder is not None else folder
    identity = {**_profile_identity(source, evejs_root, target_identity, storage_identity),
                "settingsFolder": os.path.normcase(str(folder))}
    storage = _storage_root(profile_tq, storage_root) / _digest(_json_bytes(identity))
    with platform.serialize_evejs_client_trust_and_spawn():
        _safe_storage(storage)
        snapshot = _load_snapshot(storage, identity)
        running = is_eve_client_running()
        if running and snapshot is None:
            raise SharedSettingsError("Close EVE clients before applying the selected shared character profile.")
        fresh = snapshot is None
        if not running:
            source_char = f"core_char_{source.character_id}.dat"
            source_user = f"core_user_{source.account_id}.dat"
            source_folder = folder
            if fresh and not all((folder / name).is_file() for name in (source_char, source_user)):
                source_profile = profile_tq.parent.parent / source.username / "tq"
                source_folder = platform.get_eve_settings_path(str(source_profile)).resolve()
                if import_folder:
                    legacy = Path(import_folder).resolve()
                    if all((legacy / name).is_file() for name in (source_char, source_user)):
                        source_folder = legacy
            source_exists = all((source_folder / name).is_file() for name in (source_char, source_user))
            if not source_exists and not (fresh and automatic_source):
                raise SharedSettingsError("Launch the selected source character once in Separate mode, then close EVE and select its shared profile.")
            files = {"character.dat": _read_file(source_folder / source_char) if (source_folder / source_char).is_file() else _EMPTY_SETTINGS,
                     "account.dat": _read_file(source_folder / source_user) if (source_folder / source_user).is_file() else _EMPTY_SETTINGS}
            if any(not files[name].startswith(b"\x7e") for name in ("character.dat", "account.dat")):
                raise SharedSettingsError("The selected character profile is unavailable or unsupported.")
            public = next((name for name in ("core_public__.yaml", "core_public__.dat")
                           if (source_folder / name).is_file()), None)
            if public:
                files[public] = _read_file(source_folder / public)
            hashes = {name: _digest(data) for name, data in files.items()}
            revision = _digest(_json_bytes(hashes))
            saved = storage / revision
            _safe_storage(saved)
            for name, data in files.items():
                path = saved / name
                if path.exists():
                    if _read_file(path) != data:
                        raise SharedSettingsError("The saved shared character profile could not be verified.")
                else:
                    _atomic_bytes(path, data)
            manifest = {"schemaVersion": 1, "identity": identity, "revision": revision, "hashes": hashes}
        else:
            files, manifest = snapshot
            source_folder = folder
        try:
            if ((account_id,character_id)!=(source.account_id,source.character_id)
                    and (personal_account_settings is None or not shared_drone_settings.has_drone_settings(personal_account_settings))
                    and shared_drone_settings.has_drone_settings(files['account.dat'])):
                # Shared layout does not assign another pilot's drones.
                personal_account_settings=shared_drone_settings.empty_personal()
            account_settings = shared_drone_settings.merge(files["account.dat"], personal_account_settings)
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise SharedSettingsError("The shared character settings could not be verified.") from exc
        changes = {destination / f"core_char_{character_id}.dat": files["character.dat"],
                   destination / f"core_user_{account_id}.dat": account_settings}
        # Only the source's own client writes its persistent main copy. Never
        # reset it to an older snapshot when it relaunches beside other clients.
        if destination == folder and not fresh and running and (account_id, character_id) == (source.account_id, source.character_id):
            changes = {}
        if destination != folder or (fresh and source_folder != folder):
            for name in ("core_public__.yaml", "core_public__.dat"):
                if name in files:
                    changes[destination / name] = files[name]
                elif any(key.startswith("core_public__.") for key in files) and (destination / name).exists():
                    changes[destination / name] = None
        if fresh and source_folder != folder:
            # Preserve the chosen source in the managed folder, so changes it
            # saves there become the next snapshot after all clients close.
            changes[folder / f"core_char_{source.character_id}.dat"] = files["character.dat"]
            changes[folder / f"core_user_{source.account_id}.dat"] = (
                account_settings if destination==folder and account_id==source.account_id else files['account.dat'])
            for name in ("core_public__.yaml", "core_public__.dat"):
                if name in files:
                    changes[folder / name] = files[name]
        changed = _replace_settings(changes, storage)
        if not running:
            _atomic_bytes(storage / "active.json", _json_bytes(manifest))
        return changed


def shared_profile_main_folder(
    profile_tq: Path, source: SharedSettingsSource, *, evejs_root: str,
    target_identity: str | None = None,
    storage_identity: str | None = None, storage_root: Path | None = None,
) -> Path:
    """Resolve the same persistent source folder for launches and mod settings."""
    identity = _profile_identity(source, evejs_root, target_identity, storage_identity)
    return _storage_root(profile_tq, storage_root) / _digest(_json_bytes(identity)) / "main"


def prepare_shared_profile_launch(
    profile_tq: Path, requested: SharedSettingsSource | None,
    *, account_id: int, character_id: int, evejs_root: str, host: str = "127.0.0.1",
    target_identity: str | None = None, legacy_folder: str = "",
    storage_identity: str | None = None, storage_root: Path | None = None,
    previous: PreviousProfile | None = None,
) -> SharedClientSettings:
    """Give the source a persistent profile and followers a fresh shared layout.

    A private named profile also isolates public preferences and other
    characters on the source's account. Drone groups and graphics overrides stay personal;
    no follower can write the baseline.
    """
    with platform.serialize_evejs_client_trust_and_spawn():
        managed = _storage_root(profile_tq, storage_root).parent / "SharedSettings"
        _safe_storage(managed)
        source = resolve_shared_profile_source(profile_tq, managed, requested, account_id=account_id,
            character_id=character_id, evejs_root=evejs_root, target_identity=target_identity,
            storage_identity=storage_identity, storage_root=storage_root, previous=previous)
        main = shared_profile_main_folder(profile_tq, source, evejs_root=evejs_root,
            target_identity=target_identity, storage_identity=storage_identity, storage_root=storage_root)
        storage = main.parent
        _safe_storage(main)
        is_source = (source.account_id, source.character_id) == (account_id, character_id)
        destination = main if is_source else storage / "sessions" / uuid.uuid4().hex
        _safe_storage(destination)
        legacy_mains = (_legacy_main_folders(profile_tq, source, evejs_root, target_identity, storage_root)
                        if storage_identity is not None else ())
        if previous is not None and (not is_source or not _usable_main(main, source)):
            for prior in previous.namespaces():
                folder = shared_profile_main_folder(profile_tq, replace(source, evejs_root=prior.evejs_root),
                    evejs_root=prior.evejs_root, target_identity=prior.target_identity,
                    storage_identity=prior.storage_identity, storage_root=storage_root)
                if folder != main and _usable_main(folder, source):
                    legacy_mains = (*legacy_mains, folder)
                    break
        legacy_storages = tuple(path.parent for path in legacy_mains)
        personal = None
        if storage_identity is not None:
            from .native_drone_profiles import read_personal_settings
            personal=read_personal_settings(_storage_root(profile_tq,storage_root),storage_identity,account_id,character_id)
        if personal is None and not is_source:
            personal = _previous_drone_settings(
                storage, profile_tq, main, source, account_id, character_id,
                legacy_storages=legacy_storages)
        prepare_shared_character_profile(profile_tq, main, source, account_id=account_id,
            character_id=character_id, evejs_root=evejs_root, target_identity=target_identity,
            automatic_source=requested is None, destination_folder=destination,
            import_folder=str(legacy_mains[0]) if legacy_mains else legacy_folder or str(managed),
            personal_account_settings=personal, storage_identity=storage_identity, storage_root=storage_root)
        # A different destination gets a different alias, avoiding live rebinding
        # when other accounts (or another character on this account) are running.
        name = "EveJSLauncherShared_" + _digest(os.path.normcase(str(destination)).encode("utf-8"))[:16]
        if not is_source:
            baseline = _restore_session_graphics(storage, destination, account_id, character_id, legacy_storages)
        result = _prepare_shared_settings_binding(profile_tq, destination, host=host, profile_name=name)
        if not is_source:
            personal_root = storage / "pilots"
            _safe_storage(personal_root)
            _atomic_bytes(personal_root / f"{account_id}-{character_id}.json", _json_bytes({
                "schemaVersion": 1, "accountID": account_id, "characterID": character_id,
                "session": destination.name, "graphicsBaseline": baseline,
            }))
        if storage_identity is not None:
            from .native_drone_profiles import remember_personal_settings
            remember_personal_settings(_storage_root(profile_tq,storage_root),storage_identity,
                                       account_id,character_id,destination)
        return result


def _previous_session(storage: Path, account_id: int, character_id: int) -> tuple[Path, dict] | None:
    personal_root = storage / "pilots"
    if _path_entry_exists(personal_root) and _is_directory_link(personal_root):
        raise SharedSettingsError("The shared profile backup folder is redirected.")
    marker = personal_root / f"{account_id}-{character_id}.json"
    char_name = f"core_char_{character_id}.dat"
    if _path_entry_exists(storage / "sessions") and _is_directory_link(storage / "sessions"):
        raise SharedSettingsError("The shared profile backup folder is redirected.")
    if marker.exists():
        try:
            record = json.loads(_read_file(marker))
            session = record["session"]
            if (record.get("schemaVersion") != 1 or type(record.get("accountID")) is not int
                    or type(record.get("characterID")) is not int
                    or (record["accountID"], record["characterID"]) != (account_id, character_id)
                    or not isinstance(session, str) or not re.fullmatch(r"[0-9a-f]{32}", session)):
                raise ValueError("Invalid personal profile record")
            previous = storage / "sessions" / session
            if (_is_directory_link(previous) or not (previous / char_name).is_file()
                    or _is_directory_link(previous / char_name)):
                raise ValueError("Missing personal profile")
            return previous, record
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SharedSettingsError("The shared character settings could not be verified.") from exc
    return None


def _restore_session_graphics(storage: Path, destination: Path, account_id: int, character_id: int,
                              legacy_storages: tuple[Path, ...] = ()) -> dict:
    from .profile_graphics import personal_graphics

    public = destination / "core_public__.yaml"
    if not public.exists() and (destination / "core_public__.dat").exists():
        return {}
    source = _read_file(public if public.exists() else Path(__file__).parent / "template_settings" / public.name)
    previous = _previous_session(storage, account_id, character_id)
    if previous is None:
        for legacy in legacy_storages:
            previous = _previous_session(legacy, account_id, character_id)
            if previous is not None:
                break
    saved, baseline = b"", None
    if previous:
        folder, record = previous
        baseline = record.get("graphicsBaseline")
        if isinstance(baseline, dict) and (folder / public.name).is_file():
            saved = _read_file(folder / public.name)
    merged, defaults = personal_graphics(source, saved, baseline)
    if merged != source:
        _atomic_bytes(public, merged)
    return defaults


def _previous_drone_settings(storage: Path, profile_tq: Path, main: Path,
                             source: SharedSettingsSource, account_id: int, character_id: int,
                             *, legacy_storages: tuple[Path, ...] = (), include_separate: bool = True) -> bytes | None:
    """Read the last session or recover pre-marker drone groups from older profiles."""
    user_name = f"core_user_{account_id}.dat"
    char_name = f"core_char_{character_id}.dat"
    session = _previous_session(storage, account_id, character_id)
    if session:
        return _read_file(session[0] / user_name)

    for legacy in legacy_storages:
        if legacy == storage:
            continue
        data = _previous_drone_settings(legacy, profile_tq, legacy / "main", source,
                                       account_id, character_id, include_separate=False)
        if data is not None:
            return data

    sessions = storage / "sessions"
    if _path_entry_exists(sessions) and _is_directory_link(sessions):
        raise SharedSettingsError("The shared profile backup folder is redirected.")
    candidates = []
    if sessions.is_dir():
        # Bounded one-time migration. Subsequent launches use the pointer above.
        folders = list(sessions.iterdir())
        if len(folders) > 8192:
            raise SharedSettingsError("The shared character settings could not be verified.")
        for previous in folders:
            if (re.fullmatch(r"[0-9a-f]{32}", previous.name) and previous.is_dir()
                    and not _is_directory_link(previous) and (previous / char_name).is_file()
                    and (previous / user_name).is_file()):
                candidates.append(previous / user_name)
    separate = platform.get_eve_settings_path(str(profile_tq)) / user_name
    if include_separate and separate.is_file() and not _is_directory_link(separate):
        candidates.append(separate)
    candidates.sort(key=lambda path: path.stat().st_mtime_ns, reverse=True)
    template_file = main / f"core_user_{source.account_id}.dat"
    template = _read_file(template_file) if template_file.exists() else None
    try:
        template_signature = shared_drone_settings.signature(template) if template and shared_drone_settings.has_drone_settings(template) else None
        latest = None
        for candidate in candidates:
            data = _read_file(candidate)
            if not shared_drone_settings.has_drone_settings(data):
                continue
            signature = shared_drone_settings.signature(data)
            if latest is None:
                latest = data
            if signature != template_signature:
                return data
        return latest
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise SharedSettingsError("The shared character settings could not be verified.") from exc
