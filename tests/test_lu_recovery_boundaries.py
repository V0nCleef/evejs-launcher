"""Regression coverage for stopped LU stores and the Game-to-Market shutdown boundary."""
from contextlib import closing, nullcontext
import os
from pathlib import Path
import shutil
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.core import lu_playthrough_gate as gate
from src.workers.server_worker import ServiceStopWorker
from test_lu_install_recovery import contents, make_pair


@pytest.mark.parametrize("scenario", ["slow", "unavailable", "failed"])
def test_docker_identity_retry_is_bounded_and_read_only(tmp_path, scenario):
    from src.core.lu_stopped_volume import Gate, Refused
    from src.core.runtime.docker_cli import DockerCommandError, DockerCommandResult
    error = DockerCommandError("info", DockerCommandResult(
        ("docker", "info"), 1, "", "private", False, scenario != "failed"))
    runner = Mock()
    runner.run_parsed.side_effect = [error, error if scenario == "unavailable" else "linux|other"]
    operation = Gate(runner, SimpleNamespace(project_directory=tmp_path))
    operation._time()
    if scenario == "slow":
        assert operation._engine_identity() == "linux|other"
    elif scenario == "unavailable":
        with pytest.raises(Refused, match="Docker did not respond"):
            operation._engine_identity()
    else:
        with pytest.raises(DockerCommandError):
            operation._engine_identity()
    calls = runner.run_parsed.call_args_list
    assert [c.kwargs["timeout"] for c in calls] == ([7] if scenario == "failed" else [7, 18])
    assert all(c.args[0][0] == "info" for c in calls)


@pytest.mark.parametrize("scenario", ["market-only", "clean", "timeout", "force-failed"])
def test_lu_market_stop_waits_for_requested_game_exit(monkeypatch, scenario):
    game = SimpleNamespace(code=None)
    game.poll = lambda: game.code
    market = SimpleNamespace(lu_market_console=object(), poll=lambda: None)
    now = [0.0]

    def sleep(delay):
        now[0] += delay

    def stop_game(process):
        if scenario == "clean":
            process.code = 0
        return True

    force = Mock(return_value=False)
    worker = ServiceStopWorker(
        None if scenario == "market-only" else game, market,
        graceful_game_stop_fn=stop_game, allow_force_game_kill=scenario == "force-failed",
        force_kill_fn=force, clock_fn=lambda: now[0], sleep_fn=sleep, game_graceful_timeout_sec=1,
    )
    signal_market = Mock(return_value=(True, None))
    monkeypatch.setattr(worker, "_stop_market", signal_market)
    results = []
    worker.completed.connect(results.append)
    worker.run()
    result, = results
    if scenario in ("timeout", "force-failed"):
        assert game.poll() is None and not result.game_stopped and result.game_error
        assert not result.market_stopped and not result.succeeded
        signal_market.assert_not_called()
        assert force.call_count == int(scenario == "force-failed")
    else:
        signal_market.assert_called_once_with()
        assert result.game_stopped and result.market_stopped and result.succeeded


def _check_preserved(root, *, allowed, owner_error=None):
    before = contents(root)
    if allowed:
        checked = gate.check_native(root)
        assert gate.before_market(root, checked) == checked
    else:
        with pytest.raises(ValueError) as failure:
            gate.check_native(root)
        if owner_error:
            assert str(failure.value) == owner_error
    assert contents(root) == before


@pytest.fixture
def docker_reader():
    """Run the actual Docker reader on isolated files, without a mount or daemon."""
    from src.core.lu_volume_reader import SOURCE
    body, separator, _ = SOURCE.partition("\nimport signal\n")
    assert separator
    scope = {"__name__": "volume_fixture"}
    exec(compile(body, "lu_volume_reader.SOURCE", "exec"), scope)
    # The lock query is Linux-specific. No writers exist on these detached copies.
    scope["_unlocked"] = lambda fd: None
    return scope


@pytest.mark.parametrize("state", ["clean", "idle", "new-wal", "changed-game", "changed-index"])
def test_docker_node_read_rechecks_the_same_stopped_file_family(tmp_path, docker_reader, state):
    from test_lu_install_recovery import readonly

    root, game, _ = make_pair(tmp_path)
    if state in ("idle", "changed-index"):
        readonly(game)
    before = contents(root)
    # Force the image's old Python SQLite branch on either host. Only
    # the Node subprocess is simulated. Run the actual file checks.
    docker_reader["sqlite3"] = SimpleNamespace(sqlite_version_info=(3, 40, 1))
    modern = docker_reader["_modern"] = Mock(return_value=nullcontext("node"))
    changed = state not in ("clean", "idle")
    with pytest.raises(ValueError) if changed else nullcontext():
        with docker_reader["_read"](game, docker_reader["_TABLES"]) as db:
            assert db == "node"
            if state == "new-wal":
                Path(str(game) + "-wal").touch(exist_ok=False)
            elif changed:
                path = game if state == "changed-game" else Path(str(game) + "-shm")
                info = path.stat()
                os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))
    modern.assert_called_once_with(game, None)
    if not changed:
        assert contents(root) == before


def _check_docker_market(reader, book, *, allowed, owner=False):
    # A writable host filesystem can refresh the SHM reader marks even in mode=ro.
    # The container normally mounts these files read-only. Check both durable files.
    def durable():
        return {p.name: p.read_bytes() for p in (book, Path(str(book) + "-wal")) if p.exists()}
    before = durable()
    if allowed:
        assert reader["_known_other"](book)
    elif owner:
        with pytest.raises(reader["_ActiveOwner"]) as error:
            reader["_known_other"](book)
        assert error.value.args == ("Market",)
    else:
        with pytest.raises((ValueError, sqlite3.DatabaseError)):
            reader["_known_other"](book)
    assert durable() == before


@pytest.mark.parametrize("role", ["game", "market", "docker-market"])
@pytest.mark.parametrize("active,expires,wal", [(1, 9000000000000, False), (1, 0, False),
                                               (1, 9000000000000, True), (0, 0, True)])
def test_last_committed_persistence_lease_controls_start(tmp_path, role, active, expires, wal, docker_reader):
    root, game, book = make_pair(tmp_path)
    path = game if role == "game" else book
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.execute("CREATE TABLE _persistence_owners(owner_role TEXT PRIMARY KEY, epoch INTEGER NOT NULL, "
                   "instance_id TEXT NOT NULL, active INTEGER NOT NULL, exclusive INTEGER NOT NULL DEFAULT 0, "
                   "lease_expires_at INTEGER NOT NULL, acquired_at TEXT NOT NULL, released_at TEXT)")
        # For a WAL case, start with the opposite ownership in the main file.
        original = (1 - active, 9000000000000 if not active else 0) if wal else (active, expires)
        db.execute("INSERT INTO _persistence_owners VALUES (?,1,'fixture',?,0,?,'now',NULL)",
                   ("world" if role == "game" else "market", *original))
    if wal:
        copy = tmp_path / "interrupted"
        with closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.execute("UPDATE _persistence_owners SET active=?, lease_expires_at=?", (active, expires))
            assert Path(str(path) + "-wal").stat().st_size > 0
            shutil.copytree(root, copy)
        root = copy
    allowed = not (active and expires)
    if role == "docker-market":
        _check_docker_market(docker_reader, root / gate._DEFAULT_BOOK, allowed=allowed, owner=True)
    else:
        _check_preserved(root, allowed=allowed, owner_error=gate._IN_USE if role == "game" else gate._MARKET_IN_USE)


@pytest.mark.parametrize("fault", ["wrong-id", "seed_stock", "seed_buy_orders",
                                   "market_orders", "market_order_events", "price_history"])
@pytest.mark.parametrize("docker", [False, True])
@pytest.mark.parametrize("wal", [False, True])
def test_market_rejects_wrong_role_and_damaged_seed_pages(tmp_path, fault, docker, wal, docker_reader):
    root, _, book = make_pair(tmp_path)
    with closing(sqlite3.connect(book, isolation_level=None)) as db:
        db.execute("CREATE TABLE unrelated(x)")
        if fault in ("market_orders", "market_order_events", "price_history"):
            db.execute(f"CREATE TABLE {fault}(x)")
        if fault == "wrong-id":
            db.execute("PRAGMA application_id=0x45564744")
        else:
            page, = db.execute("SELECT rootpage FROM sqlite_schema WHERE name=?", (fault,)).fetchone()
            size, = db.execute("PRAGMA page_size").fetchone()
    if fault != "wrong-id":
        # Keep sqlite_schema and manifest readable but invalidate this table's root page.
        with book.open("r+b") as stream:
            stream.seek((page - 1) * size)
            stream.write(b"\x00")
        with closing(sqlite3.connect(book.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            with pytest.raises(sqlite3.DatabaseError):
                db.execute(f"SELECT * FROM {fault}").fetchall()
    assert not Path(str(book) + "-wal").exists()
    if wal:
        copy = tmp_path / "interrupted"
        with closing(sqlite3.connect(book, isolation_level=None)) as db:
            db.execute("INSERT INTO unrelated VALUES (23)")
            assert Path(str(book) + "-wal").stat().st_size > 0
            shutil.copytree(root, copy)
        root = copy
    if docker:
        _check_docker_market(docker_reader, root / gate._DEFAULT_BOOK, allowed=False)
    else:
        _check_preserved(root, allowed=False)


@pytest.mark.parametrize("docker", [False, True])
def test_stopped_market_changes_cannot_hide_behind_unchanged_timestamps(tmp_path, docker, docker_reader):
    root, game, book = make_pair(tmp_path)
    if docker:
        volume = tmp_path / "volume"
        shutil.copytree(game.parent, volume / "gameStore")
        shutil.copytree(book.parent, volume / "market")
        root, book = volume, volume / "market" / book.name
        # A pre-3.45 host normally delegates Game reads to the image's Node.
        # These fixtures use another seed and require no Game economy queries.
        docker_reader["_modern"] = lambda *args: nullcontext()
    with closing(sqlite3.connect(book, isolation_level=None)) as db:
        db.execute("INSERT INTO seed_stock VALUES (42)")
    if docker:
        bound = docker_reader["bound"]
        checked = bound(root, False, None)
        assert bound(root, False, checked) == checked
        assert bound(root, True, checked)[2] == "live"
    else:
        checked = gate.check_native(root)
    original = book.stat()
    with closing(sqlite3.connect(book, isolation_level=None)) as db:
        db.execute("UPDATE seed_stock SET x=43")
    os.utime(book, ns=(original.st_atime_ns, original.st_mtime_ns))
    assert book.stat().st_size == original.st_size
    before = contents(root)
    with pytest.raises(ValueError):
        if docker:
            bound(root, False, checked)
        else:
            gate.before_market(root, checked)
    assert contents(root) == before


@pytest.mark.parametrize("second", ["changed", "live", "unchanged", "market-busy"])
def test_docker_host_rechecks_the_stopped_market_digest(tmp_path, second):
    """Keep the CLI adapter offline while exercising the actual verdict parser."""
    from src.core.lu_stopped_volume import Gate, Inventory, Refused

    compose = tmp_path / "compose.yaml"
    compose.write_text('{"services":{"server":{}}}')
    first = "a" * 64
    replies = iter([first, {"changed": "b" * 64, "unchanged": first}.get(second, second)])

    def run(_args, *, cwd, input_bytes, parser, timeout):
        assert len(input_bytes) <= 16 * 1024
        nonce = input_bytes.split(b"'", 2)[1].decode("ascii")
        digest = next(replies)
        if digest == "market-busy":
            return parser("MARKETBUSY " + nonce, 2)
        return parser(f"VERIFIED {nonce} {'c' * 64} other-seed {digest} {'d' * 64}", 0)

    runner = SimpleNamespace(run_with_input_parsed=run)
    operation = Gate(runner, SimpleNamespace(project_directory=tmp_path, compose_file=compose))
    operation._inventory = lambda: Inventory(("image",), (), "holder")
    operation.verify()
    if second == "unchanged":
        operation.verify()
    else:
        with pytest.raises(Refused) as failure:
            operation.verify()
        if second == "market-busy":
            assert str(failure.value) == gate._MARKET_IN_USE


@pytest.mark.parametrize("change", ["compact", "multi", "replace", "bad-map", "bad-header", "wal", "game",
                                     "two-regions", "same-size", "no-replay"])
def test_verified_init_may_compact_only_a_valid_index(tmp_path, docker_reader, change):
    _, game, book = make_pair(tmp_path)
    root = tmp_path / "volume"
    with closing(sqlite3.connect(game, isolation_level=None)) as db:
        db.execute("PRAGMA wal_autocheckpoint=0")
        db.execute("CREATE TABLE payload(x)")
        if change == "multi":
            page_size = db.execute("PRAGMA page_size").fetchone()[0]
            db.execute("INSERT INTO payload VALUES (zeroblob(?))", (page_size * 8300,))
        shutil.copytree(game.parent, root / "gameStore")
    shutil.copytree(book.parent, root / "market")
    game = root / "gameStore" / game.name
    shm = Path(str(game) + "-shm")
    data = bytearray(shm.read_bytes())
    assert len(data) == (3 if change == "multi" else 1) * 32768
    # A previous large transaction left unused index regions behind.
    shm.write_bytes(data + bytes(2 * 32768))
    # Force the image's Node branch to avoid SQLite rewriting reader marks
    # on this writable host fixture. Still run the actual WAL and map checks.
    docker_reader["sqlite3"] = SimpleNamespace(**{**vars(sqlite3), "sqlite_version_info": (3, 40, 1)})
    docker_reader["_modern"] = lambda *args: nullcontext()
    bound = docker_reader["bound"]
    before = bound(root, False, None)
    if change == "replace":
        shm.rename(shm.with_suffix(".old"))
    if change == "bad-map":
        data[136] ^= 1
    if change == "bad-header":
        data[1] ^= 1
    if change in ("wal", "game"):
        part = game if change == "game" else Path(str(game) + "-wal")
        prior = part.stat()
        os.utime(part, ns=(prior.st_atime_ns, prior.st_mtime_ns + 2_000_000_000))
    if change == "two-regions":
        data.extend(bytes(32768))
    if change == "same-size":
        data.extend(bytes(2 * 32768))
        data[-1] ^= 1
    shm.write_bytes(data)
    if change in ("compact", "multi"):
        current = bound(root, True, before)
        assert current[0] != before[0] and current[3] == before[3]
        assert current[2] == "live"
    else:
        with pytest.raises(ValueError):
            bound(root, True, before[:3] if change == "no-replay" else before)


@pytest.mark.parametrize("change", ["index-time", "index-contents", "game-time", "wal-time"])
def test_docker_init_only_allows_a_time_change_on_an_identical_game_index(tmp_path, docker_reader, change):
    from test_lu_install_recovery import readonly

    _, game, book = make_pair(tmp_path)
    root = tmp_path / "volume"
    shutil.copytree(game.parent, root / "gameStore")
    shutil.copytree(book.parent, root / "market")
    game = root / "gameStore" / game.name
    readonly(game)
    docker_reader["_modern"] = lambda *args: nullcontext()
    bound = docker_reader["bound"]
    before = bound(root, False, None)
    part = game if change == "game-time" else Path(str(game) + ("-wal" if change == "wal-time" else "-shm"))
    prior = part.stat()
    if change == "index-contents":
        data = bytearray(part.read_bytes())
        data[-1] ^= 1
        part.write_bytes(data)
    os.utime(part, ns=(prior.st_atime_ns, prior.st_mtime_ns + 2_000_000_000))
    # All normal reviews still require every timestamp to match.
    with pytest.raises(ValueError):
        bound(root, False, before)
    with pytest.raises(ValueError):
        bound(root, True, before[:3])
    if change == "index-time":
        current = bound(root, True, before)
        assert current[0] != before[0] and current[3] == before[3]
        assert current[2] == "live"
    else:
        with pytest.raises(ValueError):
            bound(root, True, before)


@pytest.mark.parametrize("case", [
    "direct", "platform", "docker-list", "other-platform", "different-index", "wrong-index-type",
    "wrong-image", "no-manifest", "truncated", "no-label", "not-manifest", "attestation",
    "other-arch", "other-variant", "wrong-os", "missing-platform", "unrelated-label",
])
def test_init_accepts_only_the_image_or_its_selected_platform_manifest(case):
    from src.core.lu_stopped_volume import _init_image_matches

    parent, child, other = ("sha256:" + digit * 64 for digit in "abc")
    index = {"mediaType": "application/vnd.oci.image.index.v1+json", "digest": parent}
    platform = {"architecture": "amd64", "os": "linux"}
    manifest = {"mediaType": "application/vnd.oci.image.manifest.v1+json",
                "digest": child, "platform": platform}
    image = {"Id": parent, "Os": "linux", "Architecture": "amd64", "Descriptor": index}
    key = "com.docker.compose.image"
    labels = {key: child}
    container = {"Image": parent, "Config": {"Labels": labels}, "ImageManifestDescriptor": manifest}
    if case == "direct":
        labels[key] = parent
        del image["Descriptor"], container["ImageManifestDescriptor"]
    elif case == "docker-list":
        index["mediaType"] = "application/vnd.docker.distribution.manifest.list.v2+json"
        manifest["mediaType"] = "application/vnd.docker.distribution.manifest.v2+json"
    elif case == "other-platform":
        manifest["digest"] = other
    elif case == "different-index":
        index["digest"] = other
    elif case == "wrong-index-type":
        index["mediaType"] = manifest["mediaType"]
    elif case == "wrong-image":
        container["Image"] = other
    elif case == "no-manifest":
        del container["ImageManifestDescriptor"]
    elif case == "truncated":
        labels[key] = manifest["digest"] = child[:19]
    elif case == "no-label":
        labels.clear()
    elif case == "not-manifest":
        manifest["mediaType"] = index["mediaType"]
    elif case == "attestation":
        platform.update(architecture="unknown", os="unknown")
    elif case == "other-arch":
        platform["architecture"] = "arm64"
    elif case == "other-variant":
        platform["variant"] = "v8"
    elif case == "wrong-os":
        platform["os"] = "windows"
    elif case == "missing-platform":
        del manifest["platform"]
    elif case == "unrelated-label":
        labels[key] = other
    assert _init_image_matches(image, container) is (case in {"direct", "platform", "docker-list"})


@pytest.mark.parametrize("case", ["verified", "no-replay", "failed", "different", "replacement", "unbound", "wrong-epoch", "out-of-order"])
def test_only_verified_init_in_this_market_start_qualifies_for_index_handoff(tmp_path, case):
    from src.core.lu_stopped_volume import Gate, Inventory, Refused
    from src.core.runtime.docker_compose import docker_container_runtime_identity

    old = "2026-12-19T13:00:00.000000000Z"
    now = "2026-12-20T13:00:00.000000000Z"
    finished = "2026-12-20T13:00:02.000000000Z"
    started = "2026-12-20T13:00:03.000000000Z"
    cid = "b" * 64
    init = ("init", "a" * 64, "exited", old, old, True, ("hash", b"config"))
    market = ("market", cid, "running", started, "", False, None)
    replay = list((*init[:3], now, finished, *init[5:]))
    if case == "no-replay":
        replay = list(init)
    if case == "failed":
        replay[5] = False
    if case == "out-of-order":
        replay[4] = "2026-12-20T13:00:04.000000000Z"
    if case == "different":
        replay[6] = ("changed", b"new")
    if case == "replacement":
        replay[1] = "d" * 64
    review = Gate(None, SimpleNamespace(project_directory=tmp_path))
    review._last = Inventory(("fixture",), (init,), "holder")
    if case != "unbound":
        epoch = docker_container_runtime_identity(cid, started, expected_short_id=cid[:12])
        review.started_market = (cid, epoch if case != "wrong-epoch" else "unexpected")
    live = Inventory(("fixture",), (tuple(replay), market), "holder")
    if case == "wrong-epoch":
        with pytest.raises(Refused):
            review._check_handoff(live)
    else:
        assert review._check_handoff(live) is (case == "verified")
