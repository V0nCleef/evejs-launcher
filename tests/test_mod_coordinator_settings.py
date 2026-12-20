import json
import time
from pathlib import Path
from types import SimpleNamespace
import pytest

from PyQt6.QtWidgets import QMainWindow

from src.core.application_operations import active_mutations
from src.ui.mod_coordinator import ModCoordinator


def wait_idle(qapp, coordinator):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        qapp.processEvents()
        if coordinator._token is None:
            qapp.processEvents()  # deliver a reviewed operation's deferred continuation
            if coordinator._token is None:
                break
        if coordinator._thread is not None:
            coordinator._thread.wait(5)
    qapp.processEvents()
    assert coordinator._token is None


def test_connect_only_settings_cannot_start_an_edit(qapp, monkeypatch):
    from src.ui import mod_coordinator
    owner = QMainWindow()
    coordinator = ModCoordinator(owner)
    coordinator._page = SimpleNamespace(_can_mutate=lambda: False)
    errors = []
    monkeypatch.setattr(mod_coordinator.QMessageBox, "warning", lambda _parent, _title, message: errors.append(message))
    coordinator.configure(SimpleNamespace(settings_schema={"schemaVersion": 1}))
    assert errors == ["Connect-only Docker mode cannot change mod or Compose state."]
    assert coordinator._token is None and coordinator._dialog is None
    owner.deleteLater()


@pytest.mark.parametrize("outside_edit", [False, True])
def test_configure_opens_and_saves_through_real_qt_worker(qapp, tmp_path, monkeypatch, outside_edit):
    folder = tmp_path / "mods" / "Example"
    folder.mkdir(parents=True)
    (tmp_path / "config").mkdir()
    target = tmp_path / "config" / "example.json"
    target.write_text('{"value": false, "unrelated": 42}')
    schema = {"schemaVersion": 1,
        "files": [{"id": "c", "base": "evejs", "path": "config/example.json", "format": "json"}],
        "fields": [{"id": "on", "label": "Enabled", "type": "boolean", "default": False, "file": "c", "key": ["value"], "restart": "game_server"}]}
    manifest = folder / "evejs-launcher.mod.json"
    manifest.write_text(json.dumps({"settings": schema}))
    mod = SimpleNamespace(name="Example", path=folder, evejs_root=tmp_path, settings_schema=schema, manifest_path=manifest)
    owner = QMainWindow()
    owner._cfg = {"evejs_root": str(tmp_path), "client_path": str(tmp_path / "missing-client")}
    owner._accounts = []
    owner._close_in_progress = False
    busy = []
    owner._set_operation_controls_busy = busy.append
    coordinator = ModCoordinator(owner)
    coordinator.configure(mod)
    assert "mod_operation" in active_mutations(owner)
    wait_idle(qapp, coordinator)
    dialog = coordinator._dialog
    assert dialog is not None and dialog.isVisible()
    assert json.loads(target.read_text())["value"] is False
    dialog._controls["on"].click()
    assert dialog.is_dirty()
    if outside_edit:
        from src.ui import mod_coordinator
        from src.widgets.mod_conflict_dialog import ModConflictDialog
        class ApplyDraft(ModConflictDialog):
            def exec(self):
                self.policy.setCurrentIndex(1)
                self.accept()
                return 1
        monkeypatch.setattr(mod_coordinator, "ModConflictDialog", ApplyDraft)
        target.write_text('{"value": true, "unrelated": 42}')
    dialog.save_button.click()
    wait_idle(qapp, coordinator)
    assert not dialog.is_dirty()
    assert json.loads(target.read_text()) == {"value": True, "unrelated": 42}
    assert busy == [True, False] * (3 if outside_edit else 2)
    dialog.close()
    owner.deleteLater()


def test_package_import_does_not_require_a_configured_client_to_exist(qapp, tmp_path, monkeypatch):
    from src.ui import mod_coordinator
    root = tmp_path / "evejs"
    root.mkdir()
    source = tmp_path / "Example"
    source.mkdir()
    (source / "loader.js").write_text("module.exports = {};\n")
    owner = QMainWindow()
    owner._cfg = {"evejs_root": str(root), "client_path": str(tmp_path / "missing-client")}
    owner._docker_mode = lambda: False
    coordinator = ModCoordinator(owner)
    errors, results = [], []
    monkeypatch.setattr(mod_coordinator.QMessageBox, "warning", lambda *args: errors.append(args[-1]))
    monkeypatch.setattr(mod_coordinator.QFileDialog, "getExistingDirectory", lambda *args: str(source))
    monkeypatch.setattr(coordinator, "run", lambda operation, callback: results.append(operation()))
    coordinator.import_package("folder")
    assert not errors and len(results) == 1
    assert (root / results[0].relative_path / "loader.js.disabled").is_file()
    # Helpers and shared cleanup still capture the actual client. A stale path
    # must not silently discard its contributions or binary restoration work.
    with pytest.raises(FileNotFoundError):
        coordinator._context()
    owner.deleteLater()


def test_terminal_ui_nested_loop_does_not_release_operation_early(qapp):
    owner = QMainWindow()
    owner._close_in_progress = False
    owner._set_operation_controls_busy = lambda busy: None
    coordinator = ModCoordinator(owner)
    observed = []

    def present(result):
        assert result.success
        coordinator._finish()
        qapp.processEvents()
        observed.append(active_mutations(owner))

    assert coordinator.run(lambda: "done", present)
    wait_idle(qapp, coordinator)
    assert observed == [("mod_operation",)]
    assert active_mutations(owner) == ()
    owner.deleteLater()


@pytest.mark.parametrize("automatic", [False, True])
@pytest.mark.parametrize("target", [None, "verified-docker-target"])
@pytest.mark.parametrize("scoped", [False, True])
def test_shared_mod_settings_use_the_launchers_persistent_source(qapp, tmp_path, monkeypatch, automatic, target, scoped):
    from src.app import MainWindow
    from src.core.db import Account, Character
    from src.ui import mod_coordinator
    from src.core.shared_settings_profile import (
        SharedSettingsSource, resolve_shared_profile_source, shared_profile_main_folder,
    )
    profiles = tmp_path / "launcher" / "Profiles"
    tq = profiles / "account-a" / "tq"
    tq.mkdir(parents=True)
    root = tmp_path / "server"
    root.mkdir()
    source = SharedSettingsSource("account-a", 11, 90000001, str(root))
    monkeypatch.setattr("src.core.overview_patch.is_eve_client_running", lambda: False)
    if automatic:
        resolve_shared_profile_source(tq, profiles.parent / "SharedSettings", None,
            account_id=11, character_id=90000001, evejs_root=str(root), target_identity=target)
    owner = MainWindow.__new__(MainWindow)
    QMainWindow.__init__(owner)
    owner._cfg = {"evejs_root": str(root), "client_settings_mode": "shared",
        "shared_settings_folder": str(tmp_path / "obsolete"),
        "shared_settings_source": {} if automatic else source.as_dict(),
        "runtime_backend": "docker_compose" if target else "native"}
    owner._current_observed_docker_target_identity = lambda: target
    owner._data_load_error = None
    owner._data_selection = SimpleNamespace(target_identity=target or 'native:fixture', group_identity='data:fixture')
    storage_options = {}
    if scoped:
        from src.core.groups import installation_group_identity
        owner._cfg['active_installation_profile'] = 'default'
        storage_options = dict(storage_identity=installation_group_identity(owner._cfg, owner._data_selection),
                               storage_root=profiles.parent / 'SharedProfiles')
    owner._accounts = [
        Account("account-a", 11, "0", False, [Character(90000001, "Visible Pilot")]),
        Account("account-b", 12, "0", False, [Character(90000002, "Hidden Pilot")], hidden=True),
    ]
    schema = {"schemaVersion": 1,
        "files": [{"id": "c", "base": "profile_settings", "path": "core_public__.yaml", "format": "yaml"}],
        "fields": [{"id": "on", "label": "Enabled", "type": "boolean", "default": False,
            "file": "c", "key": ["value"], "restart": "client"}]}
    mod = SimpleNamespace(name="Example", path=root / "mods/Example", evejs_root=root,
        settings_schema=schema, manifest_path=root / "manifest.json")
    mod.path.mkdir(parents=True)
    expected = shared_profile_main_folder(tq, source, evejs_root=str(root), target_identity=target, **storage_options)
    expected.mkdir(parents=True)
    monkeypatch.setattr(mod_coordinator, "PROFILES_ROOT", profiles)

    def choose(_parent, _title, _label, names, *_args):
        assert names == ["account-a"]
        return names[0], True

    monkeypatch.setattr(mod_coordinator.QInputDialog, "getItem", choose)
    errors, contexts = [], []
    monkeypatch.setattr(mod_coordinator.QMessageBox, "warning", lambda *args: errors.append(args[-1]))
    monkeypatch.setattr(mod_coordinator.ModSettingsSession, "open", lambda context, *args, **kwargs: contexts.append(context))
    coordinator = ModCoordinator(owner)
    monkeypatch.setattr(coordinator, "run", lambda operation, callback: operation())
    coordinator.configure(mod)
    assert not errors
    assert contexts[0].profile_settings_root == expected
    assert contexts[0].profile_settings_storage_root == expected

    # A profile change while the chooser is open must still cancel the edit.
    def switch_profile(*args):
        choice = choose(*args)
        owner._cfg["active_installation_profile"] = "different"
        return choice

    monkeypatch.setattr(mod_coordinator.QInputDialog, "getItem", switch_profile)
    monkeypatch.setattr(mod_coordinator, "client_profiles_root",
                        lambda *_args: pytest.fail("Looked up a different installation after the picker"))
    coordinator.configure(mod)
    assert len(contexts) == 1
    assert errors == [mod_coordinator.translate_ui_phrase(
        "The selected EveJS installation changed. Refresh Mods and try again."
    )]
    owner.deleteLater()
