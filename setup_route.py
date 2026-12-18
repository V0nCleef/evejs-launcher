"""Apply the selected faction to the original server setup, retaining its preflight."""
from PyQt6.QtCore import QSettings, Qt, QTimer
from PyQt6.QtGui import QColor,QLinearGradient,QPainter
from PyQt6.QtWidgets import QWidget,QDialog
from src import config
from empires import selected, PALETTES, draw
from update_surface import palette

class Backdrop(QWidget):
    def __init__(self,owner,race):
        super().__init__(owner)
        self.race=race
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    def paintEvent(self,e):
        from PyQt6.QtCore import QRectF
        p=QPainter(self)
        try:
            color=QColor(PALETTES[self.race][1]).darker(155)
            p.fillRect(self.rect(),color)
            cover=self.parentWidget()._stack.currentIndex()==0
            if cover:
                draw(p,QRectF(0,self.height()*.48,self.width(),self.height()*.43),self.race,False)
            else:
                draw(p,QRectF(self.rect()),self.race,False)
            wash=QLinearGradient(0,0,0,self.height())
            stops=((0,242),(.48,255),(.60,22),(.78,5),(.91,255),(1,255)) if cover else ((0,94),(.55,168),(1,251))
            for x,alpha in stops:
                color.setAlpha(alpha)
                wash.setColorAt(x,color)
            p.fillRect(self.rect(),wash)
        finally:
            p.end()

def style(wizard):
    store=QSettings(str(config.CONFIG_DIR/'orbit.ini'),QSettings.Format.IniFormat)
    race=selected(store)
    palette(wizard,race)
    previous=wizard._signal_background
    layers=wizard.layout()
    layers.removeWidget(previous)
    previous.hide()
    wizard.orbit_sky=Backdrop(wizard,race)
    wizard._stack.currentChanged.connect(lambda *_:wizard.orbit_sky.update())
    layers.insertWidget(0,wizard.orbit_sky)
    wizard.orbit_sky.lower()

def begin(w,proceed):
    if w._close_in_progress or getattr(w,'setup_window',None) is not None:return
    from src.wizard import SetupWizard
    wizard=w.setup_window=SetupWizard(w)
    def done(code):
        if w.setup_window is not wizard:return
        w.setup_window=None
        wizard.deleteLater()
        if w._close_in_progress:return
        cfg=config.load()
        accepted=bool(code==QDialog.DialogCode.Accepted and cfg.get('evejs_root'))
        w._runtime_startup_deferred=False
        language_changed=cfg.get('language') and cfg['language']!=w._cfg.get('language')
        if accepted:
            w._on_settings_saved(cfg)
            w._installation_bar.refresh()
            w._settings_page.load_settings()
        if language_changed:
            w._status_bar.language_changed.emit(cfg['language'])
        elif cfg.get('language'):
            w._retranslate_application_ui()
            from orbit_i18n import refresh
            refresh(w)
            w.lyra.sync_voice_language()
        if accepted:
            w._schedule_service_monitor_start()
            if cfg.get('update_auto_check',False):QTimer.singleShot(2000,w._start_automatic_update_check)
        proceed()
    wizard.finished.connect(done)
    wizard.open()
