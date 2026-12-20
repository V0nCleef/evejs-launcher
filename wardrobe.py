"""The interface palette and compact in-app appearance picker."""
from pathlib import Path
from surfaces import FactionSurfaces
from PyQt6.QtCore import Qt, QRectF, QSize
from PyQt6.QtGui import QIcon, QColor, QPainter, QPixmap, QFont, QPen, QPainterPath
from PyQt6.QtWidgets import (QApplication,QWidget,QLabel,QHBoxLayout,QVBoxLayout,
  QPushButton, QAbstractButton, QGroupBox, QFrame, QGridLayout)
from src import constants, theme

from empires import PALETTES,Choices
from orbit_i18n import tr

def mix(a,b,x):
    a,b=QColor(a),QColor(b)
    return QColor(*[round(i*(1-x)+j*x) for i,j in zip(a.getRgb()[:3],b.getRgb()[:3])]).name()

def color_set(race):
    ink,bg,border=PALETTES[race]
    return dict(ink=ink, bg=bg, border=border,deep=mix(bg,'#010407',.54),
        card=mix(bg,border,.30), muted=mix(ink,'#a4a4a4',.66),dim=mix(ink,bg,.32),
        soft=mix(ink,bg,.80))

def paint_ui(w):
    c=color_set(w.empire)
    w.orbit_accent=c['ink']
    w._mods_page.startup_scripts.script_divider.setStyleSheet("background:"+w.orbit_accent+";border:none;")
    orig=constants.COLORS
    if not hasattr(w,'_surfaces'):
        w._surfaces = FactionSurfaces(w)
    w._surfaces.set_palette(c)
    orig.update(void_black=c['deep'],deep_space=c['bg'],carbon=c['card'],steel=c['border'],
                teal=c['ink'],teal_dim=c['dim'],gold=c['ink'],bg=c['deep'],panel=c['bg'],
                card=c['card'],hover=c['border'])
    constants.SEMANTIC_COLORS.update(background=c['deep'],background_raised=c['bg'],surface=c['bg'],
        surface_elevated=c['card'],surface_hover=c['border'],border=c['border'],border_bright=c['muted'],
        accent=c['ink'],accent_dim=c['dim'],accent_soft=c['soft'])
    constants.STATUS_COLORS['ready']=c['ink']
    # Preserve the built-in behavior and semantic colors of errors, warnings and service state.
    for item in w._stack.findChildren(QWidget)+w._nav.findChildren(QWidget)+w._status_bar.findChildren(QWidget)+[w._nav,w._status_bar]:
        w._surfaces.refresh(item)
    fonts=dict(w.orbit_fonts)
    if 'Segoe UI' in w.orbit_families:fonts['body']='Segoe UI'
    qss=w._surfaces.convert(theme.build_qss(fonts))+"""
    QFrame[class="signalInstrument"] {background:@bg; border:1px solid @border;}
    QFrame[class="signalInstrument"]:hover {background:@card; border-color:@dim;}
    QFrame#orbitStartup {background:@bg; border:1px solid @border; border-radius:6px;}
    QFrame#orbitBar, QWidget#TitleBar { background:@deep; border-bottom:1px solid @border; }
    QPushButton[orbitAction="nav"], QPushButton[orbitAction="tool"] {
        background:transparent; color:#d5dde5; font-size:11px; font-weight:600;
        border:0px; border-bottom:2px solid transparent; padding:0px 8px; border-radius:0px; }
    QPushButton[orbitAction="tool"] {font-size:13px;font-weight:600;padding:0 3px;}
    QPushButton[orbitAction="nav"]:hover,QPushButton[orbitAction="tool"]:hover,
    QPushButton[orbitAction="nav"]:focus,QPushButton[orbitAction="tool"]:focus { color:#ffffff;background:@bg; }
    QPushButton[orbitAction="nav"]:checked {color:@ink; background:@card; border-bottom:2px solid @ink;}
    QPushButton[orbitAction="nav"]:disabled {color:#546477;}
    QGroupBox {font-weight:600; color:@ink; border-radius:6px; border:1px solid @border;
        margin-top:14px; padding:15px 12px 12px; background:@bg;}
    QGroupBox::title {subcontrol-origin:margin;left:12px;padding:0 6px;}
    QToolTip {color:#f3f6fa;background:@card;border:1px solid @muted; padding:5px;}
    QWidget#installationBar {background:@deep; border-top:1px solid @border;}
    QWidget#installationBar QComboBox {color:@ink;border:1px solid @dim;background:@card;}
    QLabel#orbitCap {color:@ink;font-size:11px;font-weight:600;letter-spacing:1.6px;background:transparent;}
    QLabel#orbitHint {color:#adbece;font-size:12px;background:transparent;}
    QDialog {background:@deep;}
    """
    for k,v in c.items():qss=qss.replace('@'+k,v)
    QApplication.instance().setStyleSheet(qss)
    w._title_bar.setStyleSheet('#TitleBar {background:'+c['deep']+';border-bottom:1px solid '+c['border']+';}')
    w._installation_bar.selector.setStyleSheet('color:'+c['ink']+'; border:1px solid '+c['dim']+';padding:4px 15px 4px 7px;')
    for index, button in w.routes.items():
        source = w._nav.nav_group.button(index).icon()
        icon = QIcon()
        for state, tint in ((QIcon.State.Off, '#d5dde5'),(QIcon.State.On,c['ink'])):
            pix = source.pixmap(32,32)
            if pix.isNull():
                continue
            painter = QPainter(pix)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            painter.fillRect(pix.rect(), QColor(tint))
            painter.end()
            icon.addPixmap(pix,QIcon.Mode.Normal,state)
        if not icon.isNull():
            button.setIcon(icon)
    w.deck.restyle('Orbit',c['ink'])
    w.picker.sync()
    if hasattr(w,'settings_views'):w.settings_views.refresh()
    w.audio_widget.sync()
    w.wordmark.update()
    w.sync_chrome()

class Picker(QFrame):
    def __init__(self,window):
        super().__init__()
        self.owner=window
        box=QVBoxLayout(self);box.setContentsMargins(0,1,0,6);box.setSpacing(12)
        top=QHBoxLayout();box.addLayout(top)
        title=QLabel("APPEARANCE");title.setObjectName("orbitCap");top.addWidget(title)
        top.addStretch()
        self.hint=QLabel();self.hint.setObjectName('orbitHint');top.addWidget(self.hint)
        self.home=QPushButton("View Home");self.home.clicked.connect(lambda:window.go_page(0));top.addWidget(self.home)
        self.empires=Choices(window.empire,window.set_empire,window.special)
        box.addWidget(self.empires)
        description = 'Applies to the interface and backgrounds.'
        if window.lab_mode and not window.classic_only:
            description = 'Applies to the interface and backgrounds in both editions.'
        text=QLabel(description);text.setObjectName('orbitHint');text.setWordWrap(True)
        box.addWidget(text)

    def sync(self):
        w=self.owner
        self.hint.setText(tr('{faction}    /    FACTION THEME', faction=w.empire.upper()))
        for button in self.empires.buttons.values():
            button.sync()
        self.empires.buttons[w.empire].setChecked(True)
