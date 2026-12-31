"""Drive real Docker staging, migration order and durable profile switch without a daemon."""
from contextlib import nullcontext
from dataclasses import replace
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.core import lu_docker, lu_docker_update as docker, lu_docker_upgrade as batch
from src.core.lu_installation import DevelopmentDownload, InstallCancelled
from src.core.lu_release_archive import LUReleaseAsset, feed
from src.core.lu_review_workspace import _identity


def document(*args, **kwargs):
    return {"services": {"server": {"environment": {}}}}


def world(root):
    project = docker._project(root)
    target = docker.ComposeTarget(root / docker.COMPOSE_NAME, root, project)
    return docker.ManagedWorld(target, {"cdn": 80}, False, project + "-world")


def install(root, *, new):
    (root / "config").mkdir(parents=True)
    version = "261223.2" if new else "261130.2"
    stamp = dict(format=1, luRelease="261229.3" if new else "261223.1",
                 evejsVersion=version, bundle=36 if new else 32, worldDataLevel=2 if new else 1,
                 commit=("b" if new else "a") * 40)
    (root / "config/version.json").write_text(json.dumps({"evejsVersion": version}))
    (root / docker.STAMP).write_text(json.dumps(stamp))
    (root / docker.RECEIPT_FILE).write_text("{}")
    if not new:
        (root / "_local/certs").mkdir(parents=True)
        (root / "_local/certs/test").write_text("cert")
        (root / "config/xeve.json").write_text("{}")
        (root / docker.COMPOSE_NAME).write_text(json.dumps(document()))
        (root / docker.records.RECORDS / docker.records.BUILD).mkdir(parents=True, exist_ok=True)


@pytest.fixture
def case(tmp_path, monkeypatch):
    root, folder = tmp_path / "Old LU", tmp_path / "journals"
    install(root, new=False)
    archive = tmp_path / "LU-261229.3.tar.zst"
    archive.write_bytes(b"batch")
    offer = LUReleaseAsset(archive.name, "261229.3", "b"*40,
                           feed.WEB + "/releases/download/v261229.3/" + archive.name, 5, "sha256:" + "c"*64)
    cancel, actions = Event(), []
    settings = dict(evejs_root=str(root), installation_kind="living_universe", runtime_backend="docker_compose",
                    active_installation_profile="somebody-else", docker_control_policy="managed",
                    docker_compose_file=str(root / docker.COMPOSE_NAME), docker_project_name=world(root).project)

    def download(path):
        return DevelopmentDownload(str(path), docker.read_world_version(path).commit, "c"*64, "d"*64,
                                   package_name=offer.name, package_sha256_verified=True)

    def extract(path, package, **options):
        assert package == archive and options["offer"] is offer and options["cancel"] is cancel
        assert path.parent.parent == root.parent
        actions.append("extract")
        install(path, new=True)
        entries = {p.relative_to(path).as_posix(): _identity(p) for p in (path, *path.rglob("*"))}
        options["on_created"](SimpleNamespace(path=path, entries=entries, shared_assets=False))
        return download(path)

    monkeypatch.setattr(docker, "install_from_package", extract)
    monkeypatch.setattr(docker, "_existing_world", world)
    monkeypatch.setattr(docker, "load_download", download)
    monkeypatch.setattr(docker, "_require_compatible", lambda *a, **k: ([], []))
    monkeypatch.setattr(docker, "_require_local", lambda *a: object())
    monkeypatch.setattr(docker, "DockerCommandRunner", object)
    monkeypatch.setattr(docker, "_image_id", lambda runner, w: "sha256:" + ("e" if w.root == root else "f")*64)
    monkeypatch.setattr(docker, "compose_document", document)
    monkeypatch.setattr(docker.sandbox, "profile", lambda root: None)
    monkeypatch.setattr(docker.sandbox, "inherit_seed", lambda *a: None)
    def validate_records(path, folder):
        assert path == root and folder == root / docker.records.RECORDS / docker.records.BUILD

    monkeypatch.setattr(docker.records, "validate_records", validate_records)
    monkeypatch.setattr(docker.records, "inherit_records", lambda *a: None)
    monkeypatch.setattr(lu_docker, "build_options", lambda *a: nullcontext(()))
    monkeypatch.setattr(docker.ManagedWorld, "require_offline", lambda *a: actions.append("offline"))
    monkeypatch.setattr(docker.ManagedWorld, "run", lambda self, runner, command, *a, **k: actions.append(command))
    for name in ("_verify_data", "_check_copy_space", "_require_unused_project", "_copy_data",
                 "_migrate_data", "_refresh_copied_tables", "_stop_candidate"):
        monkeypatch.setattr(docker, name, lambda *a, tag=name, **k: actions.append(tag))

    def boot(runner, candidate, *, image, on_boot):
        on_boot()
        actions.append("boot")
        assert candidate.root != root and candidate.volume != world(root).volume

    monkeypatch.setattr(docker, "_validate_boot", boot)
    verify_client = batch._verify_client
    monkeypatch.setattr(batch, "_verify_client", Mock())
    saved = Mock()
    activate = Mock(return_value=saved)
    confirm = Mock()

    def run(*, package=archive):
        return batch.upgrade(Path(settings["evejs_root"]), settings, package, offer, lambda text: None,
                             cancel, profile_id="chosen", journal_dir=folder, confirm_selection=confirm,
                             activate=activate)

    def eligibility():
        return batch.check_eligible(Path(settings["evejs_root"]), settings, offer,
                                    profile_id="chosen", journal_dir=folder)

    return SimpleNamespace(**locals())


@pytest.mark.parametrize("active", ["chosen", "somebody-else"])
def test_profile_switch_after_migration(case, active):
    case.settings["active_installation_profile"] = active
    change = case.run()
    assert case.settings["active_installation_profile"] == active
    case.activate.assert_called_once_with(change)
    assert case.saved.call_count == 2
    target = Path(change["evejs_root"])
    assert change["lu_docker_previous_root"] == str(case.root)
    assert change["lu_docker_previous_image"] == "sha256:" + "e"*64
    assert (target / "_local/certs/test").read_text() == "cert"
    assert (target / "config/xeve.json").read_text() == "{}"
    assert docker.read_world_version(case.root).world_data_level == 1
    assert docker.read_world_version(target).world_data_level == 2
    assert docker.activation_finished(case.folder, "chosen", target, change["lu_docker_transaction_id"])
    assert [a for a in case.actions if a not in {"offline", "_check_copy_space", "_require_unused_project"}] == [
        "extract", "_verify_data", "build", "create", "_copy_data", "_migrate_data",
        "_refresh_copied_tables", "_verify_data", "boot", "_stop_candidate", "_verify_data"]
    assert case.archive.read_bytes() == b"batch"
    assert not list(case.tmp_path.glob(".lu-review-*"))


def test_recover_after_profile_save_without_rebuilding(case):
    case.saved.side_effect = ValueError("read-back failed")
    with pytest.raises(ValueError, match="read-back"):
        case.run()
    assert docker.read_profile_record(case.folder, "chosen").state == "ready"
    change = case.activate.call_args.args[0]
    case.settings.update(change)
    assert case.eligibility() == "finish"
    assert case.run(package=None) == change
    assert case.actions.count("extract") == case.actions.count("build") == case.activate.call_count == 1
    assert docker.read_profile_record(case.folder, "chosen") is None


def test_rollback_binds_previous_profile_image_and_files(case, monkeypatch):
    from src.core import lu_installation, lu_rollback_target
    change = case.run()
    target = Path(change["evejs_root"])
    updater = docker.DockerWorldUpdater(target, {**case.settings, **change},
                                        profile_id="chosen", journal_dir=case.folder)
    monkeypatch.setattr(lu_installation, "load_download", case.download)
    monkeypatch.setattr(lu_rollback_target, "_generation", lambda *a: "volume proof")
    monkeypatch.setattr(docker, "_require_volume", Mock())
    reviewed = updater.rollback_review()
    result = updater.rollback(progress=Mock(), expected=reviewed)
    assert result["evejs_root"] == str(case.root)
    assert result["docker_project_name"] == case.settings["docker_project_name"]
    assert result["lu_docker_previous_root"] == str(target)
    assert result["lu_docker_previous_image"] == "sha256:" + "f"*64
    (case.root / "_local/certs/test").write_text("changed")
    with pytest.raises(ValueError):
        updater.rollback(progress=Mock(), expected=reviewed)


def test_client_refusal_preserves_selected_source_and_reuses_verified_copy(case):
    assert case.eligibility() == ""
    batch._verify_client.side_effect = ValueError("Check the selected LU client")
    with pytest.raises(ValueError, match="Check the selected"):
        case.run()
    case.activate.assert_not_called()
    assert case.eligibility() == "resume"
    with pytest.raises(ValueError, match="does not match"):
        batch.check_eligible(case.root, case.settings, replace(case.offer, digest="sha256:" + "f"*64),
                             profile_id="chosen", journal_dir=case.folder)
    batch._verify_client.side_effect = None
    case.run(package=None)
    assert case.actions.count("extract") == case.actions.count("build") == 1
    assert case.activate.call_count == 1


@pytest.mark.parametrize("linux", [False, True])
def test_verify_existing_client_only(case, monkeypatch, linux):
    from src.core import discovery, host, lu_client_guard, lu_numbered_receipt, lu_setup_pair
    from src.core import lu_windows_client, stock_client_3724492, linux_client, linux_installation

    root = case.root
    client = case.tmp_path / "tq"
    client.mkdir()
    donor = case.tmp_path / "Proton"
    (donor / "_local/certs").mkdir(parents=True)
    for path in (root, donor):
        (path / "_local/certs/xmpp-ca-cert.pem").write_bytes(b"CA")
    installation = SimpleNamespace(client=client, root=donor)
    monkeypatch.setattr(host, "IS_LINUX", linux)
    monkeypatch.setattr(discovery, "resolve_client_tq_path", lambda name: client)
    monkeypatch.setattr(lu_numbered_receipt, "verify_managed", Mock())
    monkeypatch.setattr(lu_client_guard, "check_start", Mock())
    monkeypatch.setattr(lu_setup_pair, "require_pair", lambda *a: True)
    monkeypatch.setattr(docker, "_require_volume", Mock())
    monkeypatch.setattr(linux_installation.LinuxInstallation, "load", Mock(return_value=installation))
    monkeypatch.setattr(linux_client, "require_client_trust", Mock())
    monkeypatch.setattr(lu_docker, "_check_proton_ca", Mock())
    monkeypatch.setattr(lu_windows_client, "prepare_certificate_tools", Mock())
    monkeypatch.setattr(stock_client_3724492, "check_stock_certificate", Mock())
    record = SimpleNamespace(candidate_root=root, candidate_image="sha256:" + "e"*64)
    case.settings.update(client_path=str(client), linux_setup_root=str(donor))
    case.verify_client(record, case.settings, Mock())
    if linux:
        linux_client.require_client_trust.assert_called_once_with(installation)
        lu_docker._check_proton_ca.assert_called_once()
        lu_windows_client.prepare_certificate_tools.assert_not_called()
        (donor / "_local/certs/xmpp-ca-cert.pem").write_bytes(b"changed")
        with pytest.raises(ValueError, match="different client certificates"):
            case.verify_client(record, case.settings, Mock())
    else:
        lu_windows_client.prepare_certificate_tools.assert_called_once()
        stock_client_3724492.check_stock_certificate.assert_called_once_with(root, client)
        lu_docker._check_proton_ca.assert_not_called()
    assert (root / "_local/certs/xmpp-ca-cert.pem").read_bytes() == b"CA"


def test_refuse_changed_mount_before_activation(case, monkeypatch):
    def altered(*args, **kwargs):
        case.actions.append("boot")
        (case.root / "_local/certs/test").write_text("retarget")

    monkeypatch.setattr(docker, "_validate_boot", altered)
    with pytest.raises(ValueError, match="changed"):
        case.run()
    case.activate.assert_not_called()
    assert case.actions.count("_stop_candidate") == 1


def test_cancel_before_reserve(case, monkeypatch):
    monkeypatch.setattr(docker, "_check_copy_space", lambda *a: case.cancel.set())
    with pytest.raises(InstallCancelled):
        case.run()
    case.activate.assert_not_called()
    assert "build" not in case.actions
    assert docker.read_profile_record(case.folder, "chosen") is None
    assert not list(case.tmp_path.glob(".lu-review-*"))


def test_cancel_after_boot_keeps_original(case, monkeypatch):
    monkeypatch.setattr(docker, "_stop_candidate", lambda *a, **k: case.cancel.set())
    monkeypatch.setattr(docker.DockerWorldUpdater, "_check_unused_copy", staticmethod(lambda *a: None))
    with pytest.raises(InstallCancelled):
        case.run()
    case.activate.assert_not_called()
    assert "boot" in case.actions
    assert docker.read_profile_record(case.folder, "chosen") is None
    assert docker.read_world_version(case.root).world_data_level == 1


def test_cancel_after_copy_stops_before_migration(case, monkeypatch):
    monkeypatch.setattr(docker, "_copy_data", lambda *a: case.cancel.set())
    with pytest.raises(InstallCancelled):
        case.run()
    case.activate.assert_not_called()
    assert "_stop_candidate" in case.actions
    assert "_migrate_data" not in case.actions and "boot" not in case.actions
    assert docker.read_profile_record(case.folder, "chosen") is None
    assert docker.read_world_version(case.root).world_data_level == 1


def test_docker_mod_mount_is_rebound_to_new_world(case):
    from src.core.runtime.docker_mods import (apply_docker_mod_override, docker_mod_override_path,
                                              finalize_docker_mod_override)
    from src.core.service_status import DockerControlPolicy

    loader = Path("mods/Example/loader.js")
    (case.root / loader).parent.mkdir(parents=True)
    (case.root / loader).write_text("module.exports = {};")
    policy = DockerControlPolicy.MANAGED
    result = apply_docker_mod_override(case.root, ("Example",), policy=policy)
    finalize_docker_mod_override(result, policy=policy)
    original = docker_mod_override_path(case.root).read_bytes()
    target = Path(case.run()["evejs_root"])
    assert docker_mod_override_path(case.root).read_bytes() == original
    assert docker_mod_override_path(target).read_bytes() != original
    assert batch._check_loaders(world(target)) == ("Example",)
    baseline = docker.mounted_identity(target)
    (target / loader).write_text("throw Error()")
    assert docker.mounted_identity(target) != baseline
    assert (case.root / loader).read_text() == "module.exports = {};"


def test_reject_unapplied_docker_mod_before_extract(case):
    loader = case.root / "mods/Example/loader.js"
    loader.parent.mkdir(parents=True)
    loader.write_text("module.exports = {};")
    with pytest.raises(ValueError, match="Apply the selected Docker mods"):
        case.run()
    assert not case.actions
    case.activate.assert_not_called()
