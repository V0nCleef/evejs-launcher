"""Verify an offline Native LU generation without switching the selected playthrough."""
from __future__ import annotations

import time

from .host import IS_LINUX
from .lu_authors import native_selection, validate_existing_lu
from .lu_client_guard import check_start
from .lu_numbered_receipt import verify_managed
from .lu_world_update import LUWorldUpdater
from .mod_lifecycle_lock import acquire_mod_lifecycle_lease
from .server_launcher import inspect_native_market_database
from ..workers.server_worker import ServiceStartWorker, ServiceStopWorker


def _preflight(root, managed):
    if managed:
        if IS_LINUX:
            from .linux_installation import LinuxInstallation
            LinuxInstallation.load(root).verified_market_binary()
        else:
            from pathlib import Path
            from .lu_installation import prepare_market
            prepare_market(Path(root))
    return inspect_native_market_database(root)


def _execute(worker):
    # Already running in the update thread. Never queue these results back to
    # a modal event loop, and never adopt processes discovered by a port scan.
    from PyQt6.QtCore import Qt
    result = []
    worker.completed.connect(result.append, Qt.ConnectionType.DirectConnection)
    worker.run()
    if len(result) != 1:
        raise ValueError("The LU service worker did not report its result.")
    return result[0]


def _stop(started):
    stopped = _execute(ServiceStopWorker(started.game_process, started.market_process,
                                         allow_force_game_kill=False, force_kill_fn=lambda _: False))
    if not stopped.succeeded or not stopped.game_stopped or not stopped.market_stopped:
        raise ValueError(stopped.game_error or stopped.market_error or
                         "LU service shutdown was not verified. Both generations have been kept.")


def _wait_ready(tool, pending, started):
    # The upstream helper can also auto-confirm after it writes a verified startup receipt.
    deadline = time.monotonic() + 600
    while True:
        if any(p is None or p.poll() is not None for p in (started.game_process, started.market_process)):
            raise ValueError("Game or Market exited during LU startup verification.")
        status = tool.status()
        if status.unfinished or status.pending_backup not in (None, pending):
            raise ValueError("The pending LU operation changed during startup. The backup was kept.")
        if status.can_confirm or (not status.pending_backup and tool.moved_world_ready()):
            return
        if time.monotonic() >= deadline:
            raise ValueError(status.startup_message or "LU has not confirmed that the population is ready.")
        time.sleep(5)


def verify(root, settings, progress):
    managed = settings["lu_source_mode"] == "downloaded"
    if managed:
        verify_managed(root)
    else:
        validate_existing_lu(str(root), settings["client_path"])
    check_start(settings)
    tool = LUWorldUpdater(root, "native")
    before = tool.status()
    if before.unfinished:
        raise ValueError("Recover the interrupted LU update before starting this world.")
    with acquire_mod_lifecycle_lease(str(root)):
        progress("Starting Market and Game for the first-start check…")
        # A verification boot must not grant an unreviewed mod permission to
        # run on a new host. The next normal start uses the user's mod plan.
        worker = ServiceStartWorker(
            str(root), mode="vanilla", start_market=True, start_game=True,
            game_port=settings["game_port"], check_lu_pair=True,
            native_selection=native_selection(str(root)), market_readiness_timeout_sec=240,
            market_preflight_fn=lambda path: _preflight(path, managed),
        )
        worker.phase_changed.connect(lambda service, phase: progress(
            f"{service.title()} · {phase.replace('_', ' ')}…"))
        started = _execute(worker)
        try:
            if not started.succeeded or not started.game_ready or not started.market_ready:
                raise ValueError(started.market_error or started.mod_runtime_error or started.game_error or
                                 "LU did not verify both Game and Market.")
            progress("Checking Game, Market and LU startup readiness…")
            _wait_ready(tool, before.pending_backup, started)
        finally:
            progress("Saving and stopping the verification session…")
            try:
                _stop(started)
            except ValueError as stop_error:
                if not started.succeeded:
                    reason = started.market_error or started.mod_runtime_error or started.game_error
                    if reason:
                        raise ValueError(f"{reason} Shutdown check: {stop_error}") from stop_error
                raise
        _confirm(tool, before.pending_backup, progress)


def _confirm(tool, expected, progress):
    status = tool.status()
    if status.unfinished or status.pending_backup != expected and status.pending_backup is not None:
        raise ValueError("The update changed during verification. Check recovery before continuing.")
    if status.pending_backup:
        if not status.can_confirm:
            raise ValueError(status.startup_message or "The first start has not been verified. Backup kept.")
        progress("Confirming the verified first start…")
        tool.confirm(expected)
        after = tool.status()
        if after.unfinished or after.pending_backup:
            raise ValueError("LU has not finished first-start confirmation. Open recovery to retry.")


def _checked_tool(root, settings):
    # Never run a tool from an unchecked registration.
    if settings["lu_source_mode"] == "downloaded":
        verify_managed(root)
    else:
        validate_existing_lu(str(root), settings["client_path"])
    return LUWorldUpdater(root, "native")


def awaiting_first_start(root, settings):
    # LU keeps the receipt after some successful moves. Only an unconfirmed
    # backup in the selected installation can be finished by confirm-update.
    if not (root / "_local/lu-update/world-upgrade-pending.json").is_file() and not (
            root / "_backup/lu-data").is_dir():
        return False
    return bool(_checked_tool(root, settings).status().pending_backup)


def finish_pending(root, settings, progress):
    tool = _checked_tool(root, settings)
    status = tool.status()
    if status.unfinished:
        raise ValueError("Recover the interrupted LU operation before updating.")
    if status.pending_backup:
        progress("Finishing the previous update before migrating…")
        if status.can_confirm:
            _confirm(tool, status.pending_backup, progress)
        else:
            verify(root, settings, progress)
