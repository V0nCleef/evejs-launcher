"""Route the private launcher's error surfaces without changing either reference checkout."""
from functools import wraps
from concurrent.futures import CancelledError
import logging
from pathlib import Path
import sys
import threading
import traceback
import weakref

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox
from PyQt6 import sip
from src.utils.logger import _DiagnosticFormatter
from src.widgets.localized_dialogs import LocalizedMessageBox
from orbit_i18n import tr


def _inventory_notice(result):
    from src.core.discovery import MISSING_INSTALLATION
    from src.i18n import translate_ui_phrase
    # skip_missing already shows this on the unavailable installation's page
    # and warns on a manual check. Do not send it to the next world's Lyra.
    failures = [getattr(result, 'registry_error', '')]
    if failures[0] == translate_ui_phrase(MISSING_INSTALLATION):
        failures.clear()
    failures.extend(getattr(result, name, '') for name in
                    ('state_error', 'registry_repair_error', 'updater_warning'))
    failures.extend((getattr(result, 'management_errors', {}) or {}).values())
    return '\n'.join(dict.fromkeys(str(msg) for msg in failures if msg))


def around(obj, method_name, handler):
    """Adapt only this private window's callback, keeping existing callers and signatures."""
    original = getattr(obj, method_name, None)
    if not callable(original):
        return
    @wraps(original)
    def adapted(*args, **kwargs):
        return handler(original, *args, **kwargs)
    setattr(obj, method_name, adapted)


def after(obj, method_name, observer):
    def call(original, *args, **kwargs):
        result = original(*args, **kwargs)
        observer(*args, **kwargs)
        return result
    around(obj, method_name, call)


class LauncherLog(logging.Handler):
    """Forward terminal launcher diagnostics from worker threads, never backend console streams."""
    def __init__(self, sink):
        super().__init__(logging.ERROR)
        self.sink = weakref.ref(sink)
        self.ui = str(Path(__file__).parent)
        self.setFormatter(_DiagnosticFormatter())

    def emit(self, record):
        # The lifecycle controller also shows a dedicated error dialog.
        # Keep the file log without opening a second copy through Lyra.
        if getattr(record, "launcher_dialog_shown", False):
            return
        if not (record.name.startswith('src.') or record.name == 'src'
                or record.pathname.startswith(self.ui + str(Path('/')))):
            return
        sink = self.sink()
        if sink is None or sip.isdeleted(sink):
            return
        try:
            sink.logged.emit(self.format(record))
        except (RuntimeError, ValueError, TypeError):
            # A late worker record may race application teardown.
            return


class _InteractiveExceptions:
    """One private session. Worker hooks only log, Qt delivery stays queued."""
    def __init__(self):
        self.active = False
        self.busy = threading.local()

    def start(self, window):
        if (self.active or not window._mounted or window._close_in_progress
                or getattr(window, 'audit', False) or window.lyra.stopped
                or QApplication.platformName().lower() not in ('windows', 'xcb', 'wayland', 'wayland-egl')
                or getattr(sys.excepthook, '_orbit_session', False)):
            return
        self.previous = sys.excepthook
        self.thread_previous = threading.excepthook
        # Only boot's own fallback writes a second, unfiltered diagnostic and
        # opens a second warning. Keep it for faults the reader cannot own.
        code = getattr(self.previous, '__code__', None)
        self.boot_fallback = (code is not None and code.co_name == 'problem'
                              and Path(code.co_filename) == Path(__file__).with_name('boot.py'))

        def main(kind, value, tb):
            self.dispatch(kind, value, tb, self.previous, (kind, value, tb), self.boot_fallback)

        def worker(args):
            self.dispatch(args.exc_type, args.exc_value, args.exc_traceback,
                          self.thread_previous, (args,), False)

        main._orbit_session = True
        self.active = True
        self.main, self.worker = main, worker
        sys.excepthook, threading.excepthook = main, worker

    def stop(self, *_):
        if not self.active:
            return
        self.active = False
        if sys.excepthook is self.main:
            sys.excepthook = self.previous
        if threading.excepthook is self.worker:
            threading.excepthook = self.thread_previous

    @staticmethod
    def owned(tb):
        owned = False
        while tb is not None:
            frame = tb.tb_frame
            path = Path(frame.f_code.co_filename)
            if path.parent == Path(__file__).parent:
                if path.name == 'error_prompt.py' or (
                        path.name == 'error_sources.py' and frame.f_code.co_name in ('emit', 'log_error')):
                    return False  # a failed reader must not schedule itself again
                owned = True
            elif frame.f_globals.get('__name__', '').startswith('src.'):
                owned = True
            tb = tb.tb_next
        return owned

    def dispatch(self, kind, value, tb, previous, args, fallback):
        if getattr(self.busy, 'handling', False):
            return
        self.busy.handling = True
        try:
            sent = False
            try:
                if (self.active and not sys.is_finalizing() and isinstance(value, Exception)
                        and not isinstance(value, CancelledError) and self.owned(tb)):
                    from error_prompt import _clean
                    detail = _clean(''.join(traceback.format_exception(kind, value, tb)))
                    logging.getLogger('src.orbit').error('%s', detail.rstrip())
                    sent = True
            except Exception:
                # A broken formatter or partially torn-down logger must never
                # interfere with an existing crash handler.
                pass
            if not (sent and fallback):
                previous(*args)
        finally:
            self.busy.handling = False


def install_messages():
    from error_prompt import OrbitMessages
    from src.widgets import localized_dialogs
    # Change only bindings to the launcher's localized helper. Qt and native
    # message boxes stay untouched. All non-Orbit windows retain the base path.
    for name, module in tuple(sys.modules.items()):
        if not name.startswith('src.') or module is None:
            continue
        if vars(module).get('QMessageBox') is LocalizedMessageBox:
            module.QMessageBox = OrbitMessages
        if vars(module).get('LocalizedMessageBox') is LocalizedMessageBox:
            module.LocalizedMessageBox = OrbitMessages
    # Modules imported later (e.g. optional tools) take the same scoped route.
    localized_dialogs.LocalizedMessageBox = OrbitMessages


class Sources(QObject):
    logged = pyqtSignal(str)

    def __init__(self, center):
        super().__init__(center)
        self.center = center
        self.window = w = center.host
        install_messages()
        import playthrough_error_sources, update_error_sources
        self.adapters = [playthrough_error_sources, update_error_sources]
        if hasattr(w, '_lu_page'):
            import lu_error_sources
            self.adapters.append(lu_error_sources)
        for adapter in self.adapters:
            adapter.install(center)
        self.mod_operations()
        self.roster()
        self.install_log()
        self.exceptions = _InteractiveExceptions()
        self.destroyed.connect(self.exceptions.stop)
        QApplication.instance().aboutToQuit.connect(self.exceptions.stop)
        w._watch_ui(self, QEvent.Type.Show)

    def install_log(self):
        handler = self.handler = LauncherLog(self)
        self.logged.connect(self.log_error, Qt.ConnectionType.QueuedConnection)
        logging.getLogger().addHandler(handler)
        self.destroyed.connect(lambda *_: logging.getLogger().removeHandler(handler))

    def stop(self):
        self.exceptions.stop()
        logging.getLogger().removeHandler(self.handler)
        self.handler.close()
        self.window._unwatch_ui(self)

    def log_error(self, message):
        self.center.later("Launcher error", message, logged=True)

    def eventFilter(self, dialog, event):
        if event.type() != QEvent.Type.Show:
            return False
        if dialog is self.window:
            self.exceptions.start(self.window)
            return False
        if not isinstance(dialog, QDialog):
            return False
        if isinstance(dialog, (QFileDialog, QInputDialog, QMessageBox)) or dialog.property('orbitUserText'):
            return False
        w = self.window
        if (w._close_in_progress or not w._mounted or w.lyra.stopped
                or getattr(dialog, '_orbitErrorOwner', None) is not None):
            return False
        parent = dialog.parentWidget()
        while parent is not None and parent is not w:
            if hasattr(parent, "orbit_errors"):
                return False
            if getattr(parent, "_orbitErrorOwner", None) is self.center:
                parent = w
                break
            parent = parent.parentWidget()
        if parent is None:
            # A setup wizard may be a parentless modal inside the running launcher.
            if (type(dialog).__name__ != 'SetupWizard' or dialog.parent() is not None
                    or not w.isVisible() or QApplication.activeWindow() not in (w, w.window(), dialog)):
                return False
        dialog._orbitErrorOwner = self.center
        if type(dialog).__module__ == 'src.widgets.mod_authoring_guide':
            # This lazy dialog imports the raw Qt helper for its export failure.
            from error_prompt import OrbitMessages
            module = sys.modules.get(type(dialog).__module__)
            if getattr(module, 'QMessageBox', None) is QMessageBox:
                module.QMessageBox = OrbitMessages
        for adapter in self.adapters:
            adapter.watch(self.center, dialog)
        self.center.refresh()
        return False

    def mod_operations(self):
        from src.core.mod_contributions import ConfigurationReview
        w = self.window
        center = self.center
        page = w._mods_page
        def compatibility(original, title, message):
            # The dedicated critical, OK-only result builds its own QMessageBox.
            # The separate compatibility choice dialog must still run normally.
            if not w._mounted or w._close_in_progress or center.stopped:
                return original(title, message)
            center.observed(title, message)
        around(w, '_show_mod_compatibility_message', compatibility)

        def start(original, operation, callback):
            owner = (page._evejs_root, page._runtime_backend)
            def complete(result):
                callback(result)
                if (w._close_in_progress or owner != (page._evejs_root, page._runtime_backend)
                        or getattr(result, 'cancelled', False)
                        or isinstance(result.value, ConfigurationReview)):
                    return
                if (not result.success and result.error and getattr(callback, '__name__', '')
                        not in ('reviewed', 'completed', 'saved')):
                    # An operation can report a richer popup first, or fail inline only.
                    center.later("Mods", result.error)
                elif result.success and isinstance(result.value, tuple) and len(result.value) == 2:
                    rows = result.value[0]
                    if isinstance(rows, list) and all(isinstance(row, tuple) and len(row) == 3
                                                     and hasattr(row[0], 'name') for row in rows):
                        failures = [mod.name + ': ' + str(error) for mod, offer, error in rows if error]
                        center.later("Mod update", '\n'.join(failures), key='mod-checks')
            return original(operation, complete if callback else None)
        around(w._mod_coordinator, 'run', start)

        def inventory(result, *_, **__):
            center.later("Mods", _inventory_notice(result), key='inventory')
        after(page, 'show_inventory', inventory)

    def roster(self):
        w = self.window
        def failed(failure, detail):
            token = getattr(w, '_detail_request_token' if detail else '_account_request_token', None)
            if (w._close_in_progress or failure.token is not token or token is None
                    or failure.code == 'mod_lifecycle_busy' or not w._data_token_is_current(token)):
                return
            reason = failure.message
            if not detail and w._data_load_error and w._data_load_error != reason:
                reason = w._data_load_error + '\n\n' + reason
            self.center.later('Characters', reason, key='statistics' if detail else 'roster')
        after(w, '_on_account_load_failed', lambda failure: failed(failure, False))
        after(w, '_on_character_detail_failed', lambda failure: failed(failure, True))
        def ready(result):
            if (result.token is not None and result.token is getattr(w, '_last_roster_token', None)
                    and not w._close_in_progress):
                self.center.observed('Characters', '', key='roster')
                if not result.statistics_pending:
                    self.center.observed('Characters', w._data_load_warning if result.warnings else '',
                                         key='statistics')
        after(w, '_on_account_load_completed', ready)
        def detail_ready(result):
            if result.token is not None and result.token is w._detail_request_token:
                self.center.observed('Characters', '', key='statistics')
        after(w, '_on_character_detail_completed', detail_ready)

    def runtime(self, snapshot):
        from src.core.service_status import ServiceState
        # A service being offline, pending, or deliberately stopped is not a failure.
        for key, title in (('game','Game server'), ('market','Market')):
            state = getattr(snapshot, key)
            reason = getattr(snapshot, key + '_error') or ''
            if state == ServiceState.FAILED:
                reason = reason or tr("An error occurred. Check the launcher log for details.")
            elif state != ServiceState.UNKNOWN:
                reason = ''
            self.center.later(title, reason, key=key)
        self.center.later("Mods", getattr(snapshot, 'docker_mod_error', None) or '', key='docker-mods')
