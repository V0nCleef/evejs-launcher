from types import SimpleNamespace
import pytest
from src.core import save_migration_storage as migration
from src.core.runtime.docker_cli import DockerCommandRunner


@pytest.mark.parametrize("endpoint", ["unix:///var/run/docker.sock", "npipe:////./pipe/dockerDesktopLinuxEngine"])
def test_pilot_docker_uses_same_local_engine_for_stream_and_inspection(monkeypatch, tmp_path, endpoint):
    calls = []

    def execute(argv, cwd, timeout):
        calls.append(argv)
        return SimpleNamespace(returncode=0, stdout="linux", stderr="", truncated=False)

    monkeypatch.setattr(migration, "local_docker_endpoint", lambda runner, root: endpoint)
    runner = DockerCommandRunner("docker", execute=execute)
    host, pinned = migration._local_connection(runner, tmp_path)
    assert host == endpoint
    pinned.run(("info",), cwd=tmp_path)
    migration._require_local(runner, tmp_path).run(("info",), cwd=tmp_path)
    assert len(calls) == 4
    for argv in calls:
        assert tuple(argv[:3]) == ("docker", "--host", host)
        assert argv.count("--host") == 1
