"""2.1.2: Linux LU client copy and linking an existing LU folder.

Standard unittest (pytest collects it too). Linux only; the client copy rows
need the system `openssl`. Nothing here touches a real EVE client, a world or
the network. Set EVEJS_TEST_BUNDLED_LIBS to a folder holding the libcrypto.so.3
and libssl.so.3 of a frozen build to use those instead of the broken stand-ins.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
try:
    import PyQt6  # noqa: F401
except ImportError:
    # Only the core modules are used. Keep the Qt updater package out.
    import src
    _updater = types.ModuleType("src.updater")
    _updater.__path__ = [str(ROOT / "src" / "updater")]
    sys.modules.setdefault("src.updater", _updater)

from src.core import client_copy, linux_client  # noqa: E402
from src.core.host import IS_LINUX  # noqa: E402
from src.core.lu_setup_hold import link_feedback  # noqa: E402

HELPER = b"# stand-in for evejs-linux-client-preflight.py\n"
RECIPES = ("launchdarkly_patch_recipe.json", "launchdarkly_localhost_upgrade_recipe.json",
           "crash_upload_patch_recipe.json")


def _write(path: Path, data: bytes | str = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


def _script(path: Path, body: str) -> None:
    _write(path, "#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


@unittest.skipUnless(IS_LINUX and shutil.which("openssl"), "Linux with a system openssl")
class LinuxClientCopySetupTests(unittest.TestCase):
    """_linux_setup_copy is the step behind 'Copy verification' in the dialog."""

    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="lu-copy-212 with space-"))
        self.addCleanup(shutil.rmtree, self.temp, True)
        source = self.temp / "Linux Setup source"
        _write(source / ".evejs-linux-tools/evejs-linux-client-preflight.py", HELPER)
        _write(source / "config/version.json", json.dumps({"evejsVersion": "261130.2"}))
        _write(source / "server/index.js", "// server\n")
        for name in RECIPES:
            _write(source / "tools/ClientSETUP" / name, "{}")
        self.installation = types.SimpleNamespace(
            root=source, version="261130.2", proton=Path("/proton"), steam=Path("/steam"),
            node=Path("/node"), build=3724492, cdn_port=443, platform_mode="standard-linux")
        self.target = self.temp / "LU client folder" / "EveJS-LU-Client"
        self.target.parent.mkdir()
        self.stage = Path(tempfile.mkdtemp(prefix=".lu-client-", dir=self.target.parent))
        (self.stage / "tq").mkdir()
        self.tools = self.temp / "tools"
        self.tools.mkdir()
        # The preflight helper patches real client binaries. Here a stand-in
        # python3 accepts the call so only the launcher's own steps are tested.
        _script(self.tools / "python3", "exit 0")
        patches = [mock.patch.object(linux_client, "_PREFLIGHT_SHA256", hashlib.sha256(HELPER).hexdigest()),
                   mock.patch.dict(os.environ, {"PATH": f"{self.tools}{os.pathsep}{os.environ.get('PATH', '')}"})]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def _frozen_bundle(self):
        """Model the frozen Linux build: its own OpenSSL libraries first on LD_LIBRARY_PATH."""
        bundle = self.temp / "_internal"
        bundle.mkdir()
        real = os.environ.get("EVEJS_TEST_BUNDLED_LIBS")
        for name in ("libcrypto.so.3", "libssl.so.3"):
            if real:
                shutil.copyfile(Path(real) / name, bundle / name)
            else:
                _write(bundle / name, b"not a usable library")
        # The bundled libraries alone must break the system openssl, else the row proves nothing.
        broken = subprocess.run([shutil.which("openssl"), "version"], env={**os.environ, "LD_LIBRARY_PATH": str(bundle)},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        self.assertNotEqual(broken.returncode, 0, "the stand-in libraries did not break openssl")
        for item in (mock.patch.object(sys, "frozen", True, create=True),
                     mock.patch.object(sys, "_MEIPASS", str(bundle), create=True),
                     mock.patch.dict(os.environ, {"LD_LIBRARY_PATH": str(bundle), "LD_LIBRARY_PATH_ORIG": ""})):
            item.start()
            self.addCleanup(item.stop)

    def test_frozen_build_creates_the_client_certificate_with_system_openssl(self):
        self._frozen_bundle()
        client_copy._linux_setup_copy(self.stage, self.target, self.installation)
        certificate = self.stage / "_local/certs/xmpp-ca-cert.pem"
        self.assertTrue(certificate.is_file())
        ssl.create_default_context(cafile=str(certificate))
        conf = (self.stage / ".evejs-linux.conf").read_text(encoding="utf-8")
        self.assertIn("EVEJS_REPO='" + str(self.target) + "'\n", conf)

    def test_openssl_failure_names_the_step_and_its_message(self):
        _script(self.tools / "openssl", "echo 'openssl: version OPENSSL_3.2.0 not found' >&2\nexit 1")
        with self.assertRaises(ValueError) as caught:
            client_copy._linux_setup_copy(self.stage, self.target, self.installation)
        message = str(caught.exception)
        self.assertIn("OpenSSL could not create the local certificate", message)
        self.assertIn("OPENSSL_3.2.0 not found", message)

    def test_preflight_failure_names_the_step_and_its_message(self):
        _script(self.tools / "python3", "echo '[ERROR] Client network patch gate is missing an ordinary file' >&2\nexit 1")
        with self.assertRaises(ValueError) as caught:
            client_copy._linux_setup_copy(self.stage, self.target, self.installation)
        message = str(caught.exception)
        self.assertIn("could not prepare the network patches", message)
        self.assertIn("missing an ordinary file", message)

    def test_wrong_preflight_helper_is_still_refused(self):
        _write(self.installation.root / ".evejs-linux-tools/evejs-linux-client-preflight.py", HELPER + b"#x\n")
        with self.assertRaisesRegex(ValueError, "supported EveJS Linux Setup"):
            client_copy._linux_setup_copy(self.stage, self.target, self.installation)


def _conf(root: Path) -> str:
    def quoted(value):
        return "'" + str(value) + "'"
    values = {"EVEJS_REPO": root, "EVEJS_VERSION": "261130.2", "SUPPORTED_BUILD": "3724492",
              "TQ_PATH": root.parent / "client/tq", "CACHE_ROOT": root.parent / "client",
              "PROTON_BIN": root.parent / "proton", "PROTON_PREFIX": root.parent / "prefix",
              "STEAM_ROOT": root.parent / "steam", "NODE_BIN": root.parent / "node",
              "EVEJS_PLATFORM_MODE": "standard-linux", "EVEJS_CDN_PORT": "443"}
    return "".join(f"{key}={quoted(value)}\n" for key, value in values.items())


@unittest.skipUnless(IS_LINUX, "Linux link dialog wording")
class ExistingLuLinkFeedbackTests(unittest.TestCase):
    """What the 'Use existing LU setup' dialog says for a Linux folder it refuses."""

    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="lu-link-212 with space-"))
        self.addCleanup(shutil.rmtree, self.temp, True)
        self.root = self.temp / "EveJS LU world"
        _write(self.root / "package.json", json.dumps({"version": "261130.2"}))
        _write(self.root / "config/version.json", json.dumps({"evejsVersion": "261130.2"}))
        _write(self.root / "server/index.js", "// server\n")

    def _feedback(self):
        from src.core.lu_authors import validate_existing_lu
        with self.assertRaises(ValueError) as caught:
            validate_existing_lu(str(self.root), "")
        return link_feedback(caught.exception, "linuxCheck")

    def test_lu_folder_without_setup_record_says_so(self):
        # Linux Setup stock folder with LU added by another tool: .evejs-linux.conf
        # is present, the launcher/installer LU record is not.
        from src.core.living_universe import CURRENT_MARKERS
        for marker in (*CURRENT_MARKERS, "config/xeve.json", "tools/lu-update.js"):
            _write(self.root / marker, "// lu\n")
        _write(self.root / ".evejs-linux.conf", _conf(self.root))
        self.assertEqual(self._feedback().key, "luRecord")

    def test_missing_linux_conf_keeps_the_conf_message(self):
        self.assertEqual(self._feedback().key, "linuxCheck")

    def test_lu_folder_with_a_setup_record_that_needs_recovery_is_not_called_unrecorded(self):
        # A launcher-made world (record present) that fails later must not be told
        # it has no record and should be set up again.
        from src.core.living_universe import CURRENT_MARKERS
        for marker in (*CURRENT_MARKERS, "config/xeve.json", "tools/lu-update.js"):
            _write(self.root / marker, "// lu\n")
        _write(self.root / ".evejs-linux.conf", _conf(self.root))
        _write(self.root / "_local/lu-launcher-setup/linux-native.json", "{}")
        self.assertNotEqual(self._feedback().key, "luRecord")
        recovery = ValueError("This LU installation is not ready: Living Universe requires a completed "
                              "LU Native setup. The LU world needs recovery.")
        self.assertEqual(link_feedback(recovery, "linuxCheck").key, "linuxCheck")


def _qt_app():
    # Qt rows need PyQt6; without it they fail (never skip).
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


class BlankLuFolderDefaultTests(unittest.TestCase):
    """Install Living Universe suggests no folder: the player chooses server and client folders."""

    @classmethod
    def setUpClass(cls):
        cls.app = _qt_app()

    def test_server_folder_field_starts_empty(self):
        from src.widgets.lu_install_wizard import LUInstallWizard
        wizard = LUInstallWizard(None, paused=True)
        self.addCleanup(wizard.deleteLater)
        self.assertEqual(wizard.destination_page.path_edit.text(), "")

    def test_client_copy_folder_is_not_derived_from_the_server_folder(self):
        from src.widgets import client_copy_dialog
        from src.widgets.lu_install_wizard import LUInstallWizard
        wizard = LUInstallWizard(None, paused=True)
        self.addCleanup(wizard.deleteLater)
        page = wizard.destination_page
        page.path_edit.setText("/srv/games/EveJS-LU")
        with mock.patch.object(client_copy_dialog, "ClientCopyDialog") as dialog, \
                mock.patch("src.widgets.lu_install_wizard.HELD", False):
            dialog.return_value.exec.return_value = 0
            page._copy_client()
        self.assertEqual(dialog.call_count, 1)
        self.assertIsNone(dialog.call_args.args[1])

    def test_client_copy_dialog_starts_with_an_empty_folder(self):
        from src.widgets.client_copy_dialog import ClientCopyDialog
        dialog = ClientCopyDialog((), None, for_lu=True)
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(dialog.destination.text(), "")
        dialog._copy()  # an empty folder never starts a copy
        self.assertIsNone(dialog.worker)


def _wal_store(folder):
    """A small WAL-mode SQLite store like market.sqlite, with an open writer."""
    import sqlite3
    path = folder / "market.sqlite"
    writer = sqlite3.connect(path)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute("CREATE TABLE seed_stock(x)")
    writer.executemany("INSERT INTO seed_stock VALUES (?)", [(i,) for i in range(200)])
    writer.commit()
    return path, writer


_READER = (
    "import sqlite3, sys\n"
    "db = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True)\n"
    "db.execute('SELECT count(*) FROM seed_stock').fetchall()\n"
    "print('ready', flush=True)\n"
    "sys.stdin.read()\n"
)


class MarketStoreClosedCleanlyTests(unittest.TestCase):
    """Finding 4: a reader left open after the Market stops keeps -wal/-shm; the check names them."""

    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="lu-gate-212 with space-"))
        self.addCleanup(shutil.rmtree, self.temp, True)

    def test_reader_closing_last_is_refused_with_the_files_named(self):
        import sqlite3
        from src.core import lu_playthrough_gate as gate
        path, writer = _wal_store(self.temp)
        reader = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        reader.execute("SELECT count(*) FROM seed_stock").fetchall()
        writer.close()  # the Market stops first ...
        reader.close()  # ... the Monitor's reader closes last
        self.assertGreater((self.temp / "market.sqlite-wal").stat().st_size, 0)
        with self.assertRaises(ValueError) as caught:
            gate._closed(path)
        text = str(caught.exception)
        self.assertIn("market.sqlite-wal", text)
        self.assertIn("market.sqlite-shm", text)
        self.assertIn("Close LU Monitor", text)
        self.assertIn("Do not delete", text)

    def test_market_closing_last_passes_the_same_check(self):
        import sqlite3
        from src.core import lu_playthrough_gate as gate
        path, writer = _wal_store(self.temp)
        reader = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        reader.execute("SELECT count(*) FROM seed_stock").fetchall()
        reader.close()
        writer.close()
        gate._closed(path)  # no error

    def test_start_check_shows_the_named_refusal_to_the_player(self):
        # The real start path (check_native, as the server worker calls it) must
        # pass the named text through _guard instead of the general one.
        import sqlite3
        from src.core import lu_playthrough_gate as gate
        root = self.temp / "LU world"
        _write(root / "externalservices/market-server/config/market-server.local.toml",
               '[storage]\ndatabase_path = "data/generated/market.sqlite"\n')
        _write(root / "_local/gameStore/gamestore.sqlite", "stand-in\n")
        book_dir = root / "externalservices/market-server/data/generated"
        book_dir.mkdir(parents=True)
        path, writer = _wal_store(book_dir)
        reader = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        reader.execute("SELECT count(*) FROM seed_stock").fetchall()
        writer.close()
        reader.close()
        with self.assertRaises(ValueError) as caught:
            gate.check_native(root)
        text = str(caught.exception)
        self.assertNotEqual(text, gate._MISSING)
        self.assertIn("market.sqlite-wal", text)
        self.assertIn("Close LU Monitor", text)

    def test_unusual_companion_file_keeps_the_general_refusal(self):
        from src.core import lu_playthrough_gate as gate
        path, writer = _wal_store(self.temp)
        writer.close()
        other = self.temp / "elsewhere"
        other.write_bytes(b"")
        (self.temp / "market.sqlite-wal").symlink_to(other)
        with self.assertRaises(ValueError) as caught:
            gate._closed(path)
        self.assertEqual(str(caught.exception), gate._MISSING)


class MonitorStopsBeforeMarketTests(unittest.TestCase):
    """Finding 4: every stop that includes the Market ends the LU Monitor panel first."""

    @classmethod
    def setUpClass(cls):
        cls.app = _qt_app()

    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="lu-monitor-212 with space-"))
        self.addCleanup(shutil.rmtree, self.temp, True)

    def _panel_worker(self, store):
        """A real _MonitorWorker whose panel is a child process reading the store."""
        import contextlib
        import threading
        import lu_monitor_controller as controller
        from lu_monitor_runtime import _stop
        started = threading.Event()
        children = []

        @contextlib.contextmanager
        def fake_session(root, target_factory, cancelled):
            panel = subprocess.Popen([sys.executable, "-I", "-c", _READER, str(store)],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            children.append(panel)
            try:
                panel.stdout.readline()
                started.set()
                yield panel, "http://127.0.0.1:1/"
            finally:
                _stop(panel)

        patcher = mock.patch.object(controller, "panel_session", fake_session)
        patcher.start()
        self.addCleanup(patcher.stop)
        worker = controller._MonitorWorker(self.temp, None, None)
        worker.start()
        self.assertTrue(started.wait(10), "stand-in panel did not start")
        def cleanup():
            worker.requestInterruption()
            worker.wait(10000)
            for child in children:
                if child.poll() is None:
                    child.kill()
                    child.wait()
        self.addCleanup(cleanup)
        return worker, children

    def _monitor(self, worker):
        import lu_monitor_controller as controller
        monitor = types.SimpleNamespace(worker=worker, key=("profile",), url="http://127.0.0.1:1/",
                                        sync=lambda: None)
        stop = getattr(controller.MonitorController, "stop_panel", None)
        if stop is not None:
            monitor.stop_panel = types.MethodType(stop, monitor)
        return monitor

    def _stop_stack(self, monitor, stop_worker, market_stop):
        from src.app import MainWindow
        from src.lu_prototype import LivingUniverseLauncher
        host = LivingUniverseLauncher.__new__(LivingUniverseLauncher)
        host._lu_monitor = monitor
        with mock.patch.object(MainWindow, "_begin_lifecycle_worker",
                               lambda self, worker, handler: market_stop()):
            LivingUniverseLauncher._begin_lifecycle_worker(host, stop_worker, lambda result: None)

    def test_stack_stop_ends_the_monitor_before_the_market_so_the_store_closes_clean(self):
        from src.core import lu_playthrough_gate as gate
        from src.workers.server_worker import ServiceStopWorker
        path, writer = _wal_store(self.temp)
        worker, children = self._panel_worker(path)
        stop_worker = ServiceStopWorker(None, mock.Mock(name="market process"))
        alive_at_market_stop = []

        def market_stop():
            alive_at_market_stop.append(children[0].poll() is None)
            writer.close()

        self._stop_stack(self._monitor(worker), stop_worker, market_stop)
        self.assertEqual(alive_at_market_stop, [False], "LU Monitor still ran when the Market stopped")
        gate._closed(path)  # the next start's check passes

    def test_game_only_stop_keeps_the_monitor(self):
        from src.workers.server_worker import ServiceStopWorker
        path, writer = _wal_store(self.temp)
        self.addCleanup(writer.close)
        worker, children = self._panel_worker(path)
        self._stop_stack(self._monitor(worker), ServiceStopWorker(mock.Mock(name="game"), None), lambda: None)
        self.assertIsNone(children[0].poll(), "a Game-only stop must not close LU Monitor")


if __name__ == "__main__":
    unittest.main()
