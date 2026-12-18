"""Launcher-wide choice, before selecting a world. No installation or runtime actions."""
from time import monotonic
from functools import lru_cache
from pathlib import Path
from math import sin, exp
import sys
from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import (QColor, QFont, QLinearGradient, QPainter, QPen, QRegion,
                          QPixmap, QPainterPath, QPolygonF, QBitmap, QRadialGradient)
from PyQt6.QtWidgets import QApplication, QWidget, QAbstractButton, QButtonGroup
from PyQt6 import sip
from orbit_i18n import language, tr
import empires
import lyra_uniforms as uniforms

REVISION = 'orbit-1'
from faction_hold import HoldChoice, HINT
COPY = {
    'en': ('Choose your style', 'Your faction sets the colors and backgrounds.', 'Use {race}'),
    'de': ('Wähle deinen Stil', 'Deine Fraktion bestimmt Farben und Hintergründe.', '{race} wählen'),
    'nl': ('Kies je stijl', 'Je factie bepaalt de kleuren en achtergronden.', 'Kies {race}'),
    'fr': ('Choisissez votre style', 'Votre faction définit les couleurs et les arrière-plans.', 'Choisir {race}'),
    'ru': ('Выберите стиль', 'От фракции зависят цвета и фон.', 'Выбрать {race}'),
    'zh_CN': ('选择界面风格', '阵营决定配色和背景。', '使用 {race}'),
    'ja': ('スタイルを選択', '勢力によって配色と背景が変わります。', '{race} を選択'),
    'ko': ('스타일 선택', '진영에 따라 색상과 배경이 바뀝니다.', '{race} 선택'),
}
LYRA_TIP = {
    'en': 'You can change your faction later in Settings.',
    'de': 'Du kannst deine Fraktion später in den Einstellungen ändern.',
    'nl': 'Je kunt je factie later wijzigen in Instellingen.',
    'fr': 'Vous pourrez changer de faction dans les paramètres.',
    'ru': 'Фракцию можно сменить позже в настройках.',
    'zh_CN': '以后可以在设置中更改阵营。',
    'ja': '勢力はあとから設定で変更できます。',
    'ko': '나중에 설정에서 진영을 변경할 수 있어요.',
}

# Lyra's own one-liners in picker order. These captions never enter the voice queue.
QUIPS = {
    'en': ('Glory to Amarr!', 'For the State. In triplicate.', 'Liberty looks good on us.', 'The duct tape is structural.'),
    'de': ('Ruhm für Amarr!', 'Für den Staat. In dreifacher Ausführung.', 'Freiheit steht uns gut.', 'Das Klebeband ist tragend.'),
    'nl': ('Glorie aan Amarr!', 'Voor de Staat. In drievoud.', 'Vrijheid staat ons goed.', 'De ducttape is dragend.'),
    'fr': ('Gloire à Amarr !', 'Pour l’État. En trois exemplaires.', 'La liberté nous va si bien.', 'Le ruban adhésif est porteur.'),
    'ru': ('Слава Амарру!', 'За Государство. В трёх экземплярах.', 'Свобода нам к лицу.', 'Скотч тут несущий.'),
    'zh_CN': ('荣耀归于艾玛！', '为了合众国。一式三份。', '自由很适合我们。', '这胶带是承重的。'),
    'ja': ('アマーに栄光あれ！', '連合のために。書類は三部。', '自由が似合うでしょ。', 'そのテープ、船体を支えてるの。'),
    'ko': ('아마르에 영광을!', '칼다리를 위해. 서류는 세 부씩.', '자유는 우리한테 잘 어울려.', '이 테이프가 하중을 버텨 줘.'),
}

def before_entrance(window, proceed):
    prefs=window.intro_prefs
    if prefs.value('themeChoiceRevision','')==REVISION and prefs.value('empire','') in empires.RACES:
        return proceed()
    if getattr(window,'theme_intro',None) is not None:
        return window.theme_intro
    window.theme_intro=ThemeIntro(window,proceed)
    window.theme_intro.present()
    return window.theme_intro

def font(size, weight=500, spacing=0):
    f=QFont('Segoe UI')
    f.setPixelSize(round(size))
    f.setWeight(QFont.Weight(weight))
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,spacing)
    return f

_HERE=Path(__file__).resolve().parent
STILLS=Path(getattr(sys,'_MEIPASS',_HERE if (_HERE/'Stills').is_dir() else _HERE.parent))/'Stills'
HULLS=('at1_t1','cb3_t1','gb3_t1','mb2_t1')
RACES=empires.RACES
ACCENTS=tuple(empires.PALETTES[r][0] for r in RACES)

class Sector(QAbstractButton):
    """Provide real accessibility and keyboard targets over the animated polygons."""
    def __init__(self,parent,i):
        super().__init__(parent)
        self.index=i
        self.setText(RACES[i])
        self.setAccessibleName(tr('{faction} interface and backgrounds',faction=RACES[i]))
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.clicked.connect(lambda:parent.preview(RACES[i]))
    def nextCheckState(self):
        # Qt normally toggles *before* clicked(), including accessibility actions.
        if not self.isChecked() and self.parentWidget().locked():return
        super().nextCheckState()
    def keyPressEvent(self,e):
        K=Qt.Key
        if e.key() in (K.Key_Left,K.Key_Up,K.Key_Right,K.Key_Down,K.Key_Return,K.Key_Enter,K.Key_Space):
            self.parentWidget().keyPressEvent(e)
        else:super().keyPressEvent(e)
    def focusInEvent(self,e):
        super().focusInEvent(e)
        if e.reason() in (Qt.FocusReason.TabFocusReason,Qt.FocusReason.BacktabFocusReason):
            self.parentWidget().hover(self.index)
    def paintEvent(self,e):pass

def images(i):
    # Finished hero renders only. Load once while the application opens.
    sky=QPixmap(str(STILLS/'sky'/(RACES[i]+'.png')))
    src=QPixmap(str(STILLS/'frames'/(HULLS[i]+'.png')))
    if sky.isNull() or src.isNull() or not src.hasAlphaChannel():return None
    box=QRegion(QBitmap.fromImage(src.toImage().createAlphaMask())).boundingRect()
    if box.isEmpty():return None
    ship=src.copy(box.adjusted(-3,-3,3,3))
    rim=ship.copy()
    p=QPainter(rim)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(rim.rect(),QColor(ACCENTS[i]))
    p.end()
    return sky,ship,rim

@lru_cache(maxsize=24)
def sampled(image,width):
    if image.width()<=width:return image
    return image.scaledToWidth(width,Qt.TransformationMode.SmoothTransformation)

def text_at(p,x,y,value,size,color,weight=500,tracking=0,limit=900,center=False):
    while True:
        p.setFont(font(size,weight,tracking))
        span=p.fontMetrics().horizontalAdvance(value)
        if span<=limit or size<=10:break
        size-=1
    p.setPen(QColor(color))
    p.drawText(QPointF(x-span*.5 if center else x,y),value)

class UseButton(QAbstractButton):
    """Keep the hit area fixed while the colored face rises into view."""
    def __init__(self,parent):
        super().__init__(parent)
        self.setFont(font(15,600))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setEnabled(False)
        self.hide()
        self.reveal=0.
        self.sweep=0.

    def choose(self,label):
        self.setText(label)
        self.setAccessibleName(label)
        self.sweep=1. if self.parentWidget().host._pref_reduced else 0.
        if self.isHidden():self.reveal=self.sweep
        self.setEnabled(True)
        self.show()
        self.update()

    def advance(self,dt):
        if self.isHidden():return
        self.reveal=min(1.,self.reveal+dt/.28)
        self.sweep=min(1.,self.sweep+dt/.64)
        self.update()

    def paintEvent(self,event):
        picker=self.parentWidget()
        p=QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            appear=1-(1-self.reveal)**3
            p.setOpacity(appear*(1-empires.ease(picker.travel)))
            p.translate(0,14*(1-appear)+(1 if self.isDown() else 0))
            face=QPainterPath()
            face.addRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),5,5)
            color=QColor(picker.ink)
            if self.isDown():color=color.darker(114)
            elif self.underMouse():color=color.lighter(112)
            p.fillPath(face,color)
            progress=picker.costume_progress()
            if progress<1:
                # The remaining time is also visible without watching Lyra.
                p.fillRect(QRectF(5,self.height()-4,(self.width()-10)*progress,2),QColor('#fff4d6'))
            if self.sweep<1:
                # One short highlight on each new choice, including swaps.
                x=(self.width()+150)*self.sweep-80
                gloss=QLinearGradient(x-58,0,x+58,30)
                for pos,alpha in ((0,0),(.5,142),(1,0)):
                    gloss.setColorAt(pos,QColor(255,255,255,alpha))
                p.fillPath(face,gloss)
            if self.underMouse() or self.hasFocus():
                p.setPen(QPen(QColor('#ffffff'),1.8))
                p.drawPath(face)
            p.setFont(font(16,600))
            p.setPen(QColor('#08121a'))
            p.drawText(self.rect().adjusted(12,0,-40,0),Qt.AlignmentFlag.AlignCenter,self.text())
            drift=0 if picker.host._pref_reduced else 2.7*sin(picker.elapsed*3.6)
            tip=QPointF(self.width()-22+drift,self.height()/2)
            p.setPen(QPen(QColor('#08121a'),1.9,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            p.drawLine(tip-QPointF(18+drift,0),tip)
            for side in (-5,5):p.drawLine(tip,tip+QPointF(-5,side))
        finally:p.end()


class ThemeIntro(HoldChoice, QWidget):
    def __init__(self,w,proceed):
        super().__init__(w)
        # paintEvent fills every pixel inside our mask with an opaque backdrop.
        # Let Qt skip painting the Home controls completely covered by the picker.
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.host=w
        self.proceed=proceed
        locale=language()
        self.copy=COPY.get(locale,COPY['en'])
        self.hint=HINT.get(locale,HINT['en'])
        self.lyra_tip=LYRA_TIP.get(locale,LYRA_TIP['en'])
        self.quips=QUIPS.get(locale,QUIPS['en'])
        self.lyra_line=self.lyra_tip
        self.reminder=QTimer(self,singleShot=True,interval=3900)
        self.reminder.timeout.connect(self.restore_tip)
        self.setAccessibleName(self.copy[0])
        self.setAccessibleDescription(' '.join((self.copy[1],self.lyra_tip,self.hint)))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.group=QButtonGroup(self)
        self.choices={}
        self.art=[]
        for i,r in enumerate(RACES):
            b=Sector(self,i)
            self.group.addButton(b,i)
            self.choices[r]=b
            self.art.append(images(i))
        self.accept=UseButton(self)
        self.accept.clicked.connect(self.commit)
        self.ink='#bdcad5'
        self.race=None
        self.blank_style=uniforms.BLANK
        self.previous_style=self.blank_style
        self.show_lyra=False
        self.changed_at=-uniforms.DURATION
        self.hot=self.down=-1
        self.init_hold()
        self.weights=[0.]*4
        self.pointer=QPointF()
        self.sway=QPointF()
        self.start=self.last=monotonic()
        self.elapsed=self.travel=0.
        self.leaving=False
        self.tick=QTimer(self,interval=16,timerType=Qt.TimerType.PreciseTimer)
        self.tick.timeout.connect(self.animate)
        self.hover_sound=QTimer(self,interval=115,singleShot=True)
        self.hover_sound.timeout.connect(self.sound)

    def present(self):
        lyra=self.host.lyra
        lyra.sign.hide()
        lyra.picker=self
        lyra.changed.connect(self.sync_companion)
        self.fit()
        self.host.destroyed.connect(self.discard)
        QApplication.instance().aboutToQuit.connect(self.discard)
        QApplication.instance().installEventFilter(self)
        self.show()
        self.raise_()
        self.place_companion()
        self.setFocus()
        self.sync_tick()

    def sync_tick(self):
        if self.host._pref_reduced or self.host.isMinimized() or not self.isVisible():
            self.tick.stop()
        elif self.proceed is not None and not self.tick.isActive():
            self.last=monotonic()
            self.tick.start()

    def discard(self,*_):
        # A first run can end on this page, before a faction has been committed.
        self.cancel_hold()
        self.proceed=None
        if self.host.lyra.picker is self:self.host.lyra.picker=None
        self.tick.stop()
        self.hover_sound.stop()
        self.reminder.stop()
        app=QApplication.instance()
        if app and not sip.isdeleted(app):app.removeEventFilter(self)

    def restore_tip(self):
        self.lyra_line=self.lyra_tip
        self.update()

    def locked(self):
        return self.leaving or self.costume_progress()<1.

    def preview(self,race,*,silent=False):
        if self.locked() or race not in RACES:return
        self.hover(RACES.index(race))
        self.hover_sound.stop()
        self.down=-1
        self.previous_style=self.visible_style()
        self.changed_at=self.elapsed if self.show_lyra and self.host.lyra.animated and not self.host._pref_reduced else -uniforms.DURATION
        if self.race==race:
            self.race=None
            self.group.setExclusive(False)
            try:self.choices[race].setChecked(False)
            finally:self.group.setExclusive(True)
            self.accept.setEnabled(False)
            self.accept.hide()
            self.accept.setText('')
            self.accept.setAccessibleName('')
            self.ink='#bdcad5'
            self.reminder.stop()
            self.restore_tip()
        else:
            self.race=race
            if self.show_lyra:
                self.lyra_line=self.quips[RACES.index(race)]
                self.reminder.start()
            self.choices[race].setChecked(True)
            self.ink=empires.PALETTES[race][0]
            self.accept.choose(self.copy[2].format(race=race))
        self.host.lyra.music_meter.sync()
        self.fit()
        self.update()
        if not silent:
            if self.show_lyra:self.host.mod_sounds.costume_change()
            else:self.host.cue('ui-switch')

    def commit(self):
        if self.race is None or self.proceed is None or self.leaving or self.host._close_in_progress:return
        self.accept.setEnabled(False)
        self.cancel_hold()
        self.leaving=True
        self.reminder.stop()
        self.hover_sound.stop()
        self.hot=RACES.index(self.race)
        if self.host._pref_reduced:
            self.host.cue('ui-open')
            self.finish()
        else:self.tick.start()

    def finish(self):
        if self.race is None or self.proceed is None:return
        w=self.host
        self.tick.stop()
        callback,self.proceed=self.proceed,None
        if w._close_in_progress:return
        w.set_empire(self.race)
        w.intro_prefs.setValue('empire',self.race)
        w.intro_prefs.setValue('themeChoiceRevision',REVISION)
        w.intro_prefs.sync()
        QApplication.instance().removeEventFilter(self)
        self.hide()
        w.theme_intro=None
        if getattr(w.deck,'film',None):w.deck.film.pending.start()
        w.lyra.picker=None
        w.lyra.doll.setVisible(w.lyra.mascot)
        w.lyra.place()
        self.deleteLater()
        callback()

    def fit(self):
        w=self.host
        self.setGeometry(w.rect())
        width,height=w.width(),w.height()
        self.top=max(48,w._title_bar.mapTo(w,QPoint(0,w._title_bar.height())).y())
        x=w.music.mapTo(w,QPoint()).x()
        if x>0:self.setMask(QRegion(self.rect())-QRegion(QRect(x,0,width-x,self.top)))
        from PyQt6.QtGui import QFontMetrics
        # The four panels own the full canvas. Captions and controls float above them.
        size=min(116,max(98,round(height*.145)))
        self.show_lyra=w.lyra.mascot and not w.lyra.image.isNull()
        self.bottom=height
        self.caption_y=height-max(size+103,round((height-self.top)*.275))
        hint_width=min(275,max(218,round(width*.211)))
        self.hint_rect=QRectF(width-21-hint_width,height-91,hint_width,64)
        bw=max(210,QFontMetrics(font(16,600)).horizontalAdvance(self.accept.text())+84)
        self.accept.setGeometry(width-30-bw,height-81,bw,44)
        self.action_rect=self.hint_rect.united(QRectF(self.accept.geometry())).adjusted(-16,-11,0,0)
        metrics=QFontMetrics(font(14,500))
        tip_width=max(map(metrics.horizontalAdvance,(self.lyra_tip,*self.quips)))+36
        self.bubble_rect=QRectF(24,height-size-59,min(tip_width,width*.54),34)
        self.lyra_rect=QRectF(self.bubble_rect.center().x()-size/2,height-size-15,size,size)
        self.start_rect=QRectF(self.lyra_rect)
        if getattr(w.lyra,'picker',None) is self:self.place_companion()
        self.polygons()

    def sync_companion(self):
        if self.host.lyra.picker is not self:return
        if self.show_lyra!=self.host.lyra.mascot:self.fit()
        if not self.show_lyra or not self.host.lyra.animated:self.changed_at=-uniforms.DURATION
        self.update()

    def place_companion(self,pos=None):
        # Keep the real Home widget as a sibling, including its click and drag
        # handlers. Reuse Home's normalized anchor without saving on a resize.
        lyra=self.host.lyra
        doll=lyra.doll
        if not hasattr(self,'start_rect'):return
        if not self.show_lyra:
            doll.hide()
            return
        w,h=self.width(),self.height()
        size=int(self.start_rect.width())
        anchor=lyra.intro_prefs.value('lyra/homeAnchor')
        pinned=isinstance(anchor,QPointF) and 0<=anchor.x()<=1 and 0<=anchor.y()<=1
        if pos is None and doll.press is not None and doll.dragged:pos=doll.pos()
        if pos is None and pinned:
            pos=QPoint(round(44+(w-size-44)*anchor.x()),round(48+(h-size-103)*anchor.y()))
        rect=QRectF(self.start_rect)
        if pos is not None:
            x=min(w-size,max(44,pos.x()))
            y=min(h-size-55,max(self.top+3,pos.y()))
            # Keep the exit action and the hold hint reachable even
            # after resizing or switching to a language with a longer label.
            if x+size>self.action_rect.left():y=min(y,self.action_rect.top()-size-4)
            rect.moveTo(x,y)
        self.lyra_rect=rect
        doll.setFixedSize(size,size)
        doll.move(rect.topLeft().toPoint())
        doll.show()
        doll.raise_()
        doll.update()
        box=self.bubble_rect
        cx=rect.center().x()
        self.below=rect.top()<self.top+box.height()+15
        y=rect.bottom()+10 if self.below else rect.top()-box.height()-10
        limit=self.action_rect.left() if y+box.height()>self.action_rect.top() else w-12
        box.moveTo(max(12,min(limit-box.width(),cx-box.width()/2)),y)
        self.update()

    def polygons(self):
        W=self.width()
        T=self.top
        H=max(2,self.bottom-T)
        g=self.weights
        boundaries=[0]
        for j in range(1,4):
            w=sum(g[:j])-sum(g)*j/4
            boundaries.append(.25*j+.079*w)
        boundaries.append(1.)
        self.paths=[]
        self.centers=[]
        for i in range(4):
            k=empires.ease(self.travel) if self.hot==i else 0
            l=boundaries[i]*(1-k)
            r=boundaries[i+1]*(1-k)+k
            skew=min(H*.104,W*.061)
            x0,x1,y0,y1=l*W,r*W,T,T+H
            s0=skew*(1-k) if l else 0
            s1=skew*(1-k) if r<1 else 0
            pts=[QPointF(x0+s0,y0),QPointF(x1+s1,y0),QPointF(x1-s1,y1),QPointF(x0-s0,y1)]
            path=QPainterPath()
            path.addPolygon(QPolygonF(pts))
            path.closeSubpath()
            self.paths.append(path)
            rect=QRectF(x0,y0,x1-x0,y1-y0)
            self.centers.append((rect,s0,s1))
            self.choices[RACES[i]].setGeometry(rect.adjusted(s0+1,1,-s1-1,-1).toAlignedRect())

    def animate(self):
        now=monotonic()
        dt=min(now-self.last,.08)
        self.last=now
        if self.host.isMinimized() or not self.isVisible():return
        self.advance(dt)

    def advance(self,dt):
        self.elapsed+=dt
        if getattr(self.host.lyra,'picker',None) is self and self.show_lyra:
            if self.leaving or self.lyra_progress()<1 or self.locked():self.host.lyra.doll.update()
        self.accept.advance(dt)
        # The current choice can be confirmed during the burn. Start the exit
        # once, at its end. Never replay a different choice made while busy.
        if self.leaving and self.costume_progress()>=1.:
            if not self.travel:self.host.cue('ui-open')
            self.travel=min(1.,self.travel+dt/.43)
            if self.travel==1:self.finish();return
        factor=1-exp(-11.5*dt)
        self.sway+=(self.pointer-self.sway)*factor
        moving=self.leaving
        for i in range(4):
            goal=float(i==self.hot)
            delta=goal-self.weights[i]
            if delta:
                self.weights[i]=goal if abs(delta)<.002 else self.weights[i]+factor*delta
                moving=True
        if moving:self.polygons()
        self.update()

    def pick(self,pos):
        return next((i for i,path in enumerate(self.paths) if path.contains(pos)),-1)

    def hover(self,index):
        if self.locked() or index==self.hot:return
        self.hot=index
        self.hover_sound.stop()
        if index>=0:self.hover_sound.start()
        self.setCursor(Qt.CursorShape.PointingHandCursor if index>=0 else Qt.CursorShape.ArrowCursor)
        if self.host._pref_reduced:
            self.weights=[float(j==index) for j in range(4)]
            self.polygons()
            self.update()

    def sound(self):
        if not self.locked() and self.hot>=0 and self.isVisible() and not self.host.isMinimized():self.host.cue('ui-classic')

    def mouseMoveEvent(self,e):
        if self.locked():return
        pos=e.position()
        i=self.pick(pos)
        if self.down>=0:
            if self.down!=i:self.cancel_hold()
            else:self.held_at=pos
        self.hover(i)
        if i>=0:
            rect=self.centers[i][0]
            self.pointer=QPointF((pos.x()-rect.center().x())/rect.width(),(pos.y()-rect.center().y())/rect.height())
        else:self.pointer=QPointF()

    def keyPressEvent(self,e):
        self.cancel_hold()
        key=e.key()
        K=Qt.Key
        if key in (K.Key_Left,K.Key_Up,K.Key_Right,K.Key_Down):
            if self.locked() or e.isAutoRepeat():return
            step=-1 if key in (K.Key_Left,K.Key_Up) else 1
            if self.race is None:idx=0 if step==1 else len(RACES)-1
            else:idx=(RACES.index(self.race)+step)%len(RACES)
            if isinstance(QApplication.focusWidget(),Sector):
                self.choices[RACES[idx]].setFocus()
            self.preview(RACES[idx])
        elif key in (K.Key_Return,K.Key_Enter,K.Key_Space) and not e.isAutoRepeat():
            focus=QApplication.focusWidget()
            if isinstance(focus,Sector) and focus.parentWidget() is self and (key==K.Key_Space or RACES[focus.index]!=self.race):
                self.preview(RACES[focus.index])
            else:self.commit()
        else:super().keyPressEvent(e)

    def eventFilter(self,obj,e):
        if self.proceed is None or self.host.lyra.picker is not self:return False
        w=self.host
        if sip.isdeleted(w) or sip.isdeleted(obj):return False
        kind=e.type()
        self.cancel_on_event(obj,e)
        if obj is self and kind==QEvent.Type.Hide:
            self.tick.stop()
        elif (obj is self and kind==QEvent.Type.Show) or (obj is w and kind==QEvent.Type.WindowStateChange):
            self.sync_tick()
        if kind in (QEvent.Type.Resize,QEvent.Type.Show,QEvent.Type.Move) and obj in (w,w._title_bar,w.music):
            self.fit()
        if isinstance(obj,QWidget) and obj.window() is w.window():
            if kind==QEvent.Type.ShortcutOverride:
                e.accept()
                return True
            if (kind==QEvent.Type.FocusIn and self.isVisible() and not self.isAncestorOf(obj)
                    and obj not in (self,w.music,w.voice_key,w.mute,w.lyra.doll)):
                self.setFocus()
                return True
        return False

    def paintEvent(self,event):
        W,H=self.width(),self.height()
        p=QPainter(self)
        try:
            p.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.SmoothPixmapTransform)
            p.fillRect(self.rect(),QColor('#080d13'))
            from evejs_brand import paint_wordmark
            paint_wordmark(p, 20, self.top*.5, self.ink)
            offset=150
            end=self.host.music.mapTo(self.host,QPoint()).x()
            tx=W*.5
            header_limit=min(tx-offset,end-tx)*2-8
            text_at(p,tx,self.top*.5-3,self.copy[0],20,'#e5ebf1',600,-.25,header_limit,True)
            text_at(p,tx,self.top*.5+15,self.copy[1],13,'#b7c8d6',400,0,header_limit,True)
            highlight=self.hot if self.leaving else max(range(4),key=self.weights.__getitem__)
            order=[i for i in range(4) if i!=highlight]+[highlight]
            for i in order:self.draw_layer(p,i)
            for i in order:self.draw_subject(p,i)
            for i in order:self.draw_caption(p,i)
            self.draw_lyra(p)
            if self.race is None:self.draw_hold_hint(p)
            self.draw_hold(p)
        finally:p.end()

    def click_pose(self):
        if self.host._pref_reduced:return 1.,.75,(.75,)
        t=self.elapsed%3.55
        arrival=empires.ease(t/.55)*empires.ease((2.35-t)/.52)
        progress=min(1.,max(0.,(t-.68)/self.seconds))
        return arrival,empires.ease((t-.58)/.15)*empires.ease((1.68-t)/.24),((progress,) if .68<t<1.53 else ())

    def draw_hold_hint(self,p):
        # The same shell, pointer and wheel as the volume lesson in guide.py.
        # This is painted into the panel, so the real mouse still hits the ship.
        p.save()
        p.translate(self.hint_rect.topLeft())
        width=self.hint_rect.width()
        ink=QColor(ACCENTS[-1])
        white=QColor('#f2f6fa')
        dark=QColor('#0b1017')
        arrival,pulse,rings=self.click_pose()
        p.setFont(font(14,500))
        text=QRectF(60,0,width-67,64)
        align=int(Qt.TextFlag.TextWordWrap)|int(Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft)
        while p.fontMetrics().boundingRect(text.toRect(),align,self.hint).height()>58 and p.font().pixelSize()>11:
            p.setFont(font(p.font().pixelSize()-1,500))
        p.setPen(white)
        p.drawText(text,align,self.hint)
        p.translate(24,11+1.6*pulse)
        shell=QPainterPath()
        shell.addRoundedRect(QRectF(-14,0,28,41),13,13)
        p.fillPath(shell,dark)
        p.save()
        p.setClipPath(shell)
        p.fillRect(QRectF(-14,0,14,22),empires.alpha(ink,round(75+180*pulse)))
        p.restore()
        p.setPen(QPen(white,1.65))
        p.drawPath(shell)
        p.drawLine(0,0,0,6)
        p.drawLine(-14,22,14,22)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dark)
        p.drawRoundedRect(QRectF(-4,3,8,17),4,4)
        p.setBrush(ink)
        p.drawRoundedRect(QRectF(-3.5,7,7,9),3.5,3.5)
        for t in rings:
            p.setPen(QPen(ink,2.4,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(-23,-2,46,46),1440,-round(t*5760))
        p.setOpacity(arrival)
        p.translate(-8+29*(1-arrival),10+20*(1-arrival))
        p.scale(1-.17*pulse,1-.17*pulse)
        p.setPen(QPen(dark,1.5,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        p.setBrush(white)
        pointer=QPainterPath()
        for x,y in [(1,19),(5.5,14),(10,22),(14,20),(9.5,12),(16,12),(0,0)]:
            pointer.lineTo(x,y)
        p.drawPath(pointer)
        p.restore()

    def lyra_progress(self):
        if self.host._pref_reduced or not self.host.lyra.animated:return 1.
        return min(1.,self.elapsed/.62)

    def companion_rise(self):
        return 1-(1-min(1.,self.lyra_progress()/.76))**3

    def costume_progress(self):
        if not self.show_lyra or self.host._pref_reduced or not self.host.lyra.animated:return 1.
        return min(1.,max(0.,(self.elapsed-self.changed_at)/uniforms.DURATION))

    def visible_style(self):
        return self.previous_style if self.costume_progress()<.5 else (self.race or self.blank_style)

    def current_frame(self):
        target=uniforms.dressed(self.host.lyra.image,self.race or self.blank_style)
        change=self.costume_progress()
        if change>=1:return target
        previous=uniforms.dressed(self.host.lyra.image,self.previous_style)
        return uniforms.reveal(previous,target,change)

    def draw_lyra(self,p):
        # Only the caption belongs to the picker. The companion stays draggable.
        if not self.show_lyra:
            text_at(p,32,self.height()-55,self.lyra_tip,14,'#bcc7d1',400,0,self.width()*.54)
            return
        phase=self.lyra_progress()
        rise=self.companion_rise()
        speak=empires.ease((phase-.4)/.6)
        fade=1-empires.ease(self.travel)
        p.save()
        p.setOpacity(rise*fade)
        doll=self.lyra_rect.translated(0,(1-rise)*self.lyra_rect.height())
        if getattr(self.host.lyra,'picker',None) is not self:self.paint_companion(p,doll)
        p.setOpacity(speak*fade)
        box=self.bubble_rect.translated(0,5*(1-speak))
        direction=-1 if getattr(self,'below',False) else 1
        x=max(box.left()+18,min(box.right()-18,doll.center().x()))
        y=box.bottom() if direction>0 else box.top()
        bubble=QPainterPath()
        bubble.setFillRule(Qt.FillRule.WindingFill)
        bubble.addRoundedRect(box,13,13)
        bubble.addPolygon(QPolygonF([QPointF(x-7,y-direction),QPointF(x+7,y-direction),QPointF(x,y+7*direction)]))
        p.fillPath(bubble,QColor('#e1f3fc'))
        if self.lyra_line!=self.lyra_tip:
            p.fillPath(bubble,empires.alpha(QColor(self.ink),63))
            p.setPen(QPen(QColor(self.ink),1.2))
            p.drawPath(bubble.simplified())
        text_at(p,box.center().x(),box.center().y()+5,self.lyra_line,14,'#102637',500,0,box.width()-28,True)
        p.restore()

    def art_at(self,width,ratio):
        change=self.costume_progress()
        if change<1.:
            frame=self.current_frame()
            pixels=min(frame.width(),max(1,round(width*ratio)))
            return frame.scaledToWidth(pixels,Qt.TransformationMode.SmoothTransformation)
        return uniforms.costume(self.host.lyra.image,self.visible_style(),width,ratio)

    def paint_companion(self,p,bounds):
        doll=QRectF(bounds)
        art=self.art_at(doll.width(),self.devicePixelRatioF())
        aura=QRadialGradient(doll.center(),doll.height()*.505)
        aura.setColorAt(0,empires.alpha(QColor(self.ink),72))
        aura.setColorAt(1,empires.alpha(QColor(self.ink),0))
        p.fillRect(doll.adjusted(-25,-8,25,4),aura)
        p.drawPixmap(doll,art,QRectF(art.rect()))
        uniforms.ash(p,doll,self.host.lyra.image,self.costume_progress())

    def draw_layer(self,p,i):
        r,s0,s1=self.centers[i]
        t=self.weights[i]
        dim=max(self.weights)-t
        ink=QColor(ACCENTS[i])
        path=self.paths[i]
        p.save()
        p.setClipPath(path)
        view=path.boundingRect()
        p.fillRect(view,QColor('#06101a'))
        if self.art[i]:
            sky=self.art[i][0]
            wh=sky.width()/sky.height()
            sw=max(view.width(),view.height()*wh)*1.10
            sh=sw/wh
            ox=(.58,.44,.55,.37)[i]
            left=view.x()-(sw-view.width())*ox
            area=QRectF(left,view.center().y()-sh*.5,sw,sh).translated(-self.sway.x()*14*t,-self.sway.y()*12*t)
            p.drawPixmap(area,sky,QRectF(sky.rect()))
        else:empires.draw(p,view,RACES[i],False,center=.52)
        p.fillRect(view,empires.alpha(ink,14))
        haze=QRadialGradient(r.center(),max(r.width(),r.height())*.53)
        haze.setColorAt(0,empires.alpha(ink,round(46+27*t)))
        haze.setColorAt(.74,empires.alpha(ink,0))
        p.fillRect(view,haze)
        shade=QLinearGradient(view.left(),view.top(),view.left(),view.bottom())
        for stop,a in ((0,86),(.26,5),(.46,0),(.59,66),(.69,139),(.94,218),(1,239)):
            shade.setColorAt(stop,QColor(3,8,14,a))
        p.fillRect(view,shade)
        for n in range(30):
            px=view.left()+((.61*n+.37*i+self.elapsed*.0009*(1+n%4))%1)*view.width()
            py=view.top()+((.37*n+.73*i)%1)*view.height()
            p.setPen(QPen(QColor(241,246,255,round(77+70*sin(self.elapsed+12*n))),1.2 if n%4 else 2.))
            p.drawPoint(QPointF(px,py))
        p.fillRect(view,QColor(1,4,9,round(28+dim*91-t*28)))
        p.setPen(QPen(empires.alpha(ink,round(90+120*t)),1.6+t))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.restore()

    def draw_subject(self,p,i):
        if not self.art[i]:return
        r,s0,s1=self.centers[i]
        t=self.weights[i]
        dim=max(self.weights)-t
        sky,hull,rim=self.art[i]
        wh=hull.width()/hull.height()
        k=empires.ease(self.travel) if self.hot==i else 0
        span=min((r.width()*.91+(s0+s1)*.12)*(1+.12*t),r.height()*.48*wh)
        at=QPointF(r.center().x()+(s0+s1)*.067,r.y()+(self.caption_y-r.y())*.49)
        tilt=(-23,-28,-20,-22)[i]
        if self.leaving:
            at=at*(1-k)+QPointF(r.center().x(),r.center().y())*k
            span=span*(1-k)+min(r.width()*.68,r.height()*.63*wh)*k
            tilt=tilt*(1-k)-7*k
        at+=QPointF(self.sway.x()*22*t,self.sway.y()*20*t+3.1*sin(self.elapsed*.57+i*1.1))
        p.save()
        p.setClipRect(QRectF(0,self.top,self.width(),self.bottom-self.top))
        p.translate(at)
        p.rotate(tilt+.55*sin(self.elapsed*.54+i))
        rect=QRectF(-span/2,-span/wh/2,span,span/wh)
        resolution=max(192,round(span*self.devicePixelRatioF()*1.23/64)*64)
        hull=sampled(hull,resolution)
        if t>.02:rim=sampled(rim,resolution)
        source=QRectF(hull.rect())
        for d,a in ((7,.07),(3,.16),(1.2,.65)):
            if t>.02:
                p.setOpacity(a*t)
                p.drawPixmap(rect.translated(0,-d),rim,source)
        p.setOpacity((1-.32*dim)*(1-self.travel if self.leaving and self.hot!=i else 1))
        p.drawPixmap(rect,hull,source)
        p.restore()

    def draw_caption(self,p,i):
        r,s0,s1=self.centers[i]
        t=self.weights[i]
        dim=max(self.weights)-t
        chosen=self.race==RACES[i]
        ink=QColor(ACCENTS[i])
        x=r.x()-s0*.55+max(27,r.width()*.117)
        y=self.caption_y
        scale=min(40,self.width()*.0265)
        p.save()
        p.setOpacity((1-self.travel)*(1-.26*dim))
        text_at(p,x,y-scale-10,'0'+str(i+1),12,ink,600,1.3)
        p.setPen(QPen(ink,1.3))
        p.drawLine(QPointF(x+28,y-scale-14),QPointF(x+69+29*t,y-scale-14))
        text_at(p,x-1,y,RACES[i],scale,'#f4f7f9',600,-.65,r.width()*.8)
        yy=y+22
        for j,c in enumerate((ink,ink.darker(148),ink.darker(225),ink.darker(345))):
            p.fillRect(QRectF(x+j*20,yy-3,17,6),c)
        if chosen:
            p.setBrush(ink)
            p.setPen(Qt.PenStyle.NoPen)
            at=QPointF(x+91+29*t,y-scale-14)
            p.drawEllipse(at,9,9)
            p.setPen(QPen(QColor('#06101a'),2.1))
            p.drawLine(at+QPointF(-4,0),at+QPointF(-1,3))
            p.drawLine(at+QPointF(-1,3),at+QPointF(5,-3))
            p.setPen(QPen(ink,5))
            p.setClipPath(self.paths[i])
            p.drawLine(QPointF(0,r.bottom()-1),QPointF(self.width(),r.bottom()-1))
        p.restore()
