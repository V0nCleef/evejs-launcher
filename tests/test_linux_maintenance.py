"""Launcher-owned Classic preparation, verified snapshots and recovery."""
from pathlib import Path
from types import SimpleNamespace
import os
import sys
import threading

import pytest

from test_linux_installation import linux_installation
from src.core import linux_maintenance as maintenance, linux_classic_update as update
from src.core.linux_installation import LinuxSetupError
from src.core.linux_maintenance import LinuxMaintenanceAction as Action, LinuxMaintenanceRequest as Request


def test_backup_inventory_needs_no_install_program_or_working_game(linux_installation, monkeypatch):
    root = linux_installation.root
    (root / "config/version.json").write_text("broken metadata")
    tools = root / ".evejs-linux-tools"
    tools.mkdir()
    for name in ("evejs-linux-update.py", "install-evejs-linux.sh", "evejs-linux-lu-compat.py"):
        (tools/name).write_text("raise AssertionError()")
    import subprocess
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("No executable is needed"))
    request = Request(Action.LIST_BACKUPS, root)
    assert not request.mutates
    assert "No launcher backups" in maintenance.run_maintenance(request)
    assert not hasattr(maintenance, "download_setup_bundle")


@pytest.mark.parametrize("backup", ["", "../other", "/absolute", "--program-only", "folder\\escape", "line\nbreak"])
def test_restore_needs_exact_selected_backup(linux_installation, monkeypatch, backup):
    monkeypatch.setattr(update, "_classic", lambda request: linux_installation)
    with pytest.raises(LinuxSetupError, match="Select a launcher backup"):
        update.maintain(Request(Action.RESTORE, linux_installation.root, backup=backup))


@pytest.mark.parametrize("keep", [0, -1, 21, True, "3"])
def test_prune_has_bounded_positive_retention(linux_installation, keep):
    with pytest.raises(LinuxSetupError, match="between 1 and 20"):
        update.maintain(Request(Action.PRUNE_BACKUPS, linux_installation.root, keep=keep))


def test_unrecognized_market_profile_rejected(linux_installation):
    with pytest.raises(LinuxSetupError, match="Market profile"):
        update.reseed(Request(Action.RESEED_MARKET, linux_installation.root, market_profile="unknown"))


def test_preview_does_not_run_an_update(linux_installation, tmp_path, monkeypatch):
    archive = tmp_path / "EveJS.zip"
    archive.write_bytes(b"fixture")
    monkeypatch.setattr(update, "_classic", lambda request: linux_installation)
    monkeypatch.setattr(update, "_transaction", lambda *a: pytest.fail("preview must not replace files"))
    monkeypatch.setattr(update, "_unpack_update", lambda *a: SimpleNamespace(version="261130.2"))
    request = Request(Action.PREVIEW_UPDATE, linux_installation.root, release_zip=archive)
    assert not request.mutates and "261130.2" in update.maintain(request)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux file locking")
def test_mutation_holds_both_locks_through_the_operation(linux_installation, monkeypatch):
    from src.core.mod_lifecycle_lock import acquire_mod_lifecycle_lease, ModLifecycleBusyError
    from src.core.linux_client import client_launch_lock
    root = linux_installation.root
    observed = []

    def check(_):
        with pytest.raises(ModLifecycleBusyError):
            acquire_mod_lifecycle_lease(root, timeout_sec=0)
        errors = []

        def other_client():
            try:
                with client_launch_lock(timeout_seconds=0.02):
                    errors.append("unexpectedly acquired")
            except LinuxSetupError:
                pass
        thread = threading.Thread(target=other_client)
        thread.start()
        thread.join(timeout=1)
        assert not thread.is_alive() and not errors
        observed.append("locked")
        return "done"

    monkeypatch.setattr(maintenance, "assert_maintenance_stopped", check)
    monkeypatch.setattr(update, "maintain", check)
    assert maintenance.run_maintenance(Request(Action.PRUNE_BACKUPS, root)) == "done"
    assert observed == ["locked", "locked"]
    with acquire_mod_lifecycle_lease(root):
        pass


@pytest.mark.skipif(sys.platform != "linux", reason="Linux atomic exchange")
@pytest.mark.parametrize("fail", [False, True])
def test_atomic_activation_retains_paired_data_and_rolls_back(linux_installation, monkeypatch, fail):
    from src.core import linux_market, linux_client
    root = linux_installation.root
    for name in ("game", "market", "market-wal"):
        (root/name).write_text(name + "-original")
    request = Request(Action.UPDATE, root)
    monkeypatch.setattr(update, "assert_maintenance_stopped", lambda r: None)
    monkeypatch.setattr(linux_client, "require_client_trust", lambda i: None)
    monkeypatch.setattr(linux_client, "require_client_patches", lambda i: None)
    monkeypatch.setattr(linux_market, "build_market", lambda i: None)
    monkeypatch.setattr(update, "LinuxInstallation", SimpleNamespace(load=lambda _:
        SimpleNamespace(verified_market_binary=lambda: check())))

    def check():
        assert (root / "version").read_text() == "new"
        if fail:
            raise RuntimeError("cold start failed")

    def change(candidate, folder):
        update._copy(root, candidate)
        (candidate/"version").write_text("new")

    if fail:
        with pytest.raises(RuntimeError, match="cold start"):
            update._transaction(request, change)
        assert not (root/"version").exists()
        assert not update.backup_paths(root)
    else:
        update._transaction(request, change)
        [path] = update.backup_paths(root)
        backup = update._backup(path)
        assert not (backup/"version").exists()
        assert (backup/"market-wal").read_text() == "market-wal-original"
        (backup/"game").write_text("changed")
        with pytest.raises(LinuxSetupError, match="changed"):
            update._backup(path)
    for name in ("game", "market", "market-wal"):
        assert (root/name).read_text() == name + "-original"


def test_modes_are_launcher_operations(monkeypatch, tmp_path):
    from src.core import linux_classic_setup
    monkeypatch.setattr(maintenance.os, "geteuid", lambda: 1000, raising=False)
    monkeypatch.setattr(maintenance.sys, "platform", "linux")
    launched = []
    monkeypatch.setattr(linux_classic_setup, "install", lambda request, progress: launched.append(request))
    for mode in maintenance.LinuxSetupMode:
        request = maintenance.LinuxSetupRequest(mode, tmp_path)
        maintenance.run_installer(request)
        assert launched[-1] is request
    assert len(launched) == 3


def test_integrated_setup_never_downloads_or_launches_external_tools():
    folder = Path(maintenance.__file__).parent
    for name in ("linux_maintenance", "linux_client", "linux_classic_setup", "linux_classic_update",
                 "linux_cdn", "lu_linux_client", "lu_linux_native", "lu_docker_records",
                 "evejs_update_handoff", "linux_static_data", "client_copy"):
        code = (folder / (name+".py")).read_text(encoding="utf-8")
        for blocked in ("download_setup_bundle", "install-evejs-linux.sh", "Daghie/evejs-linux-setup",
                        "evejs-linux-client-preflight.py", "evejs-linux-update.py", "evejs-linux-static-data.py"):
            assert blocked not in code, (name, blocked)
