"""EveJS Multi-Box Launcher V2 — main entry point.

Bootstraps the QApplication, applies the dark palette/theme, loads fonts,
creates the MainWindow, and enters the Qt event loop.
"""
from __future__ import annotations

from contextlib import nullcontext

import json
import os
import sys
import threading
import traceback
from pathlib import Path

# ── Suppress noisy Qt DPI warning on Windows (must precede QApplication) ──
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.window=false")

# Make ``src`` package importable when invoked as a script.
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QEvent, QLocale, Qt
from PyQt6.QtGui import QColor, QFontDatabase, QPalette
from PyQt6.QtWidgets import QApplication

from src.constants import APP_NAME, COLORS
from src import theme


def _build_palette() -> QPalette:
    """Compose the application-wide QPalette from the COLORS palette."""
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(COLORS["void_black"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(COLORS["white"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(COLORS["deep_space"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(COLORS["carbon"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(COLORS["white"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(COLORS["carbon"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(COLORS["white"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(COLORS["teal"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(COLORS["void_black"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(COLORS["carbon"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(COLORS["white"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(COLORS["grey"]))
    return palette


def _load_fonts() -> dict[str, str]:
    """Best-effort font loading. Falls back to system families."""
    try:
        return theme.load_fonts()
    except Exception:
        return {"header": "Segoe UI", "body": "Segoe UI", "mono": "Consolas"}


def _prefer_portal_file_dialogs() -> None:
    """Linux: use the desktop's file dialog (sees every mounted drive) when available.

    The bundled Qt cannot load the KDE/GNOME theme, so it would otherwise show
    its own dialog. The xdg-desktop-portal dialog is the real KDE/GNOME one.
    An existing QT_QPA_PLATFORMTHEME is never overridden.
    """
    if (not sys.platform.startswith("linux")
            or "QT_QPA_PLATFORMTHEME" in os.environ
            or os.environ.get("QT_QPA_PLATFORM") in {"offscreen", "minimal"}):
        return
    try:
        from PyQt6.QtDBus import QDBusConnection

        bus = QDBusConnection.sessionBus()
        iface = bus.interface() if bus.isConnected() else None
        if iface is None:
            return
        name = "org.freedesktop.portal.Desktop"
        registered = iface.isServiceRegistered(name)
        available = registered.isValid() and registered.value()
        if not available:
            activatable = iface.activatableServiceNames()
            available = activatable.isValid() and name in activatable.value()
        if available:
            os.environ["QT_QPA_PLATFORMTHEME"] = "xdgdesktopportal"
    except (ImportError, RuntimeError, TypeError, ValueError):
        pass  # The Qt dialog remains available without D-Bus.


def _parse_update_handoff(argv: list[str]):  # type: ignore[no-untyped-def]
    """Return a staged-update request when this build was launched as an agent."""
    if "--apply-update" not in argv:
        return None

    from src.updater.handoff import parse_update_handoff_args

    return parse_update_handoff_args(argv)


def _schedule_pending_update_cleanup() -> None:
    """Clean validated update artifacts from the freshly restarted build."""
    if not getattr(sys, "frozen", False):
        return

    from src.core.host import IS_LINUX
    if IS_LINUX:
        return  # The independent Linux agent owns its rollback and cleanup.
    from src.updater.handoff import cleanup_pending_update

    install_dir = Path(sys.executable).resolve().parent
    threading.Thread(
        target=cleanup_pending_update,
        args=(install_dir,),
        daemon=True,
        name="update-cleanup",
    ).start()


def _write_fatal_diagnostic(exc: BaseException, stream=None) -> None:  # type: ignore[no-untyped-def]
    """Write a startup traceback without crashing on a legacy console codec."""
    target = stream if stream is not None else sys.stderr
    if target is None:
        return
    diagnostic = f"FATAL ERROR: {exc}\n{traceback.format_exc()}"
    encoding = getattr(target, "encoding", None) or "utf-8"
    safe = diagnostic.encode(encoding, errors="backslashreplace").decode(encoding)
    target.write(safe)
    target.flush()


def _saved_language_choice(config_file: Path) -> tuple[bool, object]:
    """Return whether the stored JSON explicitly contains a language choice."""
    if not config_file.is_file():
        return False, None
    try:
        stored = json.loads(config_file.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False, None
    if not isinstance(stored, dict) or "language" not in stored:
        return False, None
    return True, stored["language"]


def _initialize_ui_language(system_locale: str) -> dict:
    """Select and persist the language before any launcher UI is built."""
    from src import config
    from src.i18n import language_for_startup, set_language

    has_saved_language, saved_language = _saved_language_choice(config.CONFIG_FILE)
    cfg = config.load()
    startup_language = language_for_startup(
        has_saved_config=has_saved_language,
        saved_language=saved_language,
        system_locale=system_locale,
    )
    if not has_saved_language:
        cfg["language"] = startup_language
        try:
            config.save(cfg)
        except OSError:
            # The wizard remains usable even when roaming AppData is read-only.
            pass
    set_language(startup_language)
    return cfg


def _focus_dialog(dialog) -> None:
    dialog.setWindowState(dialog.windowState() & ~Qt.WindowState.WindowMinimized)
    dialog.raise_()
    dialog.activateWindow()


def main(
    *, window_factory=None, first_run_setup=True, window_ready=None, window_finished=None,
    prepare_settings=None, single_instance=True,
) -> int:
    if any(flag in sys.argv[1:] for flag in (
        "--collect-roster-diagnostics", "--list-roster-diagnostic-targets",
    )):
        # Exit before logger setup, APPDATA/config access, QApplication or any
        # lifecycle/update cleanup. The collector owns only its explicit report.
        from src.core.runtime.roster_diagnostic_collector import main as collect_main
        return collect_main(sys.argv[1:])
    from src.core.headless_check import HeadlessCheck
    from src.core.runtime_update_check import RuntimeUpdateCheck
    runtime_check = RuntimeUpdateCheck.from_argv(sys.argv[1:])
    if runtime_check is not None:
        runtime_check.prepare()
    headless = HeadlessCheck.from_argv(sys.argv[1:])
    if headless is not None:
        try:
            headless.prepare()
        except (OSError, ValueError):
            # Invalid diagnostic storage must fail before normal APPDATA logging.
            return 2
    handoff = _parse_update_handoff(sys.argv[1:])
    linux_startup = None
    if sys.platform.startswith("linux") and "--linux-update-request" in sys.argv:
        from src.updater.linux_update import StartupHandshake
        offset = sys.argv.index("--linux-update-request")
        if offset + 2 != len(sys.argv):
            raise ValueError("Invalid Linux update startup arguments.")
        linux_startup = StartupHandshake(sys.argv[offset + 1])
    _prefer_portal_file_dialogs()
    app = QApplication([sys.argv[0]] if handoff is not None or linux_startup is not None or headless is not None or runtime_check is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    from evejs_brand import install
    install(app)
    app.setOrganizationName("NousResearch")

    instance_context = nullcontext()
    if linux_startup is not None or (
        single_instance and handoff is None and headless is None and runtime_check is None
    ):
        from src.core.host import config_directory
        from orbit_app import connected_instance as LauncherInstance

        instance_context = LauncherInstance(config_directory(), activate_existing=linux_startup is None)
    with instance_context as instance:
        if instance is not None and not instance.primary:
            # A Linux update candidate has to start and complete its own handshake.
            return int(linux_startup is not None)
        # Apply dark palette before any widget is constructed.
        app.setPalette(_build_palette())

        # Load fonts + build QSS theme and apply globally.
        fonts = _load_fonts()
        try:
            app.setStyleSheet(theme.build_qss(fonts))
        except Exception:
            # QSS failure shouldn't prevent the app from starting.
            pass

        if prepare_settings is not None and not prepare_settings():
            return 1
        return _run_ui(
            app, handoff, linux_startup, headless, runtime_check, instance,
            window_factory=window_factory, first_run_setup=first_run_setup,
            window_ready=window_ready, window_finished=window_finished,
        )


def _run_ui(
    app, handoff, linux_startup, headless, runtime_check, instance, *,
    window_factory, first_run_setup, window_ready, window_finished,
) -> int:
    from src.utils.logger import setup_logger
    from src.constants import APP_VERSION
    from src import config
    # A staged Windows agent must not create a private settings directory.
    # Its existence controls first-start import on the next interactive boot.
    startup_log = None
    if handoff is None or config.CONFIG_DIR.is_dir():
        startup_log = setup_logger(__name__, new_session=handoff is None)
        if handoff is None:
            startup_log.info("Launcher startup version=%s platform=%s", APP_VERSION, sys.platform)
        else:
            startup_log.info("Launcher update handoff version=%s", APP_VERSION)

    # Select the persisted UI language before constructing the setup wizard or
    # standalone updater. MainWindow also applies this setting defensively, but
    # those two entry routes exist before MainWindow does.
    if handoff is None:
        cfg = _initialize_ui_language(QLocale.system().name())
    else:
        # config.load can create, migrate or quarantine the configuration.
        # The independent update window only needs these appearance choices.
        from src.core.lu_settings_import import read_normal_config
        from src.i18n import language_for_startup, set_language
        try:
            stored = (read_normal_config(config.CONFIG_DIR) or ({}, b""))[0]
        except (OSError, ValueError, RecursionError):
            stored = {}
        language = language_for_startup(
            has_saved_config="language" in stored, saved_language=stored.get("language"),
            system_locale=QLocale.system().name(),
        )
        set_language(language)
        cfg = {"language": language, "animations_enabled": stored.get("animations_enabled", True) is True}

    if handoff is not None:
        from src.updater.checker import get_current_version
        from src.updater.handoff import UpdateHandoffWindow

        window = UpdateHandoffWindow(handoff, get_current_version())
        from PyQt6.QtCore import Qt as OrbitQt
        window.setAttribute(OrbitQt.WidgetAttribute.WA_ShowWithoutActivating)
        try:
            from update_surface import decorate
            decorate(window,cfg)
        except Exception:
            # Art must never prevent the trusted handoff from running.
            if startup_log is not None:
                startup_log.exception("Update artwork unavailable")
        window.show()
        return app.exec()

    from src.ui.world_dialog import startup as check_pilot_recovery
    if not check_pilot_recovery(None,cfg):
        return 1

    # ── First-run setup wizard ────────────────────────────────────────
    # Orbit normally opens the chooser. Its wizard diagnostic still needs the
    # actual first-run dialog and its normal teardown, in an isolated profile.
    check_wizard = headless is not None and headless.mode == "wizard"
    if (first_run_setup or check_wizard) and not cfg.get("evejs_root") and linux_startup is None:
        from src.wizard import SetupWizard
        wizard = SetupWizard()
        if headless is not None:
            headless.attach_wizard(wizard)
        if instance is not None:
            instance.set_restore(lambda: _focus_dialog(app.activeModalWidget() or wizard))
        if wizard.exec() == 1:  # QDialog.DialogCode.Accepted
            cfg = config.load()  # re-read after wizard saved it
        if instance is not None:
            instance.set_restore(None)
        # Even if cancelled, let the user configure via Settings later.
        wizard.deleteLater()
        wizard = None

    # Lazy import so any failure inside MainWindow still surfaces through
    # the fatal handler below with a full traceback.
    from src.app import MainWindow

    isolated_ui = headless is not None and headless.isolated_ui
    window = (window_factory or MainWindow)(**({"defer_runtime_startup": True} if linux_startup is not None or isolated_ui else {}))
    from src.core.runtime_handoff import resume_runtime_handoff, ResumeResult

    def recover_runtime():
        recovered = resume_runtime_handoff(window, sys.executable)
        sessions = getattr(window, "_client_sessions", None)
        clients = sessions.restore(window._tracker, window._cfg) if sessions is not None else 0
        if sessions is not None and recovered.clients and not clients:
            sessions.save(window._tracker, window._cfg)
        if recovered.game or recovered.market or recovered.clients or clients:
            window._update_status_bar()
            window._refresh_characters()
        return ResumeResult(recovered.game, recovered.market, recovered.clients + clients, recovered.skipped)

    def apply_startup_installation(recovered):
        apply = getattr(window, "apply_startup_installation", None)
        if apply is not None:
            apply(recovered)

    recovered = recover_runtime() if linux_startup is None and not isolated_ui else ResumeResult()
    if linux_startup is None and not isolated_ui:
        apply_startup_installation(recovered)
    window.show()
    if linux_startup is not None:
        window._set_operation_controls_busy(True)

        def accept_linux_update():
            # The agent has committed. A failure before here leaves the one-use
            # checkpoint untouched, allowing the old build to recover it.
            window._runtime_startup_deferred = False
            accepted_recovery = recover_runtime()
            apply_startup_installation(accepted_recovery)
            if runtime_check is not None:
                runtime_check.attach(window, app, accepted_recovery)
            window._set_operation_controls_busy(False)
            window._schedule_service_monitor_start()
            window._refresh_characters()
            window._prepare_shipboard_voice()
            window._start_launcher_ambience()

        linux_startup.attach(window, app, accept_linux_update)
    if runtime_check is not None and linux_startup is None:
        runtime_check.attach(window, app, recovered)
    if headless is not None:
        headless.attach(window, app)
    else:
        _schedule_pending_update_cleanup()
    if instance is not None:
        def restore_launcher():
            dialog = app.activeModalWidget()
            if dialog is not None:
                _focus_dialog(dialog)
            else:
                window._tray_controller.restore()

        instance.set_restore(restore_launcher)
    if window_ready is not None:
        window_ready(window, app)
    result = app.exec()
    code = headless.finish(result) if headless is not None else result
    if window_finished is not None:
        code = window_finished(code)
    if code == 0:
        # Close drains the workers. Destroy the closed widget tree while its
        # QApplication is still alive, rather than during Python frame teardown.
        window.deleteLater()
        app.sendPostedEvents(window, QEvent.Type.DeferredDelete)
        if headless is not None:
            headless.retired()
    return code


if __name__ == "__main__":
    try:
        from orbit_app import make_window
        sys.exit(main(window_factory=make_window, first_run_setup=False))
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 — surface everything on fatal
        _write_fatal_diagnostic(exc)
        sys.exit(1)
