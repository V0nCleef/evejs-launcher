"""Low-cost artwork strips and a restrained flight pass over the Home window."""
from pathlib import Path
import math,time
import harbour
from PyQt6.QtCore import QEvent,QPointF,QRectF,QTimer,Qt
from PyQt6.QtGui import QPainter,QLinearGradient,QColor,QPixmap,QPen,QPainterPath
from PyQt6.QtWidgets import QWidget,QPushButton,QFrame,QLabel,QHBoxLayout
from src.widgets.page_header import PageHeader
from orbit_i18n import tr

class Sky(QWidget):
    def __init__(self,parent,owner,hero=False):
        super().__init__(parent)
        self.w=owner;self.hero=hero
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.watch=QTimer(self,interval=33)
        self.watch.timeout.connect(self.repaint_sky)
        self.t0=time.monotonic()
        parent.installEventFilter(self)
        self.setGeometry(parent.rect());self.lower()
    def eventFilter(self,obj,e):
        if e.type()==QEvent.Type.Resize:self.setGeometry(obj.rect())
        return False
    def repaint_sky(self):
        f=self.w.deck
        band=f.strip_y if f.lab else f.rail
        self.update(0,0,self.width(),int(band)+1)
    def tick(self):
        film = getattr(self.w.deck, "film", None)
        if self.hero and not (film and film.name) and self.w.isActiveWindow() and self.isVisible() and not getattr(self.w,'_pref_reduced',False) and not self.w.isMinimized():
            self.watch.start()
        else:self.watch.stop()
        self.update()
    def showEvent(self,e):self.tick()
    def hideEvent(self,e):self.watch.stop()
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f=self.w.deck
        t=(time.monotonic()-self.t0) if self.watch.isActive() else 0
        W,H=self.width(),self.height()
        if W<20 or H<10:return
        if not self.hero:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            src=f.art
            if src.isNull():return
            scale=max(W/src.width(),H/src.height())
            w,h=W/scale,H/scale
            p.drawPixmap(QRectF(0,0,W,H),src,QRectF((src.width()-w)*.695,(src.height()-h)*.445,w,h))
            mask=QLinearGradient(0,0,W,0)
            for x,a in [(0,240),(.21,226),(.54,124),(.85,149),(1,222)]:
                c=QColor(f.palette_data[1]);c.setAlpha(a);mask.setColorAt(x,c)
            p.fillRect(self.rect(),mask)
            p.setPen(QPen(QColor(self.w.orbit_accent),2));p.drawLine(1,8,1,H-9)
            p.setPen(QPen(QColor(192,225,249,45),1));p.drawLine(0,H-1,W,H-1)
            return
        if not t:return
        band=getattr(f,'strip_y',int(H*.64)) if f.lab else f.rail
        p.setClipRect(0,0,W,round(band))
        for i in range(40):
            x=(W*(i*.618033+.012)+t*(.9+i%3))%W
            y=(i*427%331)/331*band
            val=int(60+56*math.sin(t*(.4+i%4*.11)+i*21))
            p.setPen(QPen(QColor(210,233,251,val),1.45 if i%7 else 2))
            p.drawPoint(QPointF(x,y))
        # Advance smoothly between the deck's low-frequency background checks.
        dt=min(1.,max(0.,time.monotonic()-f.stamp)) if f.animate.isActive() else 0.
        elapsed=24-f.next_change+f.elapsed+dt
        harbour.traffic(p,QRectF(0,0,W,band),f.race,f.station_view,f.still_index,elapsed)

def mount(w):
    w.skies=[Sky(w.deck,w,True)]
    for h in w._stack.findChildren(PageHeader):
        if w._home_page.isAncestorOf(h):continue
        h.layout().setContentsMargins(17,7,12,8)
        h.setStyleSheet('QLabel {background:transparent;}')
        h.title_label.setStyleSheet('background:transparent; color:#f2f7ff; font-size:24px; font-weight:600;letter-spacing:1px;')
        h.subtitle_label.setStyleSheet('background:transparent; color:#ced9e6; font-size:12px;')
        h.eyebrow_label.setStyleSheet('font-size:10px;font-weight:600;letter-spacing:2px;')
        w.skies.append(Sky(h,w))
    # Give the mod manifest back its vertical room. Existing primary buttons and shortcuts stay in place.
    page=w._mods_page
    box=page.manifest_panel.layout()
    scripts=page.startup_scripts
    tab=QPushButton('Startup scripts   ▸')
    tab.setCheckable(True)
    tab.setMinimumHeight(30)
    tab.setToolTip('Expand to manage your startup scripts')
    tab.setProperty('class','signalSecondary')
    row=QHBoxLayout()
    row.addWidget(tab,1)
    w.script_add_button=QPushButton("+ Add script")
    w.script_add_button.setProperty("class","signalPrimary")
    w.script_add_button.setMinimumHeight(32)
    w.script_add_button.setCursor(Qt.CursorShape.PointingHandCursor)
    w.script_add_button.setToolTip("Choose a .bat file" if __import__('os').name=='nt' else "Choose a .sh file")
    row.addWidget(w.script_add_button)
    if w.lab_mode:
        demo=w.effects_demo=QPushButton("Replay removal && warp")
        demo.setToolTip("Preview both effects using one sample row. Files stay untouched.")
        demo.setMinimumHeight(30)
        row.addWidget(demo)
        preview=w.rehearse_button=QPushButton("Rehearse mod update")
        preview.setMinimumHeight(30)
        row.addWidget(preview)
        from updates import rehearsal
        preview.clicked.connect(lambda:rehearsal(w,True))
        box.insertLayout(box.indexOf(scripts),row)
        restore=w.effects_timer=QTimer(demo,interval=1550,singleShot=True)
        def reset():
            page.refresh_mods()
            demo.setEnabled(True)
        def replay():
            from dataclasses import replace
            if restore.isActive() or not page._rows:return
            page._scroll.verticalScrollBar().setValue(0)
            inventory=page._inventory
            if len(inventory.mods)<2 or inventory.root!=page._evejs_root:return
            demo.setEnabled(False)
            restore.start()
            page.show_inventory(replace(inventory,mods=inventory.mods[1:]))
        restore.timeout.connect(reset)
        demo.clicked.connect(replay)
    else:
        box.insertLayout(box.indexOf(scripts),row)
        scripts.add_button.hide()
        scripts.title_label.hide()
        def add():
            tab.setChecked(True)
            if scripts.add_button.isEnabled():scripts.add_button.click()
        w.script_add_button.clicked.connect(add)
    def toggle(show):
        scripts.setVisible(show)
        active=sum(r.auto_toggle.isChecked() for r in scripts.rows.values())
        tab.setText(('▾' if show else '▸')+'    '+tr('Startup scripts    ·    {enabled} of {total} on',enabled=active,total=len(scripts.rows)))
        if not w.lab_mode:w.script_add_button.setEnabled(scripts.isEnabled() and scripts.add_button.isEnabled())
    tab.toggled.connect(toggle)
    tab.setChecked(True)
    w.scripts_toggle=tab
    w._script_sync=lambda:toggle(tab.isChecked())
