"""Observe terminal inline failures on Orbit's own settings page and dialogs."""
import sys

from error_sources import after, around


def install(center):
    page = center.host._settings_page

    def save_feedback(message, *, success):
        # The same widget also displays normal field validation and busy notices.
        error = sys.exc_info()[1]
        if not success and isinstance(error, (OSError, ValueError)):
            detail = str(error)
            center.observed("Settings", f"{message}\n\n{detail}" if detail and detail != message else message)

    def preflight(original, result):
        from src.core.runtime.docker_setup import DockerPreflightResult, docker_draft_fingerprint

        # The page consumes its pending token even for edits made during a check.
        pending = page._pending_docker_request
        current_failure = (
            pending is not None and isinstance(result, DockerPreflightResult)
            and result.request_token == pending.token
            and result.draft_fingerprint == pending.draft_fingerprint
            and not result.report.ok
            and result.draft_fingerprint == docker_draft_fingerprint(page._collect_docker_draft())
        )
        value = original(result)
        if current_failure:
            center.observed("Docker setup", "\n".join(result.report.diagnostics) or "Docker setup validation failed.")
        return value

    after(page, "_show_save_feedback", save_feedback)
    around(page, "apply_docker_preflight_result", preflight)


def _evejs(center, dialog):
    # The poll timer is already bound when the dialog is shown. Both exception
    # handlers write their diagnostic synchronously to this one status label.
    failed_exit = False

    def show_exit(original, code):
        nonlocal failed_exit
        failed_exit = bool(code)
        try:
            return original(code)
        finally:
            failed_exit = False

    def status(text):
        if dialog._future is None and (failed_exit or sys.exc_info()[1] is not None):
            center.observed("Update EveJS from ZIP", text)

    around(dialog, "_show_exit", show_exit)
    after(dialog.status, "setText", status)


def _mod_update(center, dialog):
    # A failed managed-project review never reaches finish(). It writes to
    # status before begin(), while the coordinator still owns the worker result.
    reviewing = dialog.running

    def begin():
        nonlocal reviewing
        reviewing = False

    def status(text):
        if reviewing and not dialog.running:
            failure = _mod_failure(center)
            if failure is not None:
                center.observed("Mod update", failure.error or text)

    def finish(result):
        if not result.success:
            center.observed("Mod update", result.error or dialog.status.text())

    after(dialog, "begin", begin)
    after(dialog.status, "setText", status)
    after(dialog, "finish", finish)


def _mod_failure(center):
    coordinator = getattr(center.host, "_mod_coordinator", None)
    if coordinator is not None and coordinator._presenting:
        result = coordinator._result
        if result is not None and not result.success:
            return result
    return None


def watch(center, dialog):
    """Attach once on Show. Leave dialog state, choices and lifetimes intact."""
    kind = type(dialog).__name__
    if kind == "UpdateProgressDialog":
        after(dialog, "show_error", lambda detail: center.observed("Launcher update", detail))
    elif kind == "EveJSUpdateDialog":
        _evejs(center, dialog)
    elif kind == "LinuxMaintenanceDialog":
        def finalized():
            if dialog._finished and dialog._thread is None and dialog._result is not None:
                success, output = dialog._result
                if not success:
                    center.observed("Linux installation and maintenance", output)

        after(dialog, "_finalize", finalized)
    elif kind == "ModUpdateDialog":
        _mod_update(center, dialog)
    elif kind == "ModSettingsDialog":
        def save_error(message):
            # show_error also handles draft validation and rejected busy requests.
            if _mod_failure(center) is not None:
                center.observed("Mod Settings", message)

        after(dialog, "show_error", save_error)
    elif kind == "SetupWizard":
        def guarded_save(save):
            gate = getattr(center.host, "editions", None)
            if gate is None or gate.allow():
                return save()
        around(dialog, "_save_and_accept", guarded_save)
        def wizard_status(label, text, state="idle", **kwargs):
            if label is dialog._docker_status and state == "error" and not dialog._close_after_docker_preflight:
                center.observed("Docker setup", text)

        after(dialog, "_set_status", wizard_status)
