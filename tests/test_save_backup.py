from contextlib import closing
from dataclasses import replace
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
from unittest.mock import Mock
from uuid import uuid4
from zipfile import ZipFile

import pytest

from src.core import save_backup
from src.core.save_backup import backup_save, inspect_backup, restore_save
from src.core.save_migration_storage import SaveMigrationError, SaveStorage, resolve_storage

from test_save_migration import GAME, MARKET, _row, docker_save_image, installation


@pytest.fixture(autouse=True)
def isolate_native_ports(monkeypatch, tmp_path):
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        default = reservation.getsockname()[1]

        def resolve(root, settings):
            storage = resolve_storage(root, settings)
            if not storage.runner and root.is_relative_to(tmp_path):
                return replace(storage, ports=(settings.get("game_port", default),))
            return storage

        monkeypatch.setattr(save_backup, "resolve_storage", resolve)
        yield


def test_backup_restores_paired_escrow_and_portraits_into_independent_installation(tmp_path):
    source = installation(tmp_path / "source", "original", trading=True)
    target = installation(tmp_path / "reinstalled", "destination")
    archive = tmp_path / "portable.evejs-save.zip"
    info = backup_save(source, archive)
    assert inspect_backup(archive) == info
    with ZipFile(archive) as saved:
        assert set(saved.namelist()) == {"game", "market", "images/Character/1.png", "manifest.json"}
        assert str(source.root) not in saved.read("manifest.json").decode()
    static = target.root / GAME.parent / "data/static.json"
    static.write_text("destination static content")
    rollback = restore_save(target, archive, info)
    assert _row(target.root / GAME, "select json from characters") == ('{"name": "original"}',)
    assert _row(target.root / GAME, "select count(*) from marketEscrow") == (1,)
    assert _row(target.root / MARKET, "select escrow from market_orders") == (500,)
    assert (target.root / GAME.parent / "images/Character/1.png").read_bytes() == b"original"
    assert _row(rollback / "previous/game", "select json from characters") == ('{"name": "destination"}',)
    assert json.loads((rollback / "restore.json").read_text())["state"] == "restored"
    assert static.read_text() == "destination static content"
    assert _row(source.root / GAME, "select json from characters") == ('{"name": "original"}',)


def test_restore_to_empty_reinstall_preserves_static_data_and_rejects_wrong_release(tmp_path):
    source = installation(tmp_path / "source", "original", trading=True)
    target = installation(tmp_path / "reinstalled", "destination")
    (target.root / GAME).unlink()
    (target.root / MARKET).unlink()
    archive = tmp_path / "portable.evejs-save.zip"
    info = backup_save(source, archive)
    version = target.root / "config/version.json"
    original = version.read_bytes()
    version.write_text('{"evejsVersion":"261108.1"}')
    with pytest.raises(SaveMigrationError, match="261115.2"):
        restore_save(target, archive, info)
    assert not (target.root / GAME).exists()
    version.write_bytes(original)
    restore_save(target, archive, info)
    assert _row(target.root / MARKET, "select escrow from market_orders") == (500,)


@pytest.mark.parametrize("damage", ["payload", "wrong-definition", "traversal"])
def test_invalid_backup_cannot_replace_destination(tmp_path, damage):
    source = installation(tmp_path / "source", "original", trading=True)
    target = installation(tmp_path / "destination", "safe", market_contract="other" if damage == "wrong-definition" else "same")
    archive = tmp_path / "save.evejs-save.zip"
    info = backup_save(source, archive)
    before = (target.root / GAME).read_bytes(), (target.root / MARKET).read_bytes()
    if damage != "wrong-definition":
        bad = tmp_path / "damaged.evejs-save.zip"
        with ZipFile(archive) as original, ZipFile(bad, "w") as rewritten:
            for entry in original.infolist():
                data = original.read(entry)
                rewritten.writestr(entry.filename, b"x" * len(data) if damage == "payload" and entry.filename == "game" else data)
            if damage == "traversal":
                rewritten.writestr("images/../../outside", b"no")
        archive = bad
    with pytest.raises(SaveMigrationError):
        restore_save(target, archive, info)
    assert before == ((target.root / GAME).read_bytes(), (target.root / MARKET).read_bytes())
    assert not (target.root / ".evejs-launcher/save-restores").exists()
    assert not (tmp_path / "outside").exists()


def test_active_service_and_existing_output_block_backup(tmp_path):
    source = installation(tmp_path / "source", "original", trading=True)
    archive = tmp_path / "save.evejs-save.zip"
    with socket.socket() as service:
        service.bind(("127.0.0.1", 0))
        service.listen()
        running = replace(source, settings=source.settings | {"game_port": service.getsockname()[1]})
        with pytest.raises(SaveMigrationError, match="Stop Game and Market"):
            backup_save(running, archive)
    assert not archive.exists()
    archive.write_bytes(b"existing file")
    with pytest.raises(SaveMigrationError):
        backup_save(source, archive)
    assert archive.read_bytes() == b"existing file"


def test_committed_wal_rows_and_rollback_after_replacement_failure(tmp_path, monkeypatch):
    source = installation(tmp_path / "source", "original", trading=True)
    target = installation(tmp_path / "target", "unchanged")
    archive = tmp_path / "save.evejs-save.zip"
    with closing(sqlite3.connect(source.root / GAME)) as db:
        assert db.execute("pragma journal_mode=WAL").fetchone() == ("wal",)
        db.execute("update characters set json = ?", ('{"name":"from WAL"}',))
        db.commit()
        info = backup_save(source, archive)
    orig = SaveStorage.action

    def fail(storage, operation, *args, **kwargs):
        if operation == "replace":
            raise OSError("QA replacement failure")
        return orig(storage, operation, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(SaveStorage, "action", fail)
        with pytest.raises(SaveMigrationError, match="Destination rollback copy"):
            restore_save(target, archive, info)
    assert _row(target.root / GAME, "select json from characters") == ('{"name": "unchanged"}',)
    from src.core.evejs_compatibility import EveJSSetupRequired
    with pytest.raises(EveJSSetupRequired, match="restore was interrupted"):
        restore_save(target, archive, info)
    rollback = save_backup.recover_previous(target, save_backup.recovery_token(target.root))
    assert json.loads((rollback / "restore.json").read_text())["state"] == "recovered"
    assert _row(target.root / GAME, "select json from characters") == ('{"name": "unchanged"}',)
    restore_save(target, archive, info)
    assert _row(target.root / GAME, "select json from characters") == ('{"name":"from WAL"}',)


def test_docker_verifier_can_read_private_host_bundle_without_mounting_live_storage(tmp_path):
    bundle = tmp_path / "private"
    bundle.mkdir(mode=0o700)
    runner = Mock()
    runner.run_with_input_parsed.return_value = (0, "verified")
    storage = SaveStorage(tmp_path, {}, "stock-image", runner=runner)

    storage.verify_shared_bundle(bundle, market=True)

    command = runner.run_with_input_parsed.call_args.args[0]
    assert command[command.index("--user") + 1] == "0:0"
    assert command[command.index("--cap-add") + 1] == "DAC_OVERRIDE"
    assert "--read-only" in command
    assert command.count("--mount") == 1
    assert command[command.index("--mount") + 1].endswith("target=/bundle,readonly")


@pytest.mark.skipif(os.getenv("EVEJS_SAVE_TEST_DOCKER") != "1", reason="opt-in disposable Compose")
def test_real_docker_save_round_trip(tmp_path, docker_save_image):
    donor = installation(tmp_path / "donor", "archived", trading=True)
    target = installation(tmp_path / "receiver", "unused")
    owned_volumes = []

    def docker(*args):
        return subprocess.check_output(["docker", *args], text=True)

    def world(fixture, seed):
        project = "evejs-archive-qa-" + uuid4().hex[:8]
        volume = project + "-data"
        composition = fixture.root / "compose.yaml"
        composition.write_text(json.dumps({
            "name": project,
            "services": {kind: {"image": docker_save_image, "pull_policy": "never",
                                "volumes": ["data:/var/lib/evejs"]}
                         for kind in ("init", "server", "market")},
            "volumes": {"data": {"name": volume}},
        }), encoding="utf-8")
        docker("volume", "create", "--label", f"com.docker.compose.project={project}", volume)
        owned_volumes.append(volume)
        prepare = "mkdir -p /world/gameStore/data /world/market;"
        if seed:
            prepare += (" cp -R /seed/_local/gameStore/. /world/gameStore/;"
                        " cp /seed/externalservices/market-server/data/generated/market.sqlite /world/market/market.sqlite")
        docker("run", "--rm", "--network", "none", "--pull", "never", "--user", "0:0",
               "--mount", f"type=volume,source={volume},target=/world",
               "--mount", f"type=bind,source={fixture.root},target=/seed,readonly",
               "--entrypoint", "sh", docker_save_image, "-ec", prepare)
        return replace(fixture, settings={"runtime_backend": "docker_compose", "docker_control_policy": "managed",
                                         "docker_compose_file": str(composition), "docker_project_name": project})

    try:
        donor = world(donor, True)
        target = world(target, False)
        path = tmp_path / "Docker.evejs-save.zip"
        info = backup_save(donor, path)
        restore_save(target, path, inspect_backup(path))
        snapshot = tmp_path / "snapshot"
        snapshot.mkdir()
        resolve_storage(target.root, target.settings).action("capture", snapshot)
        assert _row(snapshot / "game", "select json from characters") == ('{"name": "archived"}',)
        assert _row(snapshot / "market", "select escrow from market_orders") == (500,)
    finally:
        for volume in owned_volumes:
            docker("volume", "rm", volume)
