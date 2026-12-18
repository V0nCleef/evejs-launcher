"""Per-window Orbit observers for playthrough operations with inline results."""
from error_sources import after, around


def _saves(center):
    host = center.host
    page = getattr(host, "_save_migration_page", None)
    bar = getattr(host, "_installation_bar", None)

    def outcome(original, request, outcome, detail="", **options):
        # Both pages use this untranslated sentinel for review and worker errors.
        # A partial Move leaves the source in place. Successful copies may also
        # include a settings summary, so detail alone does not mean failure.
        stopped = outcome == "Save Migration stopped"
        partial = request.move and options.get("warning", bool(detail))
        if not (stopped or partial):
            return original(request, outcome, detail, **options)
        route = f"{request.source.name} → {request.destination.name}"
        center.observed(outcome, f"{route}\n\n{detail}".strip())

    def registry():
        invalid = getattr(bar, "_displayed_entries", ()) is None
        reason = "Invalid installation registry" if invalid else ""
        if hasattr(host, "_save_migration_registry_snapshot") and not invalid:
            if host._save_migration_registry_snapshot is None and not page.busy:
                reason = page._status_source
        center.observed("Installation", reason, key="installation-registry")

    if page is not None:
        around(page, "_show_outcome", outcome)
    if bar is not None and hasattr(bar, "presentation_changed"):
        bar.presentation_changed.connect(registry)
        registry()


def _scripts(center, panel):
    controller = panel.controller

    def notice(message, details=""):
        if message:
            center.observed("Startup scripts", "\n\n".join(filter(None, (message, details))),
                            key="script-settings")

    def refreshed():
        # refresh() clears the label before attempting to read the store.
        # Only reset after that attempt, or a persistent fault will repeat.
        if not panel.notice_label.text():
            center.observed("Startup scripts", "", key="script-settings")

    def changed(root):
        if not root or root != panel._root_identity:
            return
        for identifier, row in tuple(panel.rows.items()):
            state, detail = controller.status(panel._root, identifier)
            if state == "FAILED":
                if detail.lstrip("-").isdigit():
                    detail = f"Exit code {detail}"
                message = f"{row.entry.name}\n{detail}".strip()
            else:
                message = ""
            center.observed("Startup scripts", message, key=f"script-{identifier}")

    def controller_error(root, message):
        # Attributed errors already pass through the panel's _notice.
        if not root:
            notice(message)

    after(panel, "_notice", notice)
    after(panel, "refresh", refreshed)
    controller.error.connect(controller_error)
    controller.changed.connect(changed)
    notice(panel.notice_label.text(), panel.notice_label.toolTip())


def _characters(center):
    # show_error is also used to clear prior results and validate input. Arm
    # the observer only while the launcher publishes an actual operation result.
    def publishing(title):
        def publish(original, *args, **kwargs):
            previous = getattr(center, "_character_result_title", None)
            center._character_result_title = title
            try:
                return original(*args, **kwargs)
            finally:
                center._character_result_title = previous
        return publish

    for method in ("_begin_character_creation_worker",
                   "_finish_character_creation_if_complete",
                   "_on_docker_character_creation_completed",
                   "_abort_docker_character_creation",
                   "_finalize_docker_character_creation"):
        around(center.host, method, publishing("New Character"))
    around(center.host, "_finish_overview_patch_if_complete", publishing("EVE Client Overview Patch"))


def install(center):
    _saves(center)
    _characters(center)
    scripts = getattr(getattr(center.host, "_mods_page", None), "startup_scripts", None)
    if scripts is not None:
        _scripts(center, scripts)


def watch(center, dialog):
    if dialog is getattr(center.host, "_new_character_dialog", None):
        def inline(message):
            title = getattr(center, "_character_result_title", None)
            if title and message and not center.host._close_in_progress:
                center.observed(title, message)

        after(dialog, "show_error", inline)
    elif type(dialog).__name__ == "DroneRecoveryDialog":
        from src.ui.drone_recovery import CLOSE_CLIENTS, TITLE

        def recovered():
            result = dialog._result
            if (dialog._finished and result is not None and result.error
                    and result.error != CLOSE_CLIENTS and dialog.selection_valid()):
                center.observed(TITLE, result.error)

        after(dialog, "_finish", recovered)
