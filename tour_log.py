"""Tour navigation stays inside the launcher and uses the active edition’s real step list."""
from PyQt6.QtCore import Qt, QRect, QPoint
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget
from src.i18n import current_language,translate_ui_phrase
from orbit_i18n import tr

NAMES={'en':'Tour log','nl':'Rondleiding','de':'Stationen','fr':'Étapes','ru':'Этапы','zh_CN':'导览目录','ja':'ツアー一覧','ko':'투어 목록'}

class TourLog(QFrame):
    def __init__(self,layer,bar,steps,jump,w,colors):
        super().__init__(layer)
        self.setObjectName('tourLog')
        self.setProperty('ownPalette',True)
        self.layer=layer
        self.host=w
        self.jump=jump
        self.seen=set()
        self.current=-1
        self.collapsed=False
        self.expanded=False
        self.compact=False
        self.name=NAMES.get(current_language(),NAMES['en'])
        self.setAccessibleName(self.name)
        self.trigger=QPushButton(self.name)
        self.trigger.setObjectName('tourLogButton')
        self.trigger.setAccessibleName(self.name)
        self.trigger.setToolTip(self.name)
        self.trigger.setStyleSheet('padding:4px 8px; font-size:12px;')
        bar.insertWidget(2,self.trigger)
        self.trigger.clicked.connect(self.toggle)
        self.setStyleSheet("""
            QFrame#tourLog{background:%(deep)s;border:1px solid %(border)s;border-radius:12px}
            QFrame#tourLog QLabel{color:%(ink)s;font-size:14px;font-weight:600;background:transparent}
            QFrame#tourLog QScrollArea,QWidget#tourLogList{background:transparent;border:none}
            QFrame#tourLog QPushButton{padding:0 10px;text-align:left;background:%(bg)s;color:#e3eaf0;font:13px 'Segoe UI';border-radius:5px;border:1px solid transparent}
            QFrame#tourLog QPushButton[active="true"]{font-weight:bold;background:%(card)s;color:%(ink)s;border-color:%(ink)s}
            QFrame#tourLog QPushButton:hover{background:%(card)s;border-color:%(muted)s}
            QFrame#tourLog QPushButton:focus{border-color:white}
            QFrame#tourLog QScrollBar:vertical{background:%(bg)s;width:10px;margin:0;border:none;border-radius:4px}
            QFrame#tourLog QScrollBar::handle:vertical{background:%(ink)s;min-height:26px;border-radius:4px}
            QFrame#tourLog QScrollBar::add-line:vertical,QFrame#tourLog QScrollBar::sub-line:vertical{height:0}
            QFrame#tourLog QScrollBar::add-page:vertical,QFrame#tourLog QScrollBar::sub-page:vertical{background:transparent}
            QFrame#tourLog QPushButton#foldLog{text-align:center;background:transparent;font-size:17px;padding:0}
        """%colors)
        outer=QVBoxLayout(self)
        outer.setContentsMargins(11,7,11,11)
        outer.setSpacing(6)
        top=QHBoxLayout()
        top.addWidget(QLabel(self.name))
        top.addStretch()
        self.counter=QLabel()
        self.counter.setStyleSheet('font-size:11px;letter-spacing:1px')
        top.addWidget(self.counter)
        self.fold=QPushButton('×',objectName='foldLog')
        self.fold.setFixedSize(28,27)
        self.fold.setAccessibleName(translate_ui_phrase('Close')+' · '+self.name)
        self.fold.clicked.connect(self.toggle)
        top.addWidget(self.fold)
        outer.addLayout(top)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        pane=QWidget(objectName='tourLogList')
        self.scroll.setWidget(pane)
        grid=QVBoxLayout(pane)
        grid.setContentsMargins(0,0,0,0)
        grid.setSpacing(4)
        self.buttons=[]
        self.names=[]
        for i,(_,_,heading,_) in enumerate(steps):
            text=tr(heading)
            btn=QPushButton()
            btn.setFixedHeight(35)
            btn.setMinimumWidth(0)
            btn.setSizePolicy(btn.sizePolicy().Policy.Ignored,btn.sizePolicy().Policy.Fixed)
            btn.setToolTip(text)
            btn.setAccessibleName(f'{i+1}. {text}')
            btn.clicked.connect(lambda _,n=i:self.select(n))
            grid.addWidget(btn)
            self.buttons.append(btn)
            self.names.append(text)
        grid.addStretch()
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.verticalScrollBar().setSingleStep(39)
        count=min(7,len(self.buttons))
        self.list_height=sum(b.height() for b in self.buttons[:count])+grid.spacing()*max(0,count-1)
        self.scroll.setMaximumHeight(self.list_height)
        outer.addWidget(self.scroll,1)
        self.hide()

    def select(self,i):
        if not self.host.tour_active:return
        self.expanded=False
        self.jump(i)
        self.layer.next.setFocus()

    def toggle(self):
        self.collapsed=not self.collapsed
        self.place()
        if self.isVisible():self.buttons[self.current].setFocus()
        else:self.trigger.setFocus()

    def key(self,event):
        if not self.isVisible():return False
        key=event.key()
        focus=QApplication.focusWidget()
        if key==Qt.Key.Key_Escape and (self.expanded or focus in self.buttons or focus is self.fold):
            self.toggle()
            return True
        if key in (Qt.Key.Key_Up,Qt.Key.Key_Down):
            n=self.buttons.index(focus) if focus in self.buttons else self.current
            n=(n+(1 if key==Qt.Key.Key_Down else -1))%len(self.buttons)
            self.buttons[n].setFocus()
            self.scroll.ensureWidgetVisible(self.buttons[n],0,0)
            return True
        return False

    def place(self):
        card=self.layer.card.geometry()
        target=self.layer.focus_rect
        current=self.host._slide
        changed=current!=self.current
        self.current=current
        if self.collapsed:
            self.hide()
            return
        self.seen.add(current)
        bounds=self.layer.rect().adjusted(12,12,-12,-12)
        width=min(308,max(246,int(bounds.width()*.22)))
        self.ensurePolished()
        margins=self.layout().contentsMargins()
        preferred=(self.list_height + self.fold.height() + self.layout().spacing()
                   + margins.top() + margins.bottom() + 2*self.frameWidth())
        avoid=[card.adjusted(-9,-9,9,9),target.adjusted(-9,-9,9,9)]
        if self.layer.hint.isVisible():avoid.append(self.layer.hint.geometry().adjusted(-6,-6,6,6))
        # Always offer a scrollable log. A wide spotlight may leave less than
        # four rows above it, or a centred card may need a narrower side rail.
        def fit(obstacles):
            options=[]
            for right in (True,False):
                for size in (width, min(width, bounds.right()-card.right()-9 if right
                                        else card.left()-bounds.left()-9), 190):
                    if size < 190 or size > bounds.width():
                        continue
                    x=bounds.right()-size+1 if right else bounds.left()
                    slots=[(bounds.top(),bounds.bottom()+1)]
                    for rect in obstacles:
                        if x>rect.right() or x+size<=rect.left():continue
                        slots=[(u,v) for a,b in slots for u,v in
                               ((a,min(b,rect.top())),(max(a,rect.bottom()+1),b)) if v>u]
                    for a,b in slots:
                        height=min(preferred,b-a)
                        if height<110:continue
                        y=max(a,min(card.top(),b-height))
                        score=(height>=211,height*size,right)
                        options.append((score,QRect(x,y,size,height)))
            return max(options,key=lambda item:item[0])[1] if options else None

        best=fit(avoid) or fit(avoid[:1])
        if best is None:
            # Very small desktops may have no usable side rail. Keep the
            # header, Skip and forward/back controls outside the log.
            space_above=card.top()-bounds.top()-9
            space_below=bounds.bottom()-card.bottom()-9
            height=min(preferred,max(space_above,space_below))
            if height<110:
                self.hide()
                return
            y=bounds.top() if space_above>=space_below else bounds.bottom()-height+1
            best=QRect(bounds.left(),y,min(width,bounds.width()),height)
        self.compact=best.width()<width or best.height()<preferred
        resize=best!=self.geometry() or self.isHidden()
        if resize:self.setGeometry(best)
        if changed or resize:
            self.counter.setText(f'{current+1:02}  /  {len(self.buttons):02}')
            for i,b in enumerate(self.buttons):
                b.setProperty('active',i==current)
                b.style().unpolish(b)
                b.style().polish(b)
                num='✓' if i in self.seen and i!=current else f'{i+1:02}'
                b.setText(b.fontMetrics().elidedText(num+'    '+self.names[i],Qt.TextElideMode.ElideRight,best.width()-69))
            self.show()
            self.raise_()
            self.scroll.ensureWidgetVisible(self.buttons[current],0,0)

def wire(layer,bar,steps,jump,w,colors):
    layer.logbook=TourLog(layer,bar,steps,jump,w,colors)
