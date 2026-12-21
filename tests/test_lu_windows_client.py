"""Fresh Windows Docker preparation and separation from Native/reuse."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import sys
import threading

import pytest

from src.core import client_copy as copy, lu_docker, lu_windows_client as win
from src.core.lu_inputs import InstallationInputs, SetupCheck
from src.core.lu_installation import InstallCancelled
from src.core.stock_client_3724492 import _PREPARED_FILES
from src.widgets import lu_install_wizard as wizard


def test_wizard_fresh_destination_is_scoped_to_new_docker(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(wizard, "IS_LINUX", False)
    # This test emulates Windows even on Linux. Avoid an asynchronous auto-check
    # that could finish after the platform override is restored.
    w = wizard.LUInstallWizard(paused=True)
    try:
        p = w.destination_page
        assert p.extracted_panel.isHidden()
        p.backend_combo.setCurrentIndex(p.backend_combo.findData("docker"))
        assert not p.extracted_panel.isHidden()
        p.client_edit.setText(str(tmp_path / "source"))
        assert p.current_inputs().extracted is None
        w.prerequisites_ok = True
        p.copy_edit.setText(str(tmp_path / "LU Client"))
        assert not w.prerequisites_ok
        assert p.current_inputs().extracted == win.ExtractedClient(str(tmp_path / "LU Client"))
        p.backend_combo.setCurrentIndex(p.backend_combo.findData("native"))
        assert p.extracted_panel.isHidden() and p.current_inputs().extracted is None
        p.backend_combo.setCurrentIndex(p.backend_combo.findData("docker"))
        p.use_existing.setChecked(True)
        p.client_edit.setText(str(tmp_path / "prepared"))
        assert p.extracted_panel.isHidden() and p.current_inputs().extracted is None
        assert p.current_inputs().reuse is not None
        p.use_separate.setChecked(True)
        assert not p.copy_edit.text()
    finally:
        w.deleteLater()


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    from types import SimpleNamespace
    source = tmp_path / "EVE renamed"
    tq = source / "tq"
    (tq / "bin64").mkdir(parents=True)
    (source / "ResFiles").mkdir()
    (source / "index_tranquility.txt").write_bytes(b"index")
    (tq / "manifest.dat").write_bytes(b"manifest")
    items = ["bin64/" + name for name in _PREPARED_FILES] + ["code.ccp", "data"]
    for name in items:
        (tq / name).write_bytes(b"original")
    dest = tmp_path / "LU client"
    dest.mkdir()
    monkeypatch.setattr(win, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(win, "check_install_inputs", lambda *a, **k: SetupCheck(True, ""))
    monkeypatch.setattr(win, "resolve_client_tq_path", lambda name: tq)
    monkeypatch.setattr(win, "require_pair", lambda *a: True)
    monkeypatch.setattr(win, "generated_inputs", lambda *a: None)
    monkeypatch.setattr(copy, "IS_LINUX", False)
    monkeypatch.setattr(copy, "INDEX_3724492", sha256(b"index").hexdigest())
    monkeypatch.setattr(copy, "MANIFEST_3724492", sha256(b"manifest").hexdigest())
    monkeypatch.setattr(copy, "_manifest_files", lambda data: [(n,sha256(b"original").hexdigest()) for n in items])
    monkeypatch.setattr(copy, "_validate_client_resource_cache_contents", lambda path: None)
    from src.core import lu_client_guard
    monkeypatch.setattr(lu_client_guard, "check_client", lambda *a: None)
    inputs = InstallationInputs(client_path=str(source), extracted=win.ExtractedClient(str(dest)))
    return inputs, tq, dest, tmp_path / "server"


def test_reject_unsafe_destinations_and_wrong_mode(fresh):
    inputs, tq, dest, server = fresh
    assert win.plan(inputs, "docker", server) == (tq, dest)
    for path in (tq.parent / "copy", tq.parent / "ResFiles/copy", server):
        with pytest.raises(ValueError):
            win.plan(replace(inputs, extracted=win.ExtractedClient(str(path))), "docker", server)
    with pytest.raises(ValueError):
        win.plan(inputs, "native", server)
    with pytest.raises(ValueError):
        win.plan(replace(inputs, reuse=object()), "docker", server)
    (dest / "keep").write_bytes(b"keep")
    with pytest.raises(ValueError):
        win.plan(inputs, "docker", server)
    assert (dest / "keep").read_bytes() == b"keep"


@pytest.mark.parametrize("name", ["bin64/" + n for n in _PREPARED_FILES] + ["code.ccp", "data"])
def test_changed_file_even_with_backup(fresh, name):
    inputs, tq, dest, server = fresh
    (tq / name).write_bytes(b"changed")
    (tq / (name + ".original")).write_bytes(b"original")
    with pytest.raises(ValueError, match="fresh|missing or changed"):
        win.prepare(inputs, "docker", server, server, lambda _: None, threading.Event(), pytest.fail)
    assert not list(dest.iterdir())
    assert (tq / name).read_bytes() == b"changed"


def test_worker_cancelled_before_copy(fresh):
    inputs, tq, dest, server = fresh
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(InstallCancelled):
        win.prepare(inputs, "docker", server, server, lambda _: None, cancel, pytest.fail)
    assert not list(dest.iterdir())


def test_worker_rechecks_published_copy(fresh, monkeypatch):
    inputs, tq, dest, server = fresh
    checks = []
    def create(source, target, **kw):
        assert source.tq == tq and target == dest and kw["windows_release"] == server
        return dest / "tq"
    monkeypatch.setattr(copy, "create_client_copy", create)
    monkeypatch.setattr(lu_docker, "docker_client", checks.append)
    result = win.prepare(inputs, "docker", server, server, lambda _: None, threading.Event(), pytest.fail)
    assert checks == [result] and result.extracted is result.reuse is None
    assert result.client_path == str(dest / "tq")
