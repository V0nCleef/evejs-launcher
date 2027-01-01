"""CCP data uses the launcher's host trust before any Native build outputs."""
from dataclasses import dataclass
import hashlib
import io
from pathlib import Path
import ssl
from types import SimpleNamespace
from urllib.error import URLError
import zipfile

import pytest

from src.core import linux_static_data as data


@dataclass
class World:
    root: Path
    version: str = "261130.2"
    build: int = 3724492

    def server_environment(self):
        return {}


@pytest.fixture
def world(tmp_path):
    root = tmp_path / "EVE LU Server"
    (root / "_local").mkdir(parents=True)
    recipe = root / "tools/DatabaseCreator/CreateDatabase.bat"
    recipe.parent.mkdir(parents=True)
    recipe.write_text("set SDE_BUILD=3724492\nset SDE_ARCHIVE_BUILD=3720952\nset CLIENT_BUILD=3724492\n")
    return World(root)


def archive_bytes(monkeypatch):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("data.jsonl", b"{}")
    blob = stream.getvalue()
    monkeypatch.setattr(data, "SDE_DIGEST", hashlib.sha256(blob).hexdigest())
    return blob


@pytest.mark.parametrize("edition", ["LU", "Classic"])
def test_certificate_failure_then_retry_before_build(monkeypatch, world, tmp_path, edition):
    from src.core import linux_classic_setup as classic, linux_client, lu_linux_native as lu, lu_setup_pair
    donor = World(tmp_path / "donor")
    for key in ("client", "cache", "prefix"):
        setattr(donor, key, tmp_path / key)
    root = world.root
    builds = []
    attempts = []
    blob = archive_bytes(monkeypatch)
    context = object()
    monkeypatch.setattr(data, "update_ssl_context", lambda: context)
    monkeypatch.setenv("SSL_CERT_FILE", "/private/path/to/test.pem")

    def fetch(url, **options):
        assert url == data.SDE_URL and options == {"context": context, "timeout": 90}
        attempts.append(url)
        if len(attempts) == 1:
            raise URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate"))
        return io.BytesIO(blob)

    class BuildStarted(Exception):
        pass

    def build(*args):
        builds.append(edition)
        raise BuildStarted

    monkeypatch.setattr(data, "urlopen", fetch)
    if edition == "LU":
        for item in ("externalservices/market-server/config/market-server.local.toml",
                     "tools/market-seed/config/market-seed.local.toml", "server/package-lock.json",
                     "tools/DatabaseCreator/database-creator.js", "tools/market-seed/Cargo.lock"):
            (root / item).parent.mkdir(parents=True, exist_ok=True)
            (root / item).touch()
        monkeypatch.setattr(lu, "_source", lambda *_: None)
        monkeypatch.setattr(lu, "load_download", lambda *_: SimpleNamespace(source="github"))
        monkeypatch.setattr(lu, "installed_evejs_version", lambda *_: world.version)
        monkeypatch.setattr(lu_setup_pair, "require_pair", lambda *_: None)
        monkeypatch.setattr(lu_setup_pair, "generated_inputs", lambda *_: None)
        monkeypatch.setattr(linux_client, "require_client_patches", lambda *_: None)
        monkeypatch.setattr(lu, "_node", lambda *_: "node")
        monkeypatch.setattr(data, "install_node_dependencies", build)

        def setup():
            lu._prepare(root, donor, lambda _: None)
    else:
        monkeypatch.setattr(classic, "_node", lambda *_: "node")
        monkeypatch.setattr(classic, "_build_market", build)

        def setup():
            classic._prepare_native(world, donor, False, lambda _: None)

    with pytest.raises(data.LinuxSetupError, match=r"developers\.eveonline\.com.*SSL_CERT_FILE") as error:
        setup()
    assert "private" not in str(error.value)
    assert not builds and len(attempts) == 1 and not list((root / "_local").iterdir())
    with pytest.raises(BuildStarted):
        setup()
    assert builds == [edition] and len(attempts) == 2
    assert not list((root / "_local").iterdir())


def test_cached_data_needs_no_network_and_still_requires_checksum(world, tmp_path, monkeypatch):
    cached = world.root / "_local/downloads/sde" / data.SDE_NAME
    cached.parent.mkdir(parents=True)
    cached.write_bytes(archive_bytes(monkeypatch))
    monkeypatch.setattr(data, "update_ssl_context", lambda: pytest.fail("unexpected network"))
    assert (data._sde(world, tmp_path) / "data.jsonl").read_bytes() == b"{}"
    cached.write_bytes(b"bad")
    with pytest.raises(data.LinuxSetupError, match="invalid"):
        data._sde(world, tmp_path)


def test_untrusted_or_invalid_download_never_starts_build(world, monkeypatch):
    monkeypatch.setattr(data, "update_ssl_context", object)
    monkeypatch.setattr(data, "urlopen", lambda *a, **k: io.BytesIO(b"changed"))
    with pytest.raises(data.LinuxSetupError, match="invalid"):
        data.prepare_world_data(world, None, {}, lambda _: None, prepare_server=lambda: pytest.fail("build"))
    assert not list((world.root / "_local").iterdir())


def test_fresh_setup_validates_download_and_records_before_database(world, monkeypatch):
    from src.core import lu_docker_records as records
    world.node = Path("node")
    world.client = world.root / "tq"
    tools = world.root / "tools/DatabaseCreator"
    (tools / "validate-sde-directory.js").touch()
    (tools / "database-creator.js").touch()
    (world.root / records.RECORDS / data.BUILD).mkdir(parents=True)
    blob = archive_bytes(monkeypatch)
    steps = []

    def download(target):
        steps.append("download")
        target.write_bytes(blob)

    def run(args, **kwargs):
        if "--stamp" in args:
            steps.append("validate")
            directory = Path(args[args.index("--stamp") + 1])
        else:
            steps.append("database")
            directory = Path(args[args.index("--sde-dir") + 1])
            store = Path(args[args.index("--out") + 1]).parent
            store.mkdir()
            (store / "manifest.json").write_text('{"clientBuild":3724492}')
        assert (directory / "data.jsonl").read_bytes() == b"{}"

    monkeypatch.setattr(data, "_download_sde", download)
    monkeypatch.setattr(data, "run_bounded", run)
    monkeypatch.setattr(records, "validate_records", lambda *_: steps.append("records"))
    data.prepare_world_data(world, world, {}, lambda _: None, prepare_server=lambda: steps.append("build"))
    assert steps == ["download", "build", "validate", "records", "database"]
    assert not list((world.root / "_local").glob(".prepare-*"))


def test_invalid_trust_configuration_fails_before_network(monkeypatch, tmp_path):
    def broken():
        raise ssl.SSLError("bad PEM")
    monkeypatch.setattr(data, "update_ssl_context", broken)
    monkeypatch.setattr(data, "urlopen", lambda *a, **k: pytest.fail("unexpected network"))
    with pytest.raises(data.LinuxSetupError, match="system CA bundle"):
        data._download_sde(tmp_path / data.SDE_NAME)


@pytest.mark.parametrize("error", [URLError("DNS failure"), ssl.SSLError("protocol error")])
def test_unrelated_network_errors_are_preserved(monkeypatch, tmp_path, error):
    def fail(*a, **k):
        raise error
    monkeypatch.setattr(data, "update_ssl_context", object)
    monkeypatch.setattr(data, "urlopen", fail)
    with pytest.raises(type(error)) as caught:
        data._download_sde(tmp_path / data.SDE_NAME)
    assert caught.value is error
