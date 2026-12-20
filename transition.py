"""Orbit's page dissolve. Only the outgoing page is captured, in memory."""
from contextlib import contextmanager

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QRectF, Qt, QVariantAnimation
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QWidget


class _Dissolve(QWidget):
    """A brief focus pull over live, keyboard- and mouse-accessible controls."""

    def __init__(self, stack, frame):
        super().__init__(stack)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setGeometry(stack.rect())
        self.frame = frame
        self.progress = 0.0
        # A small mip provides a soft defocused image without running a blur
        # over a live widget tree on every tick.
        self.soft = frame.scaled(max(1, stack.width() // 4), max(1, stack.height() // 4),
                                 Qt.AspectRatioMode.IgnoreAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            t = self.progress
            if t <= 0:
                p.drawPixmap(0, 0, self.frame)
                return
            # Slight forward motion as the previous plane goes out of focus.
            # Both layers cover all edges. Keep the sum of their source-over
            # contributions equal to the intended opacity of the old page.
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            scale = .009 * t * (2 - t)
            dx, dy = self.width() * scale, self.height() * scale
            rect = QRectF(self.rect()).adjusted(-dx, -dy, dx, dy)
            opacity = (1 - t) ** 2 * (1 + 2 * t)
            blur = min(1.0, 1.95 * t)
            soft_alpha = opacity * blur
            if blur < 1:
                p.setOpacity((opacity - soft_alpha) / (1 - soft_alpha))
                p.drawPixmap(rect, self.frame, QRectF(self.frame.rect()))
            p.setOpacity(soft_alpha)
            p.drawPixmap(rect, self.soft, QRectF(self.soft.rect()))
        finally:
            p.end()


class PageReveal(QObject):
    """Both editions call finish before changing the stack and start after it."""

    def __init__(self, window):
        super().__init__(window)
        self._stack = window._stack
        self._layer = None
        self._pending = None
        self._switching = False
        self._animation = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=215)
        self._animation.valueChanged.connect(self._frame)
        self._animation.finished.connect(self.finish)
        self._stack.installEventFilter(self)
        window.installEventFilter(self)

    def _allowed(self):
        stack = self._stack
        if sip.isdeleted(stack) or not stack.isVisible() or stack.size().isEmpty():
            return False
        # A combined Lab embeds this controller's launcher in a persistent
        # shell. Motion preferences still belong to the launcher. Avoid a full
        # page grab for the invisible Home reset beneath the return animation.
        window = self.parent()
        return (not stack.window().isMinimized() and window.property("animationsEnabled") is not False
                and not getattr(window, "_silent_home", False)
                and not getattr(window, "_pref_reduced", False)
                and not getattr(window, "_close_in_progress", False))

    @contextmanager
    def switch(self, index):
        """Enter only after the launcher's unsaved-settings checks have passed."""
        stack = self._stack
        if self._switching or index == stack.currentIndex() or stack.widget(index) is None:
            yield
            return
        with self._capture():
            yield

    @contextmanager
    def _capture(self):
        self._switching = True
        try:
            if self._allowed():
                # On a fast switch this includes the in-flight mix, so the new
                # transition starts exactly where the previous one left off.
                self._pending = self._stack.grab()
            yield
        finally:
            self._pending = None
            self._switching = False

    @contextmanager
    def redraw(self, page):
        """Use the same dissolve for category changes inside the current page."""
        if self._switching or not page.isVisible() or not self._allowed():
            yield
            return
        with self._capture():
            self.finish()
            yield
            page.layout().activate()
            self.start(page)

    def select(self, stack, target):
        """Switch Home/Operations directly or as part of an outer tab change."""
        if stack.currentWidget() is target:
            return
        if self._switching or not stack.isVisible() or not self._allowed():
            stack.setCurrentWidget(target)
            return
        with self._capture():
            self.finish()
            stack.setCurrentWidget(target)
            self.start(target)

    def start(self, target):
        self.finish()
        frame, self._pending = self._pending, None
        if (frame is None or frame.isNull() or target is None or not target.isVisible()
                or not self._allowed()):
            return
        self._layer = _Dissolve(self._stack, frame)
        self._layer.raise_()
        self._layer.show()
        self._animation.start()

    def _frame(self, value):
        if self._layer is not None and not sip.isdeleted(self._layer):
            self._layer.progress = value
            self._layer.update()

    def finish(self):
        self._animation.stop()
        layer, self._layer = self._layer, None
        if layer is not None and not sip.isdeleted(layer):
            layer.hide()
            layer.deleteLater()

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind in (QEvent.Type.Hide, QEvent.Type.Resize, QEvent.Type.WindowStateChange,
                    QEvent.Type.DevicePixelRatioChange):
            self._pending = None
            self.finish()
        elif (kind == QEvent.Type.DynamicPropertyChange
              and bytes(event.propertyName()) == b"animationsEnabled"
              and watched.property("animationsEnabled") is False):
            self._pending = None
            self.finish()
        return False

