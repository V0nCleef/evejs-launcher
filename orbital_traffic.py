"""One foreground for both station views, painted on the parent's frame clock.

Only finished small illustrations are used. The dark entrance carries coverage
masks instead of the full-color mining artwork. No simulation or I/O per frame.
"""
from functools import lru_cache
from math import cos, sin, pi
from pathlib import Path
import struct
import zlib

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QImage, QLinearGradient, QPainter, QPen,
                         QPixmap, QRadialGradient, QTransform)

ART = Path(__file__).with_name("art") / "flight"
PATROL = {"Amarr": ("Punisher", .054, .235, -6.5),
          "Caldari": ("Kestrel", .062, .565, 1.5),
          "Gallente": ("Incursus", .050, .250, -10.0),
          "Minmatar": ("Rifter", .055, .800, 4.0)}
PASS_TIME = 5.35
INTERVAL = 13.8
HOVER_WAIT = 3.0
FACES = (((.32,.68),(.18,.58)),((.56,.36),(.64,.58)))

# Mining heads and visible engine outlets in the two orthographic views.
# Fractions are projected from the fitted locators of the ORE Retriever.
MOUNTS = {
    "retriever-a": ((.7874,.1436), (.2909,.2675), (.0108,.4836), (.1124,.8221)),
    "retriever-b": ((.7768,.4795), (.2796,.1813), (.0111,.4858)),
}


def ease(value):
    v = min(1., max(0., value))
    return v*v*(3.-2.*v)


def flyby(t, delay=1.25):
    """A selector leaves the first pass unarmed until someone lingers there."""
    if delay is None or t < delay:
        return None
    age = (t-delay) % INTERVAL
    return age / PASS_TIME if age < PASS_TIME else None


def tint(ink, a):
    c = QColor(ink)
    c.setAlphaF(max(0., min(1., a)))
    return c


def glow(p, at, radius, color, strength, stretch=1.):
    if strength <= .006:
        return
    g = QRadialGradient(at, radius)
    for k, v in ((0.,1.), (.16,.64), (.44,.19), (.7,.047), (1.,0.)):
        g.setColorAt(k, tint(color, v*strength))
    p.save()
    if stretch!=1.:
        p.translate(at)
        p.scale(stretch, 1.)
        p.translate(-at)
    p.fillRect(QRectF(at.x()-radius,at.y()-radius,2*radius,2*radius),g)
    p.restore()


@lru_cache(maxsize=16)
def plate(name, silhouette=False):
    if not silhouette:
        src = QPixmap(str(ART / (name+".png")))
        if src.isNull() or not src.hasAlphaChannel():
            raise ValueError(f"Missing traffic plate {name}")
        return src
    data = (ART/(name+".mask")).read_bytes()
    w,h = struct.unpack_from(">HH",data)
    if not (1<=w<=256 and 1<=h<=256):
        raise ValueError(name)
    stream = zlib.decompressobj()
    raw = stream.decompress(data[4:],w*h+1)
    if len(raw)!=w*h or not stream.eof or stream.unused_data:
        raise ValueError(name)
    tile = QImage(w,h,QImage.Format.Format_ARGB32_Premultiplied)
    tile.fill(QColor("#030509"))
    tile.setAlphaChannel(QImage(raw,w,h,w,QImage.Format.Format_Alpha8))
    return QPixmap.fromImage(tile)


@lru_cache(maxsize=24)
def edge(name, color):
    src = plate(name,True).copy()
    brush = QPainter(src)
    brush.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    brush.fillRect(src.rect(),QColor(color))
    brush.end()
    return src


@lru_cache(maxsize=60)
def smaller(tile, size):
    # Qt bilinear sampling alone skips over fine panel lines and lights on a
    # tiny ship. Prefilter a small set of levels once for each monitor scale.
    return tile.scaledToWidth(size,Qt.TransformationMode.SmoothTransformation)


def level(p,tile,width):
    tm = p.combinedTransform()
    pixels = width*(tm.m11()**2+tm.m12()**2)**.5
    for stop in (16,32,64,96):
        if pixels<=stop and stop<tile.width():
            return smaller(tile,stop)
    return tile


def draw_object(p, name, at, width, angle, ink, shadow, flip=False):
    """Return local-to-scene registration for the beams and running lights."""
    source = plate(name,shadow)
    h = width * source.height() / source.width()
    tile = level(p,source,width)
    pose = QTransform()
    pose.translate(at.x(),at.y())
    pose.rotate(angle)
    if flip:
        pose.scale(-1,1)
    dst = QRectF(-width/2,-h/2,width,h)
    src = QRectF(tile.rect())
    p.save()
    p.setWorldTransform(pose,True)
    if shadow:
        opacity = p.opacity()
        p.setOpacity(opacity*(.53 if width>=24 else .27))
        p.drawPixmap(dst.translated(.56 if flip else -.56,-.68),
                     level(p,edge(name,QColor(ink).name()),width),src)
        p.setOpacity(opacity)
    p.drawPixmap(dst,tile,src)
    p.restore()
    pose.translate(-width/2,-h/2)
    pose.scale(width,h)
    return pose


def beam(p, a, b, t, ink, shadow, index):
    # Independent, overlapping cycles. Heat builds at the contact and travels
    # back along the beam as ore flashes in the dust.
    period = 5.8+.28*index
    cycle = (t + (2.1, .9, 4.5, 2.64)[index]) % period
    k = ease(cycle/.55)*ease((period-.35-cycle)/.59)
    if k<=0.:
        return
    flicker = .93+.05*sin(t*9.4+index)+.019*sin(t*22.2-index)
    power = k*flicker*(.81 if shadow else .98)
    pulse = 1.-(cycle*.84 + .24*index)%1.
    shade = "#ffbc6e"
    for width, color, alpha in ((4.7,shade,.10),(2.05,"#ff9850",.39),(.83,"#fff4bf",.98)):
        p.setPen(QPen(tint(color,alpha*power),width,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        p.drawLine(a,b)
    glow(p, a+(b-a)*pulse, 3.8, "#ffebb6", .39*power)
    glow(p, a, 4.1, ink, power)
    glow(p, a, 1.6, "#ffffef", power)
    glow(p, b, 13+1.4*sin(6*t+index), "#ff7c2d", .79*power)
    glow(p, b, 3.5, "#ffffdb", power)
    glow(p, b, 1.5, "#fffbed", power, 4.2)
    # Ejecta lifts away from the contact, coasting into darkness.
    for j in range(5):
        phase = (t*(.94+.07*j) + .43*j + .57*index)%1
        direction = j*2.39+index
        pt = b + QPointF(cos(direction),sin(direction))*(phase*(7.+j*2.3))
        p.setPen(QPen(tint("#ffca87",power*(1-phase)**1.55),1.+.55*(1-phase)))
        p.drawPoint(pt)


def belt(p, center, width, t, ink, *, shadow):
    """Two barges working opposite faces of a drifting rock field, 320 × 132."""
    if width<12 or p.opacity()<=.004:
        return
    p.save()
    try:
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(center)
        p.scale(width/320,width/320)
        p.translate(-160,-66)
        if shadow:
            glow(p, QPointF(154,58),118,ink,.18,1.66)
            glow(p, QPointF(52,97),55,ink,.17,1.55)
            glow(p, QPointF(269,33),50,ink,.19,1.45)
        # Sparse, irregularly-spaced fragments in the same prograde drift.
        base = p.opacity()
        for i,(x,y,span) in enumerate(((15,54,10),(33,46,6),(72,32,14),
                (87,37,5),(100,17,7),(119,24,10),(167,10,5),(194,34,11),
                (222,49,6),(237,70,12),(252,79,6),(293,90,16),(278,101,5),
                (183,108,8),(153,94,5),(99,113,11),(126,103,4))):
            p.setOpacity(base*(.45+.16*(i%4)))
            pt = QPointF(x+4*sin(t*.097+2*i),y+3*cos(t*.138+i))
            draw_object(p,"rock"+str(1+i%3),pt,span,i*73+t*(1+i%3),ink,shadow)
        p.setOpacity(base)
        # Both ore contacts are expressed in the rock's local space, so the
        # tiny rotations never separate a laser from the face it is cutting.
        rock = draw_object(p,"rock1",QPointF(146+2*sin(.24*t),51+2*cos(.31*t)),62,
                           -7+5*sin(.16*t),ink,shadow)
        rock2 = draw_object(p,"rock3",QPointF(207+2*cos(.27*t),85+2*sin(.36*t)),46,
                            15+8*sin(.23*t),ink,shadow)
        draw_object(p,"rock2",QPointF(102+3*sin(.31*t),56+2*cos(.23*t)),23,12+t*.9,ink,shadow)
        draw_object(p,"rock2",QPointF(251+2*cos(.22*t),109+3*sin(.25*t)),24,96-t*1.1,ink,shadow)
        for i,(name,at,size,roll,target) in enumerate((
              ("retriever-a",QPointF(55+4*sin(.32*t),92+2*sin(.44*t)),70,-2+1.2*sin(.32*t),rock),
              ("retriever-b",QPointF(271+3*cos(.33*t),31+2*sin(.36*t)),55,-3+1.1*sin(.31*t),rock2))):
            craft = draw_object(p,name,at,size,roll,ink,shadow,flip=bool(i))
            sockets = MOUNTS[name]
            for j,(x,y) in enumerate(sockets[2:]):
                nozzle = craft.map(QPointF(x,y))
                glow(p,nozzle,5.6,ink,.55+.05*sin(t*3+i+j),1.6)
                glow(p,nozzle,1.45,"#eaffff",.85)
            for j in (0,1):
                u,v = FACES[i][j]
                contact = target.map(QPointF(u+.038*sin(.86*t+i),v+.043*cos(.73*t+j)))
                beam(p,craft.map(QPointF(*sockets[j])),contact,t,ink,shadow,2*i+j)
    finally:
        p.restore()


def patrol(p, race, center, width, phase, ink, *, shadow):
    """Track the hull in color, or the hot exhaust behind it in the dark."""
    if phase is None or width<12:
        return
    _, nx, ny, bank = PATROL[race]
    ship = level(p,plate(race),width)
    height = width*ship.height()/ship.width()
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.translate(center)
    p.rotate(bank-7*cos(pi*phase))
    k = p.opacity()
    nozzle = QPointF(width*(nx-.5),height*(ny-.5))
    wake = nozzle-QPointF(.24*width,0.)
    if shadow:
        # Pin the hottest part of the plume to the reflection in scene space.
        # Changing a hull's pitch rotates the ship around this point.
        p.translate(-wake)
        glow(p,wake,width*.9,ink,.56,1.33)
        glow(p,wake-QPointF(.09*width,0.),width*.33,ink,.64,2.)
    end = nozzle + QPointF(-width*(1.29 if shadow else .94),0.)
    burn = QLinearGradient(end,nozzle)
    for stop,power in ((0.,0.),(.64,.22),(.94,.82),(1.,1.)):
        burn.setColorAt(stop,tint(ink,power))
    for thick,power in ((.126,.20),(.05,.46),(.017,.90)):
        p.setOpacity(k*power)
        p.setPen(QPen(burn,thick*width))
        p.drawLine(nozzle,end)
    p.setOpacity(k)
    glow(p,nozzle,width*.21,ink,.88,2.)
    if shadow:
        glow(p,wake,width*.125,"#fff9de",.71,2.4)
        p.setOpacity(k*.77)
    p.drawPixmap(QRectF(-width/2,-height/2,width,height),ship,QRectF(ship.rect()))
    p.setOpacity(k)
    glow(p,nozzle,width*.093,"#effaff",1.,1.52)
    glow(p,nozzle,width*.031,"#fffde5",.87,5.)
    if not shadow:
        glow(p,QPointF(width*.17,0.),width*.033,ink,.87)
    p.restore()
