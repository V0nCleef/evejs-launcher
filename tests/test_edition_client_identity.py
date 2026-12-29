"""A shared ResFiles folder does not make two writable TQ folders the same."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.core import edition_clients, lu_inputs, lu_settings_import
from src.core.platform import create_directory_link, remove_directory_link


@pytest.fixture
def clients(tmp_path, monkeypatch):
    root = tmp_path / "Games" / "Living Universe"
    classic = root / "EVE Online - 3724492" / "tq"
    copied = root / "EveJS-LU-Client" / "tq"
    for folder in (classic, copied):
        (folder / "bin64").mkdir(parents=True)
        (folder / "bin64/exefile.exe").touch()
        (folder / "start.ini").touch()
    cache = classic.parent / "ResFiles"
    cache.mkdir()
    shared = copied.parent / "ResFiles"
    config = root / "launcher"
    config.mkdir()
    monkeypatch.setattr(lu_settings_import, "normal_config_directory", lambda: config)
    create_directory_link(cache, shared)
    try:
        assert shared.samefile(cache)
        yield classic, copied, config
    finally:
        remove_directory_link(shared)


def missing_path_ids(monkeypatch, *folders):
    # Windows path queries can omit file IDs even when directory handles have them.
    original = Path.stat

    def stat(path, **kwargs):
        info = original(path, **kwargs)
        if path in folders and kwargs.get("follow_symlinks", True):
            return SimpleNamespace(st_dev=info.st_dev, st_ino=0, st_mode=info.st_mode)
        return info

    monkeypatch.setattr(Path, "stat", stat)


@pytest.mark.parametrize("saved", [False, True])
def test_classic_copy_passes_check_and_registration(clients, monkeypatch, saved):
    classic, copied, config = clients
    cfg = {"client_path": str(classic.parent)}
    if saved:
        (config / "config.json").write_text(json.dumps(cfg))
    inputs = lu_inputs.InstallationInputs(client_path=str(copied),
        regular_evejs_clients=() if saved else lu_inputs.regular_evejs_clients(cfg))
    if os.name == "nt":
        missing_path_ids(monkeypatch, classic, copied)
        assert classic.samefile(copied)  # reproduces the original false positive
    lu_inputs.require_separate_client(copied, inputs)
    edition_clients.reject_other_edition(cfg, copied, True)
    edition_clients.reject_other_edition(
        {"client_path": str(copied), "installation_kind": "living_universe"}, classic, False)
    with pytest.raises(ValueError, match="regular EveJS"):
        lu_inputs.require_separate_client(classic, inputs)


def test_alias_to_classic_stays_blocked(clients, monkeypatch):
    classic, copied, config = clients
    alias = config / "alias"
    create_directory_link(classic, alias)
    try:
        cfg = {"client_path": str(alias)}
        inputs = lu_inputs.InstallationInputs(regular_evejs_clients=((str(alias), ""),))
        if os.name == "nt":
            missing_path_ids(monkeypatch, alias)
        with pytest.raises(ValueError, match="regular EveJS"):
            lu_inputs.require_separate_client(classic, inputs)
        with pytest.raises(ValueError):
            edition_clients.reject_other_edition(cfg, classic, True)
        lu_inputs.require_separate_client(copied, inputs)
    finally:
        remove_directory_link(alias)


def test_missing_handle_id_never_authorizes_a_client(clients, monkeypatch):
    from src.core import lu_installation
    classic, copied, _ = clients
    monkeypatch.setattr(lu_installation, "_directory_info", lambda p, **kw:
                        SimpleNamespace(st_mode=p.stat().st_mode, st_ino=0))
    with pytest.raises(ValueError, match="Cannot verify"):
        lu_inputs.require_separate_client(copied, lu_inputs.InstallationInputs(
            regular_evejs_clients=((str(classic), ""),)))


def test_ambiguous_path_ids_do_not_authorize_lu_reuse(clients, monkeypatch):
    classic, copied, _ = clients
    if os.name == "nt":
        missing_path_ids(monkeypatch, classic, copied)
    monkeypatch.setattr(edition_clients, "IS_LINUX", False)
    monkeypatch.setattr(edition_clients, "check_client", lambda *args: None)
    selection = edition_clients.SuppliedLUClient(str(copied))
    edition_clients.validate_reuse(selection, copied, "3724492")
    with pytest.raises(ValueError, match="client changed"):
        edition_clients.validate_reuse(selection, classic, "3724492")


def test_cancel_before_download_can_keep_completed_copy(clients, monkeypatch):
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication, QMessageBox
    from src.core.lu_install_artifact import InstallArtifact
    from src.widgets.lu_install_wizard import LUInstallWizard

    app = QApplication.instance() or QApplication([])
    classic, copied, _ = clients
    wizard = LUInstallWizard(paused=True, inputs=lu_inputs.InstallationInputs(client_path=str(copied)))
    folder = copied.parent
    wizard._created_artifacts[folder] = InstallArtifact.capture(folder, folder, shared_assets=True)
    closed = []
    wizard.rejected.connect(lambda: closed.append(True))
    choices = iter(["Go back", "Keep client copy"])

    execute = QMessageBox.exec

    def choose(box):
        assert box.defaultButton().text() == "Keep client copy"
        assert box.escapeButton().text() == "Go back"
        label = next(choices)
        button = next(button for button in box.buttons() if button.text() == label)
        QTimer.singleShot(0, button.click)
        return execute(box)

    monkeypatch.setattr(QMessageBox, "exec", choose)
    wizard.reject()
    assert not closed and folder in wizard._created_artifacts
    wizard.reject()
    app.processEvents()
    assert closed == [True] and not wizard._created_artifacts
    assert copied.is_dir() and (folder / "ResFiles").samefile(classic.parent / "ResFiles")
