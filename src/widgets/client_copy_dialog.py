"""Pick an existing client and copy it without blocking the launcher."""
from pathlib import Path
from subprocess import SubprocessError
import threading

from PyQt6.QtCore import QDir, QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                             QLineEdit, QPushButton, QVBoxLayout)

from src.core.client_copy import create_client_copy
from src.core.host import IS_LINUX
from src.widgets.localized_dialogs import LocalizedFileDialog, LocalizedMessageBox
from src.widgets.client_copy_scan import ClientCopyScan


class ArtifactCleanupThread(QThread):
    def __init__(self, artifacts, parent):
        super().__init__(parent)
        self.artifacts = tuple(artifacts)
        self.errors = []

    def run(self):
        for artifact in reversed(self.artifacts):
            try:
                artifact.remove()
            except (OSError, ValueError, RuntimeError) as error:
                self.errors.append(f"{artifact.path}\n{error}")

    def report(self, parent):
        if self.errors:
            LocalizedMessageBox.warning(parent, "Some setup files were kept", "\n\n".join(self.errors))


class _CopyWorker(QThread):
    status = pyqtSignal(str)
    scan_progress = pyqtSignal(object, int, int)
    complete = pyqtSignal(object, str)

    def __init__(self, source, target, for_lu, certificate, parent):
        super().__init__(parent)
        self.source, self.target = source, target
        self.for_lu, self.certificate = for_lu, certificate
        self.cancel = threading.Event()
        self.artifact = None

    def _remember_artifact(self, artifact):
        self.artifact = artifact

    def run(self):
        try:
            path = create_client_copy(self.source, self.target, for_lu=self.for_lu,
                                      certificate=self.certificate, progress=self.status.emit,
                                      cancel=self.cancel, on_created=self._remember_artifact if self.for_lu else None,
                                      scan_progress=self.scan_progress.emit)
        except (OSError, ValueError, RuntimeError) as error:
            self.complete.emit(None, str(error))
        except SubprocessError as error:
            self.complete.emit(None, f'Client verification failed ({type(error).__name__}). Check the client tools and retry.')
        else:
            self.complete.emit(path, '')


def client_copy_panel(*, for_lu, available=True):
    """The same explanation in both setup flows, next to the action it describes."""
    from PyQt6.QtWidgets import QFrame
    source, target = ("EveJS Classic", "Living Universe") if for_lu else ("Living Universe", "EveJS Classic")
    panel = QFrame()
    panel.setObjectName("luAdvice")
    panel.setProperty("class", "wizardSection")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(15, 11, 15, 12)
    layout.setSpacing(8)
    def paragraph(text):
        item = QLabel(text)
        item.setWordWrap(True)
        item.setMinimumWidth(1)
        layout.addWidget(item)
    paragraph(f"<b>Already playing {source}?</b>")
    paragraph(f"You don’t need to download EVE again. We can make a separate copy of the small client folder "
              f"(TQ) for {target}. Your {source} setup stays as it is.")
    paragraph("Both copies use the same large graphics folder (ResFiles). <b>Keep that folder where it is.</b> "
              "We’ll check that the versions match before copying.")
    if not available and not (for_lu and IS_LINUX):
        paragraph("To enable copying, add a Classic playthrough with EVE build 3724492. "
                  "You can also browse to your own separate client below.")
    button = QPushButton(f"Create {target} TQ from {source}…")
    button.setAutoDefault(False)
    button.setEnabled(available)
    if IS_LINUX and for_lu and not available:
        panel.hide()
    layout.addWidget(button)
    return panel, button


class ClientCopyDialog(QDialog):
    def __init__(self, sources, destination, *, for_lu, certificate=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Create Living Universe client' if for_lu else 'Create EveJS client')
        self.resize(620, 240)
        motion_owner = parent
        while motion_owner is not None and motion_owner.property("animationsEnabled") is None:
            motion_owner = motion_owner.parentWidget()
        self.setProperty("animationsEnabled", motion_owner is None or motion_owner.property("animationsEnabled") is not False)
        self.for_lu = for_lu
        if for_lu:
            from .lu_setup_style import decorate
            decorate(self)
        self.certificate = certificate
        self.destination_name = destination.name if destination else (
            "EveJS-LU-Client" if for_lu else "EveJS-Classic-Client")
        self.result_path = None
        self.result_artifact = None
        self.cleanup_thread = None
        self.worker = None
        self.result_error = ''
        self.close_requested = False

        layout = QVBoxLayout(self)
        text = QLabel("Create a separate tq folder for this edition. The new client uses the existing ResFiles cache through a folder link. Keep that cache in place.")
        text.setWordWrap(True)
        layout.addWidget(text)

        layout.addWidget(QLabel('Copy files from'))
        self.sources = QComboBox()
        for source in sources:
            self.sources.addItem(f'{source.label} ({QDir.toNativeSeparators(str(source.tq))})', source)
        layout.addWidget(self.sources)

        layout.addWidget(QLabel('New client folder'))
        self.destination = QLineEdit(QDir.toNativeSeparators(str(destination)) if destination else "")
        self.destination.setPlaceholderText("Choose a new or empty folder for this client")
        from .lu_setup_style import path_font
        path_font(self.sources, self.destination)
        self.destination.setAccessibleName('New client folder')
        self.browse = QPushButton('Browse…')
        self.browse.clicked.connect(self._choose_destination)
        row = QHBoxLayout()
        row.addWidget(self.destination, 1)
        row.addWidget(self.browse)
        layout.addLayout(row)

        self.status = QLabel('The launcher will verify the files and check available space before copying.')
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.scan = ClientCopyScan(self) if for_lu else None
        if self.scan is not None:
            layout.addWidget(self.scan)
            self.scan.hide()
        if IS_LINUX and not for_lu:
            next_step = QLabel('Select this new client when setting up EveJS Classic in the launcher.')
            next_step.setWordWrap(True)
            layout.addWidget(next_step)
        self.controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.copy_button = self.controls.addButton('Create client copy', QDialogButtonBox.ButtonRole.ActionRole)
        self.copy_button.setEnabled(bool(sources))
        self.copy_button.clicked.connect(self._copy)
        self.controls.rejected.connect(self.reject)
        layout.addWidget(self.controls)

    def _choose_destination(self):
        parent = LocalizedFileDialog.getExistingDirectory(self, 'Choose where to put the new client')
        if parent:
            from src.core.lu_destination import suggested_folder
            self.destination.setText(QDir.toNativeSeparators(str(suggested_folder(parent, self.destination_name))))

    def _copy(self):
        if self.worker is not None:
            return
        if not self.destination.text().strip():
            self.status.setText("Choose a new client folder for the copy.")
            self.destination.setFocus()
            return
        self.result_error = ''
        self.close_requested = False
        for control in (self.sources, self.destination, self.browse, self.copy_button):
            control.setEnabled(False)
        self.worker = _CopyWorker(self.sources.currentData(), Path(self.destination.text().strip()),
                                  self.for_lu, self.certificate, self)
        self.worker.status.connect(self.status.setText)
        if self.scan is not None:
            self.worker.scan_progress.connect(self.scan.update_progress)
            self.scan.begin()
        self.worker.complete.connect(self._capture)
        self.worker.finished.connect(self._finished)
        self.worker.start()

    def _capture(self, result, error):
        self.result_path, self.result_error = result, error

    def _finished(self):
        if self.scan is not None:
            self.scan.finish(self.result_path is not None and not self.close_requested)
        self.result_artifact = self.worker.artifact
        self.worker.deleteLater()
        self.worker = None
        if self.close_requested and self.result_artifact is not None:
            self.status.setText("Removing the client copy created by this setup…")
            self.cleanup_thread = ArtifactCleanupThread((self.result_artifact,), self)
            self.cleanup_thread.finished.connect(self._cleanup_finished)
            self.cleanup_thread.start()
        elif self.result_path is not None:
            self.accept()
        elif self.close_requested:
            super().reject()
        else:
            self.status.setText(self.result_error)
            for control in (self.sources, self.destination, self.browse, self.copy_button):
                control.setEnabled(True)

    def _cleanup_finished(self):
        cleanup, self.cleanup_thread = self.cleanup_thread, None
        cleanup.report(self)
        cleanup.deleteLater()
        super().reject()

    def reject(self):
        if self.cleanup_thread is not None:
            return
        if self.worker is not None:
            self.close_requested = True
            self.worker.cancel.set()
            self.status.setText('Stopping the client copy…')
            return
        super().reject()
