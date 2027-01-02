"""Existing-world registration through the real dialog and installation registry."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src import config
from src.core import lu_docker_link as link
from src.core.installation_profiles import ensure_profiles, fresh_launch_settings, sync_active_profile
from src.core.living_universe import CURRENT_MARKERS
from src.core.lu_setup_hold import link_available, registry_review
from src.core.runtime.docker_compose import ComposeTarget, parse_compose_config
from src.widgets.lu_existing_dialog import ExistingLUDialog


def put(path, raw="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")


def setup_client(folder, tq):
    for name in ("config/server.json", "server/index.js", "index_tranquility.txt"):
        put(folder/name, "{}")
    put(folder/"config/version.json", '{"evejsVersion":"261223.2"}')
    values = dict(EVEJS_REPO=folder, TQ_PATH=tq, CACHE_ROOT=tq.parent, PROTON_BIN=sys.executable,
                  PROTON_PREFIX=folder, NODE_BIN=sys.executable, STEAM_ROOT=folder, SUPPORTED_BUILD=3724492,
                  EVEJS_VERSION="261223.2", EVEJS_CDN_PORT=443)
    put(folder/".evejs-linux.conf", "".join(f'{k}="{v}"\n' for k,v in values.items()))


def fixture(base, *, docker):
    root, tq = base/"LU Server", base/"LU Client"/"tq"
    for name in (*CURRENT_MARKERS, "config/xeve.json", "server/index.js", "tools/lu-update.js",
                 "tools/lu-update/marketProgram.js", "tools/lu-monitor/panel.js",
                 "server/src/gameStore/startupSharedStore.js", "_local/certs/xmpp-ca-cert.pem",
                 "_local/certs/xmpp-ca-key.pem", "tools/ClientSETUP/scripts/EvEJSConfig.bat",
                 "server/certs/xmpp-ca-cert.pem"):
        put(root/name, "{}")
    put(root/"config/version.json", '{"evejsVersion":"261223.2"}')
    put(root/"config/lu-version.json", json.dumps(dict(format=1, luRelease="261229.3", bundle=33,
        commit="e"*40, evejsVersion="261223.2", worldDataLevel=2)))
    put(tq/"start.ini", "[main]\nbuild=3724492\n")
    put(tq/"bin64/exefile.exe")
    index = ""
    for i in range(3):
        data = str(i)
        digest = hashlib.md5(data.encode(), usedforsecurity=False).hexdigest()
        name = f"01/{i:016x}_{digest}"
        put(tq.parent/"ResFiles"/name, data)
        index += f"resource,{name},{digest},1\n"
    put(tq/"resfileindex_Windows.txt", index)
    put(tq.parent/"index_tranquility.txt")
    if docker:
        put(root/"compose.yaml", "name: example\n")
        if link.IS_LINUX:
            setup_client(tq.parent, tq)
        return root, tq
    put(root/"_local/lu-install/install.json", json.dumps(dict(schema="lu.full-install.v1",
        sourceCommit="e"*40, bundle=33, luRelease="261229.3", evejsVersion="261223.2")))
    put(root/"_local/gameStore/manifest.json", '{"clientBuild":3724492}')
    put(root/"_local/gameStore/data/static.json", "{}")
    put(root/"externalservices/market-server/config/market-server.local.toml",
        '[storage]\ndatabase_path="data/generated/market.sqlite"')
    put(root/"tools/market-seed/config/market-seed.local.toml",
        '[input]\nstatic_data_dir="../../_local/gameStore/data"\n[output]\n'
        'database_path="../../externalservices/market-server/data/generated/market.sqlite"')
    for name in ("_local/gameStore/gamestore.sqlite", "externalservices/market-server/data/generated/market.sqlite"):
        path = root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE progress (marker TEXT)")
        db.execute("INSERT INTO progress VALUES (?)", (name,))
        db.commit()
        db.close()
    if link.IS_LINUX:
        setup_client(root, tq)
    return root, tq


def through_dialog(qapp, monkeypatch, state, root, tq, *, docker):
    from src.lu_prototype import LivingUniverseLauncher
    monkeypatch.setattr(config, "CONFIG_DIR", state)
    monkeypatch.setattr(config, "CONFIG_FILE", state/"settings.json")
    before = ensure_profiles({**config._default_config(), **fresh_launch_settings()})
    config.save(before)
    cfg = config.load()
    entry = cfg["installation_profiles"][0]
    registry, _ = registry_review(cfg)
    owner = SimpleNamespace(_cfg=cfg, _installation_bar=SimpleNamespace(rejection=lambda: None, refresh=Mock()),
        _close_in_progress=False, _settings_page=Mock(), _on_settings_saved=Mock(), _switch_page_now=Mock())
    dialog = ExistingLUDialog()
    dialog.check_folder = lambda path: link_available(cfg, registry, path, docker=dialog.docker.isChecked())
    dialog.register_selection = lambda r, c, proof: LivingUniverseLauncher._register_lu_installation(
        owner, r, c, source_mode="existing", reviewed=proof, registry=registry)
    dialog.docker.setChecked(docker)
    dialog.root_edit.setText(str(root))
    dialog.client_edit.setText(str(tq.parent if docker and link.IS_LINUX else tq))
    dialog.use_button.click()
    deadline = time.monotonic() + 120
    while dialog._worker and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(.01)
    assert dialog.result() == dialog.DialogCode.Accepted, dialog.feedback.text()
    dialog.deleteLater()
    saved = config.load()
    assert saved["installation_profiles"][0] == entry
    assert len(saved["installation_profiles"]) == 2
    assert saved["evejs_root"] == str(root) and saved["client_path"] == str(tq)
    assert saved["runtime_backend"] == ("docker_compose" if docker else "native")
    assert saved["lu_source_mode"] == "existing"
    registry_review(saved)
    return saved


def test_native_pair_kept(qapp, tmp_path, monkeypatch):
    root, tq = fixture(tmp_path, docker=False)
    before = {p:p.read_bytes() for p in root.rglob("*") if p.is_file()}
    assert not through_dialog(qapp, monkeypatch, tmp_path/"state", root, tq, docker=False)["lu_docker_link"]
    assert before == {p:p.read_bytes() for p in root.rglob("*") if p.is_file()}


def document(project, volume):
    mounts = [{"type":"volume","source":"evejs-data","target":base} for base in ("/var/lib/evejs","/app/_local")]
    services = {role:{"volumes":list(mounts), "healthcheck":{"test":["CMD","node","-v"]}}
                for role in ("init","market","server")}
    services["server"]["ports"] = [f"127.0.0.1:{443 if p == 26003 else p}:{p}" for p in (26000,26001,26002,26003,5222)]
    services["market"]["ports"] = ["127.0.0.1:40110:40110"]
    return dict(name=project, services=services, volumes={"evejs-data":{"name":volume}})


def test_dialog_docker_keeps_ownership(qapp, tmp_path, monkeypatch):
    root, tq = fixture(tmp_path, docker=True)
    monkeypatch.setattr(link, "DockerCommandRunner", Mock())
    monkeypatch.setattr(link, "pinned", lambda runner,target: runner)
    config_model = parse_compose_config(document("example", "my-data"))
    monkeypatch.setattr(link.ComposeInspector, "preflight", lambda *_: SimpleNamespace(
        ok=True, config=config_model, records={"server":1}))
    monkeypatch.setattr(link, "_proof", lambda *a, **k: "my-data:"+"a"*64)
    saved = through_dialog(qapp, monkeypatch, tmp_path/"state", root, tq, docker=True)
    assert saved["docker_project_name"] == "example" and saved["docker_control_policy"] == "connect_only"
    assert saved["lu_docker_link"] == "my-data:"+"a"*64
    from src.pages.settings_page import SettingsPage
    page = SettingsPage()
    assert page._collect_docker_draft().lu_link == saved["lu_docker_link"]
    assert all(not field.isEnabled() for field in (page.runtime_backend_combo, page.docker_policy_combo,
        page.docker_project_edit, page.docker_compose_edit, page.evejs_root_edit))
    assert page.client_path_edit.isEnabled()
    page.deleteLater()
    for changes in (dict(docker_control_policy="managed"), dict(docker_project_name="wrong"),
                    dict(runtime_backend="native"), dict(lu_docker_link="")):
        with pytest.raises(ValueError):
            sync_active_profile({**saved, **changes})
    check = link.review(str(root), str(tq))
    with pytest.raises(ValueError, match="already linked"):
        check.settings(saved)
    put(root/"compose.yaml", "name: changed")
    with pytest.raises(ValueError):
        check.recheck(str(root), str(tq))


@pytest.mark.parametrize("role", ["market", "server", "init"])
def test_split_or_shadowed_data_refused(tmp_path, role):
    target = ComposeTarget(tmp_path/"compose.yaml", tmp_path, "example")
    doc = document("example", "data")
    doc["services"][role]["volumes"].append(dict(type="bind", source="/other", target="/app/_local/market"))
    with pytest.raises(ValueError):
        link._storage(target, parse_compose_config(doc))


def test_wrong_owner_and_foreign_mount(tmp_path):
    target = ComposeTarget(tmp_path/"compose.yaml", tmp_path, "example")
    row = dict(Id="e"*64, Config={"Labels":{link._LABEL+k:v for k,v in {
        "project":"example", "service":"market", "project.working_dir":str(tmp_path),
        "project.config_files":str(target.compose_file)}.items()}},
        Mounts=[dict(Type="volume", Name="data", Destination=p) for p in link._roots(target)])
    assert link._container(row, target, "market", "e"*12, "data") == row["Id"]
    with pytest.raises(ValueError):
        link._container(row, replace(target, project_directory=tmp_path/"other"), "market", "e"*12, "data")
    row["Mounts"][0]["Name"] = "other"
    with pytest.raises(ValueError):
        link._container(row, target, "market", "e"*12, "data")
    row["Mounts"][0]["Name"] = "data"
    row["Mounts"].append(dict(Type="bind", Destination="/var/lib/evejs/market/market.sqlite-wal"))
    with pytest.raises(ValueError):
        link._container(row, target, "market", "e"*12, "data")


def test_missing_containers_never_create_a_volume(tmp_path):
    from src.core.runtime.docker_compose import ContainerRecord
    target = ComposeTarget(tmp_path/"compose.yaml", tmp_path, "example")
    runner = Mock()
    runner.run.return_value.stdout = "local-engine"
    runner.run_parsed.return_value = "created"
    records = {r:ContainerRecord.absent(r) for r in ("server", "market")}
    with pytest.raises(ValueError, match="Both original"):
        link._proof(runner, target, records, "data", linking=True)
    assert runner.run.call_args.args[0][0] == "info"
    assert runner.run_parsed.call_args.args[0] == ("volume", "inspect", "data")
    assert runner.run.call_count == runner.run_parsed.call_count == 1
