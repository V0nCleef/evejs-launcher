import hashlib
import io
import json
from pathlib import Path
import shutil
import zipfile

import pytest

from src.core.mod_update_source import (Version, parse_update_source, select_release, download_release, ModUpdateError, validate_release_metadata)
from src.core import mod_updates
from src.core.mod_manifest import scan_mods
from src.core.mod_operations import ModOperationContext
from src.core.mod_settings_schema import SETTINGS_LAYOUT_FILENAME

SOURCE = dict(provider='github', repository='V0nCleef/EveJS-DLSS5', asset='EveJS-DLSS5-{version}.zip', preserveFiles=['config.json'])


@pytest.mark.parametrize("winerror,failures,attempts", [(5, 1, 2), (32, 2, 3), (5, 9, 5), (None, 1, 1)])
def test_update_journal_lock(tmp_path, monkeypatch, winerror, failures, attempts):
    dest = tmp_path / "update.json"
    dest.write_text("previous")
    pending = dict(schemaVersion=1, phase="prepared")
    replace = mod_updates.os.replace
    calls = []

    def locked(source, target):
        assert dest.read_text() == "previous"
        assert json.loads(source.read_text()) == pending
        calls.append(target)
        if len(calls) <= failures:
            error = PermissionError("locked")
            if winerror is not None:
                error.winerror = winerror
            raise error
        replace(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(mod_updates.os, "replace", locked)
        patch.setattr(mod_updates.time, "sleep", lambda delay: None)
        if failures >= attempts:
            with pytest.raises(PermissionError):
                mod_updates._save(dest, pending)
            assert dest.read_text() == "previous"
        else:
            mod_updates._save(dest, pending)
            assert json.loads(dest.read_text()) == pending
    assert calls == [dest] * attempts


@pytest.mark.parametrize("drift", ["none", "target", "source"])
def test_locked_package_move_does_not_replace_changed_paths(tmp_path, monkeypatch, drift):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    rename = Path.rename
    calls = []

    def once(path, dest):
        calls.append(dest)
        if len(calls) == 1:
            if drift == "target":
                dest.mkdir()
            elif drift == "source":
                rename(path, tmp_path / "moved")
                path.mkdir()
            error = PermissionError("locked")
            error.winerror = 5
            raise error
        return rename(path, dest)

    monkeypatch.setattr(Path, "rename", once)
    if drift == "none":
        mod_updates._rename_package(source, target)
        assert len(calls) == 2 and target.is_dir() and not source.exists()
    else:
        with pytest.raises(PermissionError):
            mod_updates._rename_package(source, target)
        assert len(calls) == 1 and source.is_dir()


def release(version='1.1.0', data=b'zip'):
    return dict(draft=False, prerelease='-' in version, tag_name='v' + version, body='# Changelog\n<script>never execute</script>',
                html_url='https://github.com/V0nCleef/EveJS-DLSS5/releases/tag/v' + version,
                assets=[dict(name=f'EveJS-DLSS5-{version}.zip', state='uploaded', size=len(data),
                    digest='sha256:' + hashlib.sha256(data).hexdigest(),
                    browser_download_url=f'https://github.com/V0nCleef/EveJS-DLSS5/releases/download/v{version}/EveJS-DLSS5-{version}.zip')])


@pytest.mark.parametrize('older,newer', [('1.9.0', '1.10.0'), ('1.0.0-rc.9', '1.0.0-rc.10'), ('1.0.0-rc.4', '1.0.0'), ('1.0.0-1', '1.0.0-beta')])
def test_semver_order(older, newer):
    assert Version.parse(older) < Version.parse(newer)


def test_channel_asset_changelog_and_equal_version():
    source = parse_update_source(SOURCE)
    selected = select_release(source, '1.0.0', [release('1.2.0-rc.1'), release('1.1.0')])
    assert selected.version == '1.1.0'
    assert '<script>' in selected.notes  # Kept as text, never interpreted by the dialog.
    assert select_release(source, '1.1.0+build.2', [release('1.1.0')]) is None
    assert select_release(parse_update_source(dict(SOURCE, channel='prerelease')), '1.0.0', [release('1.2.0-rc.1')]).version == '1.2.0-rc.1'


@pytest.mark.parametrize('change', [
    dict(repository='owner/../repo'), dict(asset='*.zip'), dict(preserveFiles=['../config.json']),
    dict(preserveFiles=['loader.js']), dict(preserveFiles=['evejs-launcher.mod.json']),
    dict(preserveFiles=[SETTINGS_LAYOUT_FILENAME]),
])
def test_invalid_declarations(change):
    with pytest.raises(ValueError):
        parse_update_source(dict(SOURCE, **change))


def test_ambiguous_asset_and_wrong_repository():
    entry = release()
    entry['assets'] *= 2
    with pytest.raises(ModUpdateError):
        select_release(parse_update_source(SOURCE), '1.0.0', [entry])
    entry = release()
    entry['assets'][0]['browser_download_url'] = 'https://github.com/other/repo/releases/download/v1.1.0/a.zip'
    with pytest.raises(ModUpdateError):
        select_release(parse_update_source(SOURCE), '1.0.0', [entry])


@pytest.mark.parametrize('download', [b'bad', b'toolong', b''])
def test_download_rejection_retains_no_partial(tmp_path, download):
    selected = select_release(parse_update_source(SOURCE), '1.0.0', [release()])
    target = tmp_path / 'download.zip'
    with pytest.raises(ModUpdateError):
        download_release(selected, target, opener=lambda _url: io.BytesIO(download))
    assert not target.exists()


@pytest.fixture
def replacement_includes_layout():
    return True


@pytest.fixture
def fixture(tmp_path, monkeypatch, replacement_includes_layout, request):
    from src import config
    from src.core import mod_management
    monkeypatch.setattr(config, 'CONFIG_DIR', tmp_path / 'appdata')
    monkeypatch.setenv('APPDATA', str(tmp_path / 'appdata'))
    def absent(_):
        raise mod_management.ModNotManagedError('Fixture has no installer enrollment')
    monkeypatch.setattr(mod_management, 'read_managed_mod_registration', absent)
    root = tmp_path / 'EveJS'
    target = root / 'mods' / 'Example'
    target.mkdir(parents=True)
    mod_id = getattr(request, 'param', 'author.example')
    manifest = dict(schemaVersion=3, id=mod_id, displayName='Example', version='1.0.0',
                    kind='loader', activation=dict(strategy='loader_rename'), restart='game_server', updates=SOURCE)
    (target / 'evejs-launcher.mod.json').write_text(json.dumps(manifest))
    (target / 'loader.js').write_text('//old')
    (target / 'config.json').write_text('{"user":42}')
    (target / SETTINGS_LAYOUT_FILENAME).write_text('{"layout":"previous"}')
    (root / 'unrelated.txt').write_text('keep')
    archive = tmp_path / 'new.zip'
    with zipfile.ZipFile(archive, 'w') as output:
        output.writestr('Example/evejs-launcher.mod.json', json.dumps(dict(manifest, version='1.1.0')))
        output.writestr('Example/loader.js', '//new')
        output.writestr('Example/config.json', '{"user":0}')
        if replacement_includes_layout:
            output.writestr(f'Example/{SETTINGS_LAYOUT_FILENAME}', '{"layout":"incoming"}')
    offer = select_release(parse_update_source(SOURCE), '1.0.0', [release(data=archive.read_bytes())])
    offer = validate_release_metadata(offer, dict(schemaVersion=1, id=mod_id, version='1.1.0', asset='EveJS-DLSS5-1.1.0.zip'))
    return root, target, offer, lambda _release, destination: shutil.copyfile(archive, destination)


def test_disabled_managed_commit_rebinds_only_after_decision_and_survives_retry(fixture, monkeypatch):
    from src.core import mod_enabled_updates as enabled
    from src.core.mod_operations import change_mod_state
    from src.core.mod_activation_state import read_mod_activation_state
    from src.core.mod_runtime_state import mod_contract_sha256
    from src.core.mod_lifecycle_lock import acquire_mod_lifecycle_lock
    root, target, _, _ = fixture
    change_mod_state(scan_mods(root)[0], False, ModOperationContext(root))
    old = mod_contract_sha256(scan_mods(root)[0])
    manifest = target / "evejs-launcher.mod.json"
    manifest.write_text(json.dumps(dict(json.loads(manifest.read_text()), version="1.1.0")))
    new = mod_contract_sha256(scan_mods(root)[0])
    assert old != new
    packages = mod_updates.LocalModPackages(root)
    data = dict(target="mods/Example", enabled=False, disabledContract=old,
                schemaVersion=enabled.market.SCHEMA, modId="author.example", newVersion="1.1.0",
                newFingerprint=enabled.package_fingerprint(target, packages))
    def pending():
        intent, = read_mod_activation_state(root).intents
        assert not intent.desired
        return intent.contract_sha256
    decisions = []
    monkeypatch.setattr(enabled, "_registry", lambda *args, **kwargs: None)
    monkeypatch.setattr(enabled.market, "check_binding", lambda *args: None)
    monkeypatch.setattr(enabled, "_save", lambda j, d, phase: decisions.append((phase, pending())))
    def provider(*args):
        assert pending() == new
        if len(decisions) == 1:
            raise RuntimeError("lost acknowledgement")
    monkeypatch.setattr(enabled, "_call", provider)
    with acquire_mod_lifecycle_lock(root):
        with pytest.raises(RuntimeError, match="lost acknowledgement"):
            enabled._finish_commit(packages, None, data, None, lambda: None)
        enabled._finish_commit(packages, None, data, None, lambda: None)
    assert decisions == [("committing", old), ("committing", new), ("complete", new)]


@pytest.mark.parametrize("fixture,scenario", [
    ("automining", "blocked"), ("automining", "success"), ("automining", "interrupted"),
    ("author.example", "success"), ("author.example", "interrupted"),
], indirect=["fixture"])
def test_disabled_loader_update_keeps_pending_intent(fixture, monkeypatch, scenario):
    from src.core import mod_preload_review as pre
    from src.core.mod_operations import change_mod_state
    from src.core.mod_activation_state import (
        ModActivationStatus, project_mod_activation, read_mod_activation_state,
    )

    root, target, offer, downloader = fixture
    operation = ModOperationContext(root)
    assert not change_mod_state(scan_mods(root)[0], False, operation)

    def check_off(version):
        mod, = scan_mods(root)
        assert mod.version == version and not mod.active
        intent, = read_mod_activation_state(root).intents
        assert not intent.desired
        assert project_mod_activation(mod, None, intent).status is ModActivationStatus.RESTART_REQUIRED
        return mod

    original = check_off('1.0.0')
    if original.id == "automining" and scenario != 'blocked':
        # Only the transaction is under test here. The tiny loader is not a real bridge.
        monkeypatch.setattr(pre, 'require_candidate', lambda *args: None)

    class Interrupted(BaseException):
        pass

    def progress(phase, *_):
        if scenario == 'interrupted' and phase == 'Verifying installation':
            raise Interrupted

    def update():
        mod_updates.install_release(original, offer, operation, guard=lambda: None,
                                    downloader=downloader, progress=progress)

    if scenario == 'blocked':
        with pytest.raises(ValueError, match='different or unreadable checks'):
            update()
        assert (target / 'loader.js.disabled').read_text() == '//old'
    elif scenario == 'interrupted':
        with pytest.raises(Interrupted):
            update()
        check_off('1.1.0')
        (journal, _), = mod_updates.pending_updates(root)
        mod_updates.recover_update(journal, operation, guard=lambda: None)
    else:
        update()
    check_off('1.1.0' if scenario == 'success' else '1.0.0')
    assert not mod_updates.pending_updates(root)


@pytest.mark.parametrize("replacement_includes_layout", [True, False], ids=["replace-layout", "remove-layout"])
def test_real_package_swap_preserves_settings_order_and_active(fixture, replacement_includes_layout):
    root, target, offer, downloader = fixture
    mod = scan_mods(root)[0]
    mod_updates.install_release(mod, offer, ModOperationContext(root), guard=lambda: None, downloader=downloader)
    updated = scan_mods(root)[0]
    assert updated.version == '1.1.0' and updated.active
    assert (target / 'loader.js').read_text() == '//new'
    assert json.loads((target / 'config.json').read_text()) == {'user': 42}
    layout = target / SETTINGS_LAYOUT_FILENAME
    if replacement_includes_layout:
        assert json.loads(layout.read_text()) == {'layout': 'incoming'}
    else:
        assert not layout.exists()
    assert (root / 'unrelated.txt').read_text() == 'keep'
    assert not mod_updates.pending_updates(root)
    assert list((root / mod_updates.UPDATE_ROOT).glob('*/previous/loader.js.off')) or list((root / mod_updates.UPDATE_ROOT).glob('*/previous/loader.js.disabled'))


def test_docker_recovery_stays_with_the_original_backend(fixture):
    root, target, _offer, _downloader = fixture
    job = root / mod_updates.UPDATE_ROOT / ('a' * 32)
    job.mkdir(parents=True)
    journal = job / 'update.json'
    record = dict(schemaVersion=3, phase='prepared', packageKind='loader',
                  dockerTargetIdentity='b' * 64)
    journal.write_text(json.dumps(record), encoding='utf-8')
    before = {path.name: path.read_bytes() for path in target.iterdir()}

    with pytest.raises(ModUpdateError, match='original managed Docker project'):
        mod_updates.recover_update(journal, ModOperationContext(root), guard=lambda: None)

    assert json.loads(journal.read_text(encoding='utf-8')) == record
    assert {path.name: path.read_bytes() for path in target.iterdir()} == before


def test_completed_docker_journal_is_readable_by_older_launchers(tmp_path):
    journal = tmp_path / 'update.json'
    record = dict(schemaVersion=3, phase='complete', packageKind='loader', dockerTargetIdentity='b' * 64)
    mod_updates._save(journal, record)
    assert json.loads(journal.read_text(encoding='utf-8')) == dict(record, schemaVersion=1)


def test_package_update_through_dialog_signal_preserves_settings(qapp, fixture):
    from concurrent.futures import ThreadPoolExecutor
    from src.widgets.mod_update_dialog import ModUpdateDialog
    from src.workers.mod_operation_worker import ModOperationResult
    root, target, offer, downloader = fixture
    mod = scan_mods(root)[0]
    dialog = ModUpdateDialog(mod, offer)
    dialog.begin()
    try:
        # The controller passes this exact Qt signal to the worker. Plain
        # Python callbacks with default arguments previously hid the mismatch.
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(mod_updates.install_release, mod, offer,
                        ModOperationContext(root), guard=lambda: None,
                        downloader=downloader,
                        progress=dialog.progress_received.emit).result(timeout=15)
        qapp.processEvents()
        assert dialog.status.text() == 'Verifying installation'
        assert scan_mods(root)[0].version == '1.1.0'
        assert scan_mods(root)[0].active
        assert json.loads((target / 'config.json').read_text()) == {'user': 42}
        assert not mod_updates.pending_updates(root)
        dialog.finish(ModOperationResult(None, True))
        assert dialog.status.text() == 'Update complete.'
        assert dialog.close_btn.isEnabled()
    finally:
        dialog.running = False
        dialog.close()
        dialog.deleteLater()


def test_failed_new_activation_restores_old_version(fixture, monkeypatch):
    root, target, offer, downloader = fixture
    original = mod_updates.change_mod_state
    def fail_new(mod, desired, context):
        if desired and mod.version == '1.1.0':
            raise RuntimeError('injected install failure')
        return original(mod, desired, context)
    monkeypatch.setattr(mod_updates, 'change_mod_state', fail_new)
    with pytest.raises(ModUpdateError, match='restored'):
        mod_updates.install_release(scan_mods(root)[0], offer, ModOperationContext(root), guard=lambda: None, downloader=downloader)
    assert scan_mods(root)[0].version == '1.0.0' and scan_mods(root)[0].active
    assert (target / 'loader.js').read_text() == '//old'
    assert json.loads((target / SETTINGS_LAYOUT_FILENAME).read_text()) == {'layout': 'previous'}
    assert not mod_updates.pending_updates(root)


def test_process_guard_prevents_mutation(fixture):
    root, target, offer, downloader = fixture
    def busy():
        raise RuntimeError('client still running')
    with pytest.raises(RuntimeError, match='client still running'):
        mod_updates.install_release(scan_mods(root)[0], offer, ModOperationContext(root), guard=busy, downloader=downloader)
    assert scan_mods(root)[0].version == '1.0.0' and scan_mods(root)[0].active
    assert not mod_updates.pending_updates(root)


def test_crash_between_folder_moves_is_recoverable(fixture, monkeypatch):
    root, target, offer, downloader = fixture
    rename = Path.rename
    class Crash(BaseException):
        pass
    def crash(self, destination):
        if self.name == 'package':
            raise Crash()
        return rename(self, destination)
    monkeypatch.setattr(Path, 'rename', crash)
    with pytest.raises(Crash):
        mod_updates.install_release(scan_mods(root)[0], offer, ModOperationContext(root), guard=lambda: None, downloader=downloader)
    monkeypatch.setattr(Path, 'rename', rename)
    journal, _ = mod_updates.pending_updates(root)[0]
    mod_updates.recover_update(journal, ModOperationContext(root), guard=lambda: None)
    assert scan_mods(root)[0].version == '1.0.0' and scan_mods(root)[0].active


def test_update_keeps_enabled_dependents_and_order(fixture):
    from src.core.local_mod_packages import LocalModPackages
    root, target, offer, downloader = fixture
    dependent = root / 'mods/Dependent'
    dependent.mkdir()
    (dependent / 'loader.js').write_text('//unchanged dependent')
    (dependent / 'evejs-launcher.mod.json').write_text(json.dumps(dict(schemaVersion=3, id='author.dependent',
        displayName='Dependent', version='1.0.0', kind='loader', activation=dict(strategy='loader_rename'),
        restart='game_server', requires=['author.example'])))
    packages = LocalModPackages(root)
    before = [item.id for item in packages.sort_mods(scan_mods(root))]
    selected = next(item for item in scan_mods(root) if item.id == 'author.example')
    mod_updates.install_release(selected, offer, ModOperationContext(root), guard=lambda: None, downloader=downloader)
    after = packages.sort_mods(scan_mods(root))
    assert [item.id for item in after] == before
    assert all(item.active for item in after)
    assert (dependent / 'loader.js').read_text() == '//unchanged dependent'


def test_implicit_settings_cannot_replace_checked_manifest(fixture):
    root, target, offer, downloader = fixture
    path = target / 'evejs-launcher.mod.json'
    document = json.loads(path.read_text())
    document['settings'] = dict(schemaVersion=1,
        files=[dict(id='manifest', base='mod', path='evejs-launcher.mod.json', format='json')],
        fields=[dict(id='name', label='Name', type='string', default='Example', file='manifest', key=['displayName'])])
    path.write_text(json.dumps(document))
    with pytest.raises(ModUpdateError, match='descriptor'):
        mod_updates.install_release(scan_mods(root)[0], offer, ModOperationContext(root), guard=lambda: None, downloader=downloader)
    assert json.loads(path.read_text())['version'] == '1.0.0'


def test_existing_download_destination_is_never_removed(tmp_path):
    selected = select_release(parse_update_source(SOURCE), '1.0.0', [release()])
    target = tmp_path / 'download.zip'
    target.write_bytes(b'keep existing file')
    with pytest.raises(FileExistsError):
        download_release(selected, target, opener=lambda _: io.BytesIO(b'zip'))
    assert target.read_bytes() == b'keep existing file'


def test_download_reports_real_byte_progress(tmp_path):
    data = b'x' * 400000
    offer = select_release(parse_update_source(SOURCE), '1.0.0', [release(data=data)])
    events = []
    download_release(offer, tmp_path / 'download.zip', opener=lambda _: io.BytesIO(data),
                     progress=lambda done, total: events.append((done, total)))
    assert events[0] == (0, len(data))
    assert events[-1] == (len(data), len(data))
    assert events == sorted(events) and len(events) > 2


def test_update_reports_install_and_recovery_stages(fixture, monkeypatch):
    root, target, offer, downloader = fixture
    events = []
    original = mod_updates.change_mod_state
    def fail_new(mod, desired, context):
        if desired and mod.version == '1.1.0':
            raise RuntimeError('progress rollback test')
        return original(mod, desired, context)
    monkeypatch.setattr(mod_updates, 'change_mod_state', fail_new)
    with pytest.raises(ModUpdateError, match='restored'):
        mod_updates.install_release(scan_mods(root)[0], offer, ModOperationContext(root), guard=lambda: None,
            downloader=downloader, progress=lambda phase, *args: events.append(phase))
    assert events == ['Checking update', 'Downloading mod update', 'Checking package',
                      'Backing up mod', 'Installing mod update', 'Restoring previous version']
    monkeypatch.setattr(mod_updates, 'change_mod_state', original)
    events.clear()
    mod_updates.install_release(scan_mods(root)[0], offer, ModOperationContext(root), guard=lambda: None,
        downloader=downloader, progress=lambda phase, *args: events.append(phase))
    assert events[-1] == 'Verifying installation'
