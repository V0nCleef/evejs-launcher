"""The same portrait, selection and balance treatment for all pilot inventories."""
from PyQt6.QtCore import Qt,QRectF
from PyQt6.QtGui import QPainter,QPainterPath,QFont,QColor,QLinearGradient,QPen
from .pilot_surface import tint,value


def portrait(p,box,pix,name,isk,points,accent,*,picked=False,focus=False,copy=''):
    p.save()
    try:
        p.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing)
        r=QRectF(box).adjusted(1,1,-1,-1)
        p.translate(r.topLeft())
        w,h=r.width(),r.height()
        clip=QPainterPath()
        clip.addRoundedRect(QRectF(0,0,w,h),5,5)
        p.setClipPath(clip,Qt.ClipOperation.IntersectClip)
        p.fillPath(clip,QColor('#17232d'))
        def text(s,y,height,px,c,bold=False):
            f=QFont(p.font())
            f.setPixelSize(px)
            f.setWeight(QFont.Weight.Bold if bold else QFont.Weight.DemiBold)
            p.setFont(f)
            p.setPen(QColor(c))
            label=p.fontMetrics().elidedText(s,Qt.TextElideMode.ElideRight,int(w)-6)
            p.drawText(QRectF(3,y,w-6,height),Qt.AlignmentFlag.AlignCenter,label)
        if pix is not None and not pix.isNull():
            scale=min(pix.width()/w,pix.height()/h)
            source=QRectF((pix.width()-w*scale)/2,(pix.height()-h*scale)*.62,w*scale,h*scale)
            p.drawPixmap(QRectF(0,0,w,h),pix,source)
        else:
            p.fillPath(clip,tint(accent,17))
            text('?',0,h-24,24 if h>68 else 17,accent)
        fade=QLinearGradient(0,max(0,h-53),0,h)
        for pos,a in ((0,0),(.38,161),(.64,221),(1,248)):fade.setColorAt(pos,QColor(3,8,14,a))
        p.fillPath(clip,fade)
        size=13 if w>=112 else 12
        if len(name)>w/8:size-=1
        text(name,h-34,18,size,'#ffffff',True)
        stats=f'{value(isk)} ISK · {value(points)} SP'
        text(stats,h-17,16,11 if w>=123 and len(stats)<19 else 10,accent)
        if copy:
            p.fillRect(QRectF(w-51,0,51,17),QColor(3,9,16,212))
            p.setPen(QColor(accent))
            p.drawText(QRectF(w-51,0,51,17),Qt.AlignmentFlag.AlignCenter,copy)
        p.setPen(QPen(tint(accent,255 if picked or focus else 98),4 if picked else 2 if focus else 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(clip)
    finally:
        p.restore()
