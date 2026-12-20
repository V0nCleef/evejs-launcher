"""A lightweight assembly-dock animation for the LU world updater."""
from __future__ import annotations

import math
import random
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF, QRadialGradient
from PyQt6.QtWidgets import QWidget

from src.ui.visible_motion import VisibleMotion


class UpdateDock(QWidget):
    COLORS = {"idle": "#2ca2bc", "busy": "#14d9f1", "ready": "#5bdcf1",
              "done": "#71edb9", "error": "#f68772"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(266, 122)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        randomizer = random.Random(261115)
        self._stars = tuple((randomizer.uniform(-131, 131), randomizer.uniform(-59, 59),
                             randomizer.randint(35, 140)) for _ in range(67))
        self._state = "idle"
        self._since = time.monotonic()
        self._frame = QTimer(self)
        self._frame.setInterval(40)
        self._frame.timeout.connect(self.update)
        self._gate = VisibleMotion(self, self._sync_motion)

    def set_state(self, state):
        if state == self._state:
            return
        self._state = state
        self._since = time.monotonic()
        self._gate.sync()
        self.update()

    def _sync_motion(self, allowed):
        if allowed and self._state == "busy":
            self._frame.start()
        else:
            self._frame.stop()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        accent = QColor(self.COLORS[self._state])
        elapsed = time.monotonic() - self._since if self._frame.isActive() else 0
        pulse = (1 + math.sin(elapsed * 3.0)) / 2

        def edge(shade, alpha, width=1):
            color = QColor(shade)
            color.setAlpha(alpha)
            painter.setPen(QPen(color, width))

        def diamond(x, y, half_width, half_height, fill):
            painter.setBrush(QColor(fill))
            painter.drawPolygon(QPolygonF([QPointF(x - half_width, y), QPointF(x, y - half_height),
                                           QPointF(x + half_width, y), QPointF(x, y + half_height)]))

        glow = QLinearGradient(-125, -60, 120, 60)
        glow.setColorAt(0, QColor(5, 15, 22, 0))
        glow.setColorAt(.65, QColor(20, 76, 94, 60))
        glow.setColorAt(1, QColor(7, 21, 32, 0))
        painter.fillRect(QRectF(-133, -61, 266, 122), glow)
        halo = QRadialGradient(7, 18, 91)
        illuminated = QColor(accent)
        illuminated.setAlpha(42 + int(pulse * 20))
        halo.setColorAt(0, illuminated)
        illuminated.setAlpha(0)
        halo.setColorAt(1, illuminated)
        painter.fillRect(QRectF(-133, -61, 266, 122), halo)
        for x, y, brightness in self._stars:
            edge("#cdf4ff", brightness)
            painter.drawPoint(QPointF(x, y))

        for y, alpha in ((37, 55), (32, 115)):
            edge(accent, alpha)
            diamond(7, y, 97, 24, "#101d26")
        edge(accent, 83)
        for offset in (-1, 1):
            x = 7 + 68 * offset
            painter.drawLine(QPointF(x, 27), QPointF(x, -13))
            painter.drawLine(QPointF(x, -13), QPointF(7 + 36 * offset, -31))
            edge(accent, 135)
            diamond(x, 25, 16, 5, "#112b36")

        # The three plates float from their separate positions into the dock.
        for index in range(3):
            y = 25 - index * (12 + pulse * 3)
            width = 36 - 4 * index
            edge(accent, 105 + index * 41, 1.25)
            diamond(7, y + 4, width, 9, "#102833")
            edge(accent, 86 + index * 35)
            diamond(7, y, width, 9, "#19363e")
            edge(accent, 170)
            painter.drawLine(QPointF(0, y + 5), QPointF(14, y + 5))
        edge(accent, 60 + int(pulse * 92))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(-8, -42, 30, 15))

        if self._frame.isActive():
            for index in range(6):
                position = (elapsed * 0.38 + index / 6) % 1
                x = -83 + 180 * position
                y = 32 + 22 * (1 - abs(position - .5) * 2)
                edge(accent, int(210 * math.sin(position * math.pi)), 2)
                painter.drawLine(QPointF(x - 4, y - 1), QPointF(x, y))