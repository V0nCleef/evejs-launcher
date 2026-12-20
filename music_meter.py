"""Five compact title-bar bands from the music player's own decoded PCM."""
from math import sqrt

from PyQt6.QtCore import QEvent, QObject, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QToolTip
from orbit_icons import tool_icon
from orbit_i18n import tr

_SILENT = (0.,) * 5


class MusicMeter(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.button = self.output = None
        self.signature = None
        self._wheel_units = 0
        self.timer = QTimer(self, interval=50)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.reset()

    def bind(self, button):
        if self.button is button:return
        if self.button is not None:
            self.button.removeEventFilter(self)
        else:
            self.owner.window.installEventFilter(self)
            self.owner.changed.connect(self.sync)
        self._wheel_units=0
        self.signature=None
        self.button = button
        button.installEventFilter(self)
        self.sync()

    def attach(self, player):
        if self.button is None:
            return
        try:
            from PyQt6.QtMultimedia import QAudioBufferOutput, QAudioFormat
            fmt = QAudioFormat()
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            fmt.setChannelCount(1)
            fmt.setSampleRate(11025)
            self.output = QAudioBufferOutput(fmt, self)
            self.output.audioBufferReceived.connect(self._receive)
            player.setAudioBufferOutput(self.output)
            player.sourceChanged.connect(self.reset)
        except (ImportError, AttributeError):
            # Playback still works on older Qt without decoded buffer taps.
            self.output = None

    def eventFilter(self, obj, event):
        from PyQt6 import sip
        if sip.isdeleted(self.owner.window):
            return False
        if obj is self.button:
            if event.type() == QEvent.Type.Wheel:
                self.adjust_volume(event)
                QToolTip.showText(obj.mapToGlobal(obj.rect().bottomLeft()),
                                  self.volume_label(), obj, obj.rect(), 1100)
                return True
            if event.type() == QEvent.Type.Leave:
                self._wheel_units = 0
        if event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.WindowStateChange):
            self.sync()
        return False

    def volume_label(self):
        return f"{tr('Music volume')}  {self.owner.musicGain}%"

    def adjust_volume(self, event):
        # 120 angle units per wheel notch. Accumulate finer touchpad movement.
        delta = event.angleDelta().y() or event.pixelDelta().y() * 3
        if self._wheel_units * delta < 0 or event.phase() == Qt.ScrollPhase.ScrollBegin:
            self._wheel_units = 0
        self._wheel_units += delta
        change = int(self._wheel_units / 60)
        self._wheel_units -= change * 60
        level = max(0, min(100, self.owner.musicGain + change))
        if level != self.owner.musicGain:
            self.owner._set('musicGain', level)
        event.accept()

    def reset(self):
        self.timer.stop()
        self.levels = self.pending = _SILENT
        self.filters = (0.,) * 4

    def _active(self):
        o = self.owner
        return (o.is_music_playing() and not o.muted and o.musicGain > 0
                and not getattr(o.window, "_pref_reduced", False)
                and self.button.isVisible() and not o.window.isMinimized())

    def _receive(self, buffer):
        if not self._active() or buffer.byteCount() < 2:
            return
        samples = memoryview(buffer.constData().asstring(buffer.byteCount())).cast("h")
        # Adjacent low-pass differences split the mono stream into five broad
        # regions around 100, 300, 900 and 2700 Hz. Never retain audio buffers.
        a, b, c, d = self.filters
        bass = low = mid = high = air = 0.
        for value in samples:
            a += .055 * (value - a)
            b += .157 * (value - b)
            c += .401 * (value - c)
            d += .785 * (value - d)
            bass += a*a
            low += (b-a)*(b-a)
            mid += (c-b)*(c-b)
            high += (d-c)*(d-c)
            air += (value-d)*(value-d)
        self.filters = a, b, c, d
        # Use the fader and speech ducking, with a perceptual response so
        # dynamics still register in the icon's nine pixels of travel.
        scale = sqrt(self.owner.music_volume() / len(samples)) / 32768
        def level(energy, weight):
            amplitude = sqrt(energy) * scale * weight
            if amplitude < .0005:
                return 0.
            power = (amplitude / .033) ** 1.75
            return power / (1. + power)
        energy = bass, low, mid, high, air
        self.pending = tuple(max(old, level(e, k)) for old, e, k in
                             zip(self.pending, energy, (1., 1.6, 2., 2.6, 4.)))
        if any(self.pending) and not self.timer.isActive():
            self.timer.start()

    def _tick(self):
        if not self._active():
            self.sync()
            return
        self.levels = tuple(max(current, previous - .16)
                            for current, previous in zip(self.pending, self.levels))
        self.pending = _SILENT
        if not any(self.levels):
            self.timer.stop()
        self._icon()

    def sync(self):
        if not self._active():
            self.reset()
        playing = self.owner.music_selected()
        label = tr("Pause music") if playing else tr("Play music")
        detail = tr("Only the soundtrack is affected.")
        if self.owner.muted:
            detail = tr("All audio is muted.")
        elif self.owner.auto_paused:
            detail = tr("Music paused for EVE · Clients running: {n}",n=self.owner.client_count)
            label = tr("Play during this session")
        elif not self.owner.musicGain:
            detail = tr("Music volume is zero.")
        detail += "\n" + self.volume_label() + " · " + tr("Scroll to adjust music volume.")
        tip = label + "\n" + detail
        if self.button.toolTip() != tip:
            self.button.setAccessibleName(label)
            self.button.setAccessibleDescription(detail)
            self.button.setToolTip(tip)
        self._icon()

    def _icon(self):
        o = self.owner
        playing = o.music_selected()
        quiet = o.muted or not o.musicGain
        color = getattr(getattr(o.window,"theme_intro",None), "ink", None) or getattr(o.window,"orbit_accent","#84dfff")
        if quiet:
            bars = (0,) * 5
        elif getattr(o.window, "_pref_reduced", False) or self.output is None:
            bars = (3, 6, 8, 5, 3)  # Static playing symbol.
        else:
            bars = tuple(round(v * 9) for v in self.levels)
        signature = (playing, quiet, color, bars, o.auto_paused)
        if self.signature == signature:
            return
        self.signature = signature
        if not playing:
            self.button.setIcon(tool_icon("in-flight" if o.auto_paused else "pause"))
            return
        image = QPixmap(66, 66)
        image.setDevicePixelRatio(3)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        ink = QColor(color)
        if quiet:
            ink.setAlpha(116)
        p.setBrush(ink)
        for i, height in enumerate(bars):
            p.drawRoundedRect(QRectF(1.7 + 4*i, 9.7 - height, 2.6, 2.6 + 2*height), 1.3, 1.3)
        p.end()
        self.button.setIcon(QIcon(image))
