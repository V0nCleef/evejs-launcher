"""A single, explicit, in-memory channel from a supervised launcher bootstrap.

Never discover a supervisor from a CLI switch, a local file or a preference.
Ordinary portable copies can review locations and protected manual steps only.
"""
from __future__ import annotations

from dataclasses import asdict
import re
from PyQt6.QtWidgets import QApplication

from ..core.application_operations import update_blocked, running_runtime_components
from ..core.portable_ownership import require
from ..core.retirement_owner import Enrollment
from ..core.retirement_session import Envelope
from ..core.service_status import ServiceState
from .removal_review import ExitSession
from .data_review_text import label


def last_outcome(app):
    notice=getattr(app,'_installation_result',None)
    if notice is None:
        return ''
    stage,ref=notice
    require(stage in ('interrupted','restored','kept','erased') and
            re.fullmatch('[a-f0-9]{12}',ref),'invalid-notice')
    return label(stage).format(ref)


class Channel:
    def __init__(self, registration, pairs, exchange, send):
        require(type(registration) is Enrollment and callable(exchange) and callable(send), 'no-provider')
        self.registration = registration
        self.pairs = pairs
        self.exchange = exchange
        self.send = send
        self.bound = False
        self.ticket = None

    def inspect(self, snapshot, current, erase):
        return self.registration.compare(snapshot, current, erase, self.pairs), self.pairs

    def prepare(self, digest, erase):
        # Executed in the bounded review worker after the second confirmation.
        require(self.ticket is None, 'duplicate')
        reply = self.exchange(dict(erase=erase, digest=digest))
        pending = Envelope(**reply)
        require(pending.registration == self.registration.seal and pending.erase is erase
                and pending.digest==digest, 'changed')
        self.ticket = pending

    def take(self, digest, erase):
        token, self.ticket = self.ticket, None
        require(token is not None and token.digest==digest and token.erase is erase, 'no-reservation')
        return token


def install(app, channel, *, outcome=None):
    require(app is QApplication.instance() and type(channel) is Channel and
            not hasattr(app,'_installation_session'), 'already-bound')
    app._installation_session = channel
    app._installation_result = outcome
    last_outcome(app)


def close_guarded(panel):
    page = panel.page
    w = page.window()
    status = getattr(w,'_runtime_snapshot',None)
    if (getattr(w,'_settings_page',None) is not page or
            not w.isVisible() or page.is_dirty() or page._lifecycle_busy is not False or
            update_blocked(w) or running_runtime_components(w) or
            status is None or status.game is not ServiceState.OFFLINE or
            status.market is not ServiceState.OFFLINE or
            getattr(w,'_tracker',None) is None or w._tracker.running_count!=0 or
            getattr(w,'_pending_settings_intent',None) is not None or
            QApplication.activeModalWidget() is not None):
        return False
    tray = getattr(w,'_tray_controller',None)
    accepted = tray.request_quit() if tray is not None else w.close()
    return accepted is True and not w.isVisible()


def attach(panel):
    app = QApplication.instance()
    channel = getattr(app,'_installation_session',None)
    if (type(channel) is not Channel or channel.bound or
            (getattr(app,'_installation_result',None) or ('',))[0]=='interrupted'):
        return
    channel.bound = True
    lease = ExitSession(app,review=channel.inspect,reserve=channel.take,
                        close=lambda:close_guarded(panel),
                        send=lambda token:channel.send(asdict(token)))
    lease.prepare = channel.prepare
    lease.verified_pair = bool(channel.pairs)
    panel.uninstall.bind(lease)
