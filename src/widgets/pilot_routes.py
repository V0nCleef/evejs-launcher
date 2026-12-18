"""Read-only inventory browser. A selection carries local keys only, never a save payload."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QSize, QRectF, QTimer, QEasingCurve, QVariantAnimation
from PyQt6.QtGui import QPainter, QColor, QFont, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QAbstractButton, QWidget, QScrollArea, QHBoxLayout, QSizePolicy
from ..core import pilot_roster as model
from .pilot_surface import tint, line
from .pilot_text import tr


class InventoryTarget(QAbstractButton):
    def __init__(self, rail, i, data):
        super().__init__(rail.strip)
        self.rail = rail
        self.i = i
        self.anchor = rail.view.destination.itemData(i)
        self.entry = data
        self.issue = ""
        self.heat = 0.
        self.highlighted = False
        self.is_current = False
        self.setProperty("i18nIgnore", True)
        self.setAccessibleName(rail.view.destination.itemText(i))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.setMinimumWidth(172)
        self.blend = QVariantAnimation(self)
        self.blend.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.blend.setDuration(190)
        self.blend.valueChanged.connect(self.present)
        self.clicked.connect(lambda:rail.activate(self))
        if self.entry is not None:
            self.title = model.clean(data["name"])
            self.kind = model.edition(data["settings"])
            self.meta = self.accessibleName().rsplit("  ·  ",2)
            self.detail = model.version(data)+"  ·  "+self.meta[-1]
        else:
            self.title, self.kind, self.detail = "Add playthrough", tr("dest"), "New or existing"

    def sizeHint(self):
        return QSize(240,60)

    def enterEvent(self,e):
        super().enterEvent(e)
        self.rail.focused(self)

    def leaveEvent(self,e):
        super().leaveEvent(e)
        if not self.hasFocus():
            self.rail.cool()

    def focusInEvent(self,e):
        super().focusInEvent(e)
        self.rail.ensureWidgetVisible(self,6,0)
        self.rail.focused(self)

    def focusOutEvent(self,e):
        super().focusOutEvent(e)
        if not self.underMouse():
            self.rail.cool()

    def keyPressEvent(self,e):
        delta = {Qt.Key.Key_Left:-1, Qt.Key.Key_Right:1}.get(e.key())
        if delta:
            index = (self.i + delta) % len(self.rail.buttons)
            self.rail.buttons[index].setFocus(Qt.FocusReason.TabFocusReason)
            e.accept()
        elif e.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter):
            self.click()
            e.accept()
        else:
            super().keyPressEvent(e)

    def present(self,value):
        self.heat = float(value)
        self.setMinimumWidth(172+round(60*self.heat))
        self.rail.fit_items()
        self.rail.row_layout.setStretch(self.i,100+round(48*self.heat))
        self.update()

    def expand(self,wanted):
        if self.highlighted == wanted:
            return
        self.highlighted = wanted
        self.blend.stop()
        v = float(wanted)
        host = self.rail.view.host()
        store = getattr(host,"prefs",None)
        reduced = bool(getattr(host, "_pref_reduced", False))
        if store is not None:
            default = not getattr(host, "_cfg", {}).get("animations_enabled", True)
            reduced |= str(store.value("reduced",default)).lower() in ("true","1","on")
            reduced |= str(store.value("lyra/motion",True)).lower() in ("off","false","0")
        if reduced:
            self.present(v)
            return
        self.blend.setStartValue(self.heat)
        self.blend.setEndValue(v)
        self.blend.start()

    def paintEvent(self,event):
        p=QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r=QRectF(self.rect()).adjusted(1,1,-1,-1)
            w=r.width()
            chosen=self.is_current
            a=self.rail.view.world.accent
            pending=self.issue in ("storage","unverified","review")
            tone="#ff9d8a" if self.issue and not pending else a
            border=tint(tone,238 if chosen or self.hasFocus() else int(63+115*self.heat))
            box=QPainterPath()
            box.addRoundedRect(r,5,5)
            p.fillPath(box,QColor(11,18,26,207))
            p.fillPath(box,tint(tone,(26 if chosen else 3)+int(self.heat*18)))
            p.setPen(QPen(border,1.3 if chosen else 1))
            p.drawPath(box)
            if chosen:
                p.fillRect(10,self.height()-3,int(min(w-18,62+45*self.heat)),2,QColor(tone))
            line(p,self.kind.upper(),QRectF(11,4,w-38,15),10,QColor(tone),QFont.Weight.DemiBold)
            line(p,self.title,QRectF(10,19,w-17,20),14,QColor("#f4f6fb"),QFont.Weight.DemiBold)
            line(p,self.detail,QRectF(11,39,w-18,17),11,QColor("#c1cdd7"))
            indicator="!" if self.issue and not pending else ("?" if self.issue else ("●" if chosen else ""))
            line(p,indicator,QRectF(w-24,3,14,16),12,QColor("#ffcc83" if pending else tone),QFont.Weight.Bold,True)
        finally:
            p.end()


class Destinations(QScrollArea):
    """The compact picker stays available even if a world cannot receive an import."""
    def __init__(self,view):
        super().__init__(view)
        self.view=view
        self.setProperty("i18nIgnore",True)
        self.setObjectName("pilotTargets")
        self.setStyleSheet("QScrollArea#pilotTargets { border:none; background:transparent; }")
        self.viewport().setAutoFillBackground(False)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedHeight(74)
        self.strip=QWidget()
        self.row_layout=QHBoxLayout(self.strip)
        self.row_layout.setSizeConstraint(QHBoxLayout.SizeConstraint.SetNoConstraint)
        self.row_layout.setContentsMargins(0,0,0,0)
        self.row_layout.setSpacing(6)
        self.setWidget(self.strip)
        self.strip.setAutoFillBackground(False)
        self.buttons=[]
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(125)
        self.timer.timeout.connect(lambda:self.focused(None))
        self.token=None

    def rebuild(self):
        self.timer.stop()
        self.token=object()
        while self.row_layout.count():
            w=self.row_layout.takeAt(0).widget()
            w.blend.stop()
            w.hide()
            w.deleteLater()
        self.buttons.clear()
        v=self.view
        self.setAccessibleName(tr("dest"))
        index={e["id"]:e for e in v.worlds}
        for i in range(v.destination.count()):
            target=InventoryTarget(self,i,index.get(v.destination.itemData(i)))
            self.buttons.append(target)
            self.row_layout.addWidget(target,100)
        self.fit_items()
        self.setVisible(bool(self.buttons))
        self.update_selection()

    def fit_items(self):
        required=sum(w.minimumWidth() for w in self.buttons)+max(0,len(self.buttons)-1)*self.row_layout.spacing()
        self.strip.setMinimumWidth(required)

    def update_selection(self):
        v=self.view
        chosen=[p for p in v.rows if p.identity in v.selected]
        concerned={p.identity for p in chosen if
                   (p.issue or any(code in ("escrow","restricted","wallet","shared","shipMismatch")
                                   for code in v.findings.get(p.identity,())))}
        for ident,card in v.tiles.items():
            card.setProperty("attention",ident in concerned or bool(getattr(card, "initial_warning", False)))
            card.update()
        for target in self.buttons:
            target.is_current=target.i==v.destination.currentIndex()
            status=""
            if chosen and target.entry is not None:
                status=model.assess(chosen[:1],v.source(),target.entry,
                                    v.page.busy or not model.available(v.host()))[0][2]
                if status=="unverified" and concerned:
                    status="blocked"
            target.issue=status
            hint=target.accessibleName()
            if status:hint+="\n"+tr("attention" if status=="blocked" else status)
            target.setAccessibleDescription(hint)
            target.setToolTip(hint)
            target.update()

    def activate(self,target):
        if target not in self.buttons or not self.view.safe():
            self.view.sync()
            return
        if self.view.destination.itemData(target.i)!=target.anchor:
            self.view.sync()
            return
        if target.entry is None:
            self.view.host()._installation_bar.add()
            return
        self.view.destination.setCurrentIndex(target.i)
        self.update_selection()
        if self.view.selected:
            self.view.evaluate()

    def hover_at(self,global_point):
        # Expose off-screen playthroughs while carrying a pilot across a long row.
        margin=24
        at=self.viewport().mapFromGlobal(global_point)
        bar=self.horizontalScrollBar()
        if self.viewport().rect().contains(at) and bar.maximum():
            if at.x()<margin:bar.setValue(bar.value()-margin)
            elif at.x()>self.viewport().width()-margin:bar.setValue(bar.value()+margin)
        local=self.viewport().mapFromGlobal(global_point)
        if self.viewport().rect().contains(local):
            for button in self.buttons:
                if button.rect().contains(button.mapFromGlobal(global_point)):
                    self.focused(button)
                    return button
        self.cool()
        return None

    def cool(self):
        self.timer.start()

    def focused(self,target):
        self.timer.stop()
        for item in self.buttons:
            item.expand(item is target)

    def hideEvent(self,event):
        super().hideEvent(event)
        self.timer.stop()
        for target in self.buttons:
            target.blend.stop()
            target.highlighted=False
            target.present(0.)


class PilotAction:
    """Hold, double click and a local review gesture. No operating-system drag data."""
    def setup_gesture(self,view):
        self._board=view
        self.initial_warning=bool(self.property("attention"))
        self._gesture=None
        self._moved=False
        self._read=False
        self._inspect_timer=QTimer(self)
        self._inspect_timer.setSingleShot(True)
        self._inspect_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._inspect_timer.setInterval(650)
        self._inspect_timer.timeout.connect(self._hold_card)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _live(self):
        v=self._board
        if (not self.isVisible() or not self.isEnabled() or v.page.busy or self._gesture is None
                or self._gesture[1] is not v.destinations.token
                or v.tiles.get(self.identity) is not self or not v.safe()):
            return False
        return True

    def _hold_card(self):
        if self._live() and not self._moved and not self._read:
            self._read=True
            self._board.inspect(self)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self._gesture=(event.globalPosition().toPoint(),self._board.destinations.token)
            self._read=self._moved=False
            self._inspect_timer.start()
            event.accept()
        else:
            self._cancel_gesture()
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self._inspect_timer.stop()
            self._gesture=(event.globalPosition().toPoint(),self._board.destinations.token)
            self._moved=False
            self._read=False
            self._hold_card()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self,event):
        if (self._gesture is None or self._read or not event.buttons() & Qt.MouseButton.LeftButton):
            return super().mouseMoveEvent(event)
        point=event.globalPosition().toPoint()
        if not self._moved and (point-self._gesture[0]).manhattanLength()>=QApplication.startDragDistance():
            self._inspect_timer.stop()
            if not self._live():
                self._cancel_gesture()
                return
            self._moved=True
            self._board.destinations.show_sheet(False)
            if not self.select.isChecked():
                self.select.setChecked(True)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        if self._moved:
            self._board.destinations.drag_at(point,self)
        event.accept()

    def _cancel_gesture(self):
        self._gesture=None
        self._inspect_timer.stop()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._board.destinations.stop_scroll()
        self._board.destinations.cool()

    def mouseReleaseEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton or self._gesture is None:
            return super().mouseReleaseEvent(event)
        current=self._live()
        moved,seen=self._moved,self._read
        v=self._board
        pt=event.globalPosition().toPoint()
        self._cancel_gesture()
        if current and moved and self.identity in v.selected:
            # Reviewing a failed or untested route never transfers a character.
            target=v.destinations.hover_at(pt)
            if target is not None:
                v.destinations.activate(target)
                v.destinations.cool()
        elif current and not seen and self.rect().contains(event.position().toPoint()):
            self.select.toggle()
        event.accept()

    def hideEvent(self,event):
        if hasattr(self,"_inspect_timer"):
            self._cancel_gesture()
        super().hideEvent(event)
