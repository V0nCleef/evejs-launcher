"""Classic setup must preserve a missing playthrough until registration commits."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PyQt6.QtWidgets import QDialog

from src import config, lu_prototype, wizard
from src.core.installation_profiles import add_profile, ensure_profiles


@pytest.mark.parametrize("outcome", ["existing", "new", "cancel", "busy", "changed"])
def test_classic_registration_from_missing_playthrough(qapp, tmp_path, monkeypatch, outcome):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr("src.core.linux_installation.imported_settings", lambda root: {})
    monkeypatch.setattr(lu_prototype.QMessageBox, "information", Mock())
    monkeypatch.setattr(lu_prototype.QMessageBox, "warning", Mock())

    missing, other, new = (tmp_path / name for name in ("missing", "other", "new"))
    other.mkdir()
    new.mkdir()
    target = other if outcome == "existing" else new
    initial = ensure_profiles({"evejs_root": str(missing), "hidden_characters": ["Private"]})
    config.save(add_profile(initial, "Other", {"evejs_root": str(other), "game_port": 26100}))
    before = config.load()
    rows = before["installation_profiles"]
    original_save = config.save
    save = Mock(wraps=original_save)
    monkeypatch.setattr(config, "save", save)
    monkeypatch.setattr(wizard, "save", save)
    bar = SimpleNamespace(rejection=Mock(return_value=None), refresh=Mock())
    host = SimpleNamespace(
        _cfg=config.load(), _lu_preview=False, _lu_chooser_open=True, _close_in_progress=False,
        _installation_bar=bar, _settings_page=SimpleNamespace(load_settings=Mock()),
        _on_settings_saved=Mock(), _switch_page_now=Mock(),
    )

    def finish(dialog):
        if outcome == "cancel":
            return QDialog.DialogCode.Rejected
        dialog._evejs_root = str(target)
        dialog._client_path = ""
        dialog._save_and_accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.registration_settings["evejs_root"] == str(target)
        save.assert_not_called()
        assert config.load() == before
        if outcome == "busy":
            bar.rejection.return_value = "A service started."
        elif outcome == "changed":
            changed = config.load()
            changed["installation_profiles"][1]["name"] = "Renamed elsewhere"
            original_save(changed)
        return dialog.result()

    monkeypatch.setattr(wizard.SetupWizard, "exec", finish)
    lu_prototype.LivingUniverseLauncher._setup_existing_installation(host)
    after = config.load()
    assert not missing.exists()
    if outcome in {"cancel", "busy", "changed"}:
        save.assert_not_called()
        host._on_settings_saved.assert_not_called()
        assert host._lu_chooser_open
        if outcome == "changed":
            assert after["installation_profiles"][1]["name"] == "Renamed elsewhere"
            assert after["active_installation_profile"] == before["active_installation_profile"]
        else:
            assert after == before
        return

    save.assert_called_once()
    host._on_settings_saved.assert_called_once()
    assert not host._lu_chooser_open
    profiles = after["installation_profiles"]
    assert profiles[:2] == rows
    assert len(profiles) == (2 if outcome == "existing" else 3)
    assert after["active_installation_profile"] == profiles[-1]["id"]
    assert after["evejs_root"] == str(target)
    if outcome == "existing":
        assert after["game_port"] == 26100
    else:
        assert after["hidden_characters"] == []
        assert after["installation_kind"] == "evejs"
        assert after["lu_docker_transaction_id"] == ""
