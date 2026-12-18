"""Local Lyra shortcuts. Never dispatch mouse input outside this launcher."""
from time import monotonic

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, QRectF, QPointF
from PyQt6.QtGui import QColor, QPainter, QPen, QPainterPath
from PyQt6.QtWidgets import (QApplication, QFrame, QPushButton,
                             QHBoxLayout, QWidget)
from orbit_i18n import tr
from wardrobe import color_set

HOLD_MS = 550



class HoldRing(QWidget):
    def __init__(self, gesture):
        super().__init__(gesture.o.doll)
        self.gesture = gesture
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, event):
        if not self.gesture.origin:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(self.gesture.w.orbit_accent), 2.5, cap=Qt.PenCapStyle.RoundCap))
        phase = min(1., (monotonic() - self.gesture.start)*1000 / HOLD_MS)
        p.drawArc(QRectF(self.rect()).adjusted(2,2,-2,-2),90*16,-round(phase*360*16))


class ActionDot(QPushButton):
    """A 34 px target with an 18 px vector glyph at any display scale."""
    def __init__(self, parent, name, label, colors, off=False):
        super().__init__(parent)
        self.setObjectName(name)
        self.setToolTip(tr(label))
        self.setAccessibleName(tr(label))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(34,34)
        self.colors, self.off = colors,off
        self.setProperty("ownPalette",True)
        self.setAutoDefault(False)

    def hitButton(self, pos):
        return (pos.x()-17)**2+(pos.y()-17)**2 <= 17**2

    def enterEvent(self,e):
        self.update()

    def leaveEvent(self,e):
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c=self.colors
        hot=self.underMouse() or self.hasFocus()
        edge=QColor(c["ink"] if hot or self.off else c["dim"])
        p.setBrush(QColor(c["border"] if self.isDown() else c["card"] if hot else c["deep"]))
        p.setPen(QPen(edge,1.6 if hot else 1.0))
        p.drawEllipse(QRectF(1,1,32,32))
        p.translate(17,17)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(c["ink"] if hot or self.off else "#eff5f8"),1.6,
                      Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        kind=self.objectName()
        path=QPainterPath()
        if kind=="hide":
            path.moveTo(-9,0)
            path.cubicTo(-4,-7.2,4,-7.2,9,0)
            path.cubicTo(4,7.2,-4,7.2,-9,0)
            p.drawPath(path)
            p.drawEllipse(QPointF(0,0),2.4,2.4)
        elif kind=="idle":
            path.moveTo(-4,5)
            path.quadTo(-8,5,-8,1)
            path.lineTo(-8,-3)
            path.quadTo(-8,-7,-4,-7)
            path.lineTo(4,-7)
            path.quadTo(8,-7,8,-3)
            path.lineTo(8,1)
            path.quadTo(8,5,4,5)
            path.lineTo(1,5)
            path.lineTo(-3.5,8)
            path.lineTo(-3.5,5)
            p.drawPath(path)
            if not self.off:
                for x in (-4,0,4):
                    p.drawPoint(x,-1)
        else:
            path.moveTo(-8,-3)
            for x,y in ((-5,-3),(0,-7),(0,7),(-5,3),(-8,3)):
                path.lineTo(x,y)
            path.closeSubpath()
            p.drawPath(path)
            if not self.off:
                for x,y in ((3,3),(6,6)):
                    wave=QPainterPath(QPointF(x,-y))
                    wave.quadTo(x+y*.78,0,x,y)
                    p.drawPath(wave)
        if self.off or kind=="hide":
            p.save()
            p.setPen(QPen(QColor(c["deep"]),3.8))
            p.drawLine(-7,-7,7,7)
            p.restore()
            p.drawLine(-7,-7,7,7)


class LyraMenu(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.o = owner
        self.w = owner.window
        self.panel = self.origin = None
        self.ring = HoldRing(self)
        self.clock = QTimer(self,interval=25,timerType=Qt.TimerType.PreciseTimer)
        self.clock.timeout.connect(self.tick)
        self.o.doll.installEventFilter(self)
        self.w.installEventFilter(self)
        self.w._stack.currentChanged.connect(self.close)
        self.w._status_bar.language_changed.connect(self.close)

    def stop_hold(self):
        self.origin = None
        self.clock.stop()
        self.ring.hide()

    def close(self, *_):
        self.stop_hold()
        if self.panel is None:
            return
        panel,self.panel = self.panel,None
        QApplication.instance().removeEventFilter(self)
        panel.hide()
        panel.deleteLater()

    def tick(self):
        if (self.origin is None or not self.o.briefings.available() or
                not (QApplication.mouseButtons() & Qt.MouseButton.RightButton)):
            self.stop_hold()
            return
        if (monotonic()-self.start)*1000 >= HOLD_MS:
            self.stop_hold()
            self.settings()
        else:
            self.ring.update()

    def settings(self):
        if not self.o.briefings.available():
            return
        self.o.briefings.clear()
        self.w.settings_views.open(2)
        if self.w._stack.currentWidget() is self.w._settings_page:
            self.w._settings_page.settings_scroll.verticalScrollBar().setValue(0)
            self.w.audio_widget.show_doll.setFocus()

    def eventFilter(self, obj, event):
        kind = event.type()
        o = self.o
        if obj is self.w and kind in (QEvent.Type.Hide,QEvent.Type.WindowDeactivate,
                                        QEvent.Type.WindowStateChange,QEvent.Type.Resize,QEvent.Type.Close):
            self.close()
        if obj is o.doll:
            if kind in (QEvent.Type.Hide,QEvent.Type.Move):
                self.close()
            elif kind in (QEvent.Type.UngrabMouse,QEvent.Type.Leave):
                self.stop_hold()
            elif kind == QEvent.Type.ContextMenu:
                # Windows posts this after release and Linux may post it on press.
                if event.reason()==event.Reason.Keyboard and self.panel is None:
                    self.open()
                return True
            elif kind == QEvent.Type.KeyPress and (event.key()==Qt.Key.Key_Menu or
                    event.key()==Qt.Key.Key_F10 and event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                if not event.isAutoRepeat():
                    self.open()
                return True
            elif kind in (QEvent.Type.MouseButtonPress,QEvent.Type.MouseButtonDblClick):
                if event.button()==Qt.MouseButton.RightButton:
                    if self.panel is not None:
                        self.close()
                    elif o.doll.press is None and o.briefings.available():
                        self.origin = event.globalPosition().toPoint()
                        self.start = monotonic()
                        o.briefings.clear()
                        if o.animated:
                            self.ring.setGeometry(o.doll.rect())
                            self.ring.show()
                        self.clock.start()
                    return True
                self.stop_hold()
            elif kind == QEvent.Type.MouseMove and self.origin is not None:
                if (event.globalPosition().toPoint()-self.origin).manhattanLength() >= QApplication.startDragDistance():
                    self.stop_hold()
                return True
            elif kind == QEvent.Type.MouseButtonRelease and event.button()==Qt.MouseButton.RightButton:
                if self.origin is not None:
                    moved = (event.globalPosition().toPoint()-self.origin).manhattanLength()
                    held = (monotonic()-self.start)*1000 >= HOLD_MS
                    self.stop_hold()
                    if moved < QApplication.startDragDistance() and o.doll.rect().contains(event.pos()):
                        self.settings() if held else self.open()
                return True
        panel = self.panel
        if panel is None or not isinstance(obj,QWidget):
            return False
        if kind in (QEvent.Type.MouseButtonPress,QEvent.Type.Wheel):
            if obj is not panel and not panel.isAncestorOf(obj):
                self.close()
        elif kind == QEvent.Type.KeyPress and obj.window() is self.w:
            if event.key()==Qt.Key.Key_Escape:
                self.close()
                o.doll.setFocus()
                return True
            if event.key() in (Qt.Key.Key_Down,Qt.Key.Key_Up,Qt.Key.Key_Tab,Qt.Key.Key_Backtab):
                items = [b for b in panel.findChildren(QPushButton) if b.isEnabled()]
                current = QApplication.focusWidget()
                i = items.index(current) if current in items else 0
                direction = -1 if event.key() in (Qt.Key.Key_Up,Qt.Key.Key_Backtab) or event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
                items[(i+direction)%len(items)].setFocus()
                return True
            if event.key() in (Qt.Key.Key_Enter,Qt.Key.Key_Return) and isinstance(obj,QPushButton) and panel.isAncestorOf(obj):
                obj.click()
                return True
        return False

    def open(self):
        o,w = self.o,self.w
        self.close()
        if not o.briefings.available():
            return
        o.briefings.clear()
        panel = self.panel = QFrame(w,objectName="lyraActions")
        panel.setProperty("ownPalette",True)
        panel.setAccessibleName("LYRA")
        panel.setStyleSheet("QFrame#lyraActions {background:transparent;border:none;}")
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(5)
        colors = color_set(w.empire)
        def action(name, label, handler, off=False):
            button = ActionDot(panel,name,label,colors,off)
            def invoke():
                self.close()
                if o.briefings.available():
                    handler()
            button.clicked.connect(invoke)
            layout.addWidget(button)
            return button
        first=action("hide","Hide Lyra",lambda:o._set("mascot",False))
        action("idle","Pause idle chatter" if o.idleChatter else "Resume idle chatter",
               lambda:o._set("idleChatter",not o.idleChatter),not o.idleChatter)
        action("voice","Mute Lyra" if o.voice else "Unmute Lyra",o.toggle_voice,not o.voice)
        panel.setFixedSize(layout.sizeHint())
        rect=o.doll.geometry()
        # The buttons tuck under her boots or above her head near the footer.
        x=rect.center().x()-panel.width()//2
        y=rect.bottom()+5
        if y+panel.height()>w.height()-52:
            y=rect.top()-panel.height()-5
        panel.move(max(6,min(x,w.width()-panel.width()-6)),max(6,y))
        panel.show()
        panel.raise_()
        if not o.doll.underMouse():
            first.setFocus()
        QApplication.instance().installEventFilter(self)
