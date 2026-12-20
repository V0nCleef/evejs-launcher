"""An in-window guided tour using the same live mascot and theme as the launcher."""
from PyQt6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel,
                             QPushButton, QVBoxLayout, QWidget)
from orbit_i18n import tr
from wardrobe import color_set


class Speech(QFrame):
    """Give the current line a tail pointing at the mascot, with room for translations."""
    def __init__(self, colors, mascot):
        super().__init__()
        self.colors, self.tail = colors, mascot
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26 if mascot else 16, 10, 16, 11)
        layout.setSpacing(6)
        self.title, self.body = QLabel(), QLabel()
        for label in (self.title, self.body):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            layout.addWidget(label)
        self.title.setStyleSheet("font-size:19px; font-weight:600; color:" + colors["ink"] + ";")
        self.body.setStyleSheet("font-size:14px; color:#eff4fa;")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QPainterPath()
        body.addRoundedRect(QRectF(self.rect()).adjusted(11 if self.tail else 1,1,-1,-1), 12,12)
        if self.tail:
            tip = QPainterPath()
            tip.moveTo(13,34)
            tip.lineTo(1,45)
            tip.lineTo(13,48)
            tip.closeSubpath()
            body = body.united(tip)
        p.setPen(QPen(QColor(self.colors['dim']),1.1))
        p.setBrush(QColor(self.colors['card']))
        p.drawPath(body)


def show(w, *, saves=None, intro=False):
    from guide import Spotlight, TourMusic, WheelHint
    from welcome import REVISION
    from lyra import _Doll
    if (getattr(w, "tour_active",False) or w.lyra.picker or w.orbit_errors.pending
            or w._close_in_progress or w._requires_chooser() or QApplication.activeModalWidget()
            or (getattr(w,"entrance_overlay",None) and w.entrance_overlay.isVisible())):
        return
    from src.ui.save_guide import SaveTour
    trip = SaveTour(w)
    if saves and not trip.available():
        return
    saved = w._stack.currentIndex()
    nav = w.settings_views
    nav.dismiss()
    category = nav.active
    ops = w._home_switch.currentWidget() == w._home_page
    prior_scroll = w._settings_page.settings_scroll.verticalScrollBar().value()
    prior_mod = w._mods_page._scroll.verticalScrollBar().value()
    w.lyra.briefings.clear()
    w.tour_active = True
    w.lyra.doll.hide()
    steps = [(0, w.routes[0], "Your flight deck",
              "Welcome aboard, Captain. I’m Lyra. Home is where you start the server and launch your pilots.")]
    monitor = getattr(w.deck, 'monitor', None)
    if monitor is not None and w.deck.station_view and not monitor.isHidden():
        steps.append((0, monitor, "Open LU Monitor", 'Open LU Monitor here to explore the Market and use Sandbox options, including the AI pilot count for the next server start.'))
    if w.special:
        steps.append((None,w.wordmark,"Switch editions",
                      "Stop the server and market and close all clients. Then click the EveJS logo to return to the picker and choose EveJS Classic or Living Universe."))
    steps.extend([
        (None,w._installation_bar,"Switch playthroughs",
         "I’ll use the playthrough you choose here. Check this name before you change mods or restore a save."),
        (1,w.routes[1],"Pick a crew",
         "I only count visible pilots. Hide a pilot here and I’ll leave them out of my remarks and wallet totals."),
        (2,w._mods_page.add_zip_btn,"Add a mod",
         "Choose Add ZIP or Add Folder. Use Configure if available, enable the mod and apply your changes. Restart the server if prompted."),
        (2,w.scripts_toggle,"Startup scripts",
         "Here’s where you add scripts to run once Game is ready. Each one has its own switch."),
        (4,w.picker,"Make it yours","Change your faction here. The colours, ships and my uniform all change together."),
        (4,w.audio_widget,"Meet Lyra",
         "Drag me anywhere. Right-click to hide me, pause chatter or mute my voice. Hold the right button on me for Settings."),
        (None,w.music,"Music volume",
         "Hover over the music icon and scroll up or down. Click to pause or resume. Try it here."),
        (None,w._find,"Find any command",
         "Press Ctrl+K to search, or F1 to replay this tour. You can turn the startup tour off below.")])

    if saves:
        steps = trip.steps()
    elif not intro and trip.available():
        steps[-1:-1] = trip.steps()

    # Keep logical step identities separate from the widgets that draw their content.
    groups = {
        w._mods_page.add_zip_btn: (w._mods_page.add_zip_btn, w._mods_page.add_folder_btn),
        w.scripts_toggle: (w.scripts_toggle, w.script_add_button),
        w.picker: (w.picker.empires,),
        w.audio_widget: (w.audio_widget.banner,),
    }

    class Layer(Spotlight):
        def eventFilter(self, obj, e):
            if not w.tour_active or not isinstance(obj,QWidget) or obj.window() is not w:
                return False
            kind = e.type()
            if kind == QEvent.Type.ShortcutOverride:
                e.accept()
                return True
            if kind == QEvent.Type.KeyPress:
                log=layer.logbook
                if log.key(e):return True
                focus=QApplication.focusWidget()
                if e.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space) and focus in (skip,log.trigger,log.fold,*log.buttons):
                    if not e.isAutoRepeat():focus.click()
                    return True
                if e.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Right):
                    if not e.isAutoRepeat():
                        (back if back.hasFocus() and e.key()!=Qt.Key.Key_Right else nxt).click()
                    return True
                if e.key() == Qt.Key.Key_Left:
                    if not e.isAutoRepeat():
                        back.click()
                    return True
                if e.key() == Qt.Key.Key_Escape:
                    finish()
                    return True
                if e.key() in (Qt.Key.Key_Tab,Qt.Key.Key_Backtab):
                    controls = [b for b in (skip,sample,opt,back,nxt,log.trigger,log.fold,*log.buttons) if b.isVisible() and b.isEnabled()]
                    focus = QApplication.focusWidget()
                    n = controls.index(focus) if focus in controls else -1
                    step = -1 if e.key()==Qt.Key.Key_Backtab or e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
                    controls[(n+step)%len(controls)].setFocus()
                    return True
                if not self.isAncestorOf(obj):
                    return True
            if obj is w and kind == QEvent.Type.Resize:
                self.setGeometry(w.rect())
                settle.start()
            elif kind in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show,
                          QEvent.Type.Hide, QEvent.Type.LayoutRequest):
                target = steps[w._slide][1]
                parts = groups.get(target,(target,))
                # The settings scrollbar can change the final width during the
                # same frame. Track actual geometry before Qt paints the shade.
                if obj in parts and kind in (QEvent.Type.Move, QEvent.Type.Resize):
                    position()
                elif any(obj is part or obj.isAncestorOf(part) for part in parts):
                    settle.start()
            return False

    layer = w._tour_layer = Layer(w)
    layer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
    layer.setGeometry(w.rect())
    layer.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    colors = color_set(w.empire)
    card = layer.card = QFrame(layer)
    card.setObjectName("orbitTour")
    card.setAccessibleName(tr("Quick tour"))
    card.setProperty("ownPalette",True)
    card.setStyleSheet("""
        QFrame#orbitTour {background:%(deep)s; border:1px solid %(border)s; border-radius:15px;}
        QLabel,QCheckBox {color:#d5dbe1; background:transparent; border:none;}
        QPushButton {background:%(card)s; border:1px solid %(border)s; border-radius:6px;
                     padding:5px 10px; color:#eff4fa;}
        QPushButton:focus,QPushButton:hover {border:1px solid %(ink)s;}
        QPushButton:disabled {color:%(muted)s; border-color:%(bg)s;}
        QPushButton#forward {color:%(deep)s; background:%(ink)s; font-weight:600;}
        QPushButton#forward:focus {border:1px solid white;}
    """ % colors)
    card.setFixedWidth(min(w.width()-32, 508))
    box = QVBoxLayout(card)
    box.setContentsMargins(17,8,17,8)
    box.setSpacing(6)
    bar = QHBoxLayout()
    box.addLayout(bar)
    count = layer.count = QLabel()
    count.setStyleSheet("letter-spacing:1px;font-size:11px;font-weight:bold;color:"+colors["ink"]+";")
    bar.addWidget(count)
    bar.addStretch()
    skip = layer.skip = QPushButton(tr("Skip tour"))
    bar.addWidget(skip)
    skip.setObjectName("skipTour")
    skip.setAccessibleName(skip.text())
    talk = QHBoxLayout()
    box.addLayout(talk)
    talk.setSpacing(1)
    layer.host = None
    layer.gestures = None
    if w.lyra.mascot:
        doll = layer.host = _Doll(w.lyra,card)
        doll.setFixedSize(108,108)
        doll.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        doll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        doll.setAccessibleName("LYRA")
        doll.setToolTip("")
        talk.addWidget(doll,0,Qt.AlignmentFlag.AlignTop)
        from lyra_showcase import GesturePreview
        layer.gestures = GesturePreview(w, card, colors)
        talk.addWidget(layer.gestures,0,Qt.AlignmentFlag.AlignTop)
    speech = layer.speech = Speech(colors,w.lyra.mascot)
    talk.addWidget(speech,1)
    # The outer layout cannot always infer the wrap height through a nested
    # horizontal layout. Reserve each translated label's measured height.
    text_width = card.width() - 34 - (109 + 42 if layer.host else 32)
    sample = layer.sample = TourMusic(w,layer.hint)
    box.addWidget(sample)
    from mod_showcase import Showcase
    showcase = layer.mod_showcase = Showcase(w, card)
    showcase.hide()
    box.addWidget(showcase)
    footer = QHBoxLayout()
    box.addLayout(footer)
    opt = QCheckBox(tr("Don't show on startup"))
    from welcome import pending
    opt.setChecked(pending(w) or w.intro_prefs.value("skip",True,type=bool))
    footer.addWidget(opt)
    opt.setVisible(not saves)
    footer.addStretch()
    back, nxt = QPushButton(tr("Back")), QPushButton()
    layer.back,layer.next = back,nxt
    nxt.setObjectName("forward")
    footer.addWidget(back)
    footer.addWidget(nxt)
    layer.steps = len(steps)
    layer.save_trip = trip

    def position():
        if not w.tour_active or w._tour_layer is not layer:
            return
        target = steps[w._slide][1]
        music = target is w.music
        r = QRect()
        for part in groups.get(target,(target,)):
            if part.isVisible():
                r = r.united(QRect(part.mapTo(w,QPoint()),part.size()))
        if not r.intersects(w.rect()):
            target = w.routes[w._stack.currentIndex()]
            r = QRect(target.mapTo(w,QPoint()),target.size())
        r = r.adjusted(-5,-5,5,5).intersected(w.rect().adjusted(3,3,-3,-3))
        layer.focus_rect = r
        layer.spot = target
        layer.raise_()
        layer.update()
        layer.hint.follow(r if music else None,w._pref_reduced)
        box.activate()
        card.setFixedHeight(max(box.sizeHint().height(),box.heightForWidth(card.width())))
        dw, dh = card.width(),card.height()
        bounds = w.rect().adjusted(12,12,-12,-12)
        x = max(bounds.left(),min(r.center().x()-dw//2,bounds.right()-dw))
        y = max(bounds.top(),min(r.center().y()-dh//2,bounds.bottom()-dh))
        lower = r.bottom() + 14 + (WheelHint.GAP if music else 0)
        choices = [QPoint(x,lower),QPoint(x,r.top()-dh-14),QPoint(r.right()+14,y),QPoint(r.left()-dw-14,y)]
        point = next((pt for pt in choices if bounds.contains(QRect(pt,card.size()))),None)
        if point is None:
            point = QPoint(x,bounds.top() if r.center().y()>bounds.center().y() else bounds.bottom()-dh)
        # A low-resolution screen can be narrower than the normal window
        # minimum. Reserve at least one side rail for the step list.
        left=point.x()
        if bounds.width()>=dw+199 and max(left-bounds.left(),bounds.right()+1-left-dw)<199:
            left=(bounds.left()+199 if left-bounds.left()>bounds.right()+1-left-dw
                  else bounds.right()+1-199-dw)
        card.move(left,max(bounds.top(),point.y()))
        if hasattr(layer,"logbook"):layer.logbook.place()

    # Resize events arrive before all nested layouts have redistributed their space.
    settle = QTimer(layer, singleShot=True, interval=0)
    settle.timeout.connect(position)
    follow = QTimer(layer,interval=180)
    follow.timeout.connect(position)
    def finish():
        if not w.tour_active:
            return
        follow.stop()
        settle.stop()
        QApplication.instance().removeEventFilter(layer)
        w.tour_active = False
        layer.hide()
        layer.deleteLater()
        w._tour_layer = None
        # Skip is an explicit dismissal, including on the very first visit.
        # Let the player's startup preference decide whether to offer it again.
        if not saves:
            w.intro_prefs.setValue("tourRevision",REVISION)
            w.intro_prefs.setValue("skip",opt.isChecked())
            w.intro_prefs.sync()
        trip.restore()
        if w._stack.currentIndex()!=saved:
            w.go_page(saved)
        nav.restore(category)
        if saved==0 and ops:
            w.show_operations()
        w._page_reveal.finish()
        w._settings_page.settings_scroll.verticalScrollBar().setValue(prior_scroll)
        w._mods_page._scroll.verticalScrollBar().setValue(prior_mod)
        w.lyra.doll.setVisible(w.lyra.mascot)
        w.lyra.place()
        w.lyra.briefings.arm()
        trip.focus(saves)

    def step(i):
        if i >= len(steps):
            finish()
            return
        if not w.tour_active or i < 0:
            return
        w._slide = i
        page, target, heading, detail = steps[i]
        if page == 4:
            nav.open(2 if target is w.audio_widget else 1)
            w._settings_page.settings_scroll.verticalScrollBar().setValue(0)
        elif page is not None and page!=w._stack.currentIndex():
            w.go_page(page)
        if monitor is not None and target is monitor:
            w.return_home()
        w._page_reveal.finish()
        if page is not None and page == trip.page_index:
            trip.visit(target,heading,layer)
        sample.setVisible(target is w.music)
        showcase.setVisible(target is w._mods_page.add_zip_btn)
        if layer.gestures is not None:
            layer.host.setVisible(target is not w.audio_widget)
            layer.gestures.setVisible(target is w.audio_widget)
            layer.gestures.setAccessibleName(tr(detail))
        if target is w.music:
            sample.sync()
        for label,key in ((speech.title,heading),(speech.body,detail)):
            label.setMinimumHeight(0)
            label.setText(tr(key))
            label.ensurePolished()
            label.setMinimumHeight(label.heightForWidth(text_width-3)+3)
        speech.layout().invalidate()
        box.invalidate()
        count.setText(("LYRA" if layer.host else "EveJS")+f"    /    {i+1:02}   —   {len(steps):02}")
        back.setEnabled(i>0)
        nxt.setText(tr("On deck") if i==len(steps)-1 else tr("Continue"))
        nxt.setFocus()
        w.lyra.pose("tips" if i else "hello")
        position()
        settle.start()
    back.clicked.connect(lambda:step(w._slide-1))
    nxt.clicked.connect(lambda:step(w._slide+1))
    skip.clicked.connect(finish)
    from tour_log import wire
    wire(layer,bar,steps,step,w,colors)
    layer.show()
    layer.raise_()
    step(0)
    # First presentation counts. A later manual replay retains the user's choice.
    if saves and layer.isVisible():
        trip.remember_opened()
    if not saves and not w.audit and layer.isVisible():
        def remember(checked):
            w.intro_prefs.setValue("tourRevision",REVISION)
            w.intro_prefs.setValue("skip",checked)
            w.intro_prefs.sync()
        remember(opt.isChecked())
        opt.toggled.connect(remember)
    QApplication.instance().installEventFilter(layer)
    follow.start()
