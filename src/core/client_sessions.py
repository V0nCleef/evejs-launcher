"""Reattach clients the launcher previously started for the selected world."""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import tempfile

from .. import config
from .host import IS_LINUX, IS_WINDOWS
from .runtime_handoff import _context

log = logging.getLogger(__name__)
_LIMIT = 2 * 1024 * 1024


def _session_file(context):
    identity = hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()
    return config.CONFIG_DIR / "client-sessions" / f"{identity}.bin"


def _check_path(path):
    if path.is_symlink() or path.is_junction() or path.parent.is_symlink() or path.parent.is_junction():
        raise ValueError("Redirected launcher client sessions")
    if IS_LINUX and path.exists():
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Launcher client sessions are not private")


def _capture(process):
    if IS_WINDOWS:
        from .process_identity_win import capture_process_identity
        return capture_process_identity(process).payload()
    from .linux_client_identity import capture_client
    return capture_client(process)


def _reconnect(record, cfg):
    if IS_WINDOWS:
        from .process_identity_win import ProcessIdentity, ReconnectedProcess
        return ReconnectedProcess(ProcessIdentity.parse(record["process"]))
    from .linux_client_identity import PinnedClientProcess, restore_client_alias
    process = PinnedClientProcess(record["process"])
    restore_client_alias(process, record.get("alias"), cfg)
    return process


def _owner_identity():
    if IS_WINDOWS:
        from .process_identity_win import current_process_identity
        return current_process_identity().payload()
    from .runtime_handoff_linux import _identity
    return _identity(os.getpid())


def _owner_alive(payload):
    if IS_WINDOWS:
        from .process_identity_win import ProcessIdentity, identity_is_running
        return identity_is_running(ProcessIdentity.parse(payload))
    from .runtime_handoff_linux import _running
    return _running(payload)


def _protect(data):
    if IS_WINDOWS:
        from .process_identity_win import protect_checkpoint
        return protect_checkpoint(data)
    from .runtime_handoff_linux import _protect as protect
    return protect(data)


def _read(path):
    with path.open("rb") as stream:
        content = stream.read(_LIMIT + 1)
    if len(content) > _LIMIT:
        raise ValueError("Launcher client sessions are too large")
    if IS_WINDOWS:
        from .process_identity_win import protect_checkpoint
        return json.loads(protect_checkpoint(content, decrypt=True))
    from .runtime_handoff_linux import _unprotect
    return _unprotect(content)


class ClientSessions:
    """Keep process identity separate from application settings and update tickets."""

    def __init__(self):
        self.pending = False

    def save(self, tracker, cfg):
        self.pending = False
        if not cfg.get("evejs_root"):
            return
        try:
            context = _context(cfg)
            path = _session_file(context)
            _check_path(path)
            records = []
            for client in tracker.running:
                try:
                    identity = _capture(client.process)
                except (OSError, ValueError):
                    # Proton can spawn the actual client after the launcher
                    # registers its wrapper. Try again on the next status tick.
                    self.pending |= IS_LINUX and client.uptime_seconds < 90
                    continue
                alias = getattr(client.process, "settings_alias", None) if IS_LINUX else None
                records.append({
                    "process": identity, "username": client.username, "character": client.character_name,
                    "character_id": client.character_id, "started": client.started_at.isoformat(),
                    "alias": [str(item) for item in alias] if alias else None,
                })
            if not records:
                path.unlink(missing_ok=True)
                return
            if len(records) > 256:
                raise ValueError("Too many launcher client sessions")
            data = _protect(json.dumps({"schema": 1, "context": context, "parent": _owner_identity(),
                                        "records": records}, separators=(",", ":")).encode())
            if len(data) > _LIMIT:
                raise ValueError("Launcher client sessions are too large")
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(prefix=".clients-", dir=path.parent)
            try:
                with os.fdopen(descriptor, "wb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, path)
            finally:
                Path(temporary).unlink(missing_ok=True)
        except (OSError, TypeError, ValueError):
            log.warning("Could not save launcher-owned client sessions")

    def restore(self, tracker, cfg):
        if not cfg.get("evejs_root"):
            return 0
        try:
            context = _context(cfg)
            path = _session_file(context)
            _check_path(path)
            if not path.is_file():
                return 0
            data = _read(path)
            records = data["records"]
            if (data["schema"] != 1 or data["context"] != context or not isinstance(records, list)
                    or not 1 <= len(records) <= 256 or _owner_alive(data["parent"])):
                return 0
        except (OSError, ValueError, TypeError, KeyError):
            log.warning("Launcher-owned client sessions could not be verified")
            return 0

        restored = 0
        for record in records:
            try:
                username, character = record["username"], record["character"]
                started = datetime.fromisoformat(record["started"])
                character_id = record["character_id"]
                if (not all(isinstance(item, str) and 0 < len(item) <= 1024 for item in (username, character))
                        or started.tzinfo is not None
                        or (character_id is not None and (type(character_id) is not int or character_id <= 0))
                        or tracker.is_account_running(username)):
                    continue
                process = _reconnect(record, cfg)
                if any(client.pid == process.pid for client in tracker.running):
                    continue
                client = tracker.add(username, character, process)
                client.started_at = started
                client.character_id = character_id
                restored += 1
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                continue
        # Refresh only after verifying the previous owner's exit. Stale or
        # reused PIDs cannot attach to a character or survive this write.
        self.save(tracker, cfg)
        if restored:
            log.info("Recovered %d launcher-owned EVE client(s)", restored)
        return restored
