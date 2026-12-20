"""Silent companion acting. Driven by the existing paint clock, never a service poll."""
from math import cos, sin, pi
from random import uniform
from time import monotonic

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient)
from lyra_uniforms import path

# All geometry uses the same 1254-unit head and uniform rig as the chibi.
GOLD = '#ffd381'
INK = '#331e28'
CREAM = '#fff2d6'
LIDS = '#422027'
NO = Qt.PenStyle.NoPen
LONG_MUTE = 120.
POUT = 4.2
DELIGHT = 2.6


def ease(value):
    v = min(1., max(0., value))
    return v*v*(3.-2.*v)


def pen(color, width):
    return QPen(QColor(color), width, Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


class Watch:
    """One routine at a time. Never surprise the user with audio, tips or popups."""
    def __init__(self):
        self.rest(monotonic(), 8)
        self.entry = None
        self.index = 0
        self.consent_known = True
        self.reset_quiet()

    def reset_quiet(self):
        self.quiet_since = self.pout_due = self.cheer = None
        if self.scene == 'pout':
            self.rest(monotonic())

    @staticmethod
    def quiet(o):
        return o.muted or not o.voice or o.voiceGain <= 0

    @staticmethod
    def available(o):
        w = o.window
        if (o.stopped or o.suspended or not o.animated or o.picker is not None or
                not o.mascot or w.window().isMinimized() or w.isHidden() or
                getattr(w,'tour_active',False)):
            return False
        shell = getattr(w,'orbit_shell',None)
        if shell and getattr(getattr(shell,'split',None),'phase',None) != 'closed':
            return False
        return not any(widget and widget.isVisible() for widget in
                       (getattr(w,'teaser',None),getattr(w,'connected_selector',None)))

    def channel(self, o, now):
        # Observe the combined channel. Releasing just one of two mutes changes nothing.
        if not self.available(o) or not self.consent_known:
            self.reset_quiet()
        elif self.quiet(o):
            if self.quiet_since is None:
                self.quiet_since = now
                self.pout_due = now + LONG_MUTE
                self.cheer = None
        elif self.quiet_since is not None:
            long_enough = now >= self.quiet_since + LONG_MUTE
            turned = (now-self.start)/POUT if self.scene=='pout' else None
            self.reset_quiet()
            hub = getattr(o.window,'orbit_errors',None)
            if long_enough and not (hub and hub.pending):
                self.rest(now)
                self.entry = turned if turned is not None and 0 <= turned < 1 else None
                self.cheer = now

    def rest(self, now, seconds=12):
        self.next = now+seconds
        self.scene = ''
        self.start = now

    def frame(self, o, now, dragging=False):
        w = o.window
        hub = getattr(w, 'orbit_errors', None)
        if not self.available(o):
            self.reset_quiet()
            self.rest(now)
            return '', 0.
        # Master mute and announcements can be persisted or adopted at startup.
        # Only explicit channel changes above may trigger the welcome-back animation.
        if self.quiet(o) and self.quiet_since is None and self.consent_known:
            self.channel(o,now)
        elif not self.quiet(o) and self.quiet_since is not None:
            self.reset_quiet()
        if hub and hub.pending:
            self.cheer = None
            self.rest(now)
            return 'alert', 1.
        if self.cheer is not None:
            age = now - self.cheer
            interrupted = (dragging or (o.voice_active and o.last_line != 'unmute') or
                           (o.last_pose > self.cheer and o.expression not in ('unmute','hello')))
            if 0 <= age < DELIGHT and not interrupted:
                return 'delighted', age / DELIGHT
            self.cheer = None
        if o.voice_active:
            self.rest(now)
            return '', 0.
        if dragging:
            self.rest(now)
            return 'carry', 1.
        elapsed = now-o.last_pose
        if elapsed < 1.8:
            if self.scene:
                self.rest(now)
            return o.expression, max(0., elapsed / 1.8)
        if self.scene == 'pout':
            if now-self.start < POUT:
                return 'pout', (now-self.start)/POUT
            self.rest(now,22)
        if self.scene and (now-self.start >= 4.4 or
                           (self.scene=='music' and (o.muted or not o.is_music_playing()))):
            self.rest(now,(21,28,17,34,25)[self.index % 5])
        if not self.scene and self.pout_due is not None and now >= self.pout_due:
            self.pout_due = now + uniform(210.,360.)
            self.scene, self.start = 'pout', now
            return 'pout', 0.
        if now >= self.next and not self.scene:
            rotate = ('drone','music','coffee','snooze','star','music','snooze','coffee')
            self.scene=rotate[self.index % len(rotate)]
            if self.scene=='music' and (o.muted or not o.is_music_playing()):
                self.scene='star' if self.index % len(rotate)==1 else 'drone'
            self.start=now
            self.index+=1
        return self.scene, (now-self.start)/4.4 if self.scene else 0.


def acting(scene, x):
    """Separate head rotation, nod and expression. Enter and leave continuously."""
    weight = ease(x*6)*ease((1-x)*6)
    if scene=='pout':
        away = ease((x-.10)/.15)*(1-ease((x-.76)/.17))
        return 2.8*away-5*bump(x,.125,.27), -13*away + 11*bump(x,.70,.84), 'pout', weight
    if scene=='delighted':
        # Almost smiles, looks away before anyone notices, grudgingly nods once.
        look = ease((x-.24)/.17)*(1-ease((x-.52)/.18))
        return -3*bump(x,.035,.25)+5*look, -12*look+39*bump(x,.65,.845)-6*bump(x,.845,.97),'delighted',weight
    if scene=='snooze':
        fall = ease(x/.42)*(1-ease((x-.65)/.10))
        jolt = sin(pi*min(1.,max(0.,(x-.67)/.22)))
        return 12*fall-5*jolt, 39*fall-25*jolt, 'sleep' if x<.70 else 'startled', weight
    if scene=='coffee':
        sip = ease((x-.29)/.14)*ease((.80-x)/.12)
        return -6*weight, 32*sip, 'sip' if sip>.4 else 'smile', weight
    if scene=='drone':
        return (9*sin(2*pi*x-.65)*weight, -17*sin(pi*x)*weight,
                'startled' if .44<x<.67 else 'curious', weight)
    if scene=='music':
        return (8*weight*sin(6*pi*x), -28*weight*cos(12*pi*x), 'happy', weight)
    if scene=='star':
        return -8*weight, -14*weight, 'wink' if .28<x<.53 else 'smile', weight
    if scene in ('hello','unmute','land','done','ready','updateDone','tips'):
        return 0,0,'wink' if .30<x<.49 else 'smile',weight
    if scene in ('launch','update','backup','recovery'):
        return 0,0,'curious',weight
    if scene=='alert':
        return -4,0,'concern',1.
    if scene=='carry':
        return 5,0,'startled',1.
    if scene=='mute':
        return 0,0,'sleep',weight
    return 0,0,'',0.


def turn(scene,x,entry=None):
    """Yaw around the neck in radians. The glance leads, the crown follows."""
    if scene=='pout':
        swing=ease((x-.101)/.132)*(1-ease((x-.753)/.165))
        return .466*swing+.037*bump(x,.216,.314)-.062*bump(x,.543,.722)-.026*bump(x,.898,.99)
    # When unmuted mid-pout, turn back to the player from that exact pose.
    start=turn('pout',entry) if entry is not None else 0.
    return start*(1-ease(x/.155))+.181*ease((x-.238)/.167)*(1-ease((x-.505)/.182))


def profile(u,angle,lag):
    # Orthographic projection about a vertical axis through the skull.
    # The face and centre part are on the front of the dome. The tips of
    # the curls sit behind the temples and lag a few frames on each turn.
    r=(u-634)/518
    angle+=lag*ease((abs(r)-.40)/.55)
    z=348-314*r*r
    return 634+(u-634)*cos(angle)-z*sin(angle)


def nape(p,art,scene,x,entry):
    # The head turn reveals the shaded locks behind the stationary collar.
    # Sample the inside of her own curls for the current faction's highlights.
    u=art.width()/1254
    p.save()
    p.translate(-53*sin(turn(scene,x,entry)),0)
    lock=path((300,678),(348,763,387,803,356,817),(399,822,414,818,432,793),
              (435,813,429,826,404,832),(458,845,480,810,517,808),
              (654,813,727,829,784,818),(811,842,853,851,899,794),(934,667))
    p.setBrush(QColor('#281721'))
    p.setPen(pen('#241621',9))
    p.drawPath(lock)
    p.setClipPath(lock)
    p.drawPixmap(QRectF(318,665,274,183),art,QRectF(259*u,645*u,166*u,167*u))
    p.drawPixmap(QRectF(592,665,343,183),art,QRectF(830*u,645*u,146*u,158*u))
    shadow=QLinearGradient(0,719,0,849)
    shadow.setColorAt(0,QColor(22,9,24,237))
    shadow.setColorAt(.55,QColor(30,12,25,164))
    shadow.setColorAt(1,QColor(35,15,24,42))
    p.fillPath(lock,shadow)
    p.restore()


def turned_head(p,art,rect,head,scene,x,blink,ink,level,entry):
    """Bind expression, voice and hair to the same rotating surface."""
    theta=turn(scene,x,entry)
    lag=.56*(turn(scene,x-.026,entry)-theta)
    # Supersample the short performance, including the edge of the chin.
    # Keep one continuous shared edge between adjacent projected ribbons.
    side=max(288,2*art.width())
    h=round(side*.71)
    unit=side/1254
    skin=QPixmap(side,h)
    skin.fill(Qt.GlobalColor.transparent)
    q=QPainter(skin)
    try:
        q.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.SmoothPixmapTransform)
        q.scale(unit,unit)
        q.setClipRegion(head)
        chin=path((0,0),(1254,0),(1254,875),(801,875),(792,815),(747,799),(700,772),
                  (636,781,563,771),(499,785,478,818,460,865),(0,875))
        q.setClipPath(chin,Qt.ClipOperation.IntersectClip)
        q.drawPixmap(rect,art,QRectF(art.rect()))
        q.setClipping(False)
        silence_face(q,scene,x,blink,ink,level is not None)
        if level is not None:
            speech(q,level)
    finally:q.end()
    projected=QPixmap(side,h)
    projected.fill(Qt.GlobalColor.transparent)
    q=QPainter(projected)
    try:
        q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # Quantise the shared edge to a surface texel before the final
        # antialiased rotation. Otherwise half-covered edges leave seams.
        left=round(profile(0,theta,lag)*unit)
        for i in range(1,49):
            right=round(profile(i*1254/48,theta,lag)*unit)
            q.drawPixmap(QRectF(left,0,right-left,h),skin,QRectF((i-1)*side/48,0,side/48,h))
            left=right
    finally:q.end()
    p.drawPixmap(QRectF(0,0,1254,h/unit),projected,QRectF(projected.rect()))


def speech(p,level):
    p.setBrush(QColor("#812f31"))
    p.setPen(QPen(QColor("#5d231a"),4))
    p.drawPath(path((625,718),(653,707,684,718),(654,715+60*level,625,718)))


def silence_face(p,scene,x,blink,ink,speaking):
    """Draw in local head coordinates so the gaze can lead the turn."""
    away=scene=='pout'
    alpha=ease(x/.063)*ease((1-x)/.10)
    if not alpha:return
    if away:
        yaw=turn(scene,x)/.47
        glance=ease((x-.043)/.087)*(1-ease((x-.825)/.095))
        # Look away, sneak one quick glance back, look away again.
        look=-glance+1.83*ease((x-.555)/.043)*(1-ease((x-.662)/.037))
        up=.23*glance
        caught=bump(x,.54,.73)
        smirk=.37*caught
        squeeze=bump(x,.14,.206)+bump(x,.746,.806)
    else:
        yaw=turn(scene,x)/.47
        roll=ease((x-.27)/.14)*(1-ease((x-.50)/.15))
        look=roll*cos(pi*ease((x-.29)/.34))
        up=roll
        smirk=ease((x-.022)/.074)*(1-ease((x-.178)/.10))
        caught=0.
        squeeze=bump(x,.216,.291)+bump(x,.68,.78)
    p.save()
    p.setOpacity(p.opacity()*alpha)
    # Keep all expression ink inside the original cheek and fringe contours.
    mask=path((419,567),(458,550,477,548,505,529),(574,532,603,462,637,465),
              (692,448,749,468,813,531),(824,546,848,555,872,566),
              (867,645,798,658,808,733),(734,786,551,789,469,736),
              (488,688,423,673,419,567))
    mask.closeSubpath()
    p.setClipPath(mask)
    skin=QLinearGradient(0,469,0,774)
    for t,c in ((0,'#ffb88e'),(.34,'#ffb48a'),(.68,'#ffbf98'),(.96,'#ffc19e'),(1,'#ea9874')):
        skin.setColorAt(t,QColor(c))
    p.fillPath(mask,skin)
    # Soft temple shadow under the hair and small freckles.
    shade=QLinearGradient(414,620,863,620)
    for t,a in ((0,150),(.17,16),(.42,0),(.63,0),(.92,37),(1,156)):
        shade.setColorAt(t,QColor(115,32,11,a))
    p.fillPath(mask,shade)
    p.setPen(NO)
    p.setBrush(QColor(192,88,30,102))
    for j in range(5):
        for i in range(12):
            px=455+(i*34+(j%2)*12)+3*sin(i+j)
            py=(470+21*j if j<3 else 649+17*(j-3))+4*sin(11*i+3*j)
            p.drawEllipse(QPointF(px,py),3.5 if (i+j)%3==0 else 2.7,3.)
    # The curved surface takes care of foreshortening. Add just a little squint.
    shut=max(squeeze, float(blink and (not away or .28<x<.54)))
    for side in (-1,1):
        p.save()
        far=side==-1
        cx=645+side*102-8*yaw
        cy=610+4*yaw*side
        p.translate(cx,cy)
        p.scale(side*(1-(.075 if far else .03)*yaw),1)
        eye=path((-52,4),(-43,-30,10,-21,90,-28),(84,29,20,35,-21,19),(-33,15,-47,13,-52,4))
        p.setPen(NO)
        blush=QRadialGradient(34,56,65)
        blush.setColorAt(0,QColor(247,71,66,132 if away else int(32+58*smirk)))
        blush.setColorAt(1,QColor(247,71,66,0))
        p.setBrush(blush)
        p.drawEllipse(QPointF(36,56),69,41)
        if away:
            p.setPen(pen('#d47459',6))
            for dx in (-15,0,15):p.drawLine(30+dx,57,36+dx,46)
            p.setPen(pen('#b25c41',6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path((87,77),(96,94,69,108)))
        p.save()
        p.scale(1, max(.04,1-shut)*(1+.32*up))
        p.setPen(pen('#813527',6))
        p.setBrush(QColor('#fff1e4'))
        p.drawPath(eye)
        p.setClipPath(eye,Qt.ClipOperation.IntersectClip)
        centre=QPointF(5+side*(34*look-5*yaw),-10-20*up)
        brush=QLinearGradient(0,-29,0,30)
        brush.setColorAt(0,QColor('#20131a'))
        brush.setColorAt(.51,ink.darker(137))
        brush.setColorAt(.94,ink.lighter(146))
        p.setPen(pen('#30141a',5))
        p.setBrush(brush)
        p.drawEllipse(centre,36,37)
        p.setPen(NO)
        p.setBrush(QColor('#200f18'))
        p.drawEllipse(centre,15,17)
        p.setBrush(QColor('#fff7e7'))
        p.drawEllipse(centre+QPointF(-side*9,-2),6.5,6.)
        p.drawEllipse(centre+QPointF(side*13,15),3,3)
        p.restore()
        p.setPen(NO)
        p.setBrush(QColor('#240e18'))
        y=-25+28*shut-5*up
        p.drawPath(path((-54,6),(-40,y,42,y-9,87,y-8),(100,y-7,112,y-15,121,y-19),
                        (108,y+7,95,y+8,81,y+8),(33,y+9,-30,y+7,-54,6)))
        p.drawPath(path((68,y-2),(93,y-18),(86,y+1)))
        p.setBrush(QColor('#55211d'))
        lift=18*(1 if away else .35)-22*caught-19*up
        p.drawPath(path((-65,-39+lift),(-44,-26+lift,37,-67,91,-92),
                        (40,-81,-20,-59,-58,-55+lift),(-64,-57+lift,-65,-65+lift),(-69,-46+lift,-65,-39+lift)))
        p.restore()
    mx=653-12*yaw
    p.setBrush(QColor('#fff0dd'))
    p.setPen(NO)
    p.drawEllipse(QPointF(mx-13*yaw,659),7,5)
    p.setPen(pen('#532029',10))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if not speaking:
        p.translate(mx,714)
        if away:
            p.drawPath(path((-40,6),(-28,-9,-10,-11,0,-1),(9,-12,25,-6,38,5-33*smirk)))
            p.setPen(pen('#cd735f',6))
            p.drawLine(-10,16,7,16)
        else:
            p.drawPath(path((-30,4),(-6,-5+18*smirk,15,-4+16*smirk,31,3-15*smirk)))
    p.restore()


def face(p, expression, weight, blink):
    if not (weight or blink):
        return
    p.save()
    p.setOpacity(p.opacity()*(1. if blink else weight))
    smile = expression in ('wink','happy','smile')
    eyes = expression in ('happy','sleep','sip')
    for right in (False,True):
        p.save()
        # Mirror around the bridge of the nose, not the centre of the hair.
        if right:
            p.translate(1293,0)
            p.scale(-1.,1.)
        closed = blink or eyes or (not right and expression=='wink')
        if closed or expression in ('startled','concern','curious') or smile:
            # Lift the inner brow independently of the lashes.
            skin=QLinearGradient(445,550,630,550)
            skin.setColorAt(0,QColor('#ac5942'))
            skin.setColorAt(.4,QColor('#fca571'))
            skin.setColorAt(1,QColor('#ffbe96'))
            p.setPen(NO)
            p.setBrush(skin)
            p.drawPath(path((449,524),(503,524,553,557,627,549),(647,572,642,593,615,589),
                            (535,564,502,576,449,524)))
            p.setPen(pen('#633325',14))
            p.setBrush(Qt.BrushStyle.NoBrush)
            lift= -25 if expression in ('concern','startled') else -20 if expression=='curious' and right else 0
            p.drawPath(path((476,545),(537,528+lift,573,546+lift,608,557+lift)))
        if closed:
            p.setBrush(skin)
            p.setPen(NO)
            p.drawPath(path((416,564),(467,575,530,561,608,581),(634,598,652,641,604,650),
                            (497,661,437,644,416,564)))
            p.setPen(pen(LIDS,18))
            p.setBrush(Qt.BrushStyle.NoBrush)
            peak=665 if expression in ('sleep','sip') or blink else 545
            p.drawPath(path((451,600),(472,614),(533,peak,592,616)))
        if smile or expression=='sip':
            p.setBrush(QColor(241,105,95,142))
            p.setPen(NO)
            p.drawEllipse(QPointF(512,672),53,18)
        p.restore()
    if expression:
        p.setPen(NO)
        p.setBrush(QColor('#ffbf9b'))
        p.drawEllipse(QPointF(655,718),54,21)
        p.setPen(pen(LIDS,10))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if smile:
            p.drawPath(path((602,702),(651,754 if expression=='happy' else 741,705,697)))
        elif expression in ('startled','sip'):
            p.setBrush(QColor('#9b3d3f'))
            p.drawEllipse(QPointF(654,719),24 if expression=='startled' else 13,
                          30 if expression=='startled' else 15)
        elif expression=='concern':
            p.drawPath(path((602,721),(622,696,645,715),(665,726,681,696,705,720)))
        else:
            p.drawPath(path((622,715),(657,715,681,711)))
    p.restore()


def spark(p,x,y,r,color):
    p.save()
    p.translate(x,y)
    p.scale(r,r)
    p.setPen(NO)
    p.setBrush(QColor(color))
    p.drawPath(path((0,-1),(.1,-.15,.84,0),(.1,.14,0,1),(-.12,.14,-.84,0),(-.12,-.15,0,-1)))
    p.restore()


def drone(p,x,color):
    # A tiny maintenance drone arcs up to inspect Lyra's hair, notices her
    # looking back, and fires its thrusters to leave.
    t=ease(x/.53)
    run=ease((x-.59)/.32)
    p.translate(1170-264*t+430*run,780-572*t+35*sin(x*pi*8)-142*run)
    p.rotate(16*cos(x*5)-18*run)
    p.setPen(pen(INK,14))
    for side in (-1,1):
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(90*side-27,-19,54,94),22,22)
        p.setPen(NO)
        flame=30+20*sin(x*87)+64*run
        p.setBrush(QColor('#affeef'))
        p.drawPath(path((90*side-16,81),(90*side,81+flame),(90*side+16,81)))
        p.setPen(pen(INK,14))
    p.setBrush(QColor(CREAM))
    p.drawRoundedRect(QRectF(-91,-82,182,154),65,65)
    p.setBrush(QColor('#162d45'))
    p.drawRoundedRect(QRectF(-66,-46,132,88),42,42)
    p.setPen(NO)
    p.setBrush(QColor(color))
    p.drawEllipse(QPointF(-20+42*run,0),26,28)
    p.setBrush(QColor('white'))
    p.drawEllipse(QPointF(-28+42*run,-11),10,10)
    if .45<x<.73:
        p.setPen(pen(GOLD,19))
        p.drawLine(99,-79,137,-130)
        p.drawLine(132,-41,190,-61)


def bump(x, start, end):
    t = (x-start)/(end-start)
    return 4*t*(1.-t) if 0 < t < 1 else 0.


def effects(p,scene,x,color):
    """Foreground details, in body space. No new textures, widgets or audio."""
    if scene=='pout':
        # A single, restrained comic stress mark as she turns away.
        k=ease((x-.09)/.12)*(1-ease((x-.44)/.18))
        if k<.01:return
        p.save()
        p.translate(1035,251+9*sin(22*x))
        p.scale(.78*k,.78*k)
        p.rotate(20)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for line,width in (('#461728',45),('#ff5743',26),('#ffb77d',7)):
            p.setPen(pen(line,width))
            for _ in range(4):
                p.drawPath(path((18,-90),(19,-38,39,-20,89,-18)))
                p.rotate(90)
        p.restore()
        return
    if scene not in ('drone','snooze','coffee','music','star','alert','tips','update','backup'):
        return
    p.save()
    weight=1. if scene=='alert' else ease(x*7)*ease((1-x)*7)
    p.setOpacity(p.opacity()*weight)
    if scene=='drone':
        drone(p,x,color)
    elif scene=='snooze':
        if x<.7:
            for i in range(3):
                t=(x*2.7+i/3)%1
                p.save()
                p.translate(1000+t*150,450-349*t)
                p.rotate(10-25*t)
                p.setOpacity(p.opacity()*sin(t*pi))
                p.setPen(pen(color,14+10*t))
                p.drawPath(path((-47,-37),(42,-37),(-42,37),(51,37)))
                p.restore()
        else:
            for i in range(3):
                p.setPen(pen(GOLD,22))
                p.drawLine(902+71*i,227-17*i,930+104*i,125-12*i)
    elif scene=='coffee':
        sip = ease((x-.25)/.17)*ease((.84-x)/.18)
        p.translate(407+203*sip,975+200*(1-weight)-149*sip)
        p.rotate(-10*sip)
        for i in range(2):
            wave=30*sin(x*32+pi*i)
            sx=-55+95*i
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(pen(QColor(255,244,227,150),14))
            p.drawPath(path((sx,-83),(sx+wave,-143,sx-wave,-174,sx,-221)))
        p.setPen(pen(INK,17))
        p.setBrush(QColor(CREAM))
        p.drawEllipse(QPointF(109,7),70,57)
        p.drawRoundedRect(QRectF(-112,-90,224,190),44,44)
        p.setBrush(QColor('#582e25'))
        p.drawEllipse(QPointF(0,-75),103,24)
        p.setBrush(QColor(color))
        p.setPen(pen(INK,10))
        p.drawEllipse(QPointF(0,22),35,35)
        p.drawLine(-58,45,58,-1)
    elif scene=='music':
        for i in range(3):
            t=(2*x+i/3)%1
            p.save()
            p.translate(990+148*t if i!=1 else 185-80*t,575-445*t)
            p.rotate(17*sin(7*t))
            p.setOpacity(p.opacity()*sin(pi*t))
            p.setPen(pen(color,22))
            p.drawLine(0,0,0,-113)
            p.drawLine(0,-109,63,-74)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(-28,0),31,24)
            p.restore()
    elif scene in ('update','backup'):
        p.translate(637,961)
        p.setPen(pen(color,11))
        p.setBrush(QColor(9,25,48,230))
        p.drawRoundedRect(QRectF(-194,-88,388,176),18,18)
        p.drawLine(-140,-28,92,-28)
        p.drawLine(-140,25,-30,25)
        p.drawLine(round(-165+330*x),-68,round(-165+330*x),65)
    elif scene=='alert':
        p.setBrush(QColor('#fca58a'))
        p.setPen(pen(INK,13))
        p.drawEllipse(QPointF(1047,208),100,100)
        p.setPen(pen(INK,24))
        p.drawLine(1047,156,1047,213)
        p.drawPoint(1047,259)
    else:
        for i,(px,py) in enumerate(((1010,262),(1155,390),(247,306))):
            spark(p,px,py,42+66*sin(pi*(2*x+i/3))**2,color if i!=1 else CREAM)
    p.restore()
