"""Dedicated Linux LU client preparation uses the release's pinned data only."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import threading
from types import SimpleNamespace

import pytest

from src.core import client_copy as copy, linux_client_files as profiles, linux_client, linux_cdn
from src.core import lu_linux_client, lu_linux_native, lu_docker, lu_inputs, lu_setup_pair, lu_client_guard
from src.core import evejs_compatibility
from src.core.linux_installation import LinuxInstallation, LinuxSetupError


def sha(data):
    return hashlib.sha256(data).hexdigest()


RAW = bytes(550)
# Synthetic fixture with the expected metadata and a single recipe-provided byte.
PREPARED = b"A" + bytes(423) + bytes.fromhex("37dcb800") + bytes(84)


@pytest.fixture(params=["linux_native", "docker"])
def stage(request, tmp_path, monkeypatch):
    backend = request.param
    src = tmp_path / "source"
    dest = tmp_path / "new"
    dest.mkdir()
    client = src / "tq"
    binaries = client / "bin64"
    binaries.mkdir(parents=True)
    (src / "ResFiles").mkdir()
    (src / "ResFiles" / "asset").write_bytes(b"shared")
    (src / "index_tranquility.txt").write_bytes(b"index")
    (client / "manifest.dat").write_bytes(b"manifest")
    (src / "config").mkdir()
    (src / "config/version.json").write_text('{"evejsVersion":"261130.2"}')
    (src / "server").mkdir()
    (src / "server/index.js").write_text("")
    recipes = src / "tools/ClientSETUP"
    recipes.mkdir(parents=True)
    source = {profiles.BLUE: RAW, profiles.SDK: b"local SDK", profiles.EXE: b"local EXE"}
    for name, data in source.items():
        (binaries / name).write_bytes(data)
        prepared = PREPARED if name == profiles.BLUE else data
        monkeypatch.setitem(profiles._PREPARED_FILES, name, (len(prepared), sha(prepared)))

    def recipe(name, target):
        data = source[target]
        identity = dict(filename=target, sha256=sha(data), size=len(data))
        text = json.dumps(dict(source=identity, patches=[dict(offset=0, afterHex="41")])) + "\n"
        (recipes / name).write_bytes(text.replace("\n", "\r\n").encode())
        return sha(text.encode())

    monkeypatch.setitem(profiles._APPROVED, 3724492, tuple(
        recipe(name, target) for name, target in zip(profiles.RECIPES, (profiles.SDK, profiles.SDK, profiles.EXE))))
    monkeypatch.setattr(profiles, "_BLUE_3724492", recipe(profiles.BLUE_RECIPE, profiles.BLUE))
    if os.name == "nt":
        monkeypatch.setattr(profiles, "_stopped", lambda tq: None)
    monkeypatch.setattr(copy, "IS_LINUX", True)
    monkeypatch.setattr(copy, "INDEX_3724492", sha(b"index"))
    monkeypatch.setattr(copy, "MANIFEST_3724492", sha(b"manifest"))
    monkeypatch.setattr(copy, "SUPPORT_3724492", {})
    monkeypatch.setattr(copy, "_manifest_files", lambda _: [("bin64/" + k, sha(v)) for k, v in source.items()])
    monkeypatch.setattr(copy, "_validate_client_resource_cache_contents", lambda _: None)
    monkeypatch.setattr(copy, "_client_tool", lambda *args: None)
    monkeypatch.setattr(copy, "trust_copied_client", lambda *args: None)
    monkeypatch.setattr(lu_client_guard, "check_client", lambda *args: None)
    monkeypatch.setattr(lu_setup_pair, "require_pair", lambda *args: True)
    monkeypatch.setattr(lu_setup_pair, "generated_inputs", lambda _: None)
    setup = LinuxInstallation(src, client, src, src, src, src, src, "261130.2", 3724492, 443, "standard-linux")
    monkeypatch.setattr(lu_linux_client, "plan", lambda *args: (setup, dest))
    monkeypatch.setattr(LinuxInstallation, "load", lambda folder: replace(
        setup, root=Path(folder), client=Path(folder) / "tq", cache=Path(folder)))
    monkeypatch.setattr(LinuxInstallation, "server_environment", lambda _: {"PATH": ""})
    monkeypatch.setattr(linux_client, "require_client_trust", lambda _: None)
    monkeypatch.setattr(linux_client, "_CHECKED", {})
    monkeypatch.setattr(lu_linux_native, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(lu_linux_native, "shutil", SimpleNamespace(which=lambda *a, **k: True))
    monkeypatch.setattr(lu_linux_native, "_node", lambda *a: None)
    monkeypatch.setattr(lu_linux_native, "inspect_installation", lambda _: SimpleNamespace(kind="stock"))
    monkeypatch.setattr(lu_linux_native, "inspect_path", lambda *a: None)
    monkeypatch.setattr(evejs_compatibility, "require_completed_evejs_setup", lambda _: None)
    monkeypatch.setattr(lu_docker, "IS_LINUX", True)
    from src.core import lu_settings_import
    monkeypatch.setattr(lu_settings_import, "normal_config_directory", lambda: tmp_path / "registry")
    (client / "start.ini").touch()

    artifacts = []
    cancel = threading.Event()

    def prepare():
        return lu_linux_client.prepare(lu_inputs.InstallationInputs(client_path=str(client)), backend,
                                       tmp_path / "world", src, lambda _: None, cancel, artifacts.append)

    def verify(classic=client):
        check = lu_docker.docker_client if backend == "docker" else lu_linux_native._donor
        inputs = lu_inputs.InstallationInputs(client_path=str(dest), regular_evejs_clients=((str(classic), ""),))
        check(inputs)
        with pytest.raises(ValueError, match="regular EveJS"):
            check(replace(inputs, client_path=str(classic.parent)))

    yield SimpleNamespace(root=tmp_path, source=src, dest=dest, setup=setup, prepare=prepare, verify=verify,
                          blue=binaries / profiles.BLUE, result=dest / "tq/bin64" / profiles.BLUE,
                          recipe=recipes / profiles.BLUE_RECIPE, artifacts=artifacts, cancel=cancel)
    for artifact in reversed(artifacts):
        artifact.remove()
    assert not list(dest.iterdir())
    assert (src / "ResFiles/asset").read_bytes() == b"shared"
    assert not list(tmp_path.glob(".lu-client-*"))


@pytest.mark.parametrize("version", ["261130.2", "261223.2"])
def test_raw_copy_then_existing_client_recheck_and_rollback(stage, version):
    (stage.source / "config/version.json").write_text(json.dumps({"evejsVersion": version}))
    assert stage.prepare().client_path == str(stage.dest)
    assert f"EVEJS_VERSION={version}" in (stage.dest / ".evejs-linux.conf").read_text().splitlines()
    assert json.loads((stage.dest / "config/version.json").read_bytes())["evejsVersion"] == version
    assert stage.blue.read_bytes() == RAW
    assert stage.result.read_bytes() == PREPARED
    assert not stage.result.samefile(stage.blue)
    stage.verify()
    artifact = stage.artifacts.pop()
    artifact.remove()
    assert not list(stage.dest.iterdir())


def test_reject_conflicting_linux_release_before_copy(stage):
    (stage.source / "package.json").write_text('{"version":"261223.2"}')
    with pytest.raises(ValueError, match="metadata is inconsistent"):
        stage.prepare()
    assert not list(stage.dest.iterdir())
    assert not stage.artifacts


@pytest.mark.parametrize("prepared", [False, True])
def test_classic_donor_is_read_only(stage, prepared):
    if prepared:
        stage.blue.write_bytes(PREPARED)
        stage.recipe.unlink()  # A previous copy retained only the verified result.
    before = stage.blue.read_bytes()
    source = copy.CopySource("Classic", stage.setup.client, str(stage.source))
    copy.create_client_copy(source, stage.dest, for_lu=True, on_created=stage.artifacts.append)
    stage.verify()
    assert stage.result.read_bytes() == PREPARED
    assert stage.blue.read_bytes() == before


def test_new_classic_copy_can_later_supply_lu(stage):
    classic = stage.root / "classic"
    donor = copy.CopySource("Extracted EVE", stage.setup.client)
    tq = copy.create_client_copy(donor, classic, for_lu=False, raw_setup=stage.setup,
                                 on_created=stage.artifacts.append)
    assert (tq / "bin64/blue.dll").read_bytes() == PREPARED
    assert stage.blue.read_bytes() == RAW
    separate = copy.CopySource("Classic", tq, str(classic))
    copy.create_client_copy(separate, stage.dest, for_lu=True, on_created=stage.artifacts.append)
    stage.verify(tq)
    assert stage.result.read_bytes() == PREPARED
    assert (tq / "bin64/blue.dll").read_bytes() == PREPARED
    assert stage.blue.read_bytes() == RAW


@pytest.mark.parametrize("fault", ["missing", "changed"])
def test_classic_copy_requires_reviewed_client_setup(stage, fault):
    if fault == "missing":
        stage.recipe.unlink()
    else:
        stage.recipe.write_bytes(stage.recipe.read_bytes() + b" ")
    target = stage.root / "classic"
    with pytest.raises(LinuxSetupError, match="blue"):
        copy.create_client_copy(copy.CopySource("EVE", stage.setup.client), target,
                                for_lu=False, raw_setup=stage.setup,
                                on_created=stage.artifacts.append)
    assert not target.exists() and not stage.artifacts
    assert stage.blue.read_bytes() == RAW


def test_prepared_donor_with_changed_recipe_is_rejected(stage):
    stage.blue.write_bytes(PREPARED)
    stage.recipe.write_bytes(stage.recipe.read_bytes() + b" ")
    with pytest.raises(LinuxSetupError, match="blue_patch_recipe"):
        stage.prepare()
    assert stage.blue.read_bytes() == PREPARED


@pytest.mark.parametrize("fault", ["input", "recipe", "missing", "output", "cancel", "late"])
def test_failed_preparation_does_not_publish_or_change_source(stage, fault, monkeypatch):
    if fault == "input":
        stage.blue.with_suffix(".dll.original").write_bytes(RAW)
        stage.blue.write_bytes(b"?" + RAW[1:])
    elif fault == "recipe":
        stage.recipe.write_bytes(stage.recipe.read_bytes() + b" ")
    elif fault == "missing":
        stage.recipe.unlink()
    elif fault == "output":
        monkeypatch.setitem(profiles._PREPARED_FILES, profiles.BLUE, (512, "0" * 64))
    else:
        write = linux_cdn._atomic

        def interrupt(path, data, mode):
            write(path, data, mode)
            if path.name == profiles.BLUE:
                if fault == "cancel":
                    stage.cancel.set()
                else:
                    path.write_bytes(b"changed")

        monkeypatch.setattr(linux_cdn, "_atomic", interrupt)
    before = stage.blue.read_bytes()
    with pytest.raises(ValueError, match="blue|cancelled"):
        stage.prepare()
    assert stage.blue.read_bytes() == before
    assert not stage.artifacts and not list(stage.dest.iterdir())


def test_existing_unprepared_client_is_not_modified(stage):
    stage.result.parent.mkdir(parents=True)
    stage.result.write_bytes(RAW)
    with pytest.raises(LinuxSetupError, match="blue.dll"):
        stage.verify()
    assert stage.result.read_bytes() == RAW
    stage.result.unlink()
    stage.result.parent.rmdir()
    stage.result.parent.parent.rmdir()


def test_cdn_transaction_ignores_blue_and_lu_copy_rejects_installed_path(stage):
    profiles.prepare(stage.source, stage.setup.client, 3724492, 443)
    with pytest.raises(LinuxSetupError, match="dedicated"):
        profiles.prepare(stage.source, stage.setup.client, 3724492, 443, lu_copy=True)
    assert stage.blue.read_bytes() == RAW


def test_staged_hardlink_cannot_change_donor(stage):
    stage.result.parent.mkdir(parents=True)
    stage.result.hardlink_to(stage.blue)
    try:
        recipe = json.loads(stage.recipe.read_bytes())
        with pytest.raises(LinuxSetupError, match="separate"):
            profiles._profile(stage.result, recipe, None, 443)
        assert stage.blue.read_bytes() == RAW
    finally:
        stage.result.unlink()
        stage.result.parent.rmdir()
        stage.result.parent.parent.rmdir()

