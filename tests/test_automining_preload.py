"""The mod version in a manifest cannot establish a reviewed bridge."""
from itertools import product
from types import SimpleNamespace

import pytest

from src.core import mod_preload_review as pre

# Raw file identities checked against the published archives.
OLD = {
    "loader.js": "24fe615e887839594be77833adb92885983aa70e39c07cc42843972ffeb75f0d",
    "helper.js": "9cfd82bc5db0e8e599eea2b1663201fab3a85b7592b0f838fe0719d4329dfc63",
    "lib/miningCompatibility.js": "9c63960d6998a4d651c3899b028024c63456ddcb19e5b4b056a5d807340ca9b7",
    "lib/bridge.js": "5955f75c8399e727425089ba2568d984f17878b4011747a52bb51fb04d928147",
    "lib/controller.js": "3bbd93fee6faf75c8d82e7020d71a1ff1aaaf4f885a1121c9df758d0c7401ba4",
    "lib/loginDelivery.js": "821f69571cc36ab966e3d1556ec12816c5d7aa6a1015f8abe8e0856a572fdd58",
    "lib/loginDeliveryRuntime.js": "82b7bbe8b43121c8f407aeb3eb576dd730fb40d1720028ac26717ad0cf3a21c5",
}
NEW = {
    **OLD,
    "loader.js": "5b5416753fb68431eca4e0d01c136ccb89b048274e785a35b477cc9f0cffd3b2",
    "lib/bridge.js": "ac82bc8586a08a12f104b572a6d79ef2689574acb7c285dbdb996aada267e255",
    "lib/controller.js": "df7260f7ea39f9bcedcfd8210399de5b64c7af5736bd51cf04b1f2df6fb9ec47",
}
LU_GUARD = "26c2e6b781032d261cf3c36f8d3a7173076a545759ff921e7c940457427f2da1"
LU_BUNDLE_32 = (
    "017d709e08f0654113c296fe29a0bc2cd011bcaf5c9887939592b0a3cbd03233",
    "9eb3b98b40e5de5d14d1ca2618b2462aeccc3e0728d46692b76a555b8e1575c5",
)


@pytest.fixture(params=["loader.js", "loader.js.disabled"])
def bridge(tmp_path, monkeypatch, request):
    root = tmp_path.resolve()
    folder = root / "mods" / "AutoMining-1.2.43"
    folder.mkdir(parents=True)
    (folder / request.param).write_bytes(b"fixture")
    desc = SimpleNamespace(root=root, folder=folder, id="automining",
                           version="1.2.46", activation_strategy="loader_rename")
    values = NEW.copy()

    def digest(base, relative, **kw):
        assert base == root
        if relative == "server/src/services/mining/miningRuntime.js":
            return values.get("runtime", "4ccadc09f79398a7d267aadf67aee18293c6addc292a96a6913dd5320c60eb8c")
        key = (base / relative).relative_to(folder).as_posix()
        if key.startswith("loader."):
            assert key == request.param
            key = "loader.js"
        if key not in values:
            raise OSError("unreadable")
        return values[key]

    monkeypatch.setattr(pre, "_digest", digest)
    return desc, values


@pytest.mark.parametrize("runtime", LU_BUNDLE_32)
def test_new_runtime_requires_matching_guard_and_complete_bridge(bridge, runtime, monkeypatch):
    desc, values = bridge
    monkeypatch.setattr("src.core.mod_api_manifest.read_api_manifest", lambda *_: desc)
    desc.version = "1.2.47"  # A version bump alone must never pass.
    values["runtime"] = runtime
    assert pre._inspect_source(desc).conflicts
    values["lib/miningCompatibility.js"] = LU_GUARD
    assert pre._inspect_source(desc).restriction
    desc.display_name = "AutoMining"
    target = "server/src/services/mining/miningRuntime.js"
    desc.preload = SimpleNamespace(package=tuple((k, values[k]) for k in NEW),
                                   profiles=tuple(((target, h),) for h in (*LU_BUNDLE_32, *pre._MINING_INPUTS)))
    result = pre.inspect_preload(desc)
    assert result.reviewed and result.player_bridge and not result.conflicts and not result.restriction
    for key in NEW:
        original = values[key]
        values[key] = OLD[key] if OLD[key] != NEW[key] else "0" * 64
        assert pre._inspect_source(desc).restriction
        values[key] = original
    values["runtime"] = "0" * 64
    assert pre.inspect_preload(desc).restriction
    for reviewed in pre._MINING_INPUTS:
        values["runtime"] = reviewed
        assert not pre.inspect_preload(desc).restriction
    values.update(NEW)
    values["runtime"] = runtime
    assert pre.inspect_preload(desc).conflicts  # old guard cannot opt itself in


def test_reject_cross_release_file_combinations(bridge):
    desc, values = bridge
    for picks in product((False, True), repeat=3):
        for key, new in zip(("loader.js", "lib/bridge.js", "lib/controller.js"), picks):
            values[key] = NEW[key] if new else OLD[key]
        result = pre._inspect_source(desc)
        if all(picks) or not any(picks):
            assert result.reviewed and result.player_bridge
            assert not result.restriction and not result.conflicts
        else:
            assert result.restriction
    values.update(OLD)
    values["lib/controller.js"] = "42c94e3c92cf7f5538145f0b10bafbe1e47ec3363f292bf1156f7650ecf9237a"
    assert pre._inspect_source(desc).player_bridge


@pytest.mark.parametrize("key", list(NEW))
def test_unreadable_or_modified_bridge_input(bridge, key):
    desc, values = bridge
    del values[key]
    assert pre._inspect_source(desc).restriction
    values[key] = "0" * 64
    assert pre._inspect_source(desc).restriction
