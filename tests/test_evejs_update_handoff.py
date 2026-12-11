from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import socket
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from src.core import evejs_update_handoff as handoff
from src.core.application_operations import active_mutations, update_blocked
from src.core.evejs_compatibility import EveJSSetupRequired
from src.pages.tools_page import ToolsPage
from src.widgets import evejs_update_dialog as ui


VERSION = "261130.2"


def _zip(entries):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


@pytest.fixture
def release_bundle(tmp_path, monkeypatch):
    server = _zip({"config/version.json": json.dumps({"evejsVersion": VERSION}), "compose.yaml": "{}"})
    policy = json.dumps({"schema": "evejs.updater-policy.v1", "keepTrees": ["_local"], "keepMine": []})
    updater = _zip({f"EvEJS-Updater/{name}": policy if name == "update-policy.json" else name
                    for name in handoff._UPDATER_FILES})
    server_name, updater_name = f"EveJS-{VERSION}.zip", "EvEJS-Updater.zip"
    hashes = tuple(hashlib.sha256(payload).hexdigest() for payload in (server, updater))
    monkeypatch.setattr(handoff, "REVIEWED_PAYLOADS", {VERSION: hashes})
    folder = f"EveJS-{VERSION}"
    items = {
        f"{folder}/{server_name}": server,
        f"{folder}/{updater_name}": updater,
        f"{folder}/SHA256SUMS.txt": f"{hashes[0]}  {server_name}\n{hashes[1]}  {updater_name}\n",
    }
    archive = tmp_path / "Discord download.zip"
    archive.write_bytes(_zip(items))
    stage = tmp_path / "stage"
    stage.mkdir()
    return archive, stage, items


@pytest.fixture
def target(tmp_path):
    root = tmp_path / "World name with spaces"
    (root / "server").mkdir(parents=True)
    (root / "config").mkdir()
    (root / "server/index.js").touch()
    (root / "StartServer.bat").touch()
    (root / "config/version.json").write_text('{"evejsVersion":"261126.2"}')
    return handoff.snapshot_target({"evejs_root": str(root)}, None)


def test_stages_reviewed_inner_paths_only(release_bundle):
    archive, stage, entries = release_bundle
    prepared = handoff.prepare_release(archive, stage)
    assert prepared.version == VERSION
    assert prepared.server_zip.read_bytes() == entries[f"EveJS-{VERSION}/EveJS-{VERSION}.zip"]
    assert (prepared.updater_directory / "Update-EvEJS.ps1").read_text() == "Update-EvEJS.ps1"
    assert sorted(path.name for path in stage.iterdir()) == [
        "EvEJS-Updater", f"EveJS-{VERSION}.zip", "compose.yaml",
    ]


@pytest.mark.parametrize("kind", ["script", "forged_sums", "traversal", "flat", "invalid"])
def test_no_executable_is_staged_from_modified_or_wrong_archive(release_bundle, kind):
    archive, stage, items = release_bundle
    origin = f"EveJS-{VERSION}"
    updater = f"{origin}/EvEJS-Updater.zip"
    if kind in {"script", "forged_sums"}:
        items[updater] = b"changed updater body"
    if kind == "forged_sums":
        server = hashlib.sha256(items[f"{origin}/{origin}.zip"]).hexdigest()
        forged = hashlib.sha256(items[updater]).hexdigest()
        items[f"{origin}/SHA256SUMS.txt"] = f"{server} {origin}.zip\n{forged} EvEJS-Updater.zip\n"
    if kind == "traversal":
        items[f"{origin}/../Update-EvEJS.ps1"] = "do not extract this"
    if kind == "flat":
        items = {"config/version.json": "{}"}
    archive.write_bytes(b"not zip" if kind == "invalid" else _zip(items))
    with pytest.raises(handoff.UpdateHandoffError):
        handoff.prepare_release(archive, stage)
    assert not (stage / "EvEJS-Updater").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows updater/ports")
def test_windows_starts_only_original_interactive_entrypoint(release_bundle, target, monkeypatch):
    archive, stage, _ = release_bundle
    prepared = handoff.prepare_release(archive, stage)
    before = {path: path.read_bytes() for path in target.root.rglob("*") if path.is_file()}
    # A disabled installed AutoMining mod still owns settings in the world.
    monkeypatch.setattr(handoff, "load_mod_inventory", lambda _: SimpleNamespace(
        registry_error="", relocation_preview=None, recovery_pending=False, update_recovery_pending=False,
        mods=(SimpleNamespace(valid=True, id="automining"),),
    ))
    monkeypatch.setattr(handoff, "_native_idle", lambda _: None)
    calls = []

    def open_updater(argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(handoff.subprocess, "run", open_updater)
    assert handoff.open_windows_updater(target, prepared) == 0
    [(argv, options)] = calls
    assert argv[-4:] == ["-InstallPath", str(target.root), "-ZipPath", str(prepared.server_zip)]
    assert argv[argv.index("-File") + 1] == str(prepared.updater_directory / "Update-EvEJS.ps1")
    assert not {"-NoGui", "-Mode", "-Preview", "-ClientPath", "-AllowDowngrade"} & set(argv)
    assert options.get("shell", False) is False
    assert (prepared.updater_directory / "Update-EvEJS.ps1").read_text() == "Update-EvEJS.ps1"
    policy = json.loads((prepared.updater_directory / "update-policy.json").read_bytes())
    assert policy["keepTrees"] == ["_local", "mods"]
    assert "config/autoMining.players.json" in policy["keepMine"]
    assert "externalservices/market-server/config/market-server.local.toml" in policy["keepMine"]
    assert before == {path: path.read_bytes() for path in target.root.rglob("*") if path.is_file()}


@pytest.mark.skipif(os.name != "nt", reason="Windows native socket protection")
def test_native_port_refuses_a_running_service(target):
    with socket.socket() as service:
        service.bind(("127.0.0.1", 0))
        service.listen(1)
        port = service.getsockname()[1]
        (target.root / "config/server.json").write_text(json.dumps({
            "network": {"serverPort": port}, "gateway": {"microservicesPort": port},
        }))
        config = target.root / "externalservices/market-server/config"
        config.mkdir(parents=True)
        (config / "market-server.local.toml").write_text(f"[network]\nport = {port}\n[rpc]\nport = {port}\n")
        busy_target = handoff.UpdateTarget(target.root, target.current_version, "native", port)
        with pytest.raises(handoff.UpdateHandoffError, match=str(port)):
            handoff._native_idle(busy_target)


@pytest.mark.skipif(os.name != "nt", reason="Windows updater")
def test_updater_refuses_pending_setup_and_mismatched_runtime(release_bundle, target, monkeypatch):
    archive, stage, _ = release_bundle
    prepared = handoff.prepare_release(archive, stage)
    (target.root / "_local").mkdir()
    state = target.root / "_local/setup-state.json"
    monkeypatch.setattr(handoff.subprocess, "run", lambda *args, **kwargs: pytest.fail("unsafe spawn"))
    state.write_text('{"schema":1,"mode":"native","pendingVersion":"261126.2"}')
    with pytest.raises(EveJSSetupRequired, match="awaiting setup"):
        handoff.open_windows_updater(target, prepared)
    state.write_text('{"schema":1,"mode":"docker","pendingVersion":""}')
    with pytest.raises(handoff.UpdateHandoffError, match="recorded backend"):
        handoff.open_windows_updater(target, prepared)


def test_tools_action_works_when_no_tool_wrappers(qapp):
    page = ToolsPage()
    emitted = []
    page.evejs_update_requested.connect(lambda: emitted.append(True))
    page.evejs_update_button.click()
    assert emitted == [True]


@pytest.mark.parametrize("extra_mount", ["stock_certs", "foreign_certs", "game_store"])
def test_docker_scope_accepts_stock_certs_without_accepting_save_overrides(tmp_path, extra_mount):
    world = {"type": "volume", "source": "world", "target": "/var/lib/evejs"}
    logs = {"type": "volume", "source": "logs", "target": "/var/lib/evejs/logs"}
    binds = {
        "stock_certs": (tmp_path / "_local/certs", "/var/lib/evejs/certs"),
        "foreign_certs": (tmp_path / "elsewhere", "/var/lib/evejs/certs"),
        "game_store": (tmp_path / "_local/gameStore", "/var/lib/evejs/gameStore"),
    }
    source, destination = binds[extra_mount]
    data = json.dumps({
        "name": "evejs-test",
        "services": {
            "init": {"volumes": [world]}, "market": {"volumes": [world]},
            "server": {"volumes": [world, logs, {"type": "bind", "source": str(source), "target": destination}]},
        },
        "volumes": {"world": {"name": "qa-world"}, "logs": {"name": "qa-logs"}},
        "networks": {"default": {"name": "qa-network"}},
    })
    if extra_mount == "stock_certs":
        scope = handoff._docker_scope(data, tmp_path)
        assert (scope.project, scope.data, scope.logs) == ("evejs-test", "qa-world", "qa-logs")
    else:
        with pytest.raises(ValueError, match="overrides Docker world storage"):
            handoff._docker_scope(data, tmp_path)


@pytest.mark.parametrize("version,expected", [("261126.2", "v1.22 installer"), ("261130.2", "v1.23 installer")])
def test_linux_update_handoff_selects_reviewed_setup_for_release(tmp_path, target, monkeypatch, version, expected):
    from src.core import linux_maintenance as setup

    bundle = tmp_path / "v1.23 installer"
    legacy = tmp_path / "v1.22 installer" / "install-evejs-linux.sh"
    monkeypatch.setattr(handoff.os, "geteuid", lambda: 1000, raising=False)
    monkeypatch.setattr(handoff, "require_completed_evejs_setup", lambda _root: None)
    monkeypatch.setattr(handoff, "installed_evejs_version", lambda _root: target.current_version)
    monkeypatch.setattr(setup, "download_setup_bundle", lambda: bundle)
    monkeypatch.setattr(handoff, "_stage_legacy_linux_setup", lambda *_args: legacy)
    monkeypatch.setattr(setup, "terminal_command", lambda command: command)
    calls = []
    monkeypatch.setattr(handoff.subprocess, "run",
                        lambda command, **kwargs: calls.append((command, kwargs)) or SimpleNamespace(returncode=0))
    archive = tmp_path / "EveJS.zip"
    assert handoff.open_linux_setup(target, archive, tmp_path, version) == 0
    [(command, options)] = calls
    assert command == ["/bin/bash", str(tmp_path / expected / "install-evejs-linux.sh"),
                       "--no-launch", "--existing", str(target.root), "--zip", str(archive)]
    assert options["cwd"] == tmp_path / expected


@pytest.mark.parametrize("linux", [False, True])
def test_confirmation_is_explicit_and_handoff_keeps_launcher_busy(
    qapp, target, release_bundle, monkeypatch, linux,
):
    from PyQt6.QtTest import QTest
    archive, _, _ = release_bundle
    monkeypatch.setattr(ui, "IS_LINUX", linux)
    opened = []
    monkeypatch.setattr(ui, "open_windows_updater", lambda *args: opened.append(args) or 0)
    monkeypatch.setattr(ui, "open_linux_setup", lambda *args: opened.append(args) or 0)
    dialog = ui.EveJSUpdateDialog(target, archive)
    owner = SimpleNamespace(_evejs_update_dialog=dialog)
    try:
        for _ in range(40):
            if dialog.close_button.isEnabled():
                break
            QTest.qWait(20)
        assert dialog.close_button.isEnabled()
        assert not dialog.open_button.isEnabled()
        assert not opened
        dialog.backup.setChecked(True)
        dialog.open_button.click()
        assert "evejs_update" in active_mutations(owner)
        assert update_blocked(owner)
        dialog.reject()
        assert not dialog.close_button.isEnabled()
        for _ in range(40):
            if dialog.close_button.isEnabled():
                break
            QTest.qWait(20)
        assert dialog.close_button.isEnabled()
        [(used_target, payload, *rest)] = opened
        assert used_target == target
        if linux:
            assert payload == archive and len(rest) == 2 and rest[1] == VERSION
        else:
            assert payload.version == VERSION and not rest
        assert "same EveJS version" in dialog.status.text()
    finally:
        dialog.reject()
    assert not Path(dialog._stage.name).exists()


@pytest.mark.parametrize("fails", [False, True])
def test_updater_can_create_a_backup_for_its_pinned_installation(qapp, target, release_bundle, monkeypatch, tmp_path, fails):
    from PyQt6.QtTest import QTest

    original, _, _ = release_bundle
    requested = tmp_path / "my backup"
    calls = []

    def create(installation, path, *, expected_version):
        calls.append((installation.root, path, expected_version))
        if fails:
            raise RuntimeError("Backup file could not be verified")
        return SimpleNamespace(version=expected_version)

    monkeypatch.setattr(ui.LocalizedFileDialog, "getSaveFileName", lambda *_: (str(requested), ""))
    monkeypatch.setattr(ui, "backup_save", create)
    dialog = ui.EveJSUpdateDialog(target, original)
    try:
        for _ in range(50):
            if dialog.create_backup_button.isEnabled():
                break
            QTest.qWait(20)
        assert dialog.create_backup_button.isEnabled()
        dialog.create_backup_button.click()
        for _ in range(50):
            if dialog.close_button.isEnabled():
                break
            QTest.qWait(20)
        assert calls == [(target.root, tmp_path / "my backup.evejs-save.zip", target.current_version)]
        assert dialog.open_button.isEnabled() != fails
        assert dialog.backup.isChecked() != fails
        assert dialog.create_backup_button.isEnabled()
    finally:
        dialog.reject()
