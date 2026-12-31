"""Marshal shutdown to the owning Qt thread; the updater never kills a PID."""
from __future__ import annotations

import logging
from threading import Event
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot

from src import config
from src.core.application_operations import active_mutations, running_runtime_components
from src.core.lu_batch import Batch
from src.core.lu_installation import InstallCancelled
from src.widgets.lu_batch_dialog import LUBatchDialog

log = logging.getLogger(__name__)

# A large Docker world can need the probe (175s), the full Game flush
# (600s) and a Market stop (135s). Keep the outer wait longer than those.
_DOCKER_STOP_SECONDS = 175 + 600 + 135 + 90
_NATIVE_STOP_SECONDS = 330


class BatchController(QObject):
    prepare_requested = pyqtSignal(object)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.batch = Batch(window._cfg, self.prepare)
        self.prepare_requested.connect(self._stop)

    def open(self):
        window = self.window
        self.dialog = LUBatchDialog(self.batch.rows, check=self.batch.check, run=self.batch.run, parent=window)
        window._lu_world_update_dialog = self.dialog
        window._cancel_data_loads()
        self.dialog.finished.connect(self._closed)
        self.dialog.open()

    def prepare(self, ids, cancel, progress):
        progress("", "Checking running clients and stopping selected services safely…")
        done = Event()
        errors = []
        self.prepare_requested.emit((ids, cancel, errors, done))
        if not done.wait(max(_NATIVE_STOP_SECONDS, _DOCKER_STOP_SECONDS) + 30):
            cancel.set()
            raise ValueError("Shutdown is still pending. No update was started.")
        if cancel.is_set():
            raise InstallCancelled()
        if errors:
            raise ValueError(errors[0])

    @pyqtSlot(object)
    def _stop(self, request):
        ids, cancel, errors, done = request
        window = self.window
        def fail(reason):
            errors.append(reason)
            done.set()

        def busy():
            return (window._lu_world_update_dialog is not self.dialog or window._close_in_progress
                    or window._cfg["active_installation_profile"] != self.batch.settings["active_installation_profile"]
                    or window._cfg["installation_profiles"] != self.batch.settings["installation_profiles"]
                    or window._data_load_active() or active_mutations(window, exclude=("lu_world_update",)))

        try:
            if cancel.is_set():
                done.set()
                return
            if busy():
                return fail("Another launcher operation is in progress. Try again when it finishes.")
            running = running_runtime_components(window)
            if "EVE clients" in running:
                return fail("Close the game client before updating. Your session has been left running.")
            if not running:
                done.set()
                return
            if window._cfg["active_installation_profile"] not in ids:
                return fail("An unselected playthrough is running. Stop it first to free the shared ports.")
            stopped = []
            docker = window._docker_mode()
            if docker:
                from src.core.runtime.docker_controller import DockerLifecycleAction
                accepted = window._docker_managed() and window._begin_docker_lifecycle(
                    DockerLifecycleAction.STOP_ALL, on_complete=stopped.append, suppress_failure_dialog=True)
            else:
                for name, attr in (("Game", "_server_proc"), ("Market", "_market_proc")):
                    process = getattr(window, attr, None)
                    if name in running and (process is None or process.poll() is not None):
                        return fail(f"{name} is running outside this launcher. Stop it from its owner first.")
                accepted = window._run_stop_sequence(stop_game=True, stop_market=True,
                                                     allow_force_game_kill=False, on_complete=lambda: stopped.append(True))
            if not accepted:
                return fail("Could not request a safe stop. No world was changed.")
            deadline = time.monotonic() + (_DOCKER_STOP_SECONDS if docker else _NATIVE_STOP_SECONDS)
            def poll():
                if done.is_set():
                    return
                if cancel.is_set():
                    done.set()
                elif stopped == [False] or time.monotonic() >= deadline:
                    fail("The launcher could not verify a clean shutdown. Check Game and Market.")
                elif not window._lifecycle_active() and not stopped:
                    fail("The selected stack did not shut down cleanly. No update was started.")
                elif stopped == [True] and not busy() and not running_runtime_components(window):
                    done.set()
                else:
                    QTimer.singleShot(250, poll)
            QTimer.singleShot(250, poll)
        except Exception as error:
            log.exception("LU update shutdown check failed")
            fail(str(error))

    def _closed(self):
        window = self.window
        window._lu_world_update_dialog = None
        page = self.dialog.next_page
        self.dialog.deleteLater()
        self.deleteLater()
        if window._close_in_progress:
            return
        if self.batch.changed:
            window._on_settings_saved(config.load())
            window._settings_page.load_settings()
            window._installation_bar.refresh()
            window._lu_release_offer = None
        if page == "advanced":
            window._open_lu_world_update(advanced=True)
            return
        window._lu_page.refresh()
        window._refresh_lu_home()
        window._refresh_characters()
        if page == "home":
            window._switch_page(0)
