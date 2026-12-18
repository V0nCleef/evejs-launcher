"""A tiny, non-interactive rehearsal inside the Meet Lyra speech card."""
import math
from time import monotonic

from PyQt6.QtCore import Qt, QPointF, QRectF, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QWidget
from companion_menu import ActionDot, HOLD_MS
from lyra import _Doll
from orbit_i18n import tr


class GesturePreview(QWidget):
    def __init__(self, w, card, colors):
        super().__init__(card)
        self.w, self.colors = w, colors
        self.setFixedSize(108,124)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.doll = _Doll(w.lyra, self)
        self.doll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.doll.setFixedSize(80,80)
        self.doll.setToolTip("")
        self.doll.setAccessibleName("Lyra")
        self.glyphs = []
        for name,label in (("hide","Hide Lyra"),("idle","Pause idle chatter"),("voice","Mute Lyra")):
            dot = ActionDot(self,name,label,colors)
            dot.hide()
            dot.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.glyphs.append(dot.grab())
            dot.deleteLater()
        self.cue = GestureCue(self)
        self.clock = QTimer(self,interval=33)
        self.clock.timeout.connect(self.tick)
        self.hide()

    def showEvent(self,event):
        self.started=monotonic()
        self.static=bool(self.w._pref_reduced or not self.w.lyra.animated)
        self.seek(4.5 if self.static else 0.)
        if not self.static:
            self.clock.start()

    def hideEvent(self,event):
        self.clock.stop()

    def tick(self):
        if self.w.isMinimized() or not self.w.isActiveWindow():
            return
        self.seek((monotonic()-self.started)%9)

    def seek(self,t):
        self.t=t
        self.phase="drag" if t<3 else "options" if t<6 else "settings"
        def ease(x):
            x=min(1.,max(0.,x))
            return x*x*(3-2*x)
        move=ease((t-.55)/1.35)
        x=14-13*ease(t/.45)+26*move-13*ease((t-2.25)/.65)
        self.doll.move(round(x),round(4-4*math.sin(math.pi*move)))
        self.cue.update()


class GestureCue(QWidget):
    def __init__(self,host):
        super().__init__(host)
        self.setGeometry(host.rect())
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self,event):
        v=self.parentWidget()
        t=v.t
        p=QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.SmoothPixmapTransform)
        glow=QColor(v.colors["ink"])
        edge=QColor(v.colors["dim"])
        bg=QColor(v.colors["deep"])
        if 3.45<=t<5.9:
            for i,image in enumerate(v.glyphs):
                a=min(1.,max(0.,(t-3.45-i*.09)*5),max(0.,(5.9-t)*4))
                p.setOpacity(a)
                p.drawPixmap(1+36*i,round(85+6*(1-a)),image)
            p.setOpacity(1.)
        if v.static:
            return
        p.setPen(QPen(edge,1.4,cap=Qt.PenCapStyle.RoundCap))
        if t<3:
            p.drawLine(18,100,90,100)
            for x,d in ((18,1),(90,-1)):
                for dy in (-4,4):
                    p.drawLine(x,100,x+5*d,100+dy)
            p.setBrush(glow)
            p.drawEllipse(QPointF(18+72*v.doll.x()/27,100),4,4)
        hold=min(1.,max(0.,(t-6.55)*1000/HOLD_MS))
        if hold:
            p.setPen(QPen(glow,2.4,cap=Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(13,3,82,82),1440,-round(5760*hold))
        if hold>=1:
            p.setPen(glow)
            p.drawText(QRectF(1,89,106,28),Qt.AlignmentFlag.AlignCenter,tr("Settings"))
        left=.45<=t<2.25
        right=3.12<=t<3.48 or 6.55<=t<7.4
        p.translate(v.doll.x()+44,53)
        p.setBrush(bg)
        p.setPen(QPen(glow if left or right else QColor("#e6eced"),1.4))
        p.drawRoundedRect(QRectF(0,0,20,29),9,9)
        p.drawLine(0,12,20,12)
        p.drawLine(10,0,10,12)
        if left or right:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawRoundedRect(QRectF(1 if left else 11,1,8,10),3,3)
        p.end()
