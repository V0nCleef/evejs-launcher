"""Installed renderer use must survive server/package/journal replacement."""
import configparser
import os
from pathlib import Path

import pytest

from src.core import dlss5, launcher
from src.core.dlss5_runtime import prepare_installed_dlss5
from src.core.mod_manifest import Mod
from src.core.mod_settings import ModSettingsContext


@pytest.fixture
def renderer(tmp_path):
    client = tmp_path / "client" / "tq"
    binary = client / "bin64"
    binary.mkdir(parents=True)
    for name in ("_trinity_dx12.dll", "dxgi.dll", "renodx-dlss5.addon64", "nvngx_dlssnr.dll", "sl.dlss_nr.dll"):
        (binary / name).write_bytes(b"installed renderer fixture")
    (binary / "ReShade.ini").write_text(
        "[ADDON]\nLoadFromDllMain=another.addon64\n"
        f"[GENERAL]\nEffectSearchPaths=.{os.sep}shaders\nPresetPath=.{os.sep}preset.ini\n"
        "[RenoDX.DLSS5]\nNeuralUplift=0\nNRIntensity=0.75\n")
    profile = tmp_path / "profiles" / "pilot" / "tq"
    profile.mkdir(parents=True)
    return client, profile


def test_renderer_needs_no_server_package_receipt_or_pinned_version(renderer, monkeypatch):
    client, profile = renderer
    monkeypatch.setattr(dlss5, "ensure_dlss5_client_mod", lambda *_a: pytest.fail("no installer on launch"))
    env = prepare_installed_dlss5(profile, client)
    assert env["TRINITYPLATFORM"] == "dx12"
    assert env["EVEJS_DLSS5"] == "on"
    assert Path(env["RESHADE_BASE_PATH_OVERRIDE"]) == profile.parent / "DLSS5"
    text = (profile.parent / "DLSS5" / "ReShade.ini").read_text()
    assert "NeuralUplift=0" in text
    assert "another.addon64,renodx-dlss5.addon64" in text
    assert str(client / "bin64" / "shaders") in text


def test_previous_public_profile_preferences_survive_server_root_change(renderer):
    client, profile = renderer
    old = profile.parent / "mods" / ("a" * 24)
    old.mkdir(parents=True)
    (old / "ReShade.ini").write_text("[RenoDX.DLSS5]\nNeuralUplift=1\nNRIntensity=0.42\n")
    env = prepare_installed_dlss5(profile, client)
    text = (Path(env["RESHADE_BASE_PATH_OVERRIDE"]) / "ReShade.ini").read_text()
    assert "NeuralUplift=1" in text
    assert "NRIntensity=0.42" in text
    # Once imported, another root's config cannot reset the stable preference.
    (old / "ReShade.ini").write_text("[RenoDX.DLSS5]\nNeuralUplift=0\n")
    assert prepare_installed_dlss5(profile, client) == env
    assert "NeuralUplift=1" in (Path(env["RESHADE_BASE_PATH_OVERRIDE"]) / "ReShade.ini").read_text()


def test_newer_public_preferences_win_over_an_old_legacy_profile(renderer):
    client, profile = renderer
    legacy = profile.parent / "DLSS5" / "ReShade.ini"
    legacy.parent.mkdir()
    legacy.write_text("[ADDON]\nAddonPath=..\\tq\\bin64\n[RenoDX.DLSS5]\nNeuralUplift=0\n")
    old = profile.parent / "mods" / ("b" * 24) / "ReShade.ini"
    old.parent.mkdir(parents=True)
    old.write_text("[RenoDX.DLSS5]\nNeuralUplift=1\nNRIntensity=0.31\n")
    os.utime(legacy, (1, 1))
    prepare_installed_dlss5(profile, client)
    assert "NeuralUplift=1" in legacy.read_text()
    assert "NRIntensity=0.31" in legacy.read_text()


def _windows_error(code):
    error = PermissionError("fixture")
    error.winerror = code
    return error


@pytest.mark.parametrize("code", [5, 32, 33] + (["reader"] if os.name == "nt" else []))
def test_busy_preference_replace_retries_the_same_flushed_file(tmp_path, monkeypatch, code):
    target = tmp_path / "ReShade.ini"
    target.write_bytes(b"old")
    replace = os.replace
    attempts = []

    def busy_once(source, destination):
        assert destination == target and target.read_bytes() == b"old"
        assert source.read_bytes() == b"new"
        attempts.append(source)
        if len(attempts) == 1:
            if code == "reader":
                # Windows' regular file reader denies FILE_SHARE_DELETE.
                with target.open("rb"):
                    return replace(source, destination)
            raise _windows_error(code)
        return replace(source, destination)

    monkeypatch.setattr(dlss5.os, "replace", busy_once)
    dlss5._write_text_atomic(target, "new")
    assert 2 <= len(attempts) <= 5 and len(set(attempts)) == 1
    assert target.read_bytes() == b"new"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("change", ["edited", "replaced", "created", "removed", "staging", "temp-edit", "folder"])
def test_busy_preference_retry_refuses_changed_files(tmp_path, monkeypatch, change):
    folder = tmp_path / "DLSS5"
    folder.mkdir()
    target = folder / "ReShade.ini"
    if change != "created":
        target.write_bytes(b"old")
    replace = os.replace
    attempts = []

    def busy(source, destination):
        attempts.append(source)
        raise _windows_error(5)

    def intervene(_duration):
        staged, = attempts
        if change == "removed":
            target.unlink()
        elif change == "created":
            target.write_bytes(b"new")
        elif change == "folder":
            folder.rename(tmp_path / "moved")
            folder.mkdir()
            target.write_bytes(b"old")
            staged.write_bytes(b"foreign")
        elif change == "staging":
            other = tmp_path / "foreign"
            other.write_bytes(b"foreign")
            replace(other, staged)
        elif change == "temp-edit":
            staged.write_bytes(b"tampered")
        else:
            stamp = target.stat().st_mtime_ns
            if change == "replaced":
                other = tmp_path / "other"
                other.write_bytes(b"old")
                replace(other, target)
            else:
                target.write_bytes(b"new")
            os.utime(target, ns=(stamp, stamp))

    monkeypatch.setattr(dlss5.os, "replace", busy)
    monkeypatch.setattr(dlss5, "sleep", intervene)
    with pytest.raises(OSError, match="changed"):
        dlss5._write_text_atomic(target, "launcher")
    staged, = attempts
    if change == "removed":
        assert not target.exists()
    else:
        assert target.read_bytes() == (b"new" if change in {"created", "edited"} else b"old")
    if change in {"staging", "folder"}:
        assert staged.read_bytes() == b"foreign"
    else:
        assert not staged.exists()


@pytest.mark.parametrize("error,expected_attempts", [(_windows_error(32), 5), (OSError(5, "I/O"), 1)])
def test_permanent_preference_failure_is_bounded_and_cleans_up(tmp_path, monkeypatch, error, expected_attempts):
    target = tmp_path / "ReShade.ini"
    target.write_bytes(b"old")
    attempts = []
    delays = []

    def fail(source, destination):
        attempts.append(source)
        raise error

    monkeypatch.setattr(dlss5.os, "replace", fail)
    monkeypatch.setattr(dlss5, "sleep", delays.append)
    with pytest.raises(OSError) as exc:
        dlss5._write_text_atomic(target, "new")
    assert exc.value is error
    assert len(attempts) == expected_attempts and len(delays) == expected_attempts - 1
    assert sum(delays) < 0.5
    assert target.read_bytes() == b"old"
    assert list(tmp_path.iterdir()) == [target]


def test_failed_preference_flush_retries_cleanup_only(tmp_path, monkeypatch):
    target = tmp_path / "ReShade.ini"
    target.write_bytes(b"original")
    unlink = Path.unlink
    removals = []

    def full(_fd):
        raise OSError("disk full")

    def busy_once(path):
        assert path.parent == tmp_path and path.name.startswith(".ReShade.ini.")
        removals.append(path)
        if len(removals) == 1:
            raise _windows_error(32)
        unlink(path)

    monkeypatch.setattr(dlss5.os, "fsync", full)
    monkeypatch.setattr(Path, "unlink", busy_once)
    with pytest.raises(OSError, match="disk full"):
        dlss5._write_text_atomic(target, "new")
    assert len(removals) == 2 and removals[0] == removals[1]
    assert target.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [target]


def test_partial_settings_form_draft_overrides_imported_preferences(renderer):
    client, profile = renderer
    draft = profile.parent / "DLSS5" / "ReShade.ini"
    draft.parent.mkdir()
    draft.write_text("[RenoDX.DLSS5]\nNeuralUplift=1\n")
    prepare_installed_dlss5(profile, client)
    assert "NeuralUplift=1" in draft.read_text()
    assert "NRIntensity=0.75" in draft.read_text()


def test_each_pilot_keeps_private_neural_rendering_state(renderer):
    client, first = renderer
    second = first.parent.parent / "second" / "tq"
    second.mkdir(parents=True)
    a = prepare_installed_dlss5(first, client)
    b = prepare_installed_dlss5(second, client)
    config = Path(a["RESHADE_BASE_PATH_OVERRIDE"]) / "ReShade.ini"
    config.write_text(config.read_text().replace("NeuralUplift=0", "NeuralUplift=1"))
    prepare_installed_dlss5(second, client)
    assert a["RESHADE_BASE_PATH_OVERRIDE"] != b["RESHADE_BASE_PATH_OVERRIDE"]
    assert "NeuralUplift=0" in (Path(b["RESHADE_BASE_PATH_OVERRIDE"]) / "ReShade.ini").read_text()


@pytest.mark.parametrize("saved_key", [None, "0", "118", "117"])
def test_direct_renderer_normalizes_f6_without_resetting_private_preferences(renderer, saved_key):
    client, profile = renderer
    config = profile.parent / "DLSS5" / "ReShade.ini"
    config.parent.mkdir()
    config.write_text(
        f"[ADDON]\nAddonPath={client / 'bin64'}\n"
        "LoadFromDllMain=another.addon64,renodx-dlss5.addon64\n"
        "[GENERAL]\nPresetPath=custom-preset.ini\n"
        "[RenoDX.DLSS5]\nEnableHooks=2\nNeuralUplift=0\nNRIntensity=0.42\n"
        + (f"NRToggleKey={saved_key}\n" if saved_key is not None else "")
    )
    expected = configparser.RawConfigParser()
    expected.read_string(config.read_text())
    expected["RenoDX.DLSS5"]["NRToggleKey"] = "117"
    client_preferences = (client / "bin64" / "ReShade.ini").read_bytes()

    prepare_installed_dlss5(profile, client)

    actual = configparser.RawConfigParser()
    actual.read_string(config.read_text())
    assert actual == expected
    assert (client / "bin64" / "ReShade.ini").read_bytes() == client_preferences
    prepared = config.read_bytes()
    prepare_installed_dlss5(profile, client)
    assert config.read_bytes() == prepared


@pytest.mark.parametrize("problem", ["missing", "bad-ini", "write-failure"])
def test_optional_renderer_preparation_cannot_raise_into_character_launch(renderer, monkeypatch, problem):
    client, profile = renderer
    if problem == "missing":
        (client / "bin64" / "nvngx_dlssnr.dll").unlink()
    elif problem == "bad-ini":
        (client / "bin64" / "ReShade.ini").write_text("[RenoDX.DLSS5]\nNeuralUplift=0\nNeuralUplift=1\n")
    else:
        monkeypatch.setattr("src.core.dlss5_runtime._write_text_atomic", lambda *_a: (_ for _ in ()).throw(PermissionError("fixture")))
    env = prepare_installed_dlss5(profile, client)
    assert env.get("TRINITYPLATFORM") in (None, "dx12")


def test_launch_reaches_spawn_despite_invalid_dlss_package_and_unknown_server(renderer, monkeypatch, tmp_path):
    client, profile = renderer
    exe = client / "bin64" / "exefile.exe"
    exe.write_bytes(b"fixture executable")
    root = tmp_path / "EveJS-future"
    root.mkdir()
    (root / "package.json").write_text('{"name":"future-evejs","version":"999999.1"}')
    invalid = Mod(name="Broken DLSS", path=root / "mods" / "DLSS5", active=True,
                  id="evejs-dlss5", valid=False, error="unreadable receipt")
    monkeypatch.setattr(launcher, "get_client_exe_path", lambda *_a: exe)
    monkeypatch.setattr(launcher, "_resolve_client_resource_cache", lambda *_a: tmp_path)
    monkeypatch.setattr(launcher, "prepare_evejs_client_certificate_trust", lambda *_a: False)
    monkeypatch.setattr(launcher, "scan_mods", lambda *_a: [invalid])
    captured = {}
    def prepare(*_a, **kwargs):
        assert kwargs["mods"] == ()
        from src.core.mod_api_runtime import PreparedClientMods
        return PreparedClientMods({}, (), ())
    monkeypatch.setattr(launcher, "prepare_public_client_mods", prepare)
    monkeypatch.setattr(launcher, "launch_eve_client", lambda _exe, env, _cwd, **_kw: captured.update(env=env) or "spawned")
    assert launcher.launch_client(str(root), profile, client_path=str(client)) == "spawned"
    assert captured["env"]["TRINITYPLATFORM"] == "dx12"


def test_dlss_settings_form_uses_same_root_independent_profile_directory(tmp_path):
    profile = tmp_path / "profile"
    profile.mkdir()
    for name in ("old-server", "new-server"):
        root = tmp_path / name
        folder = root / "mods" / "DLSS5"
        folder.mkdir(parents=True)
        context = ModSettingsContext(root, folder, profile_root=profile)
        assert context.mod_data_root == profile / "DLSS5"
