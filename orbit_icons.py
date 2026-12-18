"""Scalable title-bar controls that do not depend on installed symbol fonts."""
from functools import lru_cache
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QPixmap,QIcon,QColor,QPen,QPainter,QPainterPath

@lru_cache(maxsize=16)
def tool_icon(name):
    canvas=QPixmap(66,66)
    canvas.setDevicePixelRatio(3)
    canvas.fill(Qt.GlobalColor.transparent)
    p=QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    color=QColor('#f6b876' if name in ('silent','voice-off','in-flight') else '#d3e6f4')
    p.setPen(QPen(color,1.8,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
    if name=='search':
        p.drawEllipse(QPointF(9,9),6.4,6.4)
        p.drawLine(14,14,20,20)
    elif name=='guide':
        p.drawEllipse(QPointF(11,11),9,9)
        q=QPainterPath(QPointF(8,8))
        q.cubicTo(8,4,15,4,14,9)
        q.cubicTo(13.5,11,11,10.5,11,13)
        p.drawPath(q)
        p.drawPoint(11,16)
    elif name=='style':
        for y,x in ((5,8),(11,15),(17,6)):
            p.drawLine(2,y,x-3,y)
            p.drawLine(x+3,y,20,y)
            p.drawEllipse(QPointF(x,y),2.3,2.3)
    elif name in ('voice','voice-off'):
        # Lyra's headset, distinct from the speaker that silences every channel.
        q=QPainterPath(QPointF(3,13))
        q.cubicTo(3,-1,19,-1,19,13)
        p.drawPath(q)
        p.drawRoundedRect(QRectF(2,10,4,7),1.6,1.6)
        p.drawRoundedRect(QRectF(16,10,4,7),1.6,1.6)
        p.drawLine(18,17,15,20)
        p.drawLine(15,20,11,20)
        if name=='voice-off':
            p.drawLine(2,2,20,20)
        else:
            for x,h in ((9,1),(11,3),(13,1)):p.drawLine(x,11-h,x,11+h)
    elif name=='in-flight':
        q=QPainterPath(QPointF(11,2))
        for xy in [(20,17),(11,13),(2,17),(11,2)]:q.lineTo(*xy)
        p.drawPath(q)
        p.drawLine(9,17,9,20)
        p.drawLine(13,17,13,20)
    elif name=='pause':
        color.setAlpha(155)
        for x in (6,13):p.fillRect(x,4,3,14,color)
    elif name=='play':
        p.drawLine(8,16,8,6)
        p.drawLine(8,6,19,3)
        p.drawLine(19,3,19,14)
        p.setBrush(color)
        for x,y in ((5,17),(16,15)):p.drawEllipse(QPointF(x,y),2.8,2.2)
    else:
        q=QPainterPath(QPointF(2,8))
        for xy in [(6,8),(11,4),(11,18),(6,14),(2,14)]:q.lineTo(*xy)
        q.closeSubpath()
        p.drawPath(q)
        if name=='silent':
            p.drawLine(15,9,20,14);p.drawLine(15,14,20,9)
        else:
            for r in (5,9):p.drawArc(QRectF(11-r,11-r,2*r,2*r),-42*16,84*16)
    p.end()
    return QIcon(canvas)
