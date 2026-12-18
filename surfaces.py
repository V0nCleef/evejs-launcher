"""Adapt the stock launcher's fixed surface colors to the active Orbit palette."""
import re
from PyQt6.QtCore import QEvent, QObject, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPixmap, QPen
from PyQt6.QtWidgets import QApplication, QWidget
import empires
from src.widgets.character_card import HamburgerButton
from src.widgets.new_character_card import _PlusGlyph

# Keep the original alpha at each use, including focus and hover. In particular,
# don't treat arbitrary shades of cyan (portraits, status indicators) as UI.
_FIXED = {
    'deep':'05080d 050b14 07101b 06131d 02070c 030a11 040c14 050e17 08111d 071019',
    'bg':'0b1017 07111d 070f1a 0b1725 08141f 091724 07141f 0a1620 0b151f 041520 0a121e',
    'card':'131a23 0d1d2b 132331 081824 101f30 0a1c29 0a1f2c 0a1b27 0d1f2c 05111c 101f2e',
    'border':'1e2a38 263747 34586a 4b687a 324d63 264554 264052',
    'soft':'164a57 153746 081f2b 122736 00718b',
    'ink':'00c8e0 00e5ff 00dfff 00d4ff 00d9ed 63ddff aee7ef',
    'dim':'0099b8',
}
_ROLES = {'#'+color:key for key,colors in _FIXED.items() for color in colors.split()}
_LITERAL = re.compile(r'#[a-fA-F0-9]{6}\b|rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([.\d]+%?)\s*\)',re.I)

class FactionSurfaces(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.scene = window._characters_page.signal_background
        self.cache = QPixmap()
        self.busy = False
        self.colors = {}
        self.roles = {}
        self.stack = window._stack
        window._watch_ui(self, QEvent.Type.Paint, QEvent.Type.Polish, QEvent.Type.StyleChange)

    def set_palette(self, colors):
        self.cache = QPixmap()
        self.roles = _ROLES.copy()
        for key in (*_FIXED,'muted'):
            if key in self.colors:
                self.roles[self.colors[key].lower()] = key
        self.colors = colors
        self.scene.update()

    def convert(self, sheet):
        def replace(m):
            if not m[1]:
                role = self.roles.get(m[0].lower())
                return self.colors[role] if role else m[0]
            key = '#%02x%02x%02x' % (int(m[1]), int(m[2]), int(m[3]))
            role = self.roles.get(key)
            if not role:
                return m[0]
            r,g,b,_ = QColor(self.colors[role]).getRgb()
            return f'rgba({r}, {g}, {b}, {m[4]})'
        return _LITERAL.sub(replace, sheet).replace('}}QPushButton:hover','} QPushButton:hover')

    def refresh(self, widget):
        sheet = widget.styleSheet()
        if not sheet or widget.property('ownPalette'):
            return
        updated = self.convert(sheet)
        if sheet != updated:
            self.busy = True
            try:
                widget.setStyleSheet(updated)
            finally:
                self.busy = False

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.Paint and self.colors:
            if obj is self.scene:
                self.paint_scene()
                return True
            if isinstance(obj, (HamburgerButton, _PlusGlyph)) and obj.window() is self.window:
                self.paint_control(obj)
                return True
        if kind in (QEvent.Type.Polish, QEvent.Type.StyleChange) and self.colors and not self.busy:
            # Newly populated rows and the card's hover handler install fresh local QSS.
            if isinstance(obj, QWidget) and obj.styleSheet() and obj.window() is self.window and self.stack.isAncestorOf(obj):
                self.refresh(obj)
        return False

    def paint_control(self, obj):
        c = self.colors
        p = QPainter(obj)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if isinstance(obj, HamburgerButton):
            lit = obj.hasFocus() or obj.underMouse()
            p.setPen(QPen(QColor(c['ink'] if lit else c['border']), 1))
            p.setBrush(QColor(c['soft'] if lit else c['card']))
            p.drawRoundedRect(obj.rect().adjusted(1,1,-1,-1),4,4)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor('#ffffff' if lit else c['muted']))
            for x in (9,14,19):
                p.drawEllipse(x-1,13,2,2)
        else:
            active = obj._available and obj.isEnabled()
            ink = QColor(c['ink'] if active else c['muted'])
            p.setPen(QPen(QColor(c['border']),1))
            p.setBrush(QColor(c['bg']))
            p.drawEllipse(7,7,74,74)
            p.drawEllipse(15,15,58,58)
            p.setPen(QPen(ink,2))
            p.drawLine(44,27,44,61)
            p.drawLine(27,44,61,44)
            p.setPen(QPen(ink,1))
            for a,b in ((3,10),(78,85)):
                p.drawLine(44,a,44,b)
                p.drawLine(a,44,b,44)
        p.end()

    def paint_scene(self):
        scene = self.scene
        dpr = scene.devicePixelRatioF()
        size = scene.size() * dpr
        if self.cache.size() != size or self.cache.devicePixelRatioF() != dpr:
            self.cache = QPixmap(size)
            self.cache.setDevicePixelRatio(dpr)
            brush = QPainter(self.cache)
            try:
                area = QRectF(scene.rect())
                empires.draw(brush, area, self.window.empire, self.window.special, 1, center=.795, zoom=.94)
                veil = QLinearGradient(0,0,area.width(),0)
                for stop,alpha in ((0,244),(.44,213),(.76,135),(1,97)):
                    veil.setColorAt(stop,empires.alpha(self.colors['deep'],alpha))
                brush.fillRect(area,veil)
            finally:
                brush.end()
        p = QPainter(scene)
        p.drawPixmap(0,0,self.cache)
        p.end()
