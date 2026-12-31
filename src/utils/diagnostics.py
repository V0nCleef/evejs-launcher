"""Human-readable session events. Export only fields generated here, never raw log text."""
from collections import Counter, deque
from datetime import datetime, timezone
import json
import logging
import re
import sys
import threading
import time

from ..constants import APP_VERSION

_events = deque(maxlen=150)
_problems = Counter()
_lock = threading.Lock()
_BACKENDS = {"native": "Native", "linux_native": "Native", "docker_compose": "Docker", "docker": "Docker"}
_ACTIONS = {
    "check": "LU file check", "download": "LU download and preparation",
    "setup": "LU setup", "start": "LU setup console launch",
    "status": "LU status check", "review": "LU update review", "apply": "LU update",
    "rollback_review": "LU rollback review", "rollback": "LU rollback",
    "recover": "LU recovery", "return": "LU restore", "resume": "LU update resume",
    "confirm": "LU update confirmation", "close": "LU temporary file cleanup",
    "certificate": "EVE client certificate check",
}
LEASE_HELP = ("LU stopped the backup because its database maintenance lease expired. "
              "Keep Game and Market stopped. Close other maintenance tools before retrying.")
_REASONS = (
    ("backup_lease_expired", ("store maintenance fence lost: lease expired",), LEASE_HELP),
    ("maintenance_lock", ("store maintenance fence lost", "database is locked"),
     "Database access changed. Stop Game, Market and other maintenance tools before retrying."),
    ("disk_full", ("not enough space", "no space left", "disk full"), "Check free space on the installation and backup drives."),
    ("certificate_tools", ("node-forge", "npm for windows certificate"), "Check Node.js, npm and package access before Windows certificate setup."),
    ("runtime_missing", ("install node.js", "needs node.js", "install 64-bit python", "proton is missing"), "Check the runtime version requested by the installer."),
    ("docker_unavailable", ("start docker", "docker engine", "docker daemon"), "Start the Docker engine and check Compose before trying again."),
    ("docker_data_exists", ("already has docker data",), "Keep existing volumes. Select the existing installation or choose a new folder."),
    ("client_busy", ("close all eve clients",), "Close EVE clients and retry setup."),
    ("certificate", ("certificate", "ca trust gate"), "Check the selected TQ folder and its certificate trust in client setup."),
    ("access_denied", ("permission denied", "access is denied"), "Check folder permissions and whether another application has the files open."),
    ("client_build", ("client build", "build 3724492", "blue.dll"), "Check that the selected TQ matches the required EVE build."),
    ("checksum", ("checksum mismatch", "hash mismatch", "checksum failed"), "Verify the package and its checksum before retrying."),
    ("timeout", ("timed out", "timeout"), "Check the last step in the operation details before retrying."),
    ("backup_failed", ("the backup failed",), "Review the backup details and keep both databases together."),
    ("tool_refused", ("lu tool refused",), "Review the LU tool's refusal in the update details."),
)
_PLAN = re.compile(r"Update LU (\d{6}\.\d{1,4}) -> LU (\d{6}\.\d{1,4}) \(bundle (\d{1,6})\)", re.ASCII)


def count_problem(record):
    """Include other components in a support report without exporting their message text."""
    if record.levelno < logging.WARNING:
        return
    component = {
        "mod_operation_worker": "Mods", "mod_api_runtime": "Mods",
        "client_launch_worker": "Client launch", "launcher": "Client launch",
        "docker_monitor": "Docker", "docker_cli": "Docker",
        "server_launcher": "Server", "diagnostics": "Setup, updates and certificates",
    }.get(record.module, "Other")
    severity = "errors" if record.levelno >= logging.ERROR else "warnings"
    with _lock:
        _problems[(component, severity)] += 1


def reason(error):
    from ..core.lu_sandbox import SandboxPreparationError
    if isinstance(error, SandboxPreparationError):
        cause = error.__cause__
        if isinstance(cause, OSError) or isinstance(getattr(cause, "__cause__", None), OSError):
            return "sandbox_access", "Could not read or write the staged Sandbox files. Check folder access and free space."
        return "sandbox_validation", "Sandbox verification failed before creating the world. Check the release, folder and selected options."
    text = str(error).casefold()
    for code, matches, help_text in _REASONS:
        if any(match in text for match in matches):
            return code, help_text
    return "operation_failed", "Review the operation details in the launcher."


def record(backend, action, started, error=None):
    """Emit one result per operation. Do not copy exceptions or tool output into support files."""
    if error is None and action in {"status", "close", "check"}:
        return
    backend = _BACKENDS.get(str(backend).lower(), "Unknown")
    action = action if action in _ACTIONS else "unknown"
    event = dict(utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 backend=backend, action=action, elapsed_seconds=round(time.monotonic() - started, 2))
    label = _ACTIONS.get(action, "Launcher operation")
    if error is None:
        event.update(result="ok", message=f"{label} completed.")
    else:
        code, advice = reason(error)
        event.update(result="failed", reason=code, message=f"{label} failed. {advice}")
        if match := _PLAN.search(str(error)):
            event.update(lu_from=match[1], lu_to=match[2], bundle=int(match[3]))
        if type(error) is int:
            event["exit_code"] = error
        elif type(getattr(error, "code", None)) is int:
            event["exit_code"] = error.code
        if isinstance(error, Exception):
            event["error_type"] = next((cls.__name__ for cls in (
                PermissionError, FileNotFoundError, TimeoutError, OSError, ValueError, RuntimeError
            ) if isinstance(error, cls)), "Exception")
        if isinstance(error, OSError) and type(error.errno) is int:
            event["errno"] = error.errno
    with _lock:
        _events.append(event)
    fields = " ".join(f"{key}={value}" for key, value in event.items() if key not in {"utc", "message"})
    logging.getLogger(__name__).log(logging.INFO if error is None else logging.ERROR,
                                    "%s | %s", event["message"], fields)


def export_session(path, backend):
    with _lock:
        events = list(_events)
        problems = {}
        for (area, severity), count in sorted(_problems.items()):
            problems.setdefault(area, {})[severity] = count
    report = dict(launcher=APP_VERSION, platform=sys.platform,
                  selected_backend=_BACKENDS.get(str(backend).lower(), "Unknown"),
                  scope="Current session. Warning and error counts plus the last 150 LU setup, update and certificate events.",
                  logged_problems=problems,
                  events=events)
    with path.open("x", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
        output.write("\n")
