"""LU upgrades must carry the selected UI as well as the character ID."""
from dataclasses import replace
import json
import sys
from types import SimpleNamespace

import pytest

from test_linux_installation import linux_installation
from test_lu_shared_settings import migrated, roster, source
from src.core import shared_settings_profile as profiles
from src.core.groups import installation_group_identity
from src.core.lu_docker import compose_document
from src.core.lu_shared_settings import previous_profile_for_launch, recover_shared_source
from src.core.runtime.data import RuntimeDataSelection
from src.core.runtime.docker_compose import parse_compose_config


_LAYOUT = {"core_char_21.dat": b"~old-layout", "core_user_11.dat": b"~user-interface",
           "core_public__.yaml": b"device:\n  antiAliasing: [1, 2]\n"}


def store(root):
    # Derive the key the same way a running Compose project would report it.
    # Don't duplicate the expected volume name or suffix from the migration code.
    ports = dict(game=43101, image=43102, proxy=43103, market=43104, monitor=43105)
    document = compose_document(root, ports, cdn_port=8443, trading=True)
    for service in document["services"].values():
        for mount in service.get("volumes", []):
            if mount["type"] == "bind":
                mount["source"] = str(root / mount["source"])
    observed = parse_compose_config(document)
    assert observed.game_store_identity
    return RuntimeDataSelection(None, observed.endpoints, "docker:" + "d"*64,
                                group_identity=observed.game_store_identity)


def write_layout(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for name, value in _LAYOUT.items():
        (folder / name).write_bytes(value)
    (folder / "core_user__.dat").write_bytes(b"~anonymous")
    (folder / "prefs.ini").write_bytes(b"username=old-login\n")


@pytest.fixture(autouse=True)
def closed(monkeypatch, tmp_path):
    monkeypatch.setattr("src.core.overview_patch.is_eve_client_running", lambda: False)
    monkeypatch.setattr("src.core.lu_client_trust.is_eve_client_running", lambda: False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "profile"))


@pytest.mark.parametrize("backend", ["native", "docker_compose"])
@pytest.mark.parametrize("automatic", [False, True])
def test_storage_transition_keeps_character_ui_and_graphics(tmp_path, monkeypatch, backend, automatic):
    old, current, cfg = migrated(tmp_path, monkeypatch, backend)
    cfg = recover_shared_source(cfg, roster())
    profile = tmp_path / "launcher" / "Profiles" / "pilot1" / "tq"
    profile.mkdir(parents=True)
    folder = tmp_path / "launcher" / "SharedSettings"
    storage = folder.parent / "SharedProfiles"
    previous = previous_profile_for_launch(cfg, store(current))
    prior_key = installation_group_identity(cfg, store(old))
    current_key = installation_group_identity(cfg, store(current))
    if backend == "docker_compose":
        assert previous.storage_identity == prior_key != current_key
    else:
        assert previous.storage_identity is None and prior_key == current_key
        previous = None  # The Windows native namespace is already stable.
    monkeypatch.setattr(profiles, "_prepare_shared_settings_binding", lambda tq, path, **_: path)
    monkeypatch.setattr(profiles.platform, "get_eve_settings_path", lambda *_: tmp_path / "unused")
    origin = profiles.SharedSettingsSource(**source(old))
    if automatic:
        selected = profiles.resolve_shared_profile_source(profile, folder, None,
            account_id=11, character_id=21, evejs_root=str(old), storage_identity=prior_key, storage_root=storage)
        assert selected == origin
    main = profiles.shared_profile_main_folder(profile, origin, evejs_root=str(old),
        storage_identity=prior_key, storage_root=storage)
    write_layout(main)
    before = {p.name: p.read_bytes() for p in main.iterdir()}
    new_source = profiles.SharedSettingsSource(**cfg["shared_settings_source"])
    params = dict(evejs_root=str(current), storage_identity=current_key, storage_root=storage, previous=previous)
    requested = None if automatic else new_source
    # Another pilot can be the first to log in after the transfer.
    follower = profile.parent.parent / "pilot2" / "tq"
    follower.mkdir(parents=True)
    prior_follower = profiles.prepare_shared_profile_launch(follower, None if automatic else origin,
        account_id=12, character_id=22, evejs_root=str(old), storage_identity=prior_key, storage_root=storage)
    (prior_follower / "core_public__.yaml").write_bytes(b"device:\n  antiAliasing: [1, 0]\n")
    destination = profiles.prepare_shared_profile_launch(follower, requested, account_id=12, character_id=22, **params)
    assert (destination / "core_char_22.dat").read_bytes() == _LAYOUT["core_char_21.dat"]
    assert b"antiAliasing: [1, 0]" in (destination / "core_public__.yaml").read_bytes()
    assert not (destination / "prefs.ini").exists()
    assert not (destination / "core_user__.dat").exists()
    if automatic:
        assert profiles.resolve_shared_profile_source(follower, folder, None, account_id=12, character_id=22,
            initialize=False, **params) == new_source
    launched = profiles.prepare_shared_profile_launch(profile, requested, account_id=11, character_id=21, **params)
    assert {name: (launched / name).read_bytes() for name in _LAYOUT} == _LAYOUT
    if main != launched:
        assert not (launched / "prefs.ini").exists()
        assert not (launched / "core_user__.dat").exists()
    (launched / "core_char_21.dat").write_bytes(b"~current-layout")
    again = profiles.prepare_shared_profile_launch(profile, requested, account_id=11, character_id=21, **params)
    assert (again / "core_char_21.dat").read_bytes() == b"~current-layout"
    if main != launched:
        assert {p.name: p.read_bytes() for p in main.iterdir()} == before


def test_reject_different_client_or_volume(tmp_path, monkeypatch):
    old, new, cfg = migrated(tmp_path, monkeypatch, "native")
    assert previous_profile_for_launch(cfg, None).evejs_root == str(old)
    assert previous_profile_for_launch(dict(cfg, client_path=str(new / "other")), None) is None
    other = tmp_path / "b"
    old, new, cfg = migrated(other, monkeypatch, "docker_compose")
    assert previous_profile_for_launch(cfg, store(new)).evejs_root == str(old)
    assert previous_profile_for_launch(cfg, None) is None
    assert previous_profile_for_launch(cfg, store(old)) is None
    assert previous_profile_for_launch(cfg, store(other)) is None
    assert previous_profile_for_launch(cfg, SimpleNamespace(**vars(store(new)))) is None
    assert previous_profile_for_launch(dict(cfg, lu_docker_previous_image="bad"), store(new)) is None


@pytest.mark.skipif(sys.platform != "linux", reason="Proton prefix and named settings")
@pytest.mark.parametrize("changed", ["prefix", "cache", "client", "username", "scope", "donor"])
def test_proton_transfer_refuses_another_account_or_client(linux_installation, tmp_path, changed):
    from src.core.linux_profiles import enroll_profile, transferred_settings, LinuxSetupError

    original = linux_installation
    profile = tmp_path / "Profiles" / "pilot1"
    profile.mkdir(parents=True)
    docker = changed in ("scope", "donor")
    current_scope = "docker:" + "d" * 64 if docker else ""
    saved_scope = ("broken" if changed == "scope" else "docker:" + "c" * 64) if docker else ""
    enroll_profile(profile, original, "pilot1", settings_scope=saved_scope)
    marker = profile / ".evejs-linux-profile.json"
    before = marker.read_bytes()
    previous = profiles.PreviousProfile(str(original.root), storage_identity="former" if docker else None)
    current = replace(original, root=tmp_path / "current") if changed != "scope" else original
    if changed in ("prefix", "cache", "client"):
        current = replace(current, **{changed: tmp_path / "foreign"})
    user = "pilot2" if changed == "username" else "pilot1"
    with pytest.raises(LinuxSetupError, match="another installation|different Proton"):
        host, scope, prior = transferred_settings(profile, current, user, current_scope, previous)
        assert prior is None
        enroll_profile(profile, host, user, settings_scope=scope)
    assert marker.read_bytes() == before


def test_refuse_tampered_prior_automatic_marker(tmp_path, monkeypatch):
    old, new, cfg = migrated(tmp_path, monkeypatch, "docker_compose")
    prev = previous_profile_for_launch(cfg, store(new))
    tq = tmp_path / "Profiles/pilot1/tq"
    folder = tmp_path / "SharedSettings"
    profiles.resolve_shared_profile_source(tq, folder, None, evejs_root=str(old), account_id=11, character_id=21,
                                            storage_identity=prev.storage_identity)
    marker, = (tmp_path / "SharedProfiles").glob("automatic-source-*.json")
    data = json.loads(marker.read_text())
    data["source"]["evejs_root"] = str(tmp_path / "foreign")
    marker.write_text(json.dumps(data))
    with pytest.raises(profiles.SharedSettingsError, match="verified"):
        profiles.resolve_shared_profile_source(tq, folder, None, account_id=11, character_id=21, evejs_root=str(new),
            storage_identity=installation_group_identity(cfg, store(new)), previous=prev)
    assert list(marker.parent.glob("automatic-source-*.json")) == [marker]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions and EVE settings paths")
@pytest.mark.parametrize("docker", [False, True], ids=["native", "docker"])
def test_windows_recovery_through_character_button_to_client_process(tmp_path, monkeypatch, docker):
    from test_launcher import _accept_fixture_cache, _prepared_copy, _docker_context, _docker_endpoints
    from test_lu_client_trust import world, bundles, bundle, OLD, NEW
    from src import app, config
    from src.core import launcher

    old, new, cfg = migrated(tmp_path, monkeypatch, "docker_compose" if docker else "native")
    tq = tmp_path / "tq"
    exe = _prepared_copy(tmp_path / "fixture", tq, monkeypatch)
    (new / "package.json").write_text('{"version":"261223.2"}')
    world(new, NEW)
    paths = bundles(tq, bundle(OLD, NEW))
    _accept_fixture_cache(monkeypatch)
    cfg = recover_shared_source(cfg, roster())
    assert cfg == config.load()
    cfg["auto_login_enabled"] = False
    selected = store(new) if docker else RuntimeDataSelection(None, None, "native:installed")
    ctx = _docker_context(_docker_endpoints()) if docker else launcher.ClientLaunchContext.native()
    if docker:
        selected = replace(selected, target_identity=ctx.target_identity)
    accounts = roster()
    accounts[0].banned = False
    window = SimpleNamespace(
        _cfg=cfg, _data_selection=selected, _resolve_client_launch_context=lambda: (ctx, ""),
        _resolve_configured_client_path=lambda *_: tq, _overview_kwargs=lambda: None,
        _tracker=SimpleNamespace(is_account_running=lambda _: False), _accounts=accounts,
        _docker_mode=lambda: docker)
    base = tmp_path / "launcher" / "Profiles"
    monkeypatch.setattr(app, "PROFILES_ROOT", base)
    monkeypatch.setattr(app, "wait_for_client_endpoints", lambda *_: None)
    monkeypatch.setattr(app, "require_client_endpoints_ready", lambda *_: None)
    monkeypatch.setattr(app, "require_shared_settings_support", lambda *_: None)
    monkeypatch.setattr(launcher, "check_stock_firewall", lambda *_: None)
    monkeypatch.setattr(launcher, "check_stock_certificate", lambda *_: None)
    monkeypatch.setattr(launcher, "check_stock_offline_backend", lambda *_: None)
    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _: exe)
    captured = []
    monkeypatch.setattr(launcher, "launch_eve_client",
        lambda *args, **kw: captured.append(kw["arguments"]) or SimpleNamespace(pid=12345))
    old_main = profiles.shared_profile_main_folder(base / "pilot1/tq", profiles.SharedSettingsSource(**source(old)),
        evejs_root=str(old), storage_identity=installation_group_identity(cfg, store(old)))
    write_layout(old_main)
    for _ in range(2):
        request = app.MainWindow._make_client_launch_request(window, "pilot1", "Pilot One", 21)
        assert request.shared_settings_source.as_dict() == source(new)
        assert request.shared_settings_storage_identity == installation_group_identity(cfg, selected)
        assert app._perform_client_launch(request).pid == 12345
        assert all(path.read_bytes() == bundle(NEW, OLD) for path in paths)
        main = profiles.shared_profile_main_folder(base / "pilot1/tq", request.shared_settings_source,
            evejs_root=str(new), storage_identity=request.shared_settings_storage_identity)
        assert (main / "core_char_21.dat").read_bytes() == _LAYOUT["core_char_21.dat"]
        assert b"antiAliasing: [1, 2]" in (main / "core_public__.yaml").read_bytes()
    assert len(captured) == 2 and captured[0] == captured[1]
    assert any(arg.startswith("/settingsprofile=EveJSLauncherShared_") for arg in captured[0])


@pytest.mark.skipif(sys.platform != "linux", reason="Proton prefix and named settings")
@pytest.mark.parametrize("docker", [False, True], ids=["native", "docker"])
@pytest.mark.parametrize("mode", ["shared", "separate", "automatic"])
def test_linux_move_through_profile_preparation_and_proton_spawn(
        linux_installation, tmp_path, monkeypatch, docker, mode):
    from test_linux_client_launch import prepare_linux_launch
    from test_docker_autologin import _fixture
    from test_lu_client_trust import world, bundles, bundle, OLD, NEW
    from src.core import linux_client, linux_docker_client, lu_linux_native
    from src.core.linux_installation import LinuxInstallation
    from src.core.linux_profiles import account_settings_path
    from src import config

    old, new, cfg = migrated(tmp_path, monkeypatch, "docker_compose" if docker else "native")
    cfg = recover_shared_source(cfg, roster())
    request, calls = prepare_linux_launch(linux_installation, monkeypatch, tmp_path, 3724492)
    setup = linux_installation.root
    cfg["client_path"] = str(linux_installation.client)
    if docker:
        monkeypatch.setattr(linux_docker_client, "require_docker_runtime", lambda *_: None)
        ca = setup / "_local/certs/xmpp-ca-cert.pem"
        ca.parent.mkdir(parents=True)
        ca.write_bytes(NEW + b"\n")
    else:
        cfg["lu_migration_rollbacks"]["default"]["restore"]["client_path"] = cfg["client_path"]
        monkeypatch.setattr(lu_linux_native, "has_binding", lambda p: p in (old, new))
        monkeypatch.setattr(lu_linux_native, "validate_binding", lambda *_: None)
        for root, version in ((old, "261130.2"), (new, "261223.2")):
            (root / "server").mkdir()
            (root / "server/index.js").write_text("prepared")
            (root / "config/server.json").write_text("{}")
            conf = (setup / ".evejs-linux.conf").read_text()
            (root / ".evejs-linux.conf").write_text(conf.replace(setup.name, root.name).replace("261130.2", version))
    world(old, NEW if docker else OLD)
    world(new, NEW)
    bundles(linux_installation.client, bundle(OLD, NEW))
    config.save(cfg)
    previous = previous_profile_for_launch(config.load(), store(new))
    assert previous.evejs_root == str(old)

    def launch(root, previous=None):
        opts = {}
        if docker:
            _, _, _, ctx, probe = _fixture(root)
            opts = dict(launch_context=ctx, docker_auto_login_probe=probe, linux_setup_root=str(setup))
        if previous is not None and mode != "separate":
            # The old Linux launcher used a runtime key. The new one uses the
            # same persistent playthrough namespace as Windows and the Mods UI.
            opts.update(shared_settings_storage_identity=installation_group_identity(cfg, store(root)),
                        shared_settings_storage_root=request.profiles_root.parent / "SharedProfiles")
        return linux_client.perform_linux_client_launch(replace(request, username="pilot1", account_id=11,
            character_id=21, auto_login_enabled=False, evejs_root=str(root),
            client_settings_mode="separate" if mode == "separate" else "shared",
            shared_settings_source=profiles.SharedSettingsSource(**source(root)) if mode == "shared" else None,
            previous_lu_profile=previous, **opts))

    setup_host = LinuxInstallation.load(setup if docker else old)
    tq = request.profiles_root / "pilot1/tq"
    if mode != "separate":
        target = _fixture(old)[3].target_identity if docker else None
        main = profiles.shared_profile_main_folder(tq, profiles.SharedSettingsSource(**source(old)),
            evejs_root=str(old), target_identity=target)
        write_layout(main)
    before = launch(old).settings_alias[1]
    if mode == "separate":
        assert before == account_settings_path(tq)
        write_layout(before)
    assert before.is_relative_to(setup_host.prefix) == (mode == "separate")
    marker = tq.parent / ".evejs-linux-profile.json"
    baseline = marker.read_bytes()
    for root, proof in ((new, previous), (new, previous), (old, None)):
        folder = launch(root, proof).settings_alias[1]
        for name in ("core_char_21.dat", "core_user_11.dat"):
            assert (folder / name).read_bytes() == _LAYOUT[name]
        # Preparing a login adds the account name and defaults to the YAML.
        assert b"antiAliasing: [1, 2]" in (folder / "core_public__.yaml").read_bytes()
        assert marker.read_bytes() == baseline
        if mode == "separate" or root == old:
            assert folder == before
        else:
            assert folder == profiles.shared_profile_main_folder(tq, profiles.SharedSettingsSource(**source(root)),
                evejs_root=str(root), storage_identity=installation_group_identity(cfg, store(root)))
    assert len(calls) == 4
    with pytest.raises(ValueError, match="another installation"):
        launch(new)
    assert len(calls) == 4
