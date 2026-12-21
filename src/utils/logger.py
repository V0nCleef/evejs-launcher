"""Shared, rotating application diagnostics for EveJS Launcher."""
from __future__ import annotations

import logging
import os
import re
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from ..constants import APP_NAME
from ..core.host import state_directory
from .diagnostics import count_problem

_LOG_DIR = state_directory() / "logs"
_LOG_FILE = _LOG_DIR / "launcher.log"

_MAX_BYTES = 5 * 1024 * 1024
_BACKUP_COUNT = 4  # Current startup plus four previous launches.

_FORMAT = "%(asctime)s | %(levelname)-8s | %(module)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_HANDLER_LOCK = threading.RLock()
_SECRET_PATTERNS = (
    (re.compile(r"(?i)(https?://)[^/\s@]+@"), r"\1[REDACTED]@"),
    (re.compile(r"(?i)/login:[^\s\"']+"), "/login:[REDACTED]"),
    (re.compile(r"(?im)\b((?:authorization|cookie|set-cookie)\s*[:=]\s*)[^\r\n]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\b((?:bearer|basic)\s+)[A-Za-z0-9._~+/=-]+"), r"\1[REDACTED]"),
    (re.compile(r'''(?i)(["']?(?:password|passwd|pwd|token|access_token|refresh_token|api[_-]?key|secret)["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s,;]+)'''), r"\1[REDACTED]"),
)


class _SessionLog(RotatingFileHandler):
    """Only a new launcher session may consume a history slot."""

    def emit(self, record):
        count_problem(record)
        super().emit(record)

    def shouldRollover(self, record):
        # A runaway session keeps its latest half instead of evicting older launches.
        if self.stream and self.stream.tell() >= self.maxBytes:
            with open(self.baseFilename, "rb") as source:
                source.seek(-self.maxBytes // 2, os.SEEK_END)
                source.readline()
                tail = source.read()
            self.stream.seek(0)
            self.stream.truncate()
            self.stream.write("Earlier entries trimmed to limit session size.\n")
            self.stream.write(tail.decode("utf-8", errors="replace").replace("\r\n", "\n"))
        return False


class _DiagnosticFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # Format the exception too before redacting; exception messages can
        # contain credentials even when the caller logs no request/settings.
        text = super().format(record)
        for pattern, replacement in _SECRET_PATTERNS:
            text = pattern.sub(replacement, text)
        return text


def setup_logger(name: str, *, new_session=False) -> logging.Logger:
    """Return a logger that uses the shared rotating root handler.

    The log lives under the current edition’s state directory.
    Multiple calls with the same *name* return the same logger instance
    without adding duplicate handlers.
    """
    root = logging.getLogger()
    with _HANDLER_LOCK:
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
        target = os.path.normcase(str(_LOG_FILE.resolve()))
        found = any(
            getattr(handler, "_evejs_launcher_log", False)
            and os.path.normcase(handler.baseFilename) == target
            for handler in root.handlers
        )
        if not found:
            try:
                handler = _SessionLog(
                    _LOG_FILE, maxBytes=_MAX_BYTES, backupCount=_BACKUP_COUNT,
                    encoding="utf-8",
                )
            except PermissionError:
                # A reader may still hold the previous log during handoff.
                # Do not try another path, relax permissions or leak diagnostics
                # to stderr. A later setup call will retry this exact file.
                if not any(getattr(h, "_evejs_waiting_for_log", False) for h in root.handlers):
                    quiet = logging.NullHandler()
                    quiet._evejs_waiting_for_log = True
                    root.addHandler(quiet)
            else:
                handler._evejs_launcher_log = True
                handler.setLevel(logging.INFO)
                handler.setFormatter(_DiagnosticFormatter(_FORMAT, datefmt=_DATE_FORMAT))
                root.addHandler(handler)
                for old in list(root.handlers):
                    if getattr(old, "_evejs_waiting_for_log", False):
                        root.removeHandler(old)
                        old.close()
        if new_session:
            for handler in root.handlers:
                if (not getattr(handler, "_evejs_launcher_log", False)
                        or os.path.normcase(handler.baseFilename) != target
                        or getattr(handler, "_session_started", False)):
                    continue
                handler.acquire()
                try:
                    handler._session_started = True
                    if _LOG_FILE.stat().st_size:
                        handler.doRollover()
                except OSError:
                    # Locked archives must never block startup. Reopen lazily on emit.
                    pass
                finally:
                    handler.release()
        root.setLevel(logging.INFO)
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = True
    return logger
