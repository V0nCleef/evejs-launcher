"""Fresh worlds must stay in the selected edition, including the compact Add menu."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QPushButton, QWidget

from src.core import lu_pending
from src.ui import save_lessons, world_dialog as ui


@pytest.fixture
def worlds(qapp, tmp_path, monkeypatch):
    host = QWidget()
    host.empire = 'Amarr'
    events = []
    host._open_lu_installer = lambda: events.append('lu')
    rows = [dict(id=kind, name=kind, settings=dict(
        installation_kind=kind, evejs_root=str(tmp_path / kind), runtime_backend='native',
    )) for kind in ('evejs', 'living_universe')]
    cfg = dict(installation_profiles=rows)
    bar = SimpleNamespace(_launcher=host, rejection=lambda: '')
    monkeypatch.setattr(ui, 'active', lambda w: (cfg, rows[bar.index]))
    monkeypatch.setattr(ui, 'version', lambda root: '261130.2')
    monkeypatch.setattr(ui, 'create', lambda bar, cfg, src, fresh, preselect=None:
                        events.append((fresh, preselect or src['id'])))
    monkeypatch.setattr(lu_pending, 'file', lambda: tmp_path / 'pending.json')
    monkeypatch.setattr(save_lessons, 'current_language', lambda: 'en')
    yield bar, rows, events
    host.close()
    host.deleteLater()


def click(monkeypatch, text, *, cancel=False):
    def choose(panel):
        panel.show()
        panel.layout().activate()
        options = [b for b in panel.findChildren(QPushButton) if b.text() == text]
        assert len(options) == 1
        button = options[0]
        assert button.isVisible() and button.isEnabled()
        assert button.toolTip()
        if cancel:
            panel.reject()
        else:
            button.click()
        return panel.result()
    monkeypatch.setattr(ui.Panel, 'exec', choose)


@pytest.mark.parametrize('backend', ['native', 'docker_compose'])
@pytest.mark.parametrize('manager', [False, True])
@pytest.mark.parametrize('index', [0, 1])
def test_fresh_routing(worlds, monkeypatch, backend, manager, index):
    bar, rows, events = worlds
    for row in rows:
        row['settings']['runtime_backend'] = backend
    before = deepcopy(rows)
    # From the manager choose the other edition's row, not the current one.
    bar.index = 1-index if manager else index
    title = 'Start fresh Living Universe' if index else 'Start fresh EveJS Classic'
    show = ui.manager if manager else ui.choose
    click(monkeypatch, title, cancel=True)
    show(bar)
    assert events == []
    click(monkeypatch, title)
    show(bar)
    assert events == (['lu'] if index else [(True, 'evejs')])
    assert rows == before


def test_pending_world_keeps_resume_route(worlds, monkeypatch):
    bar, rows, events = worlds
    bar.index = 1
    lu_pending.file().write_bytes(b'pending')
    click(monkeypatch, 'Resume LU setup')
    ui.choose(bar)
    assert events == ['lu']
    assert lu_pending.file().read_bytes() == b'pending'


def test_unavailable_classic_and_active_install(worlds, monkeypatch):
    bar, rows, events = worlds
    assert ui._fresh_action(False, None)[2] is False
    bar.index = 0
    bar.rejection = lambda: 'Stop Game'
    monkeypatch.setattr(ui.Message, 'information', lambda *args: events.append(args[-1]))
    click(monkeypatch, 'Start fresh EveJS Classic')
    ui.manager(bar)
    assert events == ['Stop Game']


def test_fresh_phrases(monkeypatch):
    for code in save_lessons.LANGUAGES:
        monkeypatch.setattr(save_lessons, 'current_language', lambda: code)
        for key in ('fresh_classic', 'fresh_lu', 'resume_lu'):
            for suffix in ('', '_body'):
                assert save_lessons.phrase(key + suffix).strip()
