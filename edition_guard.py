"""Exclusive runtime ownership for the private dual-mode Orbit launcher."""
from time import monotonic_ns
import os
import socket

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from src.core.service_status import ServiceState as State, RuntimeBackend
from src.core.application_operations import running_runtime_components, active_mutations
from src.core.installation_recovery import MissingProject, missing_folder, navigation_directory
from src.workers.docker_monitor import DockerMonitor
from orbit_i18n import tr

STOP = "Stop Game and Market first."
WAIT = "Waiting for a confirmed stop."
CLOSE = "Close your EVE clients first."
BUSY = "Wait for the current operation to finish."
CHECK_MISSING = "Checking the previous playthrough. Try again in a few seconds."
DOCKER_UNAVAILABLE = ("The old folder is missing. Start the local Docker engine in Linux container mode "
                      "so the launcher can check for running services, then try again.")
DOCKER_ACTIVE = "The old folder is missing, but its services may still be running. Stop them in Docker first."
CHECK_DOCKER = "Checking Docker. Try switching again in a few seconds."
DOCKER_CHECK_FAILED = ("Cannot verify the stopped containers. Check that the local Docker engine is running "
                       "in Linux container mode, then try again.")
DOCKER_BUSY = "Docker still has active containers for this project or another EveJS service. Check Docker before switching."
PORT_BUSY = "A shared Game, Market or proxy port is unavailable. Check for another running server before switching."
PROTECTED = ('evejs_root','installation_kind','active_installation_profile','runtime_backend',
             'docker_compose_file','docker_project_name','game_port','proxy_url')
FRESH_NS = 15_000_000_000


class EditionMonitor(DockerMonitor):
    """Paused and transitional containers can still reserve ports."""
    def _effective_service_state(self, record):
        state, reason = super()._effective_service_state(record)
        if (state is State.OFFLINE and record.exists
                and record.raw_state not in ('created','exited','dead')):
            return State.UNKNOWN, reason
        return state, reason


def ports_free(ports):
    """A local bind check only. No listener, connection or traffic, even on failure."""
    try:
        for port in set(ports):
            if type(port) is not int or not 1 <= port <= 65535:
                return False
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as test:
                if os.name == 'nt':
                    test.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                else:
                    # Permit TIME_WAIT after a clean stop, never an existing listener.
                    test.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                test.bind(('127.0.0.1',port))
    except (OSError,ValueError):
        return False
    return True


def lab_running(w):
    deck=w.deck
    return bool(deck.flight.clients or deck.flight.running or deck.flight.stage or any(deck.simulated))


def explain(w, reason):
    if not reason:
        return
    # In the selector the home mascot isn't reachable. A guard is an instruction,
    # never a prompt with an override or an automatic shutdown.
    if w._requires_chooser() or getattr(w,'connected_selector',None) and w.connected_selector.isVisible():
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.information(w,tr('Switch playthrough'),tr(reason))
    else:
        detail = tr(reason)
        if detail in (tr(WAIT), tr(STOP)):
            detail += '\n\n' + tr(
                'Both editions use the same ports. Return to Home, stop both services and wait until they are offline.')
        w.orbit_errors.report(tr('Switch playthrough'),detail,
            hint=reason)


class Guard:
    def __init__(self,w):
        self.w=w
        self.last=None
        self.missing_project=None
        self.navigation_directory=None
        self.preferred=None
        self.floor=monotonic_ns()
        self.owner=None
        from src import app
        app.DockerMonitor=EditionMonitor
        # The controller calls rejection() even from the footer combobox. Keep
        # its existing busy / drafts / ownership checks and the rollback refresh.
        bar=w._installation_bar
        previous=bar.rejection
        def rejection():
            selector = getattr(bar, "selector", None)
            selected = selector.currentData() if selector is not None else None
            switching = bool(selected and selected != w._cfg.get("active_installation_profile"))
            return previous() or self.reason(navigate=switching)
        bar.rejection=rejection
        bar.setup_rejection=lambda: previous() or self.reason(navigate=True)

    def identity(self):
        w=self.w
        return (w._monitor_generation,)+tuple(w._cfg.get(k) for k in PROTECTED)

    def invalidate(self):
        self.last=None
        self.missing_project=None
        self.navigation_directory=None
        self.floor=monotonic_ns()
        self.preferred=None

    def sample(self,data,generation,docker):
        w=self.w
        if w._close_in_progress or w._docker_mode()!=docker or generation!=w._monitor_generation:
            return
        if docker:
            if (data.monitor_generation!=generation or
                    data.settings_identity!=w._docker_monitor_settings_identity()):
                return
            started=data.sample_started_monotonic_ns
            floor=getattr(w,'_docker_start_sample_floor_ns',-1)
            off=(data.game is data.market is State.OFFLINE and data.game_runtime_identity is None
                 and bool(data.target_identity) and data.target_identity==w._runtime_snapshot.target_identity)
        else:
            started=data.sample_started_ns
            floor=getattr(w,'_native_start_sample_floor_ns',-1)
            off=(data.game_reachable is False and data.market_reachable is False and
                 all(getattr(getattr(w,proc,None),'pid',None)==pid for proc,pid in (
                     ('_server_proc',data.game_pid),('_market_proc',data.market_pid))))
        if type(started) is not int or started<=max(self.floor,floor):
            return
        if self.last and started<=self.last[0]:
            return
        self.last=(started, self.identity(), off)
        self.missing_project=getattr(data, "missing_project", None) if docker else None
        self.navigation_directory=getattr(data, "navigation_directory", None) if docker else None
        if self.preferred is not None:
            # One chance on the first observation. Never queue a delayed switch
            # that could fire when a busy installation eventually stops.
            token=self.preferred
            self.preferred=None
            if off:
                QTimer.singleShot(0,lambda:self.offer(token))

    def offer(self,token):
        identity, original, preferred, deadline=token
        w=self.w
        if (self.owner!=identity or monotonic_ns()>=deadline or self.identity()!=original
                or not w._requires_chooser() or w._close_in_progress or missing_folder(w._cfg.get("evejs_root"))
                or QApplication.activeModalWidget() or QApplication.activePopupWidget()
                or getattr(w,'faction_intro',None) and w.faction_intro.isVisible()):
            return
        if w._cfg.get('startup_installation_profile')==preferred and not w._installation_bar.rejection():
            w._open_home_installation(preferred)

    def cancel_preference(self):
        self.owner=None
        self.preferred=None

    def defer(self,preferred):
        self.owner=object()
        self.preferred=(self.owner,self.identity(),preferred,monotonic_ns()+FRESH_NS)

    def _pending_verification(self):
        w = self.w
        if not w._docker_mode():
            return False
        deferred = getattr(w, "_deferred_docker_mod_verification", {})
        held = getattr(w, "_docker_mod_quarantined_targets", {})
        if not deferred and not held:
            return False
        if not isinstance(deferred, dict) or not isinstance(held, dict):
            return True
        target = w._runtime_snapshot.target_identity
        settings = w._docker_monitor_settings_identity()
        for key in deferred.keys() | held.keys():
            entry = deferred.get(key)
            if (key == target or not isinstance(entry, dict)
                    or not entry.get("settings") or entry["settings"] == settings):
                return True
        return False

    def reason(self, *, settings=False, navigate=False):
        w=self.w
        s=w._runtime_snapshot
        if (getattr(w,'_pending_client_launches',None) or s.running_clients
                or getattr(w._tracker,'running_count',0)):
            return tr(CLOSE)
        if (w._close_in_progress or w._lifecycle_active() or getattr(w,'_startup_started_ns',None) is not None
                or getattr(w,'_docker_lifecycle_action',None) is not None
                or getattr(w,'_pending_docker_mod_observation_token',None) is not None
                or any(state in (State.STARTING,State.STOPPING)
                       for state in (w._server_intent,w._market_intent,s.game,s.market))):
            return tr(WAIT)
        if running_runtime_components(w):
            return tr(STOP)
        # A Settings save validates its own preflight while the thread unwinds.
        own=('docker',) if settings and getattr(w,'_docker_tool_request',None) is None else ()
        if active_mutations(w,exclude=own):
            return tr(BUSY)
        if not w._cfg.get('evejs_root'):
            return None
        docker = w._docker_mode()
        if (s.backend != (RuntimeBackend.DOCKER_COMPOSE if docker else RuntimeBackend.NATIVE)
                or s.game_runtime_identity is not None):
            return tr(WAIT)
        current = (self.last and self.last[1] == self.identity()
                   and 0 <= monotonic_ns() - self.last[0] < FRESH_NS)
        if not (current and self.last[2] and s.game is s.market is State.OFFLINE):
            # Only manual navigation out of an unavailable selection can use this
            # alternate evidence. Never convert UNKNOWN into an offline world.
            picker = getattr(w, "connected_selector", None)
            choosing = navigate or w._requires_chooser() or (picker and picker.isVisible())
            failed_native = (not docker and current and self.last[2]
                             and State.FAILED in (s.game, s.market))
            root = w._cfg.get("evejs_root")
            unknown = docker and s.game is s.market is State.UNKNOWN
            directory = navigation_directory(root) if navigate and unknown else None
            if (settings or not choosing or w._cfg.get("lu_docker_transaction_id")
                    or w._cfg.get("lu_recovery_return") or self._pending_verification()
                    or not (failed_native or directory or missing_folder(root))):
                return tr(WAIT)
            if not current:
                return tr(CHECK_DOCKER if directory else CHECK_MISSING)
            if docker:
                # Never reuse a missing-folder proof for a reconnected folder or
                # a proof for a directory replaced since the monitor ran.
                if self.navigation_directory != directory:
                    return tr(CHECK_DOCKER)
                if self.missing_project is MissingProject.BUSY:
                    return tr(DOCKER_BUSY if directory else DOCKER_ACTIVE)
                if self.missing_project is not MissingProject.STOPPED or not unknown:
                    return tr(DOCKER_CHECK_FAILED if directory else DOCKER_UNAVAILABLE)
            elif (not self.last[2] or s.game not in (State.OFFLINE, State.FAILED)
                  or s.market not in (State.OFFLINE, State.FAILED)):
                return tr(WAIT)
        ports = ([s.endpoints.game.port,s.endpoints.market.port,s.endpoints.proxy.port] if s.endpoints else
                 [w._native_game_port(),40110,26002])
        if not ports_free(ports):
            return tr(PORT_BUSY)
        return None

    def allow(self, *, navigate=False):
        self.cancel_preference()
        reason=self.reason(navigate=navigate)
        if reason:
            explain(self.w,reason)
            return False
        return True
