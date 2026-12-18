"""Standalone update styling without constructing an application window, service or mixer."""
from math import sin
from pathlib import Path
from time import monotonic
from PyQt6.QtCore import Qt,QRectF,QSettings,QTimer,QEvent
from PyQt6.QtGui import QColor,QLinearGradient,QPainter,QPixmap
from PyQt6.QtWidgets import QLabel,QWidget,QFrame
from src import config
from src.constants import SEMANTIC_COLORS
from empires import PALETTES, selected, header
from lyra_uniforms import costume

class Percent(QLabel):
    def eventFilter(self,bar,event):
        if event.type()==QEvent.Type.Paint:
            value=bar.text() if bar.maximum()>0 and bar.value()>=0 else ''
            if value!=self.text():self.setText(value)
        return False

class Companion(QWidget):
    def __init__(self,banner,race,animate):
        super().__init__(banner)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(93,94)
        base=QPixmap(str(Path(__file__).with_name('art')/'doll.webp'))
        self.art=costume(base.scaledToWidth(406,Qt.TransformationMode.SmoothTransformation),
                         race,88,self.devicePixelRatioF())
        self.animate=animate
        self.clock=QTimer(self,interval=60)
        self.clock.timeout.connect(self.update)
    def showEvent(self,event):
        super().showEvent(event)
        self.move(self.parentWidget().width()-self.width()-14,1)
        if self.animate:self.clock.start()
    def hideEvent(self,event):
        self.clock.stop()
        super().hideEvent(event)
    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        y=2*sin(monotonic()*2.1) if self.animate else 0
        p.drawPixmap(QRectF(2,3+y,88,88),self.art,QRectF(self.art.rect()))
        p.end()

def palette(dialog,race):
    ink,surface,line=PALETTES[race]
    dark=QColor(surface).darker(160).name()
    sheet=dialog.styleSheet()
    for name,value in [('accent',ink),('border_bright',line),('accent_dim',line),
                       ('border',line),('background',dark),('text_primary','#f4f6fa')]:
        if name in SEMANTIC_COLORS:
            sheet=sheet.replace(SEMANTIC_COLORS[name],value)
    def rgb(hexcode):
        return ', '.join(str(v) for v in QColor(hexcode).getRgb()[:3])
    for old,new in [('0, 200, 224',ink),('255, 184, 0',ink),('3, 10, 17',dark),('8, 20, 31',surface),
                    ('7, 17, 29',surface),('52, 88, 106',line),('5, 14, 23',dark),
                    ('5, 13, 22',dark),('22, 74, 87',line),('4, 11, 18',dark)]:
        sheet=sheet.replace('rgba('+old+',','rgba('+rgb(new)+',')
    dialog.setStyleSheet(sheet)
    dialog.setProperty('orbitFaction',race)
    return dark


def theme_update(dialog):
    """One local palette for the offer, in-app transfer, mod update and handoff."""
    from wardrobe import color_set
    store=QSettings(str(config.CONFIG_DIR/'orbit.ini'),QSettings.Format.IniFormat)
    owner=dialog.parentWidget()
    race=getattr(owner,'empire',None)
    if race not in PALETTES:
        race=selected(store)
    c=color_set(race)
    dark,base,card,line,ink,muted=(c[k] for k in ('deep','bg','card','border','ink','muted'))
    name=dialog.objectName()
    palette(dialog,race)
    dialog.setProperty("ownPalette",True)
    dialog.setStyleSheet(dialog.styleSheet()+f"""
        QDialog#{name} {{background:{dark}; border:1px solid {line}; border-radius:0;}}
        QDialog#{name} QLabel#dialogEyebrow, QDialog#{name} QLabel#updateTitle,
        QDialog#{name} QLabel#versionArrow, QDialog#{name} QLabel#phaseDivider,
        QDialog#{name} QLabel#heroState {{ color:{ink}; }}
        QDialog#{name} QLabel#channelBadge, QDialog#{name} QLabel#availableVersion,
        QDialog#{name} QLabel#currentVersion {{color:{ink};background:{base};border:1px solid {line};}}
        QDialog#{name} QLabel#heroDetail, QDialog#{name} QLabel#versionCaption {{color:#eef2f4;}}
        QDialog#{name} QTextEdit, QDialog#{name} QPlainTextEdit {{background:{base};color:#e2e4e6;
            border:1px solid {line};selection-background-color:{line};}}
        QDialog#{name} QProgressBar {{background:{dark};color:#f5f5f5;border:1px solid {line};}}
        QDialog#{name} QProgressBar::chunk {{background:{ink};}}
        QDialog#{name} QProgressBar[state="error"]::chunk {{background:#e04f4f;}}
        QDialog#{name} QPushButton#installUpdateAction {{color:#080b0f;background:{ink};border:1px solid {ink};}}
        QDialog#{name} QPushButton#installUpdateAction:hover {{background:#f3f5fa;}}
        QDialog#{name} QPushButton#installUpdateAction:focus {{border:2px solid white;}}
        QDialog#{name} QPushButton[class="secondary"] {{background:{card};border:1px solid {line};color:#f2f3f5;}}
        QDialog#{name} QPushButton[class="secondary"]:hover, QDialog#{name} QPushButton[class="ghost"]:hover
            {{background:{line};border:1px solid {ink};}}
    """)
    phases=dialog.findChild(QFrame,'updatePhases')
    if phases:
        phases.setStyleSheet(f"""
            QFrame#updatePhases {{background:{base}; border:1px solid {line};border-radius:8px;}}
            QFrame#updatePhase {{background:{dark};border:1px solid transparent;border-radius:4px;}}
            QFrame#updatePhase QLabel {{color:{muted};background:transparent;}}
            QFrame#updatePhase[phaseState="active"] {{background:{line};border-color:{ink};}}
            QFrame#updatePhase[phaseState="active"] QLabel {{color:#ffffff;}}
            QFrame#updatePhase[phaseState="complete"] {{background:{card};border-color:{line};}}
            QFrame#updatePhase[phaseState="complete"] QLabel {{color:{ink};}}
            QFrame#updatePhase[phaseState="error"] {{background:#371a1e;border-color:#de6f6f;}}
            QFrame#updatePhase[phaseState="error"] QLabel {{color:#ffb5af;}}
            QLabel#phaseDivider {{color:{ink};}}
        """)
    banner=getattr(dialog,'hero_banner',None)
    if banner is None:
        return
    dialog.layout().activate()
    target=banner.size()
    art=header(race,False).scaled(target,Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation)
    art=art.copy((art.width()-target.width())//2,(art.height()-target.height())//2,target.width(),target.height())
    p=QPainter(art)
    fade=QLinearGradient(0,0,art.width(),0)
    stops=((0,220),(.44,132),(.76,90),(1,180)) if name=="updateAvailableDialog" else ((0,243),(.34,190),(.75,18),(1,138))
    for x,a in stops:
        shade=QColor(dark)
        shade.setAlpha(a)
        fade.setColorAt(x,shade)
    p.fillRect(art.rect(),fade)
    p.end()
    banner.setPixmap(art)

def decorate(dialog,cfg):
    # The staged process owns its own top-level surface. It must not steal focus.
    dialog.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    store=QSettings(str(config.CONFIG_DIR/'orbit.ini'),QSettings.Format.IniFormat)
    race=selected(store)
    dialog.setProperty("orbitFaction",race)
    bar=dialog.progress_bar
    # Percentages in a filled pale-gold progress bar are almost invisible.
    bar.setTextVisible(False)
    percent=Percent(dialog.status_panel)
    percent.setObjectName('orbitPercent')
    percent.setStyleSheet('font-size:13px; font-weight:600; color:'+PALETTES[race][0]+';')
    dialog.status_panel.layout().itemAt(0).layout().insertWidget(3,percent)
    bar.installEventFilter(percent)
    dialog.orbit_percent=percent
    for phase in dialog.findChildren(QLabel,'phaseLabel'):
        phase.setMinimumWidth(phase.sizeHint().width())
    dialog.layout().activate()
    width=min(dialog.screen().availableGeometry().width()-28,max(dialog.width(),dialog.layout().minimumSize().width()+12))
    dialog.setFixedSize(width,max(dialog.height(),dialog.layout().minimumSize().height()+10))
    dialog.layout().activate()
    banner=dialog.hero_banner
    logo=dialog.findChild(QLabel,'updateLogo')
    if logo:logo.setToolTip('EveJS')
    visible=store.value('lyra/mascot',True,type=bool)
    if visible:
        banner.layout().setContentsMargins(16,12,108,12)
        detail=banner.findChild(QLabel,'heroDetail')
        if detail:detail.setWordWrap(True)
    if visible:
        moving=store.value('lyra/motion',True,type=bool) and not store.value('reduced',not cfg.get('animations_enabled',True),type=bool)
        dialog.orbit_companion=Companion(banner,race,moving)
        dialog.orbit_companion.show()
