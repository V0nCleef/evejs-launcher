"""Light traffic and tactical overlays drawn independently of the still artwork."""
from math import cos, sin, exp, hypot, pi
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPen, QLinearGradient, QRadialGradient
import empires

def mix(a,b,x):return a+(b-a)*x
def tint(color,a):
    c=QColor(color);c.setAlphaF(max(0.,min(1.,a)));return c
def glow(p,x,y,r,color,v,aspect=1.):
    if v<.01 or r<=0:return
    g=QRadialGradient(x,y,r)
    for k,a in ((0,1),(.16,.68),(.48,.16),(1,0)):
        g.setColorAt(k,tint(color,a*v))
    p.save()
    if aspect!=1:
        p.translate(x,y);p.scale(aspect,1);p.translate(-x,-y)
    p.fillRect(QRectF(x-r,y-r,2*r,2*r),g)
    p.restore()

def streak(p,x,y,dx,dy,length,color,power,width):
    norm=max(.01,hypot(dx,dy))
    tail=QPointF(x-dx/norm*length,y-dy/norm*length)
    g=QLinearGradient(tail,QPointF(x,y))
    g.setColorAt(0,tint(color,0));g.setColorAt(.74,tint(color,.26*power))
    g.setColorAt(1,tint('#f7fcff',power))
    p.setPen(QPen(g,width,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
    p.drawLine(tail,QPointF(x,y))

def traffic(p,rect,race,reserved,index,t,*,tile=False):
    key=empires.frame_index(race,reserved,index)
    if key is None or t<=0 or rect.isEmpty():return
    plate=empires.still(empires.keys(race,reserved)[key])
    frame=empires._frame(rect.width(),rect.height(),plate,.60 if tile else .695,1.10)
    p.save()
    try:
        p.setRenderHint(p.RenderHint.Antialiasing)
        p.setClipRect(rect,Qt.ClipOperation.IntersectClip)
        p.translate(rect.topLeft()+frame.topLeft());p.scale(frame.width()/500,frame.height()/225)
        t=t%24 if tile else min(t,24)
        opacity=p.opacity()*empires.ease(t/.39)*empires.ease((24-t)/.8)
        p.setOpacity(opacity)
        ink=empires.PALETTES[race][0]
        # High orbit transits stay above or below the main ship.
        for start,duration,y,side in ((-.62,7.65,33,1),(8.05,9.,179,-1),(16.4,6.8,46,1)):
            u=(t-start)/duration
            if 0<u<1:
                x=mix(174.,477.,u if side>0 else 1-u)
                yy=y+side*8*sin(pi*u)
                a=empires.ease(u/.12)*empires.ease((1-u)/.15)
                glow(p,x,yy,5,ink,a*.67)
                streak(p,x,yy,side,0,13,ink,a,.97)
                glow(p,x,yy,1.35,'#efffff',a)
    finally:p.restore()
