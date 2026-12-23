"""Exercise an unrelated author's loader through both startup paths."""
import hashlib
import json
import os
from types import SimpleNamespace

import pytest

from src.core.mod_manifest import scan_mods
from src.core.mod_api_manifest import ModApiManifestError, read_api_manifest
from src.core import mod_preload_review as pre

A = "server/src/services/example.js"
B = "server/src/network/other.js"


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def package(tmp_path):
    root = tmp_path.resolve()
    folder = root / "mods" / "Example"
    folder.mkdir(parents=True)
    (folder / "loader.js").write_bytes(b"// example")
    for path in (A, B):
        (root / path).parent.mkdir(parents=True)
        (root / path).write_bytes(b"first")
    doc = dict(schemaVersion=3, id="example", displayName="Example", version="1.0.0",
               kind="loader", activation={"strategy": "loader_rename"}, restart="game_server",
               compatibility={"preload": dict(schemaVersion=1, package={"loader.js": sha(b"// example")},
                   profiles=[{A: sha(body), B: sha(body)} for body in (b"first", b"second")])})
    (folder / "evejs-launcher.mod.json").write_text(json.dumps(doc))
    return root, folder, doc


@pytest.mark.parametrize("backend", ["native", "docker"])
def test_author_controls_profiles_without_launcher_change(package, backend):
    root, folder, doc = package
    def start():
        if backend == "native":
            pre.require_native(scan_mods(root))
        else:
            pre.capture_docker_check(SimpleNamespace(project_directory=root))(None, None)
    start()
    (root / A).write_bytes(b"second")
    with pytest.raises(ValueError, match="combination"):
        start()
    (root / B).write_bytes(b"second")
    start()
    (root / A).write_bytes(b"third")
    with pytest.raises(ValueError, match="combination"):
        start()
    doc["version"] = "1.0.1"
    doc["compatibility"]["preload"]["profiles"].append({A: sha(b"third"), B: sha(b"second")})
    (folder / "evejs-launcher.mod.json").write_text(json.dumps(doc))
    start()
    (folder / "loader.js").write_bytes(b"// changed")
    with pytest.raises(ValueError, match="package files"):
        start()
    (folder / "loader.js").write_bytes(b"// example")
    (root / A).unlink()
    with pytest.raises(ValueError, match="example.js"):
        start()


@pytest.mark.parametrize("path", ["../secret.js", "server/src/../../secret.js", "server/src/x:ads.js",
                                  "server/src/.hidden.js", "server/src/config.json", "/server/src/a.js",
                                  "server/src/CON.js", "server/src/../../_local/test.js", "mods/user.js"])
def test_unsafe_input(package, path):
    root, folder, doc = package
    doc["compatibility"]["preload"]["profiles"] = [{path: sha(b"x")}]
    with pytest.raises(ModApiManifestError):
        read_api_manifest(root, folder, doc)


@pytest.mark.parametrize("change", [
    {"schemaVersion": True}, {"extra": True}, {"package": {}}, {"package": {"loader.js": "xyz"}},
    {"profiles": []}, {"profiles": [{A: sha(b"x")}, {B: sha(b"y")}]},
    {"profiles": [{A: sha(b"x")}] * 2}, {"profiles": [{A: sha(b"x"), A.upper(): sha(b"y")}]},
    {"profiles": [{A: sha(str(n).encode())} for n in range(65)]},
])
def test_bad_profiles(package, change):
    root, folder, doc = package
    doc["compatibility"]["preload"].update(change)
    with pytest.raises(ModApiManifestError):
        read_api_manifest(root, folder, doc)


def test_disabled_and_changed_during_docker_start(package):
    root, folder, doc = package
    check = pre.capture_docker_check(SimpleNamespace(project_directory=root))
    (folder / "loader.js").rename(folder / "loader.js.disabled")
    with pytest.raises(ValueError, match="selection changed"):
        check(None, None)
    desc = read_api_manifest(root, folder)
    pre.require_candidate(desc)
    (root / A).write_bytes(b"unlisted")
    with pytest.raises(ValueError, match="combination"):
        pre.require_candidate(desc)
    pre.require_safe_action(desc, "prepare_disable")
    pre.require_safe_action(desc, "recover")
    pre.require_native(scan_mods(root))


def test_author_tool_matches_the_launcher_and_rechecks_inputs(package):
    from examples.tools.build_preload_profile import build
    root, folder, doc = package
    result = build(folder, [root, root], [], [A, B])
    assert result["profiles"] == doc["compatibility"]["preload"]["profiles"][:1]
    doc["compatibility"]["preload"] = result
    manifest = folder / "evejs-launcher.mod.json"
    manifest.write_text(json.dumps(doc))
    selected = read_api_manifest(root, folder)
    pre.require_candidate(selected)
    doc["version"] = "1.0.2"
    manifest.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="package files"):
        pre.require_candidate(selected)
    os.link(root / A, root / "second.js")
    with pytest.raises(ValueError, match="could not check"):
        pre.require_candidate(read_api_manifest(root, folder))
    with pytest.raises(ValueError, match="regular file"):
        build(folder, [root], [], [A])


def test_author_declaring_the_old_guard_cannot_bypass_wallet_policy(package):
    root, folder, doc = package
    doc["id"] = "npc-market-buyers"
    (folder / "evejs-launcher.mod.json").write_text(json.dumps(doc))
    assert pre.inspect_preload(read_api_manifest(root, folder), selected_lu=True).restriction == pre._CLASSIC_ONLY
