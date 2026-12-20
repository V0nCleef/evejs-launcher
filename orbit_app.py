"""Connect the approved shell to the edition's actual launcher after profile setup."""
import os
import sys
from contextlib import contextmanager


@contextmanager
def connected_instance(*args, **kwargs):
    from orbit_instance import install
    from src.ui import launcher_instance
    with install():
        with launcher_instance.LauncherInstance(*args, **kwargs) as session:
            yield session


def make_window(**kwargs):
    from PyQt6.QtWidgets import QApplication
    from window_controls import install
    install(QApplication.instance())
    import orbit_i18n
    orbit_i18n.extend_pages()
    from src.lu_prototype import LivingUniverseLauncher as Host
    from bridge import OrbitMixin

    class Connected(OrbitMixin, Host):
        orbit_connected = True
        lab_mode = False
        classic_only = False

        def __init__(self, **options):
            self.audit = bool(options.get("preview") or
                              {"--headless-check", "--smoke-check"} & set(sys.argv[1:]) or
                              os.environ.get("EVEJS_PRIVATE_UPDATE_CHECK"))
            super().__init__(**options)
            from lu_monitor_controller import MonitorController
            self._lu_monitor = MonitorController(self)
            self.deck.monitor.pressed.connect(self._lu_monitor.remember_press)
            self.deck.monitor.clicked.connect(self._lu_monitor.open_pressed)
            self.start_ui()
            if not self.audit:
                from PyQt6.QtCore import QTimer
                from faction_intro import before_entrance
                before_entrance(self, self.enter_launcher)
                # main restores the session tracker synchronously after construction.
                # Never start the score early over a recovered client or update.
                QTimer.singleShot(0, self._start_launcher_ambience)

        def _refresh_character_views(self):
            super()._refresh_character_views()
            if self._mounted:
                # A roster can finish between Deck timer ticks. Publish the new
                # target before the next press, keeping any in-flight press pinned.
                if not self.deck.same_target():
                    self.deck.refresh()
                self.lyra.briefings.validate()

        def _apply_runtime_snapshot(self, snapshot):
            super()._apply_runtime_snapshot(snapshot)
            if self._mounted and self.lyra.briefings.personal:
                from briefings import ready
                if not ready(self):
                    self.lyra.briefings.clear()

        def enter_launcher(self):
            from connected_selector import mount
            self.entrance_overlay = mount(self)

    return Connected(**kwargs)
