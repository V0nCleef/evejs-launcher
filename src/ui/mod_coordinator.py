"""Mod-page operations with one captured target and retained worker lifetime."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QObject, QThread, Qt, QTimer
from PyQt6 import sip

from src.core.mod_review_target import Review, recovery_options
from src.core.application_operations import active_mutations
from src.core.local_mod_packages import (
    ImportPreview, LocalModPackageError, LocalModPackages,
    RegistryRelocationPreview, RegistryRepairPreview,
)
from src.core.mod_contributions import ContributionStore, ConfigurationReview, ContributionConflict
from src.core.mod_inventory import ModInventory, load_mod_inventory, folder_key
from src.core.mod_updater_preservation import load_inventory_with_updater_protection
from src.core.mod_operations import ModOperationContext, change_mod_state, remove_local_mod, run_public_action
from src.core.mod_manifest import ActivationKind
from src.core.local_mod_replace import ZipReplacement, replace_zip, review_zip
from src.core.mod_settings import ModSettingsContext, ModSettingsSession, profile_identity, separate_settings_anchor
from src.core.mod_settings_schema import parse_settings_schema
from src.core.platform import get_eve_settings_path
from src.core.profiles import PROFILES_ROOT
from src.core.installation_profiles import client_profiles_root
from src.i18n import translate_ui_phrase, format_ui_phrase
from src.widgets.localized_dialogs import LocalizedInputDialog as QInputDialog, LocalizedMessageBox as QMessageBox, LocalizedFileDialog as QFileDialog
from src.widgets.mod_settings_dialog import ModSettingsDialog
from src.widgets.mod_conflict_dialog import ModConflictDialog
from src.workers.mod_operation_worker import ModOperationResult, ModOperationWorker
from src.workers.lifecycle import move_worker_to_thread

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _RegisterBeforeImport:
    root: Path
    source: Path
    source_preview: ImportPreview
    registry_preview: RegistryRelocationPreview
    runtime_signature: tuple[object, ...]


def _confirm_zip(parent, review: ZipReplacement) -> bool:
    tr = translate_ui_phrase
    dialog = QMessageBox(parent)
    dialog.setWindowTitle(tr("Replace local mod?"))
    dialog.setIcon(QMessageBox.Icon.Warning)
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    lines = [review.name, str(review.root / "mods" / review.folder)]
    if review.old_version and review.new_version:
        lines.append(f"{review.old_version} → {review.new_version}")
        if review.downgrade:
            lines.append(tr("This is an older version."))
        elif review.old_version == review.new_version:
            lines.append(tr("Same version, different files."))
    else:
        lines.append(tr("Matched by folder name only. Check that this ZIP is for the same mod."))
    lines.extend(["", tr("The entire mod folder will be replaced. Back up any settings or custom files inside it first."),
                  tr("The mod will stay enabled.") if review.enabled else tr("The mod will stay disabled."),
                  tr("Only install ZIPs from authors you trust.")])
    dialog.setText("\n".join(lines))
    confirm = dialog.addButton(tr("Replace mod"), QMessageBox.ButtonRole.AcceptRole)
    cancel = dialog.addButton(QMessageBox.StandardButton.Cancel)
    dialog.setDefaultButton(cancel)
    dialog.setEscapeButton(cancel)
    try:
        dialog.exec()
        return dialog.clickedButton() is confirm
    finally:
        dialog.deleteLater()


class ModCoordinator(QObject):
    """Own mod work until both its result and thread teardown have arrived."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._thread = self._worker = self._token = self._result = None
        self._finished = False
        self._presenting = False
        self._callback = None
        self._dialog: ModSettingsDialog | None = None
        self._page = None
        self._refresh_pending = False
        self._guided_import_pending: _RegisterBeforeImport | ZipReplacement | None = None
        self._guided_step_starting = False
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.timeout.connect(self.refresh)
        from .mod_update_controller import ModUpdateController
        self._updates = ModUpdateController(self)

    def attach(self, page):
        self._page = page
        self._updates.attach(page)
        page.configure_mod_requested.connect(self.configure)
        page.import_requested.connect(self.import_package)
        page.undo_requested.connect(self.undo_removal)
        page.recover_requested.connect(self.recover_packages)
        page.activation_requested.connect(self.activate)
        page.move_requested.connect(self.move)
        page.sort_requested.connect(self.sort_by_dependencies)
        page.helper_requested.connect(self.public_action)
        page.remove_mod_requested.connect(self.remove)
        page.registry_relocation_requested.connect(self.register_copied_registry)
        page.registry_repair_requested.connect(self.repair_registry)
        page.forget_compatibility_requested.connect(self.forget_compatibility_approvals)
        page.set_refresh_handler(self.refresh)

    def refresh(self):
        if (self._page is None or getattr(self.window, "_close_in_progress", False)
                or vars(self.window).get("_runtime_startup_deferred", False)):
            return
        if self._guided_import_pending is not None:
            self._refresh_pending = True
            return
        if not self._page._evejs_root.strip():
            self._page.show_inventory(ModInventory(self._page._evejs_root))
            self._updates.inventory_ready()
            return
        if self._token is not None or active_mutations(self.window):
            self._refresh_pending = True
            self._refresh_timer.start(500)
            return
        self._refresh_pending = False
        root = self._page._evejs_root
        backend = self._page._runtime_backend
        if self._updates.skip_missing():
            return
        # Read the same profile that _context uses, on the GUI thread.
        def profile():
            cfg = self.window._cfg
            return (cfg.get("evejs_root"), cfg.get("active_installation_profile"),
                    cfg.get("runtime_backend"), cfg.get("installation_kind"))
        captured = profile()
        selected_lu = captured[-1] == "living_universe" and Path(captured[0] or "") == Path(root)
        def present(result):
            if (root != self._page._evejs_root or backend != self._page._runtime_backend
                    or profile() != captured):
                self._refresh_pending = True
            elif self._updates.skip_missing():
                return
            elif result.success:
                self._page.show_inventory(result.value)
                if result.value.updater_warning:
                    self._page.operation_notice.setText(result.value.updater_warning)
                    self._page.operation_notice.show()
                self._updates.inventory_ready()
            else:
                self._page.operation_notice.setText(result.error)
                self._page.operation_notice.show()
        native = not self.window._docker_mode()
        self.run(lambda: load_inventory_with_updater_protection(root, native=native, selected_lu=selected_lu), present)

    def forget_compatibility_approvals(self):
        """Clear only local startup choices through the retained mod worker."""
        if self._page is None or not self._page._evejs_root.strip():
            return
        from src.core.mod_compatibility_approvals import LocalCompatibilityApprovals
        root = self._page._evejs_root

        def present(result):
            if root != self._page._evejs_root:
                return
            message = ("Local approvals forgotten. Mod files and author declarations were not changed."
                       if result.success else result.error)
            self._page.operation_notice.setText(translate_ui_phrase(message))
            self._page.operation_notice.show()

        self.run(lambda: LocalCompatibilityApprovals(root).forget(), present)

    def run(self, operation: Callable[[], object], callback: Callable[[ModOperationResult], None]) -> bool:
        if self._guided_import_pending is not None and not self._guided_step_starting:
            QMessageBox.information(
                self.window, "Add Mod",
                "Finish or cancel the selected package import before starting another mod operation.",
            )
            return False
        if self._token is not None or active_mutations(self.window) or getattr(self.window, "_close_in_progress", False):
            QMessageBox.information(self.window, "Operation In Progress", "Wait for the active operation to finish before changing mods.")
            return False
        token = object()
        thread = QThread(self)
        worker = ModOperationWorker(token, operation)
        move_worker_to_thread(worker, thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._completed)
        thread.finished.connect(self._thread_finished, Qt.ConnectionType.QueuedConnection)
        self._token, self._thread, self._worker = token, thread, worker
        self._callback, self._result, self._finished = callback, None, False
        self.window._mod_operation_request = token
        self.window._mod_operation_thread = thread
        self.window._set_operation_controls_busy(True)
        try:
            thread.start()
        except Exception as exc:
            if thread.isRunning():
                log.exception("Mod thread start raised after the thread became active")
                return True
            sip.delete(worker)
            self._result = ModOperationResult(token, False, error=str(exc))
            self._finished = True
            self._finish()
        return True

    def _completed(self, result):
        if isinstance(result, ModOperationResult) and result.token is self._token and self._result is None:
            self._result = result
            self._finish()

    def _thread_finished(self):
        self._finished = True
        if self._result is None:
            # Let an already queued terminal signal arrive before diagnosing it.
            QTimer.singleShot(0, self._missing_result)
        self._finish()

    def _missing_result(self):
        if self._token is not None and self._finished and self._result is None:
            self._result = ModOperationResult(self._token, False, error="The mod operation ended without a result. Refresh before retrying.")
            self._finish()

    def _finish(self):
        if self._presenting or not self._finished or self._result is None or self._token is None:
            return
        self._presenting = True
        result, callback, thread = self._result, self._callback, self._thread
        # Keep the shared operation reservation through any modal result UI.
        self._callback = None
        try:
            if callback is not None:
                callback(result)
        except Exception:
            log.exception("Could not present a completed mod operation")
        finally:
            self._token = self._thread = self._worker = self._result = None
            self._finished = False
            self._presenting = False
            self.window._mod_operation_request = None
            self.window._mod_operation_thread = None
            thread.deleteLater()
            self.window._set_operation_controls_busy(False)
            if getattr(self.window, "_close_in_progress", False):
                QTimer.singleShot(0, self.window._resume_requested_close)
            elif self._refresh_pending and self._guided_import_pending is None:
                self._refresh_timer.start(0)

    def _context(self, mod=None, *, include_client=True) -> ModOperationContext:
        if self._page is not None and not self._page._can_mutate():
            raise RuntimeError("Connect-only Docker mode cannot change mod or Compose state.")
        cfg = self.window._cfg
        root = Path(cfg["evejs_root"]).resolve(strict=True)
        client = Path(cfg["client_path"]).resolve(strict=True) if include_client and cfg.get("client_path") else None
        backend = "docker" if self.window._docker_mode() else "native"
        base_factory = None
        if backend == "docker":
            from src.core.runtime.docker_setup import build_compose_target
            from src.core.runtime.docker_mods import attach_docker_mod_override
            draft = self.window._docker_setup_draft()
            base_factory = lambda: build_compose_target(draft)
        context = ModOperationContext(root, client, backend, profiles_root=client_profiles_root(cfg, PROFILES_ROOT),
            docker_target_factory=self.window._docker_log_target_factory() if backend == "docker" else None,
            docker_target_identity=self.window._current_observed_docker_target_identity() if backend == "docker" else None,
            living_universe=cfg.get("installation_kind") == "living_universe",
            docker_base_target_factory=base_factory, docker_control_policy=draft.control_policy if base_factory else None)
        if mod is not None:
            context.capture(mod)
        return context

    def _operation_result(self, result):
        if not result.success and self._page is not None:
            self._page.suppress_next_inventory_feedback()
        self._refresh_pending = True
        if not result.success and isinstance(result.value, ConfigurationReview):
            retry = self._worker.operation
            dialog = ModConflictDialog(result.value, self.window)
            dialog.exec()
            plan = dialog.selected_plan
            dialog.deleteLater()
            if result.value.kind == "helper" and plan == result.value.preserve:
                # Keeping the existing files declines this proposed activation.
                # Retrying here would immediately show the same conflict again.
                return
            if plan is not None:
                def resume():
                    def commit_and_retry():
                        store = ContributionStore(plan.storage_root, allowed_roots={file.target.allowed_root for file in plan.files})
                        store.commit(plan)
                        return retry()
                    self.run(commit_and_retry, self._operation_result)
                QTimer.singleShot(0, resume)
            return
        if not result.success:
            QMessageBox.warning(self.window, "Mod Operation", result.error)
        elif hasattr(result.value, "state") and result.value.state != "ready":
            QMessageBox.information(self.window, "Mod Operation", result.value.message)
        elif hasattr(result.value, "message") and result.value.message:
            QMessageBox.information(self.window, "Mod Operation", result.value.message)

    def activate(self, mod, desired):
        log.info("Mod activation requested mod=%s version=%s enabled=%s", mod.id, mod.version, desired)
        try:
            context = self._context(mod)
        except Exception as exc:
            log.exception("Mod activation preflight failed mod=%s version=%s", mod.id, mod.version)
            QMessageBox.warning(self.window, "Mod Operation", str(exc))
            return
        self.run(lambda: change_mod_state(mod, desired, context), self._operation_result)

    def public_action(self, mod, action):
        log.info("Mod action requested mod=%s version=%s action=%s", mod.id, mod.version, action)
        try:
            context = self._context(mod)
        except Exception as exc:
            log.exception("Mod action preflight failed mod=%s version=%s action=%s", mod.id, mod.version, action)
            QMessageBox.warning(self.window, "Mod Operation", str(exc))
            return
        operation = (lambda: change_mod_state(mod, True, context)) if action == "install" else (lambda: run_public_action(mod, action, context))
        self.run(operation, self._operation_result)

    def import_package(self, kind):
        if self._guided_import_pending is not None:
            QMessageBox.information(
                self.window, "Add Mod",
                "Finish or cancel the selected package import before opening another package.",
            )
            return
        if self._token is not None or active_mutations(self.window) or (
            self._page is not None and self._page._lifecycle_busy
        ):
            QMessageBox.information(
                self.window, "Operation In Progress",
                "Wait for the active server or mod operation to finish before adding a mod.",
            )
            return
        try:
            context = self._context(include_client=False)
        except Exception as exc:
            QMessageBox.warning(self.window, "Mod Operation", str(exc))
            return
        root = context.evejs_root.resolve(strict=True)
        runtime_signature = self._import_runtime_signature()
        if kind == "zip":
            source, _filter = QFileDialog.getOpenFileName(self.window, "Add Mod ZIP", "", "ZIP archives (*.zip)")
        else:
            source = QFileDialog.getExistingDirectory(self.window, "Add Mod Folder")
        if not source:
            return
        if not self._import_target_is_current(root, runtime_signature):
            self._import_target_changed()
            return
        try:
            captured_source = Path(source).resolve(strict=True)
        except (OSError, TypeError, ValueError) as exc:
            QMessageBox.warning(self.window, "Add Mod", f"The selected package is no longer available. {exc}")
            return

        def prepare_import():
            packages = LocalModPackages(root)
            source_preview = packages.inspect(captured_source)
            inventory = load_mod_inventory(str(root))
            if inventory.relocation_preview is not None:
                return _RegisterBeforeImport(
                    root,
                    captured_source,
                    source_preview,
                    inventory.relocation_preview,
                    runtime_signature,
                )
            if inventory.registry_error:
                detail = inventory.registry_error
                if "belongs to another EveJS root" in detail:
                    raise LocalModPackageError(
                        "This folder contains mod setup from another EveJS folder, but it cannot be safely registered. "
                        "Refresh Mods and resolve its warning before importing."
                    )
                raise LocalModPackageError(
                    "Resolve the mod recovery warning on the Mods page before importing.\n\n"
                    + detail
                )
            if kind == "zip" and (review := review_zip(source_preview, context)):
                return review
            return packages.import_package(captured_source, enabled=False)

        def prepared(result: ModOperationResult) -> None:
            if result.success and isinstance(result.value, ZipReplacement):
                self._queue_zip_review(result.value, runtime_signature)
            elif result.success and isinstance(result.value, _RegisterBeforeImport):
                self._guided_import_pending = result.value
                # Let the preflight worker fully tear down before opening a
                # modal confirmation or starting the registration worker.
                QTimer.singleShot(0, lambda: self._confirm_registration_for_import(result.value))
            else:
                self._operation_result(result)

        self.run(prepare_import, prepared)

    def _queue_zip_review(self, review, signature):
        self._guided_import_pending = review
        QTimer.singleShot(0, lambda: self._replace_local_zip(review, signature))

    def _replace_local_zip(self, review, signature):
        started = False
        try:
            if getattr(self.window, "_close_in_progress", False):
                return
            if not self._import_target_is_current(review.root, signature):
                return self._import_target_changed()
            if not _confirm_zip(self.window, review):
                return
            if not self._import_target_is_current(review.root, signature):
                return self._import_target_changed()
            context = self._context(include_client=False)

            def guard():
                self._updates.guard(backend=context.backend)
                if Path(self.window._cfg["evejs_root"]).resolve(strict=True) != review.root:
                    raise RuntimeError("The selected installation changed. Select the ZIP again.")

            def completed(result):
                self._release_guided_import()
                if result.success:
                    self._updates.offers.clear()
                    log.info("Replaced local mod id=%s old=%s new=%s enabled=%s backend=%s",
                             review.mod_id, review.old_version, review.new_version, review.enabled, context.backend)
                self._operation_result(result)

            started = self._run_guided_step(lambda: replace_zip(review, context, guard=guard), completed)
        except Exception as exc:
            QMessageBox.warning(self.window, "Add Mod", str(exc))
        finally:
            if not started:
                self._release_guided_import(refresh=True)

    def _import_runtime_signature(self) -> tuple[object, ...]:
        page = self._page
        return (
            bool(self.window._docker_mode()),
            getattr(page, "_runtime_backend", None),
            getattr(page, "_docker_policy", None),
        )

    def _import_target_is_current(
        self,
        root: Path,
        runtime_signature: tuple[object, ...],
    ) -> bool:
        page = self._page
        if (
            getattr(self.window, "_close_in_progress", False)
            or self._token is not None
            or active_mutations(self.window)
        ):
            return False
        if page is not None and (
            page._lifecycle_busy
            or not page._can_mutate()
        ):
            return False
        try:
            configured_root = Path(self.window._cfg["evejs_root"]).resolve(strict=True)
            if configured_root != root:
                return False
            if page is not None and Path(page._evejs_root).resolve(strict=True) != root:
                return False
            return self._import_runtime_signature() == runtime_signature
        except (KeyError, OSError, TypeError, ValueError):
            return False

    def _import_target_changed(self) -> None:
        QMessageBox.information(
            self.window,
            "Add Mod",
            "The selected folder or launcher mode changed while choosing the package. Try adding the mod again.",
        )

    def _release_guided_import(self, *, refresh: bool = False) -> None:
        self._guided_import_pending = None
        if refresh:
            self._refresh_pending = True
        if (
            self._refresh_pending
            and self._token is None
            and not getattr(self.window, "_close_in_progress", False)
        ):
            self._refresh_timer.start(0)

    def _run_guided_step(
        self,
        operation: Callable[[], object],
        callback: Callable[[ModOperationResult], None],
    ) -> bool:
        self._guided_step_starting = True
        try:
            return self.run(operation, callback)
        finally:
            self._guided_step_starting = False

    def _confirm_registration_for_import(self, request: _RegisterBeforeImport) -> None:
        if getattr(self.window, "_close_in_progress", False):
            self._release_guided_import()
            return
        if not self._import_target_is_current(request.root, request.runtime_signature):
            self._import_target_changed()
            self._release_guided_import(refresh=True)
            return
        answer = QMessageBox.question(
            self.window,
            "Register Folder and Add Mod",
            "This EveJS folder looks like it was copied or moved. Register it here so the launcher can recognize mods it manages, then add the selected package disabled.\n\n"
            f"Selected package: {request.source.name}\n"
            f"Previously set up at: {request.registry_preview.saved_root}\n\n"
            "An exact backup will be kept. Existing mod files, settings, and enabled states will stay as they are.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            self._release_guided_import()
            return
        if getattr(self.window, "_close_in_progress", False):
            self._release_guided_import()
            return
        if not self._import_target_is_current(request.root, request.runtime_signature):
            QMessageBox.information(
                self.window,
                "Add Mod",
                "The selected folder or launcher mode changed. Nothing was changed; try adding the mod again.",
            )
            self._release_guided_import(refresh=True)
            return
        try:
            if request.source.resolve(strict=True) != request.source:
                raise OSError("The selected package path changed.")
        except (OSError, TypeError, ValueError):
            QMessageBox.warning(
                self.window, "Add Mod",
                "The selected package is no longer available. Nothing was changed; select it again.",
            )
            self._release_guided_import()
            return

        def register_then_continue():
            current = load_mod_inventory(str(request.root))
            preview = current.relocation_preview
            if (
                preview is None
                or preview.current_root != request.registry_preview.current_root
                or preview.registry_sha256 != request.registry_preview.registry_sha256
            ):
                raise LocalModPackageError(
                    "The folder's mod setup changed during confirmation. Refresh Mods and try adding the package again."
                )
            packages = LocalModPackages(request.root)
            if packages.inspect(request.source) != request.source_preview:
                raise LocalModPackageError(
                    "The selected package changed during confirmation. Nothing was imported; select it again."
                )
            return packages.relocate_registry(request.registry_preview.registry_sha256)

        def registered(result: ModOperationResult) -> None:
            if not result.success:
                if not getattr(self.window, "_close_in_progress", False):
                    QMessageBox.warning(self.window, "Add Mod", result.error)
                self._release_guided_import(refresh=True)
                return
            if getattr(self.window, "_close_in_progress", False):
                self._release_guided_import()
                return
            # Registration is the user's one confirmed step. Do not interrupt
            # the requested import with a redundant success dialog.
            QTimer.singleShot(0, lambda: self._continue_guided_import(request))

        def start_registration() -> None:
            if getattr(self.window, "_close_in_progress", False):
                self._release_guided_import()
                return
            if not self._import_target_is_current(request.root, request.runtime_signature):
                self._import_target_changed()
                self._release_guided_import(refresh=True)
                return
            if not self._run_guided_step(register_then_continue, registered):
                self._release_guided_import(refresh=True)

        QTimer.singleShot(0, start_registration)

    def _continue_guided_import(self, request: _RegisterBeforeImport) -> None:
        if getattr(self.window, "_close_in_progress", False):
            self._release_guided_import()
            return
        if not self._import_target_is_current(request.root, request.runtime_signature):
            self._import_target_changed()
            self._release_guided_import(refresh=True)
            return
        try:
            if request.source.resolve(strict=True) != request.source:
                raise OSError("The selected package path changed.")
        except (OSError, TypeError, ValueError):
            QMessageBox.warning(
                self.window, "Add Mod",
                "Registration finished, but the selected package is no longer available. Nothing was imported; select it again.",
            )
            self._release_guided_import(refresh=True)
            return

        try:
            context = self._context(include_client=False)
        except Exception as exc:
            self._release_guided_import(refresh=True)
            QMessageBox.warning(self.window, "Add Mod", str(exc))
            return

        def import_selected_package():
            inventory = load_mod_inventory(str(request.root))
            if inventory.relocation_preview is not None or inventory.registry_error:
                raise LocalModPackageError(
                    "Folder setup changed after registration. Refresh Mods and try adding the package again."
                )
            packages = LocalModPackages(request.root)
            if packages.inspect(request.source) != request.source_preview:
                raise LocalModPackageError(
                    "The selected package changed during registration. Nothing was imported; select it again."
                )
            if request.source.is_file() and (review := review_zip(request.source_preview, context)):
                return review
            return packages.import_package(request.source, enabled=False)

        def imported(result: ModOperationResult) -> None:
            if result.success and isinstance(result.value, ZipReplacement):
                self._queue_zip_review(result.value, request.runtime_signature)
                return
            self._release_guided_import()
            self._operation_result(result)

        if not self._run_guided_step(import_selected_package, imported):
            self._release_guided_import(refresh=True)

    def register_copied_registry(self, preview):
        """Explicitly register a validated copied registry to the selected root."""
        page = self._page
        if page is None or preview is None:
            return
        if self._guided_import_pending is not None:
            QMessageBox.information(
                self.window, "Add Mod",
                "Finish or cancel the selected package import before registering mods.",
            )
            return
        if not page._can_mutate():
            QMessageBox.warning(
                self.window, "Register Mods",
                "Connect-only Docker mode cannot change mod or Compose state.",
            )
            return
        if page._lifecycle_busy or self._token is not None or active_mutations(self.window):
            QMessageBox.information(
                self.window, "Operation In Progress",
                "Wait for the active server or mod operation to finish before registering mods.",
            )
            return

        def selected_root():
            configured = self.window._cfg.get("evejs_root") if hasattr(self.window, "_cfg") else None
            if not configured:
                return None
            try:
                root = Path(configured).resolve(strict=True)
                displayed = Path(page._evejs_root).resolve(strict=True)
                expected = Path(preview.current_root).resolve(strict=True)
            except (OSError, TypeError, ValueError):
                return None
            return root if root == displayed == expected else None

        captured_root = selected_root()
        if captured_root is None:
            QMessageBox.warning(
                self.window, "Register Mods",
                "The selected EveJS folder changed or is no longer available. Refresh Mods and review the copied registry again.",
            )
            return
        current_preview = page._inventory.relocation_preview
        if (
            current_preview is None
            or current_preview.current_root != preview.current_root
            or current_preview.registry_sha256 != preview.registry_sha256
        ):
            QMessageBox.warning(
                self.window, "Register Mods",
                "The copied mod registry preview is stale. Refresh Mods and review it again.",
            )
            return

        answer = QMessageBox.question(
            self.window,
            "Register Mods in This Folder",
            "Register mods in this EveJS folder?\n\n"
            "This folder looks like it was copied or moved from another EveJS location.\n"
            f"Previously set up at: {preview.saved_root}\n"
            f"Register here: {captured_root}\n\n"
            "An exact backup will be kept. Existing mod files, settings, and enabled states stay as they are.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        # A modal dialog can run a nested event loop. Recheck every captured
        # target and mutation gate immediately before queuing the worker.
        if selected_root() != captured_root:
            QMessageBox.warning(
                self.window, "Register Mods",
                "The selected EveJS folder changed while the confirmation was open. Nothing was changed; refresh Mods and review the registry again.",
            )
            return
        current_preview = page._inventory.relocation_preview
        if (
            current_preview is None
            or current_preview.current_root != preview.current_root
            or current_preview.registry_sha256 != preview.registry_sha256
        ):
            QMessageBox.warning(
                self.window, "Register Mods",
                "The copied mod registry preview changed while the confirmation was open. Nothing was changed; refresh Mods and review it again.",
            )
            return
        if not page._can_mutate():
            QMessageBox.warning(
                self.window, "Register Mods",
                "The current backend is read-only for mod changes. Nothing was changed.",
            )
            return
        if page._lifecycle_busy or self._token is not None or active_mutations(self.window):
            QMessageBox.information(
                self.window, "Operation In Progress",
                "An operation started during confirmation. Nothing was changed; wait for it to finish and try again.",
            )
            return

        def completed(result: ModOperationResult) -> None:
            if selected_root() != captured_root:
                self._refresh_pending = True
                return
            if result.success:
                QMessageBox.information(
                    self.window, "Mods Registered",
                    f"Mods are now registered for this EveJS folder.\n\nBackup: {result.value}",
                )
            else:
                QMessageBox.warning(self.window, "Register Mods", result.error)
            self._refresh_pending = True

        self.run(
            lambda: LocalModPackages(captured_root).relocate_registry(preview.registry_sha256),
            completed,
        )

    def repair_registry(self, preview):
        """Confirm the frozen metadata-only repair, then use the normal worker."""
        page = self._page
        if page is None or not isinstance(preview, RegistryRepairPreview):
            return
        if (self._guided_import_pending is not None or page._lifecycle_busy
                or self._token is not None or active_mutations(self.window)):
            QMessageBox.information(self.window, "Operation In Progress",
                                    "Wait for the active server or mod operation to finish before repairing ownership.")
            return
        signature = self._import_runtime_signature()

        def current_target():
            if getattr(self.window, "_close_in_progress", False) or not page._can_mutate():
                return None
            configured_root = self.window._cfg.get("evejs_root", "")
            if not isinstance(configured_root, str) or not configured_root.strip():
                return None
            try:
                configured = Path(configured_root).resolve(strict=True)
                displayed = Path(page._evejs_root).resolve(strict=True)
                expected = Path(preview.root).resolve(strict=True)
            except (OSError, TypeError, ValueError):
                return None
            if (configured != displayed or configured != expected
                    or page._inventory.registry_repair_preview != preview
                    or self._import_runtime_signature() != signature):
                return None
            return configured

        root = current_target()
        if root is None:
            QMessageBox.warning(self.window, "Repair Mod Ownership",
                                "The selected folder, runtime or repair preview changed. Nothing was changed; refresh Mods.")
            return
        missing = bool(preview.missing_folders)
        names = [folder[:96] for folder in preview.missing_folders] if missing else [
            folder[:96] for folder, _fingerprint in preview.package_fingerprints
        ]
        folders = "\n".join(names[:6])
        if len(names) > 6:
            folders += "\n" + format_ui_phrase("Additional folders: {count}", count=len(names) - 6)
        if missing:
            message = format_ui_phrase(
                "Clear registrations for {count} missing mod folders?\n\n{folders}\n\n"
                "Only launcher records for the listed folders will be cleared. An exact registry backup is kept.",
                folders=folders, count=len(preview.removed_record_ids),
            )
        else:
            message = format_ui_phrase(
                "Repair duplicate mod records?\n\nFolders: {folders}\n\nVerified redundant records: {count}\n\n"
                "Keep the matching owner, current mod order and enabled states. An exact backup is kept. "
                "Mod files, settings and saved data are not changed.",
                folders=folders, count=len(preview.removed_record_ids),
            )
        # A modal runs a nested event loop. Reserve this operation before
        # entering it so automatic inventory refreshes cannot steal the slot.
        review_token = object()
        self.window._mod_operation_request = review_token
        accepted = False
        try:
            answer = QMessageBox.question(self.window, "Repair Mod Ownership", message,
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                          QMessageBox.StandardButton.Cancel)
            accepted = answer == QMessageBox.StandardButton.Yes
            target_is_current = (
                current_target() == root and not page._lifecycle_busy and self._token is None
                and not active_mutations(self.window, exclude=("mod_operation",))
                and self.window._mod_operation_request is review_token
                and self._guided_import_pending is None
            )
        finally:
            if self.window._mod_operation_request is review_token:
                self.window._mod_operation_request = None
            if self._refresh_pending:
                self._refresh_timer.start(0)
        if not accepted:
            return
        if not target_is_current:
            QMessageBox.warning(self.window, "Repair Mod Ownership",
                                "The selected folder, runtime or repair preview changed. Nothing was changed; refresh Mods.")
            return

        def completed(result):
            self._refresh_pending = True
            if current_target() != root:
                return
            if result.success:
                QMessageBox.information(self.window, "Mod Ownership Repaired",
                                        format_ui_phrase(
                                            "Missing mod registrations were cleared.\n\nBackup: {path}" if missing else
                                            "Duplicate ownership records were repaired.\n\nBackup: {path}",
                                            path=str(result.value),
                                        ))
            else:
                QMessageBox.warning(self.window, "Repair Mod Ownership", result.error)

        self.run(lambda: LocalModPackages(root).repair_registry(preview), completed)

    def sort_by_dependencies(self):
        from src.core.mod_sorting import preview_mod_sort
        from src.widgets.mod_sort_dialog import ModSortDialog
        try:
            context = self._context(include_client=False)
        except Exception as exc:
            QMessageBox.warning(self.window, "Mod Operation", str(exc))
            return

        def present(result):
            if not result.success:
                self._operation_result(result)
                return
            dialog = ModSortDialog(result.value, self.window)
            dialog.exec()
            save = dialog.save_requested
            dialog.deleteLater()
            if save:
                # Release the preview worker's operation reservation first.
                QTimer.singleShot(0, lambda: self._save_sorted_order(result.value))

        self.run(lambda: preview_mod_sort(context.evejs_root, backend=context.backend), present)

    def _save_sorted_order(self, preview):
        from src.core.mod_sorting import apply_mod_sort
        try:
            context = self._context(include_client=False)
        except Exception as exc:
            QMessageBox.warning(self.window, "Mod Operation", str(exc))
            return

        def completed(result):
            self._operation_result(result)
            if result.success and self._page is not None:
                self._page.operation_notice.setText(translate_ui_phrase(
                    "Mod order saved. Use Apply & Restart when you are ready."))
                self._page.operation_notice.show()

        self.run(lambda: apply_mod_sort(preview, root=context.evejs_root, backend=context.backend,
            docker_managed=context.backend == "docker"), completed)

    def move(self, mod, amount):
        try:
            context = self._context(mod, include_client=False)
            mods = self._page.mods()
            index = next(i for i, item in enumerate(mods) if folder_key(item) == folder_key(mod))
            others = [i for i, item in enumerate(mods) if item.activation_kind is ActivationKind.LOADER_RENAME]
            position = others.index(index)
            destination = position + amount
            if not 0 <= destination < len(others):
                return
            other = others[destination]
            mods[index], mods[other] = mods[other], mods[index]
        except Exception as exc:
            QMessageBox.warning(self.window, "Mod Operation", str(exc))
            return
        self.run(lambda: LocalModPackages(context.evejs_root).set_order(mods), self._operation_result)

    def _review_changed(self):
        QMessageBox.warning(self.window, "Mod Operation", "The selected installation, service or mod changed. Refresh Mods and try again.")

    def remove(self, mod):
        if self._page is None or folder_key(mod) not in self._page._inventory.local_removable:
            self.window._on_mod_remove_requested(mod)
            return
        try:
            context = self._context()
            context.capture(mod, for_removal=True)
        except Exception as exc:
            QMessageBox.warning(self.window, "Mod Operation", str(exc))
            return
        review = Review.capture(self.window, self._page, context.evejs_root)
        if not review or not review.current(self.window, self._page):
            return self._review_changed()
        if QMessageBox.question(
            self.window, "Remove Mod",
            format_ui_phrase("Remove {mod}? Its folder will be kept for Undo Removal. Private settings are kept; shared changes are restored where ownership is recorded.", mod=mod.name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Yes:
            return
        if (not review.current(self.window, self._page)
                or folder_key(mod) not in self._page._inventory.local_removable):
            return self._review_changed()
        def remove_when_stopped():
            if mod.activation_kind in {ActivationKind.LOADER_RENAME, ActivationKind.JSON_BOOLEAN} and self.window._native_game_running(fail_closed=True):
                raise RuntimeError("Stop the game server before removing this mod, then try again.")
            return remove_local_mod(mod, context)
        self.run(remove_when_stopped, self._operation_result)

    def undo_removal(self):
        try:
            context = self._context(include_client=False)
            records = self._page._inventory.quarantined
            if not records:
                return
            review = Review.capture(self.window, self._page, context.evejs_root)
            if not review or not review.current(self.window, self._page):
                return self._review_changed()
            options = recovery_options(records)
            labels = list(options)
            selected, accepted = QInputDialog.getItem(self.window, "Undo Removal", "Choose a removed mod", labels, 0, False)
            if not accepted:
                return
            chosen = options.get(selected)
            if (chosen is None or not review.current(self.window, self._page)
                    or chosen not in self._page._inventory.quarantined):
                return self._review_changed()
            record_id = chosen.record_id
        except Exception as exc:
            QMessageBox.warning(self.window, "Mod Operation", str(exc))
            return
        self.run(lambda: LocalModPackages(context.evejs_root).restore(record_id), self._operation_result)

    def recover_packages(self):
        try:
            context = self._context(include_client=False)
        except Exception as exc:
            QMessageBox.warning(self.window, "Mod Operation", str(exc))
            return
        self.run(lambda: LocalModPackages(context.evejs_root).recover_pending(), self._operation_result)

    def configure(self, mod):
        if self._dialog is not None:
            self._dialog.raise_()
            self._dialog.activateWindow()
            return
        if not getattr(mod, "settings_schema", None):
            return
        try:
            if self._page is not None:
                self._context(mod, include_client=False)
            from src.core.profiles import account_profiles_root
            from src.core.host import IS_WINDOWS

            def selection():
                cfg = self.window._cfg
                fields = ("evejs_root", "active_installation_profile", "installation_kind",
                          "runtime_backend", "client_path", "client_settings_mode", "docker_control_policy",
                          "docker_project_name", "docker_compose_file")
                from copy import deepcopy
                return (tuple(cfg.get(k) for k in fields), cfg.get("shared_settings_folder"),
                        deepcopy(cfg.get("shared_settings_source")),
                        getattr(self.window, "_monitor_generation", 0),
                        self.window._current_observed_docker_target_identity()
                        if cfg.get("runtime_backend") == "docker_compose" else None)

            captured = selection()
            cfg = self.window._cfg
            selected = cfg.get("active_installation_profile", "default")
            world = next((entry["name"] for entry in cfg.get("installation_profiles", ())
                          if entry.get("id") == selected and entry.get("name")),
                         Path(cfg.get("evejs_root", "")).name or selected)
            stale = translate_ui_phrase("The selected EveJS installation changed. Refresh Mods and try again.")
            schema = parse_settings_schema(mod.settings_schema)
            scopes = sorted({field.scope for field in schema.fields})
            scope = scopes[0]
            if len(scopes) > 1:
                labels = [translate_ui_phrase("Global settings"), translate_ui_phrase("Profile settings")]
                chosen, accepted = QInputDialog.getItem(self.window, "Mod Settings", "Settings scope", labels, 0, False)
                if not accepted:
                    return
                scope = scopes[labels.index(chosen)]
            username = ""
            profile_root = settings_root = settings_anchor = None
            scope_label = translate_ui_phrase("Global settings")
            if scope == "profile":
                def roster():
                    return {a.username: getattr(a, "account_id", None)
                            for a in getattr(self.window, "_accounts", ()) if a.username}

                accounts = roster()
                names = sorted(a.username for a in self.window._picker_accounts() if a.username)
                if not names:
                    raise RuntimeError("No profiles are available for this EveJS installation.")
                username, accepted = QInputDialog.getItem(self.window, "Mod Settings", "Choose a profile", names, 0, False)
                if not accepted:
                    return
                if captured != selection():
                    raise RuntimeError(stale)
                profiles_root = client_profiles_root(self.window._cfg, PROFILES_ROOT)
                def account_folder():
                    rows = roster()
                    # Keep all accounts for path ambiguity checks, including hidden ones.
                    if (username not in rows or username not in accounts or rows[username] != accounts[username]
                            or username not in {a.username for a in self.window._picker_accounts()}):
                        raise RuntimeError(stale)
                    return account_profiles_root(profiles_root, username, rows, compact=True if IS_WINDOWS else None)

                account_root = account_folder()
                profile_root = account_root / username
                if (profile_root.parent != account_root or username in (".", "..") or not username
                        or profile_root.name != username):
                    raise RuntimeError("The selected profile path is invalid.")
                if any(file.base == "profile_settings" for file in schema.files):
                    if self.window._cfg.get("client_settings_mode", "separate") == "shared":
                        from src.core.shared_settings_profile import (
                            SharedSettingsSource, resolve_shared_profile_source, shared_profile_main_folder,
                        )
                        cfg = self.window._cfg
                        from src.core.groups import installation_group_identity
                        data_selection = getattr(self.window, "_data_selection", None)
                        storage_identity = installation_group_identity(cfg, data_selection) if data_selection is not None else ""
                        storage_options = ({"storage_identity": storage_identity,
                                            "storage_root": profiles_root.parent / "SharedProfiles"}
                                           if storage_identity.startswith("installation-groups:") else {})
                        target = (self.window._current_observed_docker_target_identity()
                                  if cfg.get("runtime_backend") == "docker_compose" else None)
                        if cfg.get("runtime_backend") == "docker_compose" and target is None:
                            raise RuntimeError("Choose a character profile for the current EveJS server.")
                        source = resolve_shared_profile_source(
                            profile_root / "tq", profiles_root.parent / "SharedSettings",
                            SharedSettingsSource.from_config(cfg.get("shared_settings_source")),
                            account_id=0, character_id=0, evejs_root=cfg["evejs_root"],
                            target_identity=target, initialize=False, **storage_options,
                        )
                        settings_root = shared_profile_main_folder(profile_root / "tq", source,
                            evejs_root=cfg["evejs_root"], target_identity=target, **storage_options)
                        settings_anchor = settings_root
                    else:
                        settings_root = get_eve_settings_path(str(profile_root / "tq"))
                        settings_anchor = separate_settings_anchor(settings_root)
                scope_label = format_ui_phrase("Profile: {profile}", profile=username)
            cfg = self.window._cfg
            def current_target():
                try:
                    return (captured == selection()
                            and (self._page is None or self._page._can_mutate())
                            and (scope != "profile" or account_folder() == account_root))
                except (OSError, ValueError, RuntimeError, AttributeError):
                    return False

            if not current_target():
                raise RuntimeError(stale)
            # The structural profile anchor may not exist before first login.
            # Preview from the existing launcher directory without creating it.
            preview = profile_root is not None and not profile_root.parent.parent.exists()
            client_settings = any(file.base not in {"mod", "evejs"} for file in schema.files)
            context = ModSettingsContext(
                Path(cfg["evejs_root"]), mod.path,
                Path(cfg["client_path"]) if client_settings and cfg.get("client_path") else None,
                profile_identity(profile_root) if profile_root is not None else "", profile_root, settings_root,
                profile_storage_root=PROFILES_ROOT.parent if preview else None,
                profile_settings_storage_root=settings_anchor,
            )
            if mod.evejs_root is not None and context.evejs_root != mod.evejs_root.resolve():
                raise RuntimeError("The selected EveJS installation changed. Refresh Mods and try again.")
        except Exception as exc:
            QMessageBox.warning(self.window, "Mod Settings", str(exc))
            return

        def present(result):
            if getattr(self.window, "_close_in_progress", False):
                return
            if not result.success:
                QMessageBox.warning(self.window, "Mod Settings", result.error)
                return
            if not current_target():
                QMessageBox.warning(self.window, "Mod Settings", stale)
                return
            session = result.value
            dialog = ModSettingsDialog(
                mod.name, session.fields, session.values, scope_label=scope_label, parent=self.window,
                layout=session.layout, layout_error=session.layout_error,
            )
            self._dialog = dialog

            def save(values):
                if not current_target():
                    dialog.show_error(stale)
                    return
                current = dialog.property("settingsSession")
                dialog.set_saving(True)
                keep_existing = False

                def saved(outcome):
                    nonlocal keep_existing
                    if outcome.success and isinstance(outcome.value, ConfigurationReview):
                        if not current_target():
                            dialog.show_error(stale)
                            return
                        review = outcome.value
                        chooser = ModConflictDialog(review, dialog)
                        chooser.exec()
                        plan = chooser.selected_plan
                        keep_existing = plan is review.preserve
                        chooser.deleteLater()
                        if plan is None:
                            dialog.set_saving(False)
                        else:
                            def apply_choice():
                                if self._dialog is not dialog or not current_target():
                                    dialog.show_error(stale)
                                    return
                                if not self.run(lambda: current.apply_review(review, plan), saved):
                                    dialog.show_error(translate_ui_phrase("Wait for the active operation to finish before changing mods."))
                            QTimer.singleShot(0, apply_choice)
                    elif outcome.success:
                        dialog.setProperty("settingsSession", outcome.value)
                        dialog.mark_saved(outcome.value.values)
                        # The worker only used its frozen session. A roster arrival
                        # can change where the next login reads its preferences.
                        if scope == "profile" and not current_target():
                            template = ('Kept existing settings for {account} in {world}. The selection changed. Reopen settings to continue.'
                                        if keep_existing else
                                        'Saved settings for {account} in {world}. The selection changed. Reopen settings to continue.')
                            dialog.status_label.setTextFormat(Qt.TextFormat.PlainText)
                            dialog.status_label.setText(format_ui_phrase(
                                template, account=username, world=world))
                    else:
                        dialog.show_error(outcome.error)

                def save_or_review():
                    nonlocal current
                    if preview and current.context is context and current._changed_fields(values):
                        # Write only under the normal anchor used by client preparation.
                        # Retain the original declaration and observed values for conflict checks.
                        from dataclasses import replace
                        from src.core.mod_contributions import _bounded_path
                        current._check_declaration()
                        anchor = profile_root.parent.parent
                        _bounded_path(anchor / ".scope", context.profile_storage_root, create_parents=True)
                        bound = replace(context, profile_storage_root=anchor)
                        current = replace(current, context=bound, targets={
                            f.id: bound.target(f) for f in schema.files if f.id in current.targets})
                    try:
                        return current.save(values)
                    except ContributionConflict:
                        return current.review_save(values)
                if not self.run(save_or_review, saved):
                    dialog.show_error(translate_ui_phrase("Wait for the active operation to finish before changing mods."))

            dialog.setProperty("settingsSession", session)
            dialog.save_requested.connect(save)
            dialog.finished.connect(lambda _code: self._release_dialog(dialog))
            dialog.show()

        self.run(lambda: ModSettingsSession.open(context, mod.settings_schema, scope=scope, manifest_path=mod.manifest_path), present)

    def _release_dialog(self, dialog):
        if self._dialog is dialog:
            self._dialog = None
        dialog.deleteLater()

    def close_settings(self) -> bool:
        """Let the form protect its draft before the parent window closes."""
        dialog = self._dialog
        if dialog is None:
            return True
        dialog.reject()
        return self._dialog is None
