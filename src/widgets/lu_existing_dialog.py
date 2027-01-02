"""Link an already prepared LU installation without running setup."""
from pathlib import Path
from PyQt6.QtCore import QEvent, QThread, pyqtSignal, Qt
from PyQt6.QtWidgets import QCheckBox, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton
from src.core.lu_authors import validate_existing_lu, verify_existing_lu_contents
from src.core.lu_setup_hold import LinkLine, link_feedback, link_stamp, require_managed_pair
from src.core.host import IS_LINUX
from src.widgets.localized_dialogs import LocalizedFileDialog as QFileDialog


class _CheckExistingLU(QThread):
    result_ready = pyqtSignal(object)

    def __init__(self, root, client, parent):
        super().__init__(parent)
        self.root, self.client = root, client
        self.docker = False

    def run(self):
        try:
            if self.docker:
                from src.core.lu_docker_link import review
                self.review = review(self.root, self.client)
                self.result_ready.emit((self.review.selection, None))
                return
            require_managed_pair(Path(self.root))
            result = validate_existing_lu(self.root, self.client)
            self.review = link_stamp(result.root, result.client)
            verify_existing_lu_contents(result.root)
            if link_stamp(result.root, result.client) != self.review:
                raise ValueError("The selected installation changed while linking.")
            self.result_ready.emit((result, None))
        except Exception as error:
            fallback = "dockerMismatch" if self.docker else ("linuxCheck" if IS_LINUX else "invalid")
            self.result_ready.emit((None, link_feedback(error, fallback)))


class ExistingLUDialog(QDialog):
    installation_selected = pyqtSignal(str, str)

    def __init__(self, parent=None, client="", clients=()):
        super().__init__(parent)
        self.resize(752, 432)
        self._worker = self._result = None
        self.public_source = None
        self._done = self._submitting = False
        self._edit_revision = 0
        self.check_folder = self.register_selection = None
        self._line = LinkLine("initial")
        box = QVBoxLayout(self)
        self.docker = QCheckBox()
        box.addWidget(self.docker)
        self.info = QLabel()
        self.info.setWordWrap(True)
        box.addWidget(self.info)
        self._fields = {}
        self.root_edit = self._row(box, "root", "")
        if clients:
            from PyQt6.QtWidgets import QComboBox
            self.clients = QComboBox()
            self.clients.setAccessibleName("Living Universe client")
            self.clients.addItem("Select a folder or reuse a Living Universe client…", "")
            for choice in clients:
                self.clients.addItem(choice.title, choice.tq)
            self.clients.currentIndexChanged.connect(lambda _: self.client_edit.setText(self.clients.currentData()))
            box.addWidget(self.clients)
        self.client_edit = self._row(box, "client", client)
        self.feedback = QLabel()
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.feedback.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.feedback.setWordWrap(True)
        self.feedback.setMinimumWidth(1)
        self.feedback.setProperty("i18nIgnore", True)
        box.addWidget(self.feedback)
        self.use_button = QPushButton()
        self.use_button.clicked.connect(self._check)
        box.addWidget(self.use_button)
        self.cancel = QPushButton()
        self.cancel.clicked.connect(self.reject)
        box.addWidget(self.cancel)
        self.docker.toggled.connect(self._edited)
        self.docker.toggled.connect(self.retranslate_ui)
        signal = getattr(getattr(parent, "_status_bar", None), "language_changed", None)
        if signal is not None:
            signal.connect(self.retranslate_ui)
        self.retranslate_ui()

        from .lu_setup_style import decorate
        decorate(self)

    def _row(self, box, key, value):
        label = QLabel()
        box.addWidget(label)
        row = QHBoxLayout()
        edit = QLineEdit(value)
        edit.textChanged.connect(self._edited)
        label.setBuddy(edit)
        row.addWidget(edit, 1)
        browse = QPushButton()
        browse.setAutoDefault(False)
        def choose():
            folder = QFileDialog.getExistingDirectory(self, label.text(), edit.text())
            if folder:
                edit.setText(folder)
        browse.clicked.connect(choose)
        row.addWidget(browse)
        box.addLayout(row)
        self._fields[key] = (label, edit, browse)
        return edit

    def _edited(self):
        self._edit_revision += 1
        if not self._worker and not self._submitting:
            self._show_line(LinkLine("initial"))

    def _show_line(self, line):
        self._line = line.current()
        self.feedback.setText(self._line)
        self.feedback.setAccessibleName(self._line)
        self._fit_lines()

    def _fit_lines(self):
        # A long playthrough name may need another row after translation.
        width = max(1, self.width() - self.layout().contentsMargins().left() - self.layout().contentsMargins().right())
        for label in (self.info, self.feedback):
            label.setMinimumHeight(max(1, label.heightForWidth(width)))
        self.layout().activate()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "cancel"):
            self._fit_lines()

    def retranslate_ui(self):
        self.setWindowTitle(LinkLine("title"))
        self.docker.setText(LinkLine("dockerLink"))
        docker = self.docker.isChecked()
        help_key = ("dockerLinuxHelp" if IS_LINUX else "dockerHelp") if docker else ("linux" if IS_LINUX else "info")
        self.info.setText(LinkLine(help_key))
        for key, (label, edit, browse) in self._fields.items():
            label.setText(LinkLine("dockerSetup" if key == "client" and docker and IS_LINUX else key))
            edit.setAccessibleName(label.text())
            browse.setText(LinkLine("browse"))
            browse.setAccessibleName(browse.text() + " " + label.text())
        self.use_button.setText(LinkLine("submit"))
        self.cancel.setText(LinkLine("cancel"))
        self._show_line(self._line)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange and hasattr(self, "cancel"):
            self.retranslate_ui()

    def _check(self):
        if self._worker or self._submitting:
            return
        try:
            root = self.root_edit.text().strip()
            if not Path(root).is_absolute() or ".." in Path(root).parts:
                raise ValueError(LinkLine("absolute"))
            # A common install layout keeps the launcher, server and client as
            # siblings. Only descend into an unambiguous LU server folder.
            from src.core.lu_authors import lu_source_registration
            from src.core.lu_installation import _check_plain
            selected = Path(root)
            if (not lu_source_registration(root) and not (selected / "config").exists()
                    and not (selected / ".evejs-linux.conf").exists()
                    and lu_source_registration(str(selected / "server"))):
                _check_plain(selected / "server")
                root = str(selected / "server")
                self.root_edit.setText(root)
            if IS_LINUX and not self.docker.isChecked() and self.client_edit.text().strip():
                # A supplied folder is still required to match TQ_PATH.
                from src.core.discovery import resolve_client_tq_path
                chosen = Path(self.client_edit.text().strip())
                if chosen == Path(root):
                    self.client_edit.clear()
                elif not resolve_client_tq_path(chosen) and resolve_client_tq_path(chosen/"client"):
                    self.client_edit.setText(str(chosen/"client"))
            from src.core.public_context import needs_public_install
            if needs_public_install(root):
                from PyQt6.QtWidgets import QMessageBox
                answer = QMessageBox.question(self, "Use the public LU release?",
                    "This looks like a development or unverified LU installation. "
                    "Keep its world and saves in place and set up the latest public release in a new folder?\n\n"
                    "You can reuse a compatible LU TQ. Nothing downloads until you confirm setup.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel)
                if answer == QMessageBox.StandardButton.Yes:
                    self.public_source = Path(root)
                    self.reject()
                return
            if self.check_folder:
                self.check_folder(root)
        except (ValueError, OSError, RuntimeError) as error:
            self._show_line(link_feedback(error))
            return
        self.use_button.setEnabled(False)
        self._show_line(LinkLine("dockerChecking" if self.docker.isChecked() else "checking"))
        self._result, self._done = None, False
        self._worker = _CheckExistingLU(root, self.client_edit.text().strip(), self)
        self._worker.docker = self.docker.isChecked()
        self._worker.revision = self._edit_revision
        self._worker.result_ready.connect(self._receive)
        self._worker.finished.connect(self._finished)
        self._worker.start()

    def _receive(self, result):
        if self._worker is not None and self.sender() is self._worker:
            self._result = result
            self._finish()

    def _finished(self):
        if self._worker is not None and self.sender() is self._worker:
            self._done = True
            self._finish()

    def _finish(self):
        if not self._done or self._result is None or self._worker is None:
            return
        worker, self._worker = self._worker, None
        worker.deleteLater()
        result, error = self._result
        self.use_button.setEnabled(True)
        if (worker.revision != self._edit_revision or
                (worker.root, worker.client) != (self.root_edit.text().strip(), self.client_edit.text().strip())):
            self._show_line(LinkLine("edited"))
            return
        if error:
            self._show_line(error)
            return
        self._submitting = True
        self.use_button.setEnabled(False)
        try:
            response = self.register_selection(result.root, result.client, worker.review) if self.register_selection else None
            if response is not True:
                self._show_line(response if isinstance(response, LinkLine) else LinkLine("busy"))
                return
            self.installation_selected.emit(result.root, result.client)
            self.accept()
        finally:
            self._submitting = False
            self.use_button.setEnabled(True)

    def reject(self):
        if self._worker or self._submitting:
            self._show_line(LinkLine("wait"))
            return
        super().reject()
