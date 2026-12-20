"""Authors-only Qt ownership and selected-playthrough checks."""
from pathlib import Path
from threading import Event
import subprocess

from PyQt6.QtCore import QObject, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QPushButton

from lu_monitor_runtime import MonitorError, panel_session
from orbit_i18n import tr
from src.widgets.localized_dialogs import LocalizedMessageBox


class _MonitorWorker(QThread):
    ready = pyqtSignal(str)

    def __init__(self, root, target_factory, parent):
        super().__init__(parent)
        self.root = root
        self.target_factory = target_factory
        self.error = ""
        self.released = Event()

    def run(self):
        try:
            with panel_session(self.root, self.target_factory, self.isInterruptionRequested) as (panel, url):
                if not self.isInterruptionRequested():
                    self.ready.emit(url)
                while not self.isInterruptionRequested() and panel.poll() is None:
                    self.msleep(100)
                if not self.isInterruptionRequested():
                    self.error = "The installed LU Monitor closed."
        except MonitorError as error:
            self.error = str(error)
        except FileNotFoundError:
            self.error = "The selected installation does not have a usable LU Monitor or runtime."
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            self.error = "LU Monitor could not start for the selected installation."
        finally:
            # Notify service workers after panel_session has closed the reader.
            self.released.set()


class MonitorController(QObject):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.worker = None
        self.key = None
        self.url = None
        self.close_pending = False
        self.pressed_selection = None
        self.header = QPushButton()
        self.header.setProperty("class", "signalPrimary")
        self.header.pressed.connect(self.remember_press)
        self.header.clicked.connect(self.open_pressed)
        host._lu_page.page_header.add_action(self.header)
        self.timer = QTimer(self, interval=200)
        self.timer.timeout.connect(self.sync)
        self.timer.start()
        self.sync()

    def selection(self):
        cfg = self.host._cfg
        root = cfg.get("evejs_root")
        profile = cfg.get("active_installation_profile")
        if (self.host._lu_preview or getattr(self.host, "lab_mode", False)
                or not root or not profile or not self.host._lu_runtime_selected()):
            return None
        if self.host._docker_mode() and not self.host._docker_managed():
            return None
        return (profile, *self.host._docker_target_identity())

    def release_market(self):
        """Close the panel on its own thread. Never wait on the Qt event loop."""
        if self.worker is None:
            return None
        self.key = ()
        self.url = None
        self.worker.requestInterruption()
        self.sync()
        return self.worker.released

    def _changing_market(self):
        operation = getattr(self.host, "_lifecycle_worker", None)
        return bool(getattr(operation, "changes_market", False))

    def sync(self):
        selection = self.selection()
        if self.worker is not None and self.key and selection != self.key:
            # A ready signal may already be queued. No selection can match ()
            # even if we return to this profile before Qt delivers that signal.
            self.key = ()
            self.url = None
            self.worker.requestInterruption()
        ready = bool(selection and not self._changing_market() and not self.close_pending and not self.host._close_in_progress
                     and (self.worker is None or self.url is not None))
        title = tr("Open LU Monitor")
        tip = tr("Open the selected world’s Sandbox and Market in your browser.")
        if selection is None and self.host._docker_mode():
            tip = tr("LU Monitor needs a selected Managed Docker installation.")
        self.header.setText(title)
        self.header.setToolTip(tip)
        self.header.setEnabled(ready)
        deck = getattr(self.host, "deck", None)
        button = getattr(deck, "monitor", None)
        if button is not None:
            button.setText("LU Monitor   ↗")
            button.setAccessibleName(title)
            button.setToolTip(tip)
            button.setVisible(deck.station_view and not deck.lab)
            button.setEnabled(ready)

    def remember_press(self):
        self.pressed_selection = self.selection()

    def open_pressed(self):
        pressed, self.pressed_selection = self.pressed_selection, None
        if pressed and self.selection() == pressed:
            self.open()

    def open(self):
        selection = self.selection()
        if selection is None or self.close_pending or self.host._close_in_progress or self._changing_market():
            return
        if self.worker is not None:
            if self.key == selection and self.url:
                self._open_browser()
            return
        root = Path(self.host._cfg["evejs_root"])
        target = self.host._docker_project_target_factory() if self.host._docker_mode() else None
        self.key = selection
        self.worker = _MonitorWorker(root, target, self)
        self.worker.ready.connect(self._started)
        self.worker.finished.connect(self._finished)
        self.sync()
        self.worker.start()

    def _started(self, url):
        if not self.close_pending and not self.host._close_in_progress and self.selection() == self.key:
            self.url = url
            self._open_browser()
        self.sync()

    def _open_browser(self):
        if not QDesktopServices.openUrl(QUrl(self.url)):
            LocalizedMessageBox.warning(self.host, "LU Monitor", self.url)

    def _finished(self):
        worker, self.worker = self.worker, None
        self.url = None
        worker.deleteLater()
        if self.close_pending:
            self.close_pending = False
            QTimer.singleShot(0, self.host.close)
        elif worker.error and not worker.isInterruptionRequested() and self.selection() == self.key:
            LocalizedMessageBox.warning(self.host, "LU Monitor", tr(worker.error))
        self.key = None
        self.sync()

    def begin_close(self):
        if self.worker is None:
            return False
        self.close_pending = True
        self.url = None
        self.worker.requestInterruption()
        self.sync()
        return True
