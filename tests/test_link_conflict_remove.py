"""A shared-tq refusal names the other playthrough; a missing-folder entry can be removed."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.core import edition_clients


def _cfg(tmp_path):
    from src.core.installation_profiles import ensure_profiles
    cfg = ensure_profiles({})
    tq = tmp_path / "tq"
    tq.mkdir()
    entry = cfg["installation_profiles"][0]
    entry["name"] = "My Old World"
    entry["settings"]["client_path"] = str(tq)
    entry["settings"]["evejs_root"] = str(tmp_path / "gone")
    return cfg, tq


def test_refusal_names_the_conflicting_playthrough(tmp_path, monkeypatch):
    cfg, tq = _cfg(tmp_path)
    monkeypatch.setattr(edition_clients, "living", lambda settings: False)
    monkeypatch.setattr(edition_clients, "resolve_client_tq_path", lambda path, root="": Path(path))
    with pytest.raises(ValueError) as caught:
        edition_clients.reject_other_edition(cfg, tq, True)
    text = str(caught.value)
    assert 'Classic playthrough "My Old World"' in text
    assert "Remove that playthrough" in text and "choose another tq" in text
    assert "separate tq folders" in text


def test_other_tq_is_still_accepted(tmp_path, monkeypatch):
    cfg, _ = _cfg(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setattr(edition_clients, "living", lambda settings: False)
    monkeypatch.setattr(edition_clients, "resolve_client_tq_path", lambda path, root="": Path(path))
    edition_clients.reject_other_edition(cfg, other, True)


@pytest.mark.parametrize("active", [False, True])
def test_missing_tile_remove_is_registration_only(qapp, tmp_path, monkeypatch, active):
    from PyQt6.QtWidgets import QMessageBox, QWidget
    from connected_selector import ConnectedSelector, tr
    import src.core.installation_profiles as profiles

    shell = QWidget()
    shell._cfg = {"active_installation_profile": "old" if active else "other"}
    shell._close_in_progress = False
    shell._installation_bar = SimpleNamespace(rejection=lambda: None, _apply=Mock())
    row = ("old", "Offline", str(tmp_path / "gone"))
    selector = SimpleNamespace(shell=shell, phase="idle", registry=lambda: ((row,), (row,)), management=Mock())
    removed = []
    monkeypatch.setattr(profiles, "remove_profile", lambda cfg, identity: removed.append(identity) or {"ok": 1})
    seen = {}

    def respond(dialog):
        buttons = [b for b in dialog.buttons() if b.text() == tr("Remove this entry")]
        seen["has_remove"] = bool(buttons)
        if buttons:
            buttons[0].click()
        else:
            dialog.defaultButton().click()

    monkeypatch.setattr(QMessageBox, "exec", respond)
    try:
        ConnectedSelector.missing_installation(selector, row, 0)
    finally:
        shell.close()
        shell.deleteLater()
    assert seen["has_remove"] is (not active)
    assert removed == ([] if active else ["old"])
    assert shell._installation_bar._apply.called is (not active)
    assert not Path(row[2]).exists()
