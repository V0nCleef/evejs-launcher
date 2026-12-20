"""Reusable diagonal selector artwork and input shared by Orbit windows."""
import sys
from functools import lru_cache
from math import sin
from pathlib import Path
from PyQt6.QtCore import Qt, QPointF, QRectF, QTimer
from PyQt6.QtGui import QFont, QColor, QPainter, QPainterPath, QPen, QLinearGradient, QPixmap, QBitmap, QRegion, QTransform
from PyQt6.QtWidgets import QWidget
from banner_motion import crop_hull
from orbital_traffic import HOVER_WAIT, belt, flyby, patrol
import empires
from orbit_icons import tool_icon
from orbit_i18n import tr

STUDIO = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'Stills'
# Large, readable profiles above the station. The smaller faction frigate
# keeps the separate, lower through-flight lane.
CAST={'Amarr':('at1_t1','as6','ab2_t1','abc2_t1'),
      'Caldari':('cb3_t1','cs3','cbc2_t1','cb1_t1'),
      'Gallente':('gb3_t1','gs3','gb2_t1','gb1_t1'),
      'Minmatar':('mb2_t1','ms4','mca1_t1','mbc2_t1')}

@lru_cache(maxsize=5)
def hull(name):
    # Read only finished transparent studio renders, never raw EVE data.
    pix=QPixmap(str(STUDIO/'frames'/(name+'.png')))
    if pix.isNull() or not pix.hasAlphaChannel():raise ValueError(name)
    bounds=QRegion(QBitmap.fromImage(pix.toImage().createAlphaMask())).boundingRect()
    return crop_hull(pix,bounds)


@lru_cache(maxsize=2)
def formation_source(name):
    # Bank at render resolution, before filtering down. A rotated blit from
    # the 1,200px original into a tiny rectangle drops entire banks of lights.
    return hull(name).transformed(QTransform().rotate(-5), Qt.TransformationMode.SmoothTransformation)


# The visible stars on the four finished skies sit below the formation. The
# cream/green suns are to port, the blue/red suns to starboard. Use the same
# bounced light as the sky and reserve the brightest values for the lit rim.
SUN = {
    'Amarr':   (-1, '#ffe3a3', '#ffe1a1', '#877663', '#181319'),
    'Caldari': ( 1, '#b5e3ff', '#def2ff', '#758da9', '#0b1528'),
    'Gallente':(-1, '#abffe4', '#d2fce6', '#688f88', '#0c2123'),
    'Minmatar':( 1, '#ffb577', '#ffdfb6', '#967065', '#24151c'),
}


@lru_cache(maxsize=16)
def formation_tile(race, name, pixels):
    # Work in the final display resolution, once per size. The source plate
    # remains immutable. Attenuate the studio key, then catch the low sunlight
    # on the bottom and sun-facing parts of the silhouette.
    src=formation_source(name).scaledToWidth(pixels,Qt.TransformationMode.SmoothTransformation)
    side,shine,lit,dark,air=SUN[race]
    h=src.height()
    start=(1+side)*pixels*.5
    light=QLinearGradient(start,h,pixels-start,0)
    light.setColorAt(.0,QColor(lit))
    light.setColorAt(.94,QColor(dark))
    shaded=src.copy()
    modes=QPainter.CompositionMode
    p=QPainter(shaded)
    p.setCompositionMode(modes.CompositionMode_Multiply)
    p.fillRect(src.rect(),light)
    p.setCompositionMode(modes.CompositionMode_Screen)
    p.fillRect(src.rect(),QColor(air))
    p.setCompositionMode(modes.CompositionMode_DestinationIn)
    p.drawPixmap(0,0,src)
    p.end()
    edge=src.copy()
    p=QPainter(edge)
    p.setCompositionMode(modes.CompositionMode_SourceIn)
    p.fillRect(edge.rect(),QColor(shine))
    p.setCompositionMode(modes.CompositionMode_DestinationOut)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawPixmap(QPointF(-side*pixels*.006,-pixels*.0045),src)
    p.end()
    p=QPainter(shaded)
    p.setCompositionMode(modes.CompositionMode_SourceAtop)
    p.setOpacity(.60)
    p.drawPixmap(0,0,edge)
    p.end()
    return shaded


def formation(race, width, height, dpr):
    """Two parked hulls. The camera frame is stable even while the split moves."""
    h=height-113
    scale=min(width, h*2.08)
    offsets=(.145,.086) if race in ('Amarr','Gallente') else (.107,.073)
    for name,offset,y,size,opacity in zip(CAST[race][2:], offsets, (.128,.243),
                                           (.148,.11), (.96,.86)):
        src=formation_source(name)
        span=min(scale*size, h*.098*src.width()/src.height())
        tile=formation_tile(race,name,max(1,round(span*dpr)))
        x=round((width-scale*offset)*dpr-tile.width()*.5)
        y=round((58+h*y)*dpr-tile.height()*.5)
        yield tile,QRectF(x/dpr,y/dpr,tile.width()/dpr,tile.height()/dpr),opacity

@lru_cache(maxsize=2)
def silhouette(name):
    return hull(name).toImage()

@lru_cache(maxsize=2)
def light(name,color):
    mask=hull(name).copy()
    p=QPainter(mask)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(mask.rect(),QColor(color))
    p.end()
    return mask

def text(p,x,y,px,value,color,weight=500,tracking=0,limit=900):
    f=QFont(p.font());f.setPixelSize(px);f.setWeight(QFont.Weight(weight))
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,tracking)
    p.setFont(f)
    while px>11 and p.fontMetrics().horizontalAdvance(value)>limit:
        px-=1;f.setPixelSize(px);p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QPointF(x,y),p.fontMetrics().elidedText(value,Qt.TextElideMode.ElideRight,int(limit)))

class SelectorScene(QWidget):
    def __init__(self,parent):
        super().__init__(parent)
        self.shell=parent
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.clock=QTimer(self,interval=16,timerType=Qt.TimerType.PreciseTimer)
        self.clock.timeout.connect(self.tick)
        self.focus_sound=QTimer(self,interval=85,singleShot=True)
        self.focus_sound.timeout.connect(self.sound_focus)
        self.hover=None;self.picked=None;self.hit=None
        self.next_pass=None
        self.bias=self.time=self.travel=0.
        self.motion=None
        self.dock=0.
        self.phase='idle'

    def bind_audio(self,lyra):
        self.audio=lyra
        self.music.clicked.connect(lyra.toggle_music)
        self.voice.clicked.connect(lyra.toggle_voice)
        self.mute.clicked.connect(lyra.toggle_mute)
        lyra.changed.connect(self.sync_audio)
        self.sync_audio()

    def sync_audio(self):
        o=getattr(self,'audio',None)
        if o is None:return
        o.music_meter.sync()
        for b,key,label in ((self.voice,'voice' if o.voice else 'voice-off','Mute Lyra' if o.voice else 'Unmute Lyra'),
                            (self.mute,'silent' if o.muted else 'sound','Unmute all audio' if o.muted else 'Mute all audio')):
            b.setIcon(tool_icon(key));b.setAccessibleName(tr(label));b.setToolTip(tr(label))
        self.voice.setToolTip(tr('Mute Lyra' if o.voice else 'Unmute Lyra')+'\n'+tr('All audio is muted.' if o.muted else 'Only Lyra’s voice is affected.'))

    def hover_at(self,index):
        if self.phase!='idle' or self.hover==index:return
        self.hover=index
        self.next_pass = self.time + HOVER_WAIT if index == 1 and not self.reduced else None
        self.focus_sound.stop()
        if index is not None:self.focus_sound.start()
        if self.reduced:
            self.bias=0 if index is None else (1 if index==0 else -1)
        self.update()

    def flyby_phase(self):
        if self.phase != 'idle' or self.reduced or self.hover != 1:
            return None
        return flyby(self.time, self.next_pass)

    def hideEvent(self,event):
        self.hover_at(None)
        self.clock.stop()
        self.focus_sound.stop()
        super().hideEvent(event)

    def side(self,pos):
        if not 58<=pos.y()<self.height()-55:return None
        # A visible overhang belongs to the foreground, including while it moves.
        if self.hit is not None:
            i,inverse,rect,img=self.hit
            point=inverse.map(QPointF(pos))
            if rect.contains(point):
                x=int((point.x()-rect.left())*img.width()/rect.width())
                y=int((point.y()-rect.top())*img.height()/rect.height())
                if img.valid(x,y) and img.pixelColor(x,y).alpha()>48:return i
        return int(pos.x()>self.seam(pos.y(),0.))
    def mouseMoveEvent(self,e):self.hover_at(self.side(e.position()))

    def seam(self,y,travel):
        base=self.width()*(.5+.09*self.bias)+(self.height()/2-y)*.18
        return base*(1-travel)+(0 if self.picked else self.width())*travel

    def paintEvent(self,e):
        p=QPainter(self)
        try:
            if self.motion is not None:
                self.motion.paint(p,self.dock)
                self.rail(p,self.dock)
                return
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            W,H=self.width(),self.height()
            p.fillRect(self.rect(),QColor('#080b0f'))
            top=58*(1-self.travel);bot=H-55*(1-self.travel)
            a,b=self.seam(top,self.travel),self.seam(bot,self.travel)
            mid=(a+b)*.5
            shapes=[]
            self.hit=None
            for i in (0,1):
                if self.travel>=1 and i!=self.picked:continue
                clip=QPainterPath()
                edge=W if i else 0
                clip.moveTo(edge,top);clip.lineTo(a,top);clip.lineTo(b,bot);clip.lineTo(edge,bot);clip.closeSubpath()
                p.save();p.setClipPath(clip)
                try:shapes.append(self.half(p,i,mid,top,bot))
                finally:p.restore()
            if self.travel<1:
                p.setPen(QPen(empires.alpha(self.ink,int(206*(1-self.travel))),1.2))
                p.drawLine(QPointF(a,top),QPointF(b,bot))
            for shape in sorted(shapes,key=lambda v:v[1]):
                self.subject(p,*shape)
            if self.travel<1:
                # The same small foreground actors survive the reveal. Keep
                # them on the station side, clear of the title and hit mask.
                self.traffic(p,mid,top,bot,a,b)
            if self.travel<1:
                p.setOpacity(1-self.travel)
                for y in (top,bot):
                    p.setPen(QPen(empires.alpha(self.ink,95),1));p.drawLine(QPointF(0,y),QPointF(W,y))
            self.rail(p,0)
        finally:p.end()

    def traffic(self,p,mid,top,bot,a,b):
        w = self.width()
        h = bot-top
        span = w-mid
        power = (1-empires.ease(self.travel/.64))*(1-.76*max(0,self.bias))
        if power<=.005:
            return
        p.save()
        try:
            clip = QPainterPath(QPointF(a,top))
            clip.lineTo(w,top)
            clip.lineTo(w,bot)
            clip.lineTo(b,bot)
            clip.closeSubpath()
            p.setClipPath(clip)
            p.setOpacity(power)
            width = min(span*.49,h*.445)
            y = min(top+h*.537,bot-min(185,max(165,self.height()*.223))-.24*width-24)
            t = 0. if self.reduced else self.time
            belt(p,QPointF(w-width*.57,y),width,t,self.ink,shadow=False)
            phase = self.flyby_phase()
            if phase is not None:
                p.setOpacity(power*empires.ease(phase/.125)*empires.ease((1-phase)/.13))
                pos=QPointF(mid+span*(.114+.95*phase),top+h*(.38-.05*sin(phase*3.14159)))
                patrol(p,self.race,pos,width*.161,phase,self.ink,shadow=False)
        finally:
            p.restore()

    def rail(self,p,dock):
        p.setOpacity(1.)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cut=self.width()-300
        p.fillRect(cut,0,300,56,QColor('#090b0d'))
        if dock>=.8:return
        p.setOpacity(1.-empires.ease((dock-.50)/.30))
        p.fillRect(0,0,cut,56,QColor('#090b0d'))
        p.translate(18,9)
        for x in (0,42):
            p.setPen(QPen(QColor('#edf6ff'),2.3))
            for y in (5,12,19):p.drawLine(x,y,x+16,y)
        p.drawLine(20,5,28,19);p.drawLine(28,19,36,5)
        p.setPen(QPen(QColor(self.ink),2.3))
        for x,y,u,v in [(63,5,79,5),(79,5,79,19),(79,19,63,19),(100,5,85,5),(85,5,85,12),(85,12,100,12),(100,12,100,19),(100,19,85,19)]:p.drawLine(x,y,u,v)

    def half(self,p,i,mid,top,bot):
        W,H=self.width(),self.height()
        sign=1 if i==0 else -1
        focus=sign*self.bias
        bright=max(0,focus);dim=max(0,-focus)
        if self.phase!='idle':
            chosen=i==self.picked
            bright+=(int(chosen)-bright)*self.travel
            dim+=(int(not chosen)-dim)*self.travel
        span=max(12,mid if not i else W-mid)
        left=0 if not i else mid
        padding=54 if W>1200 else 34
        ox=left+padding
        p.fillRect(self.rect(),QColor(empires.PALETTES[self.race][1]).darker(205))
        h=bot-top
        scale=max((span+230)/self.sky.width(),h/self.sky.height())*(1+.025*bright)
        sw,sh=self.sky.width()*scale,self.sky.height()*scale
        x=left+span*.5-sw*(.59 if i else .67)+sign*(12*bright+4*sin(self.time*.17))
        x=min(left-95,max(left+span+95-sw,x))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(QRectF(x,top,sw,sh),self.sky,QRectF(self.sky.rect()))
        # Fade out before the station meets its own Home traffic. Do not
        # drag the parked formation backwards when the divider moves.
        traffic=(1.-empires.ease(self.travel/.64))*(1.-empires.ease(dim))
        if i and traffic>0:
            p.save()
            for pix,rect,opacity in formation(self.race,W,H,p.device().devicePixelRatioF()):
                p.setOpacity(opacity*traffic)
                p.drawPixmap(rect,pix,QRectF(pix.rect()))
            p.restore()
        shade=QLinearGradient(0,top,0,bot)
        for stop,alpha in ((0,195),(.16,0),(.43,0),(.62,110),(.72,230),(1,255)):
            shade.setColorAt(stop,QColor(5,9,14,alpha))
        p.fillRect(self.rect(),shade)
        if self.travel<1:
            p.setOpacity(1-self.travel)
            accent=self.ink
            edition='Living Universe' if i else 'EveJS Classic'
            detail, action = self.labels(i, edition)
            # Keep even the smallest supported window clear of the action rule.
            y=bot-min(185,max(165,H*.223))
            maxw=max(210,span-padding*2-30)
            label=('02' if i else '01')+'    /    '+self.race.upper()
            text(p,ox,y-4,12,label,accent,600,2)
            text(p,ox-2,y+51,46 if W>1200 else 38,edition,'#f4f6fb',600,-.5,maxw)
            text(p,ox,y+83,16,detail,'#c1d0dc',400,0,maxw)
            yy=bot-38
            p.setPen(QPen(QColor(accent),1))
            p.drawLine(QPointF(ox,yy-26),QPointF(ox+63+bright*100,yy-26))
            text(p,ox,yy,14,action,accent,600,.3,maxw-42)
            text(p,ox+p.fontMetrics().horizontalAdvance(action)+15+12*bright,yy+1,19,'→',accent,500)
            p.setOpacity(1.)
        p.fillRect(self.rect(),QColor(0,2,6,int((.11*(1-bright)+.45*dim)*255)))
        return i,bright,dim,mid,top,h,span,left

    def subject(self,p,i,bright,dim,mid,top,h,span,left):
        if span<12:return
        pix=hull(self.cast[i])
        target=min(span*(.80+.20*bright),h*(.49+.11*bright)*pix.width()/pix.height())
        height=target*pix.height()/pix.width()
        # The focused hull crosses the seam. The opposite hull retreats toward
        # the outer edge, leaving clear space for the foreground silhouette.
        # Leave headroom for the Caldari spire and Minmatar antennas. This
        # adjustment vanishes as the station takes over the diagonal.
        berth={'Caldari':.335,'Minmatar':.409}.get(self.race,.5) if i else .5
        center=left+span*(berth+((.605-berth) if i else -.105)*dim)
        anchor=mid+(-1 if i else 1)*(min(target*.23,self.width()*.071)-target*.5)
        center+=(anchor-center)*bright*(1-self.travel)
        center+=(self.width()*.64-center)*self.travel
        y=top+h*(.337+.078*self.travel)+3*sin(self.time*.54+i)
        p.save()
        try:
            p.setClipRect(QRectF(0,top,self.width(),h))
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.translate(center,y)
            p.rotate((0 if i else -7)+.55*sin(self.time*.27+i))
            rect=QRectF(-target/2,-height/2,target,height)
            if bright>.5 and self.phase=='idle':
                self.hit=(i,p.transform().inverted()[0],rect,silhouette(self.cast[i]))
            src=QRectF(pix.rect())
            if bright>.02:
                edge=light(self.cast[i],self.ink)
                for distance,opacity in ((6,.06),(2.6,.15),(1.2,.65)):
                    p.setOpacity(opacity*bright*(1-self.travel))
                    p.drawPixmap(rect.translated(-distance if i else distance,-distance*.48),edge,src)
            p.setOpacity(max(0,1-.10*(1-bright)-.65*dim)*(1-self.travel if self.picked!=i else 1))
            p.drawPixmap(rect,pix,src)
        finally:p.restore()

