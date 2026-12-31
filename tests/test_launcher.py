"""Client environment and immutable runtime endpoint tests."""
from __future__ import annotations

from dataclasses import replace
import hashlib
from pathlib import Path

import pytest

from src.core import launcher, stock_client_3724492
from src.core.client_autologin import AutoLoginLaunch, build_auto_login_arguments
from src.core.launcher import ClientLaunchContext
from src.core.runtime.endpoints import Endpoint, RuntimeEndpoints


def _endpoint(name: str, port: int, target: int, protocol: str = "tcp") -> Endpoint:
    return Endpoint(
        service="market" if name == "market" else "server",
        host="127.0.0.1",
        port=port,
        target=target,
        protocol=protocol,
    )


def _docker_endpoints() -> RuntimeEndpoints:
    return RuntimeEndpoints(
        game=_endpoint("game", 32600, 26000),
        image=_endpoint("image", 32601, 26001),
        proxy=_endpoint("proxy", 32602, 26002),
        assets=_endpoint("assets", 34443, 26003),
        xmpp=_endpoint("xmpp", 35222, 5222),
        market=_endpoint("market", 40110, 40110),
    )


def _docker_context(endpoints: RuntimeEndpoints | None) -> ClientLaunchContext:
    return ClientLaunchContext.from_docker(
        endpoints,
        target_identity="docker:fixture-target",
        settings_identity="docker-settings:fixture-settings",
        monitor_generation=7,
    )


def _create_client_cache(client_tq: Path) -> Path:
    client_tq.mkdir(parents=True, exist_ok=True)
    resfiles = client_tq.parent / "ResFiles"
    resfiles.mkdir(parents=True, exist_ok=True)
    (client_tq.parent / "index_tranquility.txt").write_text(
        "fixture",
        encoding="utf-8",
    )
    return resfiles


def _accept_fixture_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    # These direct launch_client tests supply a Windows TQ tree without a
    # Proton setup. Keep Linux trust and profile tests in test_linux_client_launch.
    from src.core.host import IS_LINUX
    if IS_LINUX:
        monkeypatch.setattr(launcher, "prepare_evejs_client_certificate_trust", lambda *_: False)
    monkeypatch.setattr(
        launcher,
        "_validate_client_resource_cache_contents",
        lambda _resfiles: None,
    )


def test_explicit_remapped_proxy_populates_every_proxy_variant() -> None:
    env = launcher.build_env("C:/Fixture/EveJS", "http://127.0.0.1:32602")

    for key in (
        "http_proxy",
        "https_proxy",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "all_proxy",
        "ALL_PROXY",
    ):
        assert env[key] == "http://127.0.0.1:32602"

    assert env["EVEJS_PROXY_LOCAL_INTERCEPT"] == "1"
    assert env["EVEJS_PROXY_UNHANDLED_HOST_POLICY"] == "block"
    assert env["EVEJS_NO_PROXY"] == "127.0.0.1,localhost,::1"
    assert env["no_proxy"] == env["EVEJS_NO_PROXY"]
    assert env["NO_PROXY"] == env["EVEJS_NO_PROXY"]
    assert "launchdarkly.com" in env["EVEJS_DARKLY_BLOCK_HOSTS"]


def test_network_policy_preserves_inherited_blocked_hosts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EVEJS_PROXY_BLOCKED_HOSTS", "custom.invalid,.custom.invalid")

    env = launcher.build_env("C:/Fixture/EveJS")

    assert env["EVEJS_PROXY_BLOCKED_HOSTS"].startswith(
        "custom.invalid,.custom.invalid,"
    )
    assert env["EVEJS_PROXY_BLOCKED_HOSTS"].endswith(
        env["EVEJS_DARKLY_BLOCK_HOSTS"]
    )


def test_network_policy_discards_inherited_one_shot_launch_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EO_REMOTEFILECACHEFOLDER", "C:/stale-client/ResFiles")
    monkeypatch.setenv("EVEJS_OVERVIEW_BRIDGE", "capture:stale")
    monkeypatch.setenv("EVEJS_OVERVIEW_ACK_PATH", "C:/stale-client/ack.json")

    env = launcher.build_env("C:/Fixture/EveJS")

    assert "EO_REMOTEFILECACHEFOLDER" not in env
    assert "EVEJS_OVERVIEW_BRIDGE" not in env
    assert "EVEJS_OVERVIEW_ACK_PATH" not in env


def test_client_environment_aliases_non_ascii_windows_identity_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Legacy client identity stays ASCII while real Unicode paths are preserved."""
    identity = {
        "COMPUTERNAME": "测试电脑",
        "HOSTNAME": "测试电脑",
        "USERNAME": "测试用户",
        "USERDOMAIN": "测试域",
        "USERDNSDOMAIN": "测试域.example",
        "USERDOMAIN_ROAMINGPROFILE": "测试域",
        "LOGONSERVER": r"\\测试电脑",
    }
    unicode_paths = {
        "USERPROFILE": r"C:\Users\测试用户",
        "APPDATA": r"C:\Users\测试用户\AppData\Roaming",
        "LOCALAPPDATA": r"C:\Users\测试用户\AppData\Local",
        "TEMP": r"C:\Users\测试用户\AppData\Local\Temp",
        "TMP": r"C:\Users\测试用户\AppData\Local\Temp",
    }
    for key, value in {**identity, **unicode_paths}.items():
        monkeypatch.setenv(key, value)

    env = launcher.build_env(r"C:\游戏\EveJS")

    assert env["COMPUTERNAME"] == "EVEJS-PC"
    assert env["HOSTNAME"] == "EVEJS-PC"
    assert env["USERNAME"] == "EVEJS-USER"
    assert {
        key: env[key]
        for key in (
            "USERDOMAIN",
            "USERDNSDOMAIN",
            "USERDOMAIN_ROAMINGPROFILE",
            "LOGONSERVER",
        )
    } == {
        key: identity[key]
        for key in (
            "USERDOMAIN",
            "USERDNSDOMAIN",
            "USERDOMAIN_ROAMINGPROFILE",
            "LOGONSERVER",
        )
    }
    assert {key: env[key] for key in unicode_paths} == unicode_paths


def test_client_environment_preserves_existing_ascii_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = {
        "COMPUTERNAME": "CAPSULE-PC",
        "USERNAME": "capsuleer",
        "USERDOMAIN": "NEWEDEN",
    }
    for key, value in identity.items():
        monkeypatch.setenv(key, value)

    env = launcher.build_env("C:/Fixture/EveJS")

    assert {key: env[key] for key in identity} == identity


def test_resource_cache_validation_matches_play_bat_thresholds() -> None:
    assert launcher._MIN_RESOURCE_CACHE_HEX_DIRECTORIES == 240
    assert launcher._MIN_RESOURCE_CACHE_FILES == 50_000


def test_resource_cache_rejects_too_few_hex_directories(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resfiles = tmp_path / "ResFiles"
    (resfiles / "00").mkdir(parents=True)
    monkeypatch.setattr(launcher, "_MIN_RESOURCE_CACHE_HEX_DIRECTORIES", 2)
    monkeypatch.setattr(launcher, "_MIN_RESOURCE_CACHE_FILES", 0)

    with pytest.raises(RuntimeError, match="hexadecimal directories"):
        launcher._validate_client_resource_cache_contents(resfiles)


def test_resource_cache_rejects_too_few_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resfiles = tmp_path / "ResFiles"
    cache_bucket = resfiles / "00"
    cache_bucket.mkdir(parents=True)
    (cache_bucket / "one.cache").write_bytes(b"")
    monkeypatch.setattr(launcher, "_MIN_RESOURCE_CACHE_HEX_DIRECTORIES", 1)
    monkeypatch.setattr(launcher, "_MIN_RESOURCE_CACHE_FILES", 2)

    with pytest.raises(RuntimeError, match="1 files found"):
        launcher._validate_client_resource_cache_contents(resfiles)


@pytest.mark.parametrize(
    "proxy_url",
    [
        "",
        "127.0.0.1:26002",
        "ftp://127.0.0.1:26002",
        "https://127.0.0.1:26002",
        "http://127.0.0.1",
        "http://127.0.0.1:0",
    ],
)
def test_network_policy_rejects_invalid_proxy_origins(proxy_url: str) -> None:
    with pytest.raises(ValueError, match="proxy URL"):
        launcher.build_env("C:/Fixture/EveJS", proxy_url)


def test_native_context_rejects_invalid_proxy_before_launch() -> None:
    with pytest.raises(ValueError, match="proxy URL"):
        ClientLaunchContext.native(proxy_url="not-a-proxy")


@pytest.mark.parametrize("game_port", [True, 0, 65536, 26000.5])
def test_native_context_rejects_invalid_game_ports(game_port: object) -> None:
    with pytest.raises(ValueError, match="game port"):
        ClientLaunchContext.native(game_port=game_port)  # type: ignore[arg-type]


def test_native_context_retains_existing_defaults() -> None:
    context = ClientLaunchContext.native()

    assert context.game_host == "127.0.0.1"
    assert context.game_port == 26000
    assert context.proxy_url == "http://127.0.0.1:26002"
    assert context.image_url is None
    assert context.target_identity is None
    assert context.settings_identity is None
    assert context.monitor_generation is None


def test_client_endpoint_gate_waits_for_exact_game_and_proxy_targets() -> None:
    context = ClientLaunchContext.native(
        game_port=27555,
        proxy_url="http://127.0.0.1:27557",
    )
    now = [0.0]
    game_calls: list[tuple[str, int]] = []
    proxy_calls: list[str] = []
    proxy_results = iter((False, True))

    launcher.wait_for_client_endpoints(
        context,
        timeout_sec=2.0,
        poll_interval_sec=0.25,
        game_probe=lambda host, port: game_calls.append((host, port)) or True,
        proxy_probe=lambda url: proxy_calls.append(url) or next(proxy_results),
        sleep_fn=lambda seconds: now.__setitem__(0, now[0] + seconds),
        clock_fn=lambda: now[0],
    )

    assert game_calls == [("127.0.0.1", 27555), ("127.0.0.1", 27555)]
    assert proxy_calls == [
        "http://127.0.0.1:27557",
        "http://127.0.0.1:27557",
    ]
    assert now[0] == pytest.approx(0.25)


def test_client_endpoint_gate_fails_closed_when_proxy_never_becomes_ready() -> None:
    context = ClientLaunchContext.native(proxy_url="http://127.0.0.1:27557")
    now = [0.0]

    with pytest.raises(RuntimeError, match=r"proxy .*27557/health is not ready"):
        launcher.wait_for_client_endpoints(
            context,
            timeout_sec=1.0,
            poll_interval_sec=0.5,
            game_probe=lambda _host, _port: True,
            proxy_probe=lambda _url: False,
            sleep_fn=lambda seconds: now.__setitem__(0, now[0] + seconds),
            clock_fn=lambda: now[0],
        )


@pytest.mark.parametrize("delay,ready", [(6.9, True), (11.0, False)])
def test_final_health_check_allows_a_busy_proxy_before_fresh_tcp_probe(monkeypatch, delay, ready):
    events = []
    def health(url, *, timeout):
        events.append(("proxy", timeout))
        return delay < timeout
    def tcp(host, port):
        events.append(("game", port))
        return True
    monkeypatch.setattr(launcher, "_probe_proxy_health", health)
    if ready:
        launcher.require_client_endpoints_ready(ClientLaunchContext.native(), game_probe=tcp)
    else:
        with pytest.raises(launcher.ClientEndpointsUnavailable):
            launcher.require_client_endpoints_ready(ClientLaunchContext.native(), game_probe=tcp)
    assert events == [("proxy", 10.0), ("game", 26000)]


def test_final_client_endpoint_check_is_fail_closed_without_retry() -> None:
    context = ClientLaunchContext.native()
    game_calls: list[tuple[str, int]] = []
    proxy_calls: list[str] = []

    with pytest.raises(RuntimeError, match="stopped being ready"):
        launcher.require_client_endpoints_ready(
            context,
            game_probe=lambda host, port: game_calls.append((host, port)) or True,
            proxy_probe=lambda url: proxy_calls.append(url) or False,
        )

    assert game_calls == [("127.0.0.1", 26000)]
    assert proxy_calls == ["http://127.0.0.1:26002"]


@pytest.mark.parametrize("status,expected", [(204, True), (404, False), (503, False)])
def test_proxy_health_probe_requires_successful_health_route(
    status: int,
    expected: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[tuple[object, ...]] = []

    class Response:
        def __init__(self) -> None:
            self.status = status

        @staticmethod
        def read(_size: int) -> bytes:
            return b""

    class Connection:
        def __init__(self, host: str, port: int, *, timeout: float) -> None:
            events.append(("connect", host, port, timeout))

        def request(self, method: str, path: str) -> None:
            events.append(("request", method, path))

        @staticmethod
        def getresponse() -> Response:
            return Response()

        def close(self) -> None:
            events.append(("close",))

    monkeypatch.setattr(launcher, "HTTPConnection", Connection)

    assert launcher._probe_proxy_health("http://127.0.0.1:27557") is expected
    assert events == [
        ("connect", "127.0.0.1", 27557, 2.0),
        ("request", "GET", "/health"),
        ("close",),
    ]


def test_proxy_health_probe_closes_connection_after_request_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class Connection:
        def __init__(self, host: str, port: int, *, timeout: float) -> None:
            assert (host, port, timeout) == ("localhost", 27557, 2.0)

        @staticmethod
        def request(method: str, path: str) -> None:
            assert (method, path) == ("GET", "/health")
            raise OSError("fixture connection dropped")

        @staticmethod
        def getresponse() -> object:
            return pytest.fail("response must not be read after request failure")

        def close(self) -> None:
            events.append("close")

    monkeypatch.setattr(launcher, "HTTPConnection", Connection)

    assert launcher._probe_proxy_health("http://localhost:27557/") is False
    assert events == ["close"]


@pytest.mark.parametrize(
    "timeout_sec,poll_interval_sec",
    [(0, 0.5), (1, 0), (1, -0.1)],
)
def test_client_endpoint_gate_rejects_unbounded_timing_values(
    timeout_sec: float,
    poll_interval_sec: float,
) -> None:
    with pytest.raises(ValueError, match="timeout|interval"):
        launcher.wait_for_client_endpoints(
            ClientLaunchContext.native(),
            timeout_sec=timeout_sec,
            poll_interval_sec=poll_interval_sec,
        )


def test_launch_client_rejects_invalid_proxy_before_cache_or_trust(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile_tq = tmp_path / "profiles" / "account" / "tq"
    exe = profile_tq / "bin64" / "exefile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")

    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher,
        "prepare_evejs_client_certificate_trust",
        lambda *_args: pytest.fail("trust must not be mutated"),
    )

    with pytest.raises(ValueError, match="proxy URL"):
        launcher.launch_client(
            evejs_root=str(tmp_path / "evejs"),
            profile_tq_path=profile_tq,
            proxy_url="invalid-proxy",
            client_path=str(tmp_path / "missing-client" / "tq"),
        )


def test_docker_context_uses_one_complete_authoritative_endpoint_set() -> None:
    endpoints = _docker_endpoints()
    context = _docker_context(endpoints)

    assert context.game_host == "127.0.0.1"
    assert context.game_port == 32600
    assert context.proxy_url == "http://127.0.0.1:32602"
    assert context.image_url == "http://127.0.0.1:32601"
    assert context.target_identity == "docker:fixture-target"
    assert context.settings_identity == "docker-settings:fixture-settings"
    assert context.monitor_generation == 7


def test_docker_context_fails_closed_without_observed_endpoints() -> None:
    with pytest.raises(ValueError, match="endpoints"):
        _docker_context(None)


@pytest.mark.parametrize("missing", ["game", "image", "proxy"])
def test_docker_context_fails_closed_when_required_endpoint_is_incomplete(
    missing: str,
) -> None:
    endpoints = replace(_docker_endpoints(), **{missing: None})

    with pytest.raises(ValueError, match="incomplete"):
        _docker_context(endpoints)


@pytest.mark.parametrize(
    "identity_args",
    [
        {"target_identity": "", "settings_identity": "settings", "monitor_generation": 7},
        {"target_identity": "target", "settings_identity": "", "monitor_generation": 7},
        {"target_identity": "target", "settings_identity": "settings", "monitor_generation": -1},
    ],
)
def test_docker_context_fails_closed_without_complete_identity(
    identity_args: dict[str, object],
) -> None:
    with pytest.raises(ValueError, match="identity"):
        ClientLaunchContext.from_docker(_docker_endpoints(), **identity_args)


def _prepared_copy(root: Path, client: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root.mkdir()
    (root / "package.json").write_text('{"version":"261125.3"}', encoding="utf-8")
    _create_client_cache(client)
    (client / "bin64").mkdir(parents=True)
    (client / "start.ini").write_text(
        "[main]\nbuild=3724492\nserver=127.0.0.1\ncryptoPack=Placebo\n", encoding="utf-8",
    )
    binary = client / "bin64/exefile.exe"
    original = b"fixture-patched-binary"
    binary.write_bytes(original)
    monkeypatch.setattr(stock_client_3724492, "_PREPARED_FILES", {
        binary.name: (len(original), hashlib.sha256(original).hexdigest()),
    })
    return binary


@pytest.mark.parametrize("docker", [False, True])
@pytest.mark.parametrize("wrong_target", [False, True])
def test_prepared_profile_verifies_actual_target_even_with_partial_path_ids(
    tmp_path, monkeypatch, docker, wrong_target,
):
    import os
    from types import SimpleNamespace
    from src.core import profiles
    from src.core.platform import create_directory_link, remove_directory_link

    _accept_fixture_cache(monkeypatch)
    root = tmp_path / "EveJS-261223.2"
    client = tmp_path / "Games" / "Living Universe" / "Lu-Client" / "tq"
    _prepared_copy(root, client, monkeypatch)
    other = tmp_path / "other" / "tq"
    (other / "bin64").mkdir(parents=True)
    (other / "bin64" / "exefile.exe").touch()
    link = tmp_path / "profile" / "tq"
    link.parent.mkdir()
    create_directory_link(other if wrong_target else client, link)
    try:
        if os.name == "nt":
            real = Path.stat

            def partial(path, **kw):
                result = real(path, **kw)
                if path == client or (wrong_target and path == link):
                    return SimpleNamespace(st_mode=result.st_mode, st_dev=result.st_dev, st_ino=0)
                return result

            monkeypatch.setattr(Path, "stat", partial)
            assert client.samefile(link) == wrong_target  # Reproduce both old misclassifications.
        assert profiles._same_directory_target(link, client) == (not wrong_target)

        def reached_firewall(*a, **k):
            raise RuntimeError("reached the next check")

        monkeypatch.setattr(launcher, "check_stock_firewall", reached_firewall)
        expected = "different EVE client" if wrong_target else "reached the next check"
        with pytest.raises(RuntimeError, match=expected):
            launcher.launch_client(str(root), link, client_path=str(client),
                launch_context=_docker_context(_docker_endpoints()) if docker else None)
    finally:
        remove_directory_link(link)


def test_2611253_accepts_only_a_prepared_copy_before_profile_work(tmp_path, monkeypatch):
    _accept_fixture_cache(monkeypatch)
    root = tmp_path / "evejs"
    client = tmp_path / "tq"
    binary = _prepared_copy(root, client, monkeypatch)
    assert launcher.verify_stock_client_pair(root, client)
    launcher.validate_stock_client_files(client)
    changed = b"x" * binary.stat().st_size
    binary.write_bytes(changed)

    def forbidden(*args, **kwargs):
        pytest.fail("A changed binary reached host checks, profile writes or spawn")

    for name in ("check_stock_firewall", "check_stock_certificate", "check_stock_offline_backend",
                 "prepare_stock_profile_preferences", "launch_eve_client"):
        monkeypatch.setattr(launcher, name, forbidden)
    with pytest.raises(RuntimeError, match="differs from the prepared EveJS 3724492 client"):
        launcher.launch_client(str(root), client, client_path=str(client),
                               launch_context=_docker_context(_docker_endpoints()))
    assert binary.read_bytes() == changed


@pytest.mark.parametrize("offline", [False, True])
def test_launch_client_uses_context_proxy_without_native_default_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    offline: bool,
) -> None:
    _accept_fixture_cache(monkeypatch)
    captured: dict[str, object] = {}
    root = tmp_path / "evejs"
    configured_tq = tmp_path / "client" / "tq"
    settings = tmp_path / "settings"
    if offline:
        profile_tq = configured_tq
        exe = _prepared_copy(root, configured_tq, monkeypatch)
    else:
        profile_tq = tmp_path / "profile" / "tq"
        exe = profile_tq / "bin64" / "ExeFile.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        _create_client_cache(configured_tq)

    monkeypatch.setattr(launcher, "check_stock_firewall", lambda *_: None)
    monkeypatch.setattr(launcher, "check_stock_certificate", lambda *_: None)
    monkeypatch.setattr(launcher, "check_stock_offline_backend",
                        lambda folder, port: captured.update(backend=(folder, port)))
    monkeypatch.setattr(launcher, "get_eve_settings_path", lambda _: settings)
    monkeypatch.setattr(launcher, "prepare_evejs_client_certificate_trust", lambda *_: False)
    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher,
        "launch_eve_client",
        lambda executable, env, cwd, *, arguments: captured.update(
            executable=executable,
            env=env,
            cwd=cwd,
            arguments=arguments,
        )
        or object(),
    )

    result = launcher.launch_client(
        evejs_root=str(root),
        profile_tq_path=profile_tq,
        client_path=str(configured_tq),
        launch_context=_docker_context(_docker_endpoints()),
    )

    assert result is not None
    assert captured["env"]["HTTPS_PROXY"] == "http://127.0.0.1:32602"  # type: ignore[index]
    if offline:
        assert captured["backend"] == (root.resolve(), 32602)
        assert captured["env"]["EVE_CLIENT_SENTRY_DSN"] == "http://evejs@127.0.0.1:32602/1"
        assert captured["env"]["EVEJS_RESOURCE_SERVER"] == "http://127.0.0.1:32602/resfiles/"
        assert (settings / "prefs.ini").read_text().splitlines() == [
            "sentry_io_dsn=http://evejs@127.0.0.1:32602/1", "breakpadUpload=0",
        ]
        assert captured["arguments"] == (
            "/port:32600", "/noCrashReportUpload", "/resfileserver=http://127.0.0.1:32602/resfiles/",
        )
    else:
        assert "backend" not in captured and not settings.exists()
        assert captured["arguments"] == ("/port:32600",)


def test_launch_client_resfiles_come_from_configured_client_not_profile_junction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _accept_fixture_cache(monkeypatch)
    profile_tq = tmp_path / "profiles" / "account" / "tq"
    profile_resfiles = profile_tq.parent / "ResFiles"
    profile_resfiles.mkdir(parents=True)
    exe = profile_tq / "bin64" / "ExeFile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")

    configured_tq = tmp_path / "configured-client" / "tq"
    configured_resfiles = _create_client_cache(configured_tq)
    captured: dict[str, object] = {}

    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher,
        "launch_eve_client",
        lambda executable, env, cwd, *, arguments: captured.update(
            executable=executable,
            env=env,
            cwd=cwd,
            arguments=arguments,
        )
        or object(),
    )

    result = launcher.launch_client(
        evejs_root=str(tmp_path / "evejs"),
        profile_tq_path=profile_tq,
        client_path=str(configured_tq),
    )

    assert result is not None
    env = captured["env"]
    assert isinstance(env, dict)
    assert env["EO_REMOTEFILECACHEFOLDER"] == str(configured_resfiles)
    assert env["EO_REMOTEFILECACHEFOLDER"] != str(profile_resfiles)
    assert captured["arguments"] == ("/port:26000",)


def test_launch_client_does_not_inject_dlss5_or_change_inherited_reshade_without_package(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _accept_fixture_cache(monkeypatch)
    monkeypatch.delenv("TRINITYPLATFORM", raising=False)
    monkeypatch.delenv("EVEJS_DLSS5", raising=False)
    monkeypatch.setenv("RESHADE_BASE_PATH_OVERRIDE", str(tmp_path / "stale"))
    profile_tq = tmp_path / "profiles" / "account" / "tq"
    exe = profile_tq / "bin64" / "exefile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    configured_tq = tmp_path / "client" / "tq"
    _create_client_cache(configured_tq)
    captured: dict[str, object] = {}

    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher,
        "launch_eve_client",
        lambda executable, env, cwd, *, arguments: captured.update(env=env) or object(),
    )

    launcher.launch_client(
        evejs_root=str(tmp_path / "evejs"),
        profile_tq_path=profile_tq,
        client_path=str(configured_tq),
    )

    env = captured["env"]
    assert isinstance(env, dict)
    assert env["TRINITYPLATFORM"] == "dx11"
    assert "EVEJS_DLSS5" not in env
    # No-package launches retain their historical inherited environment. A
    # verified DLSS5 launch replaces this value with its profile-owned path.
    assert env["RESHADE_BASE_PATH_OVERRIDE"] == str(tmp_path / "stale")


def test_launch_client_honors_saved_dx12_without_dlss5(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import nullcontext
    from src.core.mod_api_runtime import PreparedClientMods

    _accept_fixture_cache(monkeypatch)
    monkeypatch.delenv("TRINITYPLATFORM", raising=False)
    monkeypatch.delenv("EVEJS_CLIENT_RENDERER", raising=False)
    tq = tmp_path / "Shared Client" / "tq"
    _create_client_cache(tq)
    exe = tq / "bin64" / "exefile.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"fixture")
    (exe.parent / "_trinity_dx12.dll").write_bytes(b"fixture")
    root = tmp_path / "EveJS"
    config = root / "tools" / "ClientSETUP" / "scripts" / "EvEJSConfig.bat"
    config.parent.mkdir(parents=True)
    config.write_text('set "EVEJS_CLIENT_RENDERER=dx12"\n', encoding="utf-8")
    captured = {}
    monkeypatch.setattr(launcher, "scan_mods", lambda _root: [])
    monkeypatch.setattr(launcher, "serialize_evejs_client_trust_and_spawn", nullcontext)
    monkeypatch.setattr(launcher, "acquire_mod_lifecycle_lock", lambda _path: nullcontext())
    monkeypatch.setattr(launcher, "prepare_evejs_client_certificate_trust", lambda *_args: False)
    monkeypatch.setattr(launcher, "prepare_public_client_mods", lambda *_args, **_kwargs: PreparedClientMods({}, (), ()))
    monkeypatch.setattr(launcher, "launch_eve_client", lambda _exe, env, _cwd, *, arguments: captured.update(env=env) or object())

    launcher.launch_client(str(root), tq, client_path=str(tq))

    assert captured["env"]["TRINITYPLATFORM"] == "dx12"
    assert "EVEJS_DLSS5" not in captured["env"]


def test_launch_client_injects_dx12_for_installed_dlss5_without_manager(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _accept_fixture_cache(monkeypatch)
    profile_tq = tmp_path / "profiles" / "account" / "tq"
    exe = profile_tq / "bin64" / "exefile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    configured_tq = tmp_path / "client" / "tq"
    _create_client_cache(configured_tq)
    configured_exe = configured_tq / "bin64" / "exefile.exe"
    configured_exe.parent.mkdir(parents=True, exist_ok=True)
    configured_exe.write_bytes(b"")
    (exe.parent / "_trinity_dx12.dll").write_bytes(b"renderer")
    (configured_exe.parent / "dxgi.dll").write_bytes(b"reshade")
    (configured_exe.parent / "renodx-dlss5.addon64").write_bytes(b"renodx")
    (configured_exe.parent / "nvngx_dlssnr.dll").write_bytes(b"neural runtime")
    (configured_exe.parent / "sl.dlss_nr.dll").write_bytes(b"neural interposer")
    (configured_exe.parent / "ReShade.ini").write_text(
        "[RenoDX.DLSS5]\nNeuralUplift=1\n",
        encoding="utf-8",
    )
    (configured_tq / "start.ini").write_text("build=fixture\n", encoding="utf-8")
    evejs_root = tmp_path / "evejs"
    client_config = (
        evejs_root / "tools" / "ClientSETUP" / "scripts" / "EvEJSConfig.bat"
    )
    client_config.parent.mkdir(parents=True)
    client_config.write_text(
        f'set "EVEJS_CLIENT_PATH={configured_tq}"\n'
        'set "TRINITYPLATFORM=dx12"\n'
        'set "EVEJS_DLSS5=on"\n',
        encoding="utf-8",
    )
    captured: dict[str, object] = {}

    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher,
        "launch_eve_client",
        lambda executable, env, cwd, *, arguments: captured.update(env=env) or object(),
    )

    launcher.launch_client(
        evejs_root=str(evejs_root),
        profile_tq_path=profile_tq,
        client_path=str(configured_tq),
    )

    env = captured["env"]
    assert isinstance(env, dict)
    assert env["TRINITYPLATFORM"] == "dx12"
    assert env["EVEJS_DLSS5"] == "on"
    assert env["RESHADE_BASE_PATH_OVERRIDE"] == str(profile_tq.parent / "DLSS5")
    profile_config = profile_tq.parent / "DLSS5" / "ReShade.ini"
    assert profile_config.is_file()
    assert f"AddonPath={configured_tq / 'bin64'}" in profile_config.read_text(encoding="utf-8")


def test_launch_client_preserves_unicode_paths_through_the_spawn_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Wide Windows paths survive while legacy identity labels become ASCII."""
    _accept_fixture_cache(monkeypatch)
    evejs_root = tmp_path / "游戏服务器" / "EveJS"
    profile_tq = tmp_path / "测试用户" / "配置文件" / "账户" / "tq"
    exe = profile_tq / "bin64" / "ExeFile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    configured_tq = tmp_path / "客户端副本" / "tq"
    configured_resfiles = _create_client_cache(configured_tq)
    captured: dict[str, object] = {}

    monkeypatch.setenv("COMPUTERNAME", "测试电脑")
    monkeypatch.setenv("USERNAME", "测试用户")
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "测试用户"))
    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher,
        "launch_eve_client",
        lambda executable, env, cwd, *, arguments: captured.update(
            executable=executable,
            env=env,
            cwd=cwd,
            arguments=arguments,
        )
        or object(),
    )

    launcher.launch_client(
        evejs_root=str(evejs_root),
        profile_tq_path=profile_tq,
        client_path=str(configured_tq),
    )

    assert captured["executable"] == exe
    assert captured["cwd"] == exe.parent
    env = captured["env"]
    assert isinstance(env, dict)
    assert env["EO_REMOTEFILECACHEFOLDER"] == str(configured_resfiles)
    assert env["USERPROFILE"] == str(tmp_path / "测试用户")
    assert env["COMPUTERNAME"] == "EVEJS-PC"
    assert env["USERNAME"] == "EVEJS-USER"


@pytest.mark.parametrize("hide_console", [False, True])
@pytest.mark.parametrize("character_id", [None, 90000001])
def test_launch_client_passes_only_verified_typed_auto_login_arguments(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    hide_console: bool,
    character_id: int | None,
) -> None:
    _accept_fixture_cache(monkeypatch)
    profile_tq = tmp_path / "profiles" / "account" / "tq"
    exe = profile_tq / "bin64" / "ExeFile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    captured: dict[str, object] = {}
    configured_tq = tmp_path / "client" / "tq"
    _create_client_cache(configured_tq)

    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher,
        "require_auto_login_arguments",
        lambda intent, **kwargs: build_auto_login_arguments(intent),
    )
    monkeypatch.setattr(
        launcher,
        "launch_eve_client",
        lambda executable, env, cwd, *, arguments: captured.update(
            executable=executable,
            env=env,
            cwd=cwd,
            arguments=arguments,
        )
        or object(),
    )

    result = launcher.launch_client(
        evejs_root=str(tmp_path / "evejs"),
        profile_tq_path=profile_tq,
        client_path=str(configured_tq),
        launch_context=ClientLaunchContext.native(),
        auto_login=AutoLoginLaunch("fixture-account", character_id),
        hide_console=hide_console,
    )

    assert result is not None
    assert captured["arguments"] == (
        "/port:26000",
        "/noconsole",
        "/login:fixture-account:evejs-local",
    ) + (("/autoSelectCharacter:90000001",) if character_id is not None else ())


@pytest.mark.parametrize(
    ("hide_console", "supports_switch", "expected_arguments"),
    [
        (True, True, ("/port:26000", "/noconsole")),
        (False, True, ("/port:26000",)),
        (True, False, ("/port:26000",)),
    ],
)
def test_manual_login_hides_console_without_auto_login_arguments(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    hide_console: bool,
    supports_switch: bool,
    expected_arguments: tuple[str, ...],
) -> None:
    _accept_fixture_cache(monkeypatch)
    profile_tq = tmp_path / "profiles" / "fixture-account" / "tq"
    exe = profile_tq / "bin64" / "exefile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"fixture /noconsole" if supports_switch else b"fixture")
    configured_tq = tmp_path / "client" / "tq"
    _create_client_cache(configured_tq)
    captured: dict[str, object] = {}
    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher, "require_auto_login_arguments",
        lambda *_args, **_kwargs: pytest.fail("Manual login must stay manual"),
    )
    monkeypatch.setattr(
        launcher, "launch_eve_client",
        lambda executable, env, cwd, *, arguments: captured.update(arguments=arguments)
        or object(),
    )

    launcher.launch_client(
        evejs_root=str(tmp_path / "evejs"), profile_tq_path=profile_tq,
        client_path=str(configured_tq), hide_console=hide_console,
    )

    assert captured["arguments"] == expected_arguments


@pytest.mark.parametrize("missing", ["resfiles", "index"])
def test_launch_client_rejects_incomplete_selected_resource_cache_before_trust(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    missing: str,
) -> None:
    client = tmp_path / "client" / "tq"
    client.mkdir(parents=True)
    if missing == "resfiles":
        (client.parent / "index_tranquility.txt").write_text(
            "fixture",
            encoding="utf-8",
        )
    else:
        (client.parent / "ResFiles").mkdir()
    profile_tq = tmp_path / "profiles" / "account" / "tq"
    exe = profile_tq / "bin64" / "exefile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")

    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher,
        "prepare_evejs_client_certificate_trust",
        lambda *_args: pytest.fail("trust must not be mutated"),
    )
    monkeypatch.setattr(
        launcher,
        "launch_eve_client",
        lambda *_args, **_kwargs: pytest.fail("EVE must not spawn"),
    )

    with pytest.raises(FileNotFoundError, match="ResFiles|resource index"):
        launcher.launch_client(
            evejs_root=str(tmp_path / "evejs"),
            profile_tq_path=profile_tq,
            client_path=str(client),
        )


def test_launch_client_prepares_selected_root_trust_before_spawn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _accept_fixture_cache(monkeypatch)
    root = tmp_path / "evejs"
    client = tmp_path / "client" / "tq"
    profile_tq = tmp_path / "profiles" / "account" / "tq"
    exe = profile_tq / "bin64" / "exefile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    _create_client_cache(client)
    events: list[tuple[object, ...]] = []

    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher,
        "prepare_evejs_client_certificate_trust",
        lambda selected_root, selected_client: events.append(
            ("trust", selected_root, selected_client)
        )
        or True,
    )
    monkeypatch.setattr(
        launcher,
        "launch_eve_client",
        lambda executable, env, cwd, *, arguments: events.append(
            ("spawn", executable, arguments)
        )
        or object(),
    )

    launcher.launch_client(
        evejs_root=str(root),
        profile_tq_path=profile_tq,
        client_path=str(client),
        pre_spawn_check=lambda: events.append(("endpoint-check",)),
    )

    assert events[0] == ("trust", str(root), client)
    assert events[1] == ("endpoint-check",)
    assert events[2] == ("spawn", exe, ("/port:26000",))


def test_launch_client_does_not_spawn_when_certificate_preparation_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _accept_fixture_cache(monkeypatch)
    root = tmp_path / "evejs"
    client = tmp_path / "client" / "tq"
    profile_tq = tmp_path / "profiles" / "account" / "tq"
    exe = profile_tq / "bin64" / "exefile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    _create_client_cache(client)

    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)

    def fail_trust(_root, _client):  # type: ignore[no-untyped-def]
        raise RuntimeError("trust preparation failed")

    monkeypatch.setattr(
        launcher,
        "prepare_evejs_client_certificate_trust",
        fail_trust,
    )
    monkeypatch.setattr(
        launcher,
        "launch_eve_client",
        lambda *_args, **_kwargs: pytest.fail("EVE must not spawn"),
    )

    with pytest.raises(RuntimeError, match="trust preparation failed"):
        launcher.launch_client(
            evejs_root=str(root),
            profile_tq_path=profile_tq,
            client_path=str(client),
        )


def test_launch_client_does_not_spawn_when_final_endpoint_check_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _accept_fixture_cache(monkeypatch)
    root = tmp_path / "evejs"
    client = tmp_path / "client" / "tq"
    profile_tq = tmp_path / "profiles" / "account" / "tq"
    exe = profile_tq / "bin64" / "exefile.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    _create_client_cache(client)

    monkeypatch.setattr(launcher, "get_client_exe_path", lambda _path: exe)
    monkeypatch.setattr(
        launcher,
        "prepare_evejs_client_certificate_trust",
        lambda *_args: False,
    )
    monkeypatch.setattr(
        launcher,
        "launch_eve_client",
        lambda *_args, **_kwargs: pytest.fail("EVE must not spawn"),
    )

    with pytest.raises(RuntimeError, match="final endpoint check failed"):
        launcher.launch_client(
            evejs_root=str(root),
            profile_tq_path=profile_tq,
            client_path=str(client),
            pre_spawn_check=lambda: (_ for _ in ()).throw(
                RuntimeError("final endpoint check failed")
            ),
        )
