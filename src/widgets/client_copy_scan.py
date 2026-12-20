"""Directional scanner for the verified phases of an EVE client copy."""
from math import cos, radians, sin
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, QTimer, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from src.core.client_copy import ClientCopyStage
from src.i18n import translate_ui_phrase
from src.ui.visible_motion import VisibleMotion


_CONTACTS = (
    ("Source client", "Checked", 121, .62, ClientCopyStage.FILES),
    ("TQ files", "Copied", 37, .74, ClientCopyStage.ASSETS),
    ("Shared game assets", "Linked", 243, .54, ClientCopyStage.VERIFY),
    ("Copy verification", "Verified", 314, .84, ClientCopyStage.READY),
)


def _tint(hex_color, alpha):
    color = QColor(hex_color)
    color.setAlpha(round(alpha))
    return color


def _label(text, color):
    label = QLabel(translate_ui_phrase(text))
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setStyleSheet(f"background:transparent; color:{color};")
    return label


class _ScanScope(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setMinimumSize(205, 177)
        self.stage = ClientCopyStage.SOURCE
        self.heading = 29.0
        self._space = QPixmap(str(Path(__file__).resolve().parents[2] / "assets/hero/hero_nebula.png"))

    @staticmethod
    def _polar(center, radius, angle):
        angle = radians(angle)
        return center + QPointF(radius * cos(angle), -radius * sin(angle))

    def paintEvent(self, event):
        paint = QPainter(self)
        paint.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint.fillRect(self.rect(), QColor("#06131c"))
        if not self._space.isNull():
            paint.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            paint.drawPixmap(QRectF(self.rect()), self._space, QRectF(self._space.rect()))
            paint.fillRect(self.rect(), QColor(5, 20, 28, 118))

        center = QPointF(self.width() * .5, self.height() * .5)
        radius = min(self.width(), self.height()) * .431
        bounds = QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius)
        ready = self.stage == ClientCopyStage.READY
        accent = "#89f3ce" if ready else "#6ae8fe"
        paint.setPen(QPen(_tint(accent, 52), 1))
        for end in (0, 90, 180, 270):
            paint.drawLine(center, self._polar(center, radius, end))
        paint.setBrush(Qt.BrushStyle.NoBrush)
        for scale in (.25, .50, .75, 1):
            paint.setPen(QPen(_tint(accent, 119 if scale == 1 else 57), 1))
            paint.drawEllipse(center, radius * scale, radius * scale)
        for angle in range(0, 360, 5):
            major = angle % 30 == 0
            paint.setPen(QPen(_tint(accent, 104 if major else 35), 1))
            paint.drawLine(self._polar(center, radius * (.92 if major else .967), angle),
                           self._polar(center, radius * 1.027, angle))

        if not ready:
            paint.setPen(Qt.PenStyle.NoPen)
            step = 60 / 16
            for index in range(16):
                sweep = QPainterPath(center)
                sweep.arcTo(bounds, self.heading + index * step, step + .25)
                sweep.closeSubpath()
                paint.fillPath(sweep, _tint("#37b8c3", 83 * (1 - index / 16) ** 2))
            paint.setPen(QPen(_tint("#88fafa", 218), 1.2))
            paint.drawLine(center, self._polar(center, radius, self.heading))
        for _, _, angle, range_ratio, threshold in _CONTACTS:
            contact = self._polar(center, radius * range_ratio, angle)
            located = self.stage >= threshold
            color = "#92ffd5" if located else "#638a9c"
            if located:
                glow = QRadialGradient(contact, 15)
                glow.setColorAt(0, _tint(color, 128))
                glow.setColorAt(1, _tint(color, 0))
                paint.setBrush(glow)
                paint.setPen(Qt.PenStyle.NoPen)
                paint.drawEllipse(contact, 15, 15)
            paint.setBrush(_tint(color, 215 if located else 30))
            paint.setPen(QPen(_tint(color, 250 if located else 97), 1))
            paint.drawPolygon(QPolygonF([
                contact + QPointF(0, -4.5), contact + QPointF(4.5, 0),
                contact + QPointF(0, 4.5), contact + QPointF(-4.5, 0),
            ]))
        paint.setPen(QPen(_tint(accent, 215), 1))
        paint.setBrush(Qt.BrushStyle.NoBrush)
        paint.drawEllipse(center, 5, 5)
        for angle in (0, 90, 180, 270):
            paint.drawLine(self._polar(center, 5, angle), self._polar(center, 9, angle))
        paint.end()


class ClientCopyScan(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self._running = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        scanner = QFrame()
        scanner.setProperty("class", "signalInstrument")
        scope = QVBoxLayout(scanner)
        scope.setContentsMargins(9, 8, 9, 9)
        caption = QHBoxLayout()
        caption.addWidget(_label("D-SCAN", "#8aeeff"))
        caption.addStretch()
        caption.addWidget(_label("60°", "#b9d6e1"))
        scope.addLayout(caption)
        self._scope = _ScanScope(scanner)
        scope.addWidget(self._scope)
        layout.addWidget(scanner, 6)

        contacts = QFrame()
        contacts.setProperty("class", "signalInstrument")
        rows = QVBoxLayout(contacts)
        rows.setContentsMargins(12, 8, 12, 9)
        rows.addWidget(_label("Scan contacts", "#8aeeff"))
        self._rows = []
        for name, state, _, _, threshold in _CONTACTS:
            divider = QFrame()
            divider.setFixedHeight(1)
            divider.setStyleSheet("background:#284459; border:0;")
            rows.addWidget(divider)
            row = QHBoxLayout()
            row.addWidget(_label(name, "#d9e6ee"), 1)
            value = _label("Pending", "#9cb0bd")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(value)
            rows.addLayout(row)
            self._rows.append((threshold, state, value))
        rows.addStretch()
        layout.addWidget(contacts, 5)
        self._timer = QTimer(self, interval=33)
        self._timer.timeout.connect(self._sweep)
        self._motion_gate = VisibleMotion(self, self._set_motion)

    def begin(self):
        self._running = True
        self.update_progress(ClientCopyStage.SOURCE, 0, 0)
        self.show()
        self._motion_gate.sync()

    def update_progress(self, stage, copied, total):
        self._scope.stage = stage
        for threshold, done, label in self._rows:
            completed = stage >= threshold
            status = translate_ui_phrase(done if completed else "Pending")
            if threshold == ClientCopyStage.ASSETS and stage == ClientCopyStage.FILES and total:
                status = f"{copied} / {total}"
            if status != label.text():
                label.setText(status)
                color = "#91f2c7" if completed else "#9cb0bd"
                label.setStyleSheet(f"background:transparent; color:{color};")
        self._scope.update()

    def finish(self, succeeded):
        self._running = False
        self._timer.stop()
        if succeeded:
            self.update_progress(ClientCopyStage.READY, 0, 0)
        else:
            for threshold, _, label in self._rows:
                if self._scope.stage < threshold:
                    label.setText(translate_ui_phrase("Stopped"))
                    label.setStyleSheet("background:transparent; color:#ffb18a;")
                    break

    def _set_motion(self, allowed):
        if self._running and allowed:
            self._timer.start()
        else:
            self._timer.stop()

    def _sweep(self):
        self._scope.heading = (self._scope.heading - 4.4) % 360
        self._scope.update()
