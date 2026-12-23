"""Classic ZIP updates must stay on the selected Docker project and fail closed."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from src.core import classic_docker_update as upgrade
from src.core import evejs_update_handoff as hand
from src.core import new_playthrough as stock
from src.core.runtime.docker_setup import DockerSetupDraft

PROJECT = "evejs-" + "7"*32


def target(root, project=PROJECT, policy="managed"):
    draft = DockerSetupDraft(str(root), str(root/"compose.yaml"), project, policy, False, "")
    return hand.UpdateTarget(root, stock.VERSION, "docker_compose", 26000, draft)


@pytest.mark.parametrize("project,policy,version", [
    ("default", "managed", stock.DECEMBER_RELEASE),
    (PROJECT, "connect_only", stock.DECEMBER_RELEASE),
    (PROJECT, "managed", stock.OLDER),
])
def test_refuse_before_contacting_docker(tmp_path, project, policy, version):
    with pytest.raises(hand.UpdateHandoffError, match="launcher-created"):
        upgrade.apply(target(tmp_path, project, policy), SimpleNamespace(version=version))


def test_wrong_volume_rejected_before_backup(tmp_path, monkeypatch):
    draft = target(tmp_path)
    selected = SimpleNamespace(project_directory=tmp_path, compose_file=tmp_path/"compose.yaml",
                               project_name=PROJECT, compose_args=lambda *a: a)
    monkeypatch.setattr(hand, "build_compose_target", lambda _: selected)
    other = hand._DockerScope(PROJECT, "unrelated-data", PROJECT+"-logs", (PROJECT+"-net",))
    with pytest.raises(hand.UpdateHandoffError, match="storage or network"):
        upgrade._require_idle(SimpleNamespace(executable="docker", run_parsed=lambda *a, **k: other),
                              draft, PROJECT)


def test_archive_must_exist_even_if_docker_exits_zero(tmp_path):
    commands = []
    with pytest.raises(FileNotFoundError):
        upgrade._backup(lambda *a, **kw: commands.append(a), "sha256:image", "unique", tmp_path)
    args, = commands
    assert "unique:/var/lib/evejs:ro" in args
    assert "tar -df" in args[-1] and "market.sqlite" in args[-1] and "gamestore.sqlite" in args[-1]


def test_keep_settings_outside_of_program_replacements(tmp_path):
    source, stage = tmp_path/"old", tmp_path/"new"
    for folder in (source, stage):
        (folder/"config").mkdir(parents=True)
    (source/"config/server.json").write_text('{"custom":true}')
    (source/"config/mining.local.json").write_text('{"custom":2}')
    (source/"extra.js").write_text("extra")
    upgrade._settings(source, stage, upgrade._inventory(source))
    assert json.loads((stage/"config/server.json").read_bytes()) == {"custom": True}
    assert json.loads((stage/"config/mining.local.json").read_bytes()) == {"custom": 2}
    assert not (stage/"extra.js").exists()


@pytest.mark.skipif(upgrade.os.name == "nt", reason="POSIX Docker bind permissions")
@pytest.mark.parametrize("mode", [0o700, 0o770])
def test_certificate_lock_directory_preserves_access(tmp_path, monkeypatch, mode):
    root, stage = tmp_path / "source", tmp_path / "staged"
    certs = root / "_local/certs"
    certs.mkdir(parents=True)
    certs.chmod(mode)
    (certs / "key.pem").write_bytes(b"fixture")
    (certs / "key.pem").chmod(0o600)
    monkeypatch.setitem(stock.RELEASES, "old", ({},))
    monkeypatch.setitem(stock.RELEASES, "new", ({},))
    upgrade._carry_over(root, stage, upgrade._inventory(root), PROJECT, "old", "new")
    assert upgrade._inventory(stage / "_local/certs") == upgrade._inventory(certs)
    assert (stage / "_local/certs").stat().st_mode == certs.stat().st_mode


def test_missing_defaults_are_written_by_the_host_before_first_start(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    server, npc = config / "server.json", config / "npc.json"
    server.write_text('{"network":{"serverPort":26000}}')
    npc.write_text('{"beltRats":{"asteroidBeltNpcRatEliteRatio":0.55}}')
    mode = server.stat().st_mode
    upgrade.prepare_docker_defaults(tmp_path, stock.VERSION)
    assert "dailyGoalMonthlyItemRewards" not in server.read_text()
    upgrade.prepare_docker_defaults(tmp_path, stock.DECEMBER_RELEASE)
    assert server.stat().st_mode == mode
    assert json.loads(server.read_bytes())["network"] == {"dailyGoalMonthlyItemRewards": {}, "serverPort":26000}
    assert json.loads(npc.read_bytes())["beltRats"] == {"asteroidBeltNpcRatEliteRatio":0.55,
                                                       "asteroidBeltNpcRatEliteBountyFactor":4}
    server.write_text('{"network":{"dailyGoalMonthlyItemRewards":{"alpha_6":{"quantity":2}}}}')
    before = server.read_bytes()
    upgrade.prepare_docker_defaults(tmp_path, stock.DECEMBER_RELEASE)
    assert server.read_bytes() == before


@pytest.mark.parametrize("fail", ["backup", "refresh", "check", "success"])
def test_cutover_and_partial_failure(tmp_path, monkeypatch, fail):
    root = tmp_path / "classic"
    (root/"_local").mkdir(parents=True)
    (root/"version").write_text("old")
    draft = target(root)
    release = SimpleNamespace(version=stock.DECEMBER_RELEASE, server_zip=Path("test.zip"))
    commands = []
    old, new = ("sha256:"+x*64 for x in "ab")
    images = {PROJECT+"-local":old}

    class Runner:
        def run(self, args, **kwargs):
            commands.append(args)
            result = ""
            if args[0] == "build":
                images[args[2]] = new
            if args[:2] == ("image", "inspect"):
                result = images[args[2]]
            if args[0] == "tag":
                images[args[2]] = args[1]
            if args[-1] == "--force" and fail == "refresh" or args[-1] == "--check" and fail == "check":
                raise RuntimeError("injected")
            return SimpleNamespace(stdout=result)

    def fake_backup(run, image, volume, folder):
        assert image == new and volume == PROJECT+"-data"
        if fail == "backup":
            raise RuntimeError("injected")
        (folder/"data.tar").write_bytes(b"paired")

    for name in ("_require_idle", "_layout", "validate_records", "records_dir", "prepare_docker_defaults"):
        monkeypatch.setattr(upgrade, name, lambda *args: None)
    monkeypatch.setattr(hand, "snapshot_target", lambda *a: draft)
    monkeypatch.setattr(hand, "DockerCommandRunner", Runner)
    monkeypatch.setattr(hand, "local_docker_endpoint", lambda *a: "npipe://" if upgrade.os.name=="nt" else "unix://")
    monkeypatch.setattr(hand, "pin_docker_runner", lambda r, _: r)
    monkeypatch.setattr(hand, "load_mod_inventory", lambda _: SimpleNamespace(registry_error=None,
                        relocation_preview=None, recovery_pending=False, update_recovery_pending=False, mods=()))
    monkeypatch.setattr(upgrade, "_place_release", lambda _, stage, *a: (stage/"version").write_text("new"))
    monkeypatch.setattr(upgrade, "_carry_over", lambda _, stage, *a: (stage/"_local").mkdir())
    monkeypatch.setattr(upgrade, "_backup", fake_backup)
    monkeypatch.setattr(stock, "_stock", lambda *a: b"")
    monkeypatch.setattr(stock, "_compose", lambda *a, **k: b"")
    monkeypatch.setattr(stock, "_verify", lambda *a: None)
    if fail == "success":
        assert upgrade.apply(draft, release) == 0
    else:
        with pytest.raises(hand.UpdateHandoffError, match="Update stopped"):
            upgrade.apply(draft, release)
    assert images[PROJECT+"-local"] == (new if fail == "success" else old)
    if fail == "backup":
        assert (root/"version").read_text()=="old"
        assert not any(c[0] == "run" for c in commands)
    else:
        folder, = tmp_path.glob(".evejs-docker-backup-*")
        assert (folder/"data.tar").read_bytes()==b"paired"
        assert (root/"version").read_text()=="new"
        assert bool(json.loads((root/"_local/setup-state.json").read_bytes())["pendingVersion"]) == (fail!="success")
