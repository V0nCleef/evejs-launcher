import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.core.docker_mod_contract import parse_docker_mod_spec
from src.core.runtime.docker_compose import ComposeTarget, ContainerRecord, ComposeService, Mount
from src.core.runtime.docker_cli import DockerCommandResult, DockerCommandRunner
from src.core.runtime.docker_mod_helpers import DockerModHelperController, DockerModHelperError, RESULT_PREFIX
from src.core.runtime.docker_mod_images import attach_image_override, prepare_image_override
from src.core.runtime.docker_mods import (
    DockerModBridgeError,
    apply_docker_mod_override,
    attach_docker_mod_override,
    docker_mod_transaction_path,
    finalize_docker_mod_override,
    rollback_docker_mod_override,
)
from src.core.service_status import DockerControlPolicy, ServiceState


def package(tmp_path):
    folder = tmp_path / "mods" / "portable"
    folder.mkdir(parents=True)
    (folder / "helper.cjs").write_text("// stdin helper")
    (folder / "evejs-launcher.mod.json").write_text("{}")
    payload = {"schemaVersion": 1, "dataDirectory": "portable", "serverHelper": {
        "runtime": "node", "path": "helper.cjs", "actions": ["install", "verify"]},
        "hostActions": ["prepare_profile"]}
    return folder, payload


def test_container_contract_rejects_escapes_unknown_actions_and_ambiguous_location(tmp_path):
    folder, payload = package(tmp_path)
    assert parse_docker_mod_spec(payload, folder).data_directory == "portable"
    for invalid in ("../outside", "/absolute", "C:/Windows", "nested/../outside"):
        with pytest.raises(ValueError):
            parse_docker_mod_spec(dict(payload, dataDirectory=invalid), folder)
    with pytest.raises(ValueError):
        parse_docker_mod_spec(dict(payload, hostActions=["install"]), folder)
    with pytest.raises(ValueError):
        parse_docker_mod_spec(dict(payload, hostActions=["arbitrary-command"]), folder)


def test_observer_and_connect_only_do_not_create_image_override(tmp_path):
    target = ComposeTarget(tmp_path / "compose.yaml", tmp_path)
    assert attach_image_override(target) == target
    assert not (tmp_path / ".evejs-launcher").exists()
    with pytest.raises(PermissionError):
        prepare_image_override(tmp_path, policy=DockerControlPolicy.CONNECT_ONLY)
    assert not (tmp_path / ".evejs-launcher").exists()


@pytest.mark.parametrize("running", [False, True])
def test_server_helper_uses_correlated_stdin_and_container_paths(tmp_path, running):
    folder, payload = package(tmp_path)
    descriptor = SimpleNamespace(root=tmp_path, folder=folder, id="portable", version="1.0.0",
        manifest_path=folder / "evejs-launcher.mod.json", docker=parse_docker_mod_spec(payload, folder))
    target = ComposeTarget(tmp_path / "compose.yaml", tmp_path)
    record = ContainerRecord("server", None, "a" * 12, ServiceState.ONLINE if running else ServiceState.OFFLINE,
        "healthy" if running else None, 0, (), True, "running" if running else "exited")
    config = SimpleNamespace(project_name="fixture", services={"server": ComposeService("server", True, (), None,
        (Mount("volume", "fixture-data", "/var/lib/evejs"),))}, effective_config_digest="a" * 64)
    report = SimpleNamespace(ok=True, config=config, records={"server": record})
    inspector = SimpleNamespace(preflight=lambda _target: report)
    class Runner:
        executable = "docker.exe"
        calls = []
        _bound_without_input = DockerCommandRunner._bound_without_input
        _bound = DockerCommandRunner._bound
        _redact = staticmethod(DockerCommandRunner._redact)
        _output_limit = 65536
        def run_with_input_parsed(self, args, *, cwd, input_bytes, timeout, parser):
            request = json.loads(input_bytes)
            self.calls.append((args, request))
            assert request["runtime"]["evejsRoot"] == "/app"
            assert request["runtime"]["modRoot"] == "/app/mods/portable"
            assert "clientRoot" not in request["runtime"]
            reply = {"protocol": request["protocol"], "requestId": request["requestId"],
                "success": True, "state": "ready", "message": "verified", "restartRequired": [],
                "contributions": [], "environment": {}, "arguments": []}
            return parser(RESULT_PREFIX + json.dumps(reply), 0)
    runner = Runner()
    controller = DockerModHelperController(target, inspector, runner, policy=DockerControlPolicy.MANAGED)
    _, reply = controller.execute(descriptor, "verify")
    assert reply["success"]
    assert ("exec" if running else "run") in runner.calls[0][0]
    assert "NODE_OPTIONS=" in runner.calls[0][0]
    if running:
        with pytest.raises(DockerModHelperError, match="Stop"):
            controller.execute(descriptor, "install")
        assert len(runner.calls) == 1


def test_connect_only_helper_refuses_before_any_target_probe():
    with pytest.raises(PermissionError):
        DockerModHelperController(None, None, None, policy=DockerControlPolicy.CONNECT_ONLY)


def portable_declaration(folder):
    from src.core.mod_api_manifest import ENABLED_UPDATE_ACTIONS
    actions = ["install", "verify", "prepare_disable", "prepare_remove", "prepare_server_start", *sorted(ENABLED_UPDATE_ACTIONS)]
    (folder / "loader.js").write_text("// portable loader")
    return dict(schemaVersion=3, id="portable", displayName="Portable", version="1.1.0", kind="loader",
        supportedBackends=["docker"], activation={"strategy": "loader_rename"}, restart="game_server",
        launcherApi=dict(version=1, minLauncherVersion="1.0.80", helper=dict(runtime="node", path="helper.cjs"),
            capabilities=actions, enabledUpdate=dict(protocol="evejs-mod-enabled-update-v1", compatibility="portable.v1", fromVersions=["1.0.0"])),
        docker=dict(schemaVersion=1, dataDirectory="portable", serverHelper=dict(runtime="node", path="helper.cjs", actions=actions), hostActions=[]))


@pytest.mark.parametrize("portable_before", [False, True], ids=["added", "removed"])
def test_apply_after_docker_storage_declaration_changes(tmp_path, portable_before):
    folder, _ = package(tmp_path)
    manifest = folder / "evejs-launcher.mod.json"
    portable = portable_declaration(folder)
    if portable_before:
        manifest.write_text(json.dumps(portable), encoding="utf-8")
    else:
        manifest.unlink()
    target = ComposeTarget(tmp_path / "compose.yaml", tmp_path, "fixture")
    managed = DockerControlPolicy.MANAGED
    first = apply_docker_mod_override(tmp_path, ("portable",), policy=managed)
    finalize_docker_mod_override(first, policy=managed)
    assert (b"EVEJS_MOD_DATA_ROOT" in first.committed_content) is portable_before

    if portable_before:
        manifest.unlink()
    else:
        manifest.write_text(json.dumps(portable), encoding="utf-8")
    with pytest.raises(DockerModBridgeError, match="exact launcher renderer"):
        attach_docker_mod_override(target)

    # The prior storage setting may differ, but no unrelated Compose edit is
    # safe to replace, even during explicit Apply.
    modified = first.committed_content + b"    restart: always\n"
    first.override_path.write_bytes(modified)
    with pytest.raises(DockerModBridgeError, match="exact launcher renderer"):
        apply_docker_mod_override(tmp_path, ("portable",), policy=managed)
    assert first.override_path.read_bytes() == modified
    assert not docker_mod_transaction_path(tmp_path).exists()
    first.override_path.write_bytes(first.committed_content)

    second = apply_docker_mod_override(tmp_path, ("portable",), policy=managed)
    assert second.previous_content == first.committed_content
    assert second.requires_recreation
    assert (b"EVEJS_MOD_DATA_ROOT" in second.committed_content) is not portable_before
    rollback_docker_mod_override(second, policy=managed)
    assert first.override_path.read_bytes() == first.committed_content
    assert not docker_mod_transaction_path(tmp_path).exists()

    retry = apply_docker_mod_override(tmp_path, ("portable",), policy=managed)
    attached = attach_docker_mod_override(target, transaction_token=retry.transaction_token)
    assert attached.override_files == (retry.override_path,)
    finalize_docker_mod_override(retry, policy=managed)
    assert attach_docker_mod_override(target) == attached
    assert not docker_mod_transaction_path(tmp_path).exists()


def test_docker_only_package_admits_declared_start_and_enabled_update(tmp_path):
    from src.core.mod_api_manifest import read_api_manifest
    folder, _ = package(tmp_path)
    declaration = portable_declaration(folder)
    path = folder / "evejs-launcher.mod.json"
    path.write_text(json.dumps(declaration))
    descriptor = read_api_manifest(tmp_path, folder)
    assert descriptor.supported_backends == ("docker",)
    assert descriptor.launcher_api.enabled_update.from_versions == ("1.0.0",)
    assert "prepare_server_start" in descriptor.docker.server_actions


@pytest.mark.parametrize("missing", ["docker", "prepare_server_start", "apply_update", "minimum"])
def test_docker_only_lifecycle_requires_explicit_portable_contract(tmp_path, missing):
    from src.core.mod_api_manifest import read_api_manifest, ModApiManifestError
    folder, _ = package(tmp_path)
    declaration = portable_declaration(folder)
    if missing == "docker":
        del declaration["docker"]
    elif missing == "minimum":
        declaration["launcherApi"]["minLauncherVersion"] = "1.0.79"
    else:
        declaration["docker"]["serverHelper"]["actions"] = [action for action in declaration["launcherApi"]["capabilities"] if action != missing]
    (folder / "evejs-launcher.mod.json").write_text(json.dumps(declaration))
    with pytest.raises(ModApiManifestError):
        read_api_manifest(tmp_path, folder)

def container(service, short_id, running):
    return ContainerRecord(service, None, short_id, ServiceState.ONLINE if running else ServiceState.OFFLINE,
        None, 0, (), True, "running" if running else "exited")


MARKET = {"market": container("market", "c" * 12, True)}


def start_helper(tmp_path, busy_reports, settled_records):
    """Controller whose preflight returns each busy report once, then settled_records forever."""
    folder, payload = package(tmp_path)
    payload["serverHelper"]["actions"] = ["install", "verify", "prepare_server_start"]
    descriptor = SimpleNamespace(root=tmp_path, folder=folder, id="portable", version="1.0.0",
        manifest_path=folder / "evejs-launcher.mod.json", docker=parse_docker_mod_spec(payload, folder))
    target = ComposeTarget(tmp_path / "compose.yaml", tmp_path)
    config = SimpleNamespace(project_name="fixture", services={
        "server": ComposeService("server", True, (), None, (Mount("volume", "fixture-data", "/var/lib/evejs"),)),
        "market": ComposeService("market", True, (), None, (), image="sha256:" + "d" * 64),
    }, effective_config_digest="a" * 64)
    pending = iter(busy_reports)
    probes = []
    def preflight(_target):
        probes.append(_target)
        return SimpleNamespace(ok=True, config=config, records=next(pending, settled_records))
    class Runner:
        executable = "docker.exe"
        _bound_without_input = DockerCommandRunner._bound_without_input
        _bound = DockerCommandRunner._bound
        _redact = staticmethod(DockerCommandRunner._redact)
        _output_limit = 65536
        def __init__(self):
            self.calls = []
            self.inspects = []
        def run_parsed(self, args, *, cwd, parser, timeout):
            self.inspects.append(args)
            return parser("sha256:" + "d" * 64)
        def run_with_input_parsed(self, args, *, cwd, input_bytes, timeout, parser):
            request = json.loads(input_bytes)
            self.calls.append((args, request))
            reply = {"protocol": request["protocol"], "requestId": request["requestId"],
                "success": True, "state": "ready", "message": "prepared", "restartRequired": [],
                "contributions": [], "environment": {}, "arguments": []}
            return parser(RESULT_PREFIX + json.dumps(reply), 0)
    runner = Runner()
    controller = DockerModHelperController(target, SimpleNamespace(preflight=preflight), runner,
        policy=DockerControlPolicy.MANAGED)
    controller.one_off_settle_interval = 0
    return controller, descriptor, runner, probes


def test_prepare_server_start_waits_for_launcher_one_off_to_exit(tmp_path):
    # The launcher's own roster export (a `compose run` one-off) is still running
    # on the first probe and gone on the next; the helper must wait, not refuse.
    busy = {**MARKET, "server": container("server", "a" * 12, False),
            "one-off:bbbbbbbbbbbb": container("server", "b" * 12, True)}
    settled = {**MARKET, "server": container("server", "a" * 12, False)}
    controller, descriptor, runner, probes = start_helper(tmp_path, [busy], settled)
    _, reply = controller.execute(descriptor, "prepare_server_start")
    assert reply["success"]
    assert len(runner.calls) == 1
    assert len(probes) >= 3


def test_running_service_still_refuses_without_waiting(tmp_path):
    running = {**MARKET, "server": container("server", "a" * 12, True),
               "one-off:bbbbbbbbbbbb": container("server", "b" * 12, True)}
    controller, descriptor, runner, probes = start_helper(tmp_path, [], running)
    controller.one_off_settle_timeout = 30
    with pytest.raises(DockerModHelperError, match="Stop"):
        controller.execute(descriptor, "prepare_server_start")
    assert runner.calls == []
    assert len(probes) == 1


def test_one_off_that_never_exits_still_refuses(tmp_path):
    stuck = {**MARKET, "server": container("server", "a" * 12, False),
             "one-off:bbbbbbbbbbbb": container("server", "b" * 12, True)}
    controller, descriptor, runner, _ = start_helper(tmp_path, [], stuck)
    controller.one_off_settle_timeout = 0
    with pytest.raises(DockerModHelperError, match="Stop"):
        controller.execute(descriptor, "prepare_server_start")
    assert runner.calls == []