"""Exercise ownership boundaries, failure retention and transactional build output."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
from project_runs import Run, digest, lock, owned, prune, remove_owned
from build_managed import build, bundle_name, package


def completed(project, code=0, **kwargs):
    run = Run(project, "test", minimum_free=0, **kwargs)
    (run.payload / "synthetic.db").write_bytes(b"not a played world")
    run.finish(code)
    return run


def test_success_drops_payload_keeps_receipt(tmp_path):
    run = completed(tmp_path)
    assert not run.payload.exists()
    assert json.loads((run.path / "run.json").read_text())["exit_code"] == 0


def test_failed_payloads_are_bounded(tmp_path):
    runs = [completed(tmp_path, 1) for _ in range(4)]
    assert [run.payload.exists() for run in runs] == [False, False, True, True]
    assert all((run.path / "run.json").exists() for run in runs)


def test_success_does_not_evict_current_failures(tmp_path):
    bad = completed(tmp_path, 1)
    completed(tmp_path)
    assert bad.payload.exists()


def test_active_interrupted_pinned_and_unknown_are_protected(tmp_path):
    active = Run(tmp_path, "test", minimum_free=0)
    pinned = completed(tmp_path, keep="paired rollback")
    unknown = active.root / "old-qa"
    unknown.mkdir()
    (unknown / "save.db").write_bytes(b"unique")
    for _ in range(4):
        completed(tmp_path, 1)
    assert active.payload.exists() and pinned.payload.exists()
    assert (unknown / "save.db").read_bytes() == b"unique"


def test_never_close_active_child(tmp_path):
    run = Run(tmp_path, "test", minimum_free=0)
    run.record["children"] = [os.getpid()]
    with pytest.raises(RuntimeError):
        run.finish(0)
    assert run.payload.exists()


def test_low_space_refuses_before_creating_payload(tmp_path):
    with pytest.raises(OSError, match="free"):
        Run(tmp_path, "build", minimum_free=10**30)
    assert not list((tmp_path / ".qa/managed").glob("run-*"))


def test_refuse_parent_and_project_root(tmp_path):
    with pytest.raises(ValueError):
        remove_owned(tmp_path, tmp_path)
    with pytest.raises(ValueError):
        owned(tmp_path, tmp_path.parent / "outside")


def junction(link, donor):
    if os.name == "nt":
        subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                        "New-Item -ItemType Junction -Path $env:RETENTION_LINK -Target $env:RETENTION_DONOR | Out-Null"],
                       env={**os.environ, "RETENTION_LINK": str(link), "RETENTION_DONOR": str(donor)}, check=True)
    else:
        link.symlink_to(donor, target_is_directory=True)


def test_real_junction_is_not_followed(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    donor = tmp_path / "shared"
    donor.mkdir()
    (donor / "must-stay.db").write_bytes(b"real save")
    scratch = project / "scratch"
    scratch.mkdir()
    junction(scratch / "reference", donor)
    (scratch / "disposable").write_bytes(b"junk")
    try:
        with pytest.raises((OSError, ValueError)):
            remove_owned(project, scratch)
        assert not (scratch / "disposable").exists()
        assert (donor / "must-stay.db").read_bytes() == b"real save"
        with pytest.raises(ValueError):
            owned(project, scratch / "reference" / "must-stay.db")
    finally:
        if os.name == "nt":
            (scratch / "reference").rmdir()  # unlink fixture junction only
        else:
            (scratch / "reference").unlink()


def test_lock_does_not_steal_active_or_stale_lease(tmp_path):
    path = tmp_path / "lease"
    with lock(tmp_path, path):
        with pytest.raises(FileExistsError):
            with lock(tmp_path, path):
                pytest.fail("stole lock")
    assert not path.exists()


def fake_builder(project, platform, value=b"first"):
    def invoke(command):
        stage = Path(command[command.index("--distpath") + 1]) / bundle_name(project, platform)
        stage.mkdir(parents=True)
        if platform == "linux":
            exe = "evejs-launcher"
            data = b"\x7fELF"
        else:
            # A stale Authors marker cannot change this edition's executable.
            exe = "EveJS-Launcher-V1.exe"
            data = b"MZ00"
        (stage / exe).write_bytes(data + value)
        (stage / "asset.txt").write_bytes(value)
        return 0
    return invoke


@pytest.mark.parametrize("platform", ["windows", "linux"])
@pytest.mark.parametrize("authors", [False, True])
def test_three_builds_keep_current_and_one_verified_rollback(tmp_path, platform, authors):
    if authors:
        (tmp_path / "PROTOTYPE_VERSION").write_text("0.10.11")
    for value in (b"first", b"second", b"third"):
        assert build(tmp_path, platform, minimum_free=0, invoke=fake_builder(tmp_path, platform, value)) == 0
    catalog = json.loads((tmp_path / "dist" / (".managed-" + platform + ".json")).read_text())
    current = catalog["current"]
    if platform == "windows":
        assert current["bundle"] == "EveJS-Launcher-V1"
    previous = catalog["previous"]
    assert digest(tmp_path / "dist" / current["archive"]) == current["sha256"]
    assert digest(tmp_path / "dist/.previous" / platform / previous["archive"]) == previous["sha256"]
    assert len(list((tmp_path / "dist/.previous" / platform).iterdir())) == 1
    assert (tmp_path / "dist" / current["bundle"] / "asset.txt").read_bytes() == b"third"
    assert not list((tmp_path / ".qa/managed").glob("run-*/payload"))


def test_failed_build_preserves_known_good_package(tmp_path):
    build(tmp_path, "windows", minimum_free=0, invoke=fake_builder(tmp_path, "windows"))
    before = (tmp_path / "dist/.managed-windows.json").read_bytes()
    assert build(tmp_path, "windows", minimum_free=0, invoke=lambda command: 7) == 7
    assert (tmp_path / "dist/.managed-windows.json").read_bytes() == before
    assert len(list((tmp_path / ".qa/managed").glob("run-*/payload"))) == 1


def test_changed_expansion_is_never_discarded(tmp_path):
    build(tmp_path, "windows", minimum_free=0, invoke=fake_builder(tmp_path, "windows"))
    edited = tmp_path / "dist/EveJS-Launcher-V1/asset.txt"
    edited.write_bytes(b"unique change")
    with pytest.raises(ValueError, match="changed"):
        build(tmp_path, "windows", minimum_free=0, invoke=fake_builder(tmp_path, "windows"))
    assert edited.read_bytes() == b"unique change"


def test_unowned_existing_output_not_adopted(tmp_path):
    existing = tmp_path / "dist/EveJS-Launcher-V1"
    existing.mkdir(parents=True)
    (existing / "save.db").write_bytes(b"keep")
    with pytest.raises(ValueError, match="ownership"):
        build(tmp_path, "windows", minimum_free=0, invoke=fake_builder(tmp_path, "windows"))
    assert (existing / "save.db").read_bytes() == b"keep"


def test_changed_archive_is_not_deleted(tmp_path):
    build(tmp_path, "windows", minimum_free=0, invoke=fake_builder(tmp_path, "windows"))
    archive = tmp_path / "dist/EveJS-Launcher-V1.zip"
    archive.write_bytes(b"do not discard")
    with pytest.raises(ValueError, match="changed"):
        build(tmp_path, "windows", minimum_free=0, invoke=fake_builder(tmp_path, "windows"))
    assert archive.read_bytes() == b"do not discard"


def test_completed_child_actual_log_and_cleanup(tmp_path):
    run = Run(tmp_path, "child", minimum_free=0)
    assert run.execute([sys.executable, "-c", "import os; from pathlib import Path; Path(os.environ['TEMP'], 'data').write_text('junk'); print('done')"]) == 0
    run.finish(0)
    assert b"done" in (run.path / "output.log").read_bytes()
    assert not run.payload.exists()


@pytest.mark.parametrize("failure", ["archive-rename", "catalog-write"])
def test_failed_promotion_restores_both_known_good_versions(tmp_path, monkeypatch, failure):
    import build_managed
    for data in (b"first", b"second"):
        build(tmp_path, "windows", minimum_free=0, invoke=fake_builder(tmp_path, "windows", data))
    catalog = tmp_path / "dist/.managed-windows.json"
    before = catalog.read_bytes()
    original_rename = Path.rename
    original_write = build_managed.write_json
    injected = False
    def rename(source, target):
        nonlocal injected
        if not injected and failure == "archive-rename" and source.name.endswith(".zip") and "payload" in source.parts and Path(target).parent == tmp_path / "dist":
            injected = True
            raise OSError("simulated promotion failure")
        return original_rename(source, target)
    def write(path, value):
        if failure == "catalog-write" and path == catalog:
            raise OSError("simulated promotion failure")
        return original_write(path, value)
    monkeypatch.setattr(Path, "rename", rename)
    monkeypatch.setattr(build_managed, "write_json", write)
    with pytest.raises(OSError, match="promotion"):
        build(tmp_path, "windows", minimum_free=0, invoke=fake_builder(tmp_path, "windows", b"third"))
    assert catalog.read_bytes() == before
    record = json.loads(before)
    for key, base in (("current", tmp_path / "dist"), ("previous", tmp_path / "dist/.previous/windows")):
        assert digest(base / record[key]["archive"]) == record[key]["sha256"]
    assert (tmp_path / "dist/EveJS-Launcher-V1/asset.txt").read_bytes() == b"second"


def test_failed_recovery_pins_the_only_known_good_backups(tmp_path, monkeypatch):
    for data in (b"first", b"second"):
        build(tmp_path, "windows", minimum_free=0, invoke=fake_builder(tmp_path, "windows", data))
    rename = Path.rename
    def broken(source, target):
        if source.name.endswith(".zip") and Path(target).parent == tmp_path / "dist":
            raise OSError("disk refuses promotion and recovery")
        return rename(source, target)
    monkeypatch.setattr(Path, "rename", broken)
    with pytest.raises(OSError):
        build(tmp_path, "windows", minimum_free=0, invoke=fake_builder(tmp_path, "windows", b"third"))
    records = [json.loads(path.read_text()) for path in (tmp_path / ".qa/managed").glob("run-*/run.json")]
    pinned = [value for value in records if value.get("keep")]
    assert len(pinned) == 1 and "rollback failed" in pinned[0]["keep"]
    assert (tmp_path / ".qa/managed" / pinned[0]["run"] / "payload/previous-archive").exists()
