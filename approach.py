"""Orbit traffic. Small projected ship models with individual flight lanes."""
from math import sin,cos,pi,atan2,degrees
from functools import lru_cache
from PyQt6.QtCore import Qt,QPointF,QRectF
from PyQt6.QtGui import QPen,QColor,QPolygonF,QLinearGradient,QRadialGradient,QPainter,QImage

def ease(a):
    t=max(0.,min(1.,a))
    return t*t*(3-2*t)

def halo(p,x,y,r,color,intensity):
    p.save()
    p.setOpacity(p.opacity()*intensity)
    g=QRadialGradient(x,y,r)
    g.setColorAt(0,QColor('#f1fcff'))
    g.setColorAt(.15,QColor(color))
    c=QColor(color);c.setAlpha(70);g.setColorAt(.45,c)
    c.setAlpha(0);g.setColorAt(1,c)
    p.setPen(Qt.PenStyle.NoPen);p.setBrush(g)
    p.drawEllipse(QPointF(x,y),r,r)
    p.restore()

@lru_cache(maxsize=24)
def model(kind,left,bank):
    # Render the hull in local flight coordinates, looking down the thrust axis
    # at a shallow angle. Cache the small supersampled mesh, never whole frames.
    img=QImage(464,224,QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    p=QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(232,112);p.scale(4,4)
    a=.48+.09*bank
    def project(x,y,z):
        return QPointF(x*.96+.24*(y*cos(a)+z*sin(a)),y*sin(a)-z*cos(a))
    def face(color,*verts):
        pts=QPolygonF([project(*v) for v in verts])
        p.setBrush(QColor(color))
        p.setPen(QPen(QColor(color),.12))
        p.drawPolygon(pts)
    def line(c,width,begin,end):
        p.setPen(QPen(QColor(c),width));p.drawLine(project(*begin),project(*end))
    # Top, bevel, lower plate, shadow. The warm side faces the local star.
    alloys=(('#6b7c86','#374959','#182534','#0c1421'),
            ('#c4b8a0','#827664','#32404a','#111d28'),
            ('#b76b3b','#7b432c','#3d3228','#111924'),
            ('#515960','#273544','#111c2a','#080f18'))
    def pod(x0,x1,y,z,w,h,material,tip=0):
        top,rim,side,shade=alloys[material]
        end=x1-tip
        rows=[(x0,w*.78,z+h*.72),(x0+min(2,(end-x0)*.24),w,z+h),(end,w*.92,z+h*.8)]
        if tip:rows.append((x1,w*.42,z+h*.33))
        for (u,r,b),(v,s,c) in zip(rows,rows[1:]):
            face(shade,(u,y+r,z),(v,y+s,z),(v,y+s*.84,z-h*.42),(u,y+r*.84,z-h*.42))
            face(side,(u,y+r,z),(v,y+s,z),(v,y+s*.9,c-.48),(u,y+r*.9,b-.48))
            face(rim,(u,y+r*.9,b-.48),(v,y+s*.9,c-.48),(v,y+s*.73,c),(u,y+r*.73,b))
            face(top,(u,y-r*.73,b),(v,y-s*.73,c),(v,y+s*.73,c),(u,y+r*.73,b))
            line('#f4ca91' if left else '#a2b9cb',.35,(u,y-r*.73,b),(v,y-s*.73,c))
        u,r,b=rows[0]
        face(shade,(u,y-r,b),(u,y+r,b),(u,y+r,z),(u,y-r,z))
    def lights(x,y,z,n):
        for j in range(n):
            line('#ffd18c' if j%4 else '#b6e5f4',.52,(x+j*1.65,y,z),(x+j*1.65+.78,y,z))
    def boom(k):
        y=k*(13 if kind==0 else 10)
        pod(-30,1,y*.62,0,6,2,3,7)
        pod(-43,6 if kind==0 else 19,y,1,3.8,3,0,10)
        pod(-36,-21,y,4,3.1,1.3,1)
        pod(-20,-16,y,4,3.1,1,2)
        pod(-47,-39,y,1,3,2,3)
        lights(-15,y+3,2,6)
    if kind==3:
        # Ore barge. Two broad gantries around a recessed central bin.
        alloys=alloys+(('#dfad47','#95702c','#503921','#1d1b19'),)
        def gantry(y):
            pod(-39,41,y,0,6.4,6,3,5)
            for x in (-34,-13,8,29):
                pod(x,x+15,y,4,6,4,4,3)
                for j in range(3):
                    line('#312f28',.88,(x+3+j*2,y+4,8),(x+1+j*2,y+6,5))
            pod(-46,-31,y,0,5,4,0)
            pod(35,47,y,0,6,3,0,2)
            line('#ffdd91',1,(29,y+5,2),(43,y+5,2))
            lights(-29,y+6,3,5)
        gantry(-13)
        pod(-41,24,0,-1,12,4,0,5)
        pod(-26,22,0,3,8,1,3)
        for x in range(-19,22,6):line('#586372',1.8,(x,-7,4),(x,7,4))
        pod(-38,-13,0,3,9,10,3,4)
        pod(-36,-15,0,13,7,3,4,3)
        lights(-34,8,11,10)
        gantry(13)
        p.end()
        return img
    if kind!=1:boom(-1)
    pod(-44,49,0,0,8,5,3,21)
    pod(-39,38,0,4,7,3,0,16)
    if kind==0:
        # Broad segmented armour with diagonal ceramic outriggers.
        pod(-21,47,0,6,6,2,1,23)
        for i in range(6):
            x=-21+i*7
            pod(x,x+6.6,4,4,4.7,2.1,2 if i==4 else 1)
            line('#31383d',.5,(x,3,6.1),(x+3,7,6))
        pod(-34,-6,0,7,5,4,3,10)
        pod(-29,-12,0,11,4,1.7,1,4)
        line('#f9b753',.7,(-23,4,10),(-13,4,10))
        for i in range(3):line('#a7b3b6',.55,(-27+i*3,0,12),(-28+i*3,0,18-i*2))
    elif kind==1:
        # Long spine and six independent freight bays.
        pod(-47,-29,0,2,11,7,0,3)
        for j in range(6):
            x=-29+10*j
            pod(x,x+8.8,0,2,10,6,[0,2,3,0,1,0][j])
            for i in range(3):
                line('#24303a',.55,(x+2+i*2,9,2),(x+2+i*2,9,7))
        pod(30,46,0,4,7,5,0,6)
        lights(31,6,7,6)
    else:
        # Low destroyer prow with swept, raised command block.
        pod(2,52,-4,2,3,4,0,17)
        pod(2,52,4,2,3,4,0,17)
        pod(-32,45,0,5,4,2,0,18)
        pod(-28,-7,0,9,4,5,3,8)
        lights(-25,4,12,7)
        pod(-30,-8,0,7,4,3,0,6)
        pod(9,17,0,6,4,2,2)
        pod(-9,33,5,1,3,3,0,15)
    for x in (-34,-29,-26,-19,-12,3,11,23,26):
        line('#73808a',.5,(x,8,1),(x,8,3))
    lights(-22,8,3,8);lights(5,8,2,9)
    if kind!=1:boom(1)
    p.end()
    return img

def vessel(p,x,y,angle,length,t,kind,alpha):
    # Mirror travel horizontally rather than rolling the sunlit deck upside down.
    left=abs(angle)>90
    p.save()
    p.setOpacity(p.opacity()*alpha)
    p.translate(x,y)
    p.rotate(angle-180 if left else angle)
    p.scale((-1 if left else 1)*length/100,length/100)
    img=model(kind,left,kind-1)
    p.drawImage(QRectF(-58,-28,116,56),img)
    for j,(sx,sy) in enumerate((((-48,-7),(-42,3)),((-47,-4),(-44,1)),((-47,-6),(-43,2)),((-48,-9),(-42,6)))[kind]):
        plume=('#64cdff','#ffb76a','#86c6ff','#77eada')[kind]
        reach=(29 if kind in (0,2) else 15)*(1+.04*sin(t*4.4+j))
        for color,r,m in ((plume,2,1),('#e6faff',.65,.6)):
            g=QLinearGradient(sx-reach*m,sy,sx,sy)
            clear=QColor(color);clear.setAlpha(0)
            g.setColorAt(0,clear);g.setColorAt(1,QColor(color))
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(g)
            p.drawPolygon(QPolygonF([QPointF(sx-reach*m,sy),QPointF(sx,sy-r),QPointF(sx,sy+r)]))
        halo(p,sx,sy,7,plume,.88)
    halo(p,4,3,2.1,'#ffb665',.45+.32*cos(t*3))
    p.restore()

# x/y knots, traversal seconds, phase, length (as fraction of frame width),
# hull class and shadow plane. All recycles occur beyond a border or under cover.
def lanes(lu,tile):
    if not lu:
        return [
            ((1.13,.53),(.81,.86),(.28,.65),26,.31,.069,0,'horizon'),
        ]
    tower=.817 if tile else .782
    return [
        ((.23,.29),(.53,.19),(tower,.26),19,.49,.061,2,'behind'),
        ((tower,.43),(.51,.52),(.10,.67),30,.24,.062,1,'outward'),
        ((tower,.66),(.59,.75),(.10,.97),39,.13,.076,3,'outward'),
        ((1.15,.88),(.85,.76),(tower-.088,.57),23,.35,.059,0,'berth'),
        ((tower,.09),(.91,.03),(1.12,-.07),16,.31,.024,2,'right'),
        ((1.14,.36),(.94,.43),(tower,.51),30,.56,.045,1,'behindRight'),
    ]

def flight(lane,t,tile=False):
    (ax,ay),(bx,by),(cx,cy),period,phase,size,kind,route=lane
    u=(t/period+phase)%1
    # Continuous velocity at cruise, decelerate only on final docking.
    z=u if route!='berth' else u*(1.55-.55*u)
    x=(1-z)**2*ax+2*z*(1-z)*bx+z*z*cx
    y=(1-z)**2*ay+2*z*(1-z)*by+z*z*cy
    dx=(1-z)*(bx-ax)+z*(cx-bx)
    dy=(1-z)*(by-ay)+z*(cy-by)
    if route=='outward':scale=.55+.65*z
    elif route=='right':scale=.64+.43*z
    elif route=='horizon':scale=1.15-.52*z
    else:scale=1.1-.68*z
    alpha=ease(z/.14)*ease((1-z)/.16)
    if route=='horizon':alpha*=ease((x-.46)/.19)
    if route in ('outward','behind'):alpha*=ease((x-(.12 if tile else .33))/.18)
    return x,y,dx,dy,size*scale*(1.9 if tile else 1),kind,route,alpha

def traffic(p,r,t,lu,amount=1.,tile=False):
    if amount<=0:return
    p.save();p.setClipRect(r);p.translate(r.topLeft())
    p.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.SmoothPixmapTransform)
    base=p.opacity()*amount
    w,h=r.width(),r.height()
    if lu:
        cx,cy=(.80,.35) if tile else (.775,.46)
        for i in range(12):
            a=2*pi*i/12+t*.065
            u,v=cos(a),sin(a)
            if abs(u)<.23 and v<0:continue
            halo(p,w*(cx+u*(.29 if tile else .31)),h*(cy+v*.19-u*.046),
                 1.4 if tile else 2.4,'#ffc576',.46*amount*ease((abs(u)+v+.1)*3))
    elif tile:
        halo(p,.962*w,.527*h,12+sin(2*t),'#ffc576',.65*amount)
    for lane in lanes(lu,tile):
        x,y,dx,dy,size,kind,route,alpha=flight(lane,t,tile)
        if alpha<=.001:continue
        p.save()
        # The far lanes cross behind the station core, not over the tower.
        if route in ('behind','outward'):
            p.setClipRect(QRectF(0,0,w*(.748 if tile else .735),h),Qt.ClipOperation.IntersectClip)
        if route in ('right','behindRight'):
            edge=w*(.87 if tile else .825)
            p.setClipRect(QRectF(edge,0,w-edge,h),Qt.ClipOperation.IntersectClip)
        p.setOpacity(base)
        vessel(p,x*w,y*h,degrees(atan2(dy*h,dx*w)),size*w,t,kind,
               alpha*(.88 if kind==0 else .76))
        p.restore()
    p.restore()
