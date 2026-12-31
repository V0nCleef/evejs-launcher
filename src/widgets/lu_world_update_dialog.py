"""Review, apply and roll back Living Universe world updates."""
from __future__ import annotations

from functools import partial
from threading import Event
import time
from pathlib import Path

from PyQt6.QtCore import QThread, QTimer, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton, QVBoxLayout,
)

from src.core.host import IS_LINUX
from src.utils import diagnostics
from src.core.lu_review_workspace import ReviewWorkspace
from src.core.lu_world_update import NativeMoveRequired, TOOL, read_world_version, recovery_pending, release_label
from src.core.lu_installation import InstallCancelled
from src.core.lu_world_move import NativeWorldMove
from src.core.lu_compatibility import supported
from src.core.lu_release_archive import download_lu_release
from src.i18n import translate_ui_phrase
from src.translations_installations import recovery_detail
from src.ui.motion import window_motion_enabled
from src.widgets.lu_update_dock import UpdateDock
from src.widgets.lu_package_trust import confirm_package
from src.widgets.localized_dialogs import LocalizedFileDialog, LocalizedMessageBox


class _UpdateWorker(QThread):
    progress = pyqtSignal(str)
    transfer = pyqtSignal(int, int)
    offered = pyqtSignal(str)

    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation
        self.backend = parent.BACKEND
        self.action = parent.action or "status"
        self.result = None
        self.error = None
        self.cancel = Event()
        self.started_at = time.monotonic()

    def checkpoint(self):
        if self.cancel.is_set():
            raise InstallCancelled("Review cancelled.")

    def report(self, message):
        self.checkpoint()
        self.progress.emit(message)

    def run(self):
        try:
            self.result = self.operation(self.report)
        except InstallCancelled as error:
            if not self.cancel.is_set():
                self.error = str(error)
                diagnostics.record(self.backend, self.action, self.started_at, error)
        except (OSError, ValueError) as error:
            self.error = str(error)
            diagnostics.record(self.backend, self.action, self.started_at, error)
        except Exception as error:
            self.error = f"The LU operation stopped ({type(error).__name__}): {error}"
            diagnostics.record(self.backend, self.action, self.started_at, error)
        else:
            # Docker still has to activate the verified result on the UI thread.
            if self.backend != "Docker" or self.action not in {"apply", "resume", "rollback", "return"}:
                diagnostics.record(self.backend, self.action, self.started_at)


def accepts_native_move(root):
    try:
        version = read_world_version(root)
        return (version.world_data_level == 2 and supported(version.evejs, version.world_data_level)
                and (root / "tools/lu-update/moveWorld.js").is_file())
    except (OSError, ValueError):
        return False


class WorldMoveDialog(QDialog):
    BACKEND = "Native"

    def __init__(self, target, parent, can_change=lambda: True):
        super().__init__(parent)
        self.setWindowTitle("Bring over a Living Universe world")
        self.resize(690, 480)
        self.target = target
        self.can_change = can_change
        self.worker = self.plan = self.mover = None
        self.attempted = self.moved = False
        layout = QVBoxLayout(self)
        hint = QLabel("Stop Game, Market and EVE first. Choose a backup copy of the complete LU 1.0.2 "
                      "Native server folder. Keep the original as a fallback. The destination must be "
                      "a new LU 1.0.3 installation you have never played.\n\nDestination  " + str(target))
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(hint)
        self.pick = QPushButton("Choose backup and preview…")
        self.pick.clicked.connect(self.choose)
        layout.addWidget(self.pick)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        layout.addWidget(self.details)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.run_button = QPushButton("Bring over world and market")
        self.run_button.setEnabled(False)
        self.run_button.clicked.connect(self.apply)
        buttons.addWidget(self.run_button)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.close_button)

    def choose(self):
        if self.worker or not self.can_change():
            return
        folder = LocalizedFileDialog.getExistingDirectory(self, "Choose the backup of your old LU server folder")
        if not folder:
            return
        self.plan = None
        target = self.target
        def preview(_progress):
            mover = NativeWorldMove(target)
            return mover, mover.preview(Path(folder))
        self._start("preview", preview, "Checking the old world and the new installation…")

    def apply(self):
        plan = self.plan
        if self.worker or not plan or not self.can_change():
            return
        box = LocalizedMessageBox
        if not plan.verify_only and box.question(self, "Confirm world migration",
                        f"Bring the world and market from {plan.source} into {plan.target}?\n\n"
                        "This changes the new folder. Keep both folders until you verify your pilots and market.",
                        box.StandardButton.Yes | box.StandardButton.No, box.StandardButton.No) != box.StandardButton.Yes:
            return
        if self.can_change():
            self.attempted = True
            self.plan = None
            mover = self.mover
            self._start("move-world", lambda _: mover.apply(plan),
                        "Copying and verifying the world and market. Keep both installations stopped…")

    def _start(self, action, operation, status):
        self.action = action
        for button in (self.pick, self.close_button, self.run_button):
            button.setEnabled(False)
        self.details.setPlainText(status)
        self.worker = _UpdateWorker(operation, self)
        self.worker.finished.connect(self._finished)
        self.worker.start()

    @pyqtSlot()
    def _finished(self):
        worker, self.worker = self.worker, None
        worker.wait()
        worker.deleteLater()
        self.close_button.setEnabled(True)
        if worker.error:
            self.details.setPlainText(worker.error)
        elif self.action == "preview":
            self.mover, self.plan = worker.result
            self.details.setPlainText(f"Source  {self.plan.source}\n\n{self.plan.report}")
            self.run_button.setText("Verify completed move" if self.plan.verify_only else
                                    "Resume move" if self.plan.resume else "Bring over world and market")
            self.run_button.setEnabled(True)
        else:
            self.moved = True
            self.details.setPlainText("World and market verified.\n\n" + worker.result)
        self.pick.setEnabled(not self.moved)

    def reject(self):
        if self.worker is None:
            super().reject()

    def closeEvent(self, event):
        if self.worker:
            event.ignore()
        else:
            super().closeEvent(event)


class LUWorldUpdateDialog(QDialog):
    BACKEND = "Native"
    REVIEW_SUMMARY = "Game and Market will be backed up before the update. You can review the full plan below."
    BUSY_LABELS = {
        "review": "Checking package",
        "apply": "Updating world",
        "rollback": "Restoring previous world",
        "rollback_review": "Checking rollback target",
        "recover": "Recovering world",
        "resume": "Activating verified world",
        "return": "Checking the original Docker world…",
        "confirm": "Confirming first start",
        "close": "Cleaning up",
        "previous": "Verifying the previous installation",
    }
    STATUS_LABELS = {"idle": "Choose an update package", "ready": "Ready to update",
                     "done": "Complete", "error": "Needs attention"}

    def __init__(self, updater, *, can_change, check_status_on_open=True, parent=None):
        super().__init__(parent)
        self.updater = updater
        self.can_change = can_change
        self.selection_current = lambda: True
        self._native_status = None
        self._status_error = ""
        self._checking_status = False
        self._queued_offer = None
        self._migration = None
        self.local_archive = None
        self.next_page = None
        self.previous_installation = None
        self.restored_installation = False
        self._recovery_release = None
        self.plan = None
        self.workspace = None
        self._owner = None
        self._retained = []
        self._pick_again = False
        self.worker = None
        self.action = ""
        self._display_root = updater.root
        self._reviewed_candidate = ""
        self._source_label = ""
        self._result = "idle"
        self.setWindowTitle(translate_ui_phrase("Update Living Universe"))
        self.setProperty("animationsEnabled", window_motion_enabled(parent))
        self.resize(830, 470)
        self.setStyleSheet("""
            QFrame#luUpdateHero, QFrame#luUpdateTile, QFrame#luUpdateStatus {
                background: #111a22;
                border: 1px solid #294350;
                border-radius: 6px;
            }
            QFrame#luUpdateHero { background: #0a151e; border-color: #2b5867; }
            QLabel#luUpdateTitle { color: #edf6fc; font-size: 24px; font-weight: 600; }
            QLabel#luUpdateCaption { color: #8dcbdc; font-size: 11px; font-weight: 600; }
            QLabel#luUpdatePath, QLabel#luUpdateNote { color: #a8becd; }
            QLabel#luUpdateVersion { color: #ecf5ff; font-size: 14px; font-weight: 600; }
            QProgressBar#luUpdateProgress { background: #0a151e; border: 0; border-radius: 3px; }
            QProgressBar#luUpdateProgress::chunk { background: #14d9f1; border-radius: 3px; }
            QPlainTextEdit#luUpdateDetails { background: #0c141c; color: #d0e1ec; border: 1px solid #294350; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        hero = QFrame(self)
        hero.setObjectName("luUpdateHero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(18, 5, 8, 5)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        heading.addStretch()
        heading.addWidget(self._label(f"{self.BACKEND.upper()} INSTALLATION", "luUpdateCaption"))
        heading.addWidget(self._label("Living Universe update", "luUpdateTitle"))
        self.path_label = self._label("", "luUpdatePath")
        self.path_label.setText(str(updater.root))
        heading.addWidget(self.path_label)
        heading.addStretch()
        hero_layout.addLayout(heading, 1)
        self.dock = UpdateDock(hero)
        hero_layout.addWidget(self.dock)
        layout.addWidget(hero)

        versions = QHBoxLayout()
        self.versions = self._version_tile(versions, "INSTALLED")
        self.candidate_value = self._version_tile(versions, "SELECTED UPDATE")
        layout.addLayout(versions)

        status_panel = QFrame(self)
        status_panel.setObjectName("luUpdateStatus")
        status_layout = QVBoxLayout(status_panel)
        status_layout.setContentsMargins(14, 10, 14, 10)
        status_layout.setSpacing(4)
        self.phase = self._label("", "luUpdateCaption")
        self.status = self._label("Check GitHub for a newer release or choose a local LU archive (.tar.zst).", "luUpdateNote")
        activity = QHBoxLayout()
        activity.addWidget(self.phase, 1)
        self.elapsed = self._label("", "luUpdateCaption")
        self.elapsed.setWordWrap(False)
        activity.addWidget(self.elapsed)
        status_layout.addLayout(activity)
        status_layout.addWidget(self.status)
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setObjectName("luUpdateProgress")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        status_layout.addWidget(self.progress_bar)
        self.clock = QTimer(self)
        self.clock.setInterval(500)
        self.clock.timeout.connect(self._tick)
        if self.BACKEND == "Native":
            startup_row = QHBoxLayout()
            self.startup_status = self._label("", "luUpdateNote")
            startup_row.addWidget(self.startup_status, 1)
            self.refresh_status_button = self._button(
                startup_row, "Refresh first-start status", self.refresh_status, "signalSecondary",
            )
            status_layout.addLayout(startup_row)
        sources = self._sources = QHBoxLayout()
        self.github_button = self._button(sources, "Check for updates", self.review_github, "signalSecondary")
        self.review_button = self._button(sources, "Browse local archives…", self.review, "signalSecondary")
        if self.BACKEND == "Native":
            self.move_button = self._button(sources, "Bring over a world…", self.bring_over, "signalSecondary")
            self.previous_button = self._button(sources, "Return to previous installation…",
                                                self._previous, "signalSecondary")
        sources.addStretch()
        status_layout.addLayout(sources)
        layout.addWidget(status_panel)

        self.details = QPlainTextEdit()
        self.details.setObjectName("luUpdateDetails")
        self.details.setReadOnly(True)
        self.details.setMaximumBlockCount(1500)
        self.details.setFixedHeight(118)
        self.details.hide()
        details_row = QHBoxLayout()
        self.details_button = self._button(details_row, "Show details", self._toggle_details, "compactGhost")
        self.details_button.setCheckable(True)
        details_row.addStretch()
        layout.addLayout(details_row)
        layout.addWidget(self.details)

        layout.addStretch()
        footer = self._footer = QHBoxLayout()
        self.rollback_button = self._button(footer, "Roll back…", self.rollback, "signalSecondary")
        self.recover_button = self._button(footer, "Recover interrupted update…", self.recover, "signalSecondary")
        self.confirm_button = self._button(footer, "Confirm first start", self.confirm, "signalSecondary")
        footer.addStretch()
        self.close_button = self._button(footer, "Close", self.reject, "ghost")
        self.next_button = self._button(footer, "Go to Home", self._continue, "signalPrimary")
        self.apply_button = self._button(footer, "Back up and update", self.apply, "signalPrimary")
        layout.addLayout(footer)
        self._render()
        if self.BACKEND == "Native" and check_status_on_open:
            self.refresh_status()

    def _version_tile(self, row, title):
        tile = QFrame(self)
        tile.setObjectName("luUpdateTile")
        layout = QVBoxLayout(tile)
        layout.setContentsMargins(14, 9, 14, 9)
        layout.setSpacing(4)
        layout.addWidget(self._label(title, "luUpdateCaption"))
        value = self._label("", "luUpdateVersion")
        layout.addWidget(value)
        row.addWidget(tile, 1)
        return value

    def _toggle_details(self, expanded):
        self.details.setVisible(expanded)
        self.details_button.setText(translate_ui_phrase("Hide details" if expanded else "Show details"))

    @staticmethod
    def _label(text, name=""):
        label = QLabel(translate_ui_phrase(text))
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label

    @staticmethod
    def _button(layout, text, action, style):
        button = QPushButton(translate_ui_phrase(text))
        button.setProperty("class", style)
        button.setAutoDefault(False)
        button.clicked.connect(action)
        layout.addWidget(button)
        return button

    def _tick(self):
        if self.worker is not None:
            seconds = int(time.monotonic() - self.worker.started_at)
            self.elapsed.setText(f"{translate_ui_phrase('Elapsed')}  {seconds // 60:02}:{seconds % 60:02}")

    @pyqtSlot(str)
    def _progress(self, message):
        if self.sender() is self.worker and not self.worker.cancel.is_set():
            self.progress_bar.setRange(0, 0)
            self._show_status(message)

    @pyqtSlot(int, int)
    def _transfer(self, received, total):
        if self.sender() is not self.worker:
            return
        percent = received * 100 // total
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(percent)
        if not self.worker.cancel.is_set():
            self.status.setText(f"{translate_ui_phrase('Downloading from GitHub')}  ·  {percent}%  ·  "
                                f"{received / 1048576:.1f} / {total / 1048576:.1f} MiB")

    @pyqtSlot(str)
    def _offered(self, build):
        if self.sender() is self.worker:
            self._reviewed_candidate = f"{release_label(build)} · GitHub"
            self.candidate_value.setText(self._reviewed_candidate)

    def _render(self):
        idle = self.worker is None
        interrupted = False
        skip_candidate = False
        try:
            if self.BACKEND == "Docker" and not self.changed:
                skip_candidate = getattr(self.updater, "can_return", False)
            if skip_candidate:
                current = translate_ui_phrase("Needs recovery")
            else:
                interrupted = self.BACKEND == "Native" and recovery_pending(self.updater.root)
                current = read_world_version(self._display_root).label
        except (OSError, ValueError) as error:
            current = str(error)
        self.versions.setText(current)
        candidate = translate_ui_phrase("Choose a package to compare versions")
        if self.action == "review":
            if self._reviewed_candidate:
                candidate = self._reviewed_candidate
            elif not idle:
                candidate = translate_ui_phrase("Checking GitHub…" if self._source_label == "GitHub"
                                                else "Checking local archive…")
        if self.plan:
            integrity = translate_ui_phrase("Checksum verified" if self.plan.checksum_verified else "No checksum supplied")
            source = translate_ui_phrase(self._source_label)
            self._reviewed_candidate = f"{self.plan.candidate.label}\n{source} · {integrity}"
            candidate = self._reviewed_candidate
        elif self.action.startswith("apply"):
            candidate = self._reviewed_candidate
            if self._result == "done":
                candidate = f"{current}\n{translate_ui_phrase('Update applied')}"
        self.candidate_value.setText(candidate)
        installed_tool = self.BACKEND == "Native" and (self.updater.root / TOOL).is_file()
        pending = bool(self._native_status and self._native_status.pending_backup)
        can_review = idle and not interrupted and not pending
        self.review_button.setEnabled(can_review)
        self.github_button.setEnabled(can_review)
        self.apply_button.setEnabled(can_review and self.plan is not None)
        migrate = self._migration is not None and can_review
        go_home = idle and not interrupted and (
            (pending and not self._can_confirm()) or (self.action == "apply" and self._result == "done" and not pending)
        )
        self.next_button.setText(translate_ui_phrase("Set up migration…" if migrate else "Go to Home"))
        self.next_button.setVisible(migrate or go_home)
        self.apply_button.setVisible(not (migrate or go_home or pending))
        self.rollback_button.setEnabled(idle and installed_tool and not interrupted)
        self.recover_button.setVisible(interrupted)
        self.recover_button.setEnabled(idle)
        self.confirm_button.setEnabled(idle and installed_tool and not interrupted and self._can_confirm())
        if self.BACKEND == "Native":
            self.previous_button.setVisible(self.previous_installation is not None)
            self.previous_button.setEnabled(idle and not interrupted)
            self.move_button.setVisible(self.previous_installation is None and accepts_native_move(self.updater.root))
            self.move_button.setEnabled(can_review and self.plan is None)
            self.refresh_status_button.setEnabled(idle and installed_tool)
            self.startup_status.setText(self._startup_status_text())
        reviewing = not idle and self.worker.action == "review"
        self.close_button.setText(translate_ui_phrase("Cancel review" if reviewing else "Close"))
        self.close_button.setEnabled(idle or reviewing and not self.worker.cancel.is_set())
        self.progress_bar.setVisible(not idle)
        self.elapsed.setVisible(not idle)
        if idle:
            self.clock.stop()
        elif not self.clock.isActive():
            self.progress_bar.setRange(0, 0)
            self._tick()
            self.clock.start()
        self.details_button.setEnabled(bool(self.details.toPlainText()))
        state = self._result if idle else "busy"
        if interrupted and idle:
            state = "error"
            self._show_status("Recover the interrupted update before starting Game and Market.")
        if self._checking_status:
            phase = "Checking installed update"
        elif migrate:
            phase = "World migration needed"
        elif pending and idle and not interrupted and state != "error":
            phase = "Ready to confirm" if self._can_confirm() else "First start needed"
        else:
            phase = self.BUSY_LABELS[self.action] if state == "busy" else self.STATUS_LABELS[state]
        self.phase.setText(translate_ui_phrase(phase))
        self.phase.setStyleSheet(f"color: {UpdateDock.COLORS[state]};")
        self.dock.set_state(state)

    def _continue(self):
        if self.worker is not None or not self.next_button.isVisible():
            return
        if self._migration is not None and not self.can_change():
            return
        self.next_page = "migration" if self._migration is not None else "home"
        self.reject()

    def _previous(self):
        if not self.previous_installation or self.worker or not self.can_change():
            return
        if self._ask("Return to previous installation",
                     "Switch back to the world as it was before migration? Progress made since then stays "
                     "in the newer folder. Neither folder will be deleted.") and self.can_change():
            self.plan = None
            self._start("previous", lambda _: self.previous_installation(), "Checking the previous Game and Market…")

    def bring_over(self):
        if self.worker or self.plan or not self.can_change():
            return
        dialog = WorldMoveDialog(self.updater.root, self, self.can_change)
        dialog.exec()
        if dialog.attempted:
            self.details.setPlainText(dialog.details.toPlainText())
            self.details_button.setChecked(True)
            self.refresh_status()
        dialog.deleteLater()

    def _can_confirm(self):
        return self._native_status is not None and self._native_status.can_confirm

    def _startup_status_text(self):
        if self._checking_status:
            return translate_ui_phrase("Reading the installed LU tool’s status…")
        if self._status_error:
            return self._status_error
        status = self._native_status
        if status is None:
            return ""
        if status.unfinished:
            return status.message or translate_ui_phrase("Recover the interrupted LU operation first.")
        if status.cleanup_pending:
            message = translate_ui_phrase("First start is confirmed. Retry confirmation to finish backup cleanup.")
        elif status.can_confirm:
            message = translate_ui_phrase("First start is verified. You can now confirm the update.")
        elif status.pending_backup is not None:
            message = status.startup_message or translate_ui_phrase("Waiting for a verified first start.")
            message += "\n" + translate_ui_phrase(
                "Close this window and use Start Stack on Home. Once your world is ready, return here and refresh first-start status."
            )
        else:
            message = translate_ui_phrase("No update is waiting for first-start confirmation.")
        if status.pending_backup is not None:
            message = f"{message}\n{translate_ui_phrase('Pending backup')} · {status.pending_backup}"
        if IS_LINUX and status.market_state in ("out-of-date", "not-built"):
            message += "\n" + translate_ui_phrase(
                "Market needs a build. Open Tools, then Linux installation and maintenance, and choose Build Market from source.",
            )
        return message

    def refresh_status(self):
        if self.BACKEND != "Native" or self.worker is not None or not (self.updater.root / TOOL).is_file():
            return
        self._native_status = None
        self._status_error = ""
        self._checking_status = True
        self.worker = _UpdateWorker(lambda _progress: self.updater.status(), self)
        self.worker.action = "status"
        self.worker.finished.connect(self._status_finished)
        self._render()
        self.worker.start()

    def _status_finished(self):
        worker, self.worker = self.worker, None
        self._checking_status = False
        self._native_status = worker.result
        if worker.error:
            self._status_error = translate_ui_phrase("First-start status is unavailable.") + "\n" + recovery_detail(worker.error)
        elif self._native_status.pending_backup and self._result != "error":
            self._show_status("Verify your world before confirming. The pre-update backup stays protected until confirmation.")
        elif self.action == "" and not self._status_error:
            self._show_status("Check GitHub for a newer release or choose a local LU archive (.tar.zst).")
        worker.deleteLater()
        self._render()
        offer, self._queued_offer = self._queued_offer, None
        if offer is not None and self.github_button.isEnabled() and not self._status_error:
            self.review_github_offer(offer)

    def _pick_archive(self):
        selection, _ = LocalizedFileDialog.getOpenFileName(
            self, "Choose a numbered LU update archive", "", "LU archives (*.tar.zst)"
        )
        if not selection:
            return None
        archive = Path(selection)
        try:
            digest = confirm_package(self, archive)
        except (OSError, ValueError) as error:
            LocalizedMessageBox.warning(self, "Verify Living Universe", str(error))
            return None
        return (archive, digest) if digest else None

    def _cleanup(self):
        if self.workspace is None:
            return
        path, owner = self.workspace, self._owner
        self.workspace = self._owner = None
        self.updater.review_created = None
        try:
            if owner is None or owner.path != path:
                raise ValueError("The temporary folder no longer matches this review.")
            if self.BACKEND == "Native" and recovery_pending(self.updater.root):
                raise ValueError("An interrupted operation may still need the previous files.")
            owner.remove()
        except (OSError, ValueError) as error:
            self._retained.append(path)
            if self.action == "close":
                raise ValueError(f"{error}\n{path}") from error

    def _stage_path(self):
        self._cleanup()
        self._owner = ReviewWorkspace(
            docker_parent=self.updater.root.parent if self.BACKEND == "Docker" else None,
        )
        self.workspace = self._owner.path
        self.updater.review_created = self._owner.created
        return self._owner.release

    def _show_status(self, source):
        self.status.setText(translate_ui_phrase(source))

    def _start(self, action, operation, status):
        if self.worker is not None:
            return
        self.action = action
        self._result = "idle"
        self._show_status(status)
        self.worker = _UpdateWorker(operation, self)
        self.worker.progress.connect(self._progress)
        self.worker.transfer.connect(self._transfer)
        self.worker.offered.connect(self._offered)
        self.worker.finished.connect(self._finished)
        self._render()
        self.worker.start()

    def review(self):
        if not self.can_change():
            return
        archive = self._pick_archive()
        if archive is None or not self.can_change():
            return
        self._begin_review(archive)

    def review_github(self):
        if self.can_change():
            self._begin_review(None)

    def review_github_offer(self, offer):
        if self._checking_status:
            self._queued_offer = offer
        elif self.github_button.isEnabled() and self.can_change():
            self._begin_review(None, offer)

    def _begin_review(self, archive, offer=None):
        if self.worker is not None or not self.review_button.isEnabled():
            return
        self._migration = None
        self.local_archive = archive[0] if archive else None
        self.plan = None
        self._recovery_release = None
        self._pick_again = False
        self._source_label = "GitHub" if archive is None else "Local archive"
        self._reviewed_candidate = ""
        self.details.clear()
        self.details_button.setChecked(False)
        self._toggle_details(False)
        self._start("review", partial(self._review_package, archive, offer), "Preparing the LU update archive…")

    def _review_package(self, archive, offer, progress):
        try:
            return self._preview(archive, offer, progress)
        except NativeMoveRequired as move:
            return move

    def _preview(self, archive, offer, progress):
        worker = self.worker
        release = self._stage_path()
        if archive is None:
            def accept(current):
                nonlocal offer
                worker.checkpoint()
                offer = current
                worker.offered.emit(current.version)
                installed = read_world_version(self.updater.root)
                if installed.lu == current.version and installed.commit == current.commit:
                    return False
                progress("Starting the GitHub download…")
                return True

            archive = download_lu_release(release.parent, progress=progress, offer=offer,
                                          accept_offer=accept, transfer=worker.transfer.emit)
            if archive is None:
                self._cleanup()
                return None
            # Finish registering the download before honouring a queued cancellation.
            self._owner.downloaded(archive, offer)
            progress("Checking the downloaded package and checksum…")
            return self.updater.preview(archive, release, progress=progress, offer=offer, cancel=worker.cancel)
        path, digest = archive
        return self.updater.preview(path, release, progress=progress, trusted_digest=digest, cancel=worker.cancel)

    def _ask(self, title, message):
        box = LocalizedMessageBox
        return box.question(self, title, message, box.StandardButton.Yes | box.StandardButton.No,
                            box.StandardButton.No) == box.StandardButton.Yes

    @staticmethod
    def _update_confirmation(plan, backup_note):
        question = translate_ui_phrase("Update {current} to {candidate}?").format(
            current=plan.current.label, candidate=plan.candidate.label,
        )
        return f"{question}\n\n{translate_ui_phrase(backup_note)}"

    def apply(self):
        plan = self.plan
        if plan is None or not self.can_change():
            return
        if not self._ask(
            "Back up and update Living Universe",
            self._update_confirmation(plan, "The LU tool backs up this world and its market before it changes any files."),
        ):
            return
        if self.plan is plan and self.can_change():
            self.plan = None
            self._recovery_release = plan.release
            self._start("apply", lambda progress: self.updater.apply(plan, progress=progress),
                        "Backing up and updating Living Universe…")

    def rollback(self):
        if self.worker is not None or not self.can_change():
            return
        self.plan = None
        self.action = "rollback_review"
        self.worker = _UpdateWorker(lambda _: self.updater.rollback_review(), self)
        self.worker.finished.connect(self._rollback_reviewed)
        self._show_status("Checking rollback target")
        self._render()
        self.worker.start()

    def _rollback_reviewed(self):
        from src.core.lu_rollback_target import CHANGED
        worker, self.worker = self.worker, None
        worker.deleteLater()
        self._result = "idle"
        self._show_status("Choose an update package")
        self._render()
        docker = self.BACKEND == "Docker"
        if not self.selection_current() or (docker and self.changed):
            return
        target = worker.result
        seen = self._native_status.pending_backup if self._native_status else None
        if worker.error or (seen and seen != target.name):
            self._result = "error"
            self.details.setPlainText(recovery_detail(worker.error or CHANGED))
            self.details_button.setChecked(True)
            self._toggle_details(True)
            self._show_status("The LU operation stopped. See the details below.")
            self._render()
            self.refresh_status()
            return
        if not self.can_change():
            return
        prompt = ("Switch to the world and market saved before the update? Progress in the newer world is kept separately."
                  if docker else "Return this world and market to the point before the last update? "
                  "The LU tool backs up progress made since then before replacing it.")
        box = LocalizedMessageBox(self)
        box.setWindowTitle(translate_ui_phrase("Roll back Living Universe"))
        box.setIcon(LocalizedMessageBox.Icon.Question)
        box.setTextFormat(Qt.TextFormat.PlainText)
        name = target.name
        if docker:
            from src.core.lu_docker import _project
            folder = Path(name)
            self.details.setPlainText(name)
            self.details_button.setEnabled(True)
            label = folder.name if len(folder.name) <= 28 else folder.name[:12] + "…" + folder.name[-12:]
            name = label + "\n" + _project(folder)
        box.setText(translate_ui_phrase(prompt) + "\n\n" + name)
        buttons = LocalizedMessageBox.StandardButton
        box.setStandardButtons(buttons.Yes | buttons.No)
        box.setDefaultButton(buttons.No)
        try:
            accepted = box.exec() == buttons.Yes
        finally:
            box.deleteLater()
        if (not accepted or self.worker is not None or self.action != "rollback_review"
                or not self.selection_current() or not self.can_change()):
            return
        if docker:
            self._start("rollback", lambda progress: self.updater.rollback(progress=progress, expected=target),
                        "Verifying the previous Docker world…")
        else:
            self._start("rollback", lambda _: self.updater.rollback(expected=target), "Backing up and rolling back…")

    def recover(self):
        if not self.can_change():
            return
        self.plan = None
        if self.worker is not None:
            return
        self.action = "recover"
        self.worker = _UpdateWorker(lambda _: self.updater.recovery_review(), self)
        self.worker.finished.connect(self._recovery_ready)
        self._render()
        self.worker.start()

    def _recovery_ready(self):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        self._render()
        if not self.selection_current():
            return
        if worker.error:
            self._result = "error"
            self.details.setPlainText(recovery_detail(worker.error))
            self.details_button.setChecked(True)
            self._toggle_details(True)
            self._render()
            return
        reviewed = worker.result
        if not reviewed.needs_archive:
            self._recovery_release = None
            self._pick_again = False
            operation = partial(self._recover, expected=reviewed)
        elif self._recovery_release is not None and (self._recovery_release / TOOL).is_file():
            operation = partial(self._recover, release=self._recovery_release, expected=reviewed)
        else:
            if not self._ask("Select the LU recovery archive",
                             "Choose the same LU archive that was used for the interrupted update."):
                return
            archive = self._pick_archive()
            if archive is None:
                return
            self._pick_again = True
            operation = partial(self._recover, archive=archive, expected=reviewed)
        if (self._ask("Recover Living Universe", "Let the LU tool recover the interrupted operation using its backup?")
                and self.can_change()):
            self._start("recover", operation, "Recovering the interrupted LU operation…")

    def _recover(self, progress, release=None, archive=None, *, expected):
        if archive is not None:
            release = self._stage_path()
            path, digest = archive
            self.updater.stage(path, release, progress=progress, trusted_digest=digest)
        return self.updater.recover(release, expected=expected)

    def confirm(self):
        if (self.worker is not None or not self._can_confirm() or recovery_pending(self.updater.root)
                or not self.selection_current()):
            return
        reviewed = self._native_status
        if not self._ask(
            "Confirm first start",
            "Mark the update as verified? The pre-update backup becomes eligible for normal backup cleanup.",
        ):
            return
        if (self.worker is not None or self._native_status is not reviewed or not self._can_confirm()
                or recovery_pending(self.updater.root) or not self.selection_current()):
            return
        backup = reviewed.pending_backup
        self._start("confirm", lambda _progress: self.updater.confirm(backup), "Confirming the updated world…")

    def _finished(self):
        worker, self.worker = self.worker, None
        action = self.action
        worker.deleteLater()
        if action == "previous" and not worker.error:
            self.restored_installation = True
            self.next_page = "home"
            self.reject()
            return
        if action == "review" and worker.cancel.is_set() and worker.error is None:
            self.plan = None
            self.reject()
            return
        if action == "close":
            if worker.error:
                self.next_page = None
                self.plan = None
                self._recovery_release = None
                self._result = "error"
                self.details.setPlainText(recovery_detail(worker.error))
                self.details_button.setChecked(True)
                self._toggle_details(True)
                self._show_status("Temporary update files could not be cleaned up. Close to keep them for review.")
                self.workspace = None
                self._render()
            else:
                super().reject()
            return
        if worker.error is not None:
            self._result = "error"
            self.details.setPlainText(recovery_detail(worker.error))
            self.details_button.setChecked(True)
            self._toggle_details(True)
            self._show_status(diagnostics.LEASE_HELP if diagnostics.reason(worker.error)[0] == "backup_lease_expired"
                              else "The LU operation stopped. See the details below.")
        elif action == "review" and isinstance(worker.result, NativeMoveRequired):
            self._migration = worker.result.candidate
            self._reviewed_candidate = self._migration.label
            self._result = "ready"
            self.details.setPlainText(str(worker.result))
            self._show_status("This version needs a separate folder. Keep a full copy of your stopped server. "
                              "Choose Set up migration, then Bring over a world after Native setup. Your original stays in place.")
        elif action == "review" and worker.result is None:
            self._result = "done"
            self._show_status("You already have the release marked Latest on GitHub. No download or update was needed.")
        elif action == "review":
            self._result = "ready"
            self.plan = worker.result
            self.details.setPlainText(self.plan.report)
            self._show_status(self.REVIEW_SUMMARY)
        else:
            self._result = "done"
            self.details.setPlainText(worker.result)
            self._show_status({
                "apply": ("Update applied. Check first-start status below." if self.BACKEND == "Native"
                          else "Update complete. Start Game and Market from Home to verify the new version."),
                "rollback": "Rollback complete. Start Game and Market from Home to verify the restored world.",
                "resume": "The verified Docker world is selected.",
                "return": "The original world and market are selected. Both copies were kept.",
                "recover": "Recovery complete. Check the resulting version before starting Game and Market.",
                "confirm": "First start confirmed.",
            }[action])
        if action in ("apply", "rollback", "recover") and worker.error is None:
            self._recovery_release = None
            self._pick_again = False
        elif action == "recover" and self.BACKEND == "Native" and (
                self._recovery_release is not None or self._pick_again):
            # A failed staged recovery must not retry the same path forever.
            self._recovery_release = None
            self._pick_again = True
            self.details.appendPlainText(translate_ui_phrase(
                "Select Recover again and choose the original LU archive."
            ))
        if worker.error is not None and self.workspace is not None:
            self.details.appendPlainText(str(self.workspace))
        if self._retained:
            self.details.appendPlainText(translate_ui_phrase(
                "The launcher kept these temporary folders. Check them before removing any files."
            ))
            self.details.appendPlainText("\n".join(map(str, self._retained)))
            self.details_button.setChecked(True)
            self._toggle_details(True)
        self._render()
        if action in ("apply", "rollback", "recover", "confirm") or (
            action == "review" and self._native_status is None and not self._status_error
        ):
            self.refresh_status()

    def reject(self):
        if self.worker is not None:
            if self.worker.action == "review":
                self.worker.cancel.set()
                self.close_button.setEnabled(False)
                self._show_status("Cancelling review. This window will close after the current step finishes safely.")
            return
        try:
            keep_release = recovery_pending(self.updater.root)
        except (OSError, ValueError):
            keep_release = True
        if self.workspace is None or keep_release:
            super().reject()
            return
        self._start("close", lambda _progress: self._cleanup(), "Removing temporary update files…")



class LUDockerUpdateDialog(LUWorldUpdateDialog):
    """Use the same review flow for separately installed Docker generations."""

    BACKEND = "Docker"
    REVIEW_SUMMARY = (
        "Game and Market will be tested on a copy. Your current world and market stay available for rollback."
    )

    def __init__(self, updater, *, can_change, can_recover, activate, parent=None):
        self.activate = activate
        self.can_recover = can_recover
        self.changed = False
        super().__init__(updater, can_change=can_change, parent=parent)
        self.confirm_button.hide()
        self.resume_button = self._button(self._footer, "Activate verified update…", self.resume, "signalPrimary")
        self._footer.insertWidget(2, self.resume_button)
        self.return_button = self._button(self._sources, "Return to original world…",
                                          self.return_original, "signalSecondary")
        self._sources.insertWidget(0, self.return_button)
        self._render()

    def _render(self):
        super()._render()
        idle = self.worker is None and not self.changed
        returnable = False
        try:
            interrupted = self.updater.interrupted
            resumable = interrupted and self.updater.can_resume
            returnable = interrupted and not self.changed and getattr(self.updater, "can_return", False)
        except (OSError, ValueError) as error:
            self.status.setText(recovery_detail(str(error)))
            idle, interrupted, resumable = False, False, False
        self.review_button.setEnabled(idle and not interrupted)
        self.github_button.setEnabled(idle and not interrupted)
        self.apply_button.setEnabled(idle and self.plan is not None and not interrupted)
        self.rollback_button.setEnabled(idle and not interrupted
                                        and bool(self.updater.settings.get("lu_docker_previous_root")))
        self.recover_button.setVisible(interrupted)
        self.recover_button.setEnabled(idle)
        if hasattr(self, "return_button"):
            self.return_button.setVisible(returnable)
            self.return_button.setEnabled(idle and returnable)
            self.review_button.setVisible(not returnable)
            self.github_button.setVisible(not returnable)
        if hasattr(self, "resume_button"):
            self.resume_button.setVisible(resumable and not self.changed)
            self.resume_button.setEnabled(idle)
        if interrupted and self.worker is None and not self.changed:
            self.phase.setText(translate_ui_phrase("Needs recovery"))
            self.dock.set_state("error")
            self._show_status(
                "The switch is incomplete. You can return to the original world. Both copies will be kept."
                if returnable else "Activate the verified Docker copy or recover to keep the current world."
                if resumable else "Recover the interrupted update before starting Game and Market."
            )

    def apply(self):
        plan = self.plan
        if plan is None or not self.can_change():
            return
        if self._ask(
            "Back up and update Living Universe",
            self._update_confirmation(
                plan, "The launcher keeps your current world and market for rollback and tests the update on a copy.",
            ),
        ) and self.plan is plan and self.can_change():
            self.plan = None
            self._start("apply", lambda progress: self.updater.apply(plan, progress=progress),
                        "Preparing the updated Docker world…")

    def recover(self):
        if self.worker is not None or self.changed or not self.can_recover():
            return
        try:
            selected_copy = bool(getattr(self.updater, "can_return", False))
            prompt = ("The new Docker copy is selected. Verify it and finish recording the switch?"
                      if selected_copy else "Keep the original Docker world selected and stop any services left by the interrupted update?")
            if not self._ask("Recover Living Universe", prompt):
                return
            if self.worker is not None or self.changed or not self.can_recover():
                return
            if selected_copy != bool(getattr(self.updater, "can_return", False)):
                raise ValueError("The saved Docker selection could not be confirmed.")
        except (OSError, ValueError) as error:
            self._render()
            self.status.setText(recovery_detail(str(error)))
            return
        self.plan = None
        self._start("recover", lambda _progress: self.updater.recover(), "Recovering the Docker world…")

    @staticmethod
    def _recovery_result(text):
        # Only the updater's successful return values have this contract.
        # Never pass the path itself through translation or rich text.
        if text == "The verified Docker update was already selected. Recovery is complete.":
            return translate_ui_phrase(text)
        for template in (
            "The previous Docker world is still selected. Any update files were kept in {path}",
            "The previous Docker world is still selected. The interrupted copy was kept in {path}",
        ):
            prefix = template.removesuffix("{path}")
            if text.startswith(prefix) and len(text) > len(prefix):
                return translate_ui_phrase(template).format(path=text[len(prefix):])
        return text

    def return_original(self):
        if self.worker is not None or self.changed or not self.can_recover():
            return
        try:
            if not self.updater.can_return:
                self._render()
                return
            summary = self.updater.return_summary
            if not isinstance(summary, str) or not summary.strip():
                raise ValueError("The saved Docker selection could not be confirmed.")
            box = LocalizedMessageBox(self)
            box.setIcon(LocalizedMessageBox.Icon.Question)
            box.setWindowTitle(translate_ui_phrase("Return to original world"))
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(summary + "\n\n" + translate_ui_phrase(
                "Select the original world and its market again? Both copies will be kept. The interrupted copy will not be used for rollback."
            ))
            buttons = LocalizedMessageBox.StandardButton
            box.setStandardButtons(buttons.Yes | buttons.No)
            box.setDefaultButton(buttons.No)
            try:
                accepted = box.exec() == buttons.Yes
            finally:
                box.deleteLater()
            if not accepted or self.worker is not None or self.changed or not self.can_recover():
                return
            if not self.updater.can_return or self.updater.return_summary != summary:
                raise ValueError("The saved Docker selection could not be confirmed.")
        except (OSError, ValueError) as error:
            self._result = "error"
            self.details.setPlainText(recovery_detail(str(error)))
            self.details_button.setChecked(True)
            self._toggle_details(True)
            self._render()
            return
        self.plan = None
        self._start("return", lambda progress: self.updater.return_original(progress=progress),
                    "Checking the original Docker world…")

    def resume(self):
        if self.can_change() and self._ask(
            "Activate verified update",
            "Check the updated world again and select it? The current world stays available for rollback.",
        ) and self.can_change():
            self.plan = None
            self._start("resume", lambda progress: self.updater.resume(progress=progress),
                        "Checking the verified Docker copy…")

    def _finished(self):
        worker = self.worker
        if self.action == "apply" and worker.error is None and self._owner is not None:
            self._owner.transferred = True
        if self.action == "recover" and worker.error is None and isinstance(worker.result, str):
            worker.result = self._recovery_result(worker.result)
        returning = self.action == "return"
        if self.action in {"apply", "resume", "rollback", "return"} and worker.error is None:
            try:
                if (not isinstance(worker.result, dict)
                        or returning != ("lu_recovery_return" in worker.result)):
                    raise ValueError("The saved Docker selection could not be confirmed.")
                if not (self.can_recover() if returning else self.can_change()):
                    raise ValueError("The installation selection changed during the update. The current profile was kept.")
                notice = self.activate(worker.result)
            except (OSError, ValueError) as error:
                worker.error = str(error)
            else:
                self.changed = True
                self._display_root = Path(worker.result["evejs_root"])
                self.path_label.setText(str(self._display_root))
                worker.result = translate_ui_phrase("Game and Market passed their startup checks. The previous world is available for rollback."
                                 if self.action in {"apply", "resume"} else "The previous world and its market are selected.")
                if returning:
                    worker.result = translate_ui_phrase("The original world and market are selected. Both copies were kept.")
                    if notice:
                        worker.error = translate_ui_phrase(notice)
                elif notice:
                    worker.result += "\n\n" + notice
                    self.details_button.setChecked(True)
                    self._toggle_details(True)
            diagnostics.record(self.BACKEND, self.action, worker.started_at, worker.error)
        super()._finished()

    def reject(self):
        if self.worker is not None:
            return super().reject()
        if self.workspace is None:
            QDialog.reject(self)
        else:
            self._start("close", lambda _progress: self._cleanup(), "Removing temporary update files…")
