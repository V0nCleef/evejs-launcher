"""Private Authors adapters. Observe completed operations on this Orbit window only."""

from error_sources import after, around


def install(center):
    host = center.host
    page = getattr(host, "_lu_page", None)
    if page is None:
        return

    def inspected(result):
        # _render only receives current scans. Recovery pending is a standing guard.
        failed = result.kind == "review" and not result.recovery_pending
        center.observed("Living Universe", result.message if failed else "", key="lu-inspection")

    def activate(original, *args, **kwargs):
        notice = original(*args, **kwargs)
        # Activation can succeed but journal finalization or UI refresh can fail.
        if notice:
            center.observed("Update Living Universe", notice)
        return notice

    after(page, "_render", inspected)
    inspected(page.inspection)
    around(host, "_activate_lu_docker_world", activate)


def _wizard(center, dialog):
    def downloaded():
        if (dialog._thread_done and dialog.download_thread is None
                and dialog._download_result is not None and not dialog._cancel_pending
                and dialog.download is None):
            center.observed(dialog.windowTitle(), dialog.download_page.status.text())

    def setup(original):
        thread = dialog._setup_thread
        outcome = original()
        if thread is not None and dialog._setup_thread is None:
            result, error = dialog._setup_result
            # A successful start returns a process. Only record has an exit code.
            if error or (thread.action == "record" and result["code"] != 0):
                center.observed(dialog.windowTitle(), dialog.setup_page.status.text())
        return outcome

    after(dialog, "_finalize_download", downloaded)
    around(dialog, "_finalize_setup_action", setup)


def _update(center, dialog):
    def finished(original):
        worker = dialog.worker
        result = original()
        # Docker activation can set worker.error inside the callback, and the
        # base implementation may already have launched a different worker.
        if worker.error is not None:
            center.observed(dialog.windowTitle(), worker.error or dialog.status.text())
        return result

    def status():
        # Native status may be connected before Show. Its terminal render
        # follows the callback even for that first check.
        if dialog.BACKEND == "Native" and not dialog._checking_status:
            center.observed(dialog.windowTitle(), dialog._status_error, key="lu-first-start")

    around(dialog, "_finished", finished)
    after(dialog, "_render", status)
    status()


def watch(center, dialog):
    owner = dialog.parentWidget()
    while owner is not None and owner is not center.host:
        if hasattr(owner, "orbit_errors"):
            return
        owner = owner.parentWidget()
    if owner is None:
        return

    kind = type(dialog).__name__
    if kind == "LUInstallWizard":
        _wizard(center, dialog)
    elif kind in ("LUWorldUpdateDialog", "LUDockerUpdateDialog"):
        _update(center, dialog)
    elif kind == "ClientCopyDialog":
        def copied():
            if not dialog.close_requested and dialog.result_path is None and dialog.result_error:
                center.observed(dialog.windowTitle(), dialog.result_error)

        after(dialog, "_finished", copied)
    elif kind == "ExistingLUDialog":
        def checked():
            # Only a submitted check reaches this join, never an edit or a browse.
            if dialog._done and dialog._worker is None and dialog._result is not None:
                _, error = dialog._result
                if error:
                    center.observed(dialog.windowTitle(), error)

        after(dialog, "_finish", checked)
