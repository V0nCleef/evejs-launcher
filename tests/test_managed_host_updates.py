"""Author-provided managed Docker update scope, ownership and interrupted-update recovery."""
from dataclasses import replace
import hashlib
import json
import shutil
import zipfile

import pytest

from src.core import mod_updates
from src.core.managed_mod_update import PROTOCOL, read_contract
from src.core.local_mod_packages import LocalModPackages
from src.core.mod_lifecycle_lock import ModLifecycleBusyError
from src.core.mod_manifest import scan_mods
from src.core.mod_operations import ModOperationContext
from src.core.mod_update_source import ModRelease, ModUpdateError


@pytest.fixture
def package(tmp_path, monkeypatch):
    monkeypatch.setattr("src.core.host.state_directory", lambda: tmp_path / "private")
    root = tmp_path / "installation"
    folder = root / "mods" / "Historical"
    folder.mkdir(parents=True)
    client = tmp_path / "client"
    client.mkdir()
    manifest = {
        "schemaVersion": 3, "id": "orbit.counter", "displayName": "Orbit", "version": "1.0.0",
        "kind": "loader", "supportedBackends": ["native", "docker"],
        "activation": {"strategy": "loader_rename"}, "restart": "game_server",
        "launcherApi": {
            "version": 1, "minLauncherVersion": "1.0.86", "helper": {"runtime": "node", "path": "helper.js"},
            "capabilities": ["install", "verify", "prepare_profile", "prepare_disable", "prepare_remove", "recover"],
        },
        "updates": {"provider": "github", "repository": "FixtureAuthor/Orbit", "asset": "Orbit-{version}.zip"},
    }
    (folder / "evejs-launcher.mod.json").write_text(json.dumps(manifest))
    (folder / "helper.js").write_text("// fixture")
    (folder / "loader.js").write_text("// stock")
    return scan_mods(root)[0], ModOperationContext(root, client, backend="docker", docker_control_policy="managed")


def replacement(mod, tmp_path, *, helper=b"// fixture"):
    archive = tmp_path / "candidate.zip"
    manifest = json.loads((mod.path / "evejs-launcher.mod.json").read_bytes())
    manifest["version"] = "1.0.1"
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("Orbit/evejs-launcher.mod.json", json.dumps(manifest))
        package.writestr("Orbit/helper.js", helper)
        package.writestr("Orbit/loader.js.disabled", "// replacement")
    offer = ModRelease(mod.api_descriptor.updates, "1.0.1", "v1.0.1", "", "", "",
                       archive.stat().st_size, "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest(),
                       mod_id="orbit.counter", metadata_verified=True)
    original = mod_updates.package_fingerprint(mod.path, LocalModPackages(mod.path.parent.parent))
    declaration = dict(protocol=PROTOCOL, id=mod.id, fromVersion=mod.version, version=offer.version,
                       fromPackageFingerprint=original, zipSHA256=offer.digest[7:], helperEntry="helper.js",
                       helperFiles={"helper.js": hashlib.sha256((mod.path/"helper.js").read_bytes()).hexdigest()})
    return replace(offer, managed_host=read_contract(json.dumps(declaration), offer, mod.version)), (
        lambda release, destination: shutil.copyfile(archive, destination))


def test_eligibility_requires_matching_author_contract(package, tmp_path):
    mod, _ = package
    spec = mod.api_descriptor
    offer, _ = replacement(mod, tmp_path)
    assert mod_updates.supports_docker_package_update(spec, offer)
    assert not mod_updates.supports_docker_package_update(spec)
    assert not mod_updates.supports_docker_package_update(spec, replace(offer, metadata_verified=False))
    for other in (
        replace(spec, id="another.loader"),
        replace(spec, docker=object()),
        replace(spec, launcher_api=replace(spec.launcher_api, capabilities=("verify",))),
        replace(spec, launcher_api=replace(spec.launcher_api, helper=replace(spec.launcher_api.helper, path=spec.folder/"other.js"))),
    ):
        assert not mod_updates.supports_docker_package_update(other, offer)


def test_changed_host_helper_is_refused_before_cleanup(package, tmp_path, monkeypatch):
    mod, operation = package
    offer, downloader = replacement(mod, tmp_path, helper=b"// different helper")
    monkeypatch.setattr(mod_updates, "_offline_docker_update_identity", lambda _, **options: "b"*64)
    with pytest.raises(ModUpdateError, match="helper input changed"):
        mod_updates.install_release(mod, offer, operation, guard=lambda: None, downloader=downloader,
                                    approved_host_release=mod_updates.review_host_update(mod, offer, operation))
    assert scan_mods(operation.evejs_root)[0].active
    assert not mod_updates.pending_updates(operation.evejs_root)


def test_concurrent_recovery_cannot_acquire_the_update_lease(package):
    _, operation = package
    with mod_updates._update_lease(operation.evejs_root):
        with pytest.raises(ModLifecycleBusyError), mod_updates._update_lease(operation.evejs_root):
            pytest.fail("both transactions acquired the same lease")


def test_original_client_replaced_at_the_same_path_is_refused(package):
    _, operation = package
    check = mod_updates._guard_physical_client(lambda: None, operation, mod_updates._directory_identity(operation.client_root))
    check()
    operation.client_root.rename(operation.client_root.with_name("original-client"))
    operation.client_root.mkdir()
    with pytest.raises(ModUpdateError, match="original physical EVE client"):
        check()


def prepared(mod, operation, schema):
    packages = LocalModPackages(operation.evejs_root)
    original = packages.adopt(mod)
    folder = packages.root / mod_updates.UPDATE_ROOT / ("a"*32)
    folder.mkdir(parents=True)
    journal = folder / "update.json"
    data = dict(schemaVersion=schema, phase="prepared", target=original.relative_path,
                modId=mod.id, packageKind="loader", oldVersion=mod.version, newVersion="1.0.1",
                enabled=True, recordId=original.record_id, oldFingerprint="", dockerTargetIdentity="b"*64)
    if schema == 5:
        data.update(hostOriginal=mod_updates.package_fingerprint(mod.path, packages), hostCandidate="c"*64,
                    hostClientIdentity=mod_updates._directory_identity(operation.client_root), hostProtocol=PROTOCOL,
                    hostApprovedArchive="a"*64, hostRepository=mod.api_descriptor.updates.repository,
                    hostRootIdentity=mod_updates._directory_identity(operation.evejs_root))
        mod_updates._write_grant(journal, data)
    mod_updates._save(journal, data)
    return journal


@pytest.mark.parametrize("change", ["schema", "content", "project", "client", "approval", "target", "offer"])
def test_recovery_preserves_evidence_when_authority_or_bytes_change(package, monkeypatch, change):
    mod, operation = package
    journal = prepared(mod, operation, 3 if change == "schema" else 5)
    if change == "approval":
        mod_updates._grant_path(journal).unlink()
    if change in {"target", "offer"}:
        data = json.loads(journal.read_bytes())
        if change == "target":
            data["target"] = "mods/Other"
        else:
            data["hostApprovedArchive"] = "e"*64
        mod_updates._save(journal, data)
    before = journal.read_bytes()
    if change == "content":
        (mod.path / "helper.js").write_text("// locally changed")
    elif change == "client":
        operation = replace(operation, client_root=operation.client_root.parent)
    monkeypatch.setattr(mod_updates, "_offline_docker_update_identity",
                        lambda _, **options: ("d" if change == "project" else "b")*64)
    with pytest.raises(ModUpdateError):
        mod_updates.recover_update(journal, operation, guard=lambda: None)
    assert journal.read_bytes() == before
    assert scan_mods(operation.evejs_root)[0].active


def test_recover_interruption_after_original_cleanup(package, monkeypatch):
    mod, operation = package
    journal = prepared(mod, operation, 5)
    (mod.path / "loader.js").rename(mod.path / "loader.js.disabled")
    monkeypatch.setattr(mod_updates, "_offline_docker_update_identity", lambda _, **options: "b"*64)
    calls = []
    def enable(restored, enabled, captured):
        assert restored.id == mod.id and restored.version == mod.version and captured.before_host_helper is not None and enabled
        calls.append("install")
        (restored.path / "loader.js.disabled").rename(restored.path / "loader.js")
    def verify(descriptor, action, context, *, backend):
        from types import SimpleNamespace
        assert action == "verify" and backend == "docker" and context.client_root == operation.client_root
        calls.append(action)
        return SimpleNamespace(require_ready=lambda: SimpleNamespace(contributions=(), environment={}, arguments=(),
            restart_required=(), client_preparation=None, receipt=None))
    monkeypatch.setattr(mod_updates, "change_mod_state", enable)
    monkeypatch.setattr("src.core.mod_api_runtime.run_mod_helper_locked", verify)
    mod_updates.recover_update(journal, operation, guard=lambda: None)
    assert calls == ["install", "verify"]
    assert json.loads(journal.read_bytes())["phase"] == "rolled_back"
    assert scan_mods(operation.evejs_root)[0].active

@pytest.mark.parametrize("change", ["consent", "original", "target", "project", "staging", "state", "connect_only"])
def test_worker_rechecks_scoped_approval_before_cleanup(package, tmp_path, monkeypatch, change):
    mod, ctx = package
    offer, download = replacement(mod, tmp_path)
    monkeypatch.setattr(mod_updates, "_offline_docker_update_identity", lambda _, **options: "b"*64)
    review = mod_updates.review_host_update(mod, offer, ctx)
    if change == "connect_only":
        ctx = replace(ctx, docker_control_policy="connect_only")
    if change == "consent":
        review = None
    if change == "original":
        (mod.path / "loader.js").write_text("different")
    if change == "target":
        ctx = replace(ctx, client_root=ctx.client_root.parent)
    if change == "project":
        monkeypatch.setattr(mod_updates, "_offline_docker_update_identity", lambda _, **options: "c"*64)
    if change == "state":
        (mod.path / "loader.js").rename(mod.path / "loader.js.disabled")
    if change == "staging":
        copy = LocalModPackages._copy_package
        def stage(packages, preview, path):
            copy(packages, preview, path)
            (path / "loader.js.disabled").write_text("different")
        monkeypatch.setattr(LocalModPackages, "_copy_package", stage)
    with pytest.raises(ModUpdateError):
        mod_updates.install_release(mod, offer, ctx, guard=lambda: None, downloader=download, approved_host_release=review)
    assert not mod_updates.pending_updates(ctx.evejs_root)
    assert scan_mods(ctx.evejs_root)[0].version == mod.version

@pytest.mark.parametrize("change", ["valid", "native", "other_tag", "other_repo", "missing_digest",
                                    "corrupt_manifest", "missing_input", "different_old_version",
                                    "unpublished", "ambiguous", "unverified_metadata"])
def test_scoped_github_discovery(package, tmp_path, change):
    import io
    from src.core.mod_update_source import check_update
    mod, ctx = package
    offer, _ = replacement(mod, tmp_path)
    base = "https://github.com/" + offer.source.repository + "/releases/"
    download = base + "download/" + offer.tag + "/"
    metadata = dict(schemaVersion=1, id=mod.id, version=offer.version, asset="Orbit-1.0.1.zip")
    contract = dict(protocol=PROTOCOL, id=mod.id, fromVersion=mod.version, version=offer.version,
                    fromPackageFingerprint=offer.managed_host.original, zipSHA256=offer.managed_host.archive,
                    helperEntry="helper.js", helperFiles=dict(offer.managed_host.helper_files))
    if change == "different_old_version":
        contract["fromVersion"] = "0.9.9"
    if change == "missing_input":
        contract["helperFiles"] = {}
    files = {"Orbit-1.0.1.zip": (tmp_path/"candidate.zip").read_bytes(),
             "Orbit-1.0.1.update.json": json.dumps(metadata).encode(),
             "Orbit-1.0.1.managed-update.json": json.dumps(contract).encode()}
    assets = [dict(name=name, state="uploaded", size=len(raw),
                   digest="sha256:"+hashlib.sha256(raw).hexdigest(), browser_download_url=download+name)
              for name, raw in files.items()]
    if change == "other_tag":
        assets[-1]["browser_download_url"] = download.replace(offer.tag, "v9.0.0") + assets[-1]["name"]
    if change == "other_repo":
        assets[-1]["browser_download_url"] = download.replace(offer.source.repository, "Other/Repo") + assets[-1]["name"]
    if change == "unverified_metadata":
        assets[1].pop("digest")
    if change == "missing_digest":
        assets[-1].pop("digest")
    if change == "corrupt_manifest":
        assets[-1]["digest"] = "sha256:" + "0"*64
    if change == "ambiguous":
        assets.append(assets[-1].copy())
    entry = dict(draft=change == "unpublished", prerelease=False, html_url=base+"tag/"+offer.tag,
                 tag_name=offer.tag, assets=assets)
    requests = []
    def open_fixture(url):
        requests.append(url)
        if url.startswith("https://api.github.com/"):
            return io.BytesIO(json.dumps([entry]).encode())
        assert url.startswith(download)
        return io.BytesIO(files[url.removeprefix(download)])
    found = check_update(offer.source, mod.version, expected_mod_id=mod.id, opener=open_fixture,
                         managed_host=change != "native")
    if change == "unpublished":
        assert found is None
    else:
        assert found is not None
        assert (found.managed_host is not None) == (change == "valid")
    if change == "native":
        assert all(".managed-update.json" not in url for url in requests)


def test_partial_original_cleanup_uses_verified_original_recovery(package, monkeypatch):
    from types import SimpleNamespace
    from src.core.mod_api_runtime import ModApiRuntimeError
    mod, ctx = package
    journal = prepared(mod, ctx, 5)
    data = json.loads(journal.read_bytes())
    data["phase"] = "disabling"
    mod_updates._save(journal, data)
    monkeypatch.setattr(mod_updates, "_offline_docker_update_identity", lambda _, **options: "b"*64)
    calls = []
    def verify(current, packages, operation, expected, enabled):
        operation.before_host_helper(current)
        calls.append("verify")
        if len(calls) == 1:
            raise ModApiRuntimeError("Interrupted original cleanup")
    def recover(current, action, operation):
        operation.before_host_helper(current)
        assert current.version == mod.version and action == "recover"
        calls.append(action)
        return SimpleNamespace(require_ready=lambda: None)
    monkeypatch.setattr(mod_updates, "_verify_host_package_locked", verify)
    monkeypatch.setattr("src.core.mod_operations._helper_locked", recover)
    mod_updates.recover_update(journal, ctx, guard=lambda: None)
    assert calls == ["verify", "recover", "verify"]
    assert json.loads(journal.read_bytes())["phase"] == "rolled_back"
    assert not mod_updates._grant_path(journal).exists()


def test_author_generator_reproduces_approved_tree_for_active_stock(tmp_path):
    import importlib.util
    from pathlib import Path
    from src.core.managed_mod_update import approved_tree_fingerprint
    repository = Path(__file__).resolve().parents[1]
    path = repository / "examples/tools/build_managed_update.py"
    spec = importlib.util.spec_from_file_location("author_generator", path)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    example = repository / "examples/mods/orbit-counter"
    packages = LocalModPackages(tmp_path)
    root = tmp_path / "mods" / "Historical"
    shutil.copytree(example, root)
    (root / "loader.js.disabled").rename(root / "loader.js")
    archives = []
    for version in ("1.0.0", "1.0.1"):
        archive = tmp_path / f"Orbit-{version}.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            for file in example.iterdir():
                data = file.read_bytes()
                if file.name == "evejs-launcher.mod.json":
                    manifest = json.loads(data)
                    manifest["version"] = version
                    if version == "1.0.1":
                        data = json.dumps(manifest).encode()
                bundle.writestr("Orbit/" + file.name, data)
        archives.append(archive)
    offer = json.loads(generator.build(*archives, ["counter-format.json"]).read_bytes())
    original, candidate = archives
    assert offer["fromPackageFingerprint"] == mod_updates.package_fingerprint(root, packages)
    preview = packages.inspect(original)
    assert offer["fromPackageFingerprint"] == approved_tree_fingerprint(
        original, preview, packages.limits, hashlib.sha256(original.read_bytes()).hexdigest())
    assert offer["zipSHA256"] == hashlib.sha256(candidate.read_bytes()).hexdigest()
    assert set(offer["helperFiles"]) == {"orbit-helper.cjs", "counter-format.json"}
