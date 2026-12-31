"""Support cases for fresh Docker clients, setup and update failures."""
from collections import Counter, deque
import json
import logging
import time
from types import SimpleNamespace as NS

import pytest
from PyQt6.QtCore import QObject
from src.utils import diagnostics as diag
from src.core import lu_docker as docker, lu_reuse, lu_setup_pair, discovery, lu_world_update
from src.core.lu_inputs import InstallationInputs
from src.widgets.lu_world_update_dialog import _UpdateWorker
from src.widgets import lu_install_wizard as wizard
from src.pages import settings_page as settings


@pytest.fixture(autouse=True)
def events(monkeypatch):
    monkeypatch.setattr(diag, "_events", deque(maxlen=150))
    monkeypatch.setattr(diag, "_problems", Counter())
    return diag._events


@pytest.mark.parametrize("cause,code", [(PermissionError, "sandbox_access"), (ValueError, "sandbox_validation")])
def test_sandbox_diagnostic_survives_translation_without_logging_private_paths(cause, code, events, caplog):
    from src.core.lu_sandbox import SandboxPreparationError
    error = SandboxPreparationError("Private localized message")
    error.__cause__ = cause("Private path")
    diag.record("native", "download", 0, error)
    assert events[-1]["reason"] == code
    assert "Sandbox" in caplog.text and "Private" not in caplog.text


@pytest.mark.parametrize("backend", ["Docker", "Native"])
def test_worker_and_settings_export(qapp, tmp_path, monkeypatch, caplog, backend, events):
    parent = QObject()
    parent.BACKEND, parent.action = backend, "apply"
    message = ("Update LU 261219.2 -> LU 261221.2 (bundle 31), EveJS test\n"
               "C:\\Users\\PrivateUser\\world secret=PrivateToken /home/tester\n"
               "The backup failed: Store maintenance fence lost: lease expired")
    def refuse(_):
        raise lu_world_update.WorldUpdateError(2, message)
    worker = _UpdateWorker(refuse, parent)
    worker.run()
    assert message in worker.error
    assert "LU update failed." in caplog.text and "lease expired" in caplog.text
    assert "reason=backup_lease_expired" in caplog.text
    assert "Private" not in caplog.text
    assert len(events) == 1
    out = tmp_path / "report.json"
    monkeypatch.setattr(settings.QFileDialog, "getSaveFileName", lambda *_: (str(out), ""))
    notices = []
    monkeypatch.setattr(settings.QMessageBox, "information", lambda *args: notices.append(args))
    page = settings.SettingsPage()
    try:
        box = page.runtime_backend_combo
        box.setCurrentIndex(box.findData("docker_compose" if backend == "Docker" else "native"))
        page.export_diagnostics_btn.click()
        assert notices
    finally:
        page.deleteLater()
    raw = out.read_text("utf-8")
    assert not any(word in raw for word in ("Private", "Users", "/home", "secret", "tester"))
    obj = json.loads(raw)
    assert obj["selected_backend"] == backend
    event, = obj["events"]
    assert (event["backend"], event["action"], event["exit_code"]) == (backend, "apply", 2)
    assert (event["lu_from"], event["lu_to"], event["bundle"]) == ("261219.2", "261221.2", 31)
    with pytest.raises(FileExistsError):
        diag.export_session(out, backend)


@pytest.mark.parametrize("backend", ["docker", "linux_native", "native"])
def test_failed_setup_does_not_export_untrusted_text(qapp, tmp_path, monkeypatch, backend, events):
    w = wizard.LUInstallWizard(paused=True)
    try:
        w.backend = backend
        def fail(*args, **kwargs):
            raise ValueError("certificate failed at private-path")
        monkeypatch.setattr(wizard, "setup_docker_world", fail)
        monkeypatch.setattr(wizard, "require_install_inputs", fail)
        from src.core import lu_linux_native
        monkeypatch.setattr(lu_linux_native, "setup", fail)
        action = "start" if backend == "native" else backend
        worker = wizard._SetupActionThread(action, tmp_path, None, w)
        worker.run()
        assert events[0]["reason"] == "certificate"
        assert "private-path" not in str(events[0])
    finally:
        w.deleteLater()


def test_counts_keep_severity_and_never_serialize_module_names_or_messages(tmp_path):
    for level in (logging.INFO, logging.WARNING, logging.ERROR, logging.CRITICAL):
        diag.count_problem(logging.LogRecord("private", level, "/private/unknown_person.py", 1, "private", (), None))
    out = tmp_path / "report.json"
    diag.export_session(out, "native")
    raw = out.read_text("utf-8")
    assert "private" not in raw and "unknown_person" not in raw
    assert json.loads(raw)["logged_problems"] == {"Other": {"warnings": 1, "errors": 2}}


def test_no_polling_spam_and_bounded_export(events, caplog):
    with caplog.at_level(logging.INFO):
        for action in ("status", "check", "close"):
            diag.record("native", action, time.monotonic())
    assert not events and not caplog.records
    for _ in range(155):
        diag.record("private", "private", time.monotonic(), "private")
    assert len(events) == 150 and "private" not in str(events)


@pytest.mark.parametrize("mode", ["copied", "fresh", "reused", "proton", "changed", "offline", "legacy"])
def test_docker_finish_checks_real_selection(tmp_path, monkeypatch, mode):
    tq = tmp_path / "LU Client/tq"
    tq.mkdir(parents=True)
    (tq / "start.ini").touch()
    (tq / "bin64").mkdir()
    (tq / "bin64/exefile.exe").touch()
    if mode in {"copied", "legacy"}:
        (tq.parent / docker.COPY_MARKER).touch()
    root = tmp_path / "world"
    client = docker.DockerClient(tq, root if mode == "proton" else None)
    inp = InstallationInputs(client_path=str(tq), reuse=object() if mode == "reused" else None)
    endpoint = NS(port=12345)
    report = NS(config=NS(endpoints=NS(game=endpoint, market=endpoint, proxy=endpoint)))
    monkeypatch.setattr(docker, "probe_endpoint", lambda *a, **k: mode != "offline")
    monkeypatch.setattr(docker, "probe_http_health", lambda *a, **k: True)
    monkeypatch.setattr(lu_setup_pair, "require_pair", lambda *a: mode != "legacy")
    calls = []
    monkeypatch.setattr(lu_reuse, "enroll", lambda r, i, p, **kw: calls.append((r, i, kw)))
    monkeypatch.setattr(docker, "trust_copied_client", lambda t, c: calls.append((t,c)))
    def finish():
        return docker._responsive_settings(report, root / docker.COMPOSE_NAME, "test", client, inputs=inp)
    if mode == "changed":
        monkeypatch.setattr(discovery, "resolve_client_tq_path", lambda _: tmp_path)
        with pytest.raises(ValueError, match="changed"):
            finish()
        assert not calls
        return
    result = finish()
    if mode == "offline":
        assert result is None and not calls
        return
    assert result["client_path"] == str(tq)
    if mode == "proton":
        assert not calls
    elif mode == "legacy":
        assert calls == [(tq, root / "_local/certs/xmpp-ca-cert.pem")]
    else:
        assert calls == [(root, inp, {} if mode == "reused" else {"new_client": tq})]


def test_both_certificate_bundles_rollback_and_retry(tmp_path):
    paths = [tmp_path / name for name in lu_reuse.CA_BUNDLES]
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"existing\n")
    def verify():
        assert all(b"new" in path.read_bytes() for path in paths)
        raise RuntimeError("failed")
    with pytest.raises(RuntimeError, match="failed"):
        lu_reuse.extend_bundles(tmp_path, b"new", verify)
    assert all(p.read_bytes() == b"existing\n" for p in paths)
    for _ in range(2):
        lu_reuse.extend_bundles(tmp_path, b"new", lambda: None)
    assert all(p.read_bytes().count(b"new") == 1 and p.read_bytes().startswith(b"existing\n") for p in paths)


@pytest.mark.parametrize("checking", [False, True])
def test_certificate_prompt_is_only_available_during_enrollment(tmp_path, monkeypatch, checking):
    from src.core import stock_client_3724492 as stock
    script = tmp_path / "tools/ClientSETUP/scripts/Install-EvEJSCerts.ps1"
    script.parent.mkdir(parents=True)
    script.touch()
    monkeypatch.setattr(stock.subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)
    monkeypatch.setattr(stock, "get_hidden_process_flags", lambda: {"creationflags": 123})
    monkeypatch.setattr(stock.subprocess, "run", lambda command, **kw: (command, kw))
    monkeypatch.setenv("PSModulePath", "incompatible-modules")
    args = ["-ClientPath", str(tmp_path / "tq")]
    if checking:
        args.insert(0, "-CheckOnly")
    command, options = stock._run_stock_check(tmp_path, script.name, *args)
    assert ("-NonInteractive" in command) == checking
    assert options["creationflags"] == (123 if checking else 16)
    assert options["timeout"] == (20 if checking else 180)
    assert "incompatible-modules" not in options["env"].values()


def test_certificate_failure_points_to_selected_tq(tmp_path, monkeypatch):
    from src.core import evejs_compatibility, stock_client_3724492 as stock
    tq = tmp_path / "External LU Client/tq"
    monkeypatch.setattr(evejs_compatibility, "inspect_evejs_runtime",
                        lambda _: NS(certificate_check_only_supported=True))
    calls = []
    def run(*args):
        calls.append(args)
        return NS(returncode=1, stdout="", stderr="CA trust gate: not trusted. Run -RotateCa.")
    monkeypatch.setattr(stock, "_run_stock_check", run)
    with pytest.raises(RuntimeError, match="StartClientSetup") as failure:
        stock.check_stock_certificate(tmp_path, tq)
    assert str(tq) in str(failure.value) and "-RotateCa" not in str(failure.value)
    assert calls == [(tmp_path, "Install-EvEJSCerts.ps1", "-CheckOnly", "-ClientPath", str(tq))]


def test_untrusted_certificate_dependency_refused_before_npm(tmp_path, monkeypatch):
    from src.core import lu_windows_client as win
    node = tmp_path / "node.exe"
    cli = tmp_path / "node_modules/npm/bin/npm-cli.js"
    cli.parent.mkdir(parents=True)
    cli.touch()
    root = tmp_path / "server"
    root.mkdir()
    monkeypatch.setattr(win.shutil, "which", lambda *_: str(node))
    monkeypatch.setattr(win, "_certificate_command", lambda *a: pytest.fail("unexpected npm call"))
    package = dict(version="1.4.0", resolved="https://invalid.invalid/node-forge.tgz", integrity="sha512-fake")
    (root / "package-lock.json").write_text(json.dumps({"packages": {"node_modules/node-forge": package}}))
    with pytest.raises(ValueError, match="node-forge"):
        win.prepare_certificate_tools(root, lambda _: None)
    assert not (root / "node_modules").exists()


def test_windows_copy_verifies_probe_then_selected_tq(tmp_path, monkeypatch):
    import sys
    if sys.platform != "win32":
        pytest.skip("Windows trust integration")
    from contextlib import nullcontext
    from src.core import (lu_inputs, lu_numbered_receipt, overview_patch, mod_lifecycle_lock,
                          platform_win, stock_client_3724492 as stock)
    tq = tmp_path / "selected/tq"
    probe = tmp_path / "probe/tq"
    cert = tmp_path / "_local/certs/xmpp-ca-cert.pem"
    cert.parent.mkdir(parents=True)
    cert.write_bytes(b"-----BEGIN CERTIFICATE-----\nfixture\n-----END CERTIFICATE-----")
    for name in lu_reuse.CA_BUNDLES:
        (tq / name).parent.mkdir(parents=True, exist_ok=True)
        (tq / name).write_bytes(b"old\n")
    checks = []
    monkeypatch.setattr(discovery, "resolve_client_tq_path", lambda _: tq)
    monkeypatch.setattr(lu_numbered_receipt, "verify_managed", lambda *a, **k: checks.append("receipt"))
    monkeypatch.setattr(lu_setup_pair, "require_pair", lambda *a: True)
    monkeypatch.setattr(platform_win, "serialize_evejs_client_trust_and_spawn", nullcontext)
    monkeypatch.setattr(mod_lifecycle_lock, "acquire_mod_lifecycle_lock", lambda _: nullcontext())
    monkeypatch.setattr(overview_patch, "is_eve_client_running", lambda: False)
    monkeypatch.setattr(lu_inputs, "require_separate_client", lambda t, i: checks.append((t, i.reuse)))
    monkeypatch.setattr(lu_reuse, "validate_reuse", lambda *a: None)
    monkeypatch.setattr(stock, "validate_stock_client_files", lambda p: checks.append(p))
    monkeypatch.setattr(lu_reuse, "create_client_copy", lambda *a, **k: probe)
    monkeypatch.setattr(stock, "_run_stock_check", lambda *a: checks.append(a) or NS(returncode=0))
    monkeypatch.setattr(stock, "check_stock_certificate", lambda r, p: checks.append(("verified", p)))
    lu_reuse.enroll(tmp_path, InstallationInputs(client_path=str(tq)), lambda _: None, new_client=tq)
    assert checks == ["receipt", (tq, None), tq, (tmp_path, "Install-EvEJSCerts.ps1", "-ClientPath", str(probe)),
                      ("verified", probe), ("verified", tq)]
    assert all((tq / name).read_bytes().startswith(b"old\n\n-----BEGIN") for name in lu_reuse.CA_BUNDLES)
