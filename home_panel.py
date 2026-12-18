"""Inline Home service controls. Every state and action stays owned by the original controller."""
from PyQt6.QtCore import Qt,QRectF,QPoint
from PyQt6.QtGui import QPainter,QColor,QFont
from PyQt6.QtWidgets import QAbstractButton,QMenu,QWidget
from orbit_i18n import tr
from src.i18n import translate_ui_phrase

ALIGN=Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft
CENTER=Qt.AlignmentFlag.AlignCenter

def font(px,weight=500,space=0):
    f=QFont("Segoe UI")
    f.setPixelSize(px)
    f.setWeight(QFont.Weight(weight))
    if space:f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,space)
    return f

def draw(p,box,s,ink,px=12,weight=500,space=0,align=ALIGN):
    p.setFont(font(px,weight,space))
    p.setPen(QColor(ink))
    p.drawText(QRectF(*box),align,p.fontMetrics().elidedText(s,Qt.TextElideMode.ElideRight,max(0,int(box[2]))))

def menu_for(d):
    _,bg,surface,line,fg,_,accent=d.palette_data
    menu=QMenu(d)
    menu.setStyleSheet(f"""QMenu {{ background:{bg}; color:{fg}; border:1px solid {line}; padding:6px; }}
        QMenu::item {{ padding:8px 18px; }} QMenu::item:selected {{ color:{accent};background:{surface}; }}
        QMenu::separator {{height:1px; background:{line};margin:4px 6px;}}""")
    menu.aboutToHide.connect(menu.deleteLater)
    return menu

def label(text):
    return text.replace('&','&&').replace('\n',' ').replace('\t',' ')

class Action(QAbstractButton):
    def __init__(self,parent,deck,kind,trigger):
        super().__init__(parent)
        self.deck=deck
        self.kind=kind
        self.trigger=trigger
        self.identity=None
        self.held=None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pressed.connect(self._press)
        self.clicked.connect(self._click)
        self.detail=()
        self.popup=None
    def configure(self,text,scope,enabled,tip,detail=()):
        identity=(scope,text)
        changed=self.identity!=identity or detail!=self.detail
        if self.popup is not None and self.identity and self.identity[0]!=scope:
            self.popup.close()
        self.identity=identity
        self.setEnabled(enabled)
        if self.toolTip()!=tip:self.setToolTip(tip)
        if changed:
            self.detail=detail
            self.setText(text)
            self.setAccessibleName(text)
            self.update()
    def open(self,menu):
        if self.popup is not None:self.popup.close()
        self.popup=menu
        menu.aboutToHide.connect(self._forget)
        menu.popup(self.mapToGlobal(QPoint(0,self.height()+3)))
    def _forget(self):self.popup=None
    def _press(self):self.held=self.identity
    def _click(self):
        held,self.held=self.held,None
        self.deck.refresh()
        if held and held==self.identity and self.isEnabled() and self.isVisible() and not self.deck.host._close_in_progress:
            self.trigger()
    def keyPressEvent(self,e):
        if e.key() in (Qt.Key.Key_Enter,Qt.Key.Key_Return):
            if not e.isAutoRepeat():self.click()
            e.accept()
        else:super().keyPressEvent(e)
    def paintEvent(self,e):
        d=self.deck
        _,sky,panel,line,fg,muted,accent=d.palette_data
        p=QPainter(self)
        d.reveal(p,.60)
        hot=(self.underMouse() or self.hasFocus()) and self.isEnabled()
        w,h=self.width(),self.height()
        a=QColor(accent)
        if self.kind!='log' or hot:
            wash=QColor(a)
            wash.setAlpha(54 if self.isDown() else 34 if hot else 12)
            p.fillRect(self.rect(),wash)
            p.setPen(a if hot else QColor(line))
            p.drawRect(self.rect().adjusted(0,0,-1,-1))
        if self.kind in ('log','world'):
            draw(p,(11,3,w-36,18),self.text().upper(),accent,10,600,.9)
            draw(p,(w-25,0,21,21),'↗',accent,14)
            for i,s in enumerate(self.detail[:2]):
                draw(p,(11,22+i*19,w-22,18),s,fg if not i else muted,12 if not i else 11)
        else:
            ink=accent if hot else (fg if self.isEnabled() else muted)
            if not self.isEnabled():p.setOpacity(p.opacity()*.54)
            caption='>_' if self.kind=='console' else self.text()
            draw(p,(4,0,w-8,h),caption,ink,12 if self.kind=='console' else 11,600,.25,CENTER)
        p.end()

class HomePanel(QWidget):
    def __init__(self,deck,world_factory=None):
        super().__init__(deck)
        self.deck=deck
        self.readings=()
        self.log=Action(self,deck,'log',self.history)
        self.switches=[]
        self.consoles=[]
        self.world=world_factory(self,deck) if world_factory else None
        for i in range(3):
            self.switches.append(Action(self,deck,'service',lambda i=i:self.sources()[i].click()))
            if i<2:
                name=('server','market')[i]
                self.consoles.append(Action(self,deck,'console',lambda name=name:deck.home.console_requested.emit(name)))
        self.layout_columns()
    def sources(self):
        d=self.deck
        return d.host._nav.btn_server,d.host._nav.btn_market,d.home.btn_kill_all
    def layout_columns(self):
        w,h=self.width(),self.height()
        cells=4 if self.world and self.world.available else 3
        log_width=int(w*(.24 if cells==4 else .31))
        self.col=(w-log_width)//cells
        for i,action in enumerate(self.switches):
            x=i*self.col+10
            action.setGeometry(x,h-33,max(1,self.col-(56 if i<2 else 20)),25)
            if i<2:self.consoles[i].setGeometry(x+self.col-50,h-33,30,25)
        if self.world:
            self.world.setGeometry(self.col*3+5,(h-65)//2,self.col-10,65)
            self.world.setVisible(self.world.available)
        self.log.setGeometry(self.col*cells+4,(h-65)//2,w-self.col*cells-8,65)
    def resizeEvent(self,event):
        self.layout_columns()
    def sync(self):
        d=self.deck
        home=d.home
        rows=(home.server_card,home.services_card.market_row,home.running_card)
        titles=(tr('GAME SERVER'),tr('MARKET'),tr('CLIENTS'))
        readings=tuple((title,row._state_label.text(),row.property('statusState')) for title,row in zip(titles,rows))
        if readings!=self.readings:
            self.readings=readings
            self.setAccessibleDescription(', '.join(t+' · '+v for t,v,_ in readings))
            self.update()
        scope=d._target()
        for i,src in enumerate(self.sources()):
            key=(scope,d._runtime_id(),readings[i][1])
            text=src.text()
            if i==2:
                # Recheck the client set when the mouse is released.
                key+=(tuple((c.pid,id(c)) for c in d.host._tracker._clients),)
            self.switches[i].configure(text,key,d.can_dispatch(src),src.toolTip() or text)
            if i<2:
                title=tr('Game console' if i==0 else 'Market console')
                self.consoles[i].configure(title,scope,rows[i].isEnabled(),title+'\n'+rows[i].accessibleDescription())
        self.events=tuple(row.time_label.text()+'   '+translate_ui_phrase(row._full_message,allow_templates=True,template_min_literal=10)
                          for row in home.recent_activity.activity_rows if not row.isHidden())
        self.log.configure(tr('RECENT ACTIVITY'),scope,True,'\n'.join(self.events),
                           self.events or (tr('Awaiting runtime transition'),))
        if self.world:
            before=self.world.available
            self.world.sync(scope)
            if self.world.available!=before:self.layout_columns()
    def history(self):
        d=self.deck
        menu=menu_for(d)
        menu.addSection(label(tr('RECENT ACTIVITY')))
        detail=d.home.overall_detail_label.text()
        for s in ((detail,) if detail else ())+self.events:
            menu.addAction(label(s)).setEnabled(False)
        menu.addSeparator()
        for button in (d.home.btn_changelog,d.home.btn_discord):
            menu.addAction(label(button.text()),button.click).setEnabled(button.isEnabled())
        self.log.open(menu)
    def paintEvent(self,e):
        d=self.deck
        _,sky,panel,line,fg,muted,accent=d.palette_data
        p=QPainter(self)
        d.reveal(p,.5)
        fill=QColor(panel)
        fill.setAlpha(233)
        p.fillRect(self.rect(),fill)
        p.fillRect(0,0,self.width(),1,QColor(line))
        for i,(title,value,state) in enumerate(self.readings):
            x=i*self.col
            if i:p.fillRect(x,9,1,self.height()-18,QColor(line))
            color={'online':'#66dcb2','failed':'#ff867a','starting':accent,'stopping':accent}.get(state,muted)
            draw(p,(x+11,4,self.col-22,16),title,muted,10,600,.85)
            p.fillRect(x+11,26,4,8,QColor(color))
            draw(p,(x+21,19,self.col-30,22),value,fg,13)
        for i in range(3,5 if self.world and self.world.available else 4):
            p.fillRect(self.col*i,9,1,self.height()-18,QColor(line))
        p.end()
