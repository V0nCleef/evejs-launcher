from types import SimpleNamespace

import pytest

from src.core.installation_profiles import ensure_profiles, add_profile
from src.core.runtime.docker_compose import ComposeTarget, ContainerRecord
from src.core.runtime.installation_collisions import require_distinct_installation_resources
from src.core.service_status import ServiceState


@pytest.mark.parametrize("kind,other_running,reject", [
    ("volume",False,True),("data bind",False,True),
    ("network",False,False),("network",True,True),
    ("port",False,False),("port",True,True),
])
def test_colliding_data_is_always_blocked_and_running_endpoints_are_blocked(tmp_path,kind,other_running,reject):
    for name in ("first","other"):
        (tmp_path/name).mkdir()
        (tmp_path/name/"compose.yaml").write_text("services: {}")
    cfg=add_profile(ensure_profiles({"evejs_root":str(tmp_path/"first"),"runtime_backend":"docker_compose"}),
        "Other",{"evejs_root":str(tmp_path/"other"),"runtime_backend":"docker_compose"})
    target=ComposeTarget(tmp_path/"first/compose.yaml",tmp_path/"first","first")
    stopped=ContainerRecord.absent("server")
    active=ContainerRecord("server","other-server","other-id",ServiceState.ONLINE,"healthy",None,(),raw_state="running")
    reports=[SimpleNamespace(ok=True,config=SimpleNamespace(project_name="first",resource_keys=((kind,"shared"),))),
        SimpleNamespace(ok=True,config=SimpleNamespace(project_name="other",resource_keys=((kind,"shared"),)),
            records={"server":active if other_running else stopped})]
    inspector=SimpleNamespace(preflight=lambda _: reports.pop(0))
    if reject:
        with pytest.raises(RuntimeError,match="Other.*shares Docker resources"):
            require_distinct_installation_resources(cfg,target,inspector)
    else:
        require_distinct_installation_resources(cfg,target,inspector)


def test_duplicate_compose_project_is_rejected_even_with_no_running_container(tmp_path):
    for name in ("first","other"):
        (tmp_path/name).mkdir()
        (tmp_path/name/"compose.yaml").write_text("services: {}")
    cfg=add_profile(ensure_profiles({"evejs_root":str(tmp_path/"first"),"runtime_backend":"docker_compose"}),
        "Other",{"evejs_root":str(tmp_path/"other"),"runtime_backend":"docker_compose"})
    target=ComposeTarget(tmp_path/"first/compose.yaml",tmp_path/"first","same")
    report=SimpleNamespace(ok=True,config=SimpleNamespace(project_name="same",resource_keys=()),
        records={"server":ContainerRecord.absent("server")})
    with pytest.raises(RuntimeError,match="same Compose project") as error:
        require_distinct_installation_resources(cfg,target,SimpleNamespace(preflight=lambda _:report))
    for hint in ("Default", "Other", "(same)", "Show advanced Docker options", "Compose Project Name"):
        assert hint in str(error.value)


def test_single_default_does_not_conflict_with_itself(tmp_path):
    root = tmp_path / "server"
    root.mkdir()
    cfg = ensure_profiles({"evejs_root": str(root), "runtime_backend": "docker_compose"})
    target = ComposeTarget(root / "compose.yaml", root, "default")
    require_distinct_installation_resources(cfg, target, SimpleNamespace())


@pytest.mark.parametrize("unavailable", ["path", "inspection"])
def test_uninspectable_registered_world_is_not_silently_assumed_safe(tmp_path, unavailable):
    for name in ("first", "other"):
        (tmp_path/name).mkdir()
        (tmp_path/name/"compose.yaml").write_text("services: {}")
    cfg = add_profile(ensure_profiles({"evejs_root": str(tmp_path/"first"), "runtime_backend": "docker_compose"}),
        "Other", {"evejs_root": str(tmp_path/"other"), "runtime_backend": "docker_compose"})
    if unavailable == "path":
        (tmp_path/"other/compose.yaml").unlink()
    selected = SimpleNamespace(ok=True, config=SimpleNamespace(project_name="first", resource_keys=()))
    calls = []
    def inspect(target):
        calls.append(target)
        return selected if len(calls) == 1 else SimpleNamespace(ok=False, config=None, records=None)
    with pytest.raises(RuntimeError, match="Other.*could not be checked"):
        require_distinct_installation_resources(cfg, ComposeTarget(tmp_path/"first/compose.yaml", tmp_path/"first"),
            SimpleNamespace(preflight=inspect))


@pytest.mark.parametrize("reverse", [False, True])
def test_parent_child_data_bind_collision_is_rejected(tmp_path, reverse):
    for name in ("first", "other"):
        (tmp_path/name).mkdir()
        (tmp_path/name/"compose.yaml").write_text("services: {}")
    cfg = add_profile(ensure_profiles({"evejs_root": str(tmp_path/"first"), "runtime_backend": "docker_compose"}),
        "Other", {"evejs_root": str(tmp_path/"other"), "runtime_backend": "docker_compose"})
    roots = [tmp_path/"shared-data", tmp_path/"shared-data/gameStore"]
    if reverse:
        roots.reverse()
    reports = [SimpleNamespace(ok=True, config=SimpleNamespace(project_name=name,
        resource_keys=(("data bind", str(root)),)), records={"server": ContainerRecord.absent("server")})
        for name, root in zip(("first", "other"), roots)]
    with pytest.raises(RuntimeError, match="shares Docker resources.*data bind"):
        require_distinct_installation_resources(cfg, ComposeTarget(tmp_path/"first/compose.yaml", tmp_path/"first"),
            SimpleNamespace(preflight=lambda _: reports.pop(0)))


def test_default_collision_restore_lu_project_then_recheck(tmp_path, qapp, monkeypatch):
    import json
    from src.core import lu_docker
    from src.core.installation_profiles import select_profile
    from src.core.runtime.installation_collisions import original_lu_target

    classic, lu = tmp_path / "Classic", tmp_path / "LU"
    classic.mkdir()
    (classic / "compose.yaml").write_text("services: {}")
    (lu / "config").mkdir(parents=True)
    (lu / "_local/certs").mkdir(parents=True)
    ports = dict(game=43101, image=43102, proxy=43103, market=43104, monitor=43105)
    doc = lu_docker.compose_document(lu, ports, cdn_port=8443, trading=True, client_records=False)
    compose = lu / lu_docker.COMPOSE_NAME
    compose.write_text(json.dumps(doc))
    original = compose.read_bytes()
    cfg = add_profile(ensure_profiles(dict(evejs_root=str(classic), runtime_backend="docker_compose",
                                           docker_project_name="evejs")), "Living Universe",
                      dict(evejs_root=str(lu), installation_kind="living_universe",
                           docker_compose_file=str(compose), runtime_backend="docker_compose",
                           docker_project_name="evejs"))
    cfg = select_profile(cfg, cfg["installation_profiles"][1]["id"])
    def inspect(target):
        return SimpleNamespace(ok=True, config=SimpleNamespace(
            project_name=target.project_name, resource_keys=(("volume", target.project_name+"-world"),)),
            records={"server":ContainerRecord.absent("server")})
    inspector = SimpleNamespace(preflight=inspect)
    with pytest.raises(RuntimeError, match="Default.*Use original LU project"):
        require_distinct_installation_resources(cfg, ComposeTarget(compose, lu, "evejs"), inspector)
    recovered = original_lu_target(cfg, str(lu))
    assert recovered.project_name == doc["name"] and recovered.compose_file == compose
    from src import config
    from src.pages.settings_page import SettingsPage
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "settings.json")
    config.save(cfg)
    before = config.CONFIG_FILE.read_bytes()
    page = SettingsPage()
    page.load_settings()
    page.restore_lu_project_btn.click()
    assert page.docker_project_edit.text() == recovered.project_name
    assert page.docker_compose_edit.text() == str(compose)
    assert config.CONFIG_FILE.read_bytes() == before
    assert cfg["docker_project_name"] == "evejs" and compose.read_bytes() == original
    cfg.update(docker_project_name=recovered.project_name)
    require_distinct_installation_resources(cfg, recovered, inspector)
    with pytest.raises(ValueError):
        original_lu_target(cfg, str(classic))
    # Resolve actual Compose names where the CLI is installed. No engine needed.
    import shutil
    import subprocess
    from src.core.runtime.docker_compose import parse_compose_config
    if shutil.which("docker"):
        (classic / "compose.yaml").write_text(json.dumps(lu_docker.compose_document(
            classic, ports, cdn_port=8443, trading=True, client_records=False)))
        def resolve(target):
            command = [*target.base_argv("docker"), "config", "--format", "json"]
            payload = json.loads(subprocess.check_output(command, cwd=target.project_directory, timeout=30))
            return SimpleNamespace(ok=True, config=parse_compose_config(payload),
                                   records={"server":ContainerRecord.absent("server")})
        real = SimpleNamespace(preflight=resolve)
        with pytest.raises(RuntimeError, match="Default.*same Compose project"):
            require_distinct_installation_resources(dict(cfg, docker_project_name="evejs"),
                                                     ComposeTarget(compose, lu, "evejs"), real)
        require_distinct_installation_resources(cfg, recovered, real)
    cfg["installation_profiles"][0]["settings"]["docker_project_name"] = doc["name"]
    with pytest.raises(ValueError, match="Default"):
        original_lu_target(cfg, str(lu))
    doc["name"] = "unrelated"
    compose.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="verify"):
        original_lu_target(cfg, str(lu))
