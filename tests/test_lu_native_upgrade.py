"""Isolated orchestrator tests. No network, vendor process, certificate or service."""
import json
import os
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.core import lu_native_snapshot as snapshot, lu_native_upgrade as native
from src.core import lu_upgrade_mods as mods, public_lu_release as feed
from src.core.living_universe import CURRENT_MARKERS
from src.core.lu_release_archive import LUReleaseAsset
from src.core.lu_world_update import LUWorldUpdater, RECOVERY_STATE, read_world_version
from src.core.mod_activation_state import (mark_mod_activation_pending, prepare_mod_activation,
                                           read_mod_activation_state)
from src.core.mod_inventory import load_mod_inventory
from src.core.mod_lifecycle_lock import acquire_mod_lifecycle_lock


def put(root, rel, data=b"fixture"):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def world(root, level=1):
    for rel in (*CURRENT_MARKERS, *snapshot._REQUIRED):
        put(root, rel)
    version = "261130.2" if level == 1 else "261223.2"
    put(root, "config/version.json", json.dumps(dict(evejsVersion=version)).encode())
    put(root, "config/lu-version.json", json.dumps(dict(
        format=1, luRelease="261223.1" if level == 1 else "261229.3", bundle=31 + level,
        worldDataLevel=level, evejsVersion=version, commit=("a" if level == 1 else "b") * 40,
    )).encode())
    return root


def files(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot.shutil, "disk_usage", lambda _: SimpleNamespace(free=20 * 1024**3))
    return world(tmp_path / "Old LU"), world(tmp_path / "New LU", 2)


@pytest.fixture
def windows_setup(tmp_path, monkeypatch):
    """Keep the real environment handoff, even when running this test on Linux."""
    root = tmp_path / "New LU"
    ps = put(tmp_path, "System32/WindowsPowerShell/v1.0/powershell.exe")
    node = put(tmp_path, "node.exe")
    setup = put(root, native.install.SETUP_SCRIPT)
    tool = put(root, "tools/lu-update.js")
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    for key in ("EVEJS_GAMESTORE_DATA_DIR", "EVEJS_DATA_ROOT", "EVEJS_REPO_ROOT",
                "EVEJS_DATABASE_CLIENT_ROOT", "NODE_OPTIONS", "NODE_PATH"):
        monkeypatch.setenv(key, "unrelated")
    monkeypatch.setenv("CARGO_HOME", str(tmp_path / "cargo"))
    monkeypatch.setattr(native.shutil, "which", lambda name, path: str(node))
    monkeypatch.setattr(native.install, "setup_busy_ports", lambda: ())
    monkeypatch.setattr(native, "prepare_development", Mock())
    monkeypatch.setattr(native, "verify_prepared_install", Mock())
    monkeypatch.setattr(native.install, "record_setup_exit", Mock())
    inputs = SimpleNamespace(client_path=str(tmp_path / "LU Client" / "tq"))
    calls = []

    def invoke(code=0, report=b'{"ok":true,"refusals":[]}', *, on_progress=lambda _: None, cancel=None):
        def run(args, **kw):
            assert kw["cwd"] == root
            calls.append(kw["env"].copy())
            if args[0] == str(ps):
                assert str(setup) in args and "-SkipClient" in args and "-SkipMarket" in args
                return SimpleNamespace(returncode=0)
            assert args == [str(node), str(tool), "build-market", "--json"]
            return SimpleNamespace(returncode=code, stdout=report)
        monkeypatch.setattr(native.subprocess, "run", run)
        native._windows_setup(root, inputs, on_progress, cancel or Event())

    return root, inputs, calls, invoke


def test_windows_setup_keeps_install_paths_out_of_market_maintenance(windows_setup):
    root, inputs, calls, invoke = windows_setup
    invoke()
    setup, market = calls
    assert setup["EVEJS_DATA_ROOT"] == str(root / "_local")
    assert setup["EVEJS_REPO_ROOT"] == str(root)
    assert setup["EVEJS_DATABASE_CLIENT_ROOT"] == inputs.client_path
    assert "EVEJS_GAMESTORE_DATA_DIR" not in setup
    assert not any(key.upper().startswith("EVEJS_") for key in market)
    assert not ({"NODE_PATH", "NODE_OPTIONS"} & (setup.keys() | market.keys()))
    assert market["CARGO_HOME"] == setup["CARGO_HOME"] == os.environ["CARGO_HOME"]
    assert os.environ["EVEJS_DATA_ROOT"] == "unrelated"
    native.install.record_setup_exit.assert_called_once_with(root, 0)


@pytest.mark.parametrize("key", ["PSModulePath", "PSMODULEPATH", "psmodulepath"])
def test_windows_setup_uses_its_own_powershell_modules(windows_setup, monkeypatch, key):
    root, _, calls, invoke = windows_setup
    monkeypatch.setenv(key, "PowerShell 7 modules")
    invoke()
    setup, market = calls
    expected = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/Modules"
    for env in (setup, market):
        assert [(k, v) for k, v in env.items() if k.upper() == "PSMODULEPATH"] == [
            ("PSModulePath", str(expected))
        ]
    assert os.environ[key] == "PowerShell 7 modules"
    assert setup["EVEJS_DATA_ROOT"] == str(root / "_local")
    assert not any(k.upper().startswith("EVEJS_") for k in market)


@pytest.mark.skipif(os.name != "nt", reason="Requires Windows PowerShell 5.1")
def test_windows_lu_setup_can_hash_files_from_an_incompatible_parent(tmp_path, monkeypatch):
    import hashlib
    import subprocess

    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    monkeypatch.setenv("PSMODULEPATH", str(tmp_path / "unrelated modules"))
    sample = put(tmp_path, "package-lock.json", b"test setup hash")
    result = subprocess.run(
        [str(ps), "-NoProfile", "-NonInteractive", "-Command",
         "$ErrorActionPreference='Stop'; (Get-FileHash -LiteralPath 'package-lock.json' -Algorithm SHA256).Hash"],
        cwd=tmp_path, env=native.install.windows_setup_environment(tmp_path, ps),
        stdin=subprocess.DEVNULL, capture_output=True, timeout=30, check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert result.stdout.decode("ascii").strip().lower() == hashlib.sha256(sample.read_bytes()).hexdigest()


@pytest.mark.parametrize("interrupt", ["cancel", "service"])
def test_windows_rechecks_before_market_after_lengthy_setup(windows_setup, monkeypatch, interrupt):
    root, _, calls, invoke = windows_setup
    cancel = Event()

    def after_setup(_):
        if calls:
            if interrupt == "cancel":
                cancel.set()
            else:
                monkeypatch.setattr(native.install, "setup_busy_ports", lambda: (26000,))

    with pytest.raises(native.install.InstallCancelled if interrupt == "cancel" else ValueError):
        invoke(on_progress=after_setup, cancel=cancel)
    assert len(calls) == 1
    native.install.record_setup_exit.assert_called_once_with(root, 0)


@pytest.mark.parametrize(("exit_code", "report", "message"), [
    (2, b'{"ok":false,"refusals":[{"code":"DATA_ROOT_OVERRIDE","details":"private"}]}', "DATA_ROOT_OVERRIDE"),
    (1, b'{"ok":true}', "exit 1"),
    (0, b'{"ok":false,"refusals":[{"code":"LU_MARKET_BUILD_FAILED"}]}', "LU_MARKET_BUILD_FAILED"),
    (0, b'{"ok":true,"refusals":[{"code":"RUN_UNFINISHED"}]}', "RUN_UNFINISHED"),
    (2, b'{"ok":false,"refusals":[{"code":"private path"}]}', "exit 2"),
    (0, b'{"ok":"true","refusals":[]}', "invalid build report"),
    (0, b"not a report", "Market preparation failed"),
])
def test_windows_market_build_requires_positive_confirmation(windows_setup, exit_code, report, message):
    root, _, _, invoke = windows_setup
    with pytest.raises(ValueError, match=message) as error:
        invoke(exit_code, report)
    log = root / "_local/lu-launcher-setup/latest.log"
    assert report in log.read_bytes()
    assert str(log) in str(error.value) and "private" not in str(error.value)


def test_native_space_includes_copy_and_vendor_move_before_writing(pair, monkeypatch):
    old, new = pair
    gib = 1024**3
    available = SimpleNamespace(free=14 * gib)
    monkeypatch.setattr(snapshot.shutil, "disk_usage", lambda _: available)
    monkeypatch.setattr(snapshot, "_scan", lambda *_: {Path(snapshot.GAME): (0, 0, 0o100600, 4 * gib)})
    before = list(old.parent.iterdir())
    with pytest.raises(ValueError, match="23.6 GiB"):
        snapshot.check_space(old, Event())
    with pytest.raises(ValueError, match="21.6 GiB"):
        with snapshot.backup(old, new, lambda _: None, Event()):
            pytest.fail("A known shortfall must stop before creating a copy")
    assert list(old.parent.iterdir()) == before


def test_native_backup_copies_the_paired_world_and_wals_and_no_keys(pair):
    old, new = pair
    for name in (snapshot.GAME, snapshot.BOOK):
        for suffix in ("-wal", "-shm", "-journal"):
            put(old, name + suffix, b"" if suffix == "-journal" else suffix.encode())
    for name in snapshot._TREES:
        put(old, name + "/nested/data.bin", name.encode())
    # Launcher detection markers are not read by move-world. They stay
    # behind with the original program tree.
    wanted = {name: data for name, data in files(old).items() if name.as_posix() not in CURRENT_MARKERS}
    put(old, "_local/certs/xmpp-ca-key.pem")
    put(old, "_local/gameStore/data/static.bin")
    put(old, "mods/never/loader.js")
    before = files(old)
    with snapshot.backup(old, new, lambda _: None, Event()) as copy:
        assert copy.parent == old.parent and copy not in (old, new)
        assert files(copy) == wanted
        assert all(not (old / path).samefile(copy / path) for path in wanted)
    assert files(old) == before
    assert not copy.exists()


def test_native_backup_refuses_source_changes_and_retains_recovery_input(pair):
    old, new = pair
    with pytest.raises(ValueError, match="changed"):
        with snapshot.backup(old, new, lambda _: None, Event()) as copy:
            put(old, snapshot.GAME + "-wal", b"new writes")
    assert not copy.exists()
    with pytest.raises(RuntimeError, match="interrupted"):
        with snapshot.backup(old, new, lambda _: None, Event()) as copy:
            put(new, RECOVERY_STATE, b"{}")
            raise RuntimeError("interrupted")
    assert (copy / (snapshot.GAME + "-wal")).read_bytes() == b"new writes"


def test_native_backup_rejects_external_alias(pair):
    old, new = pair
    os.link(old / snapshot.BOOK, old / (snapshot.GAME + "-wal"))
    with pytest.raises(ValueError, match="unlinked"):
        with snapshot.backup(old, new, lambda _: None, Event()):
            pytest.fail("A linked file was accepted")


@pytest.mark.parametrize("filename", ["_backup/lu-data/.run.lock", snapshot.BOOK + "-journal"])
def test_native_backup_requires_stopped_clean_world(pair, filename):
    old, new = pair
    put(old, filename)
    with pytest.raises(ValueError, match="locked|journal"):
        with snapshot.backup(old, new, lambda _: None, Event()):
            pytest.fail("A busy or dirty store was accepted")


def test_sandbox_preserves_only_four_supported_non_xeve_overrides(pair):
    old, _ = pair
    put(old, "config/gameplay.json", json.dumps({
        "skills": {"skillTrainingSpeed": 3.5, "unrelated": "leave"},
        "sandbox": {"sandboxRatLootChanceMultiplier": 2},
        "characters": {"newCharacterStartingIsk": 3000000},
    }).encode())
    put(old, "config/mining.json", b'{"industry":{"industryJobSpeedMultiplier":2}}')
    put(old, "config/xeve.json", b'{"livingUniverse":{"livingUniversePopulationSize":15000}}')
    assert native.options(old) == {"skillTrainingSpeed": 3.5, "sandboxRatLootChanceMultiplier": 2,
                                   "newCharacterStartingIsk": 3000000, "industryJobSpeedMultiplier": 2}
    put(old, "config/mining.json", b'{"industry":{"industryJobSpeedMultiplier":false}}')
    with pytest.raises(ValueError, match="Sandbox"):
        native.options(old)


@pytest.mark.parametrize("docker", [False, True])
@pytest.mark.parametrize("active", [False, True])
def test_mod_transfer_carries_configured_state_without_old_authority(pair, docker, active):
    old, new = pair
    filename = "loader.js" if active else "loader.js.disabled"
    put(old, "mods/sample/" + filename, b"// local loader")
    put(old, "mods/sample/settings.json", b"{}")
    mod, = load_mod_inventory(str(old), selected_lu=True).mods
    assert mod.active is active
    with acquire_mod_lifecycle_lock(old):
        prepare_mod_activation(mod, active)
        with pytest.raises(ValueError, match="activation"):
            mods.review(old, docker=docker)
        mark_mod_activation_pending(mod, active)
    original = files(old)
    snapshot_ = mods.review(old, docker=docker)
    mods.carry(old, new, snapshot_, docker=docker)
    assert files(old) == original
    assert not read_mod_activation_state(new).intents
    assert (new / "mods/sample/settings.json").read_bytes() == b"{}"
    assert mods.review(new, docker=docker).states == snapshot_.states
    with acquire_mod_lifecycle_lock(old):
        prepare_mod_activation(mod, not active)
        mark_mod_activation_pending(mod, not active)
    with pytest.raises(ValueError, match="activation"):
        mods.review(old, docker=docker)


def test_mod_transfer_refuses_changed_and_linked_data(pair):
    old, new = pair
    loader = put(old, "mods/example/loader.js")
    reviewed = mods.review(old, docker=False)
    loader.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        mods.carry(old, new, reviewed, docker=False)
    assert not (new / "mods").exists()
    os.link(loader, old / "mods/example/link.js")
    with pytest.raises(ValueError, match="link"):
        mods.review(old, docker=False)


@pytest.fixture
def migration(pair, monkeypatch):
    root, _ = pair
    name = "LU-261229.3.tar.zst"
    archive = put(root.parent, name)
    digest = native.KNOWN_ARCHIVES[name]
    offer = LUReleaseAsset(name, "261229.3", "b" * 40, feed.WEB + "/releases/download/v261229.3/" + name,
                           archive.stat().st_size, "sha256:" + digest)
    settings = dict(evejs_root=str(root), installation_kind="living_universe", runtime_backend="native",
                    client_path=str(root.parent / "EVE/tq"))
    calls = []

    def install(target, path, **kwargs):
        assert path == archive and kwargs["offer"] == offer
        world(target, 2)
        return SimpleNamespace(commit=offer.commit, archive_sha256=digest, package_sha256_verified=True,
                               package_name=name)

    class Move:
        def __init__(self, target):
            self.target = target

        def preview(self, copy):
            assert copy != root and not copy.is_relative_to(root)
            assert read_world_version(copy) == read_world_version(root)
            calls.append("preview")
            return copy

        def apply(self, copy):
            calls.append("move")
            put(self.target, snapshot.GAME, (copy / snapshot.GAME).read_bytes())

    monkeypatch.setattr(native, "_offline", lambda: None)
    monkeypatch.setattr(native, "_inputs", lambda *args: SimpleNamespace(
        reuse=SimpleNamespace(tq=settings["client_path"])))
    monkeypatch.setattr(native.install, "install_from_package", install)
    monkeypatch.setattr(native, "_prepare", lambda *args: calls.append("setup"))
    monkeypatch.setattr(native, "NativeWorldMove", Move)
    monkeypatch.setattr(native, "check_native", lambda *a, **k: calls.append("check"))
    return (root, settings, archive, offer, lambda _: None, Event()), calls


@pytest.mark.parametrize("linux", [False, True])
def test_migration_binds_only_verified_new_generation(migration, monkeypatch, linux):
    from src.core import linux_installation, lu_reuse
    args, calls = migration
    root, settings = args[:2]
    put(root, snapshot.GAME, b"played save")
    put(root, "mods/sample/loader.js")
    original = files(root)
    monkeypatch.setattr(native, "IS_LINUX", linux)
    monkeypatch.setattr(linux_installation, "imported_settings",
                        lambda target: {"game_port": 27242, "proxy_url": "http://localhost"})
    monkeypatch.setattr(lu_reuse, "enroll", lambda *args: calls.append("trust"))
    changes = native.upgrade(*args)
    assert calls == ["setup", "preview", "move", "check"] + ([] if linux else ["trust"])
    new = Path(changes["evejs_root"])
    assert new != root and new.parent == root.parent and files(root) == original
    assert changes["client_path"] == settings["client_path"] and settings["evejs_root"] == str(root)
    assert (new / snapshot.GAME).read_bytes() == b"played save"
    assert (new / "mods/sample/loader.js").is_file()
    if linux:
        assert changes["linux_setup_root"] == str(new) and changes["game_port"] == 27242


def test_failed_transfer_does_not_touch_source_or_client(migration, monkeypatch):
    from src.core import lu_reuse
    args, calls = migration
    before = files(args[0])
    monkeypatch.setattr(native, "check_native", Mock(side_effect=ValueError("broken market")))
    enroll = Mock()
    monkeypatch.setattr(lu_reuse, "enroll", enroll)
    with pytest.raises(ValueError, match="broken market"):
        native.upgrade(*args)
    assert calls == ["setup", "preview", "move"] and files(args[0]) == before
    enroll.assert_not_called()


def test_same_level_update_uses_approved_plan_and_cancels_before_apply(migration, monkeypatch):
    args, calls = migration
    world(args[0], 2)
    stamp = read_world_version(args[0])
    plan = SimpleNamespace(current=stamp, candidate=stamp)
    monkeypatch.setattr(native, "read_world_version", lambda _: SimpleNamespace(
        **dict(vars(stamp), commit="c" * 40)))
    plan.current = native.read_world_version(args[0])
    preview, apply = Mock(return_value=plan), Mock()
    monkeypatch.setattr(LUWorldUpdater, "preview", preview)
    monkeypatch.setattr(LUWorldUpdater, "apply", apply)
    assert native.upgrade(*args) == {}
    apply.assert_called_once_with(plan, progress=args[4])
    assert not calls
    apply.reset_mock()
    preview.side_effect = lambda *a, **k: args[-1].set() or plan
    with pytest.raises(native.install.InstallCancelled):
        native.upgrade(*args)
    apply.assert_not_called()


@pytest.mark.skipif(not os.environ.get("ORBIT_LU_MOVE_FIXTURE"), reason="requires the two offline LU releases")
def test_real_native_move(tmp_path_factory, monkeypatch):
    """Run the real vendor import on a disposable, synthetic Game / Market pair.

    Requires a local Node 26 and Rust toolchain, offline npm/Cargo inputs and
    verified static donors. Never launch Game, Market or EVE, or touch trust.
    """
    from contextlib import closing
    import shutil
    import sqlite3
    import subprocess
    from src.core import linux_installation, lu_reuse, public_install as packages

    tmp_path = tmp_path_factory.mktemp("m")
    releases = Path(os.environ["ORBIT_LU_MOVE_FIXTURE"]).resolve(strict=True)
    if shutil.disk_usage(tmp_path).free < 10 * 1024**3:
        pytest.fail("Allow 10 GiB of scratch space for two Native worlds and an offline Market build.")
    for key in list(os.environ):
        if key.startswith(("EVEJS_", "LU_", "GITHUB_", "GH_")) or key in (
                "NODE_PATH", "NODE_OPTIONS", "CARGO_TARGET_DIR", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("CARGO_NET_OFFLINE", "true")
    monkeypatch.setenv("npm_config_offline", "true")
    monkeypatch.setenv("npm_config_cache", str(releases.parent / "npm-cache19"))
    node = shutil.which("node")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    assert node and npm

    def run(root, *args):
        process = subprocess.run([str(a) for a in args], cwd=root,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=1800)
        assert not process.returncode, process.stdout[-2400:]

    def prepare(root, *, old):
        if old:
            packages.seed_native(root)
        else:
            assert packages.digest(root / packages.BOOK) == packages.check_market(root)
        src = Path(os.environ["ORBIT_LU_STATIC_OLD" if old else "ORBIT_LU_STATIC_NEW"]).resolve(strict=True)
        expected = ("da99e613bb51a3b408a6c7ffce83308fb4607f06f97f93564c8e8a08526536c5" if old else
                    "4500d56701c9b446f52ea26052a17ea24d2a9c6c58629c4a74d2c2697a0c0970")
        dest = root / "_local/gameStore"
        assert packages.digest(src / "manifest.json") == expected

        def plain(path, children):
            for name in children:
                child = Path(path) / name
                assert not child.is_symlink() and not getattr(child.lstat(), "st_file_attributes", 0) & 0x400
            return ()

        plain(src, ["data", "content-packs", "manifest.json"])
        for directory in ("data", "content-packs"):
            shutil.copytree(src / directory, dest / directory, ignore=plain)
        shutil.copyfile(src / "manifest.json", dest / "manifest.json")
        run(root / "server", npm, "ci", "--offline", "--ignore-scripts", "--no-bin-links",
            "--omit=dev", "--no-audit", "--no-fund")
        # Optional immutable snapshots generated by this fixture. Never use live databases.
        seed = os.environ.get("ORBIT_LU_TEST_OLD" if old else "ORBIT_LU_TEST_NEW")
        if seed:
            path = Path(seed)
            assert path.is_absolute() and path.resolve() == path and path.is_file()
            assert packages.digest(path) == os.environ["ORBIT_LU_HASH_OLD" if old else "ORBIT_LU_HASH_NEW"]
            assert not any(os.path.lexists(seed + end) for end in ("-shm", "-wal", "-journal"))
            shutil.copyfile(path, root / snapshot.GAME)
            assert packages.digest(root / snapshot.GAME) == packages.digest(path)
        else:
            run(root, node, "server/src/gameStore/startupSharedStore.js", root / snapshot.GAME)
            if old:
                run(root, node, "-e", "require('./tools/lu-update/worldUpgrade.js').initializeFreshWorld("
                    "{dbPath:process.argv[1],codeRoot:process.cwd()})", root / snapshot.GAME)
        if not old:
            if native.IS_WINDOWS:
                # Exercise the production setup-to-maintenance boundary. A
                # direct, clean-shell invocation hid the 2.1.12 regression.
                setup_env = native.install.setup_environment(root)
                setup_env["EVEJS_DATABASE_CLIENT_ROOT"] = str(tmp_path / "client" / "tq")
                with (root / "_local/market-check.log").open("xb") as stream:
                    native._build_windows_market(root, node, setup_env, stream, Event())
            else:
                run(root, node, "tools/lu-update.js", "build-market", "--json")
        if native.IS_LINUX:
            import shlex
            (root / ".evejs-linux.conf").write_text(
                f"EVEJS_REPO={shlex.quote(str(root))}\nNODE_BIN={shlex.quote(node)}\n", encoding="utf-8")

    def evidence(root, level):
        with closing(sqlite3.connect((root / snapshot.GAME).as_uri() + "?immutable=1", uri=True)) as db:
            assert db.execute("PRAGMA quick_check(1)").fetchall() == [("ok",)]
            assert db.execute("SELECT level FROM _lu_world_level").fetchall() == [(level,)]
            identity = db.execute("SELECT world_id FROM _lu_world_identity").fetchall()
        with closing(sqlite3.connect((root / snapshot.BOOK).as_uri() + "?immutable=1", uri=True)) as db:
            assert db.execute("PRAGMA quick_check(1)").fetchall() == [("ok",)]
            rows = db.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB '_*'")
            counts = {name: db.execute('SELECT count(*) FROM "' + name.replace('"', '""') + '"').fetchone()[0]
                      for name, in rows}
        assert identity and counts and sum(counts.values())
        return identity, counts

    root = tmp_path / "lu102"
    archive = releases / "LU-261229.3.tar.zst"
    old_archive = releases / "LU-261223.1.tar.zst"
    packages.install(root, archive=old_archive, progress=print)
    prepare(root, old=True)
    gameplay = json.loads((root / "config/gameplay.json").read_bytes())
    gameplay["skills"]["skillTrainingSpeed"] = 2.5
    put(root, "config/gameplay.json", json.dumps(gameplay).encode())
    portrait = "_local/gameStore/images/Character/label.jpg"
    put(root, portrait, b"synthetic portrait")
    before = evidence(root, 1)
    hashes = [packages.digest(root / rel) for rel in (snapshot.GAME, snapshot.BOOK)]
    # Exact stamp in the retained, digest-pinned 1.0.3 package.
    offer = LUReleaseAsset(archive.name, "261229.3", "5bd716d5985261649cb140dab1cbfd66334b346f",
                           feed.WEB + "/releases/download/v261229.3/" + archive.name,
                           archive.stat().st_size, "sha256:" + packages.KNOWN_ARCHIVES[archive.name])
    settings = dict(evejs_root=str(root), installation_kind="living_universe", runtime_backend="native",
                    client_path=str(tmp_path / "unused"))
    monkeypatch.setattr(native, "_inputs", lambda *a: SimpleNamespace(
        reuse=SimpleNamespace(tq=settings["client_path"])))
    monkeypatch.setattr(native, "_prepare", lambda target, *a: prepare(target, old=False))
    monkeypatch.setattr(linux_installation, "imported_settings",
                        lambda root: {"game_port": 27242, "proxy_url": "http://localhost"})
    monkeypatch.setattr(lu_reuse, "enroll", lambda *a: None)
    monkeypatch.setattr(native, "_offline", lambda: None)
    changes = native.upgrade(root, settings, archive, offer, print, Event())
    target = Path(changes["evejs_root"])
    assert read_world_version(target).lu == offer.version
    assert native.options(target)["skillTrainingSpeed"] == 2.5
    assert evidence(target, 2) == before == evidence(root, 1)
    assert [packages.digest(root / rel) for rel in (snapshot.GAME, snapshot.BOOK)] == hashes
    assert (target / portrait).read_bytes() == (root / portrait).read_bytes()
    assert not list(tmp_path.glob(".lu-copy-*"))
