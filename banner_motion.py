"""Move the chooser's foreground into the actual Home artwork and back."""
from math import cos, radians, sin

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap

import empires


def crop_hull(pix, bounds):
    """Keep the original canvas registration on the cached transparent cutout."""
    box = bounds.adjusted(-4, -4, 4, 4)
    cropped = pix.copy(box)
    offset = QRectF(box).center() - QRectF(pix.rect()).center()
    cropped.registration = (offset / pix.width(), cropped.width() / pix.width())
    return cropped


def _placement(race, station, pix):
    # First finished plate of each track, in the 20 x 9 composition coordinates
    # from Stills/compose.py. Qt's y axis and rotation run clockwise.
    if not station:
        x, y, width, roll = 13.89, 4.31, 9.8, -7.
    elif race in ('Amarr', 'Gallente'):
        x, y, width, roll = 14.4, 4.35, 10.06, 0.
    else:
        x, y, width, roll = 14.5, 4.08, 8.48, -1.
    offset, fraction = pix.registration
    dx, dy = offset.x() * width, offset.y() * width
    c, s = cos(radians(roll)), sin(radians(roll))
    center = QPointF(x + c*dx - s*dy, y + s*dx + c*dy)
    return center / 20, width * fraction / 20, roll


def _mix(a, b, t):
    return a + (b - a) * t


class BannerMotion:
    """One reversible shot. The caller owns the timer and the live UI beneath."""
    def __init__(self, split, deck, hull):
        self.split, self.deck = split, deck
        self.side = int(split.picked)
        self.hero = hull(split.cast[self.side])
        self.anchor, self.fraction, self.roll = _placement(split.race, self.side, self.hero)
        # Use the same unreadable-plate fallback as Home. With an entirely
        # missing track the cutout recedes into the themed night sky.
        index = empires.frame_index(split.race, self.side, 0)
        self.master = (self.hero if index is None else
                       empires.still(empires.keys(split.race, self.side)[index]))
        self._key = None
        self._layer = None

    def _still(self, size, expanded):
        # Cache just one end of the move at a time. Never grab a widget or
        # resample the Home UI. The title and controls belong to the live deck.
        split = self.split
        ratio = split.devicePixelRatioF()
        key = expanded, size, ratio
        if self._key != key:
            if not expanded:
                # The usual case is a direct handoff to an existing plate.
                home_key = (split.race, self.side, 0, size.width(), size.height(), ratio)
                if self.deck._plate_key == home_key:
                    self._key, self._layer = key, self.deck._plate
                    return self._layer
            pix = QPixmap(max(1, round(size.width()*ratio)), max(1, round(size.height()*ratio)))
            pix.setDevicePixelRatio(ratio)
            pix.fill(QColor('#080b0f'))
            p = QPainter(pix)
            try:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                if expanded:
                    mid = 0 if self.side else split.width()
                    split.half(p, self.side, mid, 0, split.height())
                else:
                    empires.draw(p, QRectF(QPointF(), size), split.race, self.side)
            finally:
                p.end()
            self._key, self._layer = key, pix
        return self._layer

    def paint(self, p, dock):
        """dock runs from 0 (expanded chooser) to 1 (uncovered Home)."""
        split, deck = self.split, self.deck
        if dock >= 1 or split.reduced:
            return
        # Measure in shell coordinates every frame, including after layout,
        # resize or a change of monitor. Neither widget is the other's parent.
        origin = deck.mapTo(split.shell, QPoint()) - split.mapTo(split.shell, QPoint())
        band = deck.strip_y if deck.lab else deck.rail
        home = QRectF(origin.x(), origin.y(), deck.width(), band)
        full = QRectF(split.rect())
        if home.isEmpty() or full.isEmpty():
            return
        p.save()
        try:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            # At rest the live carousel may have advanced to a different
            # picture. Let it take over here without ever resetting its timer.
            if dock >= .82:
                p.setOpacity(empires.ease((1 - dock) / .18))
                p.drawPixmap(home.topLeft(), self._still(home.size(), False))
                return

            t = empires.ease(dock / .82)
            port = QRectF(_mix(full.topLeft(), home.topLeft(), t),
                          _mix(full.bottomRight(), home.bottomRight(), t))
            p.fillRect(full, QColor(4, 8, 13, round(165 * (1 - empires.ease(dock / .74)))))
            p.setClipRect(port, Qt.ClipOperation.IntersectClip)
            p.translate(port.topLeft())
            view = QRectF(QPointF(), port.size())

            # Match the end pose of Split.subject. Move the transparent
            # foreground independently, using uniform scale, never a stretched
            # screenshot. Settle the idle roll before the two images overlap.
            w, h = full.width(), full.height()
            pix = self.hero
            start = QPointF(w*.64, h*.415 + 3*sin(split.time*.54 + self.side))
            span = min(w, h*.60*pix.width()/pix.height())
            tilt = (0 if self.side else -7) + .55*sin(split.time*.27 + self.side)
            roll = _mix(tilt, self.roll, empires.ease(dock/.32))
            end = empires._frame(home.width(), home.height(), self.master, .695, 1.10)
            center = _mix(start, end.topLeft() + self.anchor*end.width(), t)
            width = _mix(span, end.width()*self.fraction, t)
            height = width*pix.height()/pix.width()
            blend = empires.ease((dock - .19)/.44)
            if blend > 0:
                # Keep the ship in the WebP directly behind its cutout.
                scale = width / self.fraction
                frame = QRectF(center - self.anchor*scale, end.size()*(scale/end.width()))
                empires.draw(p, view, split.race, self.side, frame=frame)
            if blend < 1:
                sky = self._still(full.size(), True)
                scale = max(view.width()/w, view.height()/h)
                p.setOpacity(1 - blend)
                p.drawPixmap(QRectF(0, 0, w*scale, h*scale), sky, QRectF(sky.rect()))
            if dock < .77:
                p.setOpacity(empires.ease((.77 - dock)/.3))
                p.translate(center)
                p.rotate(roll)
                p.drawPixmap(QRectF(-width/2, -height/2, width, height), pix, QRectF(pix.rect()))
        finally:
            p.restore()

