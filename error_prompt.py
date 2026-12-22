"""Private Orbit error handoff. No log reads, recovery actions or diagnostics in the bubble."""
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from time import monotonic

from PyQt6 import sip

from PyQt6.QtCore import (QEvent, QObject, QRectF, Qt, QTimer,
                          QVariantAnimation, QEasingCurve, pyqtSignal)
from PyQt6.QtGui import (QColor, QFont, QFontDatabase, QFontMetrics, QLinearGradient,
                         QPainter, QPainterPath, QPen, QTextCursor)
from PyQt6.QtWidgets import (QAbstractButton, QApplication, QDialog, QHBoxLayout, QLabel,
                             QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)
from src.utils import logger
from src.widgets.localized_dialogs import LocalizedMessageBox
from empires import PALETTES
from orbit_i18n import language, tr

_GENERIC = "Something went wrong, Captain."
_SERVER = "The server couldn’t start, Captain."
_LAUNCH = "Launch failed, Captain."
_HINT = "Click to see what happened"
_UNAVAILABLE = "The launcher log is unavailable. You can still copy the full error."


def _clean(text):
    # Apply the launcher's own credential filters before displaying/copying diagnostics.
    for pattern, replacement in logger._SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _read_launcher_log():
    """Only the current launcher log. Never interpret a path from the failure itself."""
    path = Path(logger._LOG_FILE)
    try:
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1:
            return tr(_UNAVAILABLE)
        with path.open('rb') as stream:
            data = stream.read(logger._MAX_BYTES + 1)
        if not data or len(data) > logger._MAX_BYTES:
            return tr(_UNAVAILABLE)
        # The rotating handler already redacts secrets when a line is written.
        return _clean(data.decode("utf-8-sig", "replace"))
    except (OSError, RuntimeError):
        return tr(_UNAVAILABLE)


@dataclass(frozen=True)
class Incident:
    title: str
    detail: str
    hint: str
    runtime: str
    stamp: str
    sample_log: str | None = None
    scope: tuple = ()

    def log(self):
        return self.sample_log if self.sample_log is not None else _read_launcher_log()


def _font(size, weight=500, tracking=0):
    font = QFont('Segoe UI')
    font.setPixelSize(size)
    font.setWeight(QFont.Weight(weight))
    if tracking:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, tracking)
    return font


class Message(QAbstractButton):
    """One persistent, keyboard-accessible hit target. No diagnostic text or nested actions."""
    dismissRequested = pyqtSignal()

    def __init__(self, host):
        super().__init__(host)
        self.setObjectName("lyraErrorMessage")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.key = None
        self.label_font = _font(11, 600, 2.4)
        self.body_font = _font(15, 600)
        self.hint_font = _font(13)
        self.pulse = QVariantAnimation(self)
        self.pulse.setStartValue(0.)
        self.pulse.setKeyValueAt(.34, 1.)
        self.pulse.setEndValue(0.)
        self.pulse.setDuration(960)
        self.pulse.setLoopCount(2)
        self.pulse.setEasingCurve(QEasingCurve.Type.InOutSine)
        self.pulse.valueChanged.connect(lambda _: self.update())
        self.hide()

    def follow(self, lyra, item, count, buddy=None):
        host = lyra.window
        bounds = self.parentWidget()
        key = (item.hint, count, language(), host.empire)
        if self.key != key:
            self.key = key
            self.ink, self.base, _ = PALETTES[host.empire]
            self.message = tr(item.hint)
            self.hint = tr(_HINT)
            self.byline = "LYRA" + ("    ·    " + str(count) if count > 1 else "")
            self.setAccessibleName(self.message + " " + self.hint)
            self.setToolTip(tr("Right-click to dismiss current errors"))
            self.setAccessibleDescription(self.toolTip())
            width = max(241, QFontMetrics(self.body_font).horizontalAdvance(self.message),
                        QFontMetrics(self.hint_font).horizontalAdvance(self.hint) + 32)
            self.setFixedSize(width + 48, 110)
        # The same Lyra is large on Home and docks in the header on other pages.
        # Flip the tail as she moves and keep the bottom installation strip usable.
        anchor = (buddy or lyra.doll).geometry()
        self.docked = anchor.width() < 65
        self.right = anchor.center().x() >= bounds.width() // 2
        if self.docked:
            x = max(8, min(anchor.center().x() - self.width()//2, bounds.width()-self.width()-8))
            y = anchor.bottom() + 1
            self.tail = max(25, min(self.width()-25, anchor.center().x()-x))
        else:
            x = anchor.left()-self.width() if self.right else anchor.right()+1
            y = bounds.contentsRect().top()+8 if buddy else max(56, min(anchor.center().y()-self.height()//2, host.height()-self.height()-52))
            self.tail = max(22, min(self.height()-22, anchor.center().y()-y))
        self.move(x, y)
        if self.isHidden():
            self.show()
            if lyra.animated:
                self.pulse.start()
        if not lyra.animated:
            self.pulse.stop()
        self.raise_()
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self._dismissing = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            if getattr(self, "_dismissing", False) and self.rect().contains(event.pos()):
                self.dismissRequested.emit()
            self._dismissing = False
            return
        super().mouseReleaseEvent(event)

    def hideEvent(self, event):
        self._dismissing = False
        self.pulse.stop()
        super().hideEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hover = self.underMouse() or self.hasFocus()
        strength = self.pulse.currentValue() if self.pulse.state() == QVariantAnimation.State.Running else 0
        ink = QColor(self.ink)
        x = 1 if self.docked or self.right else 12
        y = 12 if self.docked else 5
        rect = QRectF(x, y, self.width() - (2 if self.docked else 13), 97)
        bubble = QPainterPath()
        bubble.addRoundedRect(rect, 10, 10)
        tip = QPainterPath()
        t = self.tail
        if self.docked:
            tip.moveTo(t-9, y+1)
            tip.lineTo(t, 1)
            tip.lineTo(t+9, y+1)
        else:
            edge = rect.right()-1 if self.right else rect.left()+1
            tip.moveTo(edge, t-9)
            tip.lineTo(edge+(11 if self.right else -11), t)
            tip.lineTo(edge, t+9)
        tip.closeSubpath()
        bubble = bubble.united(tip)
        shade = QLinearGradient(rect.topLeft(), rect.bottomRight())
        shade.setColorAt(0, QColor(self.base).lighter(155 if hover else 118))
        shade.setColorAt(1, QColor("#0a0e14"))
        edge = QColor(ink)
        edge.setAlpha(255 if hover else int(145 + 92 * strength))
        p.setBrush(shade)
        p.setPen(QPen(edge, 2 if self.hasFocus() else 1.15))
        p.drawPath(bubble)
        p.translate(x+17, y+(1 if self.isDown() else 0))
        p.setFont(self.label_font)
        p.setPen(ink)
        p.drawText(0, 23, self.byline)
        p.setPen(QPen(QColor("#ffb397"), 1.75, cap=Qt.PenCapStyle.RoundCap))
        p.drawLine(int(rect.width()-38), 13, int(rect.width()-38), 19)
        p.drawPoint(int(rect.width()-38), 23)
        p.setFont(self.body_font)
        p.setPen(QColor("#f5f7fb"))
        p.drawText(0, 49, self.message)
        p.setFont(self.hint_font)
        p.setPen(ink)
        p.drawText(0, 77, self.hint)
        p.translate(p.fontMetrics().horizontalAdvance(self.hint)+10+(4 if hover else strength*4), 72)
        p.setPen(QPen(ink, 1.5, cap=Qt.PenCapStyle.RoundCap))
        p.drawLine(0, 0, 11, 0)
        p.drawLine(7, -4, 11, 0)
        p.drawLine(7, 4, 11, 0)
        p.end()


class Details(QDialog):
    """A window-modal reader with no nested event loop or automatic recovery action."""
    def __init__(self, alerts, parent=None):
        super().__init__(parent or alerts.host, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.alerts = alerts
        self.setObjectName("orbitErrorDetails")
        self.setProperty("orbitUserText", True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle(tr("Error details"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 22)
        layout.setSpacing(14)
        head = QHBoxLayout()
        layout.addLayout(head)

        def label(name):
            field = QLabel()
            field.setObjectName(name)
            field.setTextFormat(Qt.TextFormat.PlainText)
            return field

        self.kicker = label("errorKicker")
        self.meta = label("errorMeta")
        for field in (self.kicker, self.meta):
            field.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        head.addWidget(self.kicker)
        head.addStretch()
        head.addWidget(self.meta)
        self.title = label("errorTitle")
        self.title.setWordWrap(True)
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.title)
        self.text = QPlainTextEdit()
        self.text.setObjectName("errorText")
        self.text.setReadOnly(True)
        self.text.setUndoRedoEnabled(False)
        self.text.setTabChangesFocus(True)
        self.text.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
        self.text.setProperty("orbitUserText", True)
        layout.addWidget(self.text, 1)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        layout.addLayout(buttons)

        def button(key, name, slot):
            control = QPushButton(tr(key))
            control.setObjectName(name)
            control.setAutoDefault(False)
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.clicked.connect(slot)
            buttons.addWidget(control)
            return control

        self.view = button("View log", "viewErrorLog", self.toggle_log)
        self.copy = button("Copy error", "copyError", self.copy_error)
        buttons.addStretch(1)
        self.more = button("Next error", "nextError", self.next_error)
        self.copied = QTimer(self, singleShot=True, interval=1800)
        self.copied.timeout.connect(lambda: self.copy.setText(tr("Copy error")))
        self.original_font = self.text.font()
        self.show_item()
        w = alerts.host
        self.resize(min(750, w.width()-48), min(386, w.height()-80))
        self.move(w.mapToGlobal(w.rect().center()) - self.rect().center())

    def mousePressEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton and event.position().y() < self.title.y()
                and self.windowHandle() and self.windowHandle().startSystemMove()):
            event.accept()
            return
        super().mousePressEvent(event)

    def show_item(self):
        self.item = self.alerts.pending[0]
        self.copied.stop()
        self.copy.setText(tr("Copy error"))
        ink, base, line = PALETTES[self.alerts.host.empire]
        self.setStyleSheet("""
            QDialog#orbitErrorDetails {background:%s; border:1px solid %s; border-top:3px solid %s;}
            QLabel {background:transparent; color:#f0f3f8; padding:0; border:none;}
            QLabel#errorKicker {color:%s; font-weight:600; font-size:12px; letter-spacing:1.6px;}
            QLabel#errorMeta {color:#b6c3cb; font-size:13px;}
            QLabel#errorTitle {font-size:23px; font-weight:600;}
            QPlainTextEdit#errorText {background:#0b0f14; border:1px solid %s;
                color:#e7edf4; padding:12px; border-radius:6px; font-size:14px;}
            QPushButton {background:#10161d; border:1px solid #495763; color:#f0f3f8;
                border-radius:5px; padding:0 15px; min-height:40px; font-size:14px;}
            QPushButton:hover, QPushButton:focus, QPlainTextEdit#errorText:focus {border:1px solid %s;}
            QPushButton#closeError {background:%s; color:#090e13; border-color:%s; min-width:76px; font-weight:600;}
            QPushButton#closeError:hover, QPushButton#closeError:focus {border:2px solid #fcfcfc;}
        """ % (base, line, ink, ink, line, ink, ink, ink))
        self.showing_log = False
        self.render()
        self.count()

    def count(self):
        n = len(self.alerts.pending)
        self.more.setVisible(n > 1)
        item = self.item
        context = [item.runtime, item.stamp]
        if item.sample_log is not None:
            context.insert(0, tr("Offline rehearsal"))
        if n > 1 or self.alerts.reviewed:
            context.append(tr("{current} of {total}", current=1+self.alerts.reviewed,
                              total=n+self.alerts.reviewed))
        self.meta.setText("   ·   ".join(context))

    def toggle_log(self):
        self.showing_log = not self.showing_log
        self.render()

    def render(self):
        item = self.item
        reading = self.showing_log
        name = tr("Launcher log" if reading else "Error details")
        self.kicker.setText(("!    " if not reading else "") + name.upper())
        self.title.setText("launcher.log" if reading else item.title)
        self.text.setAccessibleName(name)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap if reading else QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont) if reading else self.original_font)
        self.text.setPlainText(item.log() if reading else item.detail)
        self.text.moveCursor(QTextCursor.MoveOperation.End if reading else QTextCursor.MoveOperation.Start)
        self.text.horizontalScrollBar().setValue(0)
        self.view.setText(tr("Back to error" if reading else "View log"))

    def copy_error(self):
        QApplication.clipboard().setText(self.item.title + "\n\n" + self.item.detail)
        self.copy.setText(tr("Copied"))
        self.copied.start()

    def next_error(self):
        if len(self.alerts.pending) > 1:
            self.alerts.pending.popleft()
            self.alerts.reviewed += 1
            self.show_item()



class ErrorCenter(QObject):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.pending = deque()
        self.message = Message(host)
        self.message.clicked.connect(self.open)
        self.message.dismissRequested.connect(self.dismiss)
        self.reader = None
        self.reviewed = 0
        self.defer = QTimer(self, singleShot=True)
        self.defer.timeout.connect(self.sync)
        host.installEventFilter(self)
        host.lyra.doll.installEventFilter(self)
        host.lyra.changed.connect(self.refresh)
        host._status_bar.language_changed.connect(self.refresh)
        self.batch_failed = False
        self.stopped = False
        self.inline = None
        self.conditions = {}
        self.recent = deque(maxlen=50)
        self.delayed = {}
        self.settle = QTimer(self, singleShot=True, interval=360)
        self.settle.timeout.connect(self.flush)

    def scope(self):
        w = self.host
        selector = w._installation_bar.selector
        return (w.special, w._docker_mode(), w._cfg.get("evejs_root", ""), selector.currentText())

    def stop(self):
        if self.stopped:
            return
        self.stopped = True
        self.defer.stop()
        self.settle.stop()
        self.delayed.clear()
        if hasattr(self, "sources"):
            self.sources.stop()
        self.hide_messages()
        if self.reader is not None and not sip.isdeleted(self.reader):
            self.reader.close()
        self.pending.clear()

    def observed(self, title, detail, *, key=None, scope=None):
        """One notification per unresolved condition, including after dismissal."""
        if self.stopped or self.host._close_in_progress:
            return
        detail = _clean(str(detail or '').strip())
        scope = scope or self.scope()
        if key is not None:
            key = (scope, key)
            if not detail:
                self.conditions.pop(key, None)
                return
            if self.conditions.get(key) == detail:
                return
            self.conditions[key] = detail
        if detail:
            self.report(tr(title), detail, scope=scope)

    def later(self, title, detail, *, key=None, logged=False):
        """Allow the operation's own translated diagnostic to arrive before fallbacks."""
        if self.stopped or self.host._close_in_progress:
            return
        detail = _clean(str(detail or '').strip())
        scope = self.scope()
        if not detail:
            if key is not None:
                self.conditions.pop((scope, key), None)
                # A failure immediately followed by recovery still deserves one alert.
                for k, (t, d, condition, log) in tuple(self.delayed.items()):
                    if condition == key and k[0] == scope:
                        self.delayed[k] = (t, d, None, log)
            return
        self.delayed[(scope, title, detail, logged)] = (title, detail, key, logged)
        if not self.settle.isActive():
            self.settle.start()

    def flush(self):
        events, self.delayed = self.delayed, {}
        for (scope, *_), (title, detail, key, logged) in sorted(events.items(), key=lambda e: e[1][3]):
            # A single failed operation can also produce a status change and a log.
            # Do not replace the first report or interrupt someone reading it.
            now = monotonic()
            common = detail.partition(": ")[2] if logged else ""
            if any((detail == text or (min(len(text), len(detail)) >= 12 and
                      (text in detail or detail in text or (len(common) >= 12 and common in text)))) and
                   now - when < (25 if logged and text == detail else 1.8)
                   for when, text, origin in self.recent if origin == scope):
                if key:
                    self.conditions[scope, key] = detail
                continue
            self.observed(title, detail, key=key, scope=scope)

    def dismiss(self):
        if self.reader or self.stopped:
            return
        # Leave logs, unresolved-condition tracking and incoming reports alone.
        self.pending.clear()
        self.reviewed = 0
        self.hide_messages()

    def hide_messages(self):
        self.message.hide()
        if self.inline:
            for child in self.inline[1:]:
                if not sip.isdeleted(child):
                    child.hide()
                    child.deleteLater()
            self.inline = None

    def show_on_dialog(self, modal):
        # A modal blocks input to its parent, so keep this target on the active
        # dialog. It shares Lyra's appearance and never moves her saved position.
        from lyra import _Doll
        self.message.hide()
        lyra = self.host.lyra
        if self.inline is None or self.inline[0] is not modal:
            self.hide_messages()
            msg = Message(modal)
            msg.clicked.connect(self.open)
            msg.dismissRequested.connect(self.dismiss)
            buddy = _Doll(lyra, modal)
            buddy.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            buddy.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            buddy.setFixedSize(88, 88)
            self.inline = modal, msg, buddy
        _, msg, buddy = self.inline
        buddy.move(modal.width()-buddy.width()-6, modal.contentsRect().top()+18)
        buddy.show()
        buddy.raise_()
        msg.follow(lyra, self.pending[0], len(self.pending), buddy)
        self.defer.start(160)

    def eventFilter(self, obj, event):
        if self.pending and event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show,
                                             QEvent.Type.Hide, QEvent.Type.WindowStateChange):
            self.refresh()
        return False

    def refresh(self, *_):
        if self.pending and not self.reader and not self.stopped:
            self.defer.start(0)

    def report(self, title, detail, hint=_GENERIC, sample_log=None, *, scope=None):
        if self.stopped or self.host._close_in_progress:
            return
        title = _clean(title or tr("Launcher error"))
        detail = _clean(detail or tr("An error occurred. Check the launcher log for details."))
        scope = scope or self.scope()
        runtime = "Docker" if scope[1] else "Native"
        item = Incident(title, detail, hint, runtime, datetime.now().strftime("%H:%M:%S"), sample_log, scope)
        # Repeated reports from a monitor must neither restart the animation nor
        # overwrite the error or log someone is currently reading.
        if any((e.title, e.detail, e.scope, e.sample_log is None) ==
               (title, detail, scope, sample_log is None) for e in self.pending):
            return
        if sample_log is None:
            self.recent.append((monotonic(), detail, scope))
        self.pending.append(item)
        if self.reader:
            self.reader.count()
            return
        owner = self.host.lyra
        owner.shortcuts.close()
        owner.fade.stop()
        owner.sign.hide()
        if len(self.pending) == 1 and owner.mascot:
            owner.pose('error')
        self.sync()

    def sync(self):
        w = self.host
        lyra = w.lyra
        if not self.pending or self.reader or w._close_in_progress or lyra.stopped or self.stopped:
            self.hide_messages()
            return
        if not w.isVisible() or w.window().isMinimized():
            self.hide_messages()
            return
        if (lyra.picker is not None or any(getattr(w, name, None) and getattr(w, name).isVisible()
                for name in ('teaser', 'connected_selector')) or getattr(w, 'tour_active', False)):
            self.hide_messages()
            self.defer.start(170)
            return
        modal = QApplication.activeModalWidget()
        if modal is not None and getattr(modal, '_orbitErrorOwner', None) is not self:
            self.hide_messages()
            self.defer.start(170)
            return
        if not lyra.mascot or lyra.doll.isHidden():
            self.open()
            return
        if modal is not None:
            self.show_on_dialog(modal)
            return
        if self.inline:
            self.hide_messages()
        self.message.follow(lyra, self.pending[0], len(self.pending))

    def open(self):
        if self.reader or not self.pending or self.host.lyra.stopped or self.host._close_in_progress:
            return
        modal = QApplication.activeModalWidget()
        if modal is not None and getattr(modal, '_orbitErrorOwner', None) is not self:
            self.defer.start(170)
            return
        self.hide_messages()
        self.reader = Details(self, modal)
        self.reader.finished.connect(self.done)
        if modal is not None:
            # A worker may close its own parent while its failure is being read.
            self.reader.destroyed.connect(self.reader_gone)
            modal.finished.connect(self.parent_finished)
        self.reader.open()

    def parent_finished(self, *_):
        if self.reader is not None and self.reader.parentWidget() is self.sender():
            self.reader.deleteLater()

    def reader_gone(self, *_):
        if self.reader is not None and sip.isdeleted(self.reader):
            self.reader = None
            self.refresh()

    def done(self, *_):
        if self.reader is None:
            return
        self.reader.deleteLater()
        self.reader = None
        if self.pending:
            self.pending.popleft()
        self.reviewed = 0
        self.refresh()

    def rehearse(self):
        if not self.host.lab_mode:
            raise RuntimeError("Only the offline Lab offers error rehearsals.")
        deck = self.host.deck
        # A rehearsal only affects the in-memory service display of this Lab.
        # Match the deck's own Stop preview semantics if a flight is underway.
        if deck.flight.stage or deck.flight.running:
            deck.flight.clear()
        deck.simulated[0] = False
        deck.controls()
        deck.record("Game server couldn’t start")
        docker = self.host._docker_mode()
        reason = tr("Port 26000 is already in use.")
        hint = tr("Check for another container using this port, then try again." if docker else
                  "Check for another server using this port, then try again.")
        t = datetime.now().strftime("%H:%M:%S")
        source = "Docker Compose" if docker else "Native"
        line = "bind 127.0.0.1:26000: address already in use" if docker else "listen EADDRINUSE 127.0.0.1:26000"
        sample = (f"{t}  INFO   {tr('Offline rehearsal')}\n"
                  f"{t}  INFO   {source} | Game | start\n"
                  f"{t}  ERROR  {source} | {line}\n"
                  f"{t}  ERROR  {reason}")
        self.report(tr("Game server couldn’t start"), reason+"\n\n"+hint+"\n\n"+line, _SERVER, sample)


class OrbitMessages(LocalizedMessageBox):
    """Adapt informational failures only. Keep every choice and its original return path."""
    @classmethod
    def _show(cls, icon, parent, title, text, buttons, default_button):
        owner = parent
        while isinstance(owner, QWidget) and not (hasattr(owner, 'orbit_errors') or
                                                 hasattr(owner, '_orbitErrorOwner')):
            owner = owner.parentWidget()
        alerts = getattr(owner, "orbit_errors", None) or getattr(owner, '_orbitErrorOwner', None)
        owner = alerts.host if alerts is not None else None
        if (alerts is not None and buttons == cls.StandardButton.Ok
                and default_button in (cls.StandardButton.NoButton, cls.StandardButton.Ok)
                and owner._mounted and not owner._close_in_progress and not owner.lyra.stopped):
            batch = (icon == cls.Icon.Information and title in ('Launch Complete','Launch Cancelled')
                     and alerts.batch_failed)
            if (icon in (cls.Icon.Critical, cls.Icon.Warning) or batch or
                    (icon == cls.Icon.Information and title == 'Optional Market Not Ready')):
                from src.i18n import translate_ui_phrase
                if batch:
                    alerts.batch_failed = False
                hint = (_SERVER if title in ('Game Server Error', 'Docker Game Start', 'Restart Server Error')
                        else _LAUNCH if batch or title == 'Launch Error' else _GENERIC)
                alerts.report(translate_ui_phrase(title, allow_templates=True, template_min_literal=3),
                              translate_ui_phrase(text, allow_templates=True, template_min_literal=20), hint)
                return cls.StandardButton.Ok
        return super()._show(icon, parent, title, text, buttons, default_button)
