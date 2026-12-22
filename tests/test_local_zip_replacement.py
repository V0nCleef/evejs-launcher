import json
import os
from pathlib import Path
import time
from types import SimpleNamespace
import uuid
import zipfile

import pytest
from PyQt6.QtCore import Qt, QTimer, QEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QDialog, QMainWindow, QMessageBox, QWidget

from error_prompt import ErrorCenter
from src.core import mod_updates
from src.core.local_mod_packages import LocalModPackages, LocalModPackageError
from src.core.local_mod_replace import review_zip, replace_zip
from src.core.mod_manifest import scan_mods, MANIFEST_FILENAME
from src.core.mod_operations import ModOperationContext
from src.core.mod_update_source import ModUpdateError
from src.core.runtime.docker_setup import DockerSetupDraft
from src.core.service_status import DockerControlPolicy, RuntimeBackend
from src.pages import mods_page
from src.ui import mod_coordinator as ui


def archive(tmp_path, version="1.1.0", *, folder="New name", ident="creator.demo", code="//new", **extra):
    path = tmp_path / "release.zip"
    with zipfile.ZipFile(path, "w") as out:
        if version:
            manifest = dict(schemaVersion=3, id=ident, displayName="Demo", version=version,
                            kind="loader", activation={"strategy": "loader_rename"}, restart="game_server")
            out.writestr(folder + "/" + MANIFEST_FILENAME, json.dumps({**manifest, **extra}))
        out.writestr(folder + "/loader.js", code)
        out.writestr(folder + "/config.json", "defaults")
    return path


def prepare(tmp_path, enabled=True, legacy=False):
    root = tmp_path / "world"
    root.mkdir()
    packages = LocalModPackages(root)
    target = root / "mods" / "Example"
    packages.import_package(archive(tmp_path, None if legacy else "1.0.0", folder="Example", code="//old"),
                            enabled=enabled)
    (target / "obsolete.js").write_text("old")
    (target / "config.json").write_text("custom")
    (root / "outside.txt").write_text("untouched")
    sibling = root / "mods" / "A"
    sibling.mkdir()
    (sibling / "loader.js").write_text("//sibling")
    packages.set_order(reversed(scan_mods(root)))
    source = archive(tmp_path, None if legacy else "1.1.0", folder="Example" if legacy else "Renamed")
    return root, packages, target, source


@pytest.fixture(params=["native", "docker"])
def backend(request, monkeypatch):
    if request.param == "docker":
        monkeypatch.setattr(mod_updates, "_offline_docker_update_identity", lambda op, **kw: "local-project")
    return request.param


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("legacy", [True, False])
def test_replace(tmp_path, backend, enabled, legacy):
    root, packages, target, source = prepare(tmp_path, enabled, legacy)
    context = ModOperationContext(root, backend=backend, docker_control_policy="managed")
    original_zip = source.read_bytes()
    registry = packages.registry_path.read_bytes()
    review = review_zip(packages.inspect(source), context)
    assert review.folder == "Example" and review.enabled == enabled
    assert (target / "config.json").read_text() == "custom"
    replace_zip(review, context, guard=lambda: None)
    mods = packages.sort_mods(scan_mods(root))
    assert mods[0].path == target and mods[0].active == enabled and len(mods) == 2
    assert (target / ("loader.js" if enabled else "loader.js.disabled")).read_text() == "//new"
    assert (target / "config.json").read_text() == "defaults"
    assert (root / "outside.txt").read_text() == "untouched"
    assert not (target / "obsolete.js").exists()
    assert packages.registry_path.read_bytes() == registry and original_zip == source.read_bytes()
    assert not mod_updates.pending_updates(root)
    with pytest.raises(ModUpdateError, match="already installed"):
        review_zip(packages.inspect(source), context)


@pytest.mark.parametrize("interrupted", [False, True])
def test_recover(tmp_path, backend, monkeypatch, interrupted):
    root, packages, target, source = prepare(tmp_path)
    context = ModOperationContext(root, backend=backend, docker_control_policy="managed")
    review = review_zip(packages.inspect(source), context)
    original = Path.rename
    failure = KeyboardInterrupt if interrupted else OSError

    def fail(path, dest):
        if dest == target and path.parent.name == "staging":
            raise failure("interrupted")
        return original(path, dest)

    with monkeypatch.context() as m:
        m.setattr(Path, "rename", fail)
        with pytest.raises(KeyboardInterrupt if interrupted else ModUpdateError, match="interrupted"):
            replace_zip(review, context, guard=lambda: None)
    if interrupted:
        [(journal, data)] = mod_updates.pending_updates(root)
        assert not target.exists()
        with pytest.raises(ModUpdateError):
            mod_updates.recover_update(journal, ModOperationContext(root, backend="docker" if backend == "native" else "native",
                                                                   docker_control_policy="managed"), guard=lambda: None)
        mod_updates.recover_update(journal, context, guard=lambda: None)
    assert not mod_updates.pending_updates(root)
    assert (target / "config.json").read_text() == "custom"
    assert (target / "loader.js").read_text() == "//old"


@pytest.mark.parametrize("change", ["zip", "installed", "guard", "after_swap"])
def test_changed_review(tmp_path, backend, monkeypatch, change):
    root, packages, target, source = prepare(tmp_path)
    context = ModOperationContext(root, backend=backend, docker_control_policy="managed")
    review = review_zip(packages.inspect(source), context)
    if change == "zip":
        archive(tmp_path, code="//changed")
    if change == "installed":
        (target / "changed").touch()
    if change == "after_swap":
        original = mod_updates._current
        def fail(root, folder):
            item = original(root, folder)
            if item.version == "1.1.0":
                raise ModUpdateError("failed")
            return item
        monkeypatch.setattr(mod_updates, "_current", fail)
    def guard():
        if change == "guard":
            raise ModUpdateError("busy")
    with pytest.raises(ModUpdateError):
        replace_zip(review, context, guard=guard)
    assert not mod_updates.pending_updates(root)
    assert (target / "loader.js").read_text() == "//old"


@pytest.mark.parametrize("fail_commit", [True, False])
def test_pending_toggle_follows_package(tmp_path, backend, monkeypatch, fail_commit):
    from src.core.mod_activation_state import read_mod_activation_state, ActivationPhase
    from src.core.mod_operations import change_mod_state
    from src.core.mod_runtime_state import mod_contract_sha256, mod_state_key

    root, packages, target, source = prepare(tmp_path, enabled=False)
    context = ModOperationContext(root, backend=backend, docker_control_policy="managed")
    mod = packages.sort_mods(scan_mods(root))[0]
    change_mod_state(mod, True, context)
    review = review_zip(packages.inspect(source), context)
    if fail_commit:
        original_save = mod_updates._save
        def fail(path, data):
            if data["phase"] == "complete":
                raise OSError("disk full")
            return original_save(path, data)
        monkeypatch.setattr(mod_updates, "_save", fail)
        with pytest.raises(ModUpdateError, match="original mod is back in place"):
            replace_zip(review, context, guard=lambda: None)
    else:
        replace_zip(review, context, guard=lambda: None)
    updated = packages.sort_mods(scan_mods(root))[0]
    assert updated.version == ("1.0.0" if fail_commit else "1.1.0")
    intent = read_mod_activation_state(root).for_mod(mod_state_key(updated))
    assert updated.active and intent.desired and intent.phase is ActivationPhase.PENDING_RESTART
    assert intent.contract_sha256 == mod_contract_sha256(updated)


def test_late_changes_keep_recovery_copy(tmp_path, backend, monkeypatch):
    root, packages, target, source = prepare(tmp_path)
    context = ModOperationContext(root, backend=backend, docker_control_policy="managed")
    review = review_zip(packages.inspect(source), context)
    original = mod_updates._save
    def interrupt(journal, data):
        if data["phase"] == "complete":
            (target / "user-file").write_text("new settings")
            raise OSError("commit failed")
        original(journal, data)
    with monkeypatch.context() as m:
        m.setattr(mod_updates, "_save", interrupt)
        with pytest.raises(ModUpdateError, match="Recover mod update"):
            replace_zip(review, context, guard=lambda: None)
    [(journal, data)] = mod_updates.pending_updates(root)
    with pytest.raises(ModUpdateError, match="current folder changed"):
        mod_updates.recover_update(journal, context, guard=lambda: None)
    assert (target / "user-file").read_text() == "new settings"
    assert (journal.parent / "previous" / "config.json").read_text() == "custom"
    (target / "user-file").rename(root / "saved-file")
    mod_updates.recover_update(journal, context, guard=lambda: None)
    assert not mod_updates.pending_updates(root)
    assert (target / "config.json").read_text() == "custom"


def test_reject_unsafe_and_ambiguous(tmp_path):
    root, packages, target, source = prepare(tmp_path)
    context = ModOperationContext(root)
    assert review_zip(packages.inspect(archive(tmp_path, "0.9.9")), context).downgrade
    for changes in (dict(ident="wrong", folder="Example"), dict(kind="settings"),
                    dict(supportedBackends=["docker"]), dict(requires=["missing"])):
        with pytest.raises((ValueError, LocalModPackageError)):
            review_zip(packages.inspect(archive(tmp_path, **changes)), context)
    archive(tmp_path)
    (target / "unins000.dat").touch()
    with pytest.raises(LocalModPackageError, match="installer"):
        review_zip(packages.inspect(source), context)
    (target / "unins000.dat").unlink()
    packages.import_package(source)
    with pytest.raises(ModUpdateError, match="exactly one"):
        review_zip(packages.inspect(source), context)


def test_docker_policy_and_project_change(tmp_path, monkeypatch):
    root, packages, target, source = prepare(tmp_path)
    context = ModOperationContext(root, backend="docker", docker_control_policy="managed")
    with pytest.raises(ModUpdateError, match="managed Docker"):
        review_zip(packages.inspect(source), ModOperationContext(root, backend="docker", docker_control_policy="connect_only"))
    monkeypatch.setattr(mod_updates, "_offline_docker_update_identity", lambda op, **kw: "first")
    review = review_zip(packages.inspect(source), context)
    monkeypatch.setattr(mod_updates, "_offline_docker_update_identity", lambda op, **kw: "second")
    with pytest.raises(ModUpdateError):
        replace_zip(review, context, guard=lambda: None)
    assert (target / "loader.js").read_text() == "//old"


def wait(app, ready):
    deadline = time.monotonic() + 85
    while time.monotonic() < deadline:
        app.processEvents()
        if ready():
            app.processEvents()
            if ready():
                return
        time.sleep(.005)
    assert ready()


@pytest.mark.parametrize("runtime", ["native", "docker"])
def test_add_zip_ui(qapp, tmp_path, monkeypatch, runtime):
    root, packages, target, source = prepare(tmp_path)
    docker = runtime == "docker"
    monkeypatch.setattr(mods_page.config, "CONFIG_DIR", tmp_path / "app")
    monkeypatch.setattr("src.ui.mod_update_controller.is_eve_client_running", lambda: False)
    if docker and os.getenv("EVEJS_TEST_LOCAL_DOCKER") != "1":
        monkeypatch.setattr(mod_updates, "_offline_docker_update_identity", lambda op, **kw: "local-project")
    owner = QMainWindow()
    owner._cfg = {"evejs_root": str(root)}
    owner._close_in_progress = False
    owner._docker_mode = lambda: docker
    owner._native_game_running = lambda **kw: False
    page = mods_page.ModsPage(owner, defer_inventory=True)
    page.set_evejs_root(str(root))
    if docker:
        # Only config, identity and ps are read. No up/pull, ports or volumes.
        services = {key: dict(image="example.invalid/fixture:1", ports=[f"127.0.0.1:{port}:{port}" for port in ports])
                    for key, ports in (("market", [40110]), ("server", [5222, 26000, 26001, 26002, 26003]))}
        (root / "compose.yaml").write_text(json.dumps(dict(services=services)))
        draft = DockerSetupDraft(str(root), "", "ziptest" + uuid.uuid4().hex, "managed", False, "")
        owner._docker_setup_draft = lambda: draft
        owner._docker_log_target_factory = lambda: None
        owner._current_observed_docker_target_identity = lambda: None
        page.set_runtime_context(RuntimeBackend.DOCKER_COMPOSE, DockerControlPolicy.MANAGED)
    owner._set_operation_controls_busy = page.set_lifecycle_busy
    host = ui.ModCoordinator(owner)
    host.attach(page)
    errors, dialogs = [], []
    monkeypatch.setattr(ui.QFileDialog, "getOpenFileName", lambda *a: (str(source), ""))
    monkeypatch.setattr(ui.QMessageBox, "warning", lambda *a: errors.append(a[-1]))
    monkeypatch.setattr(ui.QMessageBox, "information", lambda *a: errors.append(a[-1]))
    original = ui.QMessageBox.exec
    def answer(box):
        dialogs.append((box.text(), box.defaultButton() == box.button(QMessageBox.StandardButton.Cancel)))
        button = box.defaultButton() if len(dialogs) == 1 else next(
            b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.AcceptRole)
        QTimer.singleShot(0, button.click)
        return original(box)
    monkeypatch.setattr(ui.QMessageBox, "exec", answer)
    def idle():
        return host._token is None and host._guided_import_pending is None and not host._refresh_timer.isActive()
    try:
        wait(qapp, idle)
        for i in [1, 2]:
            assert page.add_zip_btn.isEnabled()
            page.add_zip_btn.click()
            wait(qapp, idle)
            assert not errors, errors
            assert len(dialogs) == i and dialogs[-1][1] and "1.0.0 → 1.1.0" in dialogs[-1][0]
            assert (target / "loader.js").read_text() == ("//old" if i == 1 else "//new")
    finally:
        owner._close_in_progress = True
        host._updates.poll_timer.stop()
        host._refresh_timer.stop()
        wait(qapp, lambda: host._token is None)
        owner.close()
        owner.deleteLater()
        qapp.sendPostedEvents(owner, QEvent.Type.DeferredDelete)
        qapp.processEvents()


def test_lyra_dismiss_then_open(qapp, tmp_path, backend):
    owner = QMainWindow()
    owner.resize(900, 600)
    owner.empire = "Amarr"
    owner._close_in_progress = False
    owner._status_bar = SimpleNamespace(language_changed=QTimer(owner).timeout)
    owner.lyra = SimpleNamespace(window=owner, doll=QWidget(owner), changed=QTimer(owner).timeout,
        mascot=True, stopped=False, picker=None, animated=False, fade=QTimer(owner), shortcuts=QWidget(owner),
        sign=QWidget(owner), pose=lambda *_: None)
    owner.lyra.doll.setGeometry(350, 10, 40, 40)
    alerts = ErrorCenter(owner)
    scope = ("regular", backend == "docker", str(tmp_path), "world")
    owner.show()
    try:
        alerts.observed("Error", "One", key="market", scope=scope)
        alerts.report("Error", "Two", scope=scope)
        bubble = alerts.message
        assert bubble.isVisible() and len(alerts.pending) == 2
        QTest.mouseClick(bubble, Qt.MouseButton.RightButton)
        assert not alerts.pending and bubble.isHidden() and alerts.reader is None
        alerts.observed("Error", "One", key="market", scope=scope)
        assert not alerts.pending
        alerts.observed("Error", "", key="market", scope=scope)
        alerts.observed("Error", "One", key="market", scope=scope)
        QTest.mouseClick(bubble, Qt.MouseButton.LeftButton)
        assert alerts.reader and alerts.reader.item.detail == "One"
        alerts.reader.close()
        assert not alerts.pending
        dialog = QDialog(owner)
        dialog.resize(640, 380)
        dialog._orbitErrorOwner = alerts
        dialog.open()
        alerts.report("Failure", "Another", scope=scope)
        assert alerts.inline and alerts.inline[1].isVisible()
        QTest.mouseClick(alerts.inline[1], Qt.MouseButton.RightButton)
        assert not alerts.pending and alerts.inline is None and dialog.isVisible()
        dialog.close()
    finally:
        alerts.stop()
        owner.close()
        owner.deleteLater()
        qapp.processEvents()
