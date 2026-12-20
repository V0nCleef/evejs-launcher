"""Integrated controls for launcher dialogs. Never decide whether a close may proceed."""
from PyQt6.QtCore import QEvent, QObject, QPoint, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QDialog, QToolButton, QWidget, QWizard

HEIGHT = 34


class Control(QToolButton):
    def __init__(self, parent, action, callback):
        super().__init__(parent)
        self.setObjectName("window" + action)
        self.setProperty("i18nIgnore", True)
        self.setFixedSize(40, HEIGHT - 4)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clicked.connect(callback)
        self.label(action)

    def label(self, action):
        from src.i18n import current_language, translate_ui_phrase
        lang = getattr(self.window(), "_language", None)
        caption = translate_ui_phrase(action, lang if isinstance(lang, str) else current_language())
        self.action = action
        self.setAccessibleName(caption)
        self.setToolTip(caption)
        self.update()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        if self.isEnabled() and (self.underMouse() or self.hasFocus() or self.isDown()):
            p.setPen(QColor(self.parentWidget().accent) if self.hasFocus() else Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ad3841" if self.action == "Close" else "#384653"))
            p.drawRoundedRect(r, 4, 4)
        p.setPen(QPen(QColor("#ecf3f9" if self.isEnabled() else "#58616b"), 1.4))
        p.translate(self.width() / 2, self.height() / 2)
        if self.action == "Close":
            p.drawLine(-5, -5, 5, 5)
            p.drawLine(-5, 5, 5, -5)
        elif self.action == "Minimize":
            p.drawLine(-5, 3, 5, 3)
        elif self.action == "Maximize":
            p.drawRect(-5, -5, 10, 10)
        else:
            p.drawRect(-5, -3, 8, 8)
            p.drawPolyline(QPoint(-3, -4), QPoint(-3, -6), QPoint(6, -6), QPoint(6, 3), QPoint(4, 3))
        p.end()


class Header(QWidget):
    def __init__(self, dialog):
        super().__init__(dialog)
        self.setObjectName("launcherWindowControls")
        self.setProperty("i18nIgnore", True)
        self.offset = None
        self.guide = dialog.objectName() in ("modAuthoringGuide", "modGuideImage")
        self.accent = "#e3b46d"
        owner = dialog
        while owner is not None:
            if getattr(owner, "orbit_accent", None):
                self.accent = owner.orbit_accent
                break
            owner = owner.parentWidget()
        if dialog.property("orbitFaction"):
            from empires import PALETTES
            self.accent = PALETTES.get(dialog.property("orbitFaction"),(self.accent,))[0]
        self.buttons = []
        if self.guide:
            self.buttons.append(Control(self, "Minimize", dialog.showMinimized))
            self.buttons.append(Control(self, "Maximize", self.toggle))
        self.buttons.append(Control(self, "Close", dialog.close))
        self.refresh()

    def refresh(self):
        d = self.parentWidget()
        if self.guide:
            self.buttons[0].label("Minimize")
            self.buttons[1].label("Restore" if d.isMaximized() else "Maximize")
        self.buttons[-1].label("Close")
        self.buttons[-1].setEnabled(getattr(d, "_allow_close", True)
                                    and type(d).__name__ != "_TransferProgressDialog")
        self.update()

    def fit(self):
        width = self.parentWidget().width()
        self.setGeometry(0, 0, width, HEIGHT)
        for i, button in enumerate(reversed(self.buttons), 1):
            button.move(width - 4 - 40 * i, 2)
        self.raise_()

    def eventFilter(self, obj, event):
        # QWizard manually resizes its page container to rect(), even when
        # the dialog has contents margins. Keep the whole container inset.
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show):
            target = self.parentWidget().contentsRect()
            if obj.geometry() != target:
                obj.setGeometry(target)
        return False

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self.parentWidget().property("luFrameColor") or "#10151d"))
        tone = QColor(self.accent)
        p.fillRect(12, 11, 3, 12, tone)
        tone.setAlpha(70)
        p.fillRect(0, HEIGHT - 1, self.width(), 1, tone)
        font = p.font()
        font.setPixelSize(13)
        font.setWeight(font.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor("#e4ebf3"))
        rect = self.rect().adjusted(24, 0, -14 - 40 * len(self.buttons), 0)
        title = self.parentWidget().windowTitle() or QApplication.applicationName()
        p.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   p.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, max(0, rect.width())))
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            d = self.parentWidget()
            handle = d.windowHandle()
            if not (handle and handle.startSystemMove()) and not d.isMaximized():
                self.offset = event.globalPosition().toPoint() - d.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.parentWidget().move(event.globalPosition().toPoint() - self.offset)

    def mouseReleaseEvent(self, event):
        self.offset = None

    def mouseDoubleClickEvent(self, event):
        if self.guide and event.button() == Qt.MouseButton.LeftButton:
            self.toggle()

    def toggle(self):
        d = self.parentWidget()
        if d.isMaximized():
            d.showNormal()
        else:
            d.showMaximized()


class Edge(QWidget):
    """Thin grab area for the compositor's own resize gesture."""
    def __init__(self, dialog, edges, cursor):
        super().__init__(dialog)
        self.edges = edges
        self.setCursor(cursor)
        self.setObjectName("windowEdge")
        self.setStyleSheet("background:transparent; border:none;")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle and handle.startSystemResize(self.edges):
                event.accept()


def position(d):
    d._window_header.fit()
    w, h = d.width(), d.height()
    wide = d.minimumWidth() < d.maximumWidth()
    tall = d.minimumHeight() < d.maximumHeight()
    e, c = Qt.Edge, Qt.CursorShape
    specs = []
    if not d.isMaximized() and not d.isFullScreen():
        if wide:
            specs.extend([(e.LeftEdge, c.SizeHorCursor, 0, 0, 4, h),
                          (e.RightEdge, c.SizeHorCursor, w-4, 0, 4, h)])
        if tall:
            specs.extend([(e.TopEdge, c.SizeVerCursor, 0, 0, w, 3),
                          (e.BottomEdge, c.SizeVerCursor, 0, h-4, w, 4)])
        if wide and tall:
            specs.extend([(e.LeftEdge|e.TopEdge, c.SizeFDiagCursor, 0, 0, 6, 6),
                          (e.RightEdge|e.TopEdge, c.SizeBDiagCursor, w-6, 0, 6, 6),
                          (e.LeftEdge|e.BottomEdge, c.SizeBDiagCursor, 0, h-6, 6, 6),
                          (e.RightEdge|e.BottomEdge, c.SizeFDiagCursor, w-6, h-6, 6, 6)])
    for key, edge in d._window_edges.items():
        if not any(key == spec[0] for spec in specs):
            edge.hide()
    for key, cursor, *geometry in specs:
        if key not in d._window_edges:
            d._window_edges[key] = Edge(d, key, cursor)
        edge = d._window_edges[key]
        edge.setGeometry(*geometry)
        edge.show()
        edge.raise_()


class Frames(QObject):
    def __init__(self, app):
        super().__init__(app)
        self._native_wrappers = {}

    def eventFilter(self, obj, event):
        # Only top-level launcher dialogs. Leave menus, tooltips, embedded widgets
        # and the main window (which has its own controls) alone.
        if not isinstance(obj, QDialog) or not obj.isWindow():
            return False
        kind = event.type()
        if kind == QEvent.Type.Polish:
            if not obj.windowFlags() & Qt.WindowType.FramelessWindowHint:
                obj.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        elif kind == QEvent.Type.Show:
            if not hasattr(obj, "_window_header"):
                if obj.objectName() in ("updateAvailableDialog", "updateProgressDialog", "modUpdateDialog"):
                    from update_surface import theme_update
                    theme_update(obj)
                # Qt's static getText/getItem and save dialogs own the native
                # object. Keep their Python wrappers (and paint overrides)
                # alive through the nested exec() loop.
                from PyQt6 import sip
                if not sip.ispycreated(obj):
                    key = id(obj)
                    self._native_wrappers[key] = obj
                    obj.destroyed.connect(lambda *_, k=key: self._native_wrappers.pop(k, None))
                margin = obj.contentsMargins()
                fixed = obj.minimumHeight() == obj.maximumHeight()
                original = obj.height()
                obj.setContentsMargins(margin.left(), margin.top()+HEIGHT, margin.right(), margin.bottom())
                if fixed:
                    obj.setFixedHeight(original + HEIGHT)
                obj._window_edges = {}
                obj._window_header = Header(obj)
                if isinstance(obj, QWizard):
                    page = obj.button(QWizard.WizardButton.NextButton)
                    while page.parentWidget() is not obj:
                        page = page.parentWidget()
                    page.installEventFilter(obj._window_header)
                    page.setGeometry(obj.contentsRect())
                obj._window_header.show()
                if obj.layout() is not None:
                    obj.layout().activate()
                if hasattr(obj, "_allow_close"):
                    obj._close_button.hide()
            obj._window_header.refresh()
            position(obj)
        elif hasattr(obj, "_window_header"):
            if kind == QEvent.Type.Resize:
                position(obj)
            elif kind in (QEvent.Type.WindowTitleChange, QEvent.Type.LanguageChange, QEvent.Type.WindowStateChange):
                obj._window_header.refresh()
                if kind == QEvent.Type.WindowStateChange:
                    position(obj)
        return False


def install(app):
    if app is None or hasattr(app, "_launcher_frames"):
        return
    # Qt-owned pickers keep their existing filters, paths and mounted-drive shortcuts.
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
    app._launcher_frames = Frames(app)
    app.installEventFilter(app._launcher_frames)
