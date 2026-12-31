"""Exercise the actual Qt worker and selection flow with no live installation."""
from threading import Event, get_ident
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from src.widgets.lu_batch_dialog import LUBatchDialog


def row(identity, *, active=False, backend="Native", blocked=""):
    return SimpleNamespace(id=identity, name="World " + identity, version="LU 1.0.2 · 261223.1",
                           backend=backend, active=active, blocked=blocked)


OFFER = SimpleNamespace(version="261229.3")


def wait_for(predicate):
    until = monotonic() + 6
    while not predicate():
        assert monotonic() < until, "LU batch dialog did not settle"
        QTest.qWait(5)


@pytest.fixture
def open_dialog(qapp, monkeypatch):
    from src.widgets import lu_setup_style

    # Ignore actual desktop faction preferences during isolated tests.
    monkeypatch.setattr(lu_setup_style, "faction", lambda _: "Caldari")
    windows = []

    def show(rows, run, check=None):
        dialog = LUBatchDialog(rows, check=check or (lambda progress, cancel: (OFFER, rows)), run=run)
        windows.append(dialog)
        dialog.open()
        return dialog

    yield show
    for dialog in windows:
        if dialog.worker:
            dialog.reject()
            wait_for(lambda: dialog.worker is None)
        dialog.close()
        dialog.deleteLater()


@pytest.mark.parametrize("backend", ["Native", "Docker"])
def test_one_world_checks_automatically_and_updates_on_one_click(open_dialog, backend):
    ui_thread = get_ident()
    calls = []

    def check(progress, cancel):
        calls.append(("check", get_ident()))
        return OFFER, rows

    def run(ids, offer, progress, cancel):
        calls.append(("run", get_ident(), ids, offer))
        progress("a", "Verifying")
        return {"a": "Updated successfully"}

    rows = (row("a", backend=backend),)
    window = open_dialog(rows, run, check)
    wait_for(lambda: window.worker is None)
    assert window.checks == {} and window.update_button.isEnabled()
    assert window.release.text().startswith("Available release")
    assert window.notice.isVisible() and "separate folder" in window.notice.text()
    assert "LU 1.0.3" in window.release.text() and "261229.3" in window.release.text()
    assert len(calls) == 1 and calls[0][0] == "check"
    window.update_button.click()
    wait_for(lambda: window.worker is None)
    assert len(calls) == 2 and calls[1][2:] == (("a",), OFFER)
    assert all(call[1] != ui_thread for call in calls)
    assert window.notes["a"].text() == "Updated successfully"
    assert "LU 1.0.3" in window.versions["a"].text()
    assert window.update_button.text() == "Go to Home"
    assert not window.progress_bar.isVisible()
    window.update_button.click()
    assert window.next_page == "home" and not window.isVisible()


def test_only_selected_eligible_worlds_run_and_each_result_is_visible(open_dialog):
    rows = (row("a"), row("b", active=True, backend="Docker"), row("c", blocked="Already current"), row("d"))
    run = Mock(return_value={"b": "Updated", "d": "Failed to verify backup"})
    window = open_dialog(rows, run)
    wait_for(lambda: window.worker is None)
    assert [key for key, check in window.checks.items() if check.isChecked()] == ["b"]
    assert not window.checks["c"].isEnabled()
    window.checks["b"].click()
    assert not window.update_button.isEnabled()
    window.checks["b"].click()
    window.checks["d"].click()
    window.update_button.click()
    wait_for(lambda: window.worker is None)
    assert run.call_args.args[0] == ("b", "d")
    assert "1 / 2" in window.status.text() and "Failed" in window.notes["d"].text()
    assert window.notes["c"].text() == "Already current"
    assert window.advanced_button.isEnabled()


def test_auto_check_can_mark_current_and_block_every_target(open_dialog):
    run = Mock()
    rows = (row("a", active=True),)
    current = (row("a", active=True, blocked="Up to date"),)
    window = open_dialog(rows, run, lambda *_: (OFFER, current))
    wait_for(lambda: window.worker is None)
    assert window.status.text() == window.notes["a"].text() == "Up to date"
    assert window.update_button.text() == "Check again"
    window.advanced_button.click()
    assert window.next_page == "advanced" and not window.isVisible()
    run.assert_not_called()


@pytest.mark.parametrize("how", ["cancel", "esc", "close"])
def test_safe_cancellation_never_closes_a_running_update(open_dialog, how):
    proceed = Event()

    def run(ids, offer, progress, cancel):
        progress("", "Downloading", 41)
        assert proceed.wait(5)
        assert cancel.is_set()
        return {"a": "Cancelled safely"}

    window = open_dialog((row("a"),), run)
    wait_for(lambda: window.worker is None)
    try:
        window.update_button.click()
        wait_for(lambda: window.progress_bar.value() == 41)
        assert "41%" in window.status.text() and "Elapsed" in window.elapsed.text()
        assert not window.advanced_button.isEnabled()
        if how == "cancel":
            window.close_button.click()
        elif how == "esc":
            QTest.keyClick(window, Qt.Key.Key_Escape)
        else:
            window.close()
        assert window.worker.cancel.is_set() and window.isVisible()
        assert not window.close_button.isEnabled() and "Cancelling" in window.status.text()
    finally:
        proceed.set()
    wait_for(lambda: window.worker is None)
    assert window.notes["a"].text() == "Cancelled safely"


def test_failed_check_offers_retry_and_keeps_local_route(open_dialog):
    rows = (row("a"),)
    check = Mock(side_effect=[OSError("Offline"), (OFFER, rows)])
    window = open_dialog(rows, Mock(), check)
    wait_for(lambda: window.worker is None)
    assert window.status.text() == "Offline" and window.advanced_button.isEnabled()
    window.update_button.click()
    wait_for(lambda: window.worker is None)
    assert window.update_button.text() == "Update" and check.call_count == 2
