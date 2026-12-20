"""Orbit Home. Render the launcher's existing guarded Home and Characters controls."""
from time import monotonic
from orbit_i18n import tr
import empires
from empires import ease

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import QAbstractButton, QMenu, QWidget


_THEMES = {
    # scene, sky, panel, line, text, muted, signal
    "Orbit": ("ship", "#040a11", "#0e1925", "#2a3948", "#eff6ff", "#b4c5d6", "#75d7ff"),
    "Ember": ("ember", "#11090d", "#291917", "#634235", "#fff4df", "#e0c2ae", "#ffd099"),
    "Meridian": ("station", "#03131b", "#09252e", "#21505c", "#eaffff", "#a4ced6", "#87f4de"),
}
_STATES = {"online": "#56ebbc", "failed": "#ff8378", "offline": "#a7bdcf"}
_CENTER = Qt.AlignmentFlag.AlignCenter
_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


def _font(size, weight=600, spacing=0, family="Segoe UI"):
    f = QFont(family)
    f.setPixelSize(int(size))
    f.setWeight(QFont.Weight(weight))
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def _fade(color, alpha):
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def _tint(base, accent, strength):
    a = QColor(base)
    return QColor(*[round(i * (1 - strength) + j * strength)
                    for i, j in zip(a.getRgb()[:3], accent.getRgb()[:3])]).name()


def _icon(p, kind, color, x, y, size=16):
    p.save()
    p.translate(x, y)
    p.scale(size / 16, size / 16)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(color, 1.3, cap=Qt.PenCapStyle.RoundCap))
    if kind == "play":
        p.setBrush(color)
        p.drawPolygon(QPolygonF([QPointF(3, 1), QPointF(14, 8), QPointF(3, 15)]))
    elif kind == "stop":
        p.setBrush(color)
        p.drawRoundedRect(QRectF(2,2,12,12),1.6,1.6)
    elif kind == "stack":
        p.drawLine(8, 1, 8, 7)
        p.drawArc(QRectF(1.5, 2, 13, 13), 127 * 16, 286 * 16)
    elif kind == "group":
        p.drawEllipse(2, 1, 6, 6)
        p.drawArc(0, 9, 10, 10, 0, 180 * 16)
        p.drawArc(8, 1, 6, 6, -85 * 16, 170 * 16)
        p.drawArc(6, 9, 9, 10, 0, 70 * 16)
    elif kind == "style":
        for i, t in enumerate((5, 11, 6)):
            h = i * 5 + 3
            p.drawLine(1, h, t - 2, h)
            p.drawLine(t + 2, h, 15, h)
            p.drawEllipse(QPointF(t, h), 1.6, 1.6)
    elif kind == "server":
        for top in (2, 9):
            p.drawRect(1, top, 14, 5)
            p.drawPoint(4, top + 2)
    elif kind == "ship":
        p.drawPolyline(QPolygonF(QPointF(a, b) for a, b in (
            (1, 10), (10, 3), (9, 6), (15, 5), (6, 13), (7, 9), (1, 10)
        )))
    p.restore()


class _Button(QAbstractButton):
    def __init__(self, deck, kind, action, text=""):
        super().__init__(deck)
        self.deck = deck
        self.kind = kind
        self.setText(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clicked.connect(action)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = self.deck
        d.reveal(p,getattr(self,'arrival',.34))
        _, sky, panel, line, fg, muted, _ = d.palette_data
        hot = self.isEnabled() and (self.underMouse() or self.hasFocus())
        accent = d.accent
        main = self.kind == d.primary and self.isEnabled()
        text = QColor(muted if self.isEnabled() else "#81909d")
        if main:
            text = QColor("#08111a" if accent.lightness() > 107 else "#ffffff")
        elif hot:
            text = accent
        elif self.isEnabled():
            text = QColor(fg)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        if self.kind != "all" or hot:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, accent.lighter(123 if hot else 111) if main else _fade(panel, 244))
            g.setColorAt(1, accent if main else _fade(sky, 221))
            p.setBrush(g)
            p.setPen(QPen(QColor(fg) if self.hasFocus() else
                          accent.lighter(126) if hot or main else QColor(line), 1))
            if main and d.look == "Orbit":
                p.drawPolygon(QPolygonF([r.topLeft(), r.topRight(),
                    r.bottomRight() - QPointF(0, 9), r.bottomRight() - QPointF(9, 0),
                    r.bottomLeft()]))
            else:
                radius = 3 if d.look == "Orbit" else 0
                p.drawRoundedRect(r, radius, radius)
        if self.isDown():
            p.translate(0, 1)
        if self.kind in ("prev", "next"):
            p.translate(r.center())
            p.setPen(QPen(text, 1.5, cap=Qt.PenCapStyle.RoundCap))
            sign = 1 if self.kind == "next" else -1
            p.drawPolyline(QPolygonF([QPointF(-2 * sign, -5), QPointF(3 * sign, 0),
                                     QPointF(-2 * sign, 5)]))
            return
        hero = self.kind in ("stack", "play")
        icon = self.kind in ("stack", "play", "group", "style", "server") or (
            self.kind == "pilot" and self.isEnabled())
        p.setFont(_font(13 if hero else 12, 700 if hero else 600, 1 if hero else .4))
        gap = (26 if hero else 21) if icon else 0
        if self.kind in ("style","server") and p.fontMetrics().horizontalAdvance(self.text())>self.width()-gap-16:
            icon=False
            gap=0
            if p.fontMetrics().horizontalAdvance(self.text())>self.width()-16:
                p.setFont(_font(11,600))
        label = p.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight,
                                           max(0, self.width() - gap - 16))
        if icon:
            start = (self.width() - p.fontMetrics().horizontalAdvance(label) - gap) / 2
            s = 15 if hero else 11 if self.kind == "pilot" else 14
            glyph = "play" if self.kind == "pilot" else self.kind
            if self.kind == "play" and d.lab and (d.flight.stage or d.flight.running):
                glyph = "stop"
            _icon(p, glyph, text,
                  start, (self.height() - s) / 2, s)
        p.setPen(text)
        p.drawText(r.adjusted(gap, 0, 0, 0), _CENTER, label)
        if self.kind == "group":
            x, y = r.right()-13, r.center().y()
            p.setPen(QPen(text, 1.3))
            p.drawPolyline(QPolygonF([QPointF(x-3,y-1),QPointF(x,y+2),QPointF(x+3,y-1)]))


class _Pilot(_Button):
    """The bio opens stock details. The separate lower control only launches."""
    def __init__(self, deck):
        super().__init__(deck, "bio", self.details)
        self.launch = _Button(deck, "pilot", self.start)
        self.key = self.source = self.info = self.portrait = self.action_id = None
        self.pressed.connect(self._remember_details)
        self.launch.pressed.connect(self._remember)

    def _remember(self):
        self.pressed_target = self.action_id

    def _remember_details(self):
        self.detail_target = self.action_id

    def bind(self, card):
        if card is None:
            self.key = self.source = self.info = self.portrait = self.action_id = None
            self.launch.setEnabled(False)
            self.launch.setAccessibleName("")
            self.setAccessibleName("")
            self.setToolTip("")
            return
        key = (card.username, card.char_id)
        self.key = key
        self.source = card
        self.action_id = (self.deck.scope, self.deck.runtime_id, key, card,
                          self.deck.characters._row_identities.get(key), card.char_name)
        btn = card._launch_btn
        self.launch.setEnabled(self.deck.can_dispatch(btn))
        self.launch.setText(btn.text().upper())
        self.launch.setToolTip(btn.toolTip())
        self.launch.setAccessibleName(f"{btn.text()} · {card.char_name}")
        portrait = card._portrait_pixmap
        info = (card.char_name, card.ship, tr("PREVIEW") if self.deck.lab else card._status_label.text(),
                portrait.cacheKey() if portrait else None, card._status.value)
        if info != self.info:
            self.info, self.portrait = info, portrait
            self.setAccessibleName(f"{card.char_name} · {card.ship} · {info[2]}")
            self.setToolTip(self.accessibleName())
            self.update()

    def start(self):
        self.deck.refresh()
        if self.action_id and self.action_id == self.pressed_target and self.launch.isEnabled():
            self.source._launch_btn.click()
        self.pressed_target = None
        self.deck.refresh()

    def details(self):
        page = self.deck.characters
        self.deck.refresh()
        if self.action_id and self.action_id == self.detail_target:
            self.deck.host.go_page(1)
            if (page.isVisible() and self.deck.same_target() and page._cards.get(self.key) is self.source and
                    page._selected_key != self.key):
                self.source._on_view_details()
        self.detail_target = None

    def paintEvent(self, event):
        if not self.info:
            return
        d = self.deck
        _, sky, panel, line, fg, muted, signal = d.palette_data
        name, ship, state, _, status = self.info
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        d.reveal(p,getattr(self,'arrival',.8))
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, QColor(panel).lighter(117))
        g.setColorAt(1, QColor(panel).darker(120))
        p.setBrush(g)
        p.setPen(d.accent if self.hasFocus() or self.underMouse() else QColor(line))
        radius = 4 if d.look == "Orbit" else 0
        p.drawRoundedRect(QRectF(.5, .5, w - 1, h), radius, radius)
        if d.look != "Orbit":
            p.setPen(QPen(_fade(d.accent, 160), 2))
            if d.look == "Ember":
                p.drawLine(0, 1, w, 1)
            else:
                p.drawLine(1, 0, 1, h)
        margin = 15 if w > 275 else 10
        side = min(h - 2 * margin, int(w * .29))
        rect = QRectF(margin, (h - side) / 2, side, side)
        path = QPainterPath()
        if d.look == "Ember":
            path.addEllipse(rect)
        else:
            path.addRoundedRect(rect, 2, 2)
        p.save()
        p.setClipPath(path)
        if self.portrait and not self.portrait.isNull():
            p.drawPixmap(rect, self.portrait, QRectF(self.portrait.rect()))
        else:
            p.fillRect(rect, QColor(sky))
            p.setFont(_font(side * .32, 300, 1))
            p.setPen(QColor(signal))
            p.drawText(rect, _CENTER, "".join(s[0] for s in name.split()[:2]).upper())
        p.restore()
        p.setPen(QColor(line).lighter(155))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        x = side + 2 * margin
        color = QColor({"running": "#56ebbc", "launching": "#ffbe72",
                        "error": "#ff8378"}.get(status, signal))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(x + 2, h / 2 - 25), 2.4, 2.4)
        _icon(p, "ship", QColor(muted), x, h / 2 + 17, 15)
        serif = d.look == "Ember"
        for value, y, offset, ink, font in (
            (state, -25, 11, color, _font(10, 700, 1.4)),
            (name, 0, 0, QColor(fg), _font(19 if w >= 270 else 16, 500 if serif else 700,
                                         0, "Georgia" if serif else "Segoe UI")),
            (ship, 25, 21, QColor(muted), _font(13, 400)),
        ):
            p.setPen(ink)
            p.setFont(font)
            width = max(0, w - x - offset - 8)
            p.drawText(QRectF(x + offset, h / 2 + y - 13, width, 26), _LEFT,
                       p.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight, width))


from home_panel import HomePanel
from world_readout import WorldCard

class Deck(QWidget):
    """Home view for both launcher editions, with no I/O beyond the bundled art."""

    def __init__(self, window):
        super().__init__(window)
        self.host = window
        self.station_view=bool(getattr(window,'special',False))
        self.elapsed=3.
        self.animate=QTimer(self,interval=30)
        self.animate.timeout.connect(self.advance)
        self.started=False
        self.lab = bool(getattr(window, "lab_mode", False))
        self.home = window._home_page
        self.characters = window._characters_page
        self.index = 0
        self.last = self.scope = None
        self.primary = "play"
        self.launch = _Button(self, "play", self._launch)
        self.stack = _Button(self, "stack", self._stack)
        self.monitor = _Button(self, "monitor", lambda: None)
        self.monitor.hide()
        self.launch.pressed.connect(self._remember_launch)
        self.stack.pressed.connect(self._remember_stack)
        self.group = _Button(self, "group", self._groups)
        self.all = _Button(self, "all", lambda: window.go_page(1), "View all characters   →")
        self.back = _Button(self, "prev", lambda: self._turn(-1), "‹")
        self.next = _Button(self, "next", lambda: self._turn(1), "›")
        self.back.setAccessibleName("Previous pilots")
        self.next.setAccessibleName("Next pilots")
        self.pilots = [_Pilot(self) for _ in range(4)]
        self.empty = _Button(self, "group", self.open_empty)
        self.live_signals = HomePanel(self, WorldCard)
        if self.lab:
            from updates import FlightPreview
            self.flight=FlightPreview(self)
            self.services=[_Button(self,"server",lambda _,i=i:self.power(i)) for i in range(2)]
            self.overview=_Button(self,"all",self.detail)
            self.log=[]
            self.world=None
        for i,pilot in enumerate(self.pilots):
            pilot.arrival=pilot.launch.arrival=1.04+.095*i
        for button in (self.group,self.back,self.next,self.all,self.empty):button.arrival=.95
        if self.lab:
            for i,b in enumerate(self.services+[self.overview]):b.arrival=.55+i*.105
        self.timer = QTimer(self)
        self.timer.setInterval(350)
        self.timer.timeout.connect(self.refresh)
        self.restyle("Orbit", "#ffab46")
        self.refresh()

    def draw_summary(self,p,x,width,rail):
        _,sky,panel,line,fg,muted,signal=self.palette_data
        y=self.strip_y
        height=rail-15-y
        col=width//5
        p.save()
        p.setOpacity(ease((self.elapsed-.33)/.44))
        p.fillRect(x,y,width,height,_fade(panel,228))
        p.fillRect(x,y,width,1,QColor(line))
        def txt(left,top,span,label,px,ink,weight=600):
            p.setOpacity(ease((self.elapsed-.45-.10*max(0,(left-x)//col))/.4))
            p.setFont(_font(px,weight))
            p.setPen(QColor(ink))
            p.drawText(QRectF(left,top,span,px+9),_LEFT,p.fontMetrics().elidedText(label,Qt.TextElideMode.ElideRight,span))
        if self.flight.stage:
            f = self.flight
            ink = '#77e0bb' if f.running else self.accent.name()
            txt(x+18,y+10,width-40,tr('FLIGHT REHEARSAL')+'    /    0%d   —   03'%f.stage,11,ink)
            txt(x+18,y+height*.48-12,width//3-22,tr(f.title),21,fg)
            txt(x+width//3,y+height*.48-9,width*2//3-42,tr(f.detail),15,muted,400)
            p.setOpacity(1.)
            for i in range(3):
                span=(width-48)/3
                p.fillRect(QRectF(x+18+i*(span+6),y+height-13,span,3),QColor(ink if i<f.stage else line))
            p.restore()
            return
        for i,title in enumerate(('GAME SERVER','MARKET','NPC PILOTS   /   SAMPLE' if self.host.special else 'CLIENTS','RECENT ACTIVITY')):
            left=x+col*i
            p.setOpacity(ease((self.elapsed-.4-i*.10)/.42))
            if i:p.fillRect(left,y+12,1,height-24,QColor(line))
            txt(left+16,y+7,col-22,tr(title),11,muted)
        for i,on in enumerate(self.simulated):
            left=x+col*i+16
            ink='#77e0bb' if on else muted
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(ink))
            p.drawEllipse(QPointF(left+4,y+height*.42),4,4)
            txt(left+19,y+height*.42-15,col-40,tr('Online' if on else 'Offline'),19,ink)
        label=tr('{n} running',n=self.flight.clients)
        if self.host.special and self.simulated[0]:
            value=getattr(getattr(self.host._lu_page,'inspection',None),'population',None)
            label=tr('{n} configured',n=f'{value:,}') if value is not None else tr('Not configured')
        if not self.simulated[0]:label=tr('Offline')
        txt(x+2*col+16,y+height*.42-15,col-22,label,17,fg)
        for i,(stamp,source,values) in enumerate(self.log[:3 if height>=115 else 2]):
            entry=stamp+'    '+tr(source,**values)
            txt(x+3*col+16,y+32+i*24,width-3*col-28,entry,13,fg if not i else muted,400)
        p.restore()

    def reveal(self,p,delay):
        if self.elapsed>=2:return
        f=ease((self.elapsed-delay)/.44)
        p.setOpacity(f)
        p.translate(0,10*(1-f))

    def arrive(self):
        self.started=True
        self.elapsed=0.
        self.next_change=24.
        self.resume_motion()

    def resume_motion(self):
        if getattr(self.host,'_pref_reduced',False):
            self.animate.stop()
            self.elapsed=3.
        elif self.isVisible():
            self.stamp=monotonic()
            self.animate.start(26 if self.elapsed<2 else 500)
        self.update()
        for b in self.findChildren(_Button):b.update()

    def next_still(self):
        if getattr(self, "film", None) and self.film.name:
            self.film.advance()
            return
        self.next_plate()

    def next_plate(self):
        self.still_index = empires.frame_index(
            self.race, self.station_view, self.still_index + 1
        ) or 0
        self.next_change=self.elapsed+24
        self.update()

    def advance(self):
        now=monotonic()
        old=self.elapsed
        self.elapsed+=min(.14 if old<2 else 1.,now-self.stamp)
        self.stamp=now
        if old<2:
            self.update()
            self.live_signals.update()
            for b in self.findChildren(_Button):b.update()
            if self.elapsed>=2:self.animate.setInterval(500)
        else:
            if self.elapsed>=self.next_change and not (getattr(self, "film", None) and self.film.name):
                self.next_still()

    def open_empty(self):
        if self.lab and getattr(self.host,'empty_start',False):
            self.host.add_crew()
            self.record('Sample pilots loaded')
        else:self.host.go_page(1)

    def detail(self):
        self.host.go_page(5 if self.host.special else 1)

    def record(self,text,**values):
        from datetime import datetime
        self.log.insert(0,(datetime.now().strftime('%H:%M'),text,values))
        del self.log[3:]
        self.update()

    def power(self,i):
        if not self.lab or self.world is not self.host.studio.current:return
        if self.flight.stage:return
        if i==0 and self.flight.running:
            self.flight.clear()
            self.log.clear()
        self.simulated[i]=not self.simulated[i]
        self.record(('Game server','Market')[i]+(' started' if self.simulated[i] else ' stopped'))
        self.host.cue('switch')
        self.controls()

    def controls(self):
        from src.core.service_status import ServiceState
        if self.world is not self.host.studio.current:
            self.flight.clear()
            self.world=self.host.studio.current
            self.simulated=[self.world.get('auto_start_'+key,True) for key in ('server','market')]
            self.log=[]
            self.record('Opened {name}',name=self.world['name'])
        bar=self.host._status_bar
        bar.set_client_count(self.flight.clients)
        self.host.lyra.set_client_count(self.flight.clients)
        self.launch.setText(tr(self.flight.action).upper())
        self.launch.setAccessibleName(tr(self.flight.action))
        self.launch.setToolTip(tr('{action} in the offline Lab',action=tr(self.flight.action)))
        self.overview.setVisible(not self.flight.stage and self.simulated[0])
        for i,(label,set_state) in enumerate((('server',bar.set_server_state),('market',bar.set_market_state))):
            on=self.simulated[i]
            self.services[i].setVisible(not self.flight.stage)
            self.services[i].setText(tr(('Stop ' if on else 'Start ')+label))
            self.services[i].setToolTip(self.services[i].text()+' · '+tr('Simulate this action in the offline Lab'))
            set_state(ServiceState.ONLINE if on else ServiceState.OFFLINE)
        self.overview.setText(tr('Universe overview   →' if self.host.special else 'Characters   →'))
        self.update()

    def restyle(self, layout: str, accent: str):
        self.look = layout if layout in _THEMES else "Orbit"
        self.palette_data = _THEMES[self.look]
        self.accent = QColor(accent)
        if not self.accent.isValid():
            self.accent = QColor("#ffab46")
        self.tinted = True
        self._scene = 'station' if self.station_view else 'ship'
        self.race=getattr(self.host,'empire','Amarr')
        ink,bg,border=empires.PALETTES[self.race]
        self.palette_data=(self._scene,QColor(bg).darker(212).name(),bg,border,
                           '#f3f6fa',_tint('#b9c9d4',QColor(ink),.20),ink)
        self.live_signals.update()
        self.art=empires.header(self.race,self.station_view)
        self._plate_key = None
        if getattr(self, "film", None):
            self.film.sync()
        self.still_index = empires.frame_index(self.race, self.station_view, 0) or 0
        self.next_change=self.elapsed+24
        self._arrange()
        self.update()
        for button in self.findChildren(_Button):
            button.update()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start()
        if not self.started:self.arrive()
        else:self.resume_motion()

    def hideEvent(self, event):
        self.timer.stop()
        self.animate.stop()
        super().hideEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()

    def _target(self):
        host = self.host
        snapshot = getattr(host, "_runtime_snapshot", None)
        return (host._installation_bar.selector.currentData(),
                getattr(host, "_settings_generation", None), getattr(host, "_monitor_generation", None),
                getattr(snapshot, "target_identity", None), getattr(snapshot, "settings_identity", None),
                getattr(snapshot, "monitor_generation", None),
                getattr(getattr(host, "_data_selection", None), "target_identity", None),
                self.home.group_combo.currentData(), self.home._group_state.selected_group)

    def _runtime_id(self):
        # Snapshot timestamps and progress change on every tick. Compare only
        # actual service identity, ownership and policy across a click.
        snapshot = getattr(self.host, "_runtime_snapshot", None)
        return tuple(getattr(snapshot, attr, None) for attr in (
            "backend", "docker_control_policy", "game_owned", "market_owned",
            "game_pid", "market_pid", "game_container", "market_container", "game_runtime_identity",
        ))

    def can_dispatch(self, source):
        # isVisible() is false for *all* stock controls while Home is behind
        # Deck. isHidden() also sees a control explicitly retired by its owner.
        return (not self.lab and not getattr(self.host, "_lu_chooser_open", False)
                and not getattr(self.host, "_close_in_progress", False)
                and not source.isHidden() and source.isEnabled())

    def same_target(self):
        return self.scope == self._target()

    # Each press retains the operation the user saw. Never reinterpret a release
    # as a different command if the underlying control changed during the click.
    def _remember_launch(self):
        self._launch_press = self._launch_id

    def _remember_stack(self):
        self._stack_press = self._stack_id

    def _launch(self):
        if self.lab and hasattr(self.host,'studio'):
            from updates import flight_preview
            return flight_preview(self.host)
        self.refresh()
        if self.launch.isEnabled() and self._launch_press == self._launch_id:
            self.home.btn_launch_all.click()
        self._launch_press = None
        self.refresh()

    def _stack(self):
        if self.lab and hasattr(self.host,'studio'):
            from updates import rehearsal
            return rehearsal(self.host)
        self.refresh()
        if self.stack.isEnabled() and self._stack_press == self._stack_id:
            self.home.btn_start_servers.click()
        self._stack_press = None
        self.refresh()

    def _groups(self):
        combo = self.home.group_combo
        scope = self.scope
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu {{ background: {self.palette_data[2]}; color: {self.palette_data[4]};"
            f"border: 1px solid {self.palette_data[3]}; padding: 5px; }}"
            "QMenu::item { padding: 8px 26px; }"
            f"QMenu::item:selected {{ color: {self.accent.name()}; background: {self.palette_data[1]}; }}"
        )
        for i in range(combo.count()):
            if not combo.itemText(i):
                menu.addSeparator()
                continue
            item = menu.addAction(combo.itemText(i).replace("&", "&&"))
            item.setData(combo.itemData(i))
            item.setCheckable(True)
            item.setChecked(i == combo.currentIndex())
            item.setEnabled(bool(combo.model().flags(combo.model().index(i, 0))
                                 & Qt.ItemFlag.ItemIsEnabled))
        item = menu.exec(self.group.mapToGlobal(self.group.rect().bottomLeft()))
        if item and combo.isEnabled() and not combo.isHidden() and self._target() == scope:
            i = combo.findData(item.data())
            if (i >= 0 and combo.itemText(i).replace("&", "&&") == item.text()
                    and combo.model().flags(combo.model().index(i, 0)) & Qt.ItemFlag.ItemIsEnabled):
                combo.setCurrentIndex(i)
        menu.deleteLater()
        self.refresh()

    def _turn(self, step):
        self.index += step
        self.refresh()

    def refresh(self):
        home = self.home
        scope = self._target()
        if scope != self.scope:
            self.index = 0
            self.scope = scope
        combo = home.group_combo
        self.group.setEnabled(combo.isEnabled() and not combo.isHidden())
        self.group.setText((combo.currentText() or tr("All visible")) + "      ")
        self.group.setToolTip(combo.currentText() or combo.toolTip())
        play, stack = home.btn_launch_all, home.btn_start_servers
        self.runtime_id = self._runtime_id()
        self._stack_id = (scope, self.runtime_id, home._stack_action, stack.text(),
                          getattr(getattr(self.host, "_runtime_snapshot", None), "startup_started_ns", None))
        self.primary = ("stack" if stack.isEnabled() and home._stack_action == "start"
                        and not home._launch_in_progress else "play")
        for proxy, source in ((self.launch, play), (self.stack, stack)):
            proxy.setEnabled(self.can_dispatch(source))
            label = source.text()
            if source is stack and getattr(self.host, "_waiting_for_lu_boot", False):
                proxy.setEnabled(False)
                proxy.setText(tr("Waiting for LU…").upper())
                detail = tr("Cancellation requested. Living Universe must finish its startup save before Game and Market can stop.")
                proxy.setToolTip(detail)
                proxy.setAccessibleDescription(detail)
                continue
            if source is play and home._launch_in_progress:
                label = tr("Cancel")+"  ·  " + label
            proxy.setText(label.upper())
            proxy.setToolTip(label + "\n" + source.toolTip() if source.toolTip() else label)
            proxy.setAccessibleDescription(source.toolTip())

        if self.lab and hasattr(self.host,'studio'):
            if self.world is not self.host.studio.current:self.controls()
            self.primary='play'
            for proxy,source_label in ((self.launch,self.flight.action),(self.stack,'Preview update')):
                label=tr(source_label)
                proxy.setEnabled(True);proxy.setText(label.upper())
                proxy.setAccessibleName(label)
                proxy.setToolTip(tr('{action} in the offline Lab',action=label))
                proxy.setAccessibleDescription(tr("Offline rehearsal only"))
        # The grid's ordered pool already excludes hidden and banned pilots.
        # Group membership belongs to an exact (account, character) pair.
        page = self.characters
        group = page._group_state.selected_group
        members = {(m.account_id, m.character_id) for m in group.members} if group else None
        cards = []
        targets = []
        for username, character in page._rotation_pool:
            key = (username, character.char_id)
            row = page._row_identities.get(key)
            card = page._cards.get(key)
            if card is not None and row is not None and (members is None or row in members):
                cards.append(card)
                targets.append((row, username, card.char_name))
        if home._launch_in_progress:
            self._launch_id = (scope, "cancel", getattr(self.host, "_launch_queue", None))
        else:
            self._launch_id = (scope, "launch", self.runtime_id, play.text(), targets)
        self.index = max(0, min(self.index, (len(cards) - 1) // 4))
        visible = cards[self.index * 4:self.index * 4 + 4]
        for i, pilot in enumerate(self.pilots):
            pilot.bind(visible[i] if i < len(visible) else None)
            pilot.setVisible(i < len(visible))
            pilot.launch.setVisible(i < len(visible))
        self.back.setVisible(len(cards) > 4)
        self.next.setVisible(len(cards) > 4)
        self.back.setEnabled(self.index > 0)
        self.next.setEnabled(self.index * 4 + 4 < len(cards))
        self.empty.setVisible(not cards)
        if not cards:
            if self.characters._data_error:
                message = "Roster unavailable   ·   View details"
            elif members is not None:
                message = "No pilots in this group   ·   Manage characters"
            else:
                message = "No visible pilots   ·   Open Characters"
            if self.lab and getattr(self.host,'empty_start',False):
                message='No characters yet     /     Load sample pilots   →'
            self.empty.setText(tr(message))
        selector = self.host._installation_bar.selector
        if self.live_signals is not None:
            # Authors can also open a stock EveJS playthrough. The controller
            # explicitly hides its LU strip for those installations. The whole
            # Operations page is in the background, so isVisible() is unsuitable.
            station = not self.host._lu_home_strip.isHidden()
            if self.station_view != station:
                self.station_view = station
                self.restyle(self.look, self.accent)
            self.live_signals.sync()
        summary = (selector.currentText() or "EveJS",
                   "OFFLINE LAB" if self.lab else home.overall_status_label.text(),
                   "offline" if self.lab else home.overall_status_label.property("state"),
                   _mode(home.services_card.mode_label.text()), len(cards), self.index,
                   self.primary, play.text(), stack.text(), self.group.text())
        if summary != self.last:
            self.last = summary
            self._arrange()
            self.launch.update()
            self.stack.update()
            self.update()

    def _arrange(self):
        w, h = self.width(), self.height()
        self.gutter = x = round(w * (.035 if self.look == "Meridian" else .05))
        inner = w - 2 * x
        bottom = h - min(46, int(h * .051))
        card_h = min(158, max(124, round(h * .196)))
        lip = round(card_h * .26)
        y = bottom - card_h
        gap = 14 if inner > 1070 else 10
        for i, pilot in enumerate(self.pilots):
            left = round(i * (inner + gap) / 4) + x
            right = round((i + 1) * (inner + gap) / 4) + x - gap
            pilot.setGeometry(left, y, right - left, card_h - lip)
            pilot.launch.setGeometry(left, bottom - lip, right - left, lip)
        self.empty.setGeometry(x, y, inner, card_h)
        self.rail = ry = y - 53
        self.all.setGeometry(w - x - 198, ry, 198, 35)
        self.next.setGeometry(w - x - 242, ry, 34, 35)
        self.back.setGeometry(w - x - 282, ry, 34, 35)
        self.group.setGeometry(x + 190, ry, min(228, max(158, 60 +
            QFontMetrics(_font(12)).horizontalAdvance(self.group.text()))), 35)
        self.title_size = size = min(int(w * (.065 if self.look == "Ember" else .054)),
                                     round(ry * .153), 106)
        self.mid = mid = int(ry * .41)
        if self.lab:
            strip=min(155,max(96,int(ry*.30)))
            self.strip_y=ry-strip-15
            self.title_size=size=min(size,max(29,round(self.strip_y*.18)))
            self.mid=mid=max(46,round(self.strip_y*.35))
            if self.strip_y<200:
                self.title_size=size=min(size,32)
                self.mid=mid=46
        by = mid + size // 2 + max(58, int(ry * .136))
        bh = max(44, min(54, int(h * .07)))
        # The compact service shelf lives directly above Quick Launch.
        # Keep its controls visible even while the console shortens the viewport.
        shelf = 82 if ry >= 330 else 76
        top = max(0, ry - shelf - (17 if ry>=330 else 9))
        self.live_signals.setGeometry(x,top,inner,shelf)
        if top < 230:
            size = self.title_size = max(22,min(size,round(top*.19)))
            bh = max(32,min(bh,round(top*.205)))
        by = min(by, top - bh - (18 if top>=240 else 9))
        self.mid = min(mid, by - size//2 - (48 if top>=240 else 42))
        if self.lab:
            bh=max(33,min(49,int(self.strip_y*.155)))
            by=self.strip_y-bh-max(10,int(self.strip_y*.10))
            col=inner//5
            for i,b in enumerate(self.services):
                b.setGeometry(x+i*col+14,ry-57,min(188,col-26),30)
            self.overview.setGeometry(x+2*col+6,ry-57,col+8,30)
        offset = x
        for button, minimum in ((self.launch, 202), (self.stack, 162)):
            text_width = QFontMetrics(_font(13, 700, 1)).horizontalAdvance(button.text())
            width = max(minimum, min(text_width + 62, round(w * .3)))
            button.setGeometry(offset, by, width, bh)
            offset += width + 12
        self.monitor.setGeometry(offset, by, max(1, min(173, x + inner - offset)), bh)

    def paintEvent(self, event):
        if not self.last:
            return
        title, status, state, mode, count, index = self.last[:6]
        w, h = self.width(), self.height()
        if self.lab:
            mode=('Docker' if self.host._docker_mode() else 'Native')+'   /   '+title
            title='Living Universe' if self.host.special else 'EveJS Classic'
            status=tr('OFFLINE LAB     /     SIMULATED SERVICES')
        elif self.live_signals is not None:
            name = title.removeprefix("Living Universe - " if self.station_view else "EveJS - ")
            title = "Living Universe" if self.station_view else "EveJS Classic"
            mode = name + "    │    " + mode
        x, ry, mid = self.gutter, self.rail, self.mid
        _, sky, panel, line, fg, muted, signal = self.palette_data
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(sky))
        band=self.strip_y if self.lab else ry
        # Reuse the static, device-resolution painting under the independent
        # particle layer. Keep only the current Home size and selection.
        if band > 0 and w > 0 and not (getattr(self, "film", None) and self.film.paint(p, w, band)):
            ratio = self.devicePixelRatioF()
            key = (self.race, self.station_view, self.still_index, w, band, ratio)
            if self._plate_key != key:
                plate = QPixmap(round(w * ratio), round(band * ratio))
                plate.setDevicePixelRatio(ratio)
                plate.fill(QColor(sky))
                brush = QPainter(plate)
                try:
                    empires.draw(brush, QRectF(0, 0, w, band), self.race, self.station_view, self.still_index)
                finally:
                    brush.end()
                self._plate, self._plate_key = plate, key
            p.drawPixmap(0, 0, self._plate)
        p.save()
        self.reveal(p,.04)
        size = self.title_size
        sy = max(16,mid - size // 2 - 22)
        ink = QColor(_STATES.get(state, "#ffc37a"))
        glow = QRadialGradient(x + 4, sy, 13)
        glow.setColorAt(0, _fade(ink, 100))
        glow.setColorAt(1, _fade(ink, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(x + 4, sy), 13, 13)
        p.setBrush(ink)
        p.drawEllipse(QPointF(x + 4, sy), 3.5, 3.5)
        p.setPen(ink)
        p.setFont(_font(12, 700, 2.2))
        p.drawText(QRectF(x + 21, sy - 14, w - x - 21, 28), _LEFT, status)

        serif = self.look == "Ember"
        family = "Georgia" if serif else "Segoe UI"
        title = title if serif else title.upper()
        first, space, last = title.partition(" ")
        def title_fonts(pixels):
            a = _font(pixels, 400 if serif else 300, 0 if serif else pixels * .048, family)
            b = _font(pixels, 400 if serif else 700, 0 if serif else pixels * .048, family)
            b.setItalic(serif)
            return a, b
        a, b = title_fonts(size)
        needed = QFontMetrics(a).horizontalAdvance(first + space) + QFontMetrics(b).horizontalAdvance(last)
        available = int(w * .46)
        if needed > available:
            size = max(29, int(size * available / needed))
            a, b = title_fonts(size)
        while size>22 and (QFontMetrics(a).horizontalAdvance(first + space) +
                           QFontMetrics(b).horizontalAdvance(last) + 4 > available):
            size-=1
            a,b=title_fonts(size)
        p.setFont(a)
        p.setPen(QColor(fg))
        tx = x - 4
        baseline = mid + size * .35
        first = p.fontMetrics().elidedText(first + space, Qt.TextElideMode.ElideRight, available)
        p.drawText(QPointF(tx, baseline), first)
        advance = p.fontMetrics().horizontalAdvance(first)
        p.setFont(b)
        if self.tinted:
            p.setPen(self.accent)
        elif serif:
            p.setPen(QColor("#ffddab"))
        p.drawText(QPointF(tx + advance, baseline), p.fontMetrics().elidedText(
            last, Qt.TextElideMode.ElideRight, max(0, available - advance)))
        y = mid + self.title_size // 2 + 23
        _icon(p, "server", QColor(muted), x, y - 8)
        p.setPen(QColor(muted))
        p.setFont(_font(14, 400))
        pilots=tr("1 visible pilot") if count==1 else tr("{n} visible pilots",n=count)
        p.drawText(QRectF(x + 26, y - 14, w - x - 26, 28), _LEFT,
                   p.fontMetrics().elidedText(f"{mode if self.lab or self.live_signals is not None else mode.title()}    │    "+pilots,Qt.TextElideMode.ElideRight,int(w*.57)))

        p.restore()
        if self.lab and self.world is not None:
            self.draw_summary(p,x,w-2*x,ry)
        p.setPen(QColor(fg))
        self.reveal(p,.85)
        p.setFont(_font(18, 700, 1.3, "Consolas" if self.look == "Meridian" else "Segoe UI"))
        quick=tr("QUICK LAUNCH")
        if p.fontMetrics().horizontalAdvance(quick)>180:p.setFont(_font(16,700,.4))
        p.drawText(QRectF(x, ry, 187, 35), _LEFT, quick)
        p.setPen(QColor(line))
        end = self.back.x() if count > 4 else self.all.x()
        p.drawLine(self.group.geometry().right() + 16, ry + 18, end - 16, ry + 18)

def _mode(label):
    import re
    key = label.upper()
    if key in ("NEXT START: VANILLA","NEXT START: MODDED"):
        return tr("Next start · {mode}",mode=tr(key.split(": ")[1].title()))
    running = re.fullmatch(r"RUNNING: (VANILLA|MODDED) · ([0-9]+) LOADER MOD\(S\)",key)
    if running:
        return tr("Running · {mode} · {n} mods",mode=tr(running[1].title()),n=running[2])
    for raw, message in (("INVALID MOD CONFIGURATION","Invalid mod configuration"),
                         ("DOCKER • MANAGED","Docker · Managed"),
                         ("DOCKER • CONNECT ONLY","Docker · Connect only")):
        if key == raw:
            return tr(message)
    return label
