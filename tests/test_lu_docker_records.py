"""Cold LU Docker installations, read-only reuse, and upgrades to a new project."""
import hashlib
import json
from pathlib import Path
import pytest

from src.core import lu_docker as docker, lu_docker_records as records
from src.core.lu_docker_update import _local_files
from src.core.lu_docker_inputs import mounted_identity
from src.core.lu_installation import RECEIPT_FILE

PORTS = dict(game=45240, image=45241, proxy=45242, monitor=45243, market=45244)


@pytest.mark.parametrize("code", [23, 1, 125, 126, 127, None])
def test_certificate_check_distinguishes_invalid_pair_from_docker_failure(tmp_path, code):
    from src.core.runtime.docker_cli import DockerCommandError, DockerCommandResult
    from unittest.mock import Mock

    runner = Mock()
    result = DockerCommandResult(("run",), code, "", "sensitive output", False, code is None)
    runner.run.side_effect = DockerCommandError("run", result)
    with pytest.raises(ValueError) as caught:
        docker._check_proton_ca(tmp_path, "qa", runner)
    message = str(caught.value)
    assert "sensitive output" not in message and "No Docker world was created" in message
    assert ("Create a fresh" in message) == (code == 23)
    assert ("Keep your client copy" in message) == (code != 23)
    if code != 23:
        assert ("timed out" if code is None else f"code {code}") in message


def layout(root):
    for sub in ("config", "_local/certs", "tools/DatabaseCreator"):
        (root / sub).mkdir(parents=True)
    (root / "tools/DatabaseCreator/client-record-datasets.json").write_text('["skills"]')
    (root / RECEIPT_FILE).write_text("{}")
    return root


def export(path, client):
    path.mkdir(parents=True)
    files = {"skills.jsonl": b"{}", "code.sha256": hashlib.sha256((client / "code.ccp").read_bytes()).hexdigest().encode(),
             "_sde.jsonl": b'{"clientBuild":3724492}', "resources.json": b"{}", "fighter-bindings.json": b"{}",
             "probe-contracts.json": b"{}", "skinr-contracts.json": b"{}"}
    manifest = {}
    for key, data in files.items():
        (path / key).write_bytes(data)
        manifest[key] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    (path / "records.json").write_text(json.dumps({"version": 1, "build": 3724492, "files": manifest}))


@pytest.fixture
def prepared(tmp_path):
    root = layout(tmp_path / "source")
    client = tmp_path / "tq"
    client.mkdir()
    (client / "code.ccp").write_bytes(b"selected client")
    export(root / records.RECORDS / records.BUILD, client)
    return root, docker.DockerClient(client)


def test_shutdown_retry_budget_is_bounded_and_keeps_old_projects(prepared):
    root, client = prepared
    doc = docker.compose_document(root, PORTS, cdn_port=443, trading=False)
    server = doc["services"]["server"]
    key = "EVEJS_SHUTDOWN_FLUSH_RETRY_MS"
    assert server["environment"][key] == "300000"
    assert server["stop_grace_period"] == "600s"
    health = server["healthcheck"]
    assert health["start_period"] == "12m"
    assert 12 * 60 + int(health["interval"][:-1]) * health["retries"] > docker.BOOT_WAIT_SECONDS
    path = root / docker.COMPOSE_NAME
    server["environment"][key] = "90000000"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        docker._compose_file(root, client, False, existing_only=True)
    del server["environment"][key]
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        docker._compose_file(root, client, False, existing_only=True)
    server["stop_grace_period"] = "45s"
    server["healthcheck"]["start_period"] = "2m"
    path.write_text(json.dumps(doc))
    assert docker._compose_file(root, client, False, existing_only=True) == path
    assert json.loads(path.read_bytes()) == doc


@pytest.mark.parametrize("linux", [False, True])
def test_read_only_template_and_legacy(prepared, monkeypatch, linux):
    monkeypatch.setattr(docker, "IS_LINUX", linux)
    root, client = prepared
    doc = docker.compose_document(root, PORTS, cdn_port=443, trading=False)
    for name, service in doc["services"].items():
        mounts = [m for m in service["volumes"] if m["target"] == records.CONTAINER_RECORDS]
        if name in ("init", "maintenance", "market-tools"):
            mount, = mounts
            assert mount["source"] == "./_local/client-records" and mount["read_only"]
            assert mount["bind"]["create_host_path"] is linux
            assert service["environment"][records.ENV_KEY] == mount["target"]
        else:
            assert not mounts and records.ENV_KEY not in service.get("environment", {})
        for mount in service["volumes"]:
            if mount["type"]=="bind":
                expected = "z" if mount in mounts else "Z"
                assert mount.get("bind", {}).get("selinux") == (expected if linux else None)
                if linux:
                    assert mount["bind"]["create_host_path"] is True
        assert all(p["host_ip"]=="127.0.0.1" for p in service.get("ports", []))
    saved = root / docker.COMPOSE_NAME
    saved.write_text(json.dumps(doc))
    assert docker._compose_file(root, client, False, existing_only=True)==saved
    if linux:
        (root / "_local/certs").rmdir()
        with pytest.raises(ValueError, match="certificate folders"):
            docker._compose_file(root, client, False, existing_only=True)
        assert not (root / "_local/certs").exists()
        (root / "_local/certs").mkdir()
    doc["services"]["init"]["volumes"][-1]["read_only"]=False
    saved.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        docker._compose_file(root, client, False, existing_only=True)
    legacy = layout(root.parent / "old")
    old = docker.compose_document(legacy, PORTS, cdn_port=443, trading=False, legacy=True)
    target = legacy / docker.COMPOSE_NAME
    target.write_text(json.dumps(old))
    before = target.read_bytes()
    assert docker._compose_file(legacy, client, False, existing_only=True)==target
    assert target.read_bytes()==before


def test_new_export_and_retry(prepared, monkeypatch):
    root, client = prepared
    new = layout(root.parent / "new")
    calls = []
    def write(_root, chosen, dest, *_):
        calls.append(chosen)
        export(dest, chosen.path)
    monkeypatch.setattr(records, "_windows_export", write)
    monkeypatch.setattr(records, "_linux_export", write)
    for _ in range(2):
        records.prepare_records(new, client, lambda m: None)
    assert calls == [client]
    (client.path / "code.ccp").write_bytes(b"another build")
    with pytest.raises(ValueError):
        records.prepare_records(new, client, lambda m: None)
    assert calls == [client]


def test_upgrade_retains_separate_read_only_inputs(prepared):
    root, client = prepared
    (root / docker.COMPOSE_NAME).write_text("{}")
    before = mounted_identity(root)
    new = layout(root.parent / "candidate")
    _local_files(root, new)
    current, copy = map(records.records_dir, (root,new))
    assert records.validate_records(root,current,client.path)==records.validate_records(new,copy,client.path)
    assert not (current / "skills.jsonl").samefile(copy / "skills.jsonl")
    (current / "skills.jsonl").write_bytes(b"XX")
    assert mounted_identity(root) != before
    assert (copy / "skills.jsonl").read_bytes()==b"{}"
    with pytest.raises(ValueError):
        records.validate_records(root, current, client.path)


def test_partial_export_does_not_replace_a_world(prepared, monkeypatch):
    root, client = prepared
    new = layout(root.parent / "incomplete")
    def partial(_root, _client, dest, *_):
        dest.mkdir()
        (dest / "records.json").write_text("{}")
    monkeypatch.setattr(records, "_windows_export", partial)
    monkeypatch.setattr(records, "_linux_export", partial)
    with pytest.raises(ValueError):
        records.prepare_records(new, client, lambda m: None)
    assert not (new / records.RECORDS).exists()
    assert not list((new / "_local").glob(".client-export-*"))
