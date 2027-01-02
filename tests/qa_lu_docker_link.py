"""Opt-in real engine test. Run explicitly with pytest on a free local QA engine."""
import hashlib
from dataclasses import replace
import json
import sqlite3
import subprocess
import sys
import time
import uuid

import pytest

from test_lu_docker_link import fixture, document, through_dialog
from src.app import MainWindow
from src.core.lu_docker_link import review
from src.core.runtime.docker_cli import DockerCommandRunner, local_docker_endpoint
from src.core.runtime.docker_compose import ComposeInspector
from src.core.runtime.docker_setup import build_compose_target
from types import SimpleNamespace


def test_link_existing_project_on_local_engine(qapp, tmp_path, monkeypatch):
    root, tq = fixture(tmp_path, docker=True)
    project = "link216-" + uuid.uuid4().hex[:16]
    volume = project+"-world"
    endpoint = local_docker_endpoint(DockerCommandRunner(), root)
    assert endpoint and endpoint.startswith(("unix:///", "npipe://"))
    prefix = ["docker", "--host", endpoint]
    def run(*args, raw=False, data=None):
        output = subprocess.check_output([*prefix, *args], cwd=root, input=data, timeout=90)
        return output if raw else output.decode().strip()

    image = "node:22-alpine" if sys.platform=="win32" else "node:26.13.1-bookworm-slim"
    assert run("image", "inspect", "--format", "{{.Id}}", image).startswith("sha256:")
    assert not run("ps", "-aq", "--filter", "label=com.docker.compose.project="+project)
    assert volume not in run("volume", "ls", "--format", "{{.Name}}").splitlines()
    doc = document(project, volume)
    for service in doc["services"].values():
        if "ports" in service:
            # Keep the player's IPv4 ports free. Only the local CDN needs a fixed host port.
            ports = []
            for item in service["ports"]:
                port = int(item.split(":")[-1])
                cdn = port == 26003
                host = "::1" if cdn and sys.platform == "win32" else "127.0.0.1"
                published = 443 if cdn else (38010 if port == 40110 else port + 12000)
                ports.append(dict(host_ip=host, published=str(published), target=port))
            service["ports"] = ports
        service.update(image=image, pull_policy="never", command=["node","-e","setInterval(()=>{},10000)"],
                       healthcheck={"test":["CMD","node","-v"],"interval":"1s","timeout":"3s","retries":10})
    (root/"compose.yaml").write_text(json.dumps(doc), encoding="utf-8")
    def compose(*args):
        return run("compose","-f",str(root/"compose.yaml"),"-p",project,*args)
    markers = {}
    def db_bytes(path):
        return run("exec",cid,"node","-e","process.stdout.write(require('fs').readFileSync(process.argv[1]))",
                   path, raw=True)
    def sample():
        return {p:hashlib.sha256(db_bytes(p)).hexdigest() for p in markers}
    try:
        compose("up","-d","--no-build","--pull","never","--wait","server","market")
        cid = compose("ps","-q","server")
        ids = sorted(compose("ps","-aq").splitlines())
        assert len(ids)==2
        for role, name in (("pilot","gameStore/gamestore.sqlite"), ("order","market/market.sqlite")):
            path = "/var/lib/evejs/"+name
            db = sqlite3.connect(":memory:")
            db.execute("CREATE TABLE progress (marker TEXT)")
            db.execute("INSERT INTO progress VALUES (?)", (role+project,))
            db.commit()
            original = db.serialize()
            db.close()
            markers[path] = hashlib.sha256(original).hexdigest()
            run("exec","-i",cid,"node","-e",
                "const fs=require('fs'),p=process.argv[1];fs.mkdirSync(require('path').dirname(p),{recursive:true});"
                "fs.writeFileSync(p,fs.readFileSync(0),{flag:'wx'})",path,data=original)
        assert sample() == markers
        # ItrkZ's installed layout has no Native databases.
        assert not (root/"_local/gameStore/gamestore.sqlite").exists()
        for stopped in (True, False):
            if stopped:
                compose("stop","-t","2","server","market")
            state = tmp_path/("offline" if stopped else "online")
            saved = through_dialog(qapp, monkeypatch, state, root, tq, docker=True)
            assert saved["docker_project_name"] == project and saved["lu_docker_link"].startswith(volume+":")
            draft = MainWindow._docker_setup_draft(SimpleNamespace(_cfg=saved))
            target = build_compose_target(draft)
            assert target.lu_link == saved["lu_docker_link"] and draft.control_policy == "connect_only"
            inspector = ComposeInspector(DockerCommandRunner())
            report = inspector.preflight(target)
            assert report.ok, report.diagnostics
            assert sorted(compose("ps","-aq").splitlines()) == ids
            if stopped:
                assert not compose("ps","-q")
                compose("start","server","market")
                for _ in range(40):
                    if run("inspect","--format","{{.State.Health.Status}}",*ids).splitlines()==["healthy"]*2:
                        break
                    time.sleep(.5)
            assert inspector.status(target)["server"].health == "healthy"
            different = replace(target, lu_link=volume+":"+"0"*64)
            assert not inspector.preflight(different).ok
            assert sample() == markers
        # A same-name project in another folder must not attach to this pair.
        foreign, other = fixture(tmp_path/"foreign", docker=True)
        (foreign/"compose.yaml").write_bytes((root/"compose.yaml").read_bytes())
        with pytest.raises(ValueError):
            review(str(foreign), str(other))
        assert sample() == markers
        # A healthy-looking service is insufficient if one store cannot be read.
        path = "/var/lib/evejs/market/market.sqlite"
        def rename(source, dest):
            run("exec",cid,"node","-e","require('fs').renameSync(process.argv[1],process.argv[2])",source,dest)
        rename(path, path+".qa")
        try:
            with pytest.raises((ValueError, RuntimeError)):
                review(str(root), str(tq))
            assert not inspector.preflight(target).ok
        finally:
            rename(path+".qa", path)
        assert sample() == markers
        print(sys.platform, "stopped + live, original IDs, foreign refused, both SQLite hashes unchanged", markers)
    finally:
        compose("down","-t","2")
        if volume in run("volume", "ls", "--format", "{{.Name}}").splitlines():
            assert run("volume","inspect","--format",'{{index .Labels "com.docker.compose.project"}}',volume)==project
            run("volume","rm",volume)
        assert volume not in run("volume", "ls", "--format", "{{.Name}}").splitlines()
