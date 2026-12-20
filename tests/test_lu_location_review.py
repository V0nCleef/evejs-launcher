"""Native and Docker data review and actionable Native startup errors."""
from pathlib import Path
import sys
import pytest

from src.core import data_locations as locations
from src.core import lu_playthrough_gate as gate

CONFIG = Path("externalservices/market-server/config/market-server.local.toml")
BOOK = Path("externalservices/market-server/data/generated/market.sqlite")


def setup_tree(tmp_path):
    app = tmp_path / "EveJS-LU"
    root = app / "server"
    path = root / CONFIG
    path.parent.mkdir(parents=True)
    path.write_text('[storage]\ndatabase_path = "data/generated/market.sqlite"\n')
    roots = locations.Roots(app, tmp_path/"config", tmp_path/"state", tmp_path/"cache")
    cfg = dict(_portable_review=True, evejs_root=str(root),
               client_path=str(app/"client"), runtime_backend="native")
    return roots, cfg, root


def test_nested_portable_market_is_visible_and_protected(tmp_path):
    roots, cfg, root = setup_tree(tmp_path)
    for f in (root / BOOK, root / gate._GAME):
        f.parent.mkdir(parents=True)
        f.touch()
    rows = locations.inventory(roots, cfg).rows
    assert all(r.scope == "protected" for r in rows)
    assert any(r.path == str(root / BOOK) and r.status == "unverified" for r in rows)
    assert not any(r.kind == "market" and not r.path for r in rows)
    assert (root / BOOK).stat().st_size == 0


@pytest.mark.parametrize('case', ['client-overlap', 'other-world', 'uninstall', 'docker'])
def test_preserve_other_isolation_boundaries(tmp_path, monkeypatch, case):
    roots, cfg, root = setup_tree(tmp_path)
    if case == 'client-overlap':
        cfg['client_path'] = str(root / "client")
    elif case == 'other-world':
        cfg['installation_profiles'] = [
            dict(id='one', name='One', settings=cfg.copy()),
            dict(id='two', name='Two', settings=dict(cfg, evejs_root=str(root / 'other')))]
    elif case == 'uninstall':
        cfg['_portable_review'] = False
    else:
        cfg['runtime_backend'] = 'docker_compose'
    monkeypatch.setattr(locations, '_market', lambda *_: pytest.fail('must not inspect config'))
    rows = locations.inventory(roots, cfg).rows
    assert all(row.scope == 'protected' for row in rows)
    assert any(row.kind == ('volume' if case == 'docker' else 'market') and not row.path for row in rows)


@pytest.mark.parametrize('case', ['missing-config', 'bad-config', 'missing-market', 'custom'])
def test_start_failure_identifies_stage_without_private_paths(tmp_path, case, caplog):
    _, _, root = setup_tree(tmp_path)
    config = root / CONFIG
    expected = CONFIG.as_posix()
    if case == "missing-config":
        config.unlink()
    elif case == "bad-config":
        config.write_text('[storage\n')
    elif case == "custom":
        config.write_text('[storage]\ndatabase_path="sensitive-folder/market.sqlite"\n')
        expected = "database_path"
    else:
        expected = BOOK.as_posix()
    (root / gate._GAME).parent.mkdir(parents=True)
    (root / gate._GAME).touch()
    with pytest.raises(ValueError) as problem:
        gate.check_native(root)
    for message in (str(problem.value), caplog.text):
        assert expected in message
        assert str(tmp_path) not in message and 'sensitive-folder' not in message
        assert ('not valid TOML' if case == 'bad-config' else 'not found') in message
    assert not (root / BOOK).exists()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux installer Market cache")
@pytest.mark.parametrize("case", ["valid", "foreign", "stock", "profile", "digest", "binary", "changed",
                                  "duplicate", "link", "permissions", "ambiguous", "damaged", "managed"])
def test_linux_installer_market_cache(tmp_path, case):
    import json
    import shutil
    from src.core import lu_linux_native as lu
    from src.core.linux_installation import LinuxInstallation, LinuxSetupError, file_sha256

    _, _, root = setup_tree(tmp_path)
    binding = root / (lu.RECEIPT if case == "managed" else lu.FULL_INSTALL)
    binding.parent.mkdir(parents=True)
    binding.write_text("{}")
    (root / "externalservices/market-server/Cargo.toml").write_text("[package]")
    installation = LinuxInstallation(root, *([tmp_path] * 6), lu.VERSION, lu.BUILD, 8443, "standard-linux")
    _, digest, cache = installation.market_source_identity()
    folder = cache / "market-builds" / digest.lower()
    folder.mkdir(parents=True)
    binary = folder / "market-server"
    shutil.copyfile(sys.executable, binary)
    binary.chmod(0o755)
    record = dict(schema="evejs-linux-market-runtime/1", mode="integrated-lu",
                  repo=str(root), evejsVersion=lu.VERSION, marketProfile=f"direct-lu-dev-v{lu.VERSION}-market",
                  sourceDigest=digest, binary=str(binary), binarySha256=file_sha256(binary))
    if case == "foreign":
        record["repo"] = str(root.parent)
    if case == "stock":
        record.update(mode="stock", marketProfile=f"stock-v{lu.VERSION}-market")
    if case == "profile":
        record["marketProfile"] = "invalid"
    if case == "digest":
        record["sourceDigest"] = "a" * 64
    if case == "binary":
        record["binary"] = sys.executable
    if case == "changed":
        binary.write_bytes(b"changed")
    if case == "permissions":
        folder.chmod(0o777)
    if case == "link":
        binary.unlink()
        binary.symlink_to(sys.executable)
    if case in ("ambiguous", "damaged"):
        other = root / lu.MARKET
        other.parent.mkdir(parents=True)
        other.write_bytes(b"different")
        if case == "damaged":
            (root / (lu.MARKET+".lu-build.json")).write_text("{}")
    raw = json.dumps(record)
    if case == "duplicate":
        raw = '{"mode":"stock",' + raw[1:]
    (folder / "build.json").write_text(raw)
    if case == "valid":
        assert lu.market_binary(installation) == binary
    else:
        with pytest.raises(LinuxSetupError):
            lu.market_binary(installation)
