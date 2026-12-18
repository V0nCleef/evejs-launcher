"""Click to preview a faction. Confirm with one uninterrupted left hold or Use."""
from time import monotonic
from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPen
from PyQt6.QtWidgets import QApplication
from empires import PALETTES, RACES

HINT = {
    "en": "Click to preview. Hold the left mouse button to confirm.",
    "de": "Klick für Vorschau. Linke Maustaste zum Bestätigen halten.",
    "nl": "Klik voor een voorbeeld. Houd links ingedrukt om te bevestigen.",
    "fr": "Cliquez pour voir. Maintenez le bouton gauche pour confirmer.",
    "ru": "Нажмите для просмотра. Удерживайте левую кнопку для выбора.",
    "zh_CN": "单击预览，按住鼠标左键确认。",
    "ja": "クリックでプレビュー。左ボタン長押しで決定。",
    "ko": "클릭하여 미리 보고 왼쪽 버튼을 길게 눌러 확정하세요.",
}


class HoldChoice:
    seconds = .650

    def init_hold(self):
        self.pressed_at = None
        self.held_at = QPointF()
        self.hold_timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self.hold_timer.timeout.connect(self.check_hold)

    def cancel_hold(self):
        self.down = -1
        self.pressed_at = None
        self.hold_timer.stop()
        self.update()

    def cancel_on_event(self, obj, e):
        if self.pressed_at is None:
            return
        kind = e.type()
        if (kind in (QEvent.Type.ApplicationDeactivate, QEvent.Type.WindowDeactivate)
                or (obj in (self,self.host) and kind in (QEvent.Type.Hide, QEvent.Type.Close,
                    QEvent.Type.UngrabMouse, QEvent.Type.WindowStateChange, QEvent.Type.FocusOut))
                or (kind == QEvent.Type.FocusIn and obj is not self)
                or (kind == QEvent.Type.KeyPress and e.key() == Qt.Key.Key_Escape)):
            self.cancel_hold()

    def check_hold(self):
        if self.down < 0 or self.pressed_at is None:
            return
        if (not self.isVisible() or self.host.isMinimized() or self.host._close_in_progress
                or self.pick(self.held_at) != self.down or self.locked()
                or not QApplication.mouseButtons() & Qt.MouseButton.LeftButton):
            self.cancel_hold()
            return
        if monotonic()-self.pressed_at < self.seconds:
            self.update()
            return
        race = RACES[self.down]
        self.cancel_hold()
        if self.race != race:
            self.preview(race)
        if self.race == race:
            self.commit()

    def mousePressEvent(self, e):
        self.cancel_hold()
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if e.position().y() < self.top:
            handle = self.host.window().windowHandle()
            if handle:
                handle.startSystemMove()
            return
        index = self.pick(e.position())
        if self.locked() or index < 0:
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.hover(index)
        self.down = index
        self.held_at = e.position()
        self.pressed_at = monotonic()
        self.hold_timer.start()
        self.update()
        e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self.pressed_at is None:
            return
        index = self.down
        click = monotonic()-self.pressed_at < .28
        self.cancel_hold()
        if click and index >= 0 and index == self.pick(e.position()):
            self.preview(RACES[index])
        e.accept()

    def mouseDoubleClickEvent(self, e):
        # The second press must never promote a preview to a launch.
        self.cancel_hold()
        e.accept()

    def leaveEvent(self, e):
        self.cancel_hold()
        self.hover(-1)

    def draw_hold(self, p):
        if self.pressed_at is None or self.down < 0:
            return
        fraction = min(1., (monotonic()-self.pressed_at)/self.seconds)
        p.save()
        p.translate(max(30., min(self.width()-30., self.held_at.x())),
                    max(self.top+31., min(self.height()-31., self.held_at.y())))
        p.setPen(QPen(QColor("#18212a"), 6))
        p.setBrush(QColor(7, 11, 16, 112))
        circle = QRectF(-23,-23,46,46)
        p.drawEllipse(circle)
        p.setPen(QPen(QColor(PALETTES[RACES[self.down]][0]), 4,
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(circle, 90*16, -round(5760*fraction))
        p.restore()
