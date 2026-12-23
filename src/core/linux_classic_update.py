"""Stopped Classic maintenance. Prepare next to the installation and exchange whole directories.

The original directory becomes the backup. No user-supplied updater, shell
configuration or maintenance program from an earlier installation is run.
"""
from __future__ import annotations

import ctypes
from dataclasses import replace
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from uuid import uuid4

from . import new_playthrough as stock
from .linux_installation import LinuxInstallation, LinuxSetupError, file_sha256, read_json
from .linux_maintenance import LinuxMaintenanceAction as Action, assert_maintenance_stopped
from .lu_installation import _check_plain, setup_environment
from .mod_lifecycle_lock import LOCK_RELATIVE_PATH, acquire_mod_lifecycle_lease

_NAME = re.compile(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{12}")
_BOOK = Path("externalservices/market-server/data/generated/market.sqlite")
_CONF = Path(".evejs-linux.conf")
_LOCAL_FILES = {"config/server.json", "config/world.json", "config/gameplay.json", "config/mining.json",
                "config/economy.json", "config/npc.json", "config/pos-legacy-production.json"}


def _require(ok, message):
    if not ok:
        raise LinuxSetupError(message)


def _area(root):
    return root.parent / (".evejs-backups-" + sha256(os.fsencode(root)).hexdigest()[:16])


def _owned(folder):
    _check_plain(folder)
    info = folder.lstat()
    _require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o022,
             "Only this user's private Classic backup directory can be used.")


def backup_paths(root):
    area = _area(root)
    if not os.path.lexists(area):
        return []
    _owned(area)
    result = []
    for path in sorted(area.iterdir(), reverse=True):
        if not _NAME.fullmatch(path.name):
            continue
        _owned(path)
        manifest = path/"backup.json"
        _check_plain(manifest)
        if not manifest.is_file():
            continue
        data = read_json(manifest, limit=4096)
        if data.get("schema") == "launcher.classic.backup/1" and data.get("root") == str(root):
            _owned(path/"world")
            result.append(path)
    return result


def _inventory(root):
    """Include unknown user files, never follow a link to another installation."""
    device = root.stat().st_dev
    result = {}
    pending = [root]
    while pending:
        for path in pending.pop().iterdir():
            part = path.relative_to(root)
            if part == LOCK_RELATIVE_PATH:
                continue
            info = path.lstat()
            _require(not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                     "The installation contains a linked Windows folder or file.")
            _require(info.st_dev == device, "Separate mounted data must stay with its original installation.")
            if stat.S_ISDIR(info.st_mode):
                _require(not path.is_mount(), "A mounted directory cannot be included in this Classic backup.")
                pending.append(path)
                value = ("directory",)
            elif stat.S_ISREG(info.st_mode):
                _require(info.st_nlink == 1, "The Classic installation contains a hard-linked file.")
                value = ("file", info.st_size, file_sha256(path))
            elif stat.S_ISLNK(info.st_mode):
                _require("node_modules" in part.parts and not os.path.isabs(os.readlink(path))
                         and path.resolve(strict=True).is_relative_to(root),
                         "The installation contains a link outside the supported dependency folders.")
                value = ("link", os.readlink(path))
            else:
                raise LinuxSetupError("Unexpected device or socket inside the Classic installation.")
            result[part.as_posix()] = (stat.S_IMODE(info.st_mode), value)
    return result


def _fingerprint(entries):
    return sha256(json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _backup(path):
    _require({p.name for p in path.iterdir()} == {"world", "backup.json"},
             "This backup contains additional files. It was left alone.")
    expected = read_json(path/"backup.json", limit=4096)["digest"]
    _require(_fingerprint(_inventory(path/"world")) == expected,
             "The selected Classic backup changed. No files were replaced.")
    return path/"world"


def _sync(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _exchange(root, other):
    """Linux RENAME_EXCHANGE never leaves the installed path empty."""
    exchange = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    _require(exchange and root.is_dir() and other.is_dir() and not root.is_symlink() and not other.is_symlink(),
             "The filesystem must support atomic folder exchange.")
    exchange.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    exchange.restype = ctypes.c_int
    if exchange(-100, os.fsencode(root), -100, os.fsencode(other), 2):
        raise LinuxSetupError("The filesystem refused an atomic folder exchange. Keep both folders.")


def _unpack_update(archive, parent, expected=""):
    from .evejs_update_handoff import prepare_release
    stage = parent/"release"
    stage.mkdir(mode=0o700)
    selected = prepare_release(archive, stage)
    _require(not expected or expected == selected.version, "The selected release changed after review.")
    _require(selected.version in stock.RELEASES, "This release needs a matching reviewed Classic file list.")
    return selected


def _program(candidate, current, version, *, source=None, archive=None):
    """Replace only original program members. Keep settings, mods and both stores."""
    original = stock.RELEASES[current][0]
    target = stock.RELEASES[version][0]
    for key in original:
        if key in _LOCAL_FILES:
            continue
        stock._stock(candidate, key, current)
        if key not in target:
            (candidate/key).unlink()
    package = stock._archive(archive, version) if archive else None
    try:
        for key in target:
            path = candidate / key
            if key in _LOCAL_FILES and path.exists():
                continue
            _require(key in original or not os.path.lexists(path), "A local file occupies a new program path.")
            data = package.read(key) if package else stock._stock(source, key, version)
            _require(stock._matches(data, key, target), "Classic release files changed during preparation.")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("wb") as stream:
                stream.write(data)
            if key.endswith(".sh"):
                path.chmod(0o755)
    finally:
        if package:
            package.close()
    config = candidate / _CONF
    lines = config.read_text(encoding="utf-8").splitlines()
    lines = [line for line in lines if not re.match(r"^\s*(?:export\s+)?EVEJS_VERSION=", line)]
    config.write_text("\n".join([*lines, "EVEJS_VERSION="+version]) + "\n", encoding="utf-8")


def _seed(candidate, profile, installation):
    """Run the selected stock tool only against the detached, paired backup copy."""
    from .linux_process import run_bounded
    from .market_engine import read, valid
    from .market_fork import _definitions
    _definitions({"version": installation.version, "root": str(candidate)})
    tool = {"v1": "market-seed", "v2": "market-seederv2", "v3": "market-seederv3",
            "v4": "market-seederv2"}[profile]
    folder = candidate / "tools" / tool
    config = "config/" + tool + ".local.toml"
    operations = [["build", "--preset", "jita_new_caldari"]]
    if profile == "v3":
        operations = [["doctor"], ["snapshot-info", "--download", "--reuse-download"], ["audit"], ["build", "--yes"]]
    elif profile in ("v2", "v4"):
        operations = [["build", "--yes", "--reuse-download"]]
        if profile == "v4":
            config = "../market-seederv4/config/market-seederv4.local.toml"
            operations[0].extend(["--order-filter", "iron-man"])
    for key in stock.RELEASES[installation.version][0]:
        if key.startswith(("tools/"+tool+"/", "tools/market-seederv4/", "externalservices/market-server/crates/")):
            stock._stock(candidate, key, installation.version)
    _require((folder/config).is_file(), "The selected release does not provide that Market profile.")
    book = candidate / _BOOK
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(str(book)+suffix).unlink(missing_ok=True)
    env = setup_environment(candidate, installation.server_environment())
    for key in ("RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER", "RUSTFLAGS", "CARGO_TARGET_DIR", "CARGO_ENCODED_RUSTFLAGS"):
        env.pop(key, None)
    with tempfile.TemporaryDirectory(prefix=".seed-", dir=candidate.parent) as output:
        env["CARGO_TARGET_DIR"] = output
        for operation in operations:
            run_bounded(["cargo", "run", "--release", "--locked", "--jobs", "2", "--",
                         "--config", config, *operation], cwd=folder, env=env, timeout=3600, limit=4*1024**2)
    with read(book) as db:
        valid(db)


def _transaction(request, change):
    """Keep the original whole tree until activation checks and backup are durable."""
    root = request.root
    before = _inventory(root)
    bytes_needed = sum(data[1] for _, data in before.values() if data[0] == "file")
    _require(shutil.disk_usage(root.parent).free > bytes_needed + 2*1024**3,
             "Allow enough space for one full Classic backup and 2 GiB of staging space.")
    bank = _area(root)
    bank.mkdir(exist_ok=True, mode=0o700)
    _owned(bank)
    token = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:12]
    folder = bank/token
    folder.mkdir(mode=0o700)
    candidate = folder/"world"
    original = root.stat()
    switched = False
    try:
        change(candidate, folder)
        _require(os.path.samestat(root.stat(), original) and before == _inventory(root),
                 "The installation changed during preparation.")
        manifest = dict(schema="launcher.classic.backup/1", root=str(root), digest=_fingerprint(before))
        with (folder/"pending.json").open("x", encoding="utf8") as stream:
            json.dump(manifest, stream)
            stream.flush()
            os.fsync(stream.fileno())
        _sync(folder)
        with acquire_mod_lifecycle_lease(candidate):
            assert_maintenance_stopped(request)
            _exchange(root, candidate)
            switched = True
            try:
                _sync(root.parent)
                _sync(folder)
                current = LinuxInstallation.load(root)
                from .linux_client import require_client_trust, require_client_patches
                require_client_patches(current)
                require_client_trust(current)
                from .linux_market import build_market
                build_market(current)
                current.verified_market_binary()
                _require(os.path.samestat(candidate.stat(), original) and before == _inventory(candidate),
                         "The original Classic backup changed during activation.")
                (folder/"pending.json").rename(folder/"backup.json")
                _sync(folder)
            except BaseException:
                _exchange(root, candidate)
                switched = False
                raise
        return f"Classic is ready. The original installation is backed up in {folder}."
    finally:
        # Never destroy the original, even if a failed exchange could not be undone.
        if not switched and root.is_dir() and os.path.samestat(root.stat(), original):
            if candidate.exists() and os.path.samestat(candidate.stat(), original):
                raise LinuxSetupError("The original installation was retained. Check both directories.")
            shutil.rmtree(folder)


def _copy(source, target):
    return shutil.copytree(source, target, symlinks=True, copy_function=shutil.copy2)


def _classic(request):
    from .edition_saves import require_stock
    from .save_migration_storage import resolve_storage
    settings = dict(evejs_root=str(request.root), runtime_backend="native")
    require_stock(settings)
    current = LinuxInstallation.load(request.root)
    _require(current.version in stock.RELEASES and current.build == 3724492,
             "This Classic program version needs a matching reviewed file list.")
    _require(not (request.root/".git").exists() and not request.root.is_mount(),
             "Select a standalone Classic installation.")
    _require(not any(p.is_relative_to(request.root) for p in
                    (current.steam, current.prefix, current.client, current.cache, current.proton, current.node)),
             "Use separate locations for the server and its client.")
    _require(not request.expected_installed or current.version == request.expected_installed,
             "The selected installation changed after review.")
    if request.mutates:
        resolve_storage(request.root, settings).require_offline()
    return current


def _check_market_mods(root, current, target):
    """Detect modified Market inputs before the stock-only program swap."""
    from .mod_inventory import load_mod_inventory
    from .mod_preload_review import preload_update_warning
    mods = load_mod_inventory(str(root)).mods
    warning = preload_update_warning(mods, target)
    _require(not warning, warning)
    if not any(mod.active for mod in mods):
        return
    for key in stock.RELEASES[current][0]:
        if key.startswith("externalservices/market-server/") and key.endswith((".rs", "Cargo.toml", "Cargo.lock")):
            try:
                stock._stock(root, key, current)
            except stock.ArchiveRequired as exc:
                raise LinuxSetupError(
                    f"Market source differs from the original release ({key}). "
                    "Disable the mod that changed Market in Mods and restore the original files "
                    "before updating Classic. Keep your Market data and settings. "
                    "After the update, enable a compatible version of the mod."
                ) from exc


def maintain(request):
    from .linux_static_data import install_node_dependencies
    root, action = request.root, request.action
    paths = backup_paths(root)
    if action == Action.LIST_BACKUPS:
        return "\n".join(str(p) for p in paths) or "No launcher backups for this installation yet."
    if action == Action.PRUNE_BACKUPS:
        _require(type(request.keep) is int and 1 <= request.keep <= 20, "Keep between 1 and 20 backups.")
        for path in paths[request.keep:]:
            _backup(path)
            shutil.rmtree(path)
        return f"Kept {min(len(paths), request.keep)} launcher backups."
    installed = _classic(request)
    source = None
    if action in (Action.UPDATE, Action.PREVIEW_UPDATE):
        _require(request.release_zip and request.release_zip.is_file(), "Select the original Classic release ZIP.")
        if action == Action.PREVIEW_UPDATE:
            with tempfile.TemporaryDirectory() as name:
                version = _unpack_update(request.release_zip, Path(name), request.expected_release).version
            _check_market_mods(root, installed.version, version)
            return f"Classic {installed.version} → {version}. The original program, Game and Market stay in one backup."
    elif action in (Action.RESTORE, Action.RESTORE_PROGRAM, Action.RESTORE_DATA):
        selected = next((p for p in paths if p.name == request.backup), None)
        _require(selected is not None, "Select a launcher backup of this installation.")
        source = _backup(selected)
    else:
        raise LinuxSetupError("Unsupported Classic maintenance option.")

    def change(candidate, folder):
        if action == Action.UPDATE:
            release = _unpack_update(request.release_zip, folder, request.expected_release)
            _check_market_mods(root, installed.version, release.version)
            _require(tuple(map(int, release.version.split("."))) >= tuple(map(int, installed.version.split("."))),
                     "Use a verified backup to roll Classic back.")
            _copy(root, candidate)
            _program(candidate, installed.version, release.version, archive=release.server_zip)
            shutil.rmtree(folder/"release")
        elif action == Action.RESTORE:
            _copy(source, candidate)
        else:
            version = stock.source_version(dict(evejs_root=str(root), runtime_backend="native"))
            other = read_json(source/"config/version.json")["evejsVersion"]
            _require(version == other, "Select the whole backup when the Classic versions differ.")
            if action == Action.RESTORE_PROGRAM:
                _copy(root, candidate)
                _program(candidate, version, other, source=source)
            else:
                _copy(root, candidate)
                for key in ("_local/gameStore", _BOOK.parent.as_posix(), "server/src/_secondary/data/chat"):
                    _require((source/key).is_dir() or key.endswith("/chat"), "That backup lacks a paired Game or Market.")
                    if (candidate/key).exists():
                        shutil.rmtree(candidate/key)
                    if (source/key).is_dir():
                        _copy(source/key, candidate/key)
        if source is not None:
            _backup(source.parent)
        _check_plain(candidate / _CONF)
        if action in (Action.UPDATE, Action.RESTORE_PROGRAM):
            prepared = replace(installed, root=candidate, version=release.version if action == Action.UPDATE else other)
            env = setup_environment(candidate, prepared.server_environment())
            install_node_dependencies(prepared, env)
            if action == Action.UPDATE and release.version == stock.DECEMBER_RELEASE:
                from .linux_static_data import refresh_classic_data
                refresh_classic_data(prepared, env)
    return _transaction(request, change)


def reseed(request):
    from .lu_seed_tools import held, message
    from . import market_transaction
    if held({}, request.root):
        raise LinuxSetupError(message())
    _require(request.market_profile in ("v1", "v2", "v3", "v4"), "Select a supported Market profile.")
    current = _classic(request)
    settings = dict(evejs_root=str(request.root), runtime_backend="native", client_path=str(current.client))
    entry = dict(id="linux-maintenance", name=request.root.name, settings=settings)
    # Use the launcher's existing checks for outstanding orders and settlement.
    with market_transaction._locked(entry) as (store, identity):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            market_transaction._inspect(folder, identity, store.capture(folder))

        def change(candidate, _folder):
            _copy(request.root, candidate)
            _seed(candidate, request.market_profile, current)
        return _transaction(request, change)
