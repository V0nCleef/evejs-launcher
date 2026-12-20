"""The launcher plays packaged effects only."""
import hashlib,sys,wave,io,json
from functools import lru_cache
from pathlib import Path
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication
from orbit_i18n import tr

CONSOLE={'ui-switch':'warp','ui-return':'warp','ui-arrive':'ready','ui-hold':'hold',
         'ui-classic':'hover1','ui-living':'hover2','ui-open':'glide','ui-undock':'undock'}

@lru_cache(maxsize=1)
def console_clips():
    """Local, mastered effects. Keep independent of the music controls."""
    root=Path(__file__).with_name('art')/'console'
    try:
        manifest=json.loads((root/'receipt.json').read_text('utf8'))['clips']
    except (OSError,ValueError,KeyError):return {}
    result={}
    for cue,name in CONSOLE.items():
        try:
            path=root/(name+'.wav')
            if path.stat().st_size>100000:continue
            data=path.read_bytes()
            if hashlib.sha256(data).hexdigest()!=manifest[name]['sha256']:continue
            with wave.open(io.BytesIO(data),'rb') as clip:
                if clip.getparams()[:3]!=(1,2,48000) or clip.getcomptype()!='NONE':continue
                pcm=clip.readframes(48000)
                if len(pcm)==clip.getnframes()*2 and pcm:result[cue]=pcm
        except (OSError,wave.Error,EOFError,KeyError,ValueError):continue
    return result

class ModSounds(QObject):
    def __init__(self,w,clips):
        super().__init__(w)
        self.lyra=w.lyra
        self.console=console_clips()
        self.clips=clips
        self.controller=w._audio_controller._game_cues
        self.player=None
        self.player_factory=None
        self.closed=False
        self.lyra.changed.connect(self.sync)
        QApplication.instance().aboutToQuit.connect(self.shutdown)
    def sync(self):
        lyra=self.lyra
        self.volume=lyra.fxGain/100
        self.silent=lyra.stopped or lyra.suspended or lyra.is_muted() or not lyra.fx or not self.volume
        if self.player is not None and not self.closed:
            self.player.set_volume(self.volume)
            if self.silent:self.player.stop()
    def costume_change(self):
        # A visual easter egg must stay quiet if the optional game cache is absent.
        from time import monotonic
        clips=self.clips if self.clips is not None else getattr(self.controller,'_clips',{})
        if self.closed or not clips or not clips.get('departure'):return
        self.sync()
        if self.silent:return
        now=monotonic()
        if now-getattr(self,'_last_change',-1.)<.30:return
        self._last_change=now
        self.play('departure')
    def play(self,cue):
        if self.closed:return
        self.sync()
        if self.silent or (not self.lyra.enabled and not self.player_factory):return
        if cue in CONSOLE:
            data=self.console.get(cue)
            if not data:return
        else:
            data=(self.clips if self.clips is not None else self.controller._clips).get(cue)
        if not data:
            self.lyra.bubble("Mod sound output unavailable.")
            return
        if self.player is None:
            try:
                from src.audio.game_pcm import GameAudio
                self.player=(self.player_factory or GameAudio)(self,volume=self.volume)
            except Exception:
                self.lyra.bubble("Mod sound output unavailable.")
                return
        self.player.play(data)
    def shutdown(self):
        if self.closed:return
        self.closed=True
        if self.player is not None:self.player.shutdown()

