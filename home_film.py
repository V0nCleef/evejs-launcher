"""Silent local Home films."""
from bisect import bisect_right
from dataclasses import dataclass
import json
from pathlib import Path
import random
from time import monotonic

from PyQt6.QtCore import QObject, QEvent, QRectF, QTimer, QUrl, Qt
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PyQt6.QtWidgets import QApplication
import empires
import hashlib, re, stat
from PyQt6.QtGui import QImageReader
ROOT=Path(__file__).resolve().parent/'art'/'films'
APPROVED={'Amarr': {'Punisher': {'.mp4': 'ab461f4569a591c75e68b4b0e1a5cf23d232b2b408e1328117fa1a12547a8fb9', '.webp': 'f296eb8cd4273750fb86faddb9039e32664525813ca084c9c7db94272029a8e8', '-last.webp': '74eb59fc97bf2cbd3a18a8cd022c2fc1aa415e18515422eca289aa3ab1c0af6d', '.json': '90d472dc9cde58c74534ee074eccadde5bf5520847175f0b99b4d4fc6acb4f9d'}}, 'Caldari': {'Kestrel': {'.mp4': 'c4c098194a27dd65778c94b23eec4d016a34fa2a1eff3349a65512d0400b0fed', '.webp': 'c55e122227e64142e62f4ef63159f4667d3abd14cc6cb59b3c20f26516e914f2', '-last.webp': 'd3b7138867bee18175dca4cb6c15823e2adbe3f0a57b67da5f864d37cd3ca74d', '.json': '4657d0138620d07322196e5050c09a5eac176b8c839eca327e5e6f504d943c46'}}, 'Gallente': {'Incursus': {'.mp4': 'f87d84f89224fecb752dabcc44a558506e965b4a89653ba06a5ee87ae35fbc92', '.webp': '1da6d0ad24a74e89a6a4cd6fab3f473e3a7cd37c130ca9e522bf28b68a33a4a5', '-last.webp': '15ef3d073f5c244fa3910994bd81167aff2f2640c9dfa016d086da1dc26b1991', '.json': '831363f056b0566411695652cc6f4488cc513c9c773a92b6ccb8cafa2dd74564'}}, 'Minmatar': {'Rifter': {'.mp4': '91700b43e94c52728c05e5273f84ddfd3022ee73f2d48139f74d7ab4ead182a7', '.webp': 'b9b26493d38425214386e2569ce30bdace05a478f64f716c67f6bd33c5f2ff18', '-last.webp': 'f6c44853c56c99cc50de8d4daf941842c639d0a11490c01df845370fb7caddb2', '.json': '269ea489457201718c45a2b99c8bd6d69283c5a0aef27570da57fe207196aa42'}}}
HASHES={n:d for titles in APPROVED.values() for n,d in titles.items()}

def stamp(path):
    item=path.lstat()
    if (not stat.S_ISREG(item.st_mode) or item.st_nlink!=1 or getattr(item,'st_file_attributes',0)&0x400
            or path.resolve(strict=True)!=path):
        raise ValueError('Unsafe file '+path.name)
    return (item.st_dev,item.st_ino,item.st_size,item.st_mtime_ns)

def parse(raw):
    def pairs(seq):
        doc={}
        for k,v in seq:
            if k in doc:raise ValueError('Repeated field')
            doc[k]=v
        return doc
    return json.loads(raw.decode('utf-8-sig'),object_pairs_hook=pairs)

def checked(path,limit,expected):
    before=stamp(path)
    if not 0<before[2]<=limit:raise ValueError('Size '+path.name)
    if type(expected)!=str or not re.fullmatch('[0-9a-f]{64}',expected):raise ValueError('Missing SHA')
    with path.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest()
    if stamp(path)!=before or h!=expected:raise ValueError('Changed '+path.name)
    return before

@dataclass(frozen=True)
class Shot:
    start: int
    focus: tuple
    safe: tuple


def shots(data):
    if data["fps"] != 24 or data["frames"] != 1440 or not 1 <= len(data["shots"]) <= 64:
        raise ValueError("Expected a 60-second film at 24 fps")
    out = []
    for row in data["shots"]:
        n = row["startFrame"]
        x, y = row["focus"]
        l, t, r, b = row["safe"]
        if not (type(n) is int and (out[-1].start < n if out else n == 0) and n < 1440
                and abs(row["startMs"] - n*1000/24) <= 1
                and all(type(v) in (float, int) for v in (x,y,l,t,r,b))
                and 0 <= l < r <= 1 and 0 <= t < b <= 1 and l <= x <= r and t <= y <= b):
            raise ValueError("Invalid Home shot")
        out.append(Shot(n, (x, y), (l, t, r, b)))
    return tuple(out)


def placement(w, h, controls, shot):
    """Fit the protected area alongside the title, either above or right of the buttons."""
    x,y = shot.focus
    l,t,r,b = shot.safe
    candidates = []
    for left,bottom in ((w*.52, min(h-6, controls.top()-8)),
                        (max(w*.52, controls.right()+10), h-6)):
        if left >= w-10 or bottom <= 6:
            continue
        width = min(max(w, h*4), (w-10-left)/(r-l), 4*(bottom-6)/(b-t))
        height = width/4
        dx = max(left-l*width, min(.695*w-x*width, w-10-r*width))
        dy = max(6-t*height, min(.48*h-y*height, bottom-b*height))
        area = QRectF(dx, dy, width, height)
        distance = abs(dx+x*width-.695*w) + abs(dy+y*height-.48*h)
        candidates.append((width-.8*distance, area))
    return max(candidates, key=lambda a:a[0])[1] if candidates else QRectF()


LENGTH=60.
DISSOLVE=.5

def load(name):
    if not name or not name.isascii() or not name.isalnum():raise ValueError('Unexpected title')
    folder=ROOT.resolve(strict=True)
    if folder!=ROOT.absolute():raise ValueError('Film folder changed')
    paths={}
    for ext,limit in (('.mp4',512<<20),('.json',32768),('.webp',24<<20),('-last.webp',24<<20)):
        path=folder/(name+ext)
        checked(path,limit,HASHES[name][ext])
        paths[ext]=path
    timeline=shots(parse(paths['.json'].read_bytes()))
    poster=None
    for ext in ('.webp','-last.webp'):
        reader=QImageReader(str(paths[ext]),b'webp')
        size=reader.size()
        if (size.width(),size.height()) not in ((1920,480),(3520,880)) or reader.supportsAnimation():
            raise ValueError('Poster size')
        image=reader.read()
        if image.isNull() or image.size()!=size:raise ValueError('Bad poster')
        if poster is None:poster=image
        elif size!=poster.size():raise ValueError('Wrong end frame')
    return paths['.mp4'],poster,timeline,image

class Cycle:
    def __init__(self):
        self.bag=[]
        self.last=None
    def take(self,titles,failed):
        valid=list(dict.fromkeys(n for n in titles if n not in failed))
        if not valid:return None
        self.bag=[n for n in self.bag if n in valid]
        if not self.bag:
            self.bag=valid[:]
            random.shuffle(self.bag)
            if len(self.bag)>1 and self.bag[-1]==self.last:
                self.bag[0],self.bag[-1]=self.bag[-1],self.bag[0]
        self.last=self.bag.pop()
        return self.last

class Clip(QObject):
    def __init__(self,owner,name,record):
        super().__init__(owner)
        self.owner,self.name=owner,name
        self.path,self.poster,self.timeline,self.closing=record
        self.frame=None
        self.us=0
        self.bad=False
        self.finished=False
        self.player=self.sink=None
        self.timeout=QTimer(self,singleShot=True,interval=8000)
        self.timeout.timeout.connect(self.fail)

    def start(self,warm=False):
        if self.bad or self.finished or not self.owner.visible():return
        try:
            if self.player is None:
                from PyQt6.QtMultimedia import QMediaPlayer,QVideoSink
                player=self.player=QMediaPlayer(self)
                self.sink=QVideoSink(player)
                self.sink.videoFrameChanged.connect(self.receive)
                player.setVideoSink(self.sink)
                player.mediaStatusChanged.connect(self.status)
                player.errorOccurred.connect(self.fail)
                if self.name in self.owner.sound.titles:
                    for signal in (player.playingChanged, player.tracksChanged,
                                   player.activeTracksChanged, player.hasAudioChanged):
                        signal.connect(self.owner.sound.sync)
                player.setSource(QUrl.fromLocalFile(str(self.path)))
                if self.bad:return
                if warm:
                    # Ask Qt for the first frame, without advancing this title.
                    self.timeout.start()
                    player.pause()
                    return
            if not warm and not self.player.isPlaying():
                self.timeout.start()
                self.player.play()
            elif warm and self.frame is None and not self.timeout.isActive():
                self.timeout.start()
        except (RuntimeError,ImportError,OSError):self.fail()

    def status(self,status):
        if self.bad or self.player is None:return
        if status==self.player.MediaStatus.EndOfMedia:
            if self.frame is None or self.us<59_000_000:return self.fail()
            self.finished=True
            if self is self.owner.current and not self.owner.has_next():
                self.frame=(self.closing,self.timeline[-1])
                self.owner.previous=None
                self.owner.pause()
                self.owner.redraw()
            self.owner.sound.quiet(self)
            self.timeout.stop()
            self.owner.pending.start()

    def fail(self,*_):
        if self.bad:return
        self.bad=True
        self.owner.sound.quiet(self)
        self.owner.failed.add(self.name)
        self.timeout.stop()
        self.owner.pending.start()

    def receive(self,frame):
        if self.bad or self.finished or self.player is None or not frame.isValid():return
        if not self.owner.visible() and self is not self.owner.next_clip:return
        if (frame.size()!=self.poster.size()
                or (self.name not in self.owner.sound.titles and (self.player.hasAudio() or self.player.audioTracks()))
                or self.player.duration() not in (0,60000)):
            return self.fail()
        image=frame.toImage()
        if image.isNull():return self.fail()
        self.us=max(0,frame.startTime())
        n=(self.us*24+500000)//1000000
        shot=self.timeline[max(0,bisect_right(self.timeline,n,key=lambda x:x.start)-1)]
        self.frame=(image,shot)
        if self is self.owner.current:
            self.timeout.start()
            self.owner.frame_ready()
        else:
            self.timeout.stop()
            if self.owner.switching and self.owner.visible():self.owner.pending.start()

    def pause(self):
        self.owner.sound.quiet(self)
        self.timeout.stop()
        if self.player and not self.finished and self.player.playbackState()==self.player.PlaybackState.PlayingState:
            self.player.pause()

    def retire(self):
        self.bad=True
        self.owner.sound.detach(self)
        self.timeout.stop()
        player,self.player=self.player,None
        if player:
            player.stop()
            player.setVideoSink(None)
            player.setSource(QUrl())
        self.frame=self.poster=self.closing=None
        self.deleteLater()

class HomeFilm(QObject):
    def __init__(self,window):
        super().__init__(window.deck)
        self.w,self.deck,self.motion=window,window.deck,window.lyra
        self.sound=_Sound(self)
        self.current=self.next_clip=self.previous=self.race=None
        self.failed=set()
        self.cycle=Cycle()
        self.focus=window.isActiveWindow()
        self.playing=self.painted=self.disposed=self.switching=False
        self.since=None
        self.spent=0.
        self.pending=QTimer(self,singleShot=True,interval=0)
        self.pending.timeout.connect(self.sync)
        self.finish_wait=QTimer(self,singleShot=True)
        self.finish_wait.timeout.connect(self.sync)
        self.w.installEventFilter(self)
        self.deck.installEventFilter(self)
        self.motion.changed.connect(self.sync)
        self.away=False
        window._stack.currentChanged.connect(self.tab_changed)
        QApplication.instance().aboutToQuit.connect(self.close)
        self.pending.start()

    @property
    def name(self):return self.current.name if self.current else None
    @property
    def poster(self):return self.current.poster if self.current else None
    @property
    def timeline(self):return self.current.timeline if self.current else ()
    @property
    def player(self):return self.current.player if self.current else None
    @property
    def sink(self):return self.current.sink if self.current else None
    @property
    def frame(self):return self.current.frame if self.current else None
    @property
    def elapsed(self):return self.spent+(monotonic()-self.since if self.since is not None else 0.)
    @property
    def fade(self):
        if not self.current or not self.frame:return 0.
        if self.previous is None:return 1.
        t=min(1.,self.current.us/(DISSOLVE*1e6))
        return t*t*(3-2*t)

    def eventFilter(self,obj,event):
        if self.disposed:return False
        t=event.type()
        if obj is self.w and t in (QEvent.Type.WindowActivate,QEvent.Type.WindowDeactivate):
            self.focus=t==QEvent.Type.WindowActivate
        if t in (QEvent.Type.WindowDeactivate,QEvent.Type.Hide,QEvent.Type.WindowStateChange,
                 QEvent.Type.WindowActivate,QEvent.Type.Show):
            if t in (QEvent.Type.WindowDeactivate,QEvent.Type.Hide) or self.w.isMinimized():self.pause()
            self.pending.start()
        return False

    def has_next(self):
        names=APPROVED.get(self.race,())
        return any(n!=self.name and n not in self.failed for n in names)

    def tab_changed(self,index):
        if self.disposed:return
        if index!=0:
            self.away=True
            return
        if not self.away:return
        self.away=False
        # Focus, tray, resizing, settings signals and popups never count as a replay.
        if self.current and self.current.frame and self.motion.animated and not self.has_next():
            self.clear()
            self.current=self.pick()
            self.redraw()
        self.pending.start()

    def visible(self):
        return (not self.disposed and self.focus and self.w.isVisible() and not self.w.isMinimized()
                and self.deck.isVisible() and not self.motion.suspended and not self.motion.stopped
                and self.motion.animated and getattr(self.w,'theme_intro',None) is None)

    def pause(self):
        self.spent=self.elapsed
        self.since=None
        self.playing=False
        self.finish_wait.stop()
        for clip in (self.current,self.next_clip):
            if clip:clip.pause()

    def clear(self):
        self.pause()
        for clip in (self.current,self.next_clip):
            if clip:clip.retire()
        self.current=self.next_clip=self.previous=None
        self.switching=self.painted=False
        self.spent=0.

    def close(self):
        if not self.disposed:
            self.disposed=True
            self.pending.stop()
            self.clear()

    def pick(self):
        while True:
            name=self.cycle.take(APPROVED.get(self.race,()),self.failed)
            if name is None:return None
            try:return Clip(self,name,load(name))
            except (OSError,ValueError,TypeError,RuntimeError,RecursionError,OverflowError,KeyError):
                self.failed.add(name)

    def redraw(self):
        self.deck.update()
        for sky in self.w.skies:
            if sky.hero:sky.tick()

    def advance(self):
        if self.visible() and self.current and self.painted and not self.switching and self.has_next():
            self.switching=True
            self.sound.quiet()
            self.sync()

    def frame_ready(self):
        if self.sound.wanted and self.current.name in self.sound.titles:
            self.sound.sync()
        if self.since is None:self.since=monotonic()
        if self.current.us>=56_000_000 and self.next_clip is None and self.has_next():self.pending.start()
        self.deck.update(0,0,self.deck.width(),self.deck.rail)

    def sync(self):
        if self.disposed:return
        if self.sound.titles:self.sound.sync()
        race=self.deck.race
        if self.race!=race:
            self.clear()
            self.race=race
            self.cycle=Cycle()
            self.failed.clear()
            self.current=self.pick()
            self.redraw()
        if self.next_clip and self.next_clip.bad:
            self.next_clip.retire()
            self.next_clip=None
        old=self.current
        if old is None:return
        if old.bad:
            self.switching=True
            old.pause()
        if not self.visible():
            self.pause()
            self.deck.update()
            return
        if old.finished and not self.switching and not self.has_next():
            self.pause()
            old.frame=(old.closing,old.timeline[-1])
            self.previous=None
            self.deck.update()
            return
        if old.finished:
            remaining=LENGTH-self.elapsed
            if remaining<=0:self.switching=True
            elif not self.finish_wait.isActive():self.finish_wait.start(max(1,round(remaining*1000)))
        if self.since is None and old.frame:self.since=monotonic()
        self.playing=True
        if not self.switching:old.start()
        if self.switching:self.sound.quiet()
        if self.switching or (old.us>=56_000_000 and self.has_next()):
            if not self.next_clip:self.next_clip=self.pick()
            new=self.next_clip
            if new is None:
                self.clear()
                self.redraw()
                return
            new.start(warm=True)
            if not self.switching or new.bad or not new.frame:return
            # Keep the old image until the next decoder has an actual frame.
            self.previous=old.frame or self.previous or (old.poster,old.timeline[0])
            self.current,self.next_clip=new,None
            self.switching=self.painted=False
            self.finish_wait.stop()
            self.spent=0.
            self.since=monotonic()
            old.retire()
            new.start()
            self.deck.update()

    def paint(self, painter, w, band):
        if not self.name or self.race != self.deck.race:
            return False
        d = self.deck
        h = min(band, d.live_signals.y()-3)
        if h < 36:
            return False
        controls = QRectF(d.launch.geometry())
        for btn in (d.stack,):
            if not btn.isHidden():
                controls = controls.united(QRectF(btn.geometry()))
        sky = QColor(d.palette_data[1])
        def layer(pair, opacity):
            image, shot = pair
            rect = placement(w,h,controls,shot)
            if rect.isEmpty():
                return
            painter.setOpacity(opacity)
            if opacity == 1.:
                painter.fillRect(QRectF(0,0,w,h), sky)
            else:
                # Blend the incoming frame once. Only its uncovered margins
                # need a sky fill while the outgoing shot is still visible.
                for margin in (QRectF(0,0,w,max(0.,rect.top())),
                               QRectF(0,rect.bottom(),w,max(0.,h-rect.bottom())),
                               QRectF(0,rect.top(),max(0.,rect.left()),rect.height()),
                               QRectF(rect.right(),rect.top(),max(0.,w-rect.right()),rect.height())):
                    if not margin.isEmpty():
                        painter.fillRect(margin, sky)
            painter.drawImage(rect,image)
            empires._feather(painter,rect,QRectF(0,0,w,h),sky)
        painter.save()
        try:
            painter.setClipRect(QRectF(0,0,w,h), Qt.ClipOperation.IntersectClip)
            live = self.frame if self.motion.animated else None
            fade = self.fade if live else 0.
            if fade<1:
                layer((self.previous if live else None) or (self.poster,self.timeline[0]), 1.)
            if live:
                layer(live,fade)
                if fade>=1:
                    self.previous = None
                    if not self.painted:
                        self.painted = True
            painter.setOpacity(1.)
            shade = QLinearGradient(0,0,w*.56,0)
            for x,a in ((0.,215),(.74,150),(1.,0)):
                shade.setColorAt(x,empires.alpha(sky,a))
            painter.fillRect(QRectF(0,0,w*.56,h),shade)
        finally:
            painter.restore()
        return True


def _film_digests():
    return {n:HASHES[n]['.mp4'] for titles in APPROVED.values() for n in titles}

"""Future Home films only. Never infer audio permission from tracks or local settings."""

# Populated by a reviewed build only, alongside the exact approved media digest.
# None of the current silent titles are eligible.
_APPROVED_SOUND = {}
_SOUND_KEY = 'homeFilm/audioEnabled'
_SOUND_GAIN = 0.05

def _sound_titles():
    return frozenset(name for name, digest in _APPROVED_SOUND.items()
                     if name in _film_digests() and len(digest)==64 and _film_digests()[name]==digest)


class _Sound:
    """One optional audio gate per Home. Preloaded clips never own an output."""
    def __init__(self,home):
        self.home=home
        self.titles=_sound_titles()
        self.output=self.clip=None
        self.wanted=False
        self.attaching=False

    def settings(self,panel):
        if not self.titles:return
        from PyQt6.QtWidgets import QCheckBox
        from orbit_i18n import bind
        self.store=self.home.w.prefs
        saved=self.store.value(_SOUND_KEY)
        self.wanted=saved is True or saved=='true'
        box=QCheckBox("Home film sound",panel)
        box.setObjectName("homeFilmAudio")
        box.setAccessibleName(box.text())
        box.setAccessibleDescription("Play quiet background sound when Home is active and master mute is off.")
        box.setToolTip(box.accessibleDescription())
        box.setChecked(self.wanted)
        bind(box,children=False)
        panel.layout().insertWidget(3,box)
        box.toggled.connect(self.choose)

    def choose(self,on):
        self.wanted=bool(on)
        if not on:self.quiet()
        self.store.setValue(_SOUND_KEY,self.wanted)
        self.store.sync()
        self.sync()

    def quiet(self,clip=None):
        if self.output is not None and (clip is None or self.clip is clip):
            self.output.setMuted(True)

    def detach(self,clip):
        if self.clip is not clip:return
        self.quiet()
        output,self.output,self.clip=self.output,None,None
        if clip.player is not None:clip.player.setAudioOutput(None)
        output.deleteLater()

    def audible(self,c):
        f=self.home
        return (self.wanted and c is not None and f.current is c and c.name in self.titles
                and f.race==f.deck.race and not getattr(f.w,'_close_in_progress',False)
                and not f.motion.muted and f.visible() and f.playing and not f.switching
                and f.painted and not c.bad and not c.finished and c.frame is not None and not f.previous
                and c.player is not None and c.player.isPlaying()
                and c.player.hasAudio() and len(c.player.audioTracks())==1
                and c.player.activeAudioTrack()==0)

    def sync(self,*_):
        if self.attaching:return
        c=self.home.current
        if not self.audible(c):
            self.quiet()
            return
        if self.clip is not c:
            if self.clip is not None:self.detach(self.clip)
            if getattr(c,'audio_failed',False):return
            self.attaching=True
            try:
                from PyQt6.QtMultimedia import QAudioOutput
                sink=QAudioOutput(c)
                sink.setMuted(True)
                sink.setVolume(_SOUND_GAIN)
                self.output,self.clip=sink,c
                c.player.setAudioOutput(sink)
            except (ImportError,RuntimeError,OSError,TypeError):
                c.audio_failed=True
                self.quiet()
                return
            finally:self.attaching=False
        if (self.clip is c and not getattr(c,'audio_failed',False) and self.output.isMuted()
                and self.audible(c) and c.player.audioOutput() is self.output):
            self.output.setMuted(False)
