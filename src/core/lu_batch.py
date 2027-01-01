"""One verified download, sequential LU updates, one durable profile switch per world."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
import json
import logging
from pathlib import Path
import shutil
import stat

from src import config
from . import public_lu_release as feed
from .installation_profiles import ensure_profiles
from .lu_installation import InstallCancelled, _check_plain
from .lu_release_archive import latest_lu_offer
from .lu_review_workspace import ReviewWorkspace
from .lu_world_update import read_world_version, recovery_pending

log = logging.getLogger(__name__)
_LU = "living_universe"
_CHANGED = "Playthrough settings changed. Close this window and check for updates again."
_HISTORY = "lu_migration_rollbacks"
_NATIVE_FIELDS = {"evejs_root", "linux_setup_root", "client_path", "lu_source_mode", "game_port", "proxy_url"}
_DOCKER_FIELDS = {"evejs_root", "docker_compose_file", "docker_project_name", "lu_source_mode",
                  "lu_docker_previous_root", "lu_docker_previous_image", "lu_docker_transaction_id"}


@dataclass(frozen=True)
class Row:
    id: str
    name: str
    backend: str
    version: str
    active: bool
    blocked: str = ""


def _identity(path):
    if not path.is_absolute():
        raise ValueError("Check the registered server folder.")
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400 or not info.st_ino:
        raise ValueError("Choose a real server folder, not a redirected folder.")
    return info.st_dev, info.st_ino


def _overlap(first, second):
    a, b = first.resolve(), second.resolve()
    return a == b or a in b.parents or b in a.parents


def _check_boundaries(identity, settings, entries):
    root, client = Path(settings["evejs_root"]), Path(settings["client_path"])
    for other in entries:
        if other["id"] == identity:
            continue
        target = other["settings"]
        if target["evejs_root"] and _overlap(root, Path(target["evejs_root"])):
            raise ValueError("Two playthroughs share or contain the same server folder.")
        if target["installation_kind"] != _LU and target["client_path"] and settings["client_path"]:
            if _overlap(client, Path(target["client_path"])):
                raise ValueError("This playthrough shares its client with Classic. Choose a separate LU client.")
        if (settings["runtime_backend"] == target["runtime_backend"] == "docker_compose"
                and settings["docker_project_name"] and settings["docker_project_name"] == target["docker_project_name"]):
            raise ValueError("Two playthroughs share the same Docker project.")


def _assert_registry(saved, expected):
    if (saved.get("installation_profile_error") or saved.get("lu_recovery_return") is not None
            or any(saved.get(k) != expected.get(k) for k in ("active_installation_profile", "installation_profiles", _HISTORY))):
        raise ValueError(_CHANGED)


def _disk(expected):
    # Check the on-disk registry and active mirror before allowing a generation switch.
    _check_plain(config.CONFIG_DIR)
    _check_plain(config.CONFIG_FILE)
    def unique(items):
        data = dict(items)
        if len(data) != len(items):
            raise ValueError(_CHANGED)
        return data
    raw = json.loads(config.CONFIG_FILE.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(raw, dict):
        raise ValueError(_CHANGED)
    _assert_registry(raw, expected)
    active = next(e["settings"] for e in expected["installation_profiles"]
                  if e["id"] == expected["active_installation_profile"])
    if any(type(raw.get(k)) is not type(v) or raw[k] != v for k, v in active.items()):
        raise ValueError(_CHANGED)
    saved = config.load()
    _assert_registry(saved, expected)
    return saved


def _entry(settings, identity):
    for entry in settings["installation_profiles"]:
        if entry["id"] == identity and entry["settings"]["installation_kind"] == _LU:
            return entry["settings"]
    raise ValueError(_CHANGED)


def _persist(expected, identity, change, *, undo=False):
    from .lu_shared_settings import shared_source_move

    original = _disk(expected)
    data = deepcopy(original)
    target = _entry(data, identity)
    docker = target["runtime_backend"] == "docker_compose"
    if not docker and change.get("runtime_backend") == "native":
        change = {k: v for k, v in change.items() if k != "runtime_backend"}
    if not change.keys() <= (_DOCKER_FIELDS if docker else _NATIVE_FIELDS):
        raise ValueError("The updater attempted to change unrelated settings.")
    root = Path(change.get("evejs_root", target["evejs_root"]))
    old = Path(target["evejs_root"])
    if root != old and (not root.is_absolute() or _overlap(old, root)):
        raise ValueError("The new world needs a separate folder.")
    if not docker and root != old:
        history = data.setdefault(_HISTORY, {})
        if undo:
            del history[identity]
        else:
            history[identity] = dict(current=str(root), current_id=list(_identity(root)),
                                     previous_id=list(_identity(old)), version=read_world_version(old).lu,
                                     restore={k: target[k] for k in _NATIVE_FIELDS if k in target})
    target.update(shared_source_move(target, old, root))
    target.update(change)
    _check_boundaries(identity, target, data["installation_profiles"])
    updated = ensure_profiles(data)
    if _disk(expected) != original:
        raise ValueError(_CHANGED)
    config.save(updated)
    return _disk(updated)


def rollback_available(settings):
    saved = settings.get(_HISTORY, {}).get(settings["active_installation_profile"])
    return isinstance(saved, dict) and saved.get("current") == settings.get("evejs_root")


def restore_native(settings):
    """Select the original stopped playthrough. Never overwrite either generation."""
    from .lu_playthrough_gate import check_native
    from .lu_client_guard import check_start
    from .lu_numbered_receipt import verify_managed
    if not rollback_available(settings):
        raise ValueError("No previous installation is available.")
    identity = settings["active_installation_profile"]
    saved = _disk(settings)[_HISTORY][identity]
    restore = saved["restore"]
    current = Path(saved["current"])
    previous = Path(restore["evejs_root"])
    if (list(_identity(current)) != saved["current_id"] or list(_identity(previous)) != saved["previous_id"]
            or read_world_version(previous).lu != saved["version"] or recovery_pending(previous)
            or recovery_pending(current) or settings["runtime_backend"] != "native"):
        raise ValueError("The previous installation changed. Both folders were kept.")
    if restore["lu_source_mode"] == "downloaded":
        verify_managed(previous)
    check_native(previous)
    check_start({**settings, **restore})
    return _persist(settings, identity, restore, undo=True)


def _offer():
    offer = latest_lu_offer(lambda _: None, for_update=True)
    offer.check_offer()
    return offer


def _package(owner, offer, progress, cancel):
    if shutil.disk_usage(owner.path).free < offer.size + 16 * 1024**2:
        raise ValueError("Free some temporary disk space for the LU package.")
    # Bind this transfer to the exact tag, URL and SHA-256 the user reviewed.
    offer.check_offer()
    archive = owner.path / offer.name
    release = feed.Release(offer.version, offer.name, offer.commit, offer.digest[7:], offer.size, offer.url)
    def transfer(done, size):
        progress("", f"Downloading LU · {done/1048576:.1f} / {size/1048576:.1f} MiB", done*100//size)
    feed.download(release, archive, lambda msg: progress("", msg), cancel, transfer=transfer)
    progress("", "Verifying the downloaded package…")
    with archive.with_name(archive.name + ".sha256").open("x", encoding="ascii") as checksum:
        checksum.write(release.digest + "  " + offer.name + "\n")
    owner.downloaded(archive, offer)
    return archive


class Batch:
    def __init__(self, settings, prepare, *, persist=_persist, read=_disk):
        self.settings = deepcopy(settings)
        self.prepare = prepare
        self.persist = persist
        self.read = read
        self.rows = tuple(Row(e["id"], e["name"],
                              "Docker" if e["settings"]["runtime_backend"] == "docker_compose" else "Native",
                              "Checking…", e["id"] == settings["active_installation_profile"])
                          for e in settings["installation_profiles"] if e["settings"]["installation_kind"] == _LU)
        self.checked = {}
        self.offer = None
        self.changed = False

    def check(self, progress, cancel):
        self.read(self.settings)
        self.checked.clear()
        progress("", "Checking the public Living Universe release…")
        offer = _offer()
        rows = []
        for row in self.rows:
            if cancel.is_set():
                raise InstallCancelled("Check cancelled.")
            settings = _entry(self.settings, row.id)
            root = Path(settings["evejs_root"])
            try:
                binding = _identity(root)
                version = read_world_version(root)
                row = replace(row, version=version.lu_label)
                _check_boundaries(row.id, settings, self.settings["installation_profiles"])
                resume = ""
                if row.backend == "Docker":
                    if settings["docker_control_policy"] != "managed":
                        raise ValueError("This Docker project is managed outside the launcher.")
                    from .lu_docker_upgrade import check_eligible
                    resume = check_eligible(root, settings, offer, profile_id=row.id,
                                            journal_dir=config.CONFIG_DIR / "lu-docker-updates")
                elif recovery_pending(root):
                    raise ValueError("Recover the interrupted update first.")
                if not version.lu:
                    raise ValueError("No numbered LU release was detected.")
                # The program version advances before first-start verification.
                # Resume that check without fetching the same archive a second time.
                if row.backend == "Native" and version.lu == offer.version and version.commit == offer.commit:
                    from .lu_native_trial import awaiting_first_start
                    if awaiting_first_start(root, settings):
                        resume = "first-start"
                        row = replace(row, version=f"{version.lu_label} · First start pending")
                if not resume and not offer.is_newer_than(version.lu, version.commit):
                    if version.lu == offer.version and version.commit != offer.commit:
                        raise ValueError("This build has a different commit. Review it under recovery.")
                    if version.lu.count(".") != offer.version.count("."):
                        raise ValueError("Check this package in the advanced updater.")
                    row = replace(row, blocked="Up to date")
                else:
                    self.checked[row.id] = (binding, version, resume)
            except (OSError, ValueError) as error:
                row = replace(row, blocked=str(error))
            rows.append(row)
        self.offer = offer
        return offer, tuple(rows)

    def run(self, ids, offer, progress, cancel):
        ids = tuple(ids)
        if (not ids or len(ids) != len(set(ids)) or not set(ids) <= self.checked.keys()
                or offer is None or self.offer != offer):
            raise ValueError("Check the selected playthroughs again.")
        self.offer = None
        self.read(self.settings)
        results = {}
        if cancel.is_set():
            return dict.fromkeys(ids, "Cancelled before download.")
        owner = ReviewWorkspace()
        try:
            archive = None if all(self.checked[i][2] for i in ids) else _package(owner, offer, progress, cancel)
            if not cancel.is_set():
                self.prepare(ids, cancel, progress)
            for identity in ids:
                if cancel.is_set():
                    break
                def report(message, key=identity):
                    progress(key, message)
                try:
                    self._one(identity, archive, offer, report, cancel)
                except InstallCancelled:
                    cancel.set()
                    break
                except Exception as error:
                    log.exception("LU update stopped for playthrough %s", identity)
                    results[identity] = f"Failed · {error}"
                    break
                results[identity] = "Updated and verified"
        except InstallCancelled:
            cancel.set()
        finally:
            try:
                owner.remove()
            except (OSError, ValueError):
                log.warning("Temporary LU review retained for inspection at %s", owner.path, exc_info=True)
        for key in ids:
            results.setdefault(key, "Cancelled safely" if cancel.is_set() else "Skipped after an earlier failure.")
        return results

    def _one(self, identity, archive, offer, report, cancel):
        settings = deepcopy(_entry(self.settings, identity))
        root = Path(settings["evejs_root"])
        def confirm():
            self.read(self.settings)
            if _identity(root) != self.checked[identity][0]:
                raise ValueError(_CHANGED)
        def activate(change):
            confirm()
            self.settings = self.persist(self.settings, identity, change)
            self.changed = True
            return lambda: self.read(self.settings)
        confirm()
        if read_world_version(root) != self.checked[identity][1]:
            raise ValueError(_CHANGED)
        report("Checking the selected playthrough…")
        if settings["runtime_backend"] == "docker_compose":
            from .lu_docker_upgrade import upgrade
            upgrade(root, settings, archive, offer, report, cancel, profile_id=identity,
                    journal_dir=config.CONFIG_DIR / "lu-docker-updates",
                    confirm_selection=confirm, activate=activate)
        else:
            from .lu_native_upgrade import upgrade
            from .lu_native_trial import verify, finish_pending
            from .lu_installation import setup_busy_ports
            if setup_busy_ports():
                raise ValueError("Game or Market is still using the local ports. No update was started.")
            finish_pending(root, settings, report)
            confirm()
            if self.checked[identity][2] == "first-start":
                if read_world_version(root) != self.checked[identity][1]:
                    raise ValueError(_CHANGED)
                self.changed = True
                return
            if cancel.is_set():
                raise InstallCancelled()
            change = upgrade(root, settings, archive, offer, report, cancel)
            candidate = {**settings, **change}
            new_root = Path(candidate["evejs_root"])
            stamp = read_world_version(new_root)
            if stamp.lu != offer.version or stamp.commit != offer.commit:
                raise ValueError("LU did not install the verified release.")
            confirm()
            verify(new_root, candidate, report)
            activate(change)
