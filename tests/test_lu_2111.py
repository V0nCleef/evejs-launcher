import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.core import lu_docker_update as docker, lu_world_move as moves, lu_world_update as updates
from src.core.lu_compatibility import supported
from src.core.public_install import BOOK


@pytest.mark.parametrize("timeout", [False, True])
def test_volume_integrity_is_read_only_and_timeout_stops_only_its_job(tmp_path, monkeypatch, timeout):
    from src.core.runtime.docker_cli import DockerCommandError

    world = SimpleNamespace(root=tmp_path, volume="qa-world", project="qa", require_offline=Mock())
    monkeypatch.setattr(docker, "_require_volume", Mock())
    runner = Mock()
    calls = []

    def run(args, *, cwd, timeout=10.0):
        calls.append(args[0])
        assert cwd == tmp_path
        if args[0] == "run":
            assert timeout == 900 and "--read-only" in args
            assert "readonly" in args[args.index("--mount") + 1]
            assert docker._CHECK_DATABASES in args and "PRAGMA quick_check" in docker._CHECK_DATABASES
            assert args[-2:] == ("2", '["market-step"]')
            job = args[args.index("--name") + 1]
            token = job.removeprefix("lu-verify-")
            assert job.startswith("lu-verify-") and len(token) == 32
            assert f"{docker._VERIFY_LABEL}=qa" in args
            assert f"{docker._TRANSACTION_LABEL}={token}" in args
            run.job = job
            if should_timeout:
                raise DockerCommandError("run", SimpleNamespace(timed_out=True))
        elif args[0] == "ps":
            assert f"name=^/{run.job}$" in args and "volume=qa-world" in args
            assert f"label={docker._TRANSACTION_LABEL}={run.job[-32:]}" in args
            return SimpleNamespace(stdout="a"*12)
        else:
            assert args == ("stop", "--time", "15", "a"*12)

    def parsed(args, *, cwd, parser):
        assert args == ("inspect", "a"*12)
        item = {"Id": "a"*64, "Name": "/" + run.job, "Mounts": [{"Type":"volume","Name":"qa-world"}],
                "Config": {"Labels": {docker._VERIFY_LABEL:"qa", docker._TRANSACTION_LABEL:run.job[-32:]}}}
        assert not parser(json.dumps([{**item, "Name": "/another-job"}]))
        return parser(json.dumps([item]))

    should_timeout = timeout
    runner.run.side_effect = run
    runner.run_parsed.side_effect = parsed
    version = SimpleNamespace(world_data_level=2)
    if timeout:
        with pytest.raises(ValueError, match="timed out"):
            docker._verify_data(runner, world, "image", version, market_steps=("market-step",))
        assert calls == ["run", "ps", "stop"]
    else:
        docker._verify_data(runner, world, "image", version, market_steps=("market-step",))
        assert calls == ["run"]
    world.require_offline.assert_called_once_with(runner)


@pytest.mark.parametrize("outcome", ["clean", "unclean", "foreign", "duplicate"])
def test_trial_stops_only_verified_game_leader_before_market(tmp_path, monkeypatch, outcome):
    from src.core import lu_docker_stop
    from src.core.runtime.docker_compose import docker_container_runtime_identity

    target = SimpleNamespace(project_directory=tmp_path, compose_file=tmp_path / "compose.json",
                             project_name="trial")
    world = docker.ManagedWorld(target, {}, False, "trial-world")
    monkeypatch.setattr(docker, "_check_volume_ownership", lambda *a: None)
    monkeypatch.setattr(docker, "_existing_world", lambda root: world)
    started = "2026-12-30T15:00:00.123456789Z"
    server, market = "a" * 64, "b" * 64
    members = [(market, "market"), (server, "server")]
    if outcome == "duplicate":
        members.append(("c" * 64, "server"))
    containers = [
        {"Id": cid, "State": {"StartedAt": started}, "Config": {"Labels": {
            "com.docker.compose.project": "other" if outcome == "foreign" else "trial",
            "com.docker.compose.project.working_dir": str(tmp_path),
            "com.docker.compose.project.config_files": str(target.compose_file),
            "com.docker.compose.service": role,
        }}} for cid, role in members
    ]
    events = []
    runner = Mock()

    def run(args, **kw):
        if args[0] == "ps":
            services = " ".join(cid[:12] for cid, _ in members)
            return SimpleNamespace(stdout=services if len(args) == 4 else "")
        assert args == ("stop", "--time", "50", market)
        events.append("market")

    runner.run.side_effect = run
    runner.run_parsed.side_effect = lambda args, **kw: kw["parser"](json.dumps(containers))
    monkeypatch.setattr(docker, "_stop_job", lambda *a: None)
    monkeypatch.setattr(docker.ManagedWorld, "require_offline", lambda *a: events.append("offline"))

    def stop_game(actual_runner, selected, binding, *, target_matches):
        assert actual_runner is runner and selected == target and target_matches()
        assert binding == (server, docker_container_runtime_identity(server, started, expected_short_id=server[:12]))
        events.append("game")
        if outcome == "unclean":
            raise ValueError("unconfirmed stop")

    monkeypatch.setattr(lu_docker_stop, "stop_lu_game", stop_game)
    if outcome == "clean":
        docker._stop_candidate(runner, world)
        assert events == ["game", "market", "offline"]
    else:
        with pytest.raises(ValueError):
            docker._stop_candidate(runner, world)
        assert events == (["game"] if outcome == "unclean" else [])


def test_docker_migration_waits_for_large_world_and_requires_live_proxy(monkeypatch):
    from src.core import lu_stopped_volume

    checked = []
    world, runner = Mock(), Mock()
    gate = Mock()
    monkeypatch.setattr(lu_stopped_volume, "Gate", gate)
    endpoints = SimpleNamespace(game="game", market="market", proxy="proxy")
    inspector = Mock()
    inspector.return_value.preflight.return_value = SimpleNamespace(
        ok=True, config=SimpleNamespace(endpoints=endpoints))
    monkeypatch.setattr(docker, "ComposeInspector", inspector)
    monkeypatch.setattr(docker, "probe_endpoint", lambda game, **kw: game == "game")

    def health(endpoint, timeout):
        checked.append((endpoint, timeout))
        return endpoint == "market"

    monkeypatch.setattr(docker, "probe_http_health", health)
    with pytest.raises(ValueError, match="did not respond"):
        docker._validate_boot(runner, world, image="img")
    gate.return_value.verify.assert_called_once_with(trial=True)
    world.run.assert_called_once_with(runner, "up", "-d", "--no-build", "--wait",
                                      "--wait-timeout", "1200", "market", "server", timeout=1230)
    assert checked == [("market", 12), ("proxy", 12)]


def put(root, rel, raw):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(raw, encoding="utf-8")
    return p


@pytest.mark.parametrize("release", ["102", "103"])
def test_docker_build_includes_only_reviewed_live_events(tmp_path, monkeypatch, release):
    from src.core import lu_docker as ld

    root = tmp_path.resolve()
    recipe = put(root, "Dockerfile", "COPY tools/lu-update/atomicFile.js ./tools/lu-update/\n")
    put(root, "tools/lu-update/fileHash.js", "helper")
    catalog = put(root, ld._LIVE_EVENTS, "{}")
    exclusions = put(root, ".dockerignore", "_local/**\nserver/src/gameStore/data/*/data.json\n")
    originals = {path: path.read_bytes() for path in (recipe, catalog, exclusions)}
    for path, key in [(recipe, f"_LU_{release}_RECIPE"), (catalog, "_LIVE_EVENTS_HASH"),
                      (exclusions, "_LU_IGNORE_HASH")]:
        monkeypatch.setattr(ld, key, hashlib.sha256(originals[path]).hexdigest())
    with ld.build_options(root) as flags:
        override = Path(flags[1])
        custom = Path(json.loads(override.read_text())["services"]["init"]["build"]["dockerfile"])
        assert ("fileHash.js" in custom.read_text()) == (release == "102")
        assert custom.with_name("Dockerfile.dockerignore").read_bytes() == (
            originals[exclusions] + b"\n!" + ld._LIVE_EVENTS.encode() + b"\n")
    assert not override.exists()
    assert all(path.read_bytes() == data for path, data in originals.items())
    catalog.write_bytes(b"other")
    with pytest.raises(ValueError, match="catalogue"), ld.build_options(root):
        pytest.fail("unexpected data accepted")
    recipe.write_bytes(b"future release")
    with ld.build_options(root) as flags:
        assert not flags


def test_only_known_lu_health_script_gets_slower_timeouts(tmp_path, monkeypatch):
    from src.core import stock_client_3724492 as client

    script = put(tmp_path, "Test-EvEJSOfflineServer.ps1",
                 "$request.Timeout = 4000\n$request.ReadWriteTimeout = 4000\nCheckPolicy\n")
    original = script.read_bytes()
    monkeypatch.setattr(client, "_LU_OFFLINE_CHECK_SHA256", hashlib.sha256(original).hexdigest())
    with client._offline_probe_script(tmp_path, script) as (probe, timeout):
        assert (probe, timeout) == (script, 20)
    put(tmp_path, "config/lu-version.json", "{}")
    with client._offline_probe_script(tmp_path, script) as (probe, timeout):
        assert probe != script and timeout == 35
        assert probe.read_bytes() == original.replace(b"4000", b"12000")
    assert not probe.exists() and script.read_bytes() == original
    script.write_bytes(original + b"another check")
    with client._offline_probe_script(tmp_path, script) as (probe, timeout):
        assert (probe, timeout) == (script, 20)


def make_world(root, level):
    base = {1: "261130.2", 2: "261223.2"}[level]
    stamp = dict(format=1, evejsVersion=base, worldDataLevel=level, bundle=32 if level == 1 else 36,
                 luRelease="261223.1" if level == 1 else "261229.3", commit=str(level)*40)
    put(root, updates.STAMP, json.dumps(stamp))
    put(root, "config/version.json", json.dumps(dict(evejsVersion=base)))
    for path in (*updates.CURRENT_MARKERS, updates.TOOL, "tools/lu-update/moveWorld.js"):
        put(root, path, "// fixture")
    for rel in (moves.GAME, BOOK):
        db = root / rel
        db.parent.mkdir(exist_ok=True, parents=True)
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("CREATE TABLE sample(id INTEGER)")
            if rel == moves.GAME:
                conn.execute("CREATE TABLE _lu_world_level(id INTEGER,level INTEGER)")
                conn.execute("INSERT INTO _lu_world_level VALUES(1,?)", (level,))
            conn.commit()
    return root


@pytest.fixture
def worlds(tmp_path):
    return make_world(tmp_path / "Old backup", 1), make_world(tmp_path / "New setup", 2)


def response(action):
    return json.dumps(dict(ok=True, action=action, lines=["World checked"], warnings=[], refusals=[]))


def test_paired_versions_only(worlds):
    old, new = map(updates.read_world_version, worlds)
    assert supported(old.evejs, 1) and supported(new.evejs, 2)
    assert not supported(old.evejs, 2) and not supported(new.evejs, 1)
    assert not supported(old.evejs, True) and not supported("261201.2", 2)
    updates._require_in_place(old, old)
    with pytest.raises(ValueError, match="Start fresh"):
        updates._require_in_place(old, new)


def test_native_never_hands_move_to_inplace_updater(worlds):
    old, new = worlds
    tool = updates.LUWorldUpdater(old, "native")
    tool.stage = Mock(return_value=(updates.read_world_version(new), True))
    tool._run = Mock()
    with pytest.raises(ValueError, match="new Native folder"):
        tool.preview(new/"archive", new)
    tool._run.assert_not_called()


def test_cli_has_no_install_flag_and_large_manifest_is_preserved(worlds, monkeypatch):
    old, new = worlds
    tool = updates.LUWorldUpdater(new, "native")
    tool._node = lambda: "node"
    monkeypatch.setattr(updates.shutil, "which", lambda *a, **k: "node")
    large = json.dumps(dict(ok=True, action="moved", backup="x"*180000))
    run = Mock(return_value=SimpleNamespace(stdout=large, stderr="warning", returncode=0))
    monkeypatch.setattr(updates.subprocess, "run", run)
    assert tool._run(new, "move-world", "--from", str(old), "--yes", "--json") == large
    argv = run.call_args.args[0]
    assert argv[-5:] == ["move-world", "--from", str(old), "--yes", "--json"]
    assert run.call_args.kwargs["cwd"] == new


def test_move_requires_explicit_one_use_approval(worlds):
    old, new = worlds
    m = moves.NativeWorldMove(new)
    m.updater._run = Mock(side_effect=[response("planned"), response("moved")])
    plan = m.preview(old)
    m.updater._run.assert_called_once_with(new, "move-world", "--from", str(old), "--dry-run", "--json")
    assert m.apply(plan) == "World checked"
    assert m.updater._run.call_args.args[-2:] == ("--yes", "--json")
    with pytest.raises(ValueError, match="preview again"):
        m.apply(plan)


@pytest.mark.parametrize("index,rel", [(0, BOOK), (0, moves.GAME+"-wal"), (1, moves.GAME),
                                       (0, "evejs.config.x-eve.json"), (1, "evejs.config.x-eve.local.json"),
                                       (1, updates.TOOL), (1, "tools/lu-update/moveWorld.js")])
def test_move_detects_drift(worlds, index, rel):
    old, new = worlds
    m = moves.NativeWorldMove(new)
    m.updater._run = Mock(return_value=response("planned"))
    plan = m.preview(old)
    put(worlds[index], rel, "changed")
    with pytest.raises(ValueError, match="preview again"):
        m.apply(plan)
    assert m.updater._run.call_count == 1


def test_refuse_docker_nested_and_unverified_result(worlds):
    old, new = worlds
    m = moves.NativeWorldMove(new)
    m.updater._run = Mock(return_value="not json")
    with pytest.raises(ValueError, match="separate"):
        m.preview(new.parent)
    with pytest.raises(ValueError, match="did not confirm"):
        m.preview(old)
    put(old, docker.COMPOSE_NAME, "{}")
    with pytest.raises(ValueError, match="Docker"):
        m.preview(old)


def test_resume_requires_upstream_recognition(worlds):
    old, new = worlds
    m = moves.NativeWorldMove(new)
    put(new, updates.RECOVERY_STATE, "{}")
    def refused(code):
        return updates.WorldUpdateError(2, json.dumps(dict(ok=False, refusals=[dict(code=code)])))
    m.updater._run = Mock(side_effect=[refused("OTHER_MOVE_UNFINISHED"), refused("MOVE_UNFINISHED")])
    with pytest.raises(updates.WorldUpdateError):
        m.preview(old)
    assert m.preview(old).resume


def test_already_moved_verifies_without_writing(worlds):
    old, new = worlds
    m = moves.NativeWorldMove(new)
    m.updater._run = Mock(return_value=response("already-moved"))
    plan = m.preview(old)
    assert plan.verify_only
    m.apply(plan)
    assert m.updater._run.call_count == 1


def test_preserve_player_settings_and_new_server_defaults(worlds):
    old, new = worlds
    for i, folder in enumerate(worlds):
        put(folder, "config/npc.json", str(i))
        put(folder, "config/xeve.json", str(i))
        (folder/"_local/certs").mkdir()
    docker._local_files(old, new, migrating=True)
    assert (new/"config/npc.json").read_text() == "1"
    assert (new/"config/xeve.json").read_text() == "0"
    assert updates.read_world_version(new).world_data_level == 2


def test_docker_move_requires_records_before_copy(worlds, monkeypatch):
    old, new = worlds
    updater = SimpleNamespace(interrupted=False, root=old)
    receipt = SimpleNamespace(commit=updates.read_world_version(new).commit)
    monkeypatch.setattr(docker, "install_from_package", lambda *a, **k: receipt)
    monkeypatch.setattr(docker, "_require_compatible", lambda *a: (1, 0))
    with pytest.raises(ValueError, match="client records"):
        docker.DockerWorldUpdater.preview(updater, new/"archive", new, progress=lambda _: None)


def test_refresh_only_after_owner_and_image_checks(worlds, monkeypatch):
    old, new = worlds
    world = Mock(root=new, project="testproject")
    runner = Mock()
    monkeypatch.setattr(docker, "_require_volume", Mock())
    monkeypatch.setattr(docker, "_image_id", lambda *_: "newimage")
    with pytest.raises(ValueError, match="image"):
        docker._refresh_copied_tables(runner, world, "wrong", "id")
    with pytest.raises(ValueError, match="records"):
        docker._refresh_copied_tables(runner, world, "newimage", "id")
    world.run.assert_not_called()
    (new/docker.records.RECORDS).mkdir()
    docker._refresh_copied_tables(runner, world, "newimage", "id")
    assert [c.args[-3:] for c in world.run.call_args_list] == [
        ("maintenance", "refresh-static-data", "--force"), ("maintenance", "refresh-static-data", "--check")]


def test_native_setup_offers_move_only_after_success_on_new_base(worlds, qapp):
    from src.widgets.lu_install_wizard import LUInstallWizard, IS_LINUX
    old, new = worlds
    # Start on an already downloaded setup, without launching a separate
    # prerequisites check that would correctly keep the Finish page busy.
    wizard = LUInstallWizard(paused=True)
    native = "linux_native" if IS_LINUX else "native"
    for path, backend, code, show in (
            (old, native, 0, False), (new, "docker", 0, False),
            (new, native, 1, False), (new, native, 0, True)):
        wizard.target, wizard.backend = path, backend
        wizard._setup_thread = Mock(action=backend)
        wizard._setup_thread_done = True
        wizard._setup_result = ({"code": code, "message": "Setup completed"}, None)
        wizard._finalize_setup_action()
        assert not wizard.busy
        assert wizard.setup_succeeded == (code == 0)
        assert wizard.target == path
        assert wizard.backend == backend
        assert wizard.setup_page.move_button.isHidden() is not show, (path, backend, code)
    wizard.deleteLater()


def test_migration_dialog_preview_reject_and_confirm(worlds, qapp, monkeypatch):
    from src.widgets import lu_world_update_dialog as ui
    old, new = worlds
    assert not ui.accepts_native_move(old) and ui.accepts_native_move(new)
    run = Mock(side_effect=[response("planned"), response("moved")])
    monkeypatch.setattr(updates.LUWorldUpdater, "_run", run)
    monkeypatch.setattr(ui.LocalizedFileDialog, "getExistingDirectory", lambda *_: str(old))
    button = ui.LocalizedMessageBox.StandardButton
    ask = Mock(side_effect=[button.No, button.Yes])
    monkeypatch.setattr(ui.LocalizedMessageBox, "question", ask)
    dialog = ui.WorldMoveDialog(new, None)
    dialog.pick.click()
    assert dialog.worker.wait(10000)
    qapp.processEvents()
    assert dialog.run_button.isEnabled() and "World checked" in dialog.details.toPlainText()
    dialog.run_button.click()
    assert run.call_count == 1 and not dialog.attempted
    dialog.run_button.click()
    assert dialog.worker.wait(10000)
    qapp.processEvents()
    assert dialog.moved and not dialog.run_button.isEnabled() and not dialog.pick.isEnabled()
    assert run.call_count == 2 and "--yes" in run.call_args.args
    dialog.close()


def test_migration_dialog_verifies_completed_after_interruption(worlds, qapp, monkeypatch):
    from src.widgets import lu_world_update_dialog as ui
    old, new = worlds
    run = Mock(side_effect=[ValueError("Busy"), response("already-moved")])
    monkeypatch.setattr(updates.LUWorldUpdater, "_run", run)
    monkeypatch.setattr(ui.LocalizedFileDialog, "getExistingDirectory", lambda *_: str(old))
    dialog = ui.WorldMoveDialog(new, None)
    for text in ("Busy", "World checked"):
        dialog.pick.click()
        assert dialog.worker.wait(10000)
        qapp.processEvents()
        assert text in dialog.details.toPlainText()
        assert dialog.pick.isEnabled()
    assert dialog.run_button.text() == "Verify completed move"
    dialog.run_button.click()
    assert dialog.worker.wait(10000)
    qapp.processEvents()
    assert dialog.moved and run.call_count == 2
    dialog.close()
