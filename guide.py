"""Orbit's tour follows the visible control instead of using fixed screenshots."""
from orbit_i18n import tr
from PyQt6.QtCore import Qt, QPoint, QPointF, QRect, QRectF, QTimer, QVariantAnimation
from PyQt6.QtGui import QPainter,QPainterPath,QPen,QColor
from PyQt6.QtWidgets import (QApplication,QWidget,QDialog,QLabel,QPushButton,QCheckBox,
                              QVBoxLayout,QHBoxLayout,QFrame)

class WheelHint(QWidget):
    """Paint the gesture over the actual toolbar icon. Never synthesize input."""
    GAP=78

    def __init__(self,shade):
        super().__init__(shade)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(184,112)
        self.accent=shade.color
        self.loop=QVariantAnimation(self)
        self.loop.setStartValue(0)
        self.loop.setEndValue(4800)
        self.loop.setDuration(4800)
        self.loop.setLoopCount(-1)
        self.loop.valueChanged.connect(self.repaint_hint)
        self.nudge=QVariantAnimation(self)
        self.nudge.setStartValue(1.)
        self.nudge.setEndValue(0.)
        self.nudge.setDuration(240)
        self.nudge.valueChanged.connect(self.repaint_hint)
        self.reduced=False
        self.live=None
        self.hide()

    def follow(self,target,reduced):
        if target is None:
            self.hide()
            return
        self.move(target.center().x()-self.width()//2,target.bottom()-31)
        if self.isHidden() or reduced!=self.reduced:
            self.reduced=reduced
            self.live=None
            if reduced:self.loop.stop()
            elif self.isVisible():self.loop.start()
            self.show()
            self.update()

    def showEvent(self,event):
        super().showEvent(event)
        if not self.reduced and self.live is None:self.loop.start()

    def hideEvent(self,event):
        self.loop.stop()
        self.nudge.stop()
        super().hideEvent(event)

    def take_over(self,gain,delta):
        self.loop.stop()
        self.live=gain
        if delta and not self.reduced:
            self.nudge.stop()
            self.nudge.setStartValue(1. if delta>0 else -1.)
            self.nudge.start()
        self.update()

    def repaint_hint(self,_):
        self.update()

    def pose(self):
        # Pointer glides in, four wheel steps up, pause, four back down.
        if self.live is not None:
            n=self.nudge.currentValue() if self.nudge.state()==QVariantAnimation.State.Running else 0
            return 1.,(n>0)-(n<0),abs(n),self.live/100
        if self.reduced:return 1.,0,0.,.5
        t=self.loop.currentLoopTime()
        def ease(x):
            x=min(1.,max(0.,x))
            return x*x*(3-2*x)
        arrival=ease(t/580)*ease((4800-t)/420)
        direction=1 if t<2350 else -1
        travel=(t-(830 if direction==1 else 2600))/350
        turn=max(0.,min(4.,travel))
        pulse=ease(turn%1*2)*ease((1-turn%1)*2)
        amount=int(turn)+ease((turn%1)*1.45)
        return arrival,direction,pulse,.25+.14*(amount if direction==1 else 4-amount)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink=self.accent
        dark=QColor('#0b1017')
        white=QColor('#f2f6fa')
        line=QColor(ink);line.setAlpha(130)
        dim=QColor(ink);dim.setAlpha(57)
        arrival,direction,pulse,level=self.pose()
        p.setPen(QPen(line,1))
        p.setBrush(dark)
        p.drawRoundedRect(QRectF(5.5,43.5,173,60),12,12)
        # A split mouse shell, inset wheel, and chevrons in the scroll direction.
        p.setPen(QPen(white,1.65))
        p.drawRoundedRect(QRectF(21,53,28,41),13,13)
        p.drawLine(35,53,35,59)
        p.drawLine(21,75,49,75)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dim)
        p.drawRoundedRect(QRectF(31,56,8,17),4,4)
        p.setBrush(ink)
        p.drawRoundedRect(QRectF(31.5,60-4*direction*pulse,7,9),3.5,3.5)
        for sign in (1,-1):
            active=direction in (sign,0)
            p.setPen(QPen(ink if active else dim,2.1,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            y=73.5-sign*(7+3*pulse*active)
            p.drawLine(QPointF(58,y),QPointF(63,y-sign*5))
            p.drawLine(QPointF(68,y),QPointF(63,y-sign*5))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(14):
            h=7+i*1.65
            bar=QColor(ink)
            bar.setAlpha(57+round(198*min(1,max(0,level*14-i))))
            p.setBrush(bar)
            p.drawRoundedRect(QRectF(81+6*i,74-h/2,4,h),2,2)
        # Leave the music bars visible. Only this drawn pointer ever moves.
        if self.live is None:
            p.setOpacity(arrival)
            p.translate(97+43*(1-arrival),12+37*(1-arrival))
            p.setPen(QPen(dark,1.5,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
            p.setBrush(white)
            pointer=QPainterPath()
            for x,y in [(1,19),(5.5,14),(10,22),(14,20),(9.5,12),(16,12),(0,0)]:
                pointer.lineTo(x,y)
            p.drawPath(pointer)

class TourMusic(QPushButton):
    """The modal guide blocks clicks outside it, so share the real controls here."""
    def __init__(self,w,hint):
        super().__init__()
        self.host=w
        self.hint=hint
        self.setAutoDefault(False)
        self.clicked.connect(w.music.click)
        self.setObjectName('tourMusic')
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sync(self):
        self.setIcon(self.host.music.icon())
        self.setText(self.host.lyra.music_meter.volume_label())
        self.setToolTip(self.host.music.toolTip())

    def wheelEvent(self,event):
        self.host.lyra.music_meter.adjust_volume(event)
        self.hint.take_over(self.host.lyra.musicGain,event.angleDelta().y() or event.pixelDelta().y())
        self.sync()

class Spotlight(QWidget):
    def __init__(self,w):
        super().__init__(w)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.focus_rect=QRect()
        self.color=QColor(w.orbit_accent)
        self.hint=WheelHint(self)
    def paintEvent(self,e):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r=QRectF(self.focus_rect)
        outside=QPainterPath()
        outside.addRect(QRectF(self.rect()))
        cut=QPainterPath()
        cut.addRoundedRect(r,7,7)
        p.fillPath(outside.subtracted(cut),QColor(0,6,14,174))
        for a,width in [(38,9),(98,4),(255,1.8)]:
            c=QColor(self.color);c.setAlpha(a)
            p.setPen(QPen(c,width))
            p.drawPath(cut)

from tour_bubble import show
