"""Packaged cue integrity, profile isolation, and device-independent playback."""
from array import array
import hashlib
from pathlib import Path
import threading
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtTest import QTest

from src.audio import game_cues as cues
from src.audio.game_feedback import GameCueController
from src.audio.game_pcm import _PcmMixer


def test_packaged_mixes_are_present_and_match_their_pins():
    from orbit_assets import RESOURCES

    assert cues.SAMPLE_RATE == 48000
    clips = cues.packaged_cues()
    assert set(clips) == {'arrival', 'departure'}
    for name, data in clips.items():
        assert RESOURCES.count(f'art/console/{name}.pcm') == 1
        assert data and len(data) % 2 == 0
        assert (len(data), hashlib.sha256(data).hexdigest()) == cues.MIXES[name]


@pytest.fixture
def package(monkeypatch, tmp_path):
    root = tmp_path / 'package'
    folder = root / 'art/console'
    folder.mkdir(parents=True)
    clips = {'arrival': b'1234', 'departure': b'5678'}
    for name, data in clips.items():
        (folder / f'{name}.pcm').write_bytes(data)
    monkeypatch.setattr(cues, '__file__', str(root / 'src/audio/game_cues.py'))
    monkeypatch.setattr(cues, 'MIXES', {
        name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in clips.items()
    })
    cues.packaged_cues.cache_clear()
    try:
        yield folder, clips
    finally:
        cues.packaged_cues.cache_clear()


@pytest.mark.parametrize('bad', [None, b'12', b'12345', b'abcd'],
                         ids=['missing', 'short', 'trailing', 'wrong-digest'])
def test_invalid_mix_stays_silent_without_disabling_other_cue(qapp, package, bad):
    folder, clips = package
    path = folder / 'arrival.pcm'
    if bad is None:
        path.unlink()
    else:
        path.write_bytes(bad)
    audio = _Audio()
    controller = GameCueController(audio, {}, player_factory=_Player)
    try:
        assert controller.error == 'Packaged effect missing or changed.'
        assert not controller.play('arrival')
        assert controller._player is None
        assert controller.play('departure')
        assert not controller.play('arrival')
        assert controller._player.played == [clips['departure']]
    finally:
        controller.shutdown()


@pytest.mark.parametrize('backend', ['native', 'docker_compose'])
def test_only_package_files_open_even_when_switching_clients(
    qapp, monkeypatch, tmp_path, package, backend,
):
    folder, clips = package
    client = tmp_path / 'client/tq'
    client.mkdir(parents=True)
    (client / 'resfileindex.txt').write_text('res:/audio/fixture,../../outside,ignore,4,0\n')
    (tmp_path / 'outside').write_bytes(b'fake')
    opened = []
    original = Path.open

    def checked_open(path, mode='r', *args, **kwargs):
        assert path.parent == folder and mode == 'rb'
        opened.append(path.name)
        return original(path, mode, *args, **kwargs)

    audio = _Audio()
    settings = {'client_path': str(client), 'runtime_backend': backend,
                'evejs_root': str(tmp_path / backend)}
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'open', checked_open)
        controller = GameCueController(audio, settings, player_factory=_Player)
        try:
            assert not controller.play('../../outside')
            assert controller._player is None
            assert controller.play('arrival')
            controller.apply_settings({'client_path': str(tmp_path / 'other')})
            assert controller.play('departure')
            assert controller._player.played == [clips['arrival'], clips['departure']]
        finally:
            controller.shutdown()
        assert cues.packaged_cues() == clips
    assert sorted(opened) == ['arrival.pcm', 'departure.pcm']


def test_four_voices_finish_independently_with_mix_headroom():
    mixer = _PcmMixer()
    for count in (4, 8, 12, 16):
        mixer.play(array('h', [20000] * count).tobytes())
    remaining = []
    for _ in range(4):
        block = array('h')
        block.frombytes(mixer.render(8))
        assert max(block) <= mixer.headroom
        mixer.advance(8)
        remaining.append(len(mixer._voices))
    assert remaining == [3, 2, 1, 0]
    assert mixer.render(8) == bytes(8)


class _Audio(QObject):
    master_muted_changed = pyqtSignal(bool)
    master_muted = False


class _Player:
    def __init__(self, _owner, *, volume):
        self.volume = volume
        self.played, self.stops = [], 0
        self.closed = False
    def play(self, clip): self.played.append(clip)
    def stop(self): self.stops += 1
    def set_volume(self, value): self.volume = value
    def shutdown(self): self.closed = True


def _wait(predicate):
    for _ in range(200):
        if predicate(): return
        QTest.qWait(5)
    assert predicate(), 'Background audio result did not retire'


def test_audio_worker_opens_and_mixes_off_gui_thread(qapp, monkeypatch, package):
    from src.audio import game_pcm

    _, clips = package
    entered, release = threading.Event(), threading.Event()
    calls = []

    class ProbeStream(game_pcm._AudioStream):
        @pyqtSlot()
        def open(self):
            calls.append(('open', threading.get_ident()))
            entered.set()
            if release.wait(3):
                self.opened.emit()

        @pyqtSlot(object)
        def play(self, data):
            super().play(data)
            calls.append((self._mixer.render(len(data)), threading.get_ident()))

    monkeypatch.setattr(game_pcm, '_AudioStream', ProbeStream)
    audio = _Audio()
    controller = GameCueController(audio, {})
    ticks = []
    timer = QTimer(interval=5)
    timer.timeout.connect(lambda: ticks.append(1))
    try:
        assert controller.play('arrival')
        _wait(entered.is_set)
        timer.start()
        _wait(lambda: len(ticks) >= 2)
        assert not controller._player.ready
        release.set()
        _wait(lambda: controller._player.ready and len(calls) == 2)
        assert [event for event, _ in calls] == ['open', clips['arrival']]
        assert calls[0][1] == calls[1][1] != threading.get_ident()
    finally:
        release.set()
        timer.stop()
        controller.shutdown()
        if controller._player is not None:
            assert controller._player._thread.wait(2000)


def test_mute_disable_volume_and_shutdown_stop_packaged_effects(qapp, package):
    _, clips = package
    audio = _Audio()
    controller = GameCueController(audio, {}, player_factory=_Player)
    try:
        sequence = ['arrival', 'departure'] * 2
        for cue in sequence:
            assert controller.play(cue)
        player = controller._player
        assert player.played == [clips[cue] for cue in sequence]
        audio.master_muted = True
        audio.master_muted_changed.emit(True)
        assert not controller.play('arrival') and player.stops == 1
        audio.master_muted = False
        audio.master_muted_changed.emit(False)
        controller.apply_settings({'audio_sound_effects_enabled': False})
        assert not controller.play('arrival') and player.stops == 2
        controller.apply_settings({'audio_sound_effects_volume': 0})
        assert not controller.play('departure') and player.stops == 3
        controller.apply_settings({'audio_sound_effects_volume': 27})
        assert player.volume == 0.27
        assert controller.play('departure')
        assert player.played == [clips[cue] for cue in sequence + ['departure']]
    finally:
        controller.shutdown()
    assert player.closed and not controller.play('arrival')
    assert cues.packaged_cues() == clips


def test_unavailable_player_never_queues_a_late_cue(qapp, package):
    _, clips = package
    audio = _Audio()

    def unavailable(*_args, **_kwargs):
        raise RuntimeError('No audio device')

    controller = GameCueController(audio, {}, player_factory=unavailable)
    try:
        assert not controller.play('arrival')
        assert controller.error == 'No audio device'
        assert controller._player is None
        controller._player_factory = _Player
        assert controller.play('departure')
        assert controller._player.played == [clips['departure']]
    finally:
        controller.shutdown()


def test_short_audio_writes_preserve_pending_pcm_and_new_voice(qapp):
    from src.audio.game_pcm import _AudioStream, QAudio
    stream = _AudioStream(1.)
    stream.buffer_bytes = 8
    stream._sink = SimpleNamespace(state=lambda: QAudio.State.ActiveState,
                                   bytesFree=lambda: 8, bufferSize=lambda: 8)
    class Device:
        data = b''
        def write(self, data):
            count = min(3, len(data))
            self.data += data[:count]
            return count
    device = stream._device = Device()
    stream.play(array('h', [10, 20, 30, 40]).tobytes())
    stream._fill()
    stream.play(array('h', [50, 60, 70, 80]).tobytes())
    for _ in range(5): stream._fill()
    result = array('h')
    result.frombytes(device.data)
    assert list(result) == [10, 20, 30, 40, 50, 60, 70, 80]


def test_sound_effect_preferences_persist_as_visible_settings(qapp, monkeypatch, tmp_path):
    from src import config
    from src.pages.settings_page import SettingsPage
    monkeypatch.setattr(config, 'CONFIG_DIR', tmp_path)
    monkeypatch.setattr(config, 'CONFIG_FILE', tmp_path/'config.json')
    page = SettingsPage()
    try:
        page.sound_effects_toggle.setChecked(False)
        page.sound_effects_volume_slider.setValue(27)
        draft = page._collect_settings()
        config.save(draft)
        loaded = config.load()
        assert loaded['audio_sound_effects_enabled'] is False
        assert loaded['audio_sound_effects_volume'] == 27
        assert not page.sound_effects_volume_slider.isEnabled()
    finally:
        page.close()
        page.deleteLater()


def test_decoder_staging_is_hash_checked_and_platform_specific(tmp_path):
    import json
    from decoder_build_support import decoder_build_inputs
    assert decoder_build_inputs('linux', tmp_path) == ([], [])
    folder = tmp_path/'assets/decoders/linux'
    folder.mkdir(parents=True)
    binary = folder/'vgmstream-cli'
    binary.write_bytes(b'fixture binary')
    (folder/'decoder-manifest.json').write_text(json.dumps({'platform': 'linux', 'release': 'r2168',
        'files': {'vgmstream-cli': hashlib.sha256(binary.read_bytes()).hexdigest()}}))
    datas, binaries = decoder_build_inputs('linux', tmp_path)
    assert len(datas) == len(binaries) == 1
    binary.write_bytes(b'modified')
    with pytest.raises(ValueError, match='changed'):
        decoder_build_inputs('linux', tmp_path)
