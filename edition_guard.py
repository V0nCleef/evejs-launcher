"""Exclusive runtime ownership for the private dual-mode Orbit launcher."""
from time import monotonic_ns
import os
import socket

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from src.core.service_status import ServiceState as State, RuntimeBackend
from src.core.application_operations import running_runtime_components, active_mutations
from src.workers.docker_monitor import DockerMonitor
from orbit_i18n import tr

STOP = "Stop Game and Market first."
WAIT = "Waiting for a confirmed stop."
CLOSE = "Close your EVE clients first."
BUSY = "Wait for the current operation to finish."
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
        w.orbit_errors.report(tr('Switch playthrough'),tr(reason)+'\n\n'+tr(
            'Both editions use the same ports. Return to Home, stop both services and wait until they are offline.'),
            hint=reason)


class Guard:
    def __init__(self,w):
        self.w=w
        self.last=None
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
            return previous() or self.reason()
        bar.rejection=rejection

    def identity(self):
        w=self.w
        return (w._monitor_generation,)+tuple(w._cfg.get(k) for k in PROTECTED)

    def invalidate(self):
        self.last=None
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
                or not w._requires_chooser() or w._close_in_progress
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

    def reason(self, *, settings=False):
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
        if (s.backend != (RuntimeBackend.DOCKER_COMPOSE if w._docker_mode() else RuntimeBackend.NATIVE)
                or s.game is not State.OFFLINE or s.market is not State.OFFLINE
                or s.game_runtime_identity is not None or not self.last or not self.last[2]
                or self.last[1]!=self.identity() or not 0 <= monotonic_ns()-self.last[0] < FRESH_NS):
            return tr(WAIT)
        ports = ([s.endpoints.game.port,s.endpoints.market.port,s.endpoints.proxy.port] if s.endpoints else
                 [w._native_game_port(),40110,26002])
        if not ports_free(ports):
            return tr(STOP)
        return None

    def allow(self):
        self.cancel_preference()
        reason=self.reason()
        if reason:
            explain(self.w,reason)
            return False
        return True
