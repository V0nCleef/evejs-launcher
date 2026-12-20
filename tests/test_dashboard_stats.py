"""Regression tests for dashboard counts derived from visible characters."""
from __future__ import annotations

from copy import deepcopy
import time

import pytest
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from src import app as app_module
from src import config
from src.app import MainWindow
from src.core import character_order, groups
from src.core.db import Account, Character


def _wait_for_data(qapp: QApplication, window: MainWindow) -> None:
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        qapp.processEvents()
        if not window._data_load_active():
            qapp.processEvents()
            return
        QTest.qWait(5)
    assert not window._data_load_active()


def _character(char_id: int, name: str) -> Character:
    return Character(char_id=char_id, name=name)


def _account(
    username: str,
    account_id: int,
    *characters: Character,
    banned: bool = False,
) -> Account:
    return Account(
        username=username,
        account_id=account_id,
        role="0",
        banned=banned,
        characters=list(characters),
    )


@pytest.fixture
def dashboard_config(tmp_path, monkeypatch: pytest.MonkeyPatch) -> dict:
    # Missing installations are rejected before the account loader can run.
    root = tmp_path / "EveJS"
    root.mkdir()
    cfg = deepcopy(config.DEFAULT_CONFIG)
    cfg.update(
        evejs_root=str(root),
        client_path="",
        hide_test_characters=False,
        update_auto_check=False,
        update_check_interval_hours=0,
        audio_music_enabled=False,
        audio_voice_enabled=False,
        audio_sound_effects_enabled=False,
    )
    monkeypatch.setattr(groups, "GROUPS_FILE", tmp_path / "groups.json")
    monkeypatch.setattr(character_order, "ORDER_FILE", tmp_path / "character-order.json")
    monkeypatch.setattr(config, "load", lambda: deepcopy(cfg))
    monkeypatch.setattr(config, "save", lambda _cfg: None)
    monkeypatch.setattr(app_module.CharactersPage, "refresh", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(app_module, "is_server_running", lambda **_kwargs: False)
    return cfg


@pytest.mark.parametrize(
    ("accounts", "hidden", "expected_accounts", "expected_characters"),
    [
        (
            [_account("account-a", 1, _character(101, "Pilot One"), _character(102, "Pilot Two"))],
            ["Pilot Two"],
            1,
            1,
        ),
        (
            [_account("account-a", 1, _character(101, "Pilot One"), _character(102, "Pilot Two"))],
            ["Pilot One", "Pilot Two"],
            0,
            0,
        ),
        (
            [_account("account-a", 1, _character(101, "Pilot One"), banned=True)],
            [],
            0,
            0,
        ),
        (
            [_account("account-a", 1, _character(101, "Pilot One"), _character(102, "Pilot Two"))],
            [],
            1,
            2,
        ),
    ],
    ids=["one-hidden", "all-hidden", "banned", "multiple-characters"],
)
def test_home_counts_only_visible_non_banned_characters(
    qapp: QApplication,
    close_main_window,
    monkeypatch: pytest.MonkeyPatch,
    dashboard_config: dict,
    accounts: list[Account],
    hidden: list[str],
    expected_accounts: int,
    expected_characters: int,
) -> None:
    dashboard_config["hidden_characters"] = list(hidden)
    monkeypatch.setattr(app_module, "load_accounts", lambda _root: accounts)

    window = MainWindow()
    try:
        window._status_timer.stop()
        window._prune_timer.stop()
        _wait_for_data(qapp, window)
        assert not window._data_load_error
        assert window._accounts == accounts
        assert window._home_page.accounts_count == expected_accounts
        assert window._home_page.characters_count == expected_characters
    finally:
        close_main_window(window)


def test_launch_all_requires_visible_account_and_complete_paths(
    qapp: QApplication,
    close_main_window,
    monkeypatch: pytest.MonkeyPatch,
    dashboard_config: dict,
    tmp_path,
) -> None:
    accounts = [_account("account-a", 1, _character(101, "Pilot One"))]
    client = tmp_path / "tq"
    client.mkdir()
    dashboard_config["client_path"] = str(client)
    monkeypatch.setattr(app_module, "load_accounts", lambda _root: accounts)

    window = MainWindow()
    try:
        window._status_timer.stop()
        window._prune_timer.stop()
        _wait_for_data(qapp, window)
        assert not window._data_load_error
        assert window._accounts == accounts
        assert window._home_page.btn_launch_all.isEnabled() is True

        window._cfg["client_path"] = ""
        window._refresh_characters()
        _wait_for_data(qapp, window)
        assert not window._data_load_error
        assert window._accounts == accounts
        assert window._home_page.btn_launch_all.isEnabled() is False
        assert "Configure" in window._home_page.btn_launch_all.toolTip()
    finally:
        close_main_window(window)
