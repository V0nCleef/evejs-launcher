"""Orbit categories over the launcher's original Settings form."""
from PyQt6.QtCore import Qt, QEvent, QObject, QPoint, QTimer, QRectF, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QPainter,QColor
from PyQt6.QtWidgets import (QApplication,QWidget,QLabel,QFrame,QGroupBox,QPushButton,
                              QHBoxLayout,QVBoxLayout,QSizePolicy,QFormLayout)
from orbit_i18n import tr
from src.widgets.data_review_text import label as data_label
from wardrobe import color_set
import empires

class ScenePreview(QWidget):
    """Browse faction artwork independently of Home video playback."""
    def __init__(self,w):
        super().__init__()
        self.w=w
        self.setMinimumHeight(285)
        row=QVBoxLayout(self)
        row.setContentsMargins(32,22,32,22)
        row.addStretch()
        self.index=QLabel(objectName='orbitCap')
        self.name=QLabel()
        self.name.setStyleSheet('background:transparent;color:#f5f6f7;font-size:30px;font-weight:600;')
        self.next=QPushButton()
        self.next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next.clicked.connect(self.advance)
        for el in (self.index,self.name,self.next):
            row.addWidget(el,0,Qt.AlignmentFlag.AlignLeft)
        row.addStretch()

    def advance(self):
        with self.w._page_reveal.redraw(self.w._settings_page):
            self.w.deck.next_plate()
            self.sync()

    def sync(self):
        d=self.w.deck
        keys=empires.keys(d.race,d.station_view)
        self.index.setText(f'{d.race.upper()}    /    {d.still_index+1:02} — {len(keys):02}')
        self.name.setText(empires.name(keys[d.still_index]) if keys else d.race)
        self.next.setText(tr('Next background')+'    →')
        self.next.setEnabled(len(keys)>1)
        self.update()

    def showEvent(self,event):
        self.sync()

    def paintEvent(self,event):
        d=self.w.deck
        p=QPainter(self)
        try:
            empires.draw(p,QRectF(self.rect()),d.race,d.station_view,d.still_index,center=.69)
            for n,color in enumerate(empires.PALETTES[d.race]):
                p.fillRect(32+n*42,self.height()-30,38,5,QColor(color))
        finally:p.end()

SECTIONS = (
    ('General','Startup, installation and close behavior'),
    ('Appearance','Faction colors and backgrounds'),
    ('Sound & Lyra','Music, voice and animations'),
    ('Client & pilots','Client paths, launch options and hidden pilots'),
    ('Runtime','Server, Docker and startup scripts'),
    ('Maintenance','Updates and data locations'),
)

def button(row,handler,role):
    b=QPushButton()
    b.setProperty('navRole',role)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    b.setCheckable(True)
    b.clicked.connect(handler)
    row.addWidget(b)
    return b

class SettingsViews(QObject):
    def __init__(self,w):
        super().__init__(w)
        self.w=w
        self.page=p=w._settings_page
        self.route=w.routes[4]
        self.mode='menu' if w.intro_prefs.value('settingsLayout')=='menu' else 'tabs'
        self.active=0
        self.header=QFrame(objectName='settingsHeading')
        self.fly=QFrame(w,objectName='settingsFlyout')
        self.fly.hide()
        for surface in (self.header,self.fly):
            surface.setProperty('ownPalette',True)
            surface.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        head=QVBoxLayout(self.header)
        head.setContentsMargins(18,12,18,0);head.setSpacing(9)
        top=QHBoxLayout();head.addLayout(top)
        captions=QVBoxLayout();top.addLayout(captions)
        captions.setSpacing(3)
        self.kicker=QLabel(objectName='index')
        self.title=QLabel(objectName='section')
        captions.addWidget(self.kicker)
        captions.addWidget(self.title)
        self.description=QLabel(objectName='hint')
        top.addSpacing(15);top.addWidget(self.description,1)
        self.description.setWordWrap(True)
        self.modes=[button(top,lambda _,k=k:self.layout(k),'mode') for k in ('tabs','menu')]
        self.strip=QWidget()
        tabs=QHBoxLayout(self.strip)
        tabs.setContentsMargins(0,0,0,0);tabs.setSpacing(2)
        head.addWidget(self.strip)
        self.head=head
        p.layout().insertWidget(0,self.header)
        p.layout().setSpacing(0)
        flybox=QVBoxLayout(self.fly)
        flybox.setContentsMargins(10,12,10,10);flybox.setSpacing(3)
        self.caption=QLabel(objectName='index')
        self.caption.setContentsMargins(12,2,12,8)
        flybox.addWidget(self.caption)
        self.tab=[];self.items=[]
        for i in range(len(SECTIONS)):
            def select(_,n=i):self.open(n)
            self.tab.append(button(tabs,select,'tab'))
            self.items.append(button(flybox,select,'entry'))
            tabs.setStretch(i,1)
        self.route.installEventFilter(self)
        self.fly.installEventFilter(self)
        self.open_delay=QTimer(self,singleShot=True,interval=180)
        self.open_delay.timeout.connect(self.popup)
        self.close_delay=QTimer(self,singleShot=True,interval=260)
        self.close_delay.timeout.connect(self.dismiss)
        self.slide=QPropertyAnimation(self.fly,b'pos',self)
        self.slide.setDuration(190)
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        w._stack.currentChanged.connect(self.dismiss)
        self._group()
        self.refresh()
        self._apply()

    def _group(self):
        p=self.page
        root=p.settings_container.layout()
        groups=[root.itemAt(i).widget() for i in range(root.count())
                if isinstance(root.itemAt(i).widget(),QGroupBox)]
        if len(groups)!=8 or groups[2] is not p.runtime_box or groups[5] is not p.scripts_box:
            raise RuntimeError('Review the Settings layout before grouping new controls.')
        general,client,runtime,launch,updates,scripts,hidden,danger=groups
        self.panels=[]
        self.preview=ScenePreview(self.w)
        if self.w.lab_mode:
            # The Lab disables installation actions and auto-saves preview preferences.
            startup=(self.w.studio.preferences.box,general)
            audio=(self.w.audio_widget,)
        else:
            startup=(self._startup(general,launch),general)
            audio=(self.w.audio_widget,*self._announcement_controls())
        # Wrap rather than toggling the runtime-dependent children individually.
        for n,widgets in enumerate((startup,(self.w.picker,self.preview),
                    audio,(client,launch,hidden),(runtime,scripts),(updates,danger))):
            host=QWidget()
            column=QVBoxLayout(host)
            column.setContentsMargins(0,0,0,0);column.setSpacing(14)
            for widget in widgets:
                root.removeWidget(widget)
                column.addWidget(widget)
            root.insertWidget(n,host)
            self.panels.append(host)
        for i in range(root.count()):
            actions=root.itemAt(i).layout()
            if actions and actions.indexOf(p.save_btn)>=0:
                if not self.w.lab_mode:
                    root.takeAt(i)
                    self._mount_actions(actions)
                    return
                for j in range(actions.count()):
                    b=actions.itemAt(j).widget()
                    if b:b.hide()
                return
        raise RuntimeError('Review the Settings save actions before grouping new controls.')

    def _startup(self,general,launch):
        # Move the original fields with their labels, signals and dirty-state tracking.
        p=self.page
        self.startup=QGroupBox()
        form=QFormLayout(self.startup)
        form.setSpacing(10)
        for source,controls in (
                (general,(p.startup_installation_combo,p.close_behavior_combo)),
                (launch,(p.auto_start_server_toggle,p.auto_start_market_toggle,
                         p.auto_login_toggle,p.auto_login_help_label,p.auto_login_status_label))):
            for control in controls:
                row=source.layout().takeRow(control)
                form.addRow(row.labelItem.widget() if row.labelItem else '',control)
        for layout in (p.runtime_box.layout(),p.docker_fields.layout(),form):
            layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        # A long absolute Compose path must not force the rest of the form
        # beyond the horizontally locked viewport. Keep the actual path intact.
        path=p.docker_compose_resolved_label
        path.setTextFormat(Qt.TextFormat.PlainText)
        path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse |
                                     Qt.TextInteractionFlag.TextSelectableByKeyboard)
        path.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        return self.startup

    def _announcement_controls(self):
        # Lyra owns the instant mixer. These two options still belong to the
        # validated launcher draft and use the original Save/Cancel path.
        p=self.page
        duck=p.ducking_enabled_toggle.parentWidget()
        results=p.announce_results_toggle.parentWidget()
        p.audio_mix_panel.layout().removeWidget(duck)
        p.audio_events_panel.layout().removeWidget(results)
        self.w.lyra.changed.connect(self._sync_announcements)
        p.ducking_enabled_toggle.toggled.connect(self._sync_announcements)
        # The launcher reloads the form after the page change signal.
        self.w._stack.currentChanged.connect(self._sync_announcements,Qt.ConnectionType.QueuedConnection)
        self._sync_announcements()
        return duck,results

    def _sync_announcements(self,*_):
        # The legacy channel switches are hidden. Use the actual Orbit channels
        # for availability without changing any saved value on navigation.
        p=self.page
        lyra=self.w.lyra
        available=lyra.voice and lyra.music_wanted
        p.announce_results_toggle.setEnabled(lyra.voice)
        p.ducking_enabled_toggle.setEnabled(available)
        p.ducking_level_slider.setEnabled(available and p.ducking_enabled_toggle.isChecked())

    def _mount_actions(self,actions):
        # A Docker validation can be requested or completed from any category.
        # Pin the actual result and actions outside the scrolling content.
        p=self.page
        self.footer=QFrame(objectName='settingsActions')
        self.footer.setProperty('ownPalette',True)
        self.footer.setLayout(actions)
        actions.setContentsMargins(18,9,18,10)
        result=p.docker_preflight_result_label
        docker=p.docker_fields.layout()
        docker.labelForField(result).hide()
        docker.removeWidget(result)
        actions.insertWidget(0,result,1)
        for label in (result,p.save_feedback_label):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        actions.setStretchFactor(p.save_feedback_label,1)
        cancel=next(b for b in self.footer.findChildren(QPushButton) if b is not p.save_btn)
        cancel.clicked.connect(result.hide)
        cancel.clicked.connect(p._clear_save_feedback)
        cancel.clicked.connect(self._sync_announcements)
        # Never leave an old "valid" result attached to a different target.
        for signal in (p.runtime_backend_combo.currentIndexChanged,p.docker_policy_combo.currentIndexChanged,
                       p.docker_keep_running_toggle.toggled,p.docker_project_edit.textChanged,
                       p.evejs_root_edit.textChanged,p.client_path_edit.textChanged,p.docker_compose_edit.textChanged):
            signal.connect(result.hide)
        p.docker_preflight_requested.connect(p._clear_save_feedback)
        p.layout().addWidget(self.footer)

    def refresh(self):
        c=color_set(self.w.empire)
        self.preview.sync()
        self.page.data_review.refresh(c)
        sheet="""
        QFrame#settingsHeading {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 @card,stop:0.72 @bg,stop:1 @deep);border-bottom:1px solid @border}
        QFrame#settingsFlyout {background:@deep; border:1px solid @dim; border-radius:9px}
        QLabel {border:none;background:transparent;}
        QLabel#index {color:@ink;font-size:10px;font-weight:600;letter-spacing:1.6px}
        QLabel#section {color:#f1f5fa;font-size:21px;font-weight:600}
        QLabel#hint {color:#b4c0c9;font-size:13px}
        QPushButton[navRole] {color:#bfccd5;font-size:13px;padding:8px 8px;background:transparent;border:0;border-radius:4px;}
        QPushButton[navRole="mode"] {border:1px solid @border;padding:7px 12px;}
        QPushButton[navRole="entry"] {text-align:left;padding:12px 14px;}
        QPushButton[navRole="tab"] {border-radius:0;border-bottom:2px solid transparent;padding:9px 3px;}
        QPushButton[navRole]:hover,QPushButton[navRole]:focus {background:@border;color:white;}
        QPushButton[navRole]:checked {color:@ink;background:@card;border-color:@dim;font-weight:600;}
        QPushButton[navRole="tab"]:checked {color:@ink;border-bottom:2px solid @ink;}
        """
        for k,v in c.items():sheet=sheet.replace('@'+k,v)
        for obj in (self.header,self.fly):obj.setStyleSheet(sheet)
        if not self.w.lab_mode:
            self.startup.setTitle(tr('STARTUP'))
            self.footer.setStyleSheet('QFrame#settingsActions {background:'+c['deep']+';border-top:1px solid '+c['border']+';}')
        self.caption.setText(tr('Settings').upper())
        for i,(name,detail) in enumerate(SECTIONS):
            for b in (self.tab[i],self.items[i]):
                b.setText((f'{i+1:02}     ' if b is self.items[i] else '')+tr(name).replace('&','&&'))
                b.setAccessibleName(tr(name));b.setToolTip(data_label('hint') if name=='Maintenance' else tr(detail))
        for b,label in zip(self.modes,('A Tabs','B Menu')):
            text=tr(label)
            b.setText(text if self.w.lab_mode else text.removeprefix(label[:2]))
        self._labels()

    def _labels(self):
        i=self.active
        self.title.setText(tr(SECTIONS[i][0]))
        self.kicker.setText(tr('Settings').upper()+f'     /     {i+1:02} — {len(SECTIONS):02}')
        self.description.setText((data_label('hint') if SECTIONS[i][0]=='Maintenance' else tr(SECTIONS[i][1])) if self.mode=='tabs' else tr('Hover over Settings or click it to choose a section.'))
        for group in (self.items,self.tab):
            for n,b in enumerate(group):b.setChecked(n==i)
        self.modes[0].setChecked(self.mode=='tabs')
        self.modes[1].setChecked(self.mode=='menu')
        self.strip.setVisible(self.mode=='tabs')
        self.head.setContentsMargins(18,12,18,0 if self.mode=='tabs' else 12)

    def _apply(self):
        if not self.w.lab_mode:self._sync_announcements()
        for i,panel in enumerate(self.panels):panel.setVisible(i==self.active)
        self._labels()
        self.page.settings_container.layout().activate()
        self.page.settings_scroll.verticalScrollBar().setValue(0)

    def layout(self,mode):
        self.dismiss()
        if mode!=self.mode:
            with self.w._page_reveal.redraw(self.page):
                self.mode=mode
                self.w.intro_prefs.setValue('settingsLayout',mode)
                self._labels()
        else:self._labels()
        if mode=='menu':self.popup()

    def open(self,index):
        if self.active!=index and self.w._stack.currentWidget() is self.page:self.w.cue('tab')
        self.restore(index)
        if self.w._stack.currentWidget() is not self.page:self.w.go_page(4)

    def restore(self,index):
        self.dismiss()
        if self.active!=index:
            with self.w._page_reveal.redraw(self.page):
                self.active=index
                self._apply()
        else:self._labels()
    def popup(self):
        w=self.w
        self.open_delay.stop();self.close_delay.stop()
        if (self.mode!='menu' or not self.route.isVisible() or not self.route.isEnabled()
                or QApplication.activeModalWidget() or getattr(w,'tour_active',False)):return
        self.route.setChecked(w._stack.currentWidget() is self.page)
        self._labels()
        if self.fly.isVisible():return
        self.fly.setFixedWidth(max(255,self.fly.minimumSizeHint().width()))
        self.fly.adjustSize()
        anchor=self.route.mapTo(w,QPoint(self.route.width()//2,self.route.height()))
        end=QPoint(max(8,min(anchor.x()-self.fly.width()//2,w.width()-self.fly.width()-8)),anchor.y()+1)
        self.fly.move(end);self.fly.show();self.fly.raise_()
        QApplication.instance().installEventFilter(self)
        if not w._pref_reduced:
            self.slide.setStartValue(end-QPoint(0,10));self.slide.setEndValue(end);self.slide.start()

    def dismiss(self,*_):
        self.open_delay.stop();self.close_delay.stop();self.slide.stop()
        if not self.fly.isHidden():
            QApplication.instance().removeEventFilter(self)
            self.fly.hide()

    def eventFilter(self,obj,event):
        k=event.type()
        if self.mode!='menu':return False
        if obj in (self.fly,self.route):
            if k==QEvent.Type.Enter:
                self.close_delay.stop()
                if obj is self.route and self.fly.isHidden():self.open_delay.start()
            elif k==QEvent.Type.Leave:
                self.open_delay.stop()
                if not self.fly.isHidden():self.close_delay.start()
            elif obj is self.route and k==QEvent.Type.KeyPress and event.key()==Qt.Key.Key_Down:
                self.popup();self.items[self.active].setFocus();return True
        if self.fly.isHidden():return False
        if k==QEvent.Type.KeyPress:
            key=event.key()
            if key==Qt.Key.Key_Escape:
                self.dismiss();self.route.setFocus();return True
            if obj in self.items and obj is QApplication.focusWidget() and key in (Qt.Key.Key_Enter,Qt.Key.Key_Return):
                if not event.isAutoRepeat():obj.click()
                return True
            if obj not in self.items and obj is not self.route:
                if key in (Qt.Key.Key_Up,Qt.Key.Key_Down):self.dismiss()
                return False
            if key in (Qt.Key.Key_Up,Qt.Key.Key_Down):
                focus=QApplication.focusWidget()
                i=self.items.index(focus) if focus in self.items else self.active
                self.items[(i+(1 if key==Qt.Key.Key_Down else -1))%len(self.items)].setFocus()
                return True
        if k==QEvent.Type.MouseButtonPress:
            pt=self.w.mapFromGlobal(event.globalPosition().toPoint())
            if not self.fly.geometry().contains(pt) and not self.route.rect().contains(self.route.mapFrom(self.w,pt)):
                self.dismiss()
        elif obj is self.w and k in (QEvent.Type.Resize,QEvent.Type.Hide,QEvent.Type.WindowDeactivate):
            self.dismiss()
        return False
