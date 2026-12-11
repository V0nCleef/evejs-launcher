"""A manual handoff to the updater provided by EveJS or Linux Setup."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from src.core.evejs_compatibility import EveJSSetupRequired, require_completed_evejs_setup
from src.core.evejs_update_handoff import (
    LINUX_SETUP_URL, UPSTREAM_SUPPORT_URL, UpdateTarget, open_linux_setup,
    open_windows_updater, prepare_release,
)
from src.core.host import IS_LINUX
from src.core.mod_evejs_compatibility import installed_evejs_version
from src.core.save_backup import BACKUP_FILTER, BACKUP_SUFFIX, backup_save, suggested_backup_name
from src.core.save_migration import SaveInstallation
from src.widgets.localized_dialogs import LocalizedFileDialog

log = logging.getLogger(__name__)


class EveJSUpdateDialog(QDialog):
    def __init__(self, target: UpdateTarget, archive: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Update EveJS from ZIP")
        self.setMinimumWidth(530)
        self.target = target
        self.archive = archive
        self._release = None
        self._future = None
        self._open_attempted = False
        self._operation = ""
        self._stage = TemporaryDirectory(prefix="evejs-updater-handoff-")
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="EveJSUpdater")
        self._timer = QTimer(self, interval=100)
        self._timer.timeout.connect(self._operation_ready)

        layout = QVBoxLayout(self)
        self.description = QLabel(self)
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        self.description.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.description.setWordWrap(True)
        backend = "Managed Docker" if target.docker else "Native"
        self._scope = f"{backend} · EveJS {target.current_version}\n{target.root}\n\n{archive.name}"
        self.description.setText(self._scope)
        layout.addWidget(self.description)

        info = QLabel(self)
        info.setWordWrap(True)
        info.setText(
            "Choose “Update an existing installation” in Linux Setup, review its plan, and confirm there."
            if IS_LINUX else
            "The EveJS updater opens with the selected installation and release. "
            "Check the folder and backend there, then choose Preview or Update now."
        )
        layout.addWidget(info)
        self.backup = QCheckBox("I have a backup of this playthrough.", self)
        self.backup.toggled.connect(self._update_open_button)
        backup_row = QHBoxLayout()
        backup_row.addWidget(self.backup, 1)
        self.create_backup_button = QPushButton("Create Save Backup…", self)
        self.create_backup_button.clicked.connect(self._create_backup)
        backup_row.addWidget(self.create_backup_button)
        layout.addLayout(backup_row)

        self.status = QLabel("Verifying the release ZIP…", self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = QHBoxLayout()
        support = QPushButton("EveJS support", self)
        support.setToolTip("Use the EveJS support channel for updater and Setup errors. Include the updater log.")
        support.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(UPSTREAM_SUPPORT_URL)))
        buttons.addWidget(support)
        if IS_LINUX:
            releases = QPushButton("Linux Setup releases", self)
            releases.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(LINUX_SETUP_URL)))
            buttons.addWidget(releases)
        buttons.addStretch()
        self.close_button = QPushButton("Close", self)
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.close_button)
        self.open_button = QPushButton("Open Linux Setup" if IS_LINUX else "Open official updater", self)
        self.open_button.clicked.connect(self._open)
        buttons.addWidget(self.open_button)
        self.close_button.setDefault(True)
        layout.addLayout(buttons)
        self._run("prepare", prepare_release, self.archive, Path(self._stage.name))

    def _run(self, operation, action, *args, **kwargs):
        self._operation = operation
        self._future = self._worker.submit(action, *args, **kwargs)
        self.close_button.setEnabled(False)
        self.backup.setEnabled(False)
        self._update_open_button()
        self._timer.start()

    def _update_open_button(self):
        ready = self._future is None and self._release is not None and not self._open_attempted
        self.create_backup_button.setEnabled(ready)
        self.open_button.setEnabled(
            ready and self.backup.isChecked()
        )

    def _create_backup(self):
        settings = {"runtime_backend": self.target.backend, "game_port": self.target.game_port}
        if self.target.docker:
            target = self.target.docker
            settings.update(docker_compose_file=target.compose_file,
                            docker_project_name=target.project_name,
                            docker_control_policy=target.control_policy)
        installation = SaveInstallation(self.target.root.name, self.target.root, settings)
        name, _ = LocalizedFileDialog.getSaveFileName(
            self, "Create Save Backup", suggested_backup_name(installation), BACKUP_FILTER,
        )
        if not name:
            return
        path = Path(name if name.lower().endswith(BACKUP_SUFFIX) else name + BACKUP_SUFFIX)
        self._backup_path = path
        self.backup.setChecked(False)
        self.status.setText("Creating and verifying the Game and Market backup…")
        self._run("backup", backup_save, installation, path, expected_version=self.target.current_version)

    def _open(self):
        if not self.open_button.isEnabled():
            return
        self._open_attempted = True
        if IS_LINUX:
            self.status.setText("Opening the verified Linux Setup wizard. Keep this launcher open while it runs.")
            self._run("open", open_linux_setup, self.target, self.archive, Path(self._stage.name),
                      self._release.version)
        else:
            self.status.setText("Opening the official EveJS updater. Keep this launcher open while it runs.")
            self._run("open", open_windows_updater, self.target, self._release)

    def _operation_ready(self):
        if not self._future.done():
            return
        self._timer.stop()
        future, self._future = self._future, None
        try:
            result = future.result()
            if self._operation == "open":
                self._show_exit(result)
            elif self._operation == "backup":
                self.status.setText(
                    f"Backup verified for EveJS {result.version}.\n{self._backup_path}\n"
                    "This archive includes Game and Market. Back up external mod settings separately."
                )
                self.backup.setChecked(True)
            else:
                self._release = result
                self.description.setText(self._scope + f"\nVerified EveJS release {result.version}")
                self.status.setText("Release and updater checksums match the reviewed EveJS bundle.")
        except Exception as exc:
            self.status.setText(str(exc) or "The launcher could not open the updater.")
            log.warning("EveJS updater handoff failed (%s)", type(exc).__name__)
            if self._operation == "prepare":
                self._release = None
        finally:
            self.close_button.setEnabled(True)
            self.backup.setEnabled(not self._open_attempted)
            self._update_open_button()

    def _show_exit(self, code: int):
        try:
            require_completed_evejs_setup(self.target.root)
        except EveJSSetupRequired as exc:
            self.status.setText(str(exc) + " For setup errors, share the updater log with EveJS support.")
            return
        after = installed_evejs_version(self.target.root)
        if code:
            message = "The updater closed with an error. Share its log with EveJS support."
        elif after and after != self.target.current_version:
            message = f"EveJS now reports {after}. Check the updater log and verify your world before deleting backups."
        else:
            message = "The updater closed. The selected installation still reports the same EveJS version."
        self.status.setText(message)

    def done(self, result: int):
        if self._future is not None:
            return
        self._worker.shutdown()
        self._stage.cleanup()
        super().done(result)
