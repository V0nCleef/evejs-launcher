"""Private Orbit defaults, responsive launch width and offline preview settings."""
from PyQt6.QtCore import QRect, QSignalBlocker, Qt
from PyQt6.QtWidgets import QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QVBoxLayout
from src import config
from orbit_i18n import tr

START_KEYS=('auto_start_server','auto_start_market','auto_login_enabled')

def fresh_defaults():
    from src.core.installation_profiles import WORLD_DEFAULTS
    for key in START_KEYS:
        WORLD_DEFAULTS[key]=True
        config.DEFAULT_CONFIG[key]=True

def widen(window,area=None):
    """Keep the original height and respect the current monitor work area."""
    if area is None:
        area=window.screen().availableGeometry()
    geometry=window.geometry()
    width=min(1460,max(1,area.width()-48))
    if width>geometry.width():
        geometry.setWidth(width)
        geometry.moveCenter(area.center())
        window.setGeometry(geometry)

def fit_actions(w):
    # When telemetry goes compact, use the recovered space for the four actions
    # before falling back to an overflow menu. The stock footer owns the rest.
    bar=w._installation_bar
    footer=w._status_bar
    stock=bar.set_compact
    def compact(request):
        if request and footer.width()>=1180:
            stock(False)
            sections=(footer.server_section,footer.market_section,footer.clients_section)
            needed=24+9*6+160+28+bar.sizeHint().width()+footer.version_label.sizeHint().width()
            needed+=sum(s.label.fontMetrics().horizontalAdvance(s.label.display_text())+20 for s in sections)
            needed+=sum(b.sizeHint().width() for b in (bar.retry,bar.stop) if not b.isHidden())
            if needed<=footer.width():return
        stock(request)
    bar.set_compact=compact
    footer._footer_fit_signature=None
    footer._queue_footer_fit()

