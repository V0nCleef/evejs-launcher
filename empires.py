"""Orbit faction themes and packaged, pre-rendered scene plates."""
from functools import lru_cache
from pathlib import Path
import re

from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import QPixmap, QPainter, QColor, QPen, QFont, QLinearGradient
from PyQt6.QtWidgets import QAbstractButton, QHBoxLayout, QButtonGroup, QWidget
from orbit_i18n import tr

PALETTES={
    'Amarr':('#ffcd75','#19160f','#594528'),
    'Caldari':('#74bdff','#071626','#21496c'),
    'Gallente':('#71e0b9','#071c1b','#1d5147'),
    'Minmatar':('#ff916e','#211210','#63342d')}
RACES=tuple(PALETTES)
ROOT = Path(__file__).with_name('art') / 'scenes'


def _catalog():
    pattern = re.compile(r'(' + '|'.join(RACES) + r')-ship-[0-9]{2}[.]webp')
    try:
        return {p.name: p for p in sorted(ROOT.glob('*.webp'))
                if pattern.fullmatch(p.name) and not p.is_symlink() and p.is_file()}
    except OSError:
        return {}


INDEX = _catalog()


def selected(store):
    choice = store.value('empire', 'Amarr')
    return choice if choice in RACES else 'Amarr'


def ease(amount):
    t = max(0., min(1., amount))
    return t * t * (3 - 2 * t)


@lru_cache(maxsize=8)
def keys(race, reserved):
    if reserved:return ()
    prefix = race + '-ship-'
    return tuple(k for k in INDEX if k.startswith(prefix))


@lru_cache(maxsize=4)
def still(key):
    path = INDEX.get(key)
    return QPixmap(str(path), 'WEBP') if path else QPixmap()


def frame_index(race, reserved, start):
    """Skip unreadable frames within this faction and edition only."""
    track = keys(race, reserved)
    for offset in range(len(track)):
        index = (start + offset) % len(track)
        if not still(track[index]).isNull():
            return index
    return None


def name(key):
    if key not in INDEX:
        return ''
    race, kind, _ = key.split('-')
    return tr('{faction} ship', faction=race)


def alpha(ink, a):
    c = QColor(ink)
    c.setAlpha(a)
    return c


def _frame(w, h, img, center, zoom):
    # The subject occupies x=.455-.935, y=.07-.89 in every master.
    # Preserve its silhouette even if that means extending the night sky.
    iw, ih = img.width(), img.height()
    compact = center < .66
    scale = min(w * (1.93 if compact else 1.03) / iw, h * min(zoom, 1.10) / ih)
    width, height = iw * scale, ih * scale
    x = center * w - .695 * width
    y = (.46 if compact else .48) * h - .48 * height
    if compact and width >= w:
        x = max(w - width, min(x, 0.))
    return QRectF(x, y, width, height)


def _feather(p, frame, rect, sky):
    # Dissolve only exposed seams. Keep the hero and the original aspect ratio.
    x, y, w, h = frame.getRect()
    edges = ((x > 0, x, y, x + .24*w, y),
             (x + w < rect.width(), x + w, y, x + .94*w, y),
             (y > 0, x, y, x, y + .065*h),
             (y + h < rect.height(), x, y + h, x, y + .90*h))
    for visible, x0, y0, x1, y1 in edges:
        if visible:
            fade = QLinearGradient(x0, y0, x1, y1)
            fade.setColorAt(0, sky)
            fade.setColorAt(1, alpha(sky, 0))
            p.fillRect(frame, fade)


def draw(p, rect, race, reserved=False, index=0, center=.695, zoom=1.1, *, frame=None):
    """Draw a scene, optionally at a moving frame relative to the viewport."""
    current = frame_index(race, reserved, index)
    sky = QColor(PALETTES[race][1]).darker(212)
    p.fillRect(rect, sky)
    if current is None or rect.isEmpty():
        return ''
    key = keys(race, reserved)[current]
    img = still(key)
    p.save()
    try:
        p.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        p.translate(rect.topLeft())
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w, h = rect.width(), rect.height()
        if frame is None:
            frame = _frame(w, h, img, center, zoom)
        p.drawPixmap(frame, img, QRectF(img.rect()))
        _feather(p, frame, rect, sky)
        if center >= .66:
            shade = QLinearGradient(0, 0, w * .57, 0)
            shade.setColorAt(0., alpha(sky, 195))
            shade.setColorAt(.65, alpha(sky, 144))
            shade.setColorAt(1., alpha(sky, 0))
            p.fillRect(QRectF(0, 0, w, h), shade)
    finally:
        p.restore()
    return key


@lru_cache(maxsize=4)
def header(race, reserved):
    art = QPixmap(924, 310)
    p = QPainter(art)
    try:
        draw(p, QRectF(art.rect()), race, reserved)
    finally:
        p.end()
    return art


class Choice(QAbstractButton):
    def __init__(self,race,reserved):
        super().__init__()
        self.race=race;self.reserved=reserved
        self.setText(race)
        self.sync()
        self.setCheckable(True)
        self.setFixedHeight(128);self.setMinimumWidth(128)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    def sync(self):
        self.setAccessibleName(tr('{faction} interface and backgrounds', faction=self.race))
    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r=QRectF(self.rect());h=r.height();w=r.width()
        selected=self.isChecked()
        ink=QColor(PALETTES[self.race][0])
        draw(p,r,self.race,self.reserved,center=.53,zoom=1.19)
        g=QLinearGradient(0,52,0,h)
        g.setColorAt(0,alpha('#03070a',0));g.setColorAt(1,alpha('#03070a',252))
        p.fillRect(r,g)
        p.setPen(ink);font=QFont(self.font());font.setPixelSize(16);font.setBold(True);p.setFont(font)
        p.drawText(13,111,self.text())
        if selected:
            p.setBrush(ink);p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(w-20,20),10,10)
            p.setPen(QPen(QColor('#101419'),2))
            p.drawLine(QPointF(w-25,20),QPointF(w-21,24));p.drawLine(QPointF(w-21,24),QPointF(w-15,16))
        p.fillRect(QRectF(0,h-4,w,4),ink if selected else alpha(ink,112))
        p.setPen(QPen(ink if selected or self.underMouse() else QColor('#fff') if self.hasFocus() else QColor('#314051'),2 if selected or self.hasFocus() else 1))
        p.setBrush(Qt.BrushStyle.NoBrush);p.drawRect(r.adjusted(1,1,-1,-1))

class Choices(QWidget):
    def __init__(self,current,callback,reserved=False):
        super().__init__()
        row=QHBoxLayout(self);row.setContentsMargins(0,0,0,0);row.setSpacing(10)
        self.buttons={}
        self.group=QButtonGroup(self)
        for race in RACES:
            b=Choice(race,reserved);self.group.addButton(b)
            b.setChecked(current==race)
            b.clicked.connect(lambda _,key=race:callback(key))
            self.buttons[race]=b
            row.addWidget(b,1)
