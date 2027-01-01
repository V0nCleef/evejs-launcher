"""Root changes for explicit shared profiles, with a disposable launcher registry."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src import config
from src.core import installation_profiles as profiles
from src.core.lu_docker import COMPOSE_NAME, _project
from src.core.lu_shared_settings import recover_shared_source, shared_source_move, verified_previous_root
from src.core.shared_settings_profile import SharedSettingsSource, _profile_identity
from src.lu_prototype import LivingUniverseLauncher


def source(root, pilot=1):
    return dict(username=f"pilot{pilot}", account_id=10 + pilot, character_id=20 + pilot,
                evejs_root=str(root))


def selection(root):
    return dict(evejs_root=str(root), docker_project_name=_project(root),
                docker_compose_file=str(root / COMPOSE_NAME), lu_source_mode="downloaded")


@pytest.fixture
def docker_world(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", config.CONFIG_DIR / "config.json")
    original, candidate = tmp_path / "original", tmp_path / "candidate"
    original.mkdir()
    candidate.mkdir()
    cfg = profiles.ensure_profiles({**config.DEFAULT_CONFIG, **selection(original),
        "installation_kind": "living_universe", "runtime_backend": "docker_compose",
        "docker_control_policy": "managed", "client_settings_mode": "shared",
        "shared_settings_source": source(original)})
    config.save(profiles.add_profile(cfg, "Classic", dict(evejs_root=str(tmp_path / "classic"))))
    return original, candidate


def switch(previous, change, expected):
    host = Mock()
    updater = Mock(settings=expected, profile_id="default")
    notice = LivingUniverseLauncher._activate_lu_docker_world(host, "default", previous, change, updater=updater)
    assert notice is None
    persisted = config.load()
    host._on_settings_saved.assert_called_once_with(persisted)
    assert persisted["installation_profiles"][1] == expected["installation_profiles"][1]
    assert persisted["installation_profiles"][0]["settings"]["shared_settings_source"] == persisted["shared_settings_source"]
    return persisted, updater


@pytest.mark.parametrize("returning", [False, True])
def test_advanced_docker_activation_then_rollback_or_interrupted_return(docker_world, returning):
    original, candidate = docker_world
    token = "b" * 32
    initial = config.load()
    change = dict(selection(candidate), lu_docker_previous_root=str(original),
                  lu_docker_previous_image="sha256:" + "a" * 64, lu_docker_transaction_id=token)
    moved, updater = switch(original, change, initial)
    updater.validate_activation.assert_called_once_with(candidate, token)
    updater.finalize_activation.assert_called_once_with(candidate, token)
    assert moved["shared_settings_source"] == source(candidate)
    assert initial["shared_settings_source"] == source(original)
    _profile_identity(SharedSettingsSource.from_config(moved["shared_settings_source"]), moved["evejs_root"], None, None)

    # Keep the latest selection on disk, even if it changed after the dialog opened.
    config.save({**moved, "shared_settings_source": source(candidate, 2)})
    previous = dict(selection(original), lu_docker_transaction_id="")
    if returning:
        previous.update(lu_recovery_return=token, lu_docker_previous_root="", lu_docker_previous_image="")
    else:
        previous.update(lu_docker_previous_root=str(candidate), lu_docker_previous_image="sha256:" + "c" * 64)
    restored, updater = switch(candidate, previous, moved)
    assert restored["shared_settings_source"] == source(original, 2)
    if returning:
        updater.validate_return.assert_called_once_with(original, token)
        updater.finalize_return.assert_called_once_with(original, token)
    else:
        updater.finalize_return.assert_not_called()


@pytest.mark.parametrize("kind", ["automatic", "foreign", "incomplete"])
def test_move_preserves_sources_not_owned_by_the_previous_world(docker_world, kind):
    original, candidate = docker_world
    saved = {"automatic": {}, "foreign": source(original.parent / "classic"),
             "incomplete": {**source(original), "account_id": False}}[kind]
    config.save({**config.load(), "shared_settings_source": saved})
    moved, _ = switch(original, dict(selection(candidate), lu_docker_transaction_id="b" * 32), config.load())
    assert moved["shared_settings_source"] == saved


def test_docker_activation_rejects_source_supplied_by_updater(docker_world):
    original, candidate = docker_world
    initial = config.load()
    with pytest.raises(ValueError, match="selection"):
        switch(original, dict(selection(candidate), shared_settings_source=source(candidate, 2),
                              lu_docker_transaction_id="b" * 32), initial)
    assert config.load() == initial


def test_classic_and_unchanged_roots_do_not_rebind(docker_world):
    original, candidate = docker_world
    settings = config.load()
    assert shared_source_move(settings, original, original) == {}
    assert shared_source_move({**settings, "installation_kind": "evejs"}, original, candidate) == {}


def roster():
    return [SimpleNamespace(account_id=11, username="pilot1",
                            characters=[SimpleNamespace(char_id=21, name="Pilot One")])]


def migrated(tmp_path, monkeypatch, backend, *, secondary=False):
    """Recreate a persisted 2.1.12 switch, including the stale root in the choice."""
    from test_lu_batch import world
    from src.core import lu_batch, lu_docker_update_journal as journal

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "CONFIG_FILE", config.CONFIG_DIR / "config.json")
    tx = "b" * 32
    previous, current = tmp_path / "old", tmp_path / ("LU-" + tx[:12])
    world(previous)
    world(current, True)
    initial = {**config.DEFAULT_CONFIG, "installation_kind": "living_universe",
               "client_settings_mode": "shared", "runtime_backend": backend,
               "evejs_root": str(previous), "client_path": str(tmp_path / "tq"),
               "shared_settings_source": source(previous)}
    change = {"evejs_root": str(current)}
    if backend == "docker_compose":
        initial.update(selection(previous), docker_control_policy="managed")
    classic = {"evejs_root": str(tmp_path / "classic"), "shared_settings_source": source(tmp_path / "classic")}
    if secondary:
        registry = profiles.add_profile(profiles.ensure_profiles({**config.DEFAULT_CONFIG, **classic}),
                                        "Second world", initial)
        registry = profiles.select_profile(registry, registry["installation_profiles"][1]["id"])
    else:
        registry = profiles.add_profile(profiles.ensure_profiles(initial), "Classic", classic)
    profile_id = registry["active_installation_profile"]
    if backend == "docker_compose":
        record = journal.DockerUpdateRecord(profile_id, tx, str(previous), "sha256:" + "1"*64,
                  {"lu": "261223.1"}, {"lu": "261229.3", "commit": "b"*40}, [],
                  state="ready", candidate_image="sha256:" + "2"*64)
        directory = config.CONFIG_DIR / "lu-docker-updates"
        directory.mkdir(parents=True)
        journal.write_candidate_stamp(record)
        journal.write_profile_record(directory, record)
        journal.finish_record(directory, record, "activated")
        change.update(selection(current), lu_docker_previous_root=str(previous),
                      lu_docker_previous_image=record.source_image, lu_docker_transaction_id=tx)
    config.save(registry)
    switched = lu_batch._persist(config.load(), profile_id, change)
    config.save({**switched, "shared_settings_source": source(previous)})
    return previous, current, config.load()


@pytest.mark.parametrize("backend", ["native", "docker_compose"])
def test_repair_uses_the_selected_playthrough_even_if_classic_has_the_same_pilot(tmp_path, monkeypatch, backend):
    previous, current, cfg = migrated(tmp_path, monkeypatch, backend, secondary=True)
    chosen = cfg["active_installation_profile"]
    assert chosen != "default" and cfg["shared_settings_source"] == source(previous)
    original_classic = cfg["installation_profiles"][0]
    assert original_classic["settings"]["shared_settings_source"] == source(tmp_path / "classic")
    assert recover_shared_source(cfg, roster()) is not None
    repaired = config.load()
    assert repaired["active_installation_profile"] == chosen
    assert repaired["installation_profiles"][0] == original_classic
    assert repaired["installation_profiles"][1]["settings"]["shared_settings_source"] == source(current)
    classic = profiles.select_profile(repaired, "default")
    assert classic["shared_settings_source"] == source(tmp_path / "classic")
    assert profiles.select_profile(classic, chosen)["shared_settings_source"] == source(current)


@pytest.mark.parametrize("backend", ["native", "docker_compose"])
def test_previously_updated_profile_repaired_once_for_verified_roster(tmp_path, monkeypatch, backend):
    previous, current, cfg = migrated(tmp_path, monkeypatch, backend)
    assert verified_previous_root(cfg) == previous
    with pytest.raises(ValueError, match="current EveJS server"):
        _profile_identity(SharedSettingsSource.from_config(cfg["shared_settings_source"]), str(current), None, None)
    updated = recover_shared_source(cfg, roster())
    assert updated == config.load()
    assert updated["shared_settings_source"] == source(current)
    assert updated["installation_profiles"][0]["settings"]["shared_settings_source"] == source(current)
    assert updated["installation_profiles"][1] == cfg["installation_profiles"][1]
    _profile_identity(SharedSettingsSource.from_config(updated["shared_settings_source"]), str(current), None, None)
    monkeypatch.setattr(config, "save", lambda *_: pytest.fail("unnecessary settings write"))
    assert recover_shared_source(updated, roster()) is None


@pytest.mark.parametrize("backend", ["native", "docker_compose"])
@pytest.mark.parametrize("reason", ["missing", "id", "account", "username", "duplicate", "conflict", "foreign",
                                    "stale", "wrong_receipt", "other_playthrough", "automatic",
                                    "pending_old", "pending_new", "registry_mismatch"])
def test_unproven_profile_is_not_reassigned(tmp_path, monkeypatch, backend, reason):
    previous, current, cfg = migrated(tmp_path, monkeypatch, backend)
    accounts = roster()
    if reason == "missing":
        accounts.clear()
    elif reason == "id":
        accounts[0].characters[0].char_id += 1
    elif reason == "account":
        accounts[0].account_id += 1
    elif reason == "username":
        accounts[0].username = "different"
    elif reason == "duplicate":
        accounts.extend(roster())
    elif reason == "conflict":
        accounts.extend(roster())
        accounts[-1].account_id += 1
    elif reason == "foreign":
        cfg["shared_settings_source"] = source(tmp_path / "classic")
        config.save(cfg)
    elif reason == "automatic":
        cfg["shared_settings_source"] = {}
        config.save(cfg)
    elif reason == "stale":
        config.save({**cfg, "shared_settings_source": source(current, 2)})
    elif reason in ("pending_old", "pending_new"):
        from src.core.lu_docker_update_journal import PENDING
        from src.core.lu_world_update import RECOVERY_STATE
        state = (previous if reason == "pending_old" else current) / (
            RECOVERY_STATE if backend == "native" else PENDING)
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text("{}")
        assert verified_previous_root(cfg) is None
    elif reason == "registry_mismatch":
        cfg["installation_profiles"][0]["settings"]["evejs_root"] = str(previous)
        assert verified_previous_root(cfg) is None
    elif reason == "wrong_receipt":
        if backend == "native":
            cfg["lu_migration_rollbacks"]["default"]["current_id"][1] += 1
            config.save(cfg)
        else:
            (current / ".lu-public-docker-generation.json").write_text("{}")
    elif reason == "other_playthrough":
        cfg = profiles.add_profile(cfg, "Previous", {"evejs_root": str(previous)})
        config.save(cfg)
    before = config.CONFIG_FILE.read_bytes()
    assert recover_shared_source(cfg, accounts) is None
    assert config.CONFIG_FILE.read_bytes() == before


@pytest.mark.parametrize("backend", ["native", "docker_compose"])
def test_only_current_roster_can_trigger_repair_in_the_launcher(tmp_path, monkeypatch, backend):
    from src.app import MainWindow
    previous, current, cfg = migrated(tmp_path, monkeypatch, backend)
    token = SimpleNamespace(target_identity="verified")
    owner = Mock(_cfg=cfg, _close_in_progress=False, _account_request_token=token, _settings_page=Mock())
    owner._data_token_is_current.return_value = True
    owner._clear_unavailable_roster.return_value = False
    owner._docker_data_selection_is_current.return_value = True
    owner._docker_mode.return_value = backend == "docker_compose"
    result = SimpleNamespace(token=object(), accounts=roster(), statistics_pending=True,
                             selection=SimpleNamespace(target_identity="verified"))
    MainWindow._on_account_load_completed(owner, result)
    assert config.load()["shared_settings_source"] == source(previous)
    result.token = token
    MainWindow._on_account_load_completed(owner, result)
    assert owner._cfg["shared_settings_source"] == config.load()["shared_settings_source"] == source(current)
    owner._settings_page.rebind_shared_profile.assert_called_once_with(source(previous), source(current))


def test_recover_after_older_docker_rollback_is_bound_to_reverse_receipt(tmp_path, monkeypatch):
    previous, current, cfg = migrated(tmp_path, monkeypatch, "docker_compose")
    cfg.update(selection(previous), lu_docker_transaction_id="", lu_docker_previous_root=str(current),
               lu_docker_previous_image="sha256:" + "2"*64, shared_settings_source=source(current))
    config.save(cfg)
    assert recover_shared_source(cfg, roster())["shared_settings_source"] == source(previous)
