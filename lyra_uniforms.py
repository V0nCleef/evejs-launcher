"""Chibi Lyra's live costume layers. The original sprite owns the pose and facial animation."""
from functools import lru_cache
from math import sin
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QImage, QLinearGradient, QPainter, QPainterPath,
                         QPen, QPixmap, QRadialGradient)

# Luminance ramps for the hair shader. Keep the ink outline, reflected light
# and bright streaks separate. Amarr inherits the original warm gold.
BLANK = 'Opal'
HAIR = {
    'Pearl': ('111325','35354a','8389a1','bdc7da','ebf1fa','fbfdff','ffffff'),
    'Ink': ('04050c','0a0c17','100f1d','1a1b29','2e3145','596078','b6c8dd'),
    'Caldari': ('080f21','102340','1b437a','3267a6','568eca','98c5ed','e8f5ff'),
    'Gallente': ('08171a','123032','244749','326869','4b918d','93c6bf','daf3ee'),
    'Minmatar': ('230e19','4c1313','9f2d10','ec5419','ff9143','ffca75','fff9e8'),
}
# Iris ramps leave the pupils and catchlights intact.
EYES = {
    'Amarr': ('100910','211311','62320e','b7660b','ffb725','ffe985','fffffc'),
    'Caldari': ('09101d','0b1427','102d6b','1a79d6','49c5ff','a3edff','ffffff'),
    'Gallente': ('081316','102126','163f42','24736f','54b3a9','a8ded6','ffffff'),
    'Minmatar': ('160c10','27121b','731914','bd3713','ff7329','ffc268','ffffff'),
    'Silver': ('090918','111124','34405b','66758c','adbcd3','e2f4ff','ffffff'),
}
# Coat, metal edge, luminous highlight, inset, cloak
KITS = {
    'Amarr': ('#fff1c8','#fcb332','#fffbe1','#811c2d','#ba2928'),
    'Caldari': ('#13335e','#6babe4','#d8f6ff','#102449','#2573bf'),
    'Gallente': ('#1e494b','#68afa9','#d1ece8','#102e36','#356b68'),
    'Minmatar': ('#77312b','#dc7a43','#ffe59c','#3d2930','#bd3020'),
}
DURATION = 1.16
LINE = '#241928'


def path(first,*segments):
    result=QPainterPath(QPointF(*first))
    for segment in segments:
        if len(segment)==2:result.lineTo(*segment)
        elif len(segment)==4:result.quadTo(*segment)
        else:result.cubicTo(*segment)
    return result


@lru_cache(maxsize=1)
def iris_zone():
    left=path((501,595),(542,594,572,600),(569,645,502,643,501,595))
    right=path((738,599),(771,593,809,594),(808,642,742,645,738,599))
    return left.united(right)


@lru_cache(maxsize=1)
def hair_zone():
    # Boundaries in the same 1254-unit rig as _Doll. A cutout follows the
    # inside of the bangs so eyes, skin and freckles keep their original ink.
    zone=path((0,0),(1254,0),(1254,867),(801,867),(782,819),(710,790),
              (695,777),(623,782),(571,777),(548,797),(492,819),(459,872),(0,872))
    face=path((685,376),(723,358,770,376,773,416),
              (772,467,780,512,823,540),(834,550,851,556,865,565),
              (864,609,857,632,836,654),(816,675,796,699,806,734),
              (734,791,550,790,471,739),(491,692,464,668,441,644),
              (425,625,420,593,422,567),(442,555,463,551,490,534),
              (543,545,603,508,605,422),(605,382,637,352,685,376))
    return zone.subtracted(face)


@lru_cache(maxsize=1)
def streaks():
    # Taper the locks along the existing centre part and the two outward
    # curls. Each palette still follows the underlying strand highlights.
    locks=QPainterPath()
    for strand in (
        path((647,132),(615,57,478,54,490,138),(481,50,568,-22,637,74),
             (648,86,653,110,647,132)),
        path((655,125),(607,80,503,103,418,171),(330,242,331,357,182,308),
             (319,423,370,269,448,214),(515,165,560,101,655,125)),
        path((668,215),(631,139,560,158,483,224),(414,283,408,357,323,377),
             (436,372,458,284,509,245),(578,186,617,174,668,215)),
        path((682,341),(667,228,537,272,507,366),(456,509,353,463,256,518),
             (219,539,199,588,172,598),(247,580,256,533,350,525),
             (481,515,507,480,547,385),(568,335,618,249,682,341)),
        path((465,550),(362,589,381,670,300,709),(273,725,307,789,258,817),
             (318,802,316,749,353,711),(395,672,396,578,465,550)),
        path((409,654),(391,736,494,771,371,842),(463,825,481,748,440,704),
             (424,687,414,675,409,654)),
        path((665,151),(735,48,872,159,944,345),(856,299,860,174,733,144),
             (712,135,692,139,665,151)),
        path((687,291),(703,200,817,241,859,309),(912,397,1061,486,1094,402),
             (1107,471,1069,517,966,476),(855,432,853,313,767,279),
             (735,265,703,270,687,291)),
        path((685,366),(698,302,771,298,782,396),(796,567,928,522,1012,609),
             (985,529,852,520,833,419),(811,281,694,237,685,366)),
        path((931,571),(965,611,1034,666,948,766),(1024,728,1018,635,989,602),
             (974,587,951,575,931,571)),
        path((872,572),(890,666,748,678,861,785),(813,712,871,683,895,648),
             (914,618,883,591,872,572)),
    ):
        strand.closeSubpath()
        locks=locks.united(strand)
    return locks.intersected(hair_zone())


@lru_cache(maxsize=24)
def ramp(colors):
    keys=(0,43,78,129,183,227,255)
    rgb=[QColor('#'+c).getRgb()[:3] for c in colors]
    table=[]
    for i,(a,b) in enumerate(zip(keys,keys[1:])):
        for y in range(a,b):
            table.append(QColor(*(round(x+(z-x)*(y-a)/(b-a))
                                   for x,z in zip(rgb[i],rgb[i+1]))).rgb())
    return table+[QColor(*rgb[-1]).rgb()]


def palette(p,values,region,colors):
    indexed=values.copy()
    if not indexed.reinterpretAsFormat(QImage.Format.Format_Indexed8):
        raise RuntimeError('Unsupported Lyra palette format')
    indexed.setColorTable(ramp(colors))
    p.save()
    p.setClipPath(region)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    p.drawImage(QRectF(0,0,1254,1254),indexed)
    p.restore()


def gradient(x1,y1,x2,y2,*colors):
    paint=QLinearGradient(x1,y1,x2,y2)
    for i,c in enumerate(colors):paint.setColorAt(i/(len(colors)-1),QColor(c))
    return paint


def pen(color,width):
    return QPen(QColor(color),width,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin)


def gem(p,x,y,r,metal,glint):
    shine=QRadialGradient(QPointF(x-r*.28,y-r*.38),r*1.35)
    for k,c in ((0,'#ffffff'),(.17,glint),(.52,metal),(1,QColor(metal).darker(220))):
        shine.setColorAt(k,QColor(c))
    p.setPen(pen(LINE,7))
    p.setBrush(shine)
    p.drawEllipse(QPointF(x,y),r,r)


@lru_cache(maxsize=1)
def uniform_zone():
    coat=path((568,776),(637,786,695,776),(697,795),(768,798,794,856),
              (814,886),(740,932),(837,1127),(693,1155),(593,1156),
              (559,1151),(490,1143),(480,1190),(256,1190),(256,939),(530,944),(435,887),(492,812),
              (540,792),(564,795))
    gloves=path((561,890),(571,862,602,855,636,879),(708,848,733,914,700,942),
                (679,938,660,934,639,927),(587,953,565,936,561,890))
    return coat.subtracted(gloves)


def shoulder(p,style,metal,glint,dark):
    # Local origin at the outer edge of the left epaulette. Mirror at the
    # centreline to keep both badges attached when the head turns.
    if style=='Amarr':
        shape=path((471,872),(474,811,544,795,587,803),(617,839),(527,919,471,885,471,872))
    elif style=='Caldari':
        shape=path((454,868),(482,809),(569,794),(605,842),(558,882),(471,897),(454,868))
    elif style=='Gallente':
        shape=path((458,828),(519,844,522,767,590,810),(616,845),
                   (583,886,513,923,476,881),(494,882,508,871),(457,861,458,828))
    else:
        shape=path((453,868),(477,812),(557,792),(601,830),(579,871),
                   (540,873),(530,894),(472,895),(453,868))
    p.setBrush(gradient(494,810,533,898,glint,metal,dark))
    p.setPen(pen(LINE,10))
    p.drawPath(shape)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if style=='Amarr':
        p.setPen(pen(dark,12))
        p.drawArc(QRectF(507,820,60,46),0,180*16)
        p.drawLine(500,853,566,837)
        p.setPen(pen(metal,11))
        for x in range(489,564,17):
            y=886-(x-489)*.3
            p.drawLine(QPointF(x,y),QPointF(x-5,y+22))
    elif style=='Caldari':
        p.setPen(pen(dark,13))
        p.drawPath(path((483,850),(542,839),(558,815)))
        p.setPen(pen(glint,8))
        p.drawLine(490,873,546,862)
    elif style=='Gallente':
        p.setPen(pen(glint,9))
        p.drawPath(path((488,849),(535,854,548,810)))
        gem(p,550,844,22,metal,glint)
    else:
        p.setPen(pen(dark,15))
        for x in (486,514,542):p.drawLine(x,864,x+19,827)
        gem(p,486,828,13,metal,glint)


def regalia(p,style):
    cloth,metal,glint,dark,cape=KITS[style]
    for side in (-1,1):
        p.save()
        if side==1:
            p.translate(1277,0)
            p.scale(-1,1)
        shoulder(p,style,metal,glint,dark)
        p.restore()
    # Different silhouettes and construction at the same fixed waist.
    if style=='Amarr':
        p.setBrush(gradient(534,1014,722,1014,'#a56b36','#fff6da','#fffdee','#e8c980'))
        p.setPen(pen(LINE,10))
        panel=path((584,938),(692,938),(747,1145),(656,1208),(514,1144),(584,938))
        p.drawPath(panel)
        p.setPen(pen(metal,15))
        p.drawPath(path((596,948),(542,1132),(654,1188),(725,1134),(684,946)))
        p.setBrush(QColor(dark))
        p.setPen(pen(metal,7))
        p.drawPath(path((640,992),(681,1079),(649,1148),(607,1079),(640,992)))
        gem(p,645,1070,19,metal,glint)
        p.setBrush(QColor(dark))
        p.setPen(pen(LINE,7))
        p.drawRoundedRect(QRectF(548,945,181,42),15,15)
        gem(p,641,965,32,metal,glint)
    elif style=='Caldari':
        p.setBrush(gradient(587,950,673,1130,'#648abc',cloth,dark))
        p.setPen(pen(LINE,10))
        p.drawPath(path((558,944),(708,938),(778,1103),(703,1156),(541,1114),(558,944)))
        p.setPen(pen(glint,15))
        p.drawPath(path((568,970),(692,994),(742,1100)))
        p.setPen(pen('#41ccff',13))
        p.drawPath(path((612,1083),(691,1103),(714,1083)))
        p.setPen(pen(metal,9))
        p.drawLine(616,1055,683,1072)
        p.fillRect(QRectF(547,940,180,31),QColor('#0d1b32'))
        p.fillRect(QRectF(596,939,82,32),QColor(glint))
    elif style=='Gallente':
        p.setPen(pen(LINE,10))
        p.setBrush(gradient(567,937,734,1152,'#87bcb6',cloth,'#102941'))
        p.drawPath(path((570,933),(721,944),(731,1029,812,1110),
                        (660,1134,616,1192),(541,1109,540,999,570,933)))
        p.setPen(pen(glint,15))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path((557,966),(714,1021,696,1061,602,1158)))
        p.setPen(pen(metal,11))
        p.drawPath(path((493,1086),(639,1089,675,966)))
        gem(p,648,987,33,metal,glint)
    else:
        p.setPen(pen(LINE,9))
        p.setBrush(gradient(558,954,707,1136,'#a84b31','#512c2c','#211822'))
        p.drawPath(path((558,941),(723,946),(774,1119),(661,1172),(530,1104),(558,941)))
        p.setPen(pen(metal,18))
        p.drawPath(path((540,1091),(657,1144),(752,1104)))
        p.setPen(pen(dark,36))
        p.drawLine(541,1056,730,963)
        p.setPen(pen(glint,10))
        p.drawLine(544,1041,725,951)
        gem(p,652,1001,29,metal,glint)
        p.setBrush(gradient(574,779,635,853,'#ffb05a','#e44925','#7e1420'))
        p.setPen(pen(LINE,8))
        p.drawPath(path((555,794),(699,812,717,784),(713,827),(620,868),(555,821),(555,794)))
        p.drawPath(path((564,821),(502,888,425,961,297,899),(352,894),(308,854),
                        (425,901,471,806,564,803),(564,821)))

@lru_cache(maxsize=6)
def dressed(base,style):
    """Render a costume once in local rig space, with the original pose and face."""
    if base.isNull():return base
    tone=base.toImage().convertToFormat(QImage.Format.Format_Grayscale8)
    figure=base.copy()
    p=QPainter(figure)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(base.width()/1254,base.height()/1254)
        if style in ('Onyx','Opal'):
            base_tone,streak=('Ink','Pearl') if style=='Onyx' else ('Pearl','Ink')
            palette(p,tone,hair_zone(),HAIR[base_tone])
            palette(p,tone,streaks(),HAIR[streak])
        elif style in HAIR:
            palette(p,tone,hair_zone(),HAIR[style])
        palette(p,tone,iris_zone(),EYES.get(style,EYES['Silver']))
        if style in KITS:
            cloth,metal,glint,dark,cape=KITS[style]
            colors=(LINE,dark,cloth,cloth,metal,glint,'#ffffff')
            palette(p,tone,uniform_zone(),tuple(c[1:] for c in colors))
            regalia(p,style)
    finally:p.end()
    return figure


@lru_cache(maxsize=30)
def actor(base, style, pixels):
    art=dressed(base,style)
    return art.scaledToWidth(min(art.width(),pixels),Qt.TransformationMode.SmoothTransformation)


def costume(base,style,width,ratio):
    # A small set of display levels avoids rebuilding the rig during resizes.
    return actor(base,style,min(base.width(),max(48,round(width*ratio/8)*8)))


def reveal(old,new,progress):
    """Burn the old paint off, keeping the replacement just underneath."""
    from src.ui.mod_feedback import _MaskJob
    burn=max(0.,min(1.,(progress-.055)/.88))
    if not burn:return old
    if burn>=1:return new
    mask=_MaskJob.cached
    if mask is None:
        # Match the row animation's fallback while its background job is running.
        target=old.copy()
        p=QPainter(target)
        try:
            p.setOpacity(burn)
            p.drawPixmap(0,0,new)
        finally:p.end()
        return target
    return _burn_frame(old,new,mask,round(burn*36))


@lru_cache(maxsize=3)
def _burn_frame(old,new,mask,step):
    burn=step/36
    alpha,heat=mask.frame(burn)
    # The mod row is very wide. A central swatch keeps the hot contours
    # substantial on the small companion, without a rectangular fire halo.
    swatch=QRectF((alpha.width()-78)/2,0,78,alpha.height())
    rect=QRectF(new.rect())
    mode=QPainter.CompositionMode
    top=old.copy()
    p=QPainter(top)
    try:
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setCompositionMode(mode.CompositionMode_DestinationIn)
        p.drawImage(rect,alpha,swatch)
    finally:p.end()
    target=new.copy()
    p=QPainter(target)
    try:
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setCompositionMode(mode.CompositionMode_DestinationOut)
        p.drawImage(rect,alpha,swatch)
        p.setCompositionMode(mode.CompositionMode_Plus)
        p.drawPixmap(0,0,top)
        p.setCompositionMode(mode.CompositionMode_SourceAtop)
        p.setOpacity(min(1.,(1-burn)*4))
        # A narrow charred edge on the last bit of the outgoing layer gives
        # the stock heat map readable contrast on pale hair and bright coats.
        edge=QImage(alpha.size(),QImage.Format.Format_ARGB32_Premultiplied)
        edge.fill(QColor(48,12,4,232))
        q=QPainter(edge)
        try:
            q.setCompositionMode(mode.CompositionMode_DestinationIn)
            q.drawImage(0,0,alpha)
            q.setCompositionMode(mode.CompositionMode_DestinationOut)
            q.drawImage(0,0,mask.frame(min(1.,burn+2/36))[0])
        finally:q.end()
        p.drawImage(rect,edge,swatch)
        p.drawImage(rect,heat,swatch)
        p.drawImage(rect,heat,swatch)
        p.drawImage(rect,heat,swatch)
    finally:p.end()
    return target


@lru_cache(maxsize=40)
def fragments(art,mask,step):
    """Emit a few flecks from real pixels that just eroded, never from empty space."""
    if step<=0 or step>36:return ()
    before=mask.frame((step-1)/36)[0]
    now=mask.frame(step/36)[0]
    sprite=art.toImage()
    result=[]
    left=(before.width()-78)//2
    for y in range(1,37):
        for x in range((y*7+step*3)%13,78,13):
            if (before.pixelColor(x+left,y).alpha()<140 or
                    now.pixelColor(x+left,y).alpha()>100):continue
            u,v=(x+.5)/78,(y+.5)/38
            if sprite.pixelColor(int(u*art.width()),int(v*art.height())).alpha()<186:continue
            seed=((x*43+y*241+step*337)%233)/233
            result.append((u,v,seed))
    return tuple(result)


def ash(p,box,art,progress):
    from src.ui.mod_feedback import _MaskJob
    mask=_MaskJob.cached
    if mask is None or progress<=.055 or progress>=1:return
    t=36*(progress-.055)/.88
    opacity=p.opacity()
    p.save()
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(box.topLeft())
        p.scale(box.width()/400,box.height()/400)
        for step in range(max(1,int(t)-8),int(t)+1):
            for x,y,seed in fragments(art,mask,step):
                age=(t-step)/(5+seed*3)
                if age>=1:continue
                drift=age*(x-.5)*(90+104*seed)+sin(6*age+seed*31)*9*age
                px=x*400+drift
                py=y*400-(35+seed*64)*age**1.25
                p.setOpacity(opacity*(1-age)**.65*min(1.,(1-progress)*8))
                tone='#fff8bb' if age<.19 else ('#ffab28' if age<.48 else '#fd5319')
                p.setPen(pen(tone,1.65+seed*2.35))
                p.drawLine(QPointF(px,py),QPointF(px+drift*.07,py-2-seed*3.1))
    finally:p.restore()
