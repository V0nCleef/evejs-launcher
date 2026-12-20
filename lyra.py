"""Orbit's local companion, announcement channel and soundtrack."""
from math import sin, cos, pi
from pathlib import Path
from time import monotonic
from music_meter import MusicMeter
from lyra_uniforms import costume
import lyra_routines as routines
import orbit_i18n
from orbit_i18n import bind,tr

from PyQt6.QtCore import (QPoint, QEvent, QObject, QPointF, QRectF, QSettings, Qt, QTimer, QSize,
                          QUrl, QVariantAnimation, QEasingCurve, QSignalBlocker, pyqtSignal)
from PyQt6.QtGui import (QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen,
                         QPixmap, QPolygonF)
from PyQt6.QtWidgets import (QApplication, QDialog, QGridLayout, QHBoxLayout, QLabel,
                             QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

HERE = Path(__file__).resolve().parent
VOICE = HERE / "voices" / "Lyra" / "D"
ART = HERE / "art"
TRACKS = ("After the Gate", "Perihelion", "The Long Return")
CHANNELS = (
    ("voice", "Announcements", "Announcements volume", "Toggle announcements"),
    ("fx", "Interface sounds", "Interface sounds volume", "Toggle interface sounds"),
    ("music", "Music", "Music volume", "Toggle music"),
)

# Never infer success, connected pilots or a failed update from a generic cue.
LINES = {
    "launch": "fleetStart", "update": "updateStart", "recovery": "handoff",
    "ready": "server_stack_online", "offline": "server_stack_offline",
    "done": "launch_sequence_complete", "updateFail": "updateFail",
    "updateDone": "updateDone", "unmute": "unmute", "backup": "backup",
    "checkIn": "checkIn", "preview": "preview", "cancel": "fleetCancel",
}


def voice_assets():
    """Exact inputs for packaging. Auditions, earlier speakers and promos stay out."""
    paths = tuple(VOICE / code / (name + ".mp3")
                  for code in orbit_i18n.CODES for name in LINES.values())
    for path in paths:
        if path.resolve() != path or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing or redirected Lyra recording: {path}")
    return paths


def _spoken_language():
    code = orbit_i18n.language()
    return code if code in orbit_i18n.CODES else "en"


def _switch_icon(active, accent):
    image = QPixmap(78, 42)
    image.setDevicePixelRatio(3)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(accent if active else '#56616a'))
    p.drawRoundedRect(QRectF(0, 0, 26, 14), 7, 7)
    p.setBrush(QColor('#11181c' if active else '#f1f5f6'))
    p.drawEllipse(QPointF(19 if active else 7, 7), 5, 5)
    p.end()
    return QIcon(image)


def _poly(coords):
    return QPolygonF([QPointF(x, y) for x, y in coords])


class _Doll(QWidget):
    """The head rotates independently around the collar in source coordinates."""

    def __init__(self, owner, parent, floating=False):
        super().__init__(parent)
        self.owner = owner
        self.floating = floating
        self.press = None
        self.dragged = False
        self.setCursor(Qt.CursorShape.OpenHandCursor if floating else Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet("background:transparent;")
        self.setAccessibleName("LYRA · Check in")
        self.setToolTip(tr("Click for controls, drag to move or right-click for a tip.") if floating else tr("Check in"))
        self.setFixedSize(104 if floating else 124, 104 if floating else 124)
        self.frame = QTimer(self)
        self.frame.timeout.connect(self.update)
        owner.changed.connect(self.sync)
        self.sync()

    def sync(self):
        if (not self.floating or self.owner.window.isActiveWindow()) and self.isVisible() and self.owner.animated and not self.owner.stopped and not self.owner.suspended:
            self.frame.start(42)
        else:
            self.frame.stop()
        self.update()

    def showEvent(self, e):
        self.sync()

    def hideEvent(self, e):
        self.frame.stop()
        self.press = None
        self.dragged = False
        if self.floating:self.setCursor(Qt.CursorShape.OpenHandCursor)

    def enterEvent(self, e):
        if not self.owner.voice_active:
            self.owner.pose("hello")

    def keyPressEvent(self, e):
        if self.floating and e.key()==Qt.Key.Key_Menu:
            self.owner.shortcuts.open()
        elif e.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.activate()
        else:
            super().keyPressEvent(e)

    def activate(self):
        if self.floating:
            self.owner.open_controls()
        else:
            self.owner.check_in()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.press = e.globalPosition().toPoint()
            self.origin = self.pos()
            self.dragged = False

    def mouseMoveEvent(self, e):
        if self.press is None or not self.floating:
            return
        delta = e.globalPosition().toPoint() - self.press
        if not self.dragged and delta.manhattanLength() < QApplication.startDragDistance():
            return
        self.dragged = True
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.owner.place(self.origin + delta)

    def mouseReleaseEvent(self, e):
        if self.press is None or e.button() != Qt.MouseButton.LeftButton:
            return
        self.press = None
        if self.dragged and self.owner.picker is None and getattr(self.owner.window,"_mounted",False) and not self.owner.window.deck.isVisible():
            self.owner.place()
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        if self.dragged:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.owner.save_position()
            self.owner.pose("land")
        elif self.rect().contains(e.pos()):
            self.activate()

    def paintEvent(self, e):
        o = self.owner
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        picker=o.picker if self.floating else None
        if picker is not None:
            rise=picker.companion_rise()
            p.setOpacity(rise*(1-picker.travel))
            p.translate(0,(1-rise)*self.height())
        scale = self.width() / 1370
        p.scale(scale, scale)
        p.translate(58, 60)
        now=monotonic()
        t = (picker.elapsed if picker else now) if o.animated else 0
        dt = now - o.last_pose if o.animated else 30
        accent = QColor(picker.ink if picker else getattr(o.window, "orbit_accent", "#81dcff"))
        if o.is_muted():
            accent = QColor("#ffba74")
        p.setPen(QPen(accent, 14 if self.hasFocus() else 6))
        glow = QColor(accent)
        glow.setAlpha(96 if self.underMouse() or o.voice_active else 46)
        p.setBrush(glow)
        p.drawEllipse(263, 1150, 730, 117)
        p.setPen(QPen(accent, 6, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(209, 1130, 838, 160)
        scene,progress=o.watch.frame(o,now,self.dragged)
        angle,nod,expression,weight=routines.acting(scene,progress)
        entry=o.watch.entry if scene=='delighted' else None
        if entry is not None and progress<.155:
            a0,n0,_,_=routines.acting('pout',entry)
            mix=routines.ease(progress/.155)
            angle,nod=a0+(angle-a0)*mix,n0+(nod-n0)*mix
        angle+=2.4*sin(t*.94)
        if 0 <= dt < 1.8 and scene not in ('alert','pout','delighted'):
            s = sin(pi*dt/1.8)
            if o.expression in ("mute", "error", "updateFail"):
                angle += 11*s*sin(dt*12)
            else:
                angle += 6*s*cos(dt*4)
                nod = 49*s*sin(dt*6)
            if o.expression in ("launch", "ready", "land"):
                p.translate(0, -72*s)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(accent)
                for i in range(7):
                    a = pi*i/6
                    p.drawEllipse(QPointF(627+525*cos(a), 1170-610*dt*sin(a)), 16*s, 16*s)
        p.translate(0, 11*sin(t*2))
        rect = QRectF(0, 0, 1254, 1254)
        style=o.picker.visible_style() if o.picker else getattr(o.window,'empire','Amarr')
        if picker is not None:
            art=picker.art_at(self.width()*1254/1370,self.devicePixelRatioF())
        else:
            art=costume(o.image,style,self.width()*1254/1370,self.devicePixelRatioF())
        if scene in ('pout','delighted'):
            routines.nape(p,art,scene,progress,entry)
        p.save()
        p.setClipRegion(o.body)
        p.drawPixmap(rect, art, QRectF(art.rect()))
        p.restore()
        p.save()
        p.translate(640, 779+nod)
        p.rotate(angle)
        p.translate(-640, -779)
        blink=any(abs(t % 7.3-k) < .069 for k in (2.43, 5.34, 5.67))
        level=o.level if o.voice_active and o.animated else None
        if scene in ('pout','delighted'):
            from lyra_uniforms import EYES
            iris = EYES.get(style,EYES['Silver'])
            routines.turned_head(p,art,rect,o.head,scene,progress,blink,QColor('#'+iris[4]),level,entry)
        else:
            p.setClipRegion(o.head)
            p.drawPixmap(rect,art,QRectF(art.rect()))
            p.setClipping(False)
            routines.face(p,expression,weight,blink)
            if level is not None:
                routines.speech(p,level)
        p.restore()
        routines.effects(p,scene,progress,QColor(getattr(o.window,'orbit_accent','#ffcf7e')))
        if picker is not None:
            from lyra_uniforms import ash
            p.resetTransform()
            ash(p,QRectF(self.rect()).adjusted(4,4,-4,-4),o.image,picker.costume_progress())
        p.end()


def seed_score(prefs,cfg):
    """Apply the Orbit soundtrack default once. Later user choices always win."""
    if prefs.value('scoreRevision','')=='orbit-1':return
    old_mixer=cfg.get('audio_music_enabled',True)
    if not prefs.contains('musicEnabled'):
        prefs.setValue('musicEnabled', bool(old_mixer and not cfg.get('audio_music_muted',False)))
    if not prefs.contains('lyra/musicGain'):
        prefs.setValue('lyra/musicGain',20)
    prefs.setValue('scoreRevision','orbit-1')
    prefs.sync()

class Lyra(QObject):
    changed = pyqtSignal()

    def __init__(self, window, prefs: QSettings):
        from PyQt6.QtGui import QRegion
        super().__init__(window)
        self.window, self.prefs = window, prefs
        self.picker=None
        self.intro_prefs=getattr(window,'intro_prefs',prefs)
        if getattr(window,'orbit_connected',False) and not window.audit:
            cfg=window._cfg
            seed_score(prefs,cfg)
            # Only seed missing preferences. Orbit's two mute buttons stay independent.
            for name,value in {
                'lyra/fx':cfg.get('audio_sound_effects_enabled',True),
                'lyra/voiceGain':cfg.get('audio_voice_volume',30),
                'lyra/fxGain':cfg.get('audio_sound_effects_volume',20),
            }.items():
                if not prefs.contains(name):prefs.setValue(name,value)
            prefs.sync()
        self.last_ui_sound = float("-inf")
        self._nav_alt=False
        self._last_notice_sound=float("-inf")
        self.image = QPixmap(str(ART / "doll.webp")).scaledToWidth(406, Qt.TransformationMode.SmoothTransformation)
        self.head = QRegion(_poly([(0,0),(1254,0),(1254,869),(793,869),(777,826),(721,801),
            (719,779),(633,789),(569,779),(565,796),(501,812),(461,872),(0,872)]).toPolygon())
        self.body = QRegion(_poly([(0,900),(452,900),(483,827),(532,795),(575,768),(715,768),
            (781,817),(819,886),(1254,886),(1254,1254),(0,1254)]).toPolygon())
        self.stopped = self.voice_active = False
        # Visibility is transient. Never persist it as the user's mute/pause choice.
        self.suspended = False
        self.client_count = 0
        self._session_play = self._music_started = False
        self._transport_gain = 1.
        self._transport = QVariantAnimation(self)
        self._transport.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._transport.valueChanged.connect(self._transport_frame)
        self._transport.finished.connect(self._transport_finished)
        self._music_factor = self._music_target = 1.0
        self._duck = QVariantAnimation(self)
        self._duck.valueChanged.connect(self._gain_frame)
        self.last_pose = self.last_speech = self.level = 0
        self._speech_locale = _spoken_language()
        self.watch = routines.Watch()
        self.tip_index = 0
        self.expression = self.last_line = self._notice = self._notice_detail = ""
        self.players, self.outputs = {}, {}
        self.music_meter = MusicMeter(self)
        self.dialog = None
        self.enabled = QApplication.platformName() not in ("offscreen", "minimal")
        # Older previews wrote bank/take. Ignore both, including on a profile swap.
        for key, default in dict(muted=False, pilotFacts=True, idleChatter=True, mascot=True, motion=True, voice=True, fx=True,
                                 voiceGain=30, fxGain=20, musicGain=20, track=0).items():
            try:
                value = prefs.value("lyra/"+key, default, type=type(default))
            except (TypeError, ValueError, OverflowError):
                value = default
            if type(default) is int:
                value = max(0, min(value, 2 if key=="track" else 100))
            setattr(self, key, value)
        if getattr(window,'orbit_connected',False) and not window.audit and not prefs.contains('masterMuted'):
            # Preserve a saved Orbit mute before welcome.bind reads the shared setting.
            prefs.setValue('masterMuted', self.muted or bool(cfg.get('audio_master_muted',False)))
            prefs.sync()
        self.doll = _Doll(self, window, True)
        self.sign = QLabel(window)
        self.sign.setTextFormat(Qt.TextFormat.PlainText)
        self.sign.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.sign.setStyleSheet("background:#0b1c2b;color:#eff8ff;border:1px solid #5997b2;border-radius:8px;padding:8px 12px;")
        self.sign.hide()
        self.fade = QTimer(self, singleShot=True)
        from briefings import Briefings
        from companion_menu import LyraMenu
        self.briefings = Briefings(self)
        self.shortcuts = LyraMenu(self)
        window.installEventFilter(self)
        self.place()
        self.doll.setVisible(self.mascot)

    @property
    def animated(self):
        return self.motion and not getattr(self.window, "_pref_reduced", False)

    def eventFilter(self, obj, e):
        if obj is self.window:
            kind = e.type()
            if kind in (QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate):
                QTimer.singleShot(0, self.doll.sync)
                for sky in getattr(obj, 'skies', ()):
                    if sky.hero:QTimer.singleShot(0, sky.tick)
            if kind in (QEvent.Type.Hide, QEvent.Type.Show, QEvent.Type.WindowStateChange):
                # Windows and Linux can send Hide and WindowStateChange in either order.
                if getattr(obj,'orbit_shell',None) is None:
                    self._suspend_audio(kind == QEvent.Type.Hide or obj.isMinimized() or not obj.isVisible())
            if kind in (QEvent.Type.Resize, QEvent.Type.Show):
                self.place()
        return False

    def _suspend_audio(self, hidden):
        if self.stopped or hidden == self.suspended:
            return
        self.suspended = hidden
        self.watch.reset_quiet()
        self.watch.rest(monotonic())
        if hidden:
            # Mute before stopping decoders. Playback state signals can re-enter _mix.
            self._mix()
            if "voice" in self.players:
                self.players["voice"].stop()
            self.music_meter.reset()
        else:
            self._mix()
        self._sync_music()
        self.changed.emit()

    def place(self, pos=None):
        if self.picker is not None:
            self.picker.place_companion(pos)
            return
        w, h = self.window.width(), self.window.height()
        size = min(149, max(82, round(h*.14)))
        if pos is None and getattr(self.window,"_mounted",False) and not self.window.deck.isVisible():
            anchor=self.window.dock
            xy=anchor.mapTo(self.window,QPoint(0,0))
            size=min(49,anchor.width())
            self.doll.setFixedSize(size,size)
            self.doll.move(xy.x(),xy.y()+2)
            self.doll.raise_()
            return
        self.doll.setFixedSize(size, size)
        if pos is None:
            # Keep corners anchored across window sizes. A docked mascot never saves a position.
            anchor = self.intro_prefs.value("lyra/homeAnchor")
            def valid(point):
                return isinstance(point,QPointF) and 0<=point.x()<=1 and 0<=point.y()<=1
            if valid(anchor):
                x = 44+max(0,w-size-44)*anchor.x()
                y = 48+max(0,h-size-103)*anchor.y()
            else:
                legacy = self.prefs.value("lyra/position") if anchor is None else None
                if not valid(legacy):
                    legacy = QPointF(.92, .22 if getattr(self.window,'lab_mode',False) else .39)
                x, y = w*legacy.x()-size/2, h*legacy.y()-size/2
        else:
            x, y = pos.x(), pos.y()
        self.doll.move(round(max(0,min(max(44,x),w-size))), round(max(0,min(max(48,y),h-size-55))))
        self.doll.raise_()
        self.sign.hide()

    def save_position(self):
        if self.picker is None and getattr(self.window,'_mounted',False) and not self.window.deck.isVisible():return
        def fraction(offset, travel):
            return max(0.,min(1.,offset/max(1,travel)))
        x = fraction(self.doll.x()-44,self.window.width()-self.doll.width()-44)
        y = fraction(self.doll.y()-48,self.window.height()-self.doll.height()-103)
        self.intro_prefs.setValue("lyra/homeAnchor", QPointF(x,y))
        self.intro_prefs.sync()

    def reset_position(self):
        self.intro_prefs.setValue("lyra/homeAnchor","default")
        self.intro_prefs.sync()
        self.place()
        self.pose("land")

    def pose(self, key):
        if self.watch.scene:
            self.watch.rest(monotonic())
        self.expression, self.last_pose = key, monotonic()

    def tip(self):
        alerts=getattr(self.window,'orbit_errors',None)
        if (self.stopped or self.suspended or self.picker is not None or not self.mascot
                or getattr(self.window,'tour_active',False)):
            return
        if alerts and alerts.pending:
            alerts.open()
            return
        self.briefings.request()

    def bubble(self, text, **values):
        alerts = getattr(self.window, "orbit_errors", None)
        if (self.picker is None and self.mascot and not self.stopped and
                not self.doll.isHidden() and not (alerts and alerts.pending)):
            self.briefings.show(text, values)

    def is_muted(self):
        return self.muted

    def is_music_playing(self):
        player = self.players.get("music")
        return bool(player and player.isPlaying() and not self.stopped)

    def music_selected(self):
        return not self.auto_paused and (self.music_wanted if self.muted else self.is_music_playing())

    def toggle_mute(self):
        self._set("muted", not self.muted)
        self.pose("mute" if self.watch.quiet(self) else "unmute")
        self.bubble("Quiet on the bridge." if self.muted else
                    "Hey, you can hear me again!" if self.voice else "Sound restored.")
        if not self.muted:
            self.event_cue("unmute")

    def toggle_voice(self):
        self._set("voice", not self.voice)
        self.pose("mute" if self.watch.quiet(self) else "unmute")
        self.bubble("Announcements on." if self.voice else "Announcements off.")

    def _set(self, key, value):
        if key=='muted' and value:
            film=getattr(getattr(self.window,'deck',None),'film',None)
            if film is not None:film.sound.quiet()
        setattr(self, key, value)
        if key in ('muted','voice','voiceGain'):
            if key == 'voice':
                self.watch.consent_known = True
            self.watch.channel(self, monotonic())
        elif key in ('mascot','motion') and not value:
            self.watch.reset_quiet()
        self.prefs.setValue("lyra/"+key, value)
        if key=='muted':
            self.intro_prefs.setValue('masterMuted',bool(value))
            self.intro_prefs.sync()
        if key=='voice':
            self.intro_prefs.setValue('voiceAllowed',bool(value))
            self.intro_prefs.sync()
        if key == "idleChatter":
            self.briefings.interrupt()
        if key == "pilotFacts" and not value:
            self.briefings.validate()
        if key == "mascot":
            self.doll.setVisible(value)
            self.sign.hide()
            self.place()
        if "voice" in self.players and (self.muted or (key == "voice" and not value)):
            self.players["voice"].stop()
        self._mix()
        if key=="muted":
            self._sync_music()
        self.changed.emit()

    def music_volume(self):
        return self.musicGain / 100 * self._music_factor * self._transport_gain

    def _gain_frame(self, factor):
        self._music_factor = factor
        if not self.stopped and "music" in self.outputs:
            self.outputs["music"].setVolume(self.music_volume())

    def _mix(self):
        # Only audible speech should lower the score. Resume from the current
        # level if a second announcement arrives during the return fade.
        target = .38 if self.voice_active and self.voiceGain else 1.0
        if getattr(self.window,'orbit_connected',False):
            cfg=self.window._cfg
            if self.voice_active and self.voiceGain and cfg.get('audio_ducking_enabled',True):
                target=max(0,min(100,cfg.get('audio_ducking_level',38)))/100.
            else:
                target=1.0
        if self.stopped or self.suspended or self.muted or not self.is_music_playing():
            self._duck.stop()
            self._music_target = self._music_factor = target
        elif target != self._music_target:
            self._duck.stop()
            self._music_target = target
            start = self._music_factor
            falling = target < start
            # Qt emits intermediate values even while a stopped animation is
            # being reconfigured. Keep those frames out of the audio output.
            with QSignalBlocker(self._duck):
                self._duck.setCurrentTime(0)
                self._duck.setDuration(85 if falling else 620)
                self._duck.setEasingCurve(QEasingCurve.Type.OutCubic if falling else QEasingCurve.Type.InOutSine)
                self._duck.setStartValue(start)
                self._duck.setEndValue(target)
            self._duck.start()
        for name, output in self.outputs.items():
            output.setMuted(self.muted or self.suspended)
            output.setVolume(self.music_volume() if name == "music" else getattr(self, name+"Gain") / 100)

    def _state_changed(self):
        player = self.players.get("voice")
        self.voice_active = bool(player and player.isPlaying() and not self.stopped)
        self.level = 0
        self._mix()
        self.changed.emit()

    @property
    def notice(self):
        # Render on demand so changing language also updates an existing warning.
        if self._notice == "playback":
            detail = self._notice_detail or tr("Check the selected audio device")
            return tr("Playback failed · {detail}", detail=detail)
        if self._notice == "file":
            return tr("Missing audio · {filename}", filename=self._notice_detail)
        return tr(self._notice) if self._notice else ""

    def _player(self, name):
        if self.stopped:
            return None
        if not self.enabled:
            if not self.notice:
                self._notice = "Silent preview"
                self.changed.emit()
            return None
        if name in self.players:
            return self.players[name]
        try:
            from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
        except ImportError:
            self._notice = "Qt Multimedia is unavailable"
            self._audio_failure(self.notice)
            self.changed.emit()
            return None
        output = self.outputs[name] = QAudioOutput(self)
        player = self.players[name] = QMediaPlayer(self)
        self._mix()
        player.setAudioOutput(output)
        player.errorOccurred.connect(self._error)
        if name == "music":
            player.setLoops(QMediaPlayer.Loops.Infinite.value)
            player.playbackStateChanged.connect(self._music_state)
            self.music_meter.attach(player)
        if name == "voice":
            player.playbackStateChanged.connect(self._state_changed)
            try:
                from PyQt6.QtMultimedia import QAudioBufferOutput, QAudioFormat
                fmt = QAudioFormat()
                fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
                fmt.setChannelCount(1)
                fmt.setSampleRate(22050)
                self.meter = QAudioBufferOutput(fmt, self)
                self.meter.audioBufferReceived.connect(self._speech)
                player.setAudioBufferOutput(self.meter)
            except (ImportError, AttributeError):
                self.meter = None
        return player

    def _music_state(self):
        self.changed.emit()

    def _audio_failure(self, detail):
        alerts = getattr(self.window, 'orbit_errors', None)
        if alerts is not None and not self.stopped:
            alerts.observed('Audio', detail, key='playback')

    def _error(self, error, message):
        if not self.stopped:
            self._notice, self._notice_detail = "playback", (message or "")[:74]
            self._audio_failure(message or self.notice)
            self.changed.emit()

    def _speech(self, buffer):
        # The decoder already has mono 16-bit samples. A sparse peak envelope
        # follows speech and closes the mouth on silence without microphone input.
        if self.voice_active and buffer.byteCount() >= 2:
            samples = memoryview(buffer.constData().asstring(buffer.byteCount())).cast("h")
            peak = max(abs(v) for v in samples[::7])
            self.level = max(self.level*.50, min(1., peak/9400))

    def _play(self, name, path):
        if self.suspended:
            return
        if not path.is_file():
            self._notice, self._notice_detail = "file", path.name
            self._audio_failure(self.notice)
            self.changed.emit()
            return
        player = self._player(name)
        if player is None:
            return
        self._notice = self._notice_detail = ""
        self._audio_failure('')
        url = QUrl.fromLocalFile(str(path))
        if player.source() != url:
            player.setSource(url)
        else:
            player.setPosition(0)
        player.play()

    @property
    def music_wanted(self):
        return self.intro_prefs.value('musicEnabled',True,type=bool)

    @property
    def auto_paused(self):
        return self.client_count>0 and not self._session_play and self.music_wanted

    def set_client_count(self, count):
        if self.stopped or count==self.client_count:
            return
        first_or_last=bool(count)!=bool(self.client_count)
        self.client_count=count
        if first_or_last:
            self._session_play=False
            self._sync_music(fade=True)
        self.changed.emit()

    def _transport_frame(self, gain):
        self._transport_gain=gain
        if not self.stopped and 'music' in self.outputs:
            self.outputs['music'].setVolume(self.music_volume())

    def _transport_finished(self):
        if self.auto_paused and self.is_music_playing():
            self.players['music'].pause()
        self.changed.emit()

    def _sync_music(self, *, fade=False):
        # A fade never writes preferences. Reversing it starts at the current gain.
        if not self._music_started or self.stopped:
            return
        self._transport.stop()
        player=self.players.get('music')
        if (self.suspended or self.muted or not self.music_wanted
                or getattr(self.window,'_close_in_progress',False)):
            if self.is_music_playing():player.pause()
            self._transport_frame(1.)
            return
        target=0. if self.auto_paused else 1.
        if not target and not self.is_music_playing():
            self._transport_frame(0.)
            return
        if target:
            path=HERE/(TRACKS[self.track]+'.mp3')
            if not fade:self._transport_frame(1.)
            if player is None or player.source()!=QUrl.fromLocalFile(str(path)):
                self._play('music',path)
            elif not player.isPlaying():
                player.play()
        if fade and self._transport_gain!=target:
            with QSignalBlocker(self._transport):
                self._transport.setCurrentTime(0)
                self._transport.setDuration(650 if target else 420)
                self._transport.setStartValue(self._transport_gain)
                self._transport.setEndValue(target)
            self._transport.start()
        elif not target and self.is_music_playing():
            player.pause()

    def start_music(self):
        if not self.enabled or self.stopped or self._music_started:
            return
        self._music_started=True
        self._sync_music()
        self.changed.emit()

    def _request_music(self, play):
        self._music_started=True
        self._session_play=bool(self.client_count and play)
        self.intro_prefs.setValue('musicEnabled',play)
        self.intro_prefs.sync()
        self._sync_music()
        self.changed.emit()

    def toggle_music(self):
        if self.stopped or self.suspended:
            return
        self._request_music(not self.music_selected())

    def choose_track(self, i):
        if self.stopped or self.suspended:
            return
        if i == self.track:
            self.toggle_music()
            self.changed.emit()
        else:
            self._set("track", i)
            self._request_music(True)

    def _feedback(self, cue, now):
        # Stay out of speech and rapid navigation. No synthetic fallback.
        if (self.muted or self.suspended or not self.fx or self.fxGain <= 0
                or (self.voice_active and self.voiceGain) or not self.enabled or self.stopped):
            return
        mixer=getattr(self.window,'mod_sounds',None)
        if mixer is None:return
        if cue in ('ui-arrive','ui-hold'):
            if now-self._last_notice_sound < .9:return
            self._last_notice_sound=now
        # A deliberate edition change follows the click even after a recent tab/hover.
        elif cue not in ('ui-open','ui-undock') and now-self.last_ui_sound < .40:
            return
        if cue=='ui-switch':
            if self._nav_alt:cue='ui-return'
            self._nav_alt=not self._nav_alt
        self.last_ui_sound=now
        mixer.play(cue)

    def sync_voice_language(self):
        # Finish the change without replaying the old announcement or touching music.
        current = _spoken_language()
        if self.stopped or self._speech_locale == current:
            return
        self._speech_locale = current
        self.last_line, self.last_speech = "", 0
        player = self.players.get("voice")
        if player is not None:
            player.stop()

    def _voice_path(self, line):
        # If both clips are absent, let _play report missing audio as usual.
        name = LINES[line] + ".mp3"
        localized = VOICE / _spoken_language() / name
        return localized if localized.is_file() else VOICE / "en" / name

    def preview(self):
        self.check_in("preview")

    def event_cue(self, key: str):
        if self.stopped or self.suspended:
            return
        now = monotonic()
        if key == "click":
            return
        if key == "switch":
            self.changed.emit()
            return
        if key == "tab":
            self._feedback("ui-switch", now)
            return
        if key in ('ui-open','ui-undock','ui-classic','ui-living'):
            self._feedback(key,now)
            return
        if key != "unmute":
            self.pose(key)
            if (not self.voice or not self.voiceGain) and key in ("done", "updateDone"):
                self._feedback("ui-arrive", now)
            elif key=="error" or (key=="updateFail" and (not self.voice or not self.voiceGain)):
                self._feedback("ui-hold",now)
        if key == "error" and not hasattr(self.window,"orbit_errors"):
            self.bubble("Check the launcher message.")
        if self.muted or not self.voice or key not in LINES:
            return
        self.sync_voice_language()
        if self.last_line == key and now - self.last_speech < 4:
            return
        # A quick success must supersede its own "starting" line. Otherwise the
        # only thing heard after a short update can be "Update in progress".
        completes = {"done": "launch", "updateDone": "update", "ready": "offline"}
        if (self.voice_active and key not in ("updateFail", "cancel", "offline")
                and completes.get(key) != self.last_line):
            return
        self.last_line, self.last_speech = key, now
        self._play("voice", self._voice_path(key))

    def check_in(self, line="checkIn"):
        if self.stopped or self.suspended:
            return
        self.sync_voice_language()
        if self.voice_active:
            self.players["voice"].stop()
            return
        self.pose("hello")
        self.last_line = ""
        if self.muted or not self.voice:
            self.bubble("Quiet on the bridge.")
        else:
            self._play("voice", self._voice_path(line))

    def stop(self):
        if self.stopped:
            return
        self.stopped = True
        film = getattr(getattr(self.window, "deck", None), "film", None)
        if film:
            film.close()
        if getattr(self.window, 'orbit_errors', None) is not None:
            self.window.orbit_errors.stop()
        self._transport.stop()
        self._duck.stop()
        self.shortcuts.close()
        self.briefings.timer.stop()
        self.window._unwatch_ui(self.briefings)
        self.window.removeEventFilter(self)
        if self.dialog is not None:
            self.dialog.close()
        self.fade.stop()
        self.doll.hide()
        self.sign.hide()
        # Drop FFmpeg sources and outputs while their QObjects are still alive.
        # Linux Qt 6.12 could abort at deferred destruction with meters attached.
        for player in self.players.values():
            player.stop()
            player.setSource(QUrl())
            if hasattr(player, "audioBufferOutput") and player.audioBufferOutput() is not None:
                player.setAudioBufferOutput(None)
            if player.audioOutput() is not None:
                player.setAudioOutput(None)
        self.changed.emit()

    def open_controls(self):
        if self.dialog is not None:
            self.dialog.raise_()
            return
        dialog = self.dialog = QDialog(self.window)
        dialog.setObjectName("orbitSound")
        dialog.setWindowTitle("LYRA  ·  Sound & companion")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setStyleSheet("QDialog {background: #091522;}")
        box = QVBoxLayout(dialog)
        box.setContentsMargins(0,0,0,0)
        panel = self.panel(dialog)
        bind(dialog)
        room = dialog.screen().availableGeometry().height() - 68
        if panel.sizeHint().height() > room:
            scroll = QScrollArea(dialog)
            scroll.setWidgetResizable(True)
            scroll.setWidget(panel)
            box.addWidget(scroll)
            dialog.resize(panel.sizeHint().width()+29, max(260,room))
        else:
            box.addWidget(panel)
        dialog.finished.connect(self._closed)
        dialog.open()
        if self.picker is None and self.voice and not self.muted and not self.voice_active:
            self.check_in()

    def _closed(self):
        self.dialog = None

    def panel(self, parent) -> QWidget:
        return _Mixer(self, parent)


# Waveform samples from the preview's score index.
_WAVES = (
    (144, "313a34303d414c4344444d58424d4d414d4358535b4346403132322c36333f433f404c4c4657514a565f484e4d464d5045484238433c435945373e34"),
    (115, "4238453b4c4b55544b3654504e5e40635d5147335e4c4d4c3a5c4a4c574c393f393c35393c3d463d54564d5e465c49524b41524b4c493c5248463843"),
    (144, "3c494543434a42434b3741534c534c4d544f413f484c49634d4f5b43494f4f53514951474e41494a4a50504d4e524f5150524b494a424a39453c593a"),
)


def _clock(s):
    return f"{s//60}:{s%60:02}"


class _Track(QPushButton):
    def __init__(self, owner, index):
        super().__init__()
        self.owner, self.index = owner, index
        self.duration, wave = _WAVES[index]
        self.wave = bytes.fromhex(wave)
        self.setMinimumWidth(156)
        self.setObjectName("lyraScore")
        self.setFixedHeight(81)
        self.clicked.connect(lambda: owner.choose_track(index))

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        highlight = QColor(getattr(self.owner.window, "orbit_accent", "#87dfff"))
        active = self.index == self.owner.track
        player = self.owner.players.get("music")
        elapsed = player.position()//1000 if active and player else 0
        p.setPen(QColor("#f0f8ff"))
        font = p.font()
        font.setPixelSize(13)
        font.setBold(True)
        p.setFont(font)
        # Track titles are also the proper names of the source recordings.
        title = p.fontMetrics().elidedText(TRACKS[self.index],Qt.TextElideMode.ElideRight,self.width()-40)
        p.drawText(12, 21, title)
        p.setBrush(highlight if active else QColor("#9eb6c5"))
        p.setPen(Qt.PenStyle.NoPen)
        if active and self.owner.is_music_playing():
            p.drawRect(self.width()-22, 11, 3, 10)
            p.drawRect(self.width()-15, 11, 3, 10)
        else:
            p.drawPolygon(_poly([(self.width()-21,11),(self.width()-12,16),(self.width()-21,21)]))
        font.setPixelSize(11)
        font.setBold(False)
        p.setFont(font)
        p.setPen(highlight if active else QColor("#9eb6c5"))
        p.drawText(12, 39, (_clock(elapsed)+"  /  " if active else "")+_clock(self.duration))
        count = (self.width()-24)//3
        for j in range(count):
            height = max(3, (self.wave[j*len(self.wave)//count]-38)*.43)
            shade = highlight if active and j/count < elapsed/self.duration else QColor("#59869d" if active else "#395263")
            p.fillRect(QRectF(12+j*3,59-height/2,1.8,height), shade)
        p.end()


class _VoiceMeter(QWidget):
    """Short history of the same decoded voice envelope that moves Lyra's lips."""
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.setFixedSize(72, 22)
        self.setStyleSheet("background:transparent")
        self.levels = []
        self.timer = QTimer(self, interval=46)
        self.timer.timeout.connect(self.sample)
        owner.changed.connect(self.sync)

    def sync(self):
        if self.isVisible() and self.owner.voice_active and self.owner.animated:
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()
            self.levels.clear()
            self.update()

    def showEvent(self, e):
        self.sync()

    def hideEvent(self, e):
        self.timer.stop()
        self.levels.clear()

    def sample(self):
        self.levels = self.levels[-17:] + [self.owner.level]
        self.update()

    def paintEvent(self, e):
        if not self.levels:
            return
        painter = QPainter(self)
        color = QColor(getattr(self.owner.window, "orbit_accent", "#84dfff"))
        for j, v in enumerate(reversed(self.levels)):
            color.setAlpha(246 - 10*j)
            h = max(1, round(10*v))
            painter.fillRect(69-4*j, 11-h, 2, 2*h, color)
        painter.end()


class _Banner(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.setFixedHeight(154)
        self.owner = owner
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 14, 0)
        row.setSpacing(12)
        self.mascot = _Doll(owner, self)
        self.mascot.setFixedSize(148,148)
        row.addWidget(self.mascot)
        info = QVBoxLayout()
        info.setSpacing(5)
        info.addStretch()
        info.addWidget(QLabel("L A U N C H E R   V O I C E", objectName="eyebrow"))
        title = QHBoxLayout()
        title.setSpacing(11)
        title.addWidget(QLabel("LYRA", objectName="title"))
        self.meter = _VoiceMeter(owner)
        title.addWidget(self.meter)
        title.addStretch()
        info.addLayout(title)
        self.line = QLabel()
        info.addWidget(self.line)
        buttons = QHBoxLayout()
        self.listen = QPushButton("Hear LYRA")
        self.listen.clicked.connect(owner.preview)
        self.greet = QPushButton("Check in")
        self.greet.clicked.connect(lambda: owner.check_in())
        buttons.addWidget(self.listen)
        buttons.addWidget(self.greet)
        buttons.addStretch()
        info.addLayout(buttons)
        info.addStretch()
        row.addLayout(info, 1)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 9, 9)
        p.setClipPath(path)
        import empires
        race=getattr(self.owner.window,'empire','Amarr')
        empires.draw(p,QRectF(self.rect()),race,getattr(self.owner.window,'special',False),center=.845)
        overlay = QLinearGradient(0,0,self.width(),0)
        for t,opacity in ((0,105),(.23,185),(.35,245),(.62,225),(.82,72),(1,105)):
            overlay.setColorAt(t,empires.alpha(empires.PALETTES[race][1],opacity))
        p.fillRect(self.rect(),overlay)
        p.end()


class _Level(QSlider):
    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class _Mixer(QWidget):
    def __init__(self, owner, parent):
        super().__init__(parent)
        self.owner = owner
        self.setObjectName("lyraMixer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setProperty("ownPalette", True)
        self._mixer_style="""
            QWidget#lyraMixer {background:#0b1825; border:1px solid #293e53; border-radius:12px}
            QLabel {color:#b4cadb; background:transparent; border:none; font-size:13px}
            QLabel#eyebrow {color:ACCENT; font-size:10px; font-weight:600; letter-spacing:1px}
            QLabel#title {color:#f3f9ff; font-size:25px; font-weight:650; letter-spacing:2px}
            QPushButton {color:#ccddea; background:#102436; border:1px solid #304658;
                border-radius:6px; font-size:13px; padding:6px 11px; min-height:16px}
            QPushButton#lyraScore {min-height:79px;max-height:79px;padding:0;}
            QPushButton:hover, QPushButton:focus {border-color:ACCENT; color:white; background:#1b3447}
            QPushButton:checked {color:ACCENT; border-color:ACCENT; background:#163144}
            QPushButton#motionSwitch {padding:6px 8px; color:#d5dce1;}
            QPushButton#motionSwitch:!checked {background:#0b1825; border-color:#304658;}
            QPushButton#motionSwitch:checked {color:ACCENT; border-color:ACCENT;}
            QPushButton#motionSwitch:focus {border-style:dashed;}
            QPushButton:disabled {color:#708998; border-color:#223545}
            QSlider {min-height:20px; background:transparent}
            QSlider::groove:horizontal {height:4px; background:#233e51; border-radius:2px}
            QSlider::sub-page:horizontal {background:ACCENT; border-radius:2px}
            QSlider::handle:horizontal {background:#e8f7ff; width:12px; margin:-4px 0; border-radius:6px}
        """
        self.accent=None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        self.banner = _Banner(owner)
        layout.addWidget(self.banner)
        header = QHBoxLayout()
        header.addWidget(QLabel("AUDIO MIX", objectName="eyebrow"))
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setWordWrap(True)
        header.addWidget(self.notice, 1)
        self.master = QPushButton()
        self.master.clicked.connect(owner.toggle_mute)
        header.addWidget(self.master)
        layout.addLayout(header)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        self.levels = {}
        for i, (name, title, _, _) in enumerate(CHANNELS):
            label = QLabel(title)
            level = _Level(Qt.Orientation.Horizontal)
            level.setRange(0,100)
            level.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            level.valueChanged.connect(lambda value, n=name: owner._set(n+"Gain", value))
            value = QLabel()
            value.setFixedWidth(42)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            toggle = QPushButton()
            toggle.setMinimumWidth(76)
            toggle.setCheckable(True)
            if name == "music":
                toggle.clicked.connect(owner.toggle_music)
            else:
                toggle.clicked.connect(lambda checked, n=name: owner._set(n, checked))
            self.levels[name] = level, value, toggle
            for col, widget in enumerate((label,level,value,toggle)):
                grid.addWidget(widget,i,col)
        grid.setColumnStretch(1,1)
        layout.addLayout(grid)
        self.tracks = []
        layout.addSpacing(1)
        layout.addWidget(QLabel("ORIGINAL SCORE", objectName="eyebrow"))
        row = QHBoxLayout()
        for i in range(len(TRACKS)):
            button = _Track(owner, i)
            button.setCheckable(True)
            row.addWidget(button, 1)
            self.tracks.append(button)
        layout.addLayout(row)
        layout.addSpacing(1)
        layout.addWidget(QLabel("COMPANION", objectName="eyebrow"))
        row = QHBoxLayout()
        self.show_doll = QPushButton("Show LYRA")
        self.show_doll.setCheckable(True)
        self.show_doll.clicked.connect(lambda checked: owner._set("mascot",checked))
        self.motion = QPushButton(objectName='motionSwitch')
        self.motion.setIconSize(QSize(26,14))
        self._switch_state = None
        self.motion.setCheckable(True)
        self.motion.clicked.connect(lambda checked: owner.window.motion_change(not checked)
                                    if hasattr(owner.window, "motion_change") else owner._set("motion",checked))
        reset = QPushButton("Reset position")
        reset.clicked.connect(owner.reset_position)
        self.pilots = QPushButton()
        self.pilots.setCheckable(True)
        self.pilots.clicked.connect(lambda checked: owner._set("pilotFacts", checked))
        self.chatter = QPushButton()
        self.chatter.setCheckable(True)
        self.chatter.clicked.connect(lambda checked: owner._set("idleChatter", checked))
        for button in (self.show_doll, self.motion, reset):
            row.addWidget(button, 1)
        layout.addLayout(row)
        row = QHBoxLayout()
        for button in (self.pilots,self.chatter):
            row.addWidget(button, 1)
        layout.addLayout(row)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        owner.changed.connect(self.sync)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.tick)
        self.sync()

    def showEvent(self, e):
        self.sync()

    def hideEvent(self, e):
        self.clock.stop()

    def tick(self):
        if self.isVisible():
            self.tracks[self.owner.track].update()

    def sync(self):
        o = self.owner
        accent = QColor(getattr(o.window, "orbit_accent", "#84dfff")).name()
        if self.accent != accent:
            from wardrobe import color_set
            colors=color_set(getattr(o.window,'empire','Amarr'))
            qss=self._mixer_style.replace('ACCENT',accent)
            for original,key in (('#0b1825','bg'),('#293e53','border'),('#102436','card'),('#304658','border'),('#1b3447','border'),('#163144','card'),('#233e51','border')):
                qss=qss.replace(original,colors[key])
            self.setStyleSheet(qss)
            self.banner.update()
            self.accent = accent
        self.notice.setText(o.notice or (tr("All launcher sound is muted") if o.muted else ""))
        self.master.setText(tr("Unmute") if o.muted else tr("Mute all"))
        from briefings import HELP
        self.pilots.setText(tr("Pilot facts"))
        self.pilots.setToolTip(tr(HELP))
        self.pilots.setChecked(o.pilotFacts)
        self.chatter.setText(tr("Idle chatter"))
        self.chatter.setChecked(o.idleChatter)
        self.show_doll.setChecked(o.mascot)
        self.motion.setChecked(o.animated)
        state = (o.animated, accent, tr("Animations"), tr("On") if o.animated else tr("Off"))
        if state != self._switch_state:
            self._switch_state = state
            self.motion.setIcon(_switch_icon(o.animated,accent))
            label = f"{state[2]}  ·  {state[3]}"
            self.motion.setText(label)
            self.motion.setAccessibleName(label)
        self.banner.listen.setEnabled(o.voice and not o.muted)
        self.banner.greet.setEnabled(o.voice and not o.muted and not o.voice_active)
        self.banner.listen.setText(tr("Stop") if o.voice_active else tr("Hear LYRA"))
        self.banner.line.setText(tr("Transmitting…") if o.voice_active else
                                 tr("Announcements on.") if o.voice and o.voiceGain and not o.muted
                                 else tr("Quiet on the bridge."))
        for name, _, volume, action in CHANNELS:
            slider, value, toggle = self.levels[name]
            slider.setAccessibleName(tr(volume))
            toggle.setAccessibleName(tr(action))
            n = getattr(o, name+"Gain")
            slider.blockSignals(True)
            slider.setValue(n)
            slider.blockSignals(False)
            value.setText(f"{n}%")
            active = o.music_selected() if name == "music" else getattr(o, name)
            toggle.setChecked(active)
            toggle.setText((tr("Pause") if active else tr("Play")) if name == "music" else (tr("On") if active else tr("Off")))
        for i,track in enumerate(self.tracks):
            track.setAccessibleName(tr("Play or pause {track}", track=TRACKS[i]))
            track.setChecked(i == o.track)
            track.update()
        if self.isVisible() and o.is_music_playing():
            self.clock.start(500)
        else:
            self.clock.stop()
