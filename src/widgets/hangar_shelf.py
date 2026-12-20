"""Launcher-owned Character Hangar, shared across registered playthroughs."""
from copy import deepcopy
from PyQt6.QtCore import Qt, QObject, QThreadPool, QRunnable, pyqtSignal, QTimer, QRectF, QEasingCurve, QVariantAnimation
from PyQt6.QtGui import QPixmap,QPainter,QColor,QFont
from PyQt6.QtWidgets import (QApplication,QCheckBox,QComboBox,QFrame,QHBoxLayout,QLabel,QLineEdit,
                              QPushButton,QSizePolicy,QVBoxLayout,QWidget)
from ..core import pilot_hangar_store as store,pilot_transaction as tx
from ..core.pilot_roster import version
from .compact_pilots import portrait
from .pilot_file_ui import import_pilots,export_pilots
from ..core import hangar_copy


class Reply(QObject):
    finished=pyqtSignal(int,object)


class Lookup(QRunnable):
    def __init__(self,result,revision,offset,term):
        super().__init__()
        self.result,self.revision,self.offset,self.term=result,revision,offset,term

    def run(self):
        try:
            rows=store.page(self.offset,3,self.term)
        except Exception:
            rows=None
        self.result.finished.emit(self.revision,rows)


class StoredCard(QPushButton):
    def __init__(self,shelf):
        super().__init__()
        self.shelf=shelf
        self.setMinimumWidth(90)
        self.setMaximumWidth(135)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("i18nIgnore",True)
        self.press=None
        self.row=None
        self.down=False
        self.clicked.connect(self.open_review)

    def bind(self,row):
        self.row=row
        self.press=None
        self.down=False
        self.pic=QPixmap()
        if row:
            if row.portrait:self.pic.loadFromData(row.portrait,'PNG')
            tip=f"{row.name} · {row.origin} · EveJS {row.version}\n{row.ships} ships · {row.items} items · {row.points:,} SP · {row.cents/100:,.2f} ISK\nClick to choose a playthrough or drag to an inventory."
            tip=tip.replace(row.name,hangar_copy.caption(row),1)
            if self.pic.isNull():tip+="\nNo portrait yet. Move to a playthrough, launch the pilot and save a portrait in EVE."
            self.setAccessibleName(tip)
            self.setToolTip(tip)
        self.setVisible(row is not None)
        self.update()

    def contextMenuEvent(self,e):
        if self.row:self.shelf.stored_menu(e.globalPos(),self.row)
        e.accept()

    def open_review(self):
        if not self.row:return
        if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier:
            self.shelf.toggle(self.row)
        else:self.shelf.choose(self.row)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.press=(event.globalPosition().toPoint(),self.row)
            self.down=False
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        if self.press and event.buttons()&Qt.MouseButton.LeftButton:
            point=event.globalPosition().toPoint()
            if (point-self.press[0]).manhattanLength()>=QApplication.startDragDistance():
                self.down=True
                self.setDown(False)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.shelf.rail.drag_at(point,self)
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        self.shelf.rail.stop_scroll()
        press=self.press
        self.press=None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if self.down and event.button()==Qt.MouseButton.LeftButton:
            self.down=False
            self.setDown(False)
            if press and press[1] is self.row and self.row:
                self.shelf.drop(self.row,event.globalPosition().toPoint())
            self.shelf.rail.cool()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self,event):
        if not self.row:return
        r=self.row
        p=QPainter(self)
        try:
            portrait(p,self.rect(),self.pic,r.name,r.cents/100,r.points,self.shelf.rail.view.world.accent,
                     picked=r.slot in self.shelf.marked,focus=self.underMouse() or self.hasFocus(),
                     copy=hangar_copy.caption(r)[len(r.name):].strip(' ·'))
            if r.slot in self.shelf.marked:
                p.fillRect(2,2,18,18,QColor(self.shelf.rail.view.world.accent))
                p.setPen(QColor('#09141e'))
                p.drawText(QRectF(2,2,18,18),Qt.AlignmentFlag.AlignCenter,"✓")
        finally:p.end()


class Shelf(QFrame):
    def __init__(self,rail):
        super().__init__()
        self.rail=rail
        self.clip=None
        self.marked={}
        self.setObjectName('characterShelf')
        self.reply=Reply()
        self.reply.finished.connect(self.receive,Qt.ConnectionType.QueuedConnection)
        self.revision=0
        self.running=False
        self.offset=0
        self.count=0
        self.rows=()
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.read)
        self.animation=QVariantAnimation(self)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.animation.setDuration(190)
        self.animation.valueChanged.connect(lambda t:self.setFixedHeight(round(t)))
        self.setFixedHeight(72)
        bar=QHBoxLayout(self)
        bar.setContentsMargins(11,7,10,7)
        bar.setSpacing(8)
        text=QVBoxLayout()
        text.setSpacing(3)
        self.title=QLabel("Character Hangar")
        self.title.setStyleSheet("font-weight:600;font-size:14px")
        self.search=QLineEdit()
        self.search.setPlaceholderText("Find stored pilots")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedSize(177,26)
        self.search.textChanged.connect(self.filter)
        text.addWidget(self.title)
        text.addWidget(self.search)
        bar.addLayout(text)
        self.prev=QPushButton("‹")
        self.next=QPushButton("›")
        for b,n in ((self.prev,-1),(self.next,1)):
            b.setFixedWidth(27)
            b.setStyleSheet("padding:0px;font-size:18px")
            b.setAccessibleName("Previous stored pilots" if n<0 else "Next stored pilots")
            b.clicked.connect(lambda _,d=n:self.turn(d))
        bar.addWidget(self.prev)
        self.note=QLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Expanding)
        self.note.setStyleSheet("color:#b4c6d5;border:1px dashed #44515d;padding:3px")
        self.note.setWordWrap(True)
        self.note.setText("Looking for stored pilots…")
        bar.addWidget(self.note,1)
        self.cards=[StoredCard(self) for _ in range(3)]
        for card in self.cards:
            bar.addWidget(card,1)
            card.bind(None)
        bar.addStretch()
        bar.addWidget(self.next)
        files=QVBoxLayout()
        files.setSpacing(2)
        self.import_button=QPushButton("Import pilots…")
        self.import_button.clicked.connect(lambda:import_pilots(self))
        rail.view.page.busy_changed.connect(lambda _:self.sync())
        self.deselect=QPushButton("Clear selection")
        self.deselect.clicked.connect(self.unmark)
        for btn in (self.import_button,self.deselect):
            btn.setFixedHeight(25)
            btn.setStyleSheet('padding:1px 9px')
            files.addWidget(btn)
        bar.addLayout(files)
        self.put=QPushButton("Store selected")
        self.put.clicked.connect(self.store_selection)
        self.put.setEnabled(False)
        self.copy=QPushButton("Copy selected")
        self.copy.clicked.connect(lambda:self.store_selection(copying=True))
        self.copy.setEnabled(False)
        buttons=QVBoxLayout()
        buttons.setSpacing(2)
        for btn in (self.copy,self.put):
            btn.setFixedHeight(25)
            btn.setStyleSheet('padding:1px 9px')
            buttons.addWidget(btn)
        bar.addLayout(buttons)
        self.setToolTip("Drop pilots here to store them outside the playthrough. Their markets stay behind.")
        self.tone=''

    def enterEvent(self,e):
        super().enterEvent(e)
        self.expand(True)

    def leaveEvent(self,e):
        super().leaveEvent(e)
        self.expand(False)

    def expand(self,on):
        aim=101 if on else 72
        if self.height()==aim and not self.animation.state().value:return
        if self.animation.state().value and self.animation.endValue()==aim:return
        self.animation.stop()
        w=self.rail.view.host()
        if getattr(w,'_pref_reduced',False) or not w._cfg.get('animations_enabled',True) or w.prefs.value('reduced',False,type=bool):
            self.setFixedHeight(aim)
        else:
            self.animation.setStartValue(self.height())
            self.animation.setEndValue(aim)
            self.animation.start()

    def selected_rows(self,row):
        if row.slot in self.marked:return tuple(self.marked.values())
        return (row,)

    def toggle(self,row):
        if row.slot in self.marked:self.marked.pop(row.slot)
        else:self.marked[row.slot]=row
        self.sync()

    def unmark(self):
        self.marked.clear()
        self.sync()

    def sync(self):
        self.deselect.setText(f"Clear {len(self.marked)} selected" if self.marked else "Clear selection")
        self.deselect.setEnabled(bool(self.marked))
        self.import_button.setEnabled(not self.rail.view.page.busy)
        for card in self.cards:
            card.update()
            if card.row:card.setAccessibleDescription("Selected" if card.row.slot in self.marked else "")
        accent=self.rail.view.world.accent
        if accent!=self.tone:
            self.tone=accent
            self.setStyleSheet('QFrame#characterShelf{background:rgba(14,22,32,220);border:1px solid #394652;border-left:3px solid '+accent+';border-radius:4px}')
        self.put.setEnabled(bool(self.rail.view.selected) and not self.rail.view.page.busy)
        self.copy.setEnabled(self.put.isEnabled())

    def showEvent(self,e):
        super().showEvent(e)
        self.sync()
        self.refresh()

    def hideEvent(self,e):
        self.timer.stop()
        self.animation.stop()
        self.revision+=1
        self.rows=()
        for card in self.cards:card.bind(None)
        super().hideEvent(e)

    def filter(self):
        self.offset=0
        self.refresh()

    def turn(self,amount):
        self.offset=max(0,self.offset+amount*3)
        self.refresh()

    def refresh(self):
        self.revision+=1
        self.rows=()
        for card in self.cards:card.bind(None)
        self.note.show()
        self.note.setText("Checking the Character Hangar…")
        self.timer.start(100)

    def read(self):
        if not self.isVisible() or self.running:return
        self.running=True
        QThreadPool.globalInstance().start(Lookup(self.reply,self.revision,self.offset,self.search.text()))

    def receive(self,rev,result):
        self.running=False
        if not self.isVisible():return
        if rev!=self.revision:
            self.timer.start(80)
            return
        self.rows,self.count=result if result is not None else ((),0)
        if self.offset and self.offset>=self.count:
            self.turn(-1)
            return
        self.title.setText("Character Hangar   /   "+str(self.count))
        self.prev.setEnabled(self.offset>0)
        self.next.setEnabled(self.offset+3<self.count)
        for i,card in enumerate(self.cards):card.bind(self.rows[i] if i<len(self.rows) else None)
        self.note.setVisible(not self.rows)
        self.note.setText("Storage unavailable. Check your launcher data and recovery status." if result is None else
                          "No matching pilots." if self.search.text() else "Drop pilots here to store them outside a playthrough.")
        self.sync()

    def store_selection(self,checked=False,*,copying=False):
        v=self.rail.view
        if not v.safe():return v.sync()
        rows=tuple(p for p in v.rows if p.identity in v.selected)
        if rows:self.review(v.source(),rows,True,copying)

    def drop(self,row,pt):
        if row not in self.rows:return
        if self.rail.home.rect().contains(self.rail.home.mapFromGlobal(pt)):
            entry=self.rail.view.source()
        else:
            other=self.rail.hover_at(pt)
            if not other or other is self:return
            entry=other.entry
        if entry:self.review(entry,self.selected_rows(row),False)

    def choose(self,row):
        from ..ui.world_dialog import Panel,label
        v=self.rail.view
        if row not in self.rows or v.page.busy:return
        from .settings_actions import summary
        rows=self.selected_rows(row)
        dialog=Panel(v.host(),row.name if len(rows)==1 else f"{len(rows)} selected pilots",'CHARACTER HANGAR')
        summary(dialog,[f"{r.name} · {r.version} · {r.cents/100:,.2f} ISK · {r.points:,} SP · {r.ships} ships · {r.items} items" for r in rows])
        dialog.box.addWidget(label("Choose the playthrough to receive this pilot. The launcher checks compatibility before asking for confirmation."))
        picker=QComboBox()
        for entry in v.worlds:picker.addItem(v.describe(entry),entry['id'])
        from ..core.edition_saves import living
        if any(living(e["settings"]) for e in v.worlds):
            dialog.box.addWidget(label("Living Universe accepts new templates only. Use the same login and a free pilot ID. Market orders stay in the original playthrough."))
        picker.setCurrentIndex(max(0,picker.findData(v.active)))
        dialog.box.addWidget(picker)
        go=dialog.finish("Review move")
        go.setEnabled(bool(v.worlds))
        accepted=dialog.exec()
        key=picker.currentData()
        dialog.deleteLater()
        selected=next((x for x in v.worlds if x['id']==key),None)
        if accepted and selected and row in self.rows:self.review(selected,rows,False)

    def review(self,entry,pilots,storing,copying=False):
        from ..ui.world_dialog import Panel,label,run,Message,active,with_paused_readers
        v=self.rail.view
        w=v.host()
        cfg,selected=active(w)
        entries=deepcopy(cfg['installation_profiles'])
        bound=next((e for e in entries if e['id']==entry['id']),None)
        if entry!=bound or v.page.busy or not v.isVisible():return
        if not storing and len({p.char_id for p in pilots})!=len(pilots):
            return Message.warning(w,"Duplicate pilots","Only one copy of each pilot can join a playthrough. Ctrl-click extra copies to deselect them.")
        s=entry['settings']
        if version(entry) not in tx.VERSIONS or (s.get('runtime_backend')=='docker_compose' and s.get('docker_control_policy')!='managed'):
            return Message.warning(w,'Move unavailable','Choose a supported Native or managed Docker installation. Check the EveJS version.')
        def unchanged():
            now,e=active(w)
            return e==selected and entries==now['installation_profiles'] and v.isVisible() and not w._close_in_progress
        def start(approval=None):
            def work(progress):
                if copying:
                    from ..core.copy_modes import exact
                    return with_paused_readers((bound,),lambda emit:exact(
                        bound,pilots,approved=approval,progress=emit),progress)
                return with_paused_readers((bound,),lambda emit:store.process(
                    bound,pilots,storing=storing,approved=approval,progress=emit),progress)
            def finished(job):
                if job.error:
                    if not storing and not copying and approval is None and len(pilots)>1 and not tx.recovery_required():
                        failed=[p for p in pilots if job.error.startswith(p.name+" · EveJS ")]
                        if len(failed)==1:
                            others=tuple(p for p in pilots if p.slot!=failed[0].slot)
                            panel=Panel(w,"Pilot blocked",entry["name"])
                            panel.box.addWidget(label(job.error))
                            panel.box.addWidget(label("This pilot will stay in the Hangar. Nothing has moved. You can check the remaining pilots separately."))
                            from .settings_actions import summary
                            summary(panel,["Still to check"]+[r.name for r in others])
                            panel.finish("Review remaining pilots")
                            retry=panel.exec()
                            panel.deleteLater()
                            if retry and unchanged():self.review(entry,others,False)
                            return
                    self.rail.say(job.error.splitlines()[0])
                    message=job.error
                    if tx.pending():message+='\nKeep this playthrough stopped and restart the launcher for recovery.'
                    return Message.warning(w,'Copy stopped' if copying else 'Move stopped',message)
                if approval is not None:
                    if copying:
                        self.show_latest()
                        amount=len(job.result)
                        message=("Created one Hangar copy." if amount==1 else f"Created {amount} Hangar copies.")
                        return Message.information(w,'Hangar updated',message+" The original pilots and their Market are unchanged.")
                    if not storing:self.unmark()
                    v.page._last_backup=job.result
                    v.page.backup_button.show()
                    v.clear_selection()
                    self.rail.reload()
                    self.refresh()
                    return Message.information(w,'Hangar updated',('Stored in the Character Hangar.' if storing else 'Restored to '+entry['name']+'.')+'\nBackup saved in\n'+str(job.result))
                if not unchanged():return Message.warning(w,'Selection changed','Review this move again.')
                name=entry['name']
                title=("Create copy" if len(pilots)==1 else "Create copies") if copying else ("Store pilots" if storing else "Restore pilot" if len(pilots)==1 else "Restore pilots")
                dlg=Panel(w,title,name+"  →  Character Hangar" if storing else "Character Hangar  →  "+name)
                lines=[f"{d['name']}    ·    {d['items']} items    ·    {d['skill_points']:,} SP    ·    {d['wallet_cents']/100:,.2f} ISK" for d in job.result.details]
                from .pilot_editor import order_lines
                warnings=order_lines(job.result.details,lines)
                if len(lines)>5:
                    from PyQt6.QtWidgets import QPlainTextEdit
                    box=QPlainTextEdit()
                    box.setReadOnly(True)
                    box.setPlainText('\n'.join(lines))
                    box.setFixedHeight(145)
                else:box=label('\n'.join(lines))
                dlg.box.addWidget(box)
                if copying:
                    dlg.box.addWidget(label("Exact copy keeps the originals here and saves their personal assets, skills, wallet and open orders in the Hangar. Each playthrough can hold only one of each pilot."))
                    dlg.finish(title)
                    approved=dlg.exec()
                else:
                    if any(d.get("orders") for d in job.result.details):
                        dlg.box.addWidget(label("The launcher will back up both databases and add the reviewed orders to this Market. Originals stay in their own playthrough."))
                    else:
                        dlg.box.addWidget(label("The launcher will back up the playthrough. Personal assets and skills travel with each pilot. The Market, login accounts and mods stay in place."))
                    if warnings:
                        from PyQt6.QtWidgets import QPlainTextEdit
                        warning=QPlainTextEdit()
                        warning.setStyleSheet("color:#ffc679;background:#271c14;border:1px solid #805b34;padding:5px")
                        warning.setReadOnly(True)
                        warning.setPlainText("Cannot be copied"+chr(10)+chr(10).join(warnings))
                        warning.setFixedHeight(100)
                        dlg.box.addWidget(warning)
                    if storing:dlg.box.addWidget(label("Stored pilots live in your local launcher data. Keep that folder if you reinstall."))
                    consent=QCheckBox("Remove from "+(name.replace('&','&&') if storing else 'Character Hangar')+" after verification")
                    dlg.box.addWidget(consent)
                    go=dlg.finish("Continue without these orders" if warnings else title)
                    go.setEnabled(False)
                    consent.toggled.connect(go.setEnabled)
                    approved=dlg.exec() and consent.isChecked()
                dlg.deleteLater()
                if approved and unchanged():start(job.result)
            run(w,work,finished)
        start()

    def show_latest(self,selection=()):
        self.marked={r.slot:r for r in selection}
        self.sync()
        self.search.clear()
        self.filter()
        self.expand(True)

    def stored_menu(self,pos,row):
        from PyQt6.QtWidgets import QMenu
        from ..ui.world_dialog import run,Message
        v=self.rail.view
        if row not in self.rows or v.page.busy:return
        m=QMenu(self)
        m.addAction(hangar_copy.caption(row).replace('&','&&')).setEnabled(False)
        m.addSeparator()
        clone=m.addAction("Create copy")
        rows=self.selected_rows(row)
        export=m.addAction("Export pilot…" if len(rows)==1 else f"Export {len(rows)} pilots…")
        choose=m.addAction("Details and restore…")
        selected=m.exec(pos)
        m.deleteLater()
        if row not in self.rows or v.page.busy or not v.isVisible():return
        if selected is export:return export_pilots(self,rows)
        if selected is choose:return self.choose(row)
        if selected is clone:
            from .pilot_editor import choose
            return choose(self,None,rows)

    def menu(self,pos,entry,row,*,tile=None,peer=None):
        from PyQt6.QtWidgets import QMenu
        from . import settings_actions
        from ..ui.world_dialog import review
        v=self.rail.view
        token=self.rail.token
        if v.page.busy or not v.isVisible() or not entry:return
        def targets():
            if tile is not None:
                if v.pilot(tile) is not row:return ()
                if row.identity in v.selected:return tuple(x for x in v.rows if x.identity in v.selected)
            else:
                roster=self.rail.rosters.get(peer.anchor) or ()
                if peer not in self.rail.buttons or row not in roster:return ()
                if self.rail.picked(peer,row):return tuple(x for x in roster if self.rail.picked(peer,x))
            return (row,)
        rows=targets()
        if not rows:return
        count=len(rows)
        suffix=f" ({count})" if count>1 else ""
        m=QMenu(self)
        m.addAction(row.name.replace('&','&&')).setEnabled(False)
        if tile is not None:
            inspect=m.addAction("Inspect pilot")
            star=m.addAction("Remove favorite" if tile.star.isChecked() else "Add favorite")
            star.setEnabled(tile.star.isEnabled())
        m.addSeparator()
        copy=m.addAction("Create copy" if count==1 else f"Create {count} copies")
        export=m.addAction("Export pilot…" if count==1 else f"Export {count} pilots…")
        store_action=m.addAction("Store in Character Hangar"+suffix+"…")
        move=m.addMenu("Move to"+suffix)
        options={move.addAction(e['name'].replace('&','&&')):e for e in v.worlds if e['id']!=entry['id']}
        move.setEnabled(bool(options))
        m.addSeparator()
        capture=m.addAction("Copy character settings…")
        paste=m.addAction("Paste copied settings to all"+suffix+"…" if count>1 else "Paste copied character settings…")
        paste.setEnabled(self.clip is not None)
        if self.clip:m.addAction(("From "+self.clip.name).replace('&','&&')).setEnabled(False)
        action=m.exec(pos)
        m.deleteLater()
        if action is None or token is not self.rail.token or v.page.busy or not v.isVisible() or targets()!=rows:return
        if tile is not None:
            if action is inspect:return v.inspect(tile)
            if action is star:return v.favorite(tile)
        if action is copy:
            from .pilot_editor import choose
            return choose(self,entry,rows)
        if action is store_action:return self.review(entry,rows,True)
        if action is export:return export_pilots(self,rows,entry)
        if action is capture:return settings_actions.capture(self,entry,row)
        if action is paste:return settings_actions.paste(self,entry,rows)
        if action in options:
            target=options[action]
            issue=self.rail.problem(entry,target)
            if issue:return self.rail.say(issue)
            review(v,rows,target,source=entry)
