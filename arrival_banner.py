"""A single entrance to the player's current EveJS playthrough."""
from math import sin, pi
from PyQt6.QtGui import QImage, QPolygonF
from PyQt6.QtCore import QElapsedTimer, QTimer, QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QFont, QFontMetricsF, QLinearGradient, QPainter,
                         QPainterPath, QPen, QRadialGradient)
from PyQt6.QtWidgets import QApplication, QAbstractButton, QPushButton

import empires
from orbit_i18n import tr


def _font(widget, pixels, weight=600, spacing=0):
    font = QFont(widget.font())
    font.setPixelSize(round(pixels))
    font.setWeight(QFont.Weight(weight))
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


def _shadow(p, x, y, radius):
    """Draw a distant, backlit orbital city entirely in silhouette."""
    p.save()
    p.translate(x, y)
    p.scale(radius / 100, radius / 100)
    p.rotate(-10)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor('#000000'))
    # Two ellipses with open sky between the supports.
    for cy, rx, ry, weight in ((5, 97, 21, 5), (11, 94, 20, 1.8), (-22, 46, 11, 3),
                               (-25, 45, 10.6, 1.2), (25, 35, 7, 2)):
        arc = QPainterPath()
        arc.addEllipse(QRectF(-rx, cy - ry, rx * 2, ry * 2))
        arc.addEllipse(QRectF(-rx+weight, cy-ry+weight, 2*(rx-weight), 2*(ry-weight)))
        p.drawPath(arc)
    # The outer docks frame a narrow, stepped spindle.
    for direction in (1, -1):
        p.save()
        p.scale(direction, 1)
        shape = QPainterPath(QPointF(-.5, -113))
        for i,j in [(1,-113),(1,-94),(3,-93),(3,-80),(5,-79),(6,-55),(10,-52),
                    (11,-39),(15,-34),(15,-27),(24,-24),(24,-20),(13,-17),
                    (18,-9),(38,-3),(76,1),(96,2),(96,6),(55,7),(27,12),
                    (23,18),(15,19),(11,40),(7,44),(4,69),(2,72),(1,104),(-.5,104)]:
            shape.lineTo(i,j)
        shape.closeSubpath()
        p.drawPath(shape)
        for cx,cy,width,height in ((85,5,8,12),(90,8,2,16),(83,-5,2,14),
                                  (68,-7,4,4),(67,-8,1,16),(64,-8,3,9),
                                  (41,-12,6,6),(44,-12,1,10),(28,-15,2,11),
                                  (16,-28,3,24),(12,-30,6,11),(13,-39,1,28),
                                  (7,-53,1,27),(28,26,4,6),(63,21,5,5),(21,30,1,25)):
            p.drawRect(QRectF(cx-width/2, cy-height, width, height))
        p.setPen(QPen(QColor('black'),1.1))
        for a,b,c,d in ((86,2,56,-8),(60,4,35,-14),(41,5,17,-20),(52,6,18,29),
                        (67,6,28,21),(33,20,12,56),(27,27,6,50),(20,-24,3,-58)):
            p.drawLine(QPointF(a,b),QPointF(c,d))
        p.setPen(Qt.PenStyle.NoPen)
        for cx,cy,width,length in ((72,14,2,16),(43,21,1,10),(27,23,2,21),(11,19,3,30)):
            p.drawRect(QRectF(cx,cy,width,length))
        p.restore()
    p.restore()


def _courier(p, x, y, size, ink):
    """Small split-keel service craft. Origin at the rear engine."""
    p.save()
    p.translate(x,y)
    p.scale(size/100, size/100)
    p.rotate(-6)
    p.setPen(Qt.PenStyle.NoPen)
    for sx,sy in ((1.48,.78),(2.46,.125)):
        p.save()
        p.translate(-9,0)
        p.scale(sx,sy)
        g=QRadialGradient(0,0,53)
        for t,c in ((0,'#ffffff'),(.10,'#fff6dd'),(.35,empires.alpha(ink,146)),(1,empires.alpha(ink,0))):
            g.setColorAt(t,QColor(c))
        p.setBrush(g)
        p.drawEllipse(QPointF(),53,53)
        p.restore()
    def face(color,*points):
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(a,b) for a,b in points]))
    face('#0a1018',(2,-3),(22,-7),(29,-19),(56,-16),(62,-6),(94,-2),(83,6),(44,9),(22,18),(14,16),(18,6),(4,5))
    face('#526375',(4,-4),(22,-7),(52,-8),(94,-2),(62,1),(24,-1),(15,2))
    face('#b1bdc6',(13,-5),(24,-8),(55,-8),(36,-5),(20,-5))
    face('#788899',(23,-9),(30,-19),(56,-16),(42,-14),(36,-9))
    face('#243747',(21,3),(56,1),(42,8),(21,15))
    face('#768490',(6,4),(40,3),(29,7),(9,9))
    face('#111924',(7,9),(29,7),(19,12),(7,12))
    face('#151921',(60,-6),(71,-5),(66,-2),(52,-2))
    face(ink,(71,-5),(86,-4),(78,-2),(68,-2))
    p.setPen(QPen(QColor('#dceeff'),1.8))
    for i in [31,36,41,46]:p.drawPoint(QPointF(i,-2))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(ink)
    p.drawEllipse(QPointF(84,0),2,1.3)
    p.setBrush(QColor('#fffbd1'))
    p.drawEllipse(QPointF(1,1),3.7,2.1)
    p.restore()


class Banner(QAbstractButton):
    def __init__(self, window):
        super().__init__()
        self.host = window
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.hot = self.over_shadow = False
        self.peek = 0.
        self.pose = None
        self.pointer = None
        self._mask = None
        self._age = QElapsedTimer()
        self._ease = QElapsedTimer()
        self._timer = QTimer(self, singleShot=True, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self.tick)
        window.lyra.changed.connect(self.sync_motion)
        self.pending = False
        self.clicked.connect(self.open_home)
        self.logo = QPushButton(window.wordmark)
        window.wordmark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.logo.setGeometry(window.wordmark.rect())
        self.logo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logo.setStyleSheet('QPushButton{background:transparent;border:0}'
                                'QPushButton:hover,QPushButton:focus{border-bottom:2px solid #dfeeff}')
        self.logo.clicked.connect(self.present)
        self.logo.show()
        window._status_bar.language_changed.connect(self.retranslate)
        window._home_switch.currentChanged.connect(self._entered)
        self.retranslate()

    def first_visit(self):
        w = self.host
        if (w._cfg.get("evejs_root") and not w.audit and not w._close_in_progress
                and not w.intro_prefs.value("arrivalSeen",False,type=bool)):
            self.pending = True
            w._home_switch.setCurrentWidget(self)
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def _entered(self):
        w = self.host
        if self.pending and w._home_switch.currentWidget() is w.deck and not w._close_in_progress:
            self.pending = False
            w.intro_prefs.setValue("arrivalSeen", True)
            w.intro_prefs.sync()

    def retranslate(self, *_):
        self.action = tr('Open {edition}', edition='EveJS')
        self.future = tr('Coming soon')
        self.setAccessibleName(self.action)
        self.setAccessibleDescription(self.future)
        self.logo.setAccessibleName(tr('EveJS preview'))
        self.logo.setToolTip(self.logo.accessibleName())
        self.update()

    def present(self):
        w = self.host
        if (w._close_in_progress or getattr(w, 'tour_active', False)
                or w.lyra.picker or QApplication.activeModalWidget()):
            return
        if self.isVisible():
            self.open_home()
            return
        if w._stack.currentIndex() != 0:
            w.go_page(0)
        if w._stack.currentIndex() != 0:
            return
        self.retranslate()
        w._page_reveal.select(w._home_switch, self)
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def open_home(self):
        w = self.host
        if not self.isVisible() or w._close_in_progress:
            return
        w.return_home()
        if w.deck.isVisible():
            w.routes[0].setFocus(Qt.FocusReason.OtherFocusReason)

    def seam(self, y):
        slope = min(.205, .18*self.width()/max(1,self.height()))
        return self.width()*(.80-.083*self.peek)+(.5*self.height()-y)*slope

    def _station(self):
        w,h=self.width(),self.height()
        return w*(.912-.072*self.peek), .401*h, min(w*.143,h*.21)*(1+.11*self.peek)

    def _silhouette(self):
        if self._mask is None:
            self._mask=QImage(800,800,QImage.Format.Format_ARGB32_Premultiplied)
            self._mask.fill(0)
            p=QPainter(self._mask)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            _shadow(p,400,400,320)
            p.end()
        return self._mask

    def hitButton(self, pos):
        if not self.rect().contains(pos) or pos.x()>=self.seam(pos.y()):return False
        cx,cy,r=self._station()
        if r<=0:return False
        x,y=int(400+320*(pos.x()-cx)/r),int(400+320*(pos.y()-cy)/r)
        return not(0<=x<800 and 0<=y<800 and self._silhouette().pixelColor(x,y).alpha()>44)

    def _visit(self,point):
        self.pointer=point
        hot=point is not None and self.hitButton(point)
        right=point is not None and not hot and self.rect().contains(point)
        if hot!=self.hot:
            self.hot=hot
            self.setCursor(Qt.CursorShape.PointingHandCursor if hot else Qt.CursorShape.ArrowCursor)
            self.update()
        if right!=self.over_shadow:
            self.over_shadow=right
            self.sync_motion()
        elif right and not self.host.lyra.animated:
            self.update()

    def sync_motion(self,*_):
        if not self.isVisible():return
        reduced=not self.host.lyra.animated
        state=(self.over_shadow,reduced)
        if state==getattr(self,'_state',None):return
        self._state=state
        self._from=self.peek
        self._ease.start()
        self._age.start()
        self.tick()

    def tick(self):
        self._timer.stop()
        if not self.isVisible():return
        reduced=not self.host.lyra.animated
        t=1. if reduced else min(1.,self._ease.elapsed()/405.)
        self.peek=self._from+(float(self.over_shadow)-self._from)*(1-(1-t)**3)
        age=self._age.elapsed()
        delay=16 if t<1 else None
        self.pose=None
        if self.over_shadow:
            if age<3000:
                if delay is None:delay=3000-age
            elif reduced:
                self.pose=.5
            else:
                elapsed=(age-3000)%13800
                if elapsed<5350:
                    self.pose=elapsed/5350
                    delay=16
                else:delay=13800-elapsed
        if delay is not None:self._timer.start(max(1,delay))
        self.update()

    def mouseMoveEvent(self,event):
        self._visit(event.pos())
        super().mouseMoveEvent(event)

    def enterEvent(self,event):
        self._visit(event.position().toPoint())
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._visit(None)
        self.unsetCursor()
        super().leaveEvent(event)

    def hideEvent(self, event):
        self._timer.stop()
        self._state=self.pose=self.pointer=None
        self.hot=self.over_shadow=False
        self.peek=0.
        self.unsetCursor()
        self.setDown(False)
        super().hideEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self.open_home()
            event.accept()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            self._draw(p)
        finally:
            p.end()

    def _draw(self, p):
        w, h = self.width(), self.height()
        race = self.host.empire
        ink = QColor(self.host.orbit_accent)
        top, bottom = self.seam(0), self.seam(h)
        panel = QPainterPath()
        panel.moveTo(0,0)
        panel.lineTo(top,0)
        panel.lineTo(bottom,h)
        panel.lineTo(0,h)
        panel.closeSubpath()
        # A soft eclipse behind an opaque silhouette. This area has no action.
        sky = QRectF(bottom-2,0,w-bottom+2,h)
        cx,cy,r=self._station()
        glow = QRadialGradient(cx, cy, r*2.35)
        for a,b in ((0, '#d6e5f1'), (.25, ink.darker(149)), (.49, ink.darker(340)),
                    (.72, '#111821'), (1, '#04060b')):
            glow.setColorAt(a, QColor(b))
        p.fillRect(sky,glow)
        for i in range(120):
            p.setPen(QPen(QColor(193,219,251,40+i*17%115), .7+(i%6)*.18))
            p.drawPoint(QPointF(bottom+(w-bottom)*(i*.618034%1), h*(i*.414214%1)))

        p.save()
        p.setClipPath(panel)
        # Leave some sky between the ship and the diagonal even on taller windows.
        index = empires.frame_index(race, False, 0)
        frame = None
        if index is not None:
            ship = empires.still(empires.keys(race, False)[index])
            width = min(w*1.25, h*1.01*ship.width()/ship.height())
            height = width*ship.height()/ship.width()
            frame = QRectF(w*(.406-.037*self.peek)-width*.695,h*.445-height*.48,width,height)
        empires.draw(p, QRectF(0,0,top,h),race,center=.55,frame=frame)
        p.restore()
        shade = QLinearGradient(0,0,0,h)
        for where,level in ((0,88),(.19,2),(.48,2),(.75,164),(1,250)):
            shade.setColorAt(where,QColor(3,7,12,level))
        p.fillRect(QRectF(self.rect()),shade)
        p.setPen(QPen(empires.alpha(ink,140),1.25))
        p.drawLine(QPointF(top,0),QPointF(bottom,h))
        p.setPen(QPen(ink,3))
        for start,end in ((0,.055),(.945,1)):
            p.drawLine(QPointF(self.seam(start*h),start*h),QPointF(self.seam(end*h),end*h))

        x, y = round(w*.063), round(h*.874)
        scale = max(.81, min(1.34,h/655,w/1250))
        p.setFont(_font(self,13*scale,600,3.2))
        p.setPen(ink)
        label = y-128*scale
        p.drawLine(QPointF(x,label-4),QPointF(x+37*scale,label-4))
        p.drawText(QPointF(x+51*scale,label),race.upper())
        p.setFont(_font(self,78*scale,600,-2.5))
        p.setPen(QColor('#f6f9fc'))
        p.drawText(QPointF(x-4,y-42*scale),'EveJS')
        p.setFont(_font(self,16*scale))
        width = QFontMetricsF(p.font()).horizontalAdvance(self.action)+95*scale
        button = QRectF(x,y-11*scale,width,45*scale)
        p.setPen(QPen(QColor('#ffffff') if self.hasFocus() else ink, 2 if self.hasFocus() else 1))
        active = self.hot or self.isDown()
        p.setBrush(ink if active else QColor(6,12,18,184))
        p.drawRoundedRect(button,4,4)
        p.setPen(QColor('#060b10') if active else ink)
        p.drawText(button.adjusted(18*scale,0,0,0), Qt.AlignmentFlag.AlignVCenter, self.action)
        end=button.right()-19*scale
        mid=button.center().y()
        p.setPen(QPen(p.pen().color(),1.7))
        p.drawLine(QPointF(end-27*scale,mid),QPointF(end,mid))
        for sign in (-1,1):
            p.drawLine(QPointF(end,mid),QPointF(end-6*scale,mid+sign*6*scale))

        # The overhanging silhouette is never an entrance, even on the bright side.
        p.drawImage(QRectF(cx-1.25*r,cy-1.25*r,2.5*r,2.5*r),self._silhouette())
        middle = w*.88
        cap = QRectF(middle-w*.106,h*.85-20,w*.212,40)
        size=min(24, max(15,round(w*.015)))
        while size>10 and QFontMetricsF(_font(self,size,600,1.45)).horizontalAdvance(self.future)>cap.width()-6:
            size-=1
        self.caption_rect = cap
        self.caption_font = _font(self,size,600,1.45)
        if self.pose is None:return
        p.setFont(self.caption_font)
        length=QFontMetricsF(self.caption_font).horizontalAdvance(self.future)
        size=min(w*.044,h*.081,74.)
        span=min(w*.26,max(length*2.15,min(w*.226,5.25*size)))
        u=self.pose
        if not self.host.lyra.animated and self.pointer is not None:
            u=.5+max(-.28,min(.28,(self.pointer.x()-middle)/span))
        x=middle+(u-.5)*span
        y=cap.center().y()+size*(.51-.095*sin(pi*u))
        p.save()
        p.setOpacity(min(1.,u/.125,(1-u)/.13))
        _courier(p,x,y,size,ink)
        radius=max(1.,min(size*.80,length*.34,2.45*length/max(1,len(self.future))))
        sweep=QLinearGradient(x-radius*1.16,0,x+radius,0)
        for at,color,alpha in ((0.,ink,0),(.18,ink,58),(.5,QColor('#fff8dd'),235),(.62,QColor('#fffbed'),195),(.91,ink,20),(1.,ink,0)):
            sweep.setColorAt(at,empires.alpha(color,alpha))
        p.setPen(QPen(sweep,1.))
        p.drawText(cap,Qt.AlignmentFlag.AlignCenter,self.future)
        p.restore()
