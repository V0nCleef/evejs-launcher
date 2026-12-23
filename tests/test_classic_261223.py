"""Classic 261223.2 retains the client build but changes the archive and wallet profiles."""
from pathlib import Path
from types import SimpleNamespace
import zipfile

import pytest

from src.core import evejs_update_handoff as handoff
from src.core import mod_preload_review as pre
from src.core import new_playthrough as stock
from src.core import mod_evejs_compatibility as compat


@pytest.mark.parametrize("active", [True, False])
def test_linux_market_source_preflight(tmp_path, monkeypatch, active):
    from src.core import linux_classic_update as update, mod_inventory
    buyer = SimpleNamespace(active=active, id="author.example", api_descriptor=None)
    monkeypatch.setattr(mod_inventory, "load_mod_inventory", lambda path: SimpleNamespace(mods=[buyer]))
    monkeypatch.setattr(pre, "preload_update_warning", lambda mods, version: "")
    def modified(root, key, version):
        assert root == tmp_path and version == "261130.2" and key.endswith((".rs", "Cargo.toml", "Cargo.lock"))
        raise stock.ArchiveRequired("changed")

    monkeypatch.setattr(stock, "_stock", modified)
    if active:
        with pytest.raises(update.LinuxSetupError, match="Disable the mod"):
            update._check_market_mods(tmp_path, "261130.2", "261223.2")
    else:
        update._check_market_mods(tmp_path, "261130.2", "261223.2")
    monkeypatch.setattr(stock, "_stock", lambda *args: b"original")
    update._check_market_mods(tmp_path, "261130.2", "261223.2")


def test_destination_profiles_apply_to_external_loaders(tmp_path, monkeypatch):
    key = "author.example"
    folder = tmp_path / "mods" / key
    folder.mkdir(parents=True)
    (folder / "loader.js.disabled").write_bytes(b"fixture")
    descriptor = SimpleNamespace(id=key, folder=folder, root=tmp_path, activation_strategy="loader_rename")
    mod = SimpleNamespace(active=True, api_descriptor=descriptor, id=key)
    profile = {"loader.js": pre._digest(tmp_path, "mods/author.example/loader.js.disabled")}
    monkeypatch.setitem(pre._GUARDS, key, profile)
    monkeypatch.setitem(pre._LABELS, key, "Example")
    monkeypatch.setitem(pre._REFUSALS, key, ())
    monkeypatch.setitem(pre._TARGET_PROFILES, "next", {key: (profile,)})
    assert not pre.preload_update_warning([mod], "next")
    (folder / "loader.js.disabled").write_bytes(b"changed")
    assert "Example" in pre.preload_update_warning([mod], "next")
    assert not pre.preload_update_warning([mod], "previous")


@pytest.mark.parametrize("loader", ["loader.js", "loader.js.disabled"])
def test_buyers_requires_complete_wallet_profile(tmp_path, monkeypatch, loader):
    root = tmp_path.resolve()
    folder = root / "mods" / "npc-market-buyers"
    folder.mkdir(parents=True)
    (folder / loader).write_bytes(b"fixture")
    desc = SimpleNamespace(root=root, folder=folder, id="npc-market-buyers", activation_strategy="loader_rename")
    values = dict(pre._GUARDS[desc.id])

    def digest(base, relative, **kw):
        if relative.startswith("server/"):
            return "0" * 64
        key = (base / relative).relative_to(folder).as_posix()
        if key == loader:
            key = "loader.js"
        if key not in values:
            raise OSError("missing")
        return values[key]

    monkeypatch.setattr(pre, "_digest", digest)
    monkeypatch.setattr(compat, "installed_evejs_version", lambda root: "261130.2")
    assert pre._inspect_source(desc).reviewed
    mod = SimpleNamespace(active=True, api_descriptor=desc, mod_id=desc.id)
    assert not pre.preload_update_warning([mod], "261130.2")
    assert "NPC Market Buyers" in pre.preload_update_warning([mod], "261223.2")
    mod.active = False
    assert not pre.preload_update_warning([mod], "261223.2")
    mod.active = True
    mod.api_descriptor = None
    assert pre.preload_update_warning([mod], "261223.2")
    mod.api_descriptor = desc
    monkeypatch.setattr(compat, "installed_evejs_version", lambda root: "261223.2")
    assert pre._inspect_source(desc).restriction
    values.update(pre._BUYERS_261223)
    assert pre._inspect_source(desc).reviewed
    assert not pre.preload_update_warning([mod], "261223.2")
    for name in pre._BUYERS_261223:
        original = values.pop(name)
        assert pre._inspect_source(desc).restriction
        values[name] = pre._GUARDS[desc.id][name] if pre._GUARDS[desc.id][name] != original else "f"*64
        assert pre._inspect_source(desc).restriction
        values[name] = original


def test_standalone_zip_stages_bundled_updater(tmp_path, monkeypatch):
    import hashlib
    archive = tmp_path / "EveJS-261223.2.zip"
    files = ("tools/Updater/Update-EvEJS.ps1", "tools/Updater/update-policy.json",
             "tools/Setup/SetupState.ps1", "tools/Setup/DockerDeployment.ps1")
    with zipfile.ZipFile(archive, "w") as package:
        for path in (*files, "compose.yaml", "config/version.json", "server/index.js"):
            package.writestr(path, path)
    monkeypatch.setattr(stock, "DECEMBER_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest())
    stage = tmp_path / "stage"
    stage.mkdir()
    release = handoff.prepare_release(archive, stage)
    assert release.version == "261223.2"
    assert release.server_zip.read_bytes() == archive.read_bytes()
    assert release.compose.read_text() == "compose.yaml"
    assert {f.name: f.read_text() for f in release.updater_directory.iterdir()} == {
        Path(path).name: path for path in files}
    assert not (stage / "server").exists()


def test_standalone_zip_is_pinned_before_staging(tmp_path):
    archive = tmp_path / "EveJS-261223.2.zip"
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("config/version.json", '{"evejsVersion":"261223.2"}')
        package.writestr("tools/Updater/Update-EvEJS.ps1", "unexpected")
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(handoff.UpdateHandoffError):
        handoff.prepare_release(archive, stage)
    assert not list(stage.iterdir())
    with pytest.raises(ValueError):
        stock.release_version(archive)


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("port", [None, 443, 8443])
def test_compose_identity_roundtrip(newline, port):
    import hashlib
    lines = ["name: evejs", "name: evejs-net", "name: evejs-data", "name: evejs-logs"]
    lines += ["image: evejs-local"] * 6
    lines += [key.decode() for key, _ in stock._linux_compose_edits(8443)]
    data = newline.join(lines).encode()
    catalog = {"compose.yaml": (len(data), hashlib.sha256(data).hexdigest())}
    project = "evejs-" + "0" * 32
    result = stock._compose(data, project, cdn_port=port)
    assert stock._original_compose(result, project, catalog) == data
    assert stock._original_compose(result + b"# changed", project, catalog) is None
