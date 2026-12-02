"""Drag frameless updater windows from their non-interactive surfaces."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QAbstractButton, QAbstractScrollArea, QDialog


class UpdateDragWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_offset = None
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._over_control(event.position().toPoint()):
            super().mousePressEvent(event)
            return

        handle = self.windowHandle()
        self._drag_offset = None
        if handle is None or not handle.startSystemMove():
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
        super().mouseReleaseEvent(event)

    def _over_control(self, position):
        # A child such as a scrollbar or text viewport can forward an ignored
        # mouse press. Let its own control keep the gesture in that case too.
        child = self.childAt(position)
        while child is not None and child is not self:
            if isinstance(child, (QAbstractButton, QAbstractScrollArea)):
                return True
            child = child.parentWidget()
        return False
