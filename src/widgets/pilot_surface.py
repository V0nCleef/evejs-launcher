"""Faction-aware hangar chrome. All visuals come from the installed launcher or current roster."""
from __future__ import annotations

import hashlib
from pathlib import Path
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QFrame, QSizePolicy, QWidget


def fleet(host):
    import empires
    prefs = getattr(host, "prefs", None)
    race = empires.selected(prefs) if prefs is not None else "Amarr"
    return race, empires.PALETTES[race][0]


def film(race):
    from .manager_art import SHIPS
    pic=QPixmap()
    if race in SHIPS:
        pic.loadFromData(SHIPS[race][1],"WEBP")
    return pic


def tint(hexcolor, alpha):
    c = QColor(hexcolor)
    c.setAlpha(alpha)
    return c


def title_line(p, title, rect, size, color):
    f = QFont(p.font())
    f.setWeight(QFont.Weight.DemiBold)
    for px in range(size, min(size, 12)-1, -1):
        f.setPixelSize(px)
        p.setFont(f)
        metrics = p.fontMetrics()
        if metrics.horizontalAdvance(title) <= rect.width():
            break
    if metrics.horizontalAdvance(title) > rect.width() and title.count(" · ") >= 2:
        kind, rest = title.split(" · ", 1)
        name, ver = rest.rsplit(" · ", 1)
        width = int(rect.width()) - metrics.horizontalAdvance(kind+" ·  · "+ver) - 2
        title = kind+" · "+metrics.elidedText(name, Qt.TextElideMode.ElideRight, max(0,width))+" · "+ver
    line(p,title,rect,px,color,QFont.Weight.DemiBold)


def line(p, text, rect, size, color, weight=QFont.Weight.Normal, right=False):
    f = QFont(p.font())
    f.setPixelSize(size)
    f.setWeight(weight)
    p.setFont(f)
    p.setPen(color)
    text = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(0, int(rect.width())))
    h = Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft
    p.drawText(rect, h | Qt.AlignmentFlag.AlignVCenter, text)


class Header(QWidget):
    """One named inventory, linked to the active launcher profile."""
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setObjectName("pilotDeck")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(144)
        self.race = ""
        self.accent = "#ffcd75"
        self.copy = ""
        self.title = ""
        self.meta = ""
        self.photo = QPixmap()

    def text(self):
        return self.copy

    def setText(self, text):
        self.copy = text
        self.setAccessibleName(text)
        entry = self.view.source()
        if entry:
            self.title, _, self.meta = text.rpartition("  ·  ")
            self.title, _, backend = self.title.rpartition("  ·  ")
            self.meta = backend+"  ·  "+self.meta
        else:
            self.title, self.meta = text, ""
        self.refresh_theme()
        self.update()

    def refresh_theme(self):
        race, accent = fleet(self.view.host())
        if self.race == race:
            return
        self.race, self.accent, self.photo = race, accent, film(race)
        self.view.setStyleSheet(self.view.base_style + """
          QFrame#pilotTile { background:transparent; border:none; }
          QPushButton#pilotName { font-size:14px; padding:0 2px; font-weight:600; }
          QPushButton#pilotName:hover, QPushButton#pilotStar:hover,
          QPushButton#pilotName:focus, QPushButton#pilotStar:focus { border-color:%s; }
          QPushButton#pilotStar:checked, QLabel#pilotBalance { color:%s; }
          QLabel#pilotBalance, QLabel#pilotCaption { font-size:12px; background:transparent; }
          QLabel#pilotCaption { color: #B5C4CD; }
          QSplitter::handle:horizontal { background:transparent; width:8px; }
          QPlainTextEdit { background:rgba(5,10,16,166); border:1px solid rgba(132,150,166,60); }
          QLabel#pilotIdentity { font-size:15px; font-weight:600; color:%s; }
        """ % (accent, accent, accent))
        if hasattr(self.view, "destinations"):
            for target in self.view.destinations.buttons:
                target.update()
        self.view.update()
        for tile in self.view.tiles.values():
            tile.update()
        self.update()

    def paintEvent(self,event):
        from .inventory_board import draw_deck
        draw_deck(self)


def value(n):
    if n is None:
        return "—"
    for unit, cut in (("T",10**12),("B",10**9),("M",10**6),("K",10**3)):
        if n >= cut:
            return ("%0.1f" % (int(n*10//cut)/10)).removesuffix(".0") + unit
    return f"{n:,.0f}"


class Card(QFrame):
    def __init__(self, view, pilot):
        super().__init__()
        self.deck = view.world
        self.key = pilot.identity
        self.photo = view.photos.get(self.key)
        self.initials = "".join(s[0] for s in pilot.name.split()[:2]).upper()
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def paintEvent(self,event):
        from .compact_pilots import portrait
        p=QPainter(self)
        try:
            row=self.row
            accent='#ff9184' if self.property('attention') else self.deck.accent
            portrait(p,self.rect(),self.photo,row.name,row.isk,row.points,accent,
                     picked=bool(self.property('picked')),focus=self.underMouse() or self.hasFocus())
        finally:p.end()
