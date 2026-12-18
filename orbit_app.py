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
    from src.app import MainWindow as Host
    from bridge import OrbitMixin

    class Connected(OrbitMixin, Host):
        orbit_connected = True
        lab_mode = False
        classic_only = True

        def __init__(self, **options):
            self.audit = bool(options.get("preview") or
                              {"--headless-check", "--smoke-check"} & set(sys.argv[1:]) or
                              os.environ.get("EVEJS_PRIVATE_UPDATE_CHECK"))
            self.setup_pending=options.pop("orbit_first_setup",False)
            if self.setup_pending:
                options["defer_runtime_startup"]=True
            super().__init__(**options)
            self.start_ui()
            from arrival_banner import Banner
            self.arrival = Banner(self)
            self._home_switch.addWidget(self.arrival)
            if not self.audit:
                from PyQt6.QtCore import QTimer
                from faction_intro import before_entrance
                before_entrance(self, self.enter_launcher)
                # main restores the session tracker synchronously after construction.
                # Never start the score early over a recovered client or update.
                QTimer.singleShot(0, self._start_orbit_score if self.setup_pending else self._start_launcher_ambience)

        def _refresh_character_views(self):
            super()._refresh_character_views()
            if self._mounted:
                self.lyra.briefings.validate()

        def _apply_runtime_snapshot(self, snapshot):
            super()._apply_runtime_snapshot(snapshot)
            if self._mounted and self.lyra.briefings.personal:
                from briefings import ready
                if not ready(self):
                    self.lyra.briefings.clear()

        def enter_launcher(self):
            if self.setup_pending:
                self.setup_pending=False
                from PyQt6.QtCore import QTimer
                from setup_route import begin
                QTimer.singleShot(0,lambda:begin(self,self.enter_launcher))
                return
            import welcome
            self.return_home()
            self._page_reveal.finish()
            self.deck.arrive()
            self.arrival.first_visit()
            welcome.start(self)

    return Connected(**kwargs)
