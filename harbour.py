"""Light traffic and tactical overlays drawn independently of the still artwork."""
from math import cos, sin, exp, hypot, pi
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPen, QLinearGradient, QRadialGradient
import empires
from orbital_traffic import belt, flyby, patrol

# Berths in the 500 x 225 camera gate. Each port has its own approach heading.
PORTS={
    'Amarr': (((358,76),(378,151)),((286,107),(377,117))),
    'Caldari': (((334,110),(408,99)),((282,111),(360,105))),
    'Gallente': (((309,66),(363,133)),((273,92),(352,77))),
    'Minmatar': (((292,111),(381,117)),((277,98),(357,122))),
}
TARGETS=((260.,52.5,20.),(283.,146.75,24.5))
DEFENCE=(391.,164.)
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

def path(a,b,u,sag):
    u=max(0.,min(1.,u))
    return mix(a[0],b[0],u),mix(a[1],b[1],u)+4*sag*u*(1-u)

def route(p,origin,dest,u,departure,sag,ink,scale):
    if not 0<u<1:return
    # Inbound contacts brake before the bay. Outbound ones align, then accelerate.
    k=u if departure else 1-u
    distance=.38*k+.62*k*k
    if k>.885:distance+=.65*((k-.885)/.115)**3
    x,y=path(origin,dest,min(1,distance),sag)
    dx,dy=dest[0]-origin[0],dest[1]-origin[1]+4*sag*(1-2*min(1,distance))
    speed=hypot(dx,dy)
    if distance>1:
        x+=(distance-1)*dx;y+=(distance-1)*dy
    if not departure:dx=-dx;dy=-dy
    power=empires.ease(k/.06)*empires.ease((1-k)/.078)
    warp=empires.ease((k-.81)/.16)
    size=scale*(.44+.64*distance)
    glow(p,x,y,7*size+warp*5,ink,power*(.53+.25*warp))
    streak(p,x,y,dx,dy,8*size+warp*speed*.44,ink,power,1.25*size)
    # Distant traffic resolves as paired drive lights, with port and starboard strobes.
    p.save();p.translate(x,y)
    from math import atan2,degrees
    p.rotate(degrees(atan2(dy,dx)))
    p.scale(size,size)
    for side in (-1,1):
        glow(p,-.88,side*.89,1.64,'#def7ff',power)
        if sin(u*27+side*2)>.65:
            glow(p,1.85,side*1.52,1.25,'#ff8368' if side<0 else '#88ffdb',power*.96)
    glow(p,2,0,1.36,'#fff7da',power)
    p.restore()
    flare=exp(-((k-.926)/.027)**2)
    glow(p,x,y,8,ink,flare,.97);glow(p,x,y,1.3,'#ecfaff',flare,14)

def locks(p,x,y,r,t):
    # A thin persistent box, then four sharper corner segments close onto it.
    r+=10*(1-empires.ease(t/.55))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(48,3,9,147),1.6));p.drawRect(QRectF(x-r,y-r,r*2,r*2))
    p.setPen(QPen(QColor(255,60,54,190),.76));p.drawRect(QRectF(x-r,y-r,r*2,r*2))
    p.setPen(QPen(QColor('#ff6358'),1.47))
    for a in (-1,1):
        for b in (-1,1):
            c=QPointF(x+a*r,y+b*r)
            p.drawLine(c,c-QPointF(a*5,0));p.drawLine(c,c-QPointF(0,b*5))
    p.setPen(QPen(QColor(254,82,66,225),1))
    p.drawLine(QPointF(x-5,y-r-3),QPointF(x+5,y-r-3))

def volley(p,a,b,u,color,bend):
    if not 0<=u<1.78:return
    if u<1:
        x,y=path(a,b,u,bend)
        dx,dy=b[0]-a[0],b[1]-a[1]+4*bend*(1-2*u)
        for radius,power in ((3,.26),(.93,.95)):
            streak(p,x,y,dx,dy,24,color,power,radius)
        glow(p,x,y,4.2,color,.91)
        glow(p,x,y,1.35,'#f8fcff',1)
        return
    age=(u-1)/.78
    x,y=b[:2]
    amp=(1-age)**2
    glow(p,x,y,12+age*7,color,.92*amp)
    glow(p,x,y,5,'#fff6db',amp)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(tint(color,amp*.94),1.2))
    r=4+age*18
    start=144 if a[0]<b[0] else -40
    p.drawArc(QRectF(x-r,y-r*.87,r*2,r*1.74),start*16,77*16)
    for i in range(7):
        a0=2.4*i;rad=(.6+age)*(.3+(i*11%6)*.14)*14
        streak(p,x+rad*cos(a0),y+rad*sin(a0),cos(a0),sin(a0),2.65,color,amp,.78)

def traffic(p,rect,race,lu,index,t,*,tile=False):
    key=empires.frame_index(race,lu,index)
    if key is None or t<=0 or rect.isEmpty():return
    plate=empires.still(empires.keys(race,lu)[key])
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
        if lu and key==2:
            for i,(x,y,r) in enumerate(TARGETS):
                age=t-i*.48
                if age<=0:continue
                locks(p,x,y,r,age)
                clock=(age-.55-i*1.15)%4.8
                a=(x+8,y);b=(DEFENCE[0]+i*3,DEFENCE[1]-9*i)
                volley(p,a,b,clock/.96,'#ff7755',-11+16*i)
                volley(p,b,a,(clock-1.6)/.83,ink,14-24*i)
                volley(p,b,a,(clock-1.8)/.83,ink,12-24*i)
            return
        if lu:
            first,second=PORTS[race][key]
            for x,y in (first,second):
                glow(p,x,y,4.1,ink,.44+.18*sin(3*t+x))
                glow(p,x,y,1.4,'#edffff',.86)
            for n,(start,duration,leave,origin,end,bend) in enumerate((
              (-.5,6.6,False,first,(172,43),-16),
              (1.3,6.9,True,second,(462,51),12),
              (7.2,6.9,False,second,(462,182),-16),
              (10.,6.1,True,first,(179,134),18),
              (14.2,7.8,False,first,(180,74),-19),
              (16.1,6.7,True,second,(461,119),12))):
                route(p,origin,end,(t-start)/duration,leave,bend,ink,1.55)
            # Keep the industrial foreground on the two peaceful station
            # views. The defence view above retains its own combat timeline.
            if not tile:
                right = key==0 and race in ('Amarr','Gallente')
                at = QPointF(436,130) if right else QPointF(268,146)
                belt(p,at,107 if right else 126,t,ink,shadow=False)
                phase = flyby(t)
                if phase is not None:
                    p.setOpacity(opacity*empires.ease(phase/.125)*empires.ease((1-phase)/.13))
                    patrol(p,race,QPointF(161+355*phase,122-13*sin(pi*phase)),27,phase,ink,shadow=False)
                    p.setOpacity(opacity)
        # High orbit transits stay above or below the main ship.
        for start,duration,y,side in ((-.62,7.65,33,1),(8.05,9.,179,-1),(16.4,6.8,46,1)):
            if lu and side==1:continue
            u=(t-start)/duration
            if 0<u<1:
                x=mix(174.,477.,u if side>0 else 1-u)
                yy=y+side*8*sin(pi*u)
                a=empires.ease(u/.12)*empires.ease((1-u)/.15)
                glow(p,x,yy,5,ink,a*.67)
                streak(p,x,yy,side,0,13,ink,a,.97)
                glow(p,x,yy,1.35,'#efffff',a)
    finally:p.restore()
