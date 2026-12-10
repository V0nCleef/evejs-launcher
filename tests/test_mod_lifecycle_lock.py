from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading

import pytest

from src.core.mod_lifecycle_lock import (
    LOCK_RELATIVE_PATH,
    DockerOfflineExportBusyError,
    ModLifecycleBusyError,
    acquire_mod_lifecycle_lease,
    acquire_mod_lifecycle_lock,
    docker_offline_export,
    pause_docker_offline_exports,
)


def _evejs_root(tmp_path: Path) -> Path:
    root = tmp_path / "EveJS"
    (root / "_local").mkdir(parents=True)
    return root


def test_mod_lifecycle_lock_is_handle_owned_and_leaves_stable_file(
    tmp_path: Path,
) -> None:
    root = _evejs_root(tmp_path)

    with acquire_mod_lifecycle_lock(root) as lock_path:
        assert lock_path == root / LOCK_RELATIVE_PATH
        assert lock_path.is_file()

    assert (root / LOCK_RELATIVE_PATH).is_file()
    assert (root / LOCK_RELATIVE_PATH).read_bytes() == b"\0"


def test_mod_lifecycle_lock_rejects_nested_same_root_operation(
    tmp_path: Path,
) -> None:
    root = _evejs_root(tmp_path)

    with acquire_mod_lifecycle_lock(root):
        with pytest.raises(ModLifecycleBusyError, match="already using"):
            with acquire_mod_lifecycle_lock(root):
                pytest.fail("nested lifecycle unexpectedly acquired")


def test_explicit_lifecycle_lease_holds_until_idempotent_release(
    tmp_path: Path,
) -> None:
    root = _evejs_root(tmp_path)

    lease = acquire_mod_lifecycle_lease(root)
    assert lease.root == root.resolve()
    assert lease.lock_path == root / LOCK_RELATIVE_PATH
    assert lease.released is False
    with pytest.raises(ModLifecycleBusyError, match="already using"):
        acquire_mod_lifecycle_lease(root)

    lease.release()
    lease.release()
    assert lease.released is True

    second = acquire_mod_lifecycle_lease(root)
    second.release()


def test_mod_lifecycle_lock_creates_missing_local_root(tmp_path: Path) -> None:
    root = tmp_path / "EveJS"
    root.mkdir()

    with acquire_mod_lifecycle_lock(root) as lock_path:
        assert lock_path == root / LOCK_RELATIVE_PATH

    assert (root / "_local").is_dir()
    assert (root / LOCK_RELATIVE_PATH).read_bytes() == b"\0"


def test_mod_lifecycle_lock_rejects_negative_timeout(tmp_path: Path) -> None:
    root = _evejs_root(tmp_path)

    with pytest.raises(ValueError, match="cannot be negative"):
        with acquire_mod_lifecycle_lock(root, timeout_sec=-1):
            pytest.fail("negative timeout unexpectedly accepted")


def test_existing_docker_export_drains_before_mutation(tmp_path: Path) -> None:
    root = _evejs_root(tmp_path)
    lifecycle_started = threading.Event()

    def mutate():
        with acquire_mod_lifecycle_lease(root):
            lifecycle_started.set()
            with pause_docker_offline_exports(root):
                with pytest.raises(DockerOfflineExportBusyError):
                    with docker_offline_export(root):
                        pytest.fail("new export entered during mutation")

    with ThreadPoolExecutor(max_workers=1) as pool:
        with docker_offline_export(root):
            mutation = pool.submit(mutate)
            assert lifecycle_started.wait(timeout=5)
            assert not mutation.done()
            with pytest.raises(DockerOfflineExportBusyError):
                with docker_offline_export(root):
                    pytest.fail("new export entered while the writer drained existing exports")
            with docker_offline_export(tmp_path / "other-installation"):
                pass
        mutation.result(timeout=5)

    with docker_offline_export(root):
        pass


def test_docker_export_pause_timeout_reopens_admission(tmp_path: Path) -> None:
    root = _evejs_root(tmp_path)
    with docker_offline_export(root):
        with pytest.raises(DockerOfflineExportBusyError, match="still reading"):
            with pause_docker_offline_exports(root, timeout_sec=0):
                pytest.fail("mutation entered while its export was active")
        with docker_offline_export(root):
            pass
    with pause_docker_offline_exports(root):
        with pytest.raises(DockerOfflineExportBusyError):
            with docker_offline_export(root):
                pytest.fail("export entered while paused without an outer lifecycle lease")
