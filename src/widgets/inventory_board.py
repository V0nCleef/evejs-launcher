"""One inventory per registered playthrough. Drop always opens a detached review."""
from copy import deepcopy
from time import monotonic

from PyQt6.QtCore import (Qt, QObject, QTimer, QSize, QRectF, QEasingCurve, QRunnable,
                          QVariantAnimation, QThreadPool, pyqtSignal)
from PyQt6.QtGui import QPainter, QColor, QFont, QPen, QPixmap, QLinearGradient
from PyQt6.QtWidgets import (QAbstractButton, QApplication, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                             QVBoxLayout, QWidget)

from ..core import pilot_roster as model
from .pilot_surface import tint, line, value, title_line
from .pilot_text import tr


class Result(QObject):
    finished=pyqtSignal(object,object,object)


class Reader(QRunnable):
    def __init__(self,result,token,entry,ids,visible=False):
        self.visible=visible
        super().__init__()
        self.result,self.token,self.entry,self.ids=result,token,deepcopy(entry),ids

    def run(self):
        try:
            from ..core import inventory_read
            from contextlib import nullcontext
            from pathlib import Path
            from ..core.mod_lifecycle_lock import docker_offline_export
            s=self.entry['settings']
            with (docker_offline_export(Path(s['evejs_root'])) if s.get('runtime_backend')=='docker_compose' else nullcontext()):
                if self.visible:rows=inventory_read.visible_portraits(self.entry,self.ids)
                else:rows=inventory_read.load(self.entry) if self.ids is None else inventory_read.load_photos(self.entry,self.ids)
        except Exception:
            rows=None
        self.result.finished.emit(self.token,(self.entry["id"],self.ids),rows)


def action(title,fn):
    item=QPushButton(title)
    item.setProperty("i18nIgnore",True)
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    item.clicked.connect(lambda _:fn())
    return item


class Inventory(QAbstractButton):
    """The entire visible body is a drop target. A header click pins that inventory."""
    def __init__(self,rail,i,entry):
        super().__init__(rail.strip)
        self.rail,self.i,self.entry=rail,i,entry
        self.anchor=entry['id']
        self.title=model.heading(entry)
        self.subtitle=rail.view.describe(entry).rsplit('  ·  ',1)[-1:]
        self.setAccessibleName(self.title)
        self.setToolTip(self.title)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(210)
        self.issue=''
        self.heat=0.
        self.open=False
        self.offset=0
        self.cards=[]
        self.press=None
        self.drag=False
        self.blend=QVariantAnimation(self)
        self.blend.setDuration(210)
        self.blend.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.blend.valueChanged.connect(self.present)
        self.clicked.connect(lambda:rail.activate(self))
        self.present(0.)

    def page_size(self):
        return 2*max(2,min(9,(self.width()-20)//117))

    def visible_rows(self):
        rows=self.rail.rosters.get(self.anchor) or ()
        return rows[self.offset:self.offset+self.page_size()]

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if event.oldSize().width()!=self.width():
            self.cards.clear()
            self.rail.request()

    def present(self,t):
        self.heat=float(t)
        self.setFixedHeight(56+round(self.heat*166))
        self.update()

    def expand(self,state):
        if self.open==state:return
        self.open=state
        self.blend.stop()
        w=self.rail.view.host()
        prefs=getattr(w,"prefs",None)
        reduced=bool(getattr(w,'_pref_reduced',False) or not w._cfg.get('animations_enabled',True))
        if prefs is not None:
            reduced |= str(prefs.value("reduced",False)).lower() in ("true","1","on")
            reduced |= str(prefs.value("lyra/motion",True)).lower() in ("false","0","off")
        if reduced:
            self.present(float(state))
        else:
            self.blend.setStartValue(self.heat)
            self.blend.setEndValue(float(state))
            self.blend.start()
        if state:self.rail.request()

    def enterEvent(self,e):
        super().enterEvent(e)
        if self.rail.carried is None:self.rail.focused(self)

    def leaveEvent(self,e):
        super().leaveEvent(e)
        self.rail.cool()

    def focusInEvent(self,e):
        super().focusInEvent(e)
        self.rail.focused(self)
        self.rail.ensureWidgetVisible(self,0,2)

    def keyPressEvent(self,e):
        if e.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter):
            self.click()
        elif e.key() in (Qt.Key.Key_PageDown,Qt.Key.Key_PageUp):
            self.turn(1 if e.key()==Qt.Key.Key_PageDown else -1)
        else:super().keyPressEvent(e)

    def turn(self,delta):
        n=len(self.rail.rosters.get(self.anchor) or ())
        page=self.page_size()
        self.offset=max(0,min(max(0,(n-1)//page)*page,self.offset+delta*page))
        self.cards.clear()
        self.rail.request()
        self.update()

    def contextMenuEvent(self,e):
        for rect,row in self.cards:
            if rect.contains(e.pos().toPointF()):
                self.rail.shelf.menu(e.globalPos(),self.entry,row,peer=self)
                e.accept()
                return
        super().contextMenuEvent(e)

    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton:
            pt=e.position()
            if pt.y()<54 and pt.x()>=self.width()-62 and len(self.rail.rosters.get(self.anchor) or ())>self.page_size():
                self.turn(1 if pt.x()>=self.width()-31 else -1)
                e.accept()
                return
            for r,row in self.cards:
                if r.contains(pt) and self.heat>.95 and row.account and not self.rail.view.selected:
                    self.press=(e.globalPosition().toPoint(),row,self.rail.token)
                    e.accept()
                    return
        super().mousePressEvent(e)

    def mouseMoveEvent(self,e):
        if self.press and e.buttons() & Qt.MouseButton.LeftButton:
            pt=e.globalPosition().toPoint()
            if (pt-self.press[0]).manhattanLength()>=QApplication.startDragDistance():
                self.drag=True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.rail.carried=self
                self.rail.drag_at(pt,self)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self,e):
        if self.press:
            self.rail.stop_scroll()
            _,row,token=self.press
            self.press=None
            self.rail.carried=None
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            drag,self.drag=self.drag,False
            if token is self.rail.token and e.button()==Qt.MouseButton.LeftButton:
                if drag:self.rail.reverse(self,row,e.globalPosition().toPoint())
                elif e.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    self.rail.toggle_peer(self,row)
                else:self.rail.activate(self)
            self.rail.cool()
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def paintEvent(self,event):
        v=self.rail.view
        p=QPainter(self)
        try:
            p.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform|QPainter.RenderHint.Antialiasing)
            color='#ff9083' if self.issue else v.world.accent
            w=self.width()
            active=self.anchor==v.destination.currentData()
            p.setBrush(QColor(13,21,28,234))
            p.setPen(QPen(tint(color,239 if active or self.hasFocus() else int(63+90*self.heat)),1.2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),5,5)
            p.fillRect(2,2,3,51,tint(color,222 if self.open or active else 96))
            rows=self.rail.rosters.get(self.anchor)
            n=len(rows or ())
            more=n>self.page_size()
            title_line(p,self.title,QRectF(13,5,w-24,24),15,QColor(color))
            edge=w-(60 if more else 9)
            sub='   ·   '.join(self.subtitle)
            if rows is not None:sub+=f'   ·   {n} '+('pilot' if n==1 else 'pilots')
            line(p,sub,QRectF(13,28,edge-105,20),12,QColor('#b2c2d0'))
            tag='Blocked' if self.issue else ('Review move' if v.selected else ('Selected' if active else 'Drop here'))
            line(p,tag,QRectF(edge-90,28,90,20),12,QColor(color),QFont.Weight.DemiBold,True)
            if more:line(p,'‹     ›',QRectF(w-59,24,44,26),18,QColor(color),QFont.Weight.Bold,True)
            self.cards.clear()
            if self.heat<.01:return
            p.setOpacity(self.heat)
            if not rows:
                note=('Loading pilots…' if self.anchor not in self.rail.rosters else
                      'Roster unavailable. Check setup and stop the services.' if rows is None else
                      'No visible pilots. Drop here to review a move.')
                p.setPen(QColor('#b7c7d4'))
                p.drawText(QRectF(15,63,w-30,130),Qt.AlignmentFlag.AlignCenter|Qt.TextFlag.TextWordWrap,note)
                return
            cols=self.page_size()//2
            width=(w-20)/cols
            for i,row in enumerate(self.visible_rows()):
                x=12+(i%cols)*width
                y=58+(i//cols)*78
                r=QRectF(x,y,width-6,73)
                self.cards.append((r,row))
                from .compact_pilots import portrait
                pix=self.rail.images.get((self.anchor,row.char_id))
                portrait(p,r,pix,row.name,row.isk,row.points,color,picked=self.rail.picked(self,row))
        finally:p.end()


class Inventories(QScrollArea):
    """The selected installation stays on the left. Other inventories share the right column."""
    def __init__(self,view):
        super().__init__(view)
        self.view=view
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.strip=QWidget()
        self.list=QVBoxLayout(self.strip)
        self.list.setContentsMargins(0,0,3,0)
        self.list.setSpacing(6)
        self.list.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.setWidget(self.strip)
        for obj in (self.strip,self.viewport()):
            obj.setAutoFillBackground(False)
        self.buttons=[]
        self.rosters={}
        self.images={}
        self.carried=None
        self.edge=QTimer(self)
        self.edge.setTimerType(Qt.TimerType.PreciseTimer)
        self.edge.setInterval(24)
        self.edge.timeout.connect(self.scroll_step)
        self.edge_source=None
        self.edge_speed=0
        self.token=object()
        self.seen=None
        self.loading=None
        self.pinned=None
        self.result=Result()
        self.result.finished.connect(self.received,Qt.ConnectionType.QueuedConnection)
        self.delay=QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.pump)
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda:self.focused(self.pinned))
        self.back=action("‹  Inventories",lambda:None)
        self.manage=action("Playthrough Manager",lambda:view.host()._installation_bar.manage())
        self.add=action("+  Add playthrough",lambda:view.host()._installation_bar.add())
        self.refresh=action("Refresh",self.reload)
        self.hint=QLabel()
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.blank=QLabel()
        self.blank.setParent(self.strip)
        self.blank.hide()
        self.blank.setWordWrap(True)
        self.blank.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.blank.setStyleSheet("padding:24px;color:#c1cbd4;border:1px dashed #46515b")
        self.blank.setMinimumHeight(155)

    def install(self,outer,split,left,right):
        self.home=left
        self.split=split
        split.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Ignored)
        split.setMinimumHeight(232)
        self.current_label=QLabel()
        self.others_label=QLabel()
        for heading in (self.current_label,self.others_label):
            heading.setTextFormat(Qt.TextFormat.PlainText)
            heading.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
            heading.setFixedHeight(23)
            heading.setProperty('i18nIgnore',True)
        left.layout().insertWidget(0,self.current_label)
        self.frame_color=None
        self.update_frame()
        self.stack=QStackedWidget()
        self.stack.setMinimumWidth(300)
        right.setParent(None)
        other_panel=QWidget()
        other_layout=QVBoxLayout(other_panel)
        other_layout.setContentsMargins(0,0,0,0)
        other_layout.setSpacing(5)
        other_layout.addWidget(self.others_label)
        other_layout.addWidget(self.stack,1)
        split.addWidget(other_panel)
        self.stack.addWidget(self)
        self.stack.addWidget(right)
        right.layout().insertWidget(0,self.back)
        row=QHBoxLayout()
        row.addWidget(self.hint,1)
        for item in (self.refresh,self.manage,self.add):row.addWidget(item)
        outer.insertLayout(1,row)
        from .hangar_shelf import Shelf
        self.shelf=Shelf(self)
        outer.addWidget(self.shelf)
        from PyQt6.QtCore import QEvent
        self.resize_type=QEvent.Type.Resize
        self.view.page.installEventFilter(self)
        self.home.installEventFilter(self)
        self.shelf.installEventFilter(self)
        self.backup_observed=False
        self.translate()

    def eventFilter(self,obj,event):
        from PyQt6.QtCore import QEvent
        if event.type()==getattr(self,'resize_type',None) or event.type() in (QEvent.Type.Show,QEvent.Type.Hide):
            self.fit_height()
        return super().eventFilter(obj,event)

    def fit_height(self):
        v=self.view
        if not v.isVisible():return
        if v.page.sections.currentWidget() is not v:return
        if not self.backup_observed:
            self.backup_observed=True
            v.page.backup_button.installEventFilter(self)
        backup=43 if v.page.backup_button.isVisible() else 0
        tab_height=max(552,v.page.height()-54-backup)
        v.page.sections.setFixedHeight(tab_height)
        available=tab_height-v.world.height()-self.shelf.height()-102
        self.split.setFixedHeight(max(204,available))
        # Do not destroy the held card as the pointer crosses the expanding shelf.
        cols=max(3,min(9,(self.home.width()-18)//117))
        space=tab_height-v.world.height()-101-102-100-self.current_label.height()-self.home.layout().spacing()
        rows=max(1,min(4,(space+5)//82))
        h=min(122,max(78,(space+5)//rows-5))
        if (v.columns,v.SIZE,v.tile_height)!=(cols,cols*rows,h):
            v.columns,v.SIZE,v.tile_height=cols,cols*rows,h
            QTimer.singleShot(0,v.render)

    def picked(self,b,row):
        return getattr(self,'peer_selection',None)==b.anchor and row.char_id in self.peer_ids

    def update_frame(self):
        color=self.view.world.accent
        if color==self.frame_color:return
        self.frame_color=color
        for heading in (self.current_label,self.others_label):
            heading.setStyleSheet("font-size:14px;font-weight:600;background:transparent;color:"+color)
        self.home.setStyleSheet("QWidget#activeInventory { background:rgba(13,21,28,207);border:1px solid "+color+";border-radius:5px }")

    def headings(self):
        from ..ui.save_lessons import phrase
        entry=self.view.source()
        name=model.clean(entry['name']) if entry else '—'
        current=phrase('current_world')+'  ·  '+name
        self.current_label.setText(current)
        self.current_label.setToolTip(current)
        self.others_label.setText(phrase('other_worlds'))
        self.blank.setText(phrase('no_others'))

    def translate(self):
        self.headings()
        self.say(tr('help'))

    def say(self,msg):
        self.hint.setText(msg)
        self.hint.setToolTip(msg)

    def show_sheet(self,on):
        self.others_label.setVisible(not on)
        self.stack.setCurrentIndex(int(on))

    def invalidate(self):
        self.stop_scroll()
        self.token=object()
        self.seen=None
        self.peer_selection=None
        self.peer_ids=set()
        self.carried=None
        self.delay.stop()
        self.timer.stop()
        self.rosters.clear()
        self.images.clear()
        self.view.photos.clear()
        for tile in self.view.tiles.values():
            tile.photo=None
            tile.update()
        for b in self.buttons:
            b.cards.clear()
            b.press=None
            b.drag=False
            b.offset=0
            b.update()

    def invalidate_if_needed(self):
        if self.seen!=self.view.captured:
            self.invalidate()
            self.seen=self.view.captured

    def reload(self):
        if not self.view.page.busy:
            self.invalidate()
            self.view.sync()
            self.shelf.refresh()
            self.request()

    def rebuild(self):
        self.headings()
        self.invalidate()
        self.fit_height()
        while self.list.count():
            item=self.list.takeAt(0).widget()
            item.hide()
            if item is not self.blank:
                item.blend.stop()
                item.deleteLater()
        self.buttons.clear()
        v=self.view
        entries={e['id']:e for e in v.worlds}
        for i in range(1,v.destination.count()):
            b=Inventory(self,i,entries[v.destination.itemData(i)])
            self.buttons.append(b)
            self.list.addWidget(b)
        if not self.buttons:
            self.list.addWidget(self.blank)
            self.blank.show()
        self.pinned=next((x for x in self.buttons if x.anchor==v.destination.currentData()),
                         self.buttons[0] if self.buttons else None)
        self.focused(self.pinned)
        if self.pinned is not None and v.destination.currentIndex()==0:
            v.destination.setCurrentIndex(self.pinned.i)
        self.update_selection()
        self.request()

    def retry_photos(self):
        v=self.view
        if not v.isVisible() or v.page.busy or self.loading is not None or not v.valid:return
        if monotonic()<getattr(self,'next_photo_check',0):return
        self.next_photo_check=monotonic()+8
        visible={(v.active,t.row.char_id) for t in v.tiles.values()}
        for b in self.buttons:
            if b.open:visible.update((b.anchor,p.char_id) for p in b.visible_rows())
        missing=[key for key in visible if key in self.images and self.images[key] is None]
        if missing:
            for key in missing:self.images.pop(key,None)
            self.request()

    def request(self):
        if self.view.isVisible() and self.loading is None:
            self.delay.start(35)

    def pump(self):
        v=self.view
        if not v.isVisible() or self.loading is not None or v.page.busy or v.host()._close_in_progress:
            return
        def read(entry,ids=None):
            self.loading=self.token
            QThreadPool.globalInstance().start(Reader(self.result,self.token,entry,ids,
                  visible=bool(ids and entry==v.source() and v.safe())))
        if v.valid and v.source():
            for pilot in v.rows:
                if pilot.identity in v.tiles and self.images.get((v.active,pilot.char_id)) is not None:
                    tile=v.tiles[pilot.identity]
                    tile.photo=self.images[v.active,pilot.char_id]
                    tile.update()
            missing=tuple(p.char_id for p in v.rows if p.identity in v.tiles
                          and (v.active,p.char_id) not in self.images)
            if missing:
                return read(v.source(),missing)
        for b in self.buttons:
            if not b.open:continue
            if b.anchor not in self.rosters:
                return read(b.entry)
            missing=tuple(p.char_id for p in b.visible_rows() if (b.anchor,p.char_id) not in self.images)
            if missing:return read(b.entry,missing)

    def received(self,token,key,rows):
        v=self.view
        self.loading=None
        if not v.isVisible() or v.host()._close_in_progress:return
        if self.token is not token:
            self.request()
            return
        if v.page.busy:return
        world,ids=key
        if ids is None:
            self.rosters[world]=rows
        else:
            for cid in ids:
                photo=(rows or {}).get(cid)
                if len(self.images)>=96:
                    self.images.pop(next(iter(self.images)))
                self.images[world,cid]=QPixmap.fromImage(photo) if photo is not None else None
            if world==v.active and v.safe():
                for p in v.rows:
                    if p.char_id in ids and p.identity in v.tiles:
                        tile=v.tiles[p.identity]
                        if self.images.get((world,p.char_id)) is not None:
                            tile.photo=self.images[world,p.char_id]
                            tile.update()
                            if v.inspected is not None and v.inspected.identity==p.identity:
                                v.portrait.setPixmap(tile.photo.scaledToWidth(54,Qt.TransformationMode.SmoothTransformation))
                                v.portrait.setToolTip(p.name)
        for b in self.buttons:
            if b.anchor==world:b.update()
        self.request()

    def focused(self,target):
        self.timer.stop()
        for b in self.buttons:b.expand(b is target)

    def cool(self):
        self.shelf.expand(False)
        self.timer.start(220)

    def stop_scroll(self):
        self.edge.stop()
        self.edge_source=None
        self.edge_speed=0

    def drag_at(self,pt,source):
        port=self.viewport()
        local=port.mapFromGlobal(pt)
        band=min(40,port.height()//5)
        y=local.y()
        distance=min(y,port.height()-1-y)
        bar=self.verticalScrollBar()
        if band and distance<band and port.rect().contains(local) and bar.maximum():
            # A stationary pointer keeps moving the list. Never scroll from a release hit test.
            sign=-1 if y<band else 1
            if source is not self.edge_source or self.edge_speed*sign<=0:
                self.edge_source=source
                self.edge_since=monotonic()+.14
                self.edge_fraction=0.
                self.edge.start()
            self.edge_point=pt
            self.edge_speed=sign*(26+54*(1-distance/band))
            self.timer.stop()
            return
        self.stop_scroll()
        self.hover_at(pt)

    def scroll_step(self):
        from PyQt6 import sip
        source=self.edge_source
        if (source is None or sip.isdeleted(source) or not source.isVisible() or not self.isVisible()
                or not QApplication.mouseButtons()&Qt.MouseButton.LeftButton
                or self.view.page.busy or self.view.host()._close_in_progress
                or QApplication.activeModalWidget() is not None):
            return self.stop_scroll()
        port=self.viewport()
        pt=port.mapFromGlobal(self.edge_point)
        if not port.rect().contains(pt):return self.stop_scroll()
        now=monotonic()
        if now<self.edge_since:return
        self.edge_fraction+=self.edge_speed*min(.05,now-self.edge_since)
        self.edge_since=now
        step=int(self.edge_fraction)
        self.edge_fraction-=step
        bar=self.verticalScrollBar()
        if step:bar.setValue(bar.value()+step)
        if (self.edge_speed>0 and bar.value()==bar.maximum()) or (self.edge_speed<0 and bar.value()==0):
            self.stop_scroll()

    def hover_at(self,pt):
        if self.shelf.isVisible() and self.shelf.rect().contains(self.shelf.mapFromGlobal(pt)):
            self.shelf.expand(True)
            return self.shelf
        self.shelf.expand(False)
        port=self.viewport()
        local=port.mapFromGlobal(pt)
        if port.rect().contains(local):
            for b in self.buttons:
                if b.rect().contains(b.mapFromGlobal(pt)):
                    self.focused(b)
                    return b
        self.cool()
        return None

    def problem(self,left,right):
        if not left or not right or left['id']==right['id']:return tr('same')
        from ..core.pilot_transaction import VERSIONS
        for e in (left,right):
            s=e['settings']
            if s.get('runtime_backend')=='docker_compose' and s.get('docker_control_policy')!='managed':
                return tr('connect')
            ver=model.version(e)
            if ver not in VERSIONS:return f"{e['name']} · EveJS {ver} · "+tr("version")
        if not model.target_current(self.view.host(),left,right):return tr('unavailable')
        return ''

    def toggle_peer(self,b,row):
        if self.view.selected or self.view.page.busy:return
        if self.peer_selection!=b.anchor:
            self.peer_selection=b.anchor
            self.peer_ids=set()
        self.peer_ids.symmetric_difference_update((row.char_id,))
        for other in self.buttons:other.update()

    def update_selection(self):
        if self.view.selected:
            self.peer_selection=None
            self.peer_ids=set()
        self.shelf.sync()
        v=self.view
        self.say(tr('help'))
        for b in self.buttons:
            b.issue=self.problem(v.source(),b.entry) if v.selected else ''
            b.setToolTip(b.issue or b.title)
            b.setAccessibleDescription(b.toolTip())
            b.update()
        for ident,tile in v.tiles.items():
            concern=ident in v.selected and (any(b.issue for b in self.buttons) or any(
                n in ('escrow','wallet','shared','shipMismatch') for n in v.findings.get(ident,())))
            tile.setProperty("attention",bool(concern or tile.initial_warning))
            tile.update()
        v.review.setEnabled(bool(v.selected and self.buttons))
        if v.selected:
            blocked=next((b for b in self.buttons if b.issue and b.anchor==v.destination.currentData()),None)
            if blocked:self.say(blocked.issue)
            elif v.destination.currentData():
                entry=next((b for b in self.buttons if b.anchor==v.destination.currentData()),None)
                if entry:self.say(f"{len(v.selected)} selected   →   {entry.title}    ·    Review before moving")

    def activate(self,b):
        v=self.view
        if b is self.shelf:
            return self.shelf.store_selection()
        if b not in self.buttons or not v.isVisible() or v.page.busy:return
        self.pinned=b
        self.focused(b)
        if v.selected:
            issue=self.problem(v.source(),b.entry)
            if issue:
                self.say(issue)
                return
            if not v.safe():return v.sync()
        v.destination.setCurrentIndex(b.i)
        self.update_selection()
        if v.selected:v.evaluate()

    def reverse(self,b,row,pt):
        v=self.view
        if b not in self.buttons or not v.safe() or v.page.busy or v.selected:return
        if row not in (self.rosters.get(b.anchor) or ()):return
        if self.home.rect().contains(self.home.mapFromGlobal(pt)):
            target=v.source()
        else:
            other=self.hover_at(pt)
            if other is None or other is b:return
            if other is self.shelf:
                return self.shelf.review(b.entry,(row,),True)
            target=other.entry
        issue=self.problem(b.entry,target)
        if issue:return self.say(issue)
        from ..ui.world_dialog import review
        review(v,(row,),target,source=b.entry)


def draw_deck(deck):
    """The same four battlecruisers as the playthrough editor. Keep the centre of the hull visible."""
    from .manager_art import SHIPS
    p=QPainter(deck)
    try:
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w,h=deck.width(),deck.height()
        p.fillRect(deck.rect(),QColor('#090e14'))
        if not deck.photo.isNull():
            width=min(.76*w,h*6.8)
            height=width*deck.photo.height()/deck.photo.width()
            x=.70*w-width/2
            p.drawPixmap(QRectF(x,(h-height)*.50,width,height),deck.photo,QRectF(deck.photo.rect()))
            fade=QLinearGradient(x,0,x+width,0)
            for stop,alpha in ((0,255),(.18,205),(.36,30),(.63,10),(.82,127),(1,255)):
                fade.setColorAt(stop,tint('#090e14',alpha))
            p.fillRect(deck.rect(),fade)
        a=deck.accent
        p.fillRect(0,h-1,w,1,tint(a,77))
        p.fillRect(0,h-2,82,2,QColor(a))
        col=w*.46
        y=(h-89)/2
        from ..ui.save_lessons import phrase
        line(p,phrase('experimental').upper()+'    /    '+deck.race.upper()+'    /    '+SHIPS.get(deck.race,('',))[0].upper(),QRectF(18,y,col,20),12,QColor(a),QFont.Weight.DemiBold)
        title_line(p,deck.title,QRectF(16,y+19,col,42),26,QColor('#f4f6fb'))
        line(p,deck.meta,QRectF(18,y+64,col,23),13,QColor('#c8d2dc'))
    finally:
        p.end()
