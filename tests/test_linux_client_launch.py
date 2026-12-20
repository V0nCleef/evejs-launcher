"""Exercise the production Proton preparation boundary without running EVE."""
from dataclasses import replace
import subprocess
import json
import sys
from types import SimpleNamespace

import pytest

from test_linux_installation import linux_installation
from src.core import linux_client
from src.core.launcher import ClientLaunchContext
from src.core.overview_state import OverviewBridgeLaunch
from src.workers.client_launch_worker import ClientLaunchRequest

pytestmark = pytest.mark.skipif(sys.platform != 'linux', reason='Linux profile links and locks')
_NATIVE_POPEN = subprocess.Popen


@pytest.fixture(params=[3396210, 3724492])
def prepared_launch(linux_installation, monkeypatch, tmp_path, request):
    return prepare_linux_launch(linux_installation, monkeypatch, tmp_path, request.param)


def prepare_linux_launch(linux_installation, monkeypatch, tmp_path, build):
    if build == 3724492:
        conf = linux_installation.root / ".evejs-linux.conf"
        conf.write_text(conf.read_text().replace("261108.1", "261130.2").replace("3396210", "3724492"))
        (linux_installation.root / "config/version.json").write_text(json.dumps({"evejsVersion": "261130.2"}))
        ini = linux_installation.client / "start.ini"
        ini.write_text(ini.read_text().replace("3396210", "3724492"))
    from src.core import launcher, client_autologin, mod_api_runtime, mod_client_notifications, shared_client_settings
    monkeypatch.setattr(linux_client.LinuxInstallation, 'verified_market_binary', lambda self: tmp_path / 'market')
    for method in ('require_client_trust', 'require_client_patches', 'require_prefix', 'require_backend_tls'):
        monkeypatch.setattr(linux_client, method, lambda *args: None)
    monkeypatch.setattr(launcher, 'wait_for_client_endpoints', lambda *args: None)
    monkeypatch.setattr(launcher, '_resolve_client_resource_cache', lambda *args: linux_installation.cache / 'ResFiles')
    monkeypatch.setattr(shared_client_settings, 'require_shared_settings_support', lambda *args: None)
    monkeypatch.setattr(client_autologin, 'inspect_auto_login_capability', lambda *args: SimpleNamespace(supported=True))
    monkeypatch.setattr(client_autologin, 'require_auto_login_arguments', lambda *args, **kwargs: ('/login=fixture',))
    monkeypatch.setattr(linux_client, 'ProtonClientProcess', lambda raw, option, exe: raw)
    calls = []
    monkeypatch.setattr(linux_client.subprocess, 'Popen', lambda command, **kwargs: calls.append((command, kwargs)) or SimpleNamespace(pid=123))
    mods = SimpleNamespace(environment={'EVEJS_FIXTURE_MOD': 'ready'}, arguments=('/fixtureMod=ready',))
    monkeypatch.setattr(mod_api_runtime, 'prepare_public_client_mods', lambda *args, **kwargs: mods)
    monkeypatch.setattr(mod_client_notifications, 'start_client_notifications', lambda *args, **kwargs: None)
    launch = ClientLaunchRequest('fixture-account', 'Fixture Pilot', str(linux_installation.root),
        str(linux_installation.client), tmp_path / 'profiles', ClientLaunchContext.native(), auto_login_enabled=True)
    return launch, calls


@pytest.mark.parametrize('requested,has_dx12,expected', [
    ('dx12', True, 'dx12'), ('dx11', True, 'dx11'), ('dx12', False, 'dx11'),
])
def test_saved_renderer_reaches_proton_without_changing_translation_stack(
    prepared_launch, linux_installation, monkeypatch, requested, has_dx12, expected,
):
    request, calls = prepared_launch
    monkeypatch.delenv('EVEJS_CLIENT_RENDERER', raising=False)
    monkeypatch.delenv('TRINITYPLATFORM', raising=False)
    config = linux_installation.root / 'tools/ClientSETUP/scripts/EvEJSConfig.bat'
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f'set "EVEJS_CLIENT_RENDERER={requested}"\n')
    renderer = linux_installation.client / 'bin64/_trinity_dx12.dll'
    if has_dx12:
        renderer.write_bytes(b'client renderer fixture')
    else:
        renderer.unlink(missing_ok=True)

    linux_client.perform_linux_client_launch(request)

    command, options = calls[0]
    assert options['env']['TRINITYPLATFORM'] == expected
    assert command[:2] == [str(linux_installation.proton), 'run']


@pytest.mark.parametrize('saved,preference,has_dx12,expected', [
    ('dx12', 'auto', True, 'dx12'), ('dx11', 'auto', True, 'dx11'),
    ('dx12', 'auto', False, 'dx11'), ('dx11', 'dx12', False, 'dx11'),
    ('dx11', 'dx12', True, 'dx12'), ('dx12', 'dx11', True, 'dx11'),
])
def test_selected_renderer_reaches_a_real_linux_probe_process(
    prepared_launch, linux_installation, monkeypatch, tmp_path, saved, preference, has_dx12, expected,
):
    request, _calls = prepared_launch
    monkeypatch.delenv('EVEJS_CLIENT_RENDERER', raising=False)
    monkeypatch.delenv('TRINITYPLATFORM', raising=False)
    config = linux_installation.root / 'tools/ClientSETUP/scripts/EvEJSConfig.bat'
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(f'set "EVEJS_CLIENT_RENDERER={saved}"\n')
    renderer = linux_installation.client / 'bin64/_trinity_dx12.dll'
    if has_dx12:
        renderer.write_bytes(b'client renderer fixture')
    else:
        renderer.unlink(missing_ok=True)
    output = tmp_path / 'probe-output.txt'
    monkeypatch.setenv('EVEJS_RENDERER_PROBE_OUTPUT', str(output))
    # Replace only this fixture's inert Proton placeholder with a child-env
    # recorder. No actual Proton installation or EVE binary runs in this test.
    linux_installation.proton.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$TRINITYPLATFORM" "$@" > "$EVEJS_RENDERER_PROBE_OUTPUT"\n'
    )
    linux_installation.proton.chmod(0o755)
    monkeypatch.setattr(linux_client.subprocess, 'Popen', _NATIVE_POPEN)

    process = linux_client.perform_linux_client_launch(replace(request, client_renderer=preference))
    try:
        assert process.wait(timeout=5) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)

    observed = output.read_text().splitlines()
    assert observed[0] == expected
    assert observed[1:3] == ['run', str(linux_installation.client / 'bin64/exefile.exe')]
    assert '/port:26000' in observed


def test_idless_named_launch_preserves_manual_login_and_adds_portable_mod_options(prepared_launch):
    request, calls = prepared_launch
    linux_client.perform_linux_client_launch(request)
    command, options = calls[0]
    assert command[1] == 'run'
    assert '/login=fixture' not in command
    assert '/fixtureMod=ready' in command
    assert options['env']['EVEJS_FIXTURE_MOD'] == 'ready'
    assert '/server:127.0.0.1' in command and '/port:26000' in command
    assert any(value.startswith('/settingsprofile=EveJSLauncher_') for value in command)
    assert options['start_new_session']


def test_authenticated_launch_passes_login_and_wine_visible_overview_ack(prepared_launch, tmp_path):
    request, calls = prepared_launch
    ack = tmp_path / 'overview ack'
    request = replace(request, character_id=42, account_id=7,
        overview_bridge=OverviewBridgeLaunch('capture|42', ack))
    linux_client.perform_linux_client_launch(request)
    command, options = calls[0]
    assert '/login=fixture' in command
    assert options['env']['EVEJS_OVERVIEW_BRIDGE'] == 'capture|42'
    assert options['env']['EVEJS_OVERVIEW_ACK_PATH'] == linux_client.wine_path(ack)


def test_two_launchers_for_one_account_use_distinct_owned_process_markers(prepared_launch):
    request, calls = prepared_launch
    first = linux_client.perform_linux_client_launch(request)
    first_alias = first.settings_alias
    second = linux_client.perform_linux_client_launch(request)
    first_option = next(arg for arg in calls[0][0] if arg.startswith('/settingsprofile='))
    second_option = next(arg for arg in calls[1][0] if arg.startswith('/settingsprofile='))
    assert first_option != second_option
    assert first_alias[0] != second.settings_alias[0]
    assert first_alias[0].resolve() == second.settings_alias[0].resolve()


def test_failed_spawn_removes_only_its_disposable_settings_alias(prepared_launch, monkeypatch):
    request, calls = prepared_launch
    def fail(*args, **kwargs):
        raise OSError('fixture spawn failure')
    monkeypatch.setattr(linux_client.subprocess, 'Popen', fail)
    with pytest.raises(OSError, match='spawn failure'):
        linux_client.perform_linux_client_launch(request)
    installation = linux_client.LinuxInstallation.load(request.evejs_root)
    assert not list(linux_client.settings_base(installation).glob('settings_EveJSLauncher_run_*'))
    account = linux_client.account_profile_name(installation, request.username)
    assert (linux_client.settings_base(installation) / ('settings_' + account)).is_dir()
