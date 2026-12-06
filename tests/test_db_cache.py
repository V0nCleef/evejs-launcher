"""Tests for root-dependent database lookup cache invalidation."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from src.core import db


@pytest.mark.parametrize("schema", [35, 36])
def test_shared_save_reads_authoritative_balance_without_wallet_view(tmp_path, schema):
    path = tmp_path / "gamestore.sqlite"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript(f"""
            PRAGMA application_id = 1163282244;
            PRAGMA user_version = {schema};
            CREATE TABLE account_records(key TEXT, json TEXT);
            CREATE VIEW accounts AS SELECT * FROM account_records;
            CREATE TABLE character_records(key TEXT, json TEXT);
            CREATE VIEW characters AS SELECT * FROM character_records;
            CREATE TABLE character_wallets(character_id INTEGER PRIMARY KEY, balance_cents INTEGER);
            CREATE VIEW walletAuthorityState AS SELECT bogus() AS json;
            INSERT INTO account_records VALUES ('fixture', '{{"id":1}}');
            INSERT INTO character_records VALUES ('2', '{{"accountId":1,"characterName":"Pilot","balance":9}}');
            INSERT INTO character_wallets VALUES (2, 54321);
        """)

    roster = []

    def publish(accounts):
        roster.extend(accounts)
        assert accounts[0].characters[0].isk == 0
        return True

    full = db.load_accounts_from_game_store(tmp_path, publish_roster=publish)
    assert full[0].characters[0].isk == 543.21
    assert roster[0].characters[0].name == "Pilot" and roster[0].characters[0].isk == 0
    assert db.get_character_detail_from_game_store(tmp_path, 2)["balance"] == 543.21


def test_locked_roster_read_is_not_reported_as_empty(tmp_path, monkeypatch):
    connect = sqlite3.connect
    path = tmp_path / "gamestore.sqlite"
    with closing(connect(path)) as writer:
        writer.execute("CREATE TABLE accounts (key TEXT, json TEXT)")
        writer.execute("BEGIN EXCLUSIVE")
        monkeypatch.setattr(sqlite3, "connect", lambda *args, **kwargs: connect(*args, timeout=0, **kwargs))
        with pytest.raises(sqlite3.OperationalError) as error:
            db.load_accounts_from_game_store(tmp_path)
        assert db.is_roster_timeout(error.value)


def _write_solar_system_data(root: Path, name: str) -> None:
    path = root / "_local" / "gameStore" / "data" / "solarSystems" / "data.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "solarSystems": [
                    {"solarSystemID": 30000001, "solarSystemName": name}
                ]
            }
        ),
        encoding="utf-8",
    )


def test_clear_solar_system_name_cache_allows_a_new_root_to_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    _write_solar_system_data(first_root, "First System")
    _write_solar_system_data(second_root, "Second System")
    monkeypatch.setattr(db, "_SOLAR_SYSTEM_NAMES", None)

    assert db._load_solar_system_names(str(first_root))[30000001] == "First System"

    db.clear_solar_system_name_cache()

    assert db._load_solar_system_names(str(second_root))[30000001] == "Second System"


def test_solar_system_cache_isolated_by_root_without_global_clear(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    _write_solar_system_data(first_root, "First System")
    _write_solar_system_data(second_root, "Second System")
    monkeypatch.setattr(db, "_SOLAR_SYSTEM_NAMES", None)

    assert db._load_solar_system_names(str(first_root))[30000001] == "First System"
    assert db._load_solar_system_names(str(second_root))[30000001] == "Second System"
    assert db._load_solar_system_names(str(first_root))[30000001] == "First System"
