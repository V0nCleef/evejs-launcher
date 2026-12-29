"""Use the client launch paths down to the EVE/Proton process boundary."""
from dataclasses import replace
import os
from pathlib import Path

import pytest

from src import app
from src.core import profiles, launcher, shared_client_settings
from src.core.launcher import ClientLaunchContext
from src.core.profile_graphics import personal_graphics
from src.workers.client_launch_worker import ClientLaunchRequest


@pytest.mark.parametrize("old_aa,old_shader", [("0", "3"), ("2", "1")])
def test_shared_personal_aa_keeps_its_required_shader_quality(old_aa, old_shader):
    source = b"device:\n  antiAliasing: [1, 0]\n  shaderQuality: [1, 1]\n"
    working = b"device:\n  antiAliasing: [2, 2]\n  shaderQuality: [2, 3]\n"
    result, defaults = personal_graphics(source, working, {"antiAliasing": old_aa, "shaderQuality": old_shader})
    assert result == working
    assert personal_graphics(source, result, defaults)[0] == working
    assert personal_graphics(source, working, {"antiAliasing": "2", "shaderQuality": "3"})[0] == source
    # A conflict in the pilot's own choices is never permission to increase GPU load.
    low = working.replace(b"shaderQuality: [2, 3]", b"shaderQuality: [2, 1]")
    assert b"shaderQuality: [1, 1]" in personal_graphics(source, low, defaults)[0]


@pytest.mark.parametrize("device", [
    "device: {antiAliasing: [99, 3], WindowMode: [123, 1]}",
    "device: # existing\n  antiAliasing: [99, 3]",
    "device:\n  antiAliasing: [99, 3]\n  unknownField: [1, 9]",
    "device:\n  WindowMode: [99, 1]",
])
def test_prefill_leaves_device_map_intact(tmp_path, device):
    public = tmp_path / "core_public__.yaml"
    public.write_text(device + "\nui:\n  username: [1, old]\n")
    for _ in range(2):
        profiles.prefill_username("pilot", settings_dir=tmp_path)
        saved = public.read_text()
        assert saved.startswith(device + "\nui:")
        assert saved.count("antiAliasing:") == device.count("antiAliasing:")
        assert '"pilot"' in saved


def test_repeat_launch_preserves_bom_and_does_not_rewrite_ready_profile(tmp_path, monkeypatch):
    public = tmp_path / "core_public__.yaml"
    public.write_bytes(b"\xef\xbb\xbfdevice:\r\n  antiAliasing: [93, 2]\r\n")
    profiles.prefill_username("pilot", settings_dir=tmp_path)
    first = public.read_bytes()
    assert first.startswith(b"\xef\xbb\xbfdevice:\r\n  antiAliasing: [93, 2]\r\n")
    assert first.count(b"device:") == first.count(b"antiAliasing:") == 1
    monkeypatch.setattr(profiles, "_atomic_write_text", lambda *a: pytest.fail("unnecessary rewrite"))
    profiles.prefill_username("pilot", settings_dir=tmp_path)


def test_personal_choices_do_not_copy_login_or_override_unedited_fields():
    current = b"device:\n  antiAliasing: [70, 2]\n  upscalingTechnique: [70, 1]\nui:\n  username: [70, source]\n"
    previous = (b"device:\n  antiAliasing: [80, 3]\n  upscalingTechnique: [90, 0]\n"
                b"  frameGeneration: [99, true]\nui:\n  username: [98, other]\n")
    result, defaults = personal_graphics(current, previous, {"antiAliasing":"0", "upscalingTechnique":"0"})
    assert defaults == {"antiAliasing":"2", "upscalingTechnique":"1"}
    assert b"antiAliasing: [80, 3]" in result and b"frameGeneration: [99, true]" in result
    assert b"upscalingTechnique: [70, 1]" in result and b"other" not in result
    assert personal_graphics(current, previous, None)[0] == current
    assert personal_graphics(current, b"ui:\n  antiAliasing: [2, 0]\n", {})[0] == current
    assert personal_graphics(current, b"device:\n  antiAliasing: [100, 0]\n", {"antiAliasing": "0"})[0] == current
    assert personal_graphics(current, b"device:\n  antiAliasing: [1, false]\n", {})[0] == current
    assert personal_graphics(current, b"device:\n  antiAliasing: [1, 0]\n  antiAliasing: [2, 2]\n", {})[0] == current


@pytest.fixture
def launch_profile(tmp_path, monkeypatch, request):
    monkeypatch.setattr("src.core.overview_patch.is_eve_client_running", lambda: False)
    if os.name == "nt":
        from test_launcher import _accept_fixture_cache, _prepared_copy
        root = tmp_path / "world"
        client = tmp_path / "tq"
        _prepared_copy(root, client, monkeypatch)
        _accept_fixture_cache(monkeypatch)
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
        monkeypatch.setattr(app, "wait_for_client_endpoints", lambda *a: None)
        monkeypatch.setattr(app, "require_client_endpoints_ready", lambda *a: None)
        monkeypatch.setattr(app, "require_shared_settings_support", lambda *a: None)
        for check in ("check_stock_firewall", "check_stock_certificate", "check_stock_offline_backend"):
            monkeypatch.setattr(launcher, check, lambda *a: None)

        def capture(exe, env, cwd, *, arguments):
            profile = exe.parent.parent
            for argument in arguments:
                if argument.startswith("/settingsprofile="):
                    return shared_client_settings.shared_settings_alias(
                        profile, profile_name=argument.split("=", 1)[1])[0]
            return profiles.get_eve_settings_path(str(profile))
        monkeypatch.setattr(launcher, "launch_eve_client", capture)
        launch = ClientLaunchRequest("alpha", "A", str(root), str(client),
                                     tmp_path / "Profiles", ClientLaunchContext.native())
    else:
        from test_linux_client_launch import prepare_linux_launch
        from src.core import linux_docker_client
        monkeypatch.setattr(linux_docker_client, "require_docker_runtime", lambda *a: None)
        install = request.getfixturevalue("linux_installation")
        launch, _ = prepare_linux_launch(install, monkeypatch, tmp_path, 3724492)
    return replace(launch, username="alpha", account_id=11, character_id=101, auto_login_enabled=False)


if os.name != "nt":
    from test_linux_installation import linux_installation


@pytest.mark.parametrize("edition,version", [("classic", "261223.2"), ("lu", "261130.2")])
@pytest.mark.parametrize("backend", ["native", "docker"])
@pytest.mark.parametrize("mode", ["shared", "separate"])
def test_relaunch_keeps_aa(launch_profile, edition, version, backend, mode):
    launch = launch_profile
    root = Path(launch.evejs_root)
    (root / "config").mkdir(exist_ok=True)
    (root / "config/version.json").write_text('{"evejsVersion":"' + version + '"}')
    if os.name == "nt":
        (root / "package.json").write_text('{"version":"' + version + '"}')
    else:
        conf = root / ".evejs-linux.conf"
        conf.write_text(conf.read_text().replace("261130.2", version))
    context = launch.launch_context
    if backend == "docker":
        context = replace(context, target_identity=edition + "-container",
                          settings_identity=edition + "-settings", monitor_generation=1)
    launch = replace(launch, client_settings_mode=mode, launch_context=context,
                     shared_settings_storage_identity="installation-groups:" + "a" * 64)

    def open_profile(req):
        result = app._perform_client_launch(req)
        folder = result if os.name == "nt" else result.settings_alias[0]
        return folder / "core_public__.yaml"

    first = open_profile(launch)
    first.write_text("device: {antiAliasing: [91, 3], upscalingTechnique: [92, 0]}\nui:\n  username: [1, alpha]\n")
    assert "antiAliasing: [91, 3]" in open_profile(launch).read_text()
    follower = replace(launch, username="bravo", account_id=22, character_id=202)
    second = open_profile(follower)
    if mode == "shared":
        assert "antiAliasing: [91, 3]" in second.read_text()
    second.write_text("device:\n  antiAliasing: [93, 2]\n  upscalingTechnique: [94, 1]\nui:\n  username: [95, bravo]\n")
    for _ in range(2):
        saved = open_profile(follower).read_text()
        assert "antiAliasing: [93, 2]" in saved and "upscalingTechnique: [94, 1]" in saved
        assert '"bravo"' in saved
    assert "antiAliasing: [91, 3]" in open_profile(launch).read_text()
