"""Shared EveJS shell for the two real Qt applications. All controllers stay with their edition."""
from __future__ import annotations
import logging
from orbit_i18n import tr,language
from PyQt6.QtCore import Qt, QSettings, QTimer, QSize, QEvent, QPoint
from PyQt6.QtGui import QFontDatabase, QPainter, QFont, QColor, QPen, QShortcut, QKeySequence
from PyQt6.QtWidgets import (QApplication,QWidget,QLabel,QHBoxLayout,QVBoxLayout,QPushButton,
  QDialog,QAbstractButton,QMessageBox,QStackedWidget,QCheckBox,QToolButton,QMenu,QFrame)
from wardrobe import Picker,color_set,paint_ui
import empires
from deck import Deck
from orbit_icons import tool_icon
from transition import PageReveal
from lyra import Lyra
from src import config
from src.constants import APP_VERSION

class Mark(QWidget):
    def __init__(self,window):
        super().__init__()
        self.owner=window
        self.setFixedSize(114,52)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    def paintEvent(self,e):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        from evejs_brand import paint_wordmark
        paint_wordmark(p,4,19,self.owner.orbit_accent)
        f=QFont('Segoe UI');f.setPixelSize(9);f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,1.3);p.setFont(f)
        p.setPen(QColor('#99adbf'))
        if (self.owner.lab_mode or self.owner.orbit_connected) and not self.owner.classic_only:
            p.setPen(QPen(QColor(self.owner.orbit_accent),1.6))
            p.drawLine(92,36,96,40);p.drawLine(96,40,100,36)
        if self.owner.lab_mode or self.owner.orbit_connected:
            f.setPixelSize(10);f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,.15)
            f.setBold(True);p.setFont(f)
            lu=self.owner.deck.station_view if self.owner.orbit_connected else self.owner.special
            p.drawText(4,42,'Living Universe' if lu else 'Classic')
        else:p.drawText(5,41,('AUTHORS' if self.owner.special else 'EveJS')+'  /  TEST')

class OrbitMixin:
    classic_only = False
    orbit_connected = False

    def __init__(self,**kwargs):
        # A returning player can open Saves without ever starting the intro tour.
        self.tour_active=False
        self.prefs=QSettings(str(config.CONFIG_DIR/'orbit.ini'),QSettings.Format.IniFormat)
        if 'intro_prefs' not in vars(self):self.intro_prefs=self.prefs
        self.empire=empires.selected(self.intro_prefs)
        self.orbit_accent=color_set(self.empire)['ink']
        self.orbit_families=set(QFontDatabase.families())
        self.orbit_fonts=__import__('main')._load_fonts()
        self._mounted=False
        self.editions=None
        super().__init__(**kwargs)
        self.special=hasattr(self,'_lu_page')
        if self.special and not self.lab_mode and not self.audit:
            from edition_guard import Guard
            self.editions=Guard(self)
        self.setWindowTitle(self.windowTitle()+'   ·   '+('Offline Lab' if self.lab_mode else 'Local' if self.orbit_connected else 'Private test'))
        if self.lab_mode:
            self.setWindowTitle(('Living Universe' if self.special else 'EveJS Classic')+'   ·   '+('Docker' if self._docker_mode() else 'Native'))
        self._page_reveal.finish()
        self._page_reveal=PageReveal(self)
        self._home_switch=QStackedWidget()
        self._stack.removeWidget(self._home_page)
        self.deck=Deck(self)
        self._home_switch.addWidget(self.deck)
        self._home_switch.addWidget(self._home_page)
        self._stack.insertWidget(0,self._home_switch)
        self._stack.setCurrentIndex(0)
        self._chooser_visible=self._requires_chooser()
        if self._chooser_visible:self._page_reveal.select(self._home_switch, self._home_page)
        self._bar()
        import finish
        finish.mount(self)
        self.lyra=Lyra(self,self.prefs)
        from home_film import HomeFilm
        self.deck.film = HomeFilm(self)
        from error_prompt import ErrorCenter
        self.orbit_errors=ErrorCenter(self)
        self.lyra.music_meter.bind(self.music)
        import welcome
        welcome.bind(self)
        from updates import Updates
        self.updates=Updates(self)
        self.lyra.changed.connect(self.sync_chrome)
        self._settings()
        self._mods_page._feedback.cue_requested.disconnect(self._audio_controller.play_mod_cue)
        from orbit_audio import ModSounds
        self.mod_sounds=ModSounds(self,None)
        self._mods_page._feedback.cue_requested.connect(self.mod_sounds.play)
        self._mounted=True
        from error_sources import Sources
        self.orbit_errors.sources=Sources(self.orbit_errors)
        self._stack.currentChanged.connect(self.sync_chrome)
        self._home_switch.currentChanged.connect(self.sync_chrome)
        self._status_bar.language_changed.connect(self.lyra.sync_voice_language)
        self._status_bar.language_changed.connect(self.sync_chrome)
        self._chrome_timer=QTimer(self,interval=650)
        self._chrome_timer.timeout.connect(self.sync_chrome)
        self._chrome_timer.start()
        self._shortcut=QShortcut(QKeySequence("Ctrl+,"),self)
        self._shortcut.activated.connect(self.show_style)
        self._help_key=QShortcut(QKeySequence("F1"),self)
        self._help_key.activated.connect(self.tour)
        self._pref_reduced=self.intro_prefs.value("reduced",self.prefs.value("reduced",not self._cfg.get("animations_enabled",True),type=bool),type=bool)
        if getattr(self,'orbit_shell',None):self.lyra.motion=not self._pref_reduced
        self.motion_change(self._pref_reduced or not self.lyra.motion)
        paint_ui(self)
        self._installation_bar.selector.setToolTip("Playthrough   /   Switch your active installation")
        self._status_bar.version_label.setToolTip("EveJS Launcher · "+APP_VERSION)
        self._chrome_timer.setTimerType(Qt.TimerType.CoarseTimer)
        QApplication.instance().aboutToQuit.connect(self.lyra.stop)

    def closeEvent(self, event):
        super().closeEvent(event)
        if event.isAccepted() and getattr(getattr(self, "deck", None), "film", None):
            self.deck.film.close()

    def _bar(self):
        title=self._title_bar
        title.setFixedHeight(56);title._title.hide();title._logo.hide();title.audio_capsule.hide()
        row=title.layout();row.setContentsMargins(15,0,6,0);row.setSpacing(3)
        self.wordmark=Mark(self);row.insertWidget(0,self.wordmark)
        self.tabs=QWidget();self.tabs.setStyleSheet('background:transparent;')
        line=QHBoxLayout(self.tabs);line.setContentsMargins(5,0,0,0);line.setSpacing(1)
        self.routes={}
        for ident in ([0,1,6,2,5,3,4] if self.special else [0,1,5,2,3,4]):
            source=self._nav.nav_group.button(ident)
            b=self._button('',lambda _,i=ident:self._route_clicked(i),'nav')
            b.setIcon(source.icon());b.setIconSize(QSize(16,16));b.setCheckable(True)
            line.addWidget(b);self.routes[ident]=b
        row.insertWidget(1,self.tabs)
        self.dock=QWidget()
        self.dock.setFixedSize(50,52)
        self.dock.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.insertWidget(row.indexOf(title.btn_min),self.dock)
        self.operations=self._button("OPS",self.ops_menu)
        tip = "Quick tour and rehearsals" if self.classic_only else "Switch launcher, quick tour and rehearsals"
        self.operations.setToolTip(tip if self.lab_mode else "Service controls, activity and consoles")
        self.guide=self._button("",self.tour);self.guide.setIcon(tool_icon("guide"));self.guide.setAccessibleName("Quick tour");self.guide.setToolTip('Quick tour   F1')
        self.style_key=self._button("",self.show_style);self.style_key.setIcon(tool_icon("style"));self.style_key.setAccessibleName("Appearance and sound");self.style_key.setToolTip("Appearance and sound   Ctrl+,")
        self.music=self._button("",lambda:self.lyra.toggle_music())
        self.voice_key=self._button("",lambda:self.lyra.toggle_voice())
        self.voice_key.setObjectName("orbitVoiceToggle")
        self.mute=self._button("",lambda:self.lyra.toggle_mute())
        for b in (self.operations,self.guide,self.style_key,self.music,self.voice_key,self.mute):
            row.insertWidget(row.indexOf(title.btn_min),b)
        self._nav.btn_home.clicked.connect(self.return_home)

    def _button(self,label,slot,kind='tool'):
        b=QPushButton(label)
        b.setProperty('orbitAction',kind);b.setFlat(True)
        if kind=='nav':b.setFixedHeight(54)
        else:
            b.setFixedSize(52 if label else 44,44)
            b.setIconSize(QSize(22,22))
        b.setCursor(Qt.CursorShape.PointingHandCursor);b.clicked.connect(slot)
        return b

    def _settings(self):
        page=self._settings_page
        root=page.settings_container.layout()
        page.audio_panel_host.hide()
        page.findChild(QLabel,'audioVoiceSectionTitle').parentWidget().hide()
        self.picker=Picker(self);root.insertWidget(0,self.picker)
        self.audio_widget=self.lyra.panel(page.settings_container)
        self.deck.film.sound.settings(self.audio_widget)
        root.insertWidget(1,self.audio_widget)
        self._silence_stock_mixer()

    def _silence_stock_mixer(self):
        from PyQt6.QtCore import QSignalBlocker
        # Silencing the retired player must not save a new user mute choice.
        with QSignalBlocker(self._audio_controller):
            self._audio_controller.apply_settings(dict(self._cfg,audio_master_muted=True,audio_music_enabled=False))
            self._audio_controller.set_music_muted(True)

    def motion_change(self,reduced):
        if reduced:self.deck.film.sound.quiet()
        self._pref_reduced=reduced
        self.prefs.setValue('reduced',reduced)
        self.intro_prefs.setValue('reduced',reduced)
        self.prefs.sync()
        self.lyra.motion=not reduced
        if reduced:self.lyra.watch.reset_quiet()
        self.lyra.prefs.setValue('lyra/motion',not reduced)
        self.setProperty("animationsEnabled",not reduced)
        if reduced:self._page_reveal.finish()
        self.deck.resume_motion()
        for surface in (self._home_page,self._characters_page,self._mods_page,self._status_bar):
            setter=getattr(surface,'set_animations_enabled',None)
            if setter:setter(not reduced)
        self.lyra.changed.emit()
        for sky in self.skies:sky.tick()

    def set_empire(self,empire):
        if empire not in empires.PALETTES or self.empire==empire:return
        self.empire=empire
        self.intro_prefs.setValue('empire',empire)
        self.intro_prefs.sync()
        self._page_reveal.finish()
        paint_ui(self)
        self.lyra.changed.emit()
        for sky in self.skies:sky.update()
        self.cue('switch')

    def sync_chrome(self,*args):
        if not self._mounted or self._close_in_progress:return
        rail=False
        self._nav.hide()
        if self._stack.currentIndex()==2:self._script_sync()
        docked=self._stack.currentIndex()!=0 or self._home_switch.currentWidget()!=self.deck
        self.dock.setVisible(docked and self.lyra.mascot)
        signature=(docked,self.width(),self.height(),self.lyra.mascot,self._title_bar.update_btn.isVisible())
        if getattr(self,"_docked",None)!=signature:
            self._docked=signature
            QTimer.singleShot(0,self.lyra.place)
        self.tabs.setVisible(not rail)
        self._title_bar.audio_capsule.hide()
        narrow=self.width()<(1350 if self.special and not self._nav.btn_living_universe.isHidden() else 1190)
        # Measure the translated navigation before reserving room for icons.
        # Keep the full label as tooltip and accessible name even in compact mode.
        captions={}
        for i,b in self.routes.items():
            src=self._nav.nav_group.button(i)
            # The entire source rail is hidden. Only the button's own hidden
            # state tells us whether this edition offers the destination.
            b.setVisible(not src.isHidden())
            b.setEnabled(src.isEnabled() and not src.isHidden())
            if src.isHidden():
                b.setChecked(False)
                continue
            name=src.text().strip().replace('&','')
            label=name.upper()
            if i==2 and getattr(src,'_badge_count',0):label+=' •'
            captions[i]=label
            b.setToolTip(name);b.setAccessibleName(name)
            b.setChecked(self._stack.currentIndex()==i)
        self.lyra.music_meter.sync()
        self.voice_key.setIcon(tool_icon('voice' if self.lyra.voice else 'voice-off'))
        voice_label=tr('Mute Lyra' if self.lyra.voice else 'Unmute Lyra')
        self.voice_key.setAccessibleName(voice_label)
        self.voice_key.setToolTip(voice_label+'\n'+tr('All audio is muted.' if self.lyra.muted else 'Only Lyra’s voice is affected.'))
        self.mute.setIcon(tool_icon('silent' if self.lyra.is_muted() else 'sound'))
        self.mute.setToolTip(tr('Unmute all audio' if self.lyra.is_muted() else 'Mute all audio'))
        self.mute.setAccessibleName(self.mute.toolTip())
        self._installation_bar.caption.setText(tr("Playthrough"))
        if hasattr(self,'studio') and not self._status_bar.build_label.isHidden():
            self._installation_bar.logs.setText(tr('Lab details'))
        self._on_deck=not self.lab_mode and self._stack.currentIndex()==0 and self._home_switch.currentWidget()==self._home_page and not self._requires_chooser()
        self.operations.setText(tr('MENU'))
        self.operations.setFixedWidth(max(52,self.operations.fontMetrics().horizontalAdvance(self.operations.text())+14))
        fingerprint=(signature,tuple(captions.values()),language(),self.operations.width(),self.dock.isHidden())
        if (self.isVisible() and getattr(self,'_nav_fit',None)==fingerprint
            and self._title_bar.minimumSizeHint().width()<=self.width()):return
        self._nav_fit=fingerprint if self.isVisible() else None
        # QLayout caches nested minimum sizes until the next event loop. Measure
        # buttons directly so a compact -> expanded resize never uses old widths.
        bar=self._title_bar.layout()
        other=[bar.itemAt(i) for i in range(bar.count())
               if bar.itemAt(i).widget() is not self.tabs and not bar.itemAt(i).isEmpty()]
        margins=bar.contentsMargins()
        room=(self.width()-margins.left()-margins.right()-bar.spacing()*len(other)
              -sum(item.minimumSize().width() for item in other)-10)
        def place(short,icons):
            for i in captions:
                b=self.routes[i]
                label=captions[i]
                if self.special and i==5 and not icons:label='LU'
                elif short:
                    section={0:'Home',1:'Pilots',2:'Mods',3:'Tools',4:'Settings',5:'Saves',6:'Saves'}[i]
                    label=tr('Compact '+section) if language()!='en' else section.upper()
                    if captions[i].endswith(' •'):label+=' •'
                b.setIconSize(QSize(16,16) if icons else QSize(0,0))
                b.setText(label)
            required=sum(self.routes[i].sizeHint().width() for i in captions)+len(captions)+4
            return required<=room
        if not place(False,not narrow) and (narrow or not place(False,False)):
            if not place(True,False):
                for i,b in self.routes.items():
                    b.setIconSize(QSize(18,18))
                    b.setText('')
        self.tabs.layout().invalidate()
        bar.invalidate()

    def _route_clicked(self,index):
        nav=getattr(self,'settings_views',None)
        if nav and index==4 and nav.mode=='menu':
            nav.popup()
            return
        self.go_page(index)

    def show_style(self):
        if hasattr(self,'settings_views'):self.settings_views.open(1)
        else:self.go_page(4)
        if self._stack.currentIndex()==4:self._settings_page.settings_scroll.verticalScrollBar().setValue(0)

    def go_page(self,index):
        source=self._nav.nav_group.button(index)
        if source is not None and source.isEnabled():
            source.click()
        self.sync_chrome()

    def _requires_chooser(self):
        return bool(self.special and not self.lab_mode and (self._lu_chooser_open or not self._cfg.get('evejs_root')))

    # These methods are bound by the base controller during construction, before
    # a worker or dialog can capture a bypass around the edition guard.
    def _on_service_probe(self,probe,generation=None):
        super()._on_service_probe(probe,generation)
        if self.editions:
            self.editions.sample(probe,generation,False)

    def _on_docker_mod_runtime_observation_sample(self,observation,generation=None):
        super()._on_docker_mod_runtime_observation_sample(observation,generation)
        if self.editions:
            self.editions.sample(observation,generation,True)

    def _begin_docker_lifecycle(self,action,**kwargs):
        if self.editions:self.editions.invalidate()
        return super()._begin_docker_lifecycle(action,**kwargs)

    def _start_service_sequence(self,**kwargs):
        if self.editions:self.editions.invalidate()
        return super()._start_service_sequence(**kwargs)

    def _settings_save_rejection(self,draft):
        if self.editions:
            from edition_guard import PROTECTED
            if any(k in draft and draft[k]!=self._cfg.get(k) for k in PROTECTED):
                blocked=self.editions.reason(settings=True)
                if blocked:return blocked
        return super()._settings_save_rejection(draft)

    def apply_startup_installation(self,recovered):
        if not hasattr(super(),'apply_startup_installation'):return
        preferred=self._startup_installation()
        if (self.editions and preferred and not self.editions.last and self._cfg.get('evejs_root')
                and preferred["id"]!=self._cfg.get("active_installation_profile")):
            if not (recovered.game or recovered.market or recovered.clients):
                self.editions.defer(preferred["id"])
            return
        return super().apply_startup_installation(recovered)

    def _activate_home_installation(self,identity):
        if self.editions:self.editions.cancel_preference()
        return super()._activate_home_installation(identity)

    def _open_lu_installer(self):
        super()._open_lu_installer()
        dialog = self._lu_install_dialog
        if dialog and not hasattr(dialog.destination_page, "link_existing"):
            from installation_routes import link_existing
            link_existing(self, dialog)

    def _show_installation_chooser(self):
        if hasattr(self, 'connected_selector'):
            return self.connected_selector.choose()
        if self.editions and not self.editions.allow():return
        return super()._show_installation_chooser()

    def _register_lu_installation(self,*args,**kwargs):
        if self.editions and not self.editions.allow(navigate=True):return
        return super()._register_lu_installation(*args,**kwargs)

    def _refresh_lu_home(self):
        super()._refresh_lu_home()
        if hasattr(self, 'connected_selector'):
            self._lu_welcome.hide()
        if not self._mounted:return
        chooser=self._requires_chooser()
        if self._chooser_visible!=chooser:
            self._chooser_visible=chooser
            if chooser and hasattr(self, 'connected_selector'):
                QTimer.singleShot(0,lambda: self._requires_chooser() and self.connected_selector.choose())
            self._page_reveal.finish()
            self._page_reveal.select(self._home_switch, self._home_page if chooser else self.deck)
            self.deck.refresh()
        self.sync_chrome()

        if hasattr(self,'connected_selector'):
            self.wordmark.update()
            self.connected_selector.sync()

    def choose_installation(self):
        if hasattr(self,'connected_selector'):
            self.connected_selector.choose()
            return self.connected_selector.phase != "closed"
        if self.editions and not self.editions.allow():return False
        self.go_page(0)
        if self.special and not self.lab_mode and self._stack.currentIndex()==0:
            self._show_installation_chooser()
            return self._requires_chooser()
        return False

    def return_home(self,*args):
        if self._stack.currentIndex()==0:
            if self._requires_chooser():
                self._page_reveal.select(self._home_switch, self._home_page)
                return
            self._page_reveal.select(self._home_switch, self.deck)
            self.deck.refresh()

    def _switch_page_now(self,index):
        modes=getattr(self,'modes',None)
        if modes is not None:
            if index not in self.routes:return
            modes.prepare_page(index)
        reveal = getattr(self,'_page_reveal',None)
        if not isinstance(reveal, PageReveal):
            return super()._switch_page_now(index)
        with reveal.switch(index):
            return super()._switch_page_now(index)

    def _on_page_changed(self,index):
        super()._on_page_changed(index)
        if self._mounted:
            if index==0:self.return_home()
            if not getattr(self,'_silent_home',False):self.cue('tab')
            self.sync_chrome()

    def show_operations(self):
        if self._stack.currentIndex()!=0:self.go_page(0)
        if self._stack.currentIndex()==0 and not self._requires_chooser():
            self.return_home()
            self._page_reveal.finish()
            if self.deck.isVisible():
                self.deck.live_signals.log.setFocus()
                self.deck.live_signals.history()

    def replay_arrival(self):
        self.go_page(0);self.return_home();self.deck.arrive()

    def ops_menu(self):
        if self._on_deck:self.return_home();return
        menu=QMenu(self)
        if not self.classic_only and hasattr(self,'studio'):menu.addAction("Switch launcher",self.studio.chooser)
        if self.special and not self.lab_mode:
            menu.addAction(tr("Switch editions"),self.choose_installation)
        if not self.lab_mode and not self._requires_chooser():
            menu.addAction("RECENT ACTIVITY",self.show_operations)
        menu.addAction('Faction appearance',self.show_style)
        film = getattr(self.deck, "film", None)
        if not (film and film.name):
            menu.addAction('Next background',self.deck.next_still)
        menu.addAction('Quick tour',self.tour)
        if self.lab_mode:
            from updates import rehearsal,flight_preview
            menu.addAction("Replay Home arrival",self.replay_arrival)
            if getattr(self,'empty_start',False):menu.addAction("Load sample pilots",self.add_crew)
            menu.addAction(self.deck.flight.action,lambda:flight_preview(self))
            menu.addAction("Rehearse launcher update",lambda:rehearsal(self))
            menu.addAction("Rehearse mod update",lambda:rehearsal(self,True))
            menu.addAction("Rehearse server error",self.orbit_errors.rehearse)
        menu.addSeparator()
        for b in self._nav.findChildren(QAbstractButton):
            if self._nav.nav_group.id(b)>=0 or not b.text():continue
            menu.addAction(b.text(),b.click).setEnabled(b.isEnabled())
        for action in menu.actions():
            if not action.isSeparator():action.setText(tr(action.text()))
        menu.exec(self.operations.mapToGlobal(QPoint(0,self.operations.height())))
        menu.deleteLater()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self._mounted:self.sync_chrome()
        if hasattr(self,'_orbit_success'):self._place_success()

    def _place_success(self):
        notice=self._orbit_success
        notice.move(max(0,(self.width()-notice.width())//2),max(0,self.height()-notice.height()-58))

    def _show_clean_launch_completion(self,count):
        # A child label cannot activate a window, pop over a different app or block input.
        from src.i18n import translate_ui_phrase,format_ui_phrase
        activity=getattr(self._home_page,'recent_activity',None)
        if activity is not None:activity.record_launch_completion(count)
        if not hasattr(self,'_orbit_success'):
            notice=self._orbit_success=QLabel(self)
            notice.setObjectName('launchCompleteNotice')
            notice.setTextFormat(Qt.TextFormat.PlainText)
            notice.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self._success_timer=QTimer(notice,singleShot=True,interval=5000)
            self._success_timer.timeout.connect(notice.hide)
        notice=self._orbit_success
        notice.setStyleSheet('background:#091523;color:#eef6fa;border:1px solid '+self.orbit_accent+';padding:12px 20px;')
        notice.setText(translate_ui_phrase("Launch Complete")+'    ·    '+format_ui_phrase("Launched {count} client(s).",count=count))
        notice.adjustSize()
        self._place_success()
        notice.show()
        notice.raise_()
        self._success_timer.start()

    def cue(self,key):
        if not self._mounted or self._close_in_progress:return
        try:self.lyra.event_cue(key)
        except Exception:logging.exception('Optional EveJS audio unavailable')

    def _on_launch_queue_finished(self,*args,**kwargs):
        self._orbit_failed_queue=bool(getattr(self,'_launch_queue_failure_messages',()))
        try:
            return super()._on_launch_queue_finished(*args,**kwargs)
        finally:
            self._orbit_failed_queue=False

    def _create_update_checker(self):
        checker=super()._create_update_checker()
        def failed(detail):
            if self._mounted and not self._close_in_progress:
                self.orbit_errors.later('Launcher update',detail)
        checker.check_failed.connect(failed,Qt.ConnectionType.QueuedConnection)
        return checker

    def _announce_shipboard(self,event,**context):
        action=event.value
        if action=='launch_sequence_complete':
            self.orbit_errors.batch_failed=bool(getattr(self,'_orbit_failed_queue',False) or
                                                 context.get('failed_count') and not context.get('cancelled'))
        key={'server_stack_launching':'switch','server_stack_online':'ready',
            'server_stack_offline':'offline','group_launching':'launch','launch_sequence_complete':'done',
            'character_launching':'switch'}.get(action,'error' if 'failed' in action else 'switch')
        if key=='done' and (context.get('cancelled') or context.get('failed_count')):key='cancel' if context.get('cancelled') else 'error'
        if self.orbit_connected and key in ('ready','done','offline','cancel','error') and not self._cfg.get('audio_announce_results',True):
            return False
        self.cue(key)
        return True

    def _start_launcher_ambience(self):
        if (not self._mounted or self.lab_mode or self.audit or self._close_in_progress
                or self._runtime_startup_deferred):return
        self._start_orbit_score()

    def _start_orbit_score(self):
        self.lyra.set_client_count(self._tracker.running_count)
        self.lyra.start_music()

    def _apply_runtime_snapshot(self,snapshot):
        super()._apply_runtime_snapshot(snapshot)
        if self._mounted and not self.lab_mode:
            self.orbit_errors.sources.runtime(snapshot)
            self.lyra.set_client_count(snapshot.running_clients)
    def _prepare_shipboard_voice(self):pass
    def _begin_update_install(self):
        import sys
        if self.orbit_connected and not self.lab_mode and getattr(sys,'frozen',False):
            return super()._begin_update_install()
        QMessageBox.information(self,tr('EveJS test build'),tr('Self-replacement is disabled in this source build. You can still check for releases and read the changelog.'))

    def _on_settings_saved(self,cfg):
        super()._on_settings_saved(cfg)
        if self._mounted:
            if self.orbit_connected:
                self._silence_stock_mixer()
                self.lyra._mix()
            self.motion_change(self._pref_reduced)

    def tour(self, *, intro=False):
        if hasattr(self,'connected_selector') and (self.connected_selector.isVisible() or self._requires_chooser()):return
        from guide import show
        show(self, intro=intro)

    def commands(self):
        from PyQt6.QtWidgets import QLineEdit,QListWidget
        dlg=QDialog(self);dlg.setWindowTitle(tr('Find a command'));dlg.resize(550,394)
        box=QVBoxLayout(dlg);box.setSpacing(10);box.setContentsMargins(17,17,17,17)
        field=QLineEdit();field.setPlaceholderText(tr('Find a page, setting or control…'));field.setMinimumHeight(40)
        box.addWidget(field)
        items=QListWidget();box.addWidget(items)
        actions={b.accessibleName().title():(lambda x=i:self.go_page(x)) for i,b in self.routes.items() if b.isEnabled()}
        actions.update({'Operations and activity':self.show_operations,'Appearance   /   Layout and colors':self.show_style,
            'Sound & Lyra':self.lyra.open_controls,'Music   /   Play or pause':self.lyra.toggle_music,
            'Sound   /   Mute or unmute':self.lyra.toggle_mute,'Help   /   Quick tour':self.tour,
            'Mute Lyra' if self.lyra.voice else 'Unmute Lyra':self.lyra.toggle_voice,
            'Playthrough   /   Choose installation':self._installation_bar.selector.showPopup})
        if self.special and not self.lab_mode:
            actions[tr('Switch editions')]=self.choose_installation
            if self._requires_chooser():actions.pop('Operations and activity')
        if self.lab_mode:
            from updates import rehearsal,flight_preview
            actions.pop('Operations and activity',None)
            if not self.classic_only and hasattr(self,'studio'):actions['Switch launcher   /   EveJS Classic or Living Universe']=self.studio.chooser
            actions[tr('Rehearse')+'   /   '+tr(self.deck.flight.action)]=lambda:flight_preview(self)
            actions['Rehearse   /   Launcher update']=lambda:rehearsal(self)
            actions['Rehearse   /   Mod update']=lambda:rehearsal(self,True)
            actions['Rehearse server error']=self.orbit_errors.rehearse
        from finder import add_destinations, populate
        destinations=add_destinations(self,actions)
        def fill(s):
            populate(items,s,actions,destinations)
        field.textChanged.connect(fill);fill('')
        field.returnPressed.connect(dlg.accept);items.itemActivated.connect(dlg.accept);items.itemClicked.connect(dlg.accept)
        for key,direction in [('Down',1),('Up',-1)]:
            shortcut=QShortcut(QKeySequence(key),dlg)
            shortcut.activated.connect(lambda d=direction:items.setCurrentRow((items.currentRow()+d)%max(1,items.count())))
        field.setFocus()
        accepted=dlg.exec()
        result=items.currentItem()
        callback=actions.get(result.data(Qt.ItemDataRole.UserRole)) if accepted and result else None
        dlg.deleteLater()
        if callback:QTimer.singleShot(0,callback)
        dlg.deleteLater()

    def start_ui(self):
        self._command=QShortcut(QKeySequence("Ctrl+K"),self)
        self._command.activated.connect(self.commands)
        self._find=self._button('',self.commands);self._find.setIcon(tool_icon('search'));self._find.setAccessibleName('Find a command')
        self._find.setToolTip('Find a command   Ctrl+K')
        row=self._title_bar.layout()
        row.insertWidget(row.indexOf(self.guide),self._find)
        self.sync_chrome()
        self.deck.refresh()
        from preferences import widen,fit_actions
        widen(self)
        fit_actions(self)
        if self.orbit_connected:
            from settings_views import SettingsViews
            self.settings_views=SettingsViews(self)
        import orbit_i18n
        orbit_i18n.mount(self)
