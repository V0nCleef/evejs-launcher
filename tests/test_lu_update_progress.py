"""Exercise the actual modal dialog, worker, feed validation and review cleanup offline."""
import hashlib
import io
import json
import time
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from src.core import public_lu_release as feed
from src.core.lu_world_update import WorldVersion, UpdatePlan, read_world_version
from src.widgets.lu_world_update_dialog import LUWorldUpdateDialog, LUDockerUpdateDialog


def wait_for(predicate):
    deadline = time.monotonic() + 10
    while not predicate():
        assert time.monotonic() < deadline
        QTest.qWait(10)


@pytest.fixture(params=["Native", "Docker"])
def dialog(request, qapp, tmp_path):
    root = tmp_path / "world"
    (root / "config").mkdir(parents=True)
    (root / "config/version.json").write_text(json.dumps(dict(evejsVersion="261130.2")))
    (root / "config/lu-version.json").write_text(json.dumps(dict(
        format=1, luRelease="261223.1", bundle=32, commit="a"*40, evejsVersion="261130.2", worldDataLevel=1)))
    updater = SimpleNamespace(root=root, settings={}, interrupted=False, preview=Mock(), apply=Mock())
    if request.param == "Native":
        window = LUWorldUpdateDialog(updater, can_change=lambda: True)
    else:
        window = LUDockerUpdateDialog(updater, can_change=lambda: True, can_recover=lambda: True, activate=Mock())
    window.open()
    yield window
    wait_for(lambda: window.worker is None)
    if window.isVisible():
        window.reject()
        wait_for(lambda: not window.isVisible() and window.worker is None)
    window.deleteLater()


def offer(monkeypatch, build="261223.1", commit="a", data=b"test"):
    name = f"LU-{build}.tar.zst"
    package = feed.Release(build, name, commit*40, hashlib.sha256(data).hexdigest(),
                           len(data), f"{feed.WEB}/releases/download/v{build}/{name}")
    monkeypatch.setattr(feed, "latest", lambda: package)
    return package


def test_same_release_skips_download_and_dry_run(dialog, monkeypatch):
    offer(monkeypatch)
    download = Mock(side_effect=AssertionError("unexpected transfer"))
    monkeypatch.setattr(feed, "response", download)
    assert "LU 1.0.2" in dialog.versions.text() and "261223.1" in dialog.versions.text()
    dialog.github_button.click()
    wait_for(lambda: dialog.worker is None)
    assert "already have" in dialog.status.text()
    assert "LU 1.0.2" in dialog.candidate_value.text()
    assert not dialog.apply_button.isEnabled() and dialog.workspace is None
    assert not dialog.clock.isActive() and dialog.progress_bar.isHidden()
    download.assert_not_called()
    dialog.updater.preview.assert_not_called()


@pytest.mark.parametrize("build", ["261223.1", "261229.3"])
def test_real_download_meter_and_elapsed_then_review(dialog, monkeypatch, build):
    data = b"x"*1048576
    offer(monkeypatch, build, "b", data)
    resume = Event()

    class SlowResponse(io.BytesIO):
        def read(self, size):
            if self.tell() == len(data)//2:
                assert resume.wait(8)
            return super().read(size)

    monkeypatch.setattr(feed, "response", lambda _: SlowResponse(data))
    current = read_world_version(dialog.updater.root)
    candidate = WorldVersion("261223.2", build, 33, "b"*40, 2)
    dialog.updater.preview.return_value = UpdatePlan(None, current, candidate, True, "test preview")
    dialog.github_button.click()
    try:
        wait_for(lambda: dialog.progress_bar.value() == 50 or dialog.worker is None)
        assert dialog.progress_bar.value() == 50, dialog.details.toPlainText()
        assert "50%" in dialog.status.text() and "0.5 / 1.0 MiB" in dialog.status.text()
        assert dialog.elapsed.isVisible() and dialog.clock.isActive()
        assert candidate.lu_label.split(" (")[0] in dialog.candidate_value.text()
        wait_for(lambda: not dialog.elapsed.text().endswith("00:00"))
        assert not dialog.apply_button.isEnabled()
    finally:
        resume.set()
    wait_for(lambda: dialog.worker is None)
    assert dialog.apply_button.isEnabled(), dialog.details.toPlainText()
    assert dialog.progress_bar.isHidden() and not dialog.clock.isActive()
    assert dialog.updater.preview.call_args.kwargs["offer"].commit == "b"*40
    workspace = dialog.workspace
    dialog.close_button.click()
    wait_for(lambda: dialog.worker is None)
    assert not workspace.exists()


@pytest.mark.parametrize("close", ["button", "escape", "window"])
def test_cancel_review_waits_for_safe_boundary_then_closes(dialog, close):
    release = Event()

    def preview(*args, progress, **kwargs):
        progress("Previewing changes…")
        assert release.wait(5)
        progress("Verifying…")

    dialog.updater.preview.side_effect = preview
    dialog._begin_review(("local", "digest"))
    try:
        wait_for(lambda: dialog.status.text() == "Previewing changes…" or dialog.worker is None)
        assert dialog.worker is not None, dialog.details.toPlainText()
        workspace = dialog.workspace
        assert dialog.close_button.text() == "Cancel review"
        if close == "button":
            dialog.close_button.click()
        elif close == "escape":
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
        else:
            dialog.close()
        assert "Cancelling" in dialog.status.text()
        assert dialog.isVisible() and workspace.exists()
    finally:
        release.set()
    wait_for(lambda: dialog.worker is None)
    assert not dialog.isVisible() and not workspace.exists()
    assert dialog.plan is None
    dialog.updater.apply.assert_not_called()


def test_no_cancel_while_mutating(dialog):
    release = Event()

    def operation(progress):
        progress("Saving…")
        assert release.wait(5)
        return "ok"

    dialog._start("recover", operation, "Starting…")
    try:
        wait_for(lambda: dialog.status.text() == "Saving…")
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        dialog.close()
        assert not dialog.close_button.isEnabled()
        assert dialog.isVisible() and not dialog.worker.cancel.is_set()
        assert dialog.elapsed.isVisible()
    finally:
        release.set()
    wait_for(lambda: dialog.worker is None)
    assert dialog.close_button.isEnabled()


def test_unknown_version_keeps_stamp():
    assert WorldVersion("261223.2", "270101.5", 44).lu_label == "LU 270101.5 (bundle 44)"


def test_native_pending_first_start_blocks_repeat_and_offers_home(tmp_path, qapp):
    from src.core.lu_world_update import NativeUpdateStatus

    (tmp_path / "tools").mkdir()
    (tmp_path / "tools/lu-update.js").touch()
    pending = NativeUpdateStatus(False, None, None, "", "pre-update", False, False, "", None)
    updater = SimpleNamespace(root=tmp_path, status=Mock(return_value=pending), preview=Mock())
    window = LUWorldUpdateDialog(updater, can_change=lambda: True)
    window.open()
    window.review_github_offer(object())
    wait_for(lambda: window.worker is None)
    assert not window.github_button.isEnabled() and not window.review_button.isEnabled()
    assert "Start Stack" in window.startup_status.text() and "pre-update" in window.startup_status.text()
    assert not window.confirm_button.isEnabled() and window.apply_button.isHidden()
    assert window.next_button.isVisible() and window.next_button.text() == "Go to Home"
    updater.preview.assert_not_called()
    window.next_button.click()
    assert window.next_page == "home" and not window.isVisible()
    window.deleteLater()


def test_native_migration_routes_local_archive_to_separate_setup(tmp_path, qapp, monkeypatch):
    from src.core.lu_world_update import NativeMoveRequired
    from src.widgets.lu_install_wizard import LUInstallWizard, PACKAGE_SOURCE, IS_LINUX

    source = tmp_path / "original"
    source.mkdir()
    archive = tmp_path / "LU-261229.3.tar.zst"
    candidate = WorldVersion("261223.2", "261229.3", 33, "b"*40, 2)
    updater = SimpleNamespace(root=source, preview=Mock(side_effect=NativeMoveRequired(candidate)))
    window = LUWorldUpdateDialog(updater, can_change=lambda: True)
    window.open()
    window._begin_review((archive, "digest"))
    wait_for(lambda: window.worker is None)
    assert window.next_button.text() == "Set up migration…" and window.apply_button.isHidden()
    assert "LU 1.0.3" in window.candidate_value.text()
    window.next_button.click()
    wait_for(lambda: window.worker is None)
    assert window.next_page == "migration" and not window.isVisible()
    monkeypatch.setattr(LUInstallWizard, "start_input_check", lambda self: None)
    wizard = LUInstallWizard()
    wizard.prepare_migration(source, window.local_archive)
    page = wizard.destination_page
    assert page.backend_combo.currentData() == ("linux_native" if IS_LINUX else "native")
    assert page.previous_world == source and page.path_edit.text() == str(tmp_path / "original-new")
    assert page.source_combo.currentData() == PACKAGE_SOURCE and page.package_edit.text() == str(archive)
    assert not (tmp_path / "original-new").exists()
    wizard.deleteLater()
    window.deleteLater()
