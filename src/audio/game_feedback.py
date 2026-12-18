"""Play packaged effects without relying on a configured profile or client."""
from PyQt6.QtCore import QObject
from .game_cues import packaged_cues
from .settings import _bool, _percent


class GameCueController(QObject):
    def __init__(self, audio, settings, *, player_factory=None):
        super().__init__(audio)
        self.audio = audio
        self._player_factory = player_factory
        self._player = None
        self._closed = False
        self._clips = dict(packaged_cues())
        self.error = "" if len(self._clips) == 2 else "Packaged effect missing or changed."
        audio.master_muted_changed.connect(self._mute_changed)
        self.apply_settings(settings)

    def apply_settings(self, settings):
        self.enabled = _bool(settings, "audio_sound_effects_enabled", True)
        self.volume = _percent(settings, "audio_sound_effects_volume", 65) / 100
        if not self.enabled or not self.volume:
            self.stop()
        elif self._player is not None:
            self._player.set_volume(self.volume)

    def _mute_changed(self, muted):
        if muted:
            self.stop()

    def play(self, cue):
        if self._closed or not self.enabled or not self.volume or self.audio.master_muted or cue not in self._clips:
            return False
        if self._player is None:
            from .game_pcm import GameAudio
            try:
                self._player = (self._player_factory or GameAudio)(self, volume=self.volume)
            except Exception as exc:
                self.error = str(exc) or type(exc).__name__
                return False
        self._player.play(self._clips[cue])
        return True

    def stop(self):
        if self._player is not None:
            self._player.stop()

    def shutdown(self):
        if not self._closed:
            self._closed = True
            self._clips.clear()
            if self._player is not None:
                self._player.shutdown()
