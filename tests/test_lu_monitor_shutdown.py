"""LU Monitor must release its SQLite reader before service changes, without blocking Qt."""
from contextlib import contextmanager, closing
import sqlite3
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.core import lu_playthrough_gate as gate
from src.core.runtime.docker_controller import DockerLifecycleAction as Action, DockerLifecycleResult
from src.core.service_status import DockerControlPolicy
from src.workers.docker_lifecycle_worker import DockerLifecycleWorker
from src.workers.server_worker import ServiceStopWorker
from test_lu_install_recovery import make_pair


def test_docker_monitor_uses_selected_world_market(tmp_path, monkeypatch):
    """LU's Market tools default to the Native file unless exec supplies the volume path."""
    import lu_monitor_runtime as panel

    root = tmp_path.resolve()
    compose = root / panel.COMPOSE_NAME
    compose.write_text("{}", encoding="utf-8")
    target = SimpleNamespace(project_directory=root, compose_file=compose, project_name="fixture")
    runner = Mock(executable="docker")
    runner.run_parsed.return_value = {"com.docker.compose.project": "fixture",
                                      "com.docker.compose.service": "server"}
    inspector = Mock()
    inspector.status.return_value = {"server": object()}
    inspector.container_runtime_id_and_identity.return_value = ("selected-container", "fixed")
    monkeypatch.setattr(panel, "DockerCommandRunner", lambda: runner)
    monkeypatch.setattr(panel, "local_docker_endpoint", lambda *_: "unix:///var/run/docker.sock")
    monkeypatch.setattr(panel, "pin_docker_runner", lambda value, _: value)
    monkeypatch.setattr(panel, "ComposeInspector", lambda _: inspector)
    monkeypatch.setattr(panel, "_published_image_port", lambda *_: "26001")
    monkeypatch.setenv("MARKET_DB_PATH", "/wrong/world/market.sqlite")
    command, relay = panel._docker_command(root, lambda: target)
    env = dict(command[i+1].split("=", 1) for i, part in enumerate(command) if part == "--env")
    assert env["MARKET_DB_PATH"] == "/var/lib/evejs/market/market.sqlite"
    assert env["MARKET_BRIDGE_HANDSHAKE"] == "/var/lib/evejs/luMonitor/bridge.json"
    assert command[-2] == env["MARKET_BRIDGE_HANDSHAKE"]
    assert "selected-container" in command and "selected-container" in relay
    assert "MARKET_DB_PATH" not in panel._environment()


def _docker(action, run):
    controller = SimpleNamespace(execute=run)
    return DockerLifecycleWorker(lambda: object(), lambda _target: controller, action, policy=DockerControlPolicy.MANAGED)


@pytest.mark.parametrize("docker", [False, True])
@pytest.mark.parametrize("all_services", [False, True])
def test_close_monitor_before_market(qapp, tmp_path, monkeypatch, docker, all_services):
    import lu_monitor_controller as monitor
    from src.lu_prototype import LivingUniverseLauncher, MainWindow

    root, game, book = make_pair(tmp_path)
    order = []
    opened = Event()
    closing_reader = Event()
    may_close = Event()

    @contextmanager
    def panel(*args):
        with closing(sqlite3.connect(book.as_uri()+"?mode=ro", uri=True)) as reader:
            reader.execute("SELECT * FROM manifest").fetchall()
            opened.set()
            yield SimpleNamespace(poll=lambda: None), "local"
            closing_reader.set()
            may_close.wait(4)
        order.append("reader closed")

    monkeypatch.setattr(monitor, "panel_session", panel)
    worker = monitor._MonitorWorker(root, None, None)
    controller = SimpleNamespace(worker=worker, key=("selected",), url="local", sync=lambda: None)
    controller.release_market = lambda: monitor.MonitorController.release_market(controller)
    monkeypatch.setattr(MainWindow, "_begin_lifecycle_worker", lambda obj, operation, handler: order.append("queued"))
    class Host(LivingUniverseLauncher):
        def __init__(self):
            # Avoid loading any application settings. We only need the dispatch method.
            from PyQt6.QtWidgets import QMainWindow
            QMainWindow.__init__(self)
            self._lu_monitor = controller
    host = Host()
    writer = sqlite3.connect(book)
    writer.execute("INSERT INTO seed_stock VALUES (27)")
    writer.commit()

    def stop():
        order.append("stop")
        writer.close()

    if docker:
        def compose(action):
            stop()
            return DockerLifecycleResult(action, True)
        operation = _docker(Action.STOP_ALL if all_services else Action.STOP_MARKET, compose)
    else:
        operation = ServiceStopWorker(object() if all_services else None, object())
        monkeypatch.setattr(operation, "_stop_process", lambda *a, **k: (True, None))
        def stop_market():
            stop()
            return True, None
        monkeypatch.setattr(operation, "_stop_market", stop_market)
    try:
        worker.start()
        assert opened.wait(3)
        host._begin_lifecycle_worker(operation, None)
        assert closing_reader.wait(2)
        assert order == ["queued"] and controller.key == () and controller.url is None
        assert operation.monitor_closed is worker.released and not worker.released.is_set()
        may_close.set()
        done = []
        operation.completed.connect(done.append)
        operation.run()
        assert done[0].succeeded and order == ["queued", "reader closed", "stop"]
        assert gate.check_native(str(root)).other_seed
    finally:
        may_close.set()
        writer.close()
        assert worker.wait(5000)
        host.deleteLater()


@pytest.mark.parametrize("docker", [False, True])
def test_no_stopping_before_monitor_drains(docker, monkeypatch):
    attempted = Mock()
    if docker:
        assert not _docker(Action.STOP_GAME, attempted).changes_market
        assert _docker(Action.RECREATE_STACK, attempted).changes_market
        operation = _docker(Action.STOP_MARKET, attempted)
    else:
        assert not ServiceStopWorker(object(), None).changes_market
        operation = ServiceStopWorker(object(), object())
        monkeypatch.setattr(operation, "_stop_process", attempted)
    done = []
    operation.completed.connect(done.append)
    operation.monitor_closed = SimpleNamespace(wait=lambda limit: False)
    operation.run()
    assert len(done) == 1 and not done[0].succeeded and "Monitor" in str(done[0])
    attempted.assert_not_called()


def test_server_and_copy_require_explicit_destinations(qapp, tmp_path):
    from src.widgets.lu_install_wizard import LUInstallWizard, _PrerequisiteThread
    from src.widgets.client_copy_dialog import ClientCopyDialog
    from src.core.client_copy import CopySource
    wizard = LUInstallWizard()
    page = wizard.destination_page
    assert page.path_edit.text() == ""
    check = _PrerequisiteThread(wizard.inputs, wizard.backend, wizard)
    results = []
    check.result_ready.connect(results.append)
    check.run()
    assert len(results) == 1 and not results[0].ok and "server" in str(results[0])
    page.path_edit.setText(str(tmp_path/"my server"))
    if hasattr(page, "copy_edit"):
        assert not page.copy_edit.text()
    dialog = ClientCopyDialog([CopySource("Classic", tmp_path/"tq")], None, for_lu=True, parent=wizard)
    assert dialog.destination.text() == ""
    dialog._copy()
    assert dialog.worker is None and "folder" in dialog.status.text()
    dialog.reject()
    wizard.deleteLater()
