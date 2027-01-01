"""LU development wizard; author setup stays interactive and explicit."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import os
import threading
import time

from src.utils import diagnostics
from .lu_sandbox_flow import setup_pages, translate_pages, line
from .lu_package_trust import confirm_package

from PyQt6.QtCore import QEvent, QSize, QThread, QTimer, Qt, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
                            QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget, QWizard, QWizardPage)

from src.widgets.localized_dialogs import LocalizedFileDialog as QFileDialog
from src.widgets.client_copy_dialog import ArtifactCleanupThread
from src.widgets.ui_translation import register_translatable_widget_tree, set_translatable_text
from src.i18n import translate_ui_phrase

from src.core.host import IS_LINUX
from src.core.lu_destination import empty_folder, suggested_folder
from src.core.lu_setup_hold import HELD, notice, refuse_setup
from src.core.lu_docker import COMPOSE_NAME, check_docker_inputs, setup_docker_world

from src.core.lu_installation import (
    DevelopmentDownload, GITHUB_SOURCE, PACKAGE_SOURCE, PACKAGE_SUFFIXES,
    download_development, install_from_package, launch_author_setup, load_download,
    record_setup_exit, resolve_linux_parent, resume_development, validate_destination,
)
from src.core.lu_inputs import (InstallationInputs, SetupCheck, check_install_inputs,
    require_install_inputs, prepare_development, verify_prepared_install, NATIVE_CLIENT_CONFIG, STATIC_RECEIPT)


def label(text, *, heading=False):
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setWordWrap(True)
    if heading:
        item.setProperty("setupHeading", True)
    return item


def _scrolling_page_layout(page: QWizardPage) -> QVBoxLayout:
    """Keep wizard navigation outside the scrollable page body."""
    body = QWidget()
    layout = QVBoxLayout(body)
    layout.setContentsMargins(0, 0, 8, 0)

    scroll = QScrollArea(page)
    scroll.setObjectName("luWizardPageScroll")
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(body)
    page._body_scroll = scroll

    page_layout = QVBoxLayout(page)
    page_layout.setContentsMargins(0, 0, 0, 0)
    page_layout.addWidget(scroll)
    return layout


class _DownloadThread(QThread):
    progress = pyqtSignal(str)
    result_ready = pyqtSignal(object)

    def __init__(self, target, parent):
        super().__init__(parent)
        self.target = target
        self.cancel = threading.Event()
        self.inputs = parent.inputs
        self.backend = parent.backend
        self.artifact = parent._created_artifacts.get(target)
        self.client_artifact = None
        self.package = parent.package
        self.trusted_digest = parent.trusted_digest
        self.sandbox = parent.sandbox_review
        self.resuming = parent.resuming

    def _remember_artifact(self, artifact):
        self.artifact = artifact

    def _prepare_client(self, release):
        if IS_LINUX:
            from src.core.lu_linux_client import prepare
        else:
            from src.core.lu_windows_client import prepare
        self.inputs = prepare(self.inputs, self.backend, self.target, release,
                              self.progress.emit, self.cancel, self._remember_client)

    def _remember_client(self, artifact):
        self.client_artifact = artifact

    def run(self):
        started = time.monotonic()
        try:
            if HELD:
                refuse_setup()
            if self.backend == "native":
                require_install_inputs(self.inputs)
            options = {"cancel": self.cancel, "progress": self.progress.emit}
            if self.resuming != (self.sandbox is None):
                raise ValueError(line("changed"))
            if self.resuming:
                if not os.path.lexists(self.target):
                    raise ValueError(line("changed"))
            else:
                self.sandbox.check_destination()
                if self.inputs.extracted is not None:
                    options["prepare_client"] = self._prepare_client
            if self.package is not None:
                archive, sha256_file = self.package
                result = install_from_package(self.target, archive, sha256_file=sha256_file,
                                              trusted_digest=self.trusted_digest,
                                              on_created=self._remember_artifact, sandbox=self.sandbox, **options)
            elif self.resuming:
                result = resume_development(self.target, **options)
            else:
                result = download_development(self.target, on_created=self._remember_artifact, sandbox=self.sandbox, **options)
            if self.backend == "native":
                try:
                    prepare_development(self.target, self.inputs, **options)
                finally:
                    if self.artifact is not None:
                        self.artifact = self.artifact.with_prepared_files((NATIVE_CLIENT_CONFIG, STATIC_RECEIPT))
            diagnostics.record(self.backend, "download", started)
            self.result_ready.emit((result, ''))
        except Exception as error:
            if not self.cancel.is_set():
                diagnostics.record(self.backend, "download", started, error)
            detail = str(error)[:500]
            if self.client_artifact is not None and self.artifact is None:
                try:
                    self.client_artifact.remove()
                    self.client_artifact = None
                except (OSError, ValueError, RuntimeError) as cleanup:
                    detail += f" Kept the new client at {self.client_artifact.path}. {cleanup}"
            self.result_ready.emit((None, detail))


class _SetupActionThread(QThread):
    result_ready = pyqtSignal(object)
    progress = pyqtSignal(str)

    def __init__(self, action, target, code, parent):
        super().__init__(parent)
        self.action, self.target, self.code = action, target, code
        self.backend = parent.backend
        self.inputs = parent.inputs
        self.skip_firewall = parent.setup_page.skip_firewall.isChecked()
        self.trading = parent.setup_page.trading.isChecked()

    def run(self):
        started = time.monotonic()
        action = "start" if self.action == "start" else "setup"
        try:
            if HELD:
                refuse_setup()
            if self.action == "linux_native":
                from src.core.lu_linux_native import setup
                setup(self.target, self.inputs, self.progress.emit)
                result = {"code": 0, "message": "Linux Native is ready. Choose Finish to add this world."}
            elif self.action == "docker":
                result = setup_docker_world(self.target, self.inputs, trading=self.trading, progress=self.progress.emit)
            elif self.action == 'start':
                require_install_inputs(self.inputs)
                from src.core.lu_setup_pair import require_pair
                from src.core.discovery import resolve_client_tq_path
                require_pair(self.target, resolve_client_tq_path(self.inputs.client_path))
                result = launch_author_setup(self.target, client=resolve_client_tq_path(self.inputs.client_path),
                                             reuse=self.inputs.reuse is not None, skip_firewall=self.skip_firewall)
            else:
                record_setup_exit(self.target, self.code)
                message = verify_prepared_install(self.target, self.inputs) if self.code == 0 else ''
                if self.code == 0 and self.inputs.reuse:
                    from src.core.lu_reuse import enroll
                    enroll(self.target, self.inputs, self.progress.emit)
                result = {'code': self.code, 'message': message}
            diagnostics.record(self.backend, action, started, self.code or None)
            self.result_ready.emit((result, ''))
        except Exception as error:
            diagnostics.record(self.backend, action, started, error)
            self.result_ready.emit((None, str(error)[:500]))


class _PrerequisiteThread(QThread):
    result_ready = pyqtSignal(object)

    def __init__(self, existing, backend, parent):
        super().__init__(parent)
        self.existing = existing
        self.backend = backend
        self.server = parent.destination_page.path_edit.text().strip()

    def run(self):
        started = time.monotonic()
        try:
            if not self.server:
                raise ValueError("Choose a new folder for the Living Universe server.")
            if self.existing.extracted is not None and not self.existing.extracted.destination.strip():
                raise ValueError("Choose a new folder for the Living Universe client.")
            check = check_docker_inputs if self.backend == "docker" else check_install_inputs
            if self.backend == "linux_native":
                from src.core.lu_linux_native import check_inputs as check
            if self.existing.extracted is not None:
                if IS_LINUX:
                    from src.core.lu_linux_client import plan
                else:
                    from src.core.lu_windows_client import plan
                    from src.core.lu_docker_records import windows_python
                    windows_python()
                from src.core.lu_docker import DockerCommandRunner, _require_local_docker
                plan(self.existing, self.backend, Path(self.server).expanduser())
                if self.backend == "docker":
                    _require_local_docker(DockerCommandRunner(), Path.home())
                result = SetupCheck(True, "EVE files checked. Client copy is ready to prepare.")
            else:
                result = check(self.existing)
        except (ValueError, OSError, RuntimeError) as error:
            result = SetupCheck(False, str(error)[:500])
        except Exception:
            result = SetupCheck(False, 'Could not check the selected release and client files.')
        if not result.ok and self.existing.client_path and self.server:
            diagnostics.record(self.backend, "check", started, result.message)
        self.result_ready.emit(result)


class DestinationPage(QWizardPage):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner=owner
        self.setTitle(translate_ui_phrase("1. Choose your setup"))
        self.setSubTitle(translate_ui_phrase(
            "Create a new Native or Docker world. To import a prepared world, choose Use existing LU setup on Home."
            if IS_LINUX else "Living Universe includes the EveJS server and market."
        ))
        layout = _scrolling_page_layout(self)
        layout.setSpacing(6)
        layout.addWidget(label("Where should Living Universe come from?", heading=True))
        self.source_combo = QComboBox(self)
        self.source_combo.setAccessibleName("Living Universe install source")
        self.source_combo.addItem("Latest stable release  ·  Daghie/living-universe", GITHUB_SOURCE)
        self.source_combo.addItem(translate_ui_phrase("Install from file"), PACKAGE_SOURCE)
        layout.addWidget(self.source_combo)
        from src.core.public_lu_release import WEB
        self.github_link = QLabel(
            f'<a href="{WEB}" style="color:#67baff;text-decoration:underline;">GitHub</a>', self)
        self.github_link.setTextFormat(Qt.TextFormat.RichText)
        self.github_link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse |
                                                 Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.github_link.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.github_link.setToolTip(WEB)
        self.github_link.setAccessibleName("Living Universe on GitHub")
        self.github_link.linkActivated.connect(lambda _url: QDesktopServices.openUrl(QUrl(WEB)))
        layout.addWidget(self.github_link, 0, Qt.AlignmentFlag.AlignLeft)
        self.source_help = label("")
        layout.addWidget(self.source_help)

        self.package_box = QWidget(self)
        package_layout = QVBoxLayout(self.package_box)
        package_layout.setContentsMargins(0, 0, 0, 0)
        self.package_edit = self.path_row(package_layout, "LU archive (.tar.zst)", "", self.browse_package)
        self.package_edit.setClearButtonEnabled(True)
        self.sha_edit = self.path_row(package_layout, "Checksum file (.sha256)", "", self.browse_sha)
        self.sha_edit.setPlaceholderText("Detected automatically beside the archive")
        self.sha_edit.setClearButtonEnabled(True)
        self.package_edit.textChanged.connect(lambda _text: self.sha_edit.clear())
        layout.addWidget(self.package_box)
        self.source_combo.currentIndexChanged.connect(self._source_changed)
        self._source_changed()

        layout.addSpacing(10)
        layout.addWidget(label("How should the server run?", heading=True))
        self.backend_combo = QComboBox(self)
        self.backend_combo.setAccessibleName("How should the server run?")
        if not IS_LINUX:
            self.backend_combo.addItem("Directly on Windows (Native)", "native")
        self.backend_combo.addItem("Docker", "docker")
        if IS_LINUX:
            self.backend_combo.addItem("Directly on Linux (Native)", "linux_native")
        layout.addWidget(self.backend_combo)
        self.client_picker = QComboBox()
        self.client_picker.setAccessibleName("Reuse LU client")
        self.client_picker.addItem("Select a dedicated LU client…", None)
        for choice in owner.clients:
            self.client_picker.addItem(f"Reuse LU client  ·  {choice.title}", choice)
        self.backend_help = label("")
        layout.addWidget(self.backend_help)
        layout.addSpacing(10)
        self.path_edit = self.path_row(
            layout, "New Living Universe server folder", "", self.browse, heading=True,
            hint=label("Choose an empty folder for the server, or a parent folder to create EveJS-LU inside it."),
        )
        self.path_edit.setPlaceholderText("Choose where to install the new server")
        layout.addSpacing(10)
        layout.addWidget(label("Living Universe client", heading=True))
        layout.addWidget(label("You supply the EVE client. Classic and Living Universe need separate TQ folders."))
        from PyQt6.QtWidgets import QRadioButton
        self.use_existing = QRadioButton("Use an existing Living Universe TQ")
        self.use_separate = QRadioButton("Set up a separate TQ for Living Universe")
        self.use_existing.setChecked(bool(owner.clients))
        self.use_separate.setChecked(not owner.clients)
        layout.addWidget(self.use_existing)
        layout.addWidget(self.use_separate)
        layout.addWidget(self.client_picker)
        self.client_picker.setVisible(bool(owner.clients))
        from .client_copy_dialog import client_copy_panel
        self.copy_panel, self.reuse = client_copy_panel(for_lu=True, available=bool(owner.copy_sources))
        self.reuse.clicked.connect(self._copy_client)
        layout.addWidget(self.copy_panel)
        layout.addSpacing(10)
        prompt = "EVE client files"
        self.client_help = label("")
        self.client_edit = self.path_row(
            layout, prompt, owner.inputs.client_path,
            lambda: self.browse_input(self.client_edit, prompt), heading=True, hint=self.client_help,
        )
        if IS_LINUX:
            self._linux_fields(layout)
        else:
            self.extracted_panel = QFrame()
            self.extracted_panel.setObjectName("luAdvice")
            box = QVBoxLayout(self.extracted_panel)
            self.copy_edit = self.path_row(
                box, "New LU client folder", "", self._browse_copy, heading=True,
                hint=label("For fresh EVE files, choose an empty folder for the new copy. "
                           "Keep the original files in place to share ResFiles. "
                           "If your TQ is already prepared for EveJS, leave this field blank."),
            )
            self.copy_edit.setPlaceholderText("Choose where to create the new LU client")
            self.copy_edit.setClearButtonEnabled(True)
            self.copy_edit.textChanged.connect(owner.inputs_changed)
            layout.addWidget(self.extracted_panel)
        layout.addSpacing(10)
        self.check_button = QPushButton("Check files")
        self.check_button.clicked.connect(owner.start_input_check)
        layout.addWidget(self.check_button)
        self.prerequisite_status = label("Choose your EVE copy, then click Check files.")
        layout.addWidget(self.prerequisite_status)
        self.copied_confirmed = QCheckBox("This client is reserved for Living Universe.")
        self.copied_confirmed.toggled.connect(self.completeChanged.emit)
        layout.addWidget(self.copied_confirmed)
        self.backend_combo.currentIndexChanged.connect(self._backend_changed)
        self.acknowledged = QCheckBox(self)
        self._show_backend_help()
        self.acknowledged.toggled.connect(self.completeChanged.emit)
        layout.addWidget(self.acknowledged)
        self.feedback=label('')
        layout.addWidget(self.feedback)
        layout.addStretch()
        self.client_edit.textChanged.connect(owner.inputs_changed)
        self.path_edit.textChanged.connect(owner.inputs_changed)
        self.client_picker.currentIndexChanged.connect(self._select_client)
        self.use_existing.toggled.connect(self._mode_changed)
        self._client_consent()

    def _linux_fields(self, layout):
        from src.core.lu_linux_client import find_proton, steam_paths
        steam, proton = steam_paths()
        self.extracted_panel = QFrame()
        self.extracted_panel.setObjectName("luAdvice")
        box = QVBoxLayout(self.extracted_panel)
        self.copy_edit = self.path_row(
            box, "New LU client folder", "", self._browse_copy, heading=True,
            hint=label("Choose an empty folder for the new LU client and Proton profile. "
                       "Keep the original files in place to share ResFiles."),
        )
        self.steam_edit = self.path_row(box, "Steam folder", steam,
                                      lambda: self.browse_input(self.steam_edit, "Choose Steam folder"))
        self.proton_edit = self.path_row(box, "Proton executable", proton, self._browse_proton)
        self.proton_edit.setPlaceholderText("Select the proton file in a Steam Proton or GE-Proton folder")
        self.steam_edit.editingFinished.connect(
            lambda: self.proton_edit.setText(find_proton(self.steam_edit.text())) if not self.proton_edit.text() else None)
        self.copy_edit.setPlaceholderText("Choose a separate folder for the new client")
        for field in (self.copy_edit, self.steam_edit, self.proton_edit):
            field.textChanged.connect(self.owner.inputs_changed)
        self.client_edit.textChanged.connect(self._show_copy_fields)
        layout.addWidget(self.extracted_panel)

    def _browse_copy(self):
        path = QFileDialog.getExistingDirectory(self, "Choose an empty folder or parent for the LU client")
        if path:
            self.copy_edit.setText(str(suggested_folder(path, "EveJS-LU-Client")))

    def _browse_proton(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose the proton executable", self.steam_edit.text(), "Proton (proton)")
        if path:
            self.proton_edit.setText(path)

    def _show_copy_fields(self):
        selected = self.client_edit.text().strip()
        from ..core.lu_linux_client import prepared_folder
        prepared = bool(prepared_folder(selected))
        self.extracted_panel.setVisible(self.use_separate.isChecked() and not prepared)

    def _mode_changed(self):
        if not IS_LINUX:
            self.copy_edit.clear()
        self.client_picker.setCurrentIndex(0)
        self.client_picker.setVisible(self.use_existing.isChecked() and bool(self.owner.clients))
        self.client_edit.clear()
        self.acknowledged.setChecked(False)
        self._show_backend_help()
        self._client_consent()
        self.owner.inputs_changed()

    def _client_consent(self):
        self.copied_confirmed.setText(
            "Reuse this LU client and allow setup to add local certificate trust."
            if self.use_existing.isChecked() else "This separate TQ is reserved for Living Universe.")

    def _select_client(self):
        choice = self.client_picker.currentData()
        self.client_edit.setReadOnly(choice is not None)
        self.client_edit.setText(choice.selection if choice else "")
        self.copied_confirmed.setChecked(False)
        self._client_consent()
        self.owner.inputs_changed()
        if choice:
            self.prerequisite_status.setText("Only the client is shared. Saves, Market and server folders stay separate. Click Check files.")

    def _show_backend_help(self):
        existing = self.use_existing.isChecked()
        if existing:
            example = "~/Games/EveJS-LU-Client" if IS_LINUX else r"D:\EVE-LU-Client\tq"
            help_text = ("Choose the prepared LU client folder, the LU server folder or its parent. "
                         "To play that world, choose Use existing LU setup on Home." if IS_LINUX else
                         "Choose your existing LU tq folder. If you copied it from Classic, select the LU copy.")
            help_text += " Saves and markets stay separate."
        elif IS_LINUX:
            example = "~/Games/EVE-Copy/tq  or  ~/Games/EVE-Copy"
            help_text = ("Select tq itself or the folder containing tq, ResFiles and index_tranquility.txt. "
                         "A prepared Linux client also works. No separate installer is required.")
        else:
            example = r"D:\EVE-Copy\tq  or  D:\EVE-Copy"
            help_text = ("Select tq itself or the folder containing both tq and ResFiles. "
                         "Use a separate copy. Never select the live game or Classic TQ.")
        self.client_edit.setPlaceholderText(example)
        set_translatable_text(self.client_help, help_text)
        self.client_edit.setAccessibleDescription(self.client_help.text())
        if hasattr(self, "reuse"):
            self.copy_panel.setVisible(not existing and (not IS_LINUX or self.reuse.isEnabled()))
        if IS_LINUX:
            self._show_copy_fields()
        else:
            self.extracted_panel.setVisible(not existing and self.backend_combo.currentData() == "docker")
        if self.backend_combo.currentData() == "linux_native":
            set_translatable_text(self.backend_help, "Setup runs here. Use EVE build 3724492, Steam with Proton, Node.js 26.13.1+ (26.x), npm, Rust, a C/C++ compiler, make, Python 3 and OpenSSL. Server dependencies and game data may download.")
            set_translatable_text(self.acknowledged, "Copy the dedicated client’s local CA certificate and private key into this new LU world.")
        elif self.backend_combo.currentData() == "docker":
            set_translatable_text(
                self.backend_help,
                "Start Docker with Compose. Use EVE build 3724492, Steam with Proton, Node.js 26.13.1+ (26.x), "
                "and OpenSSL. The launcher prepares the client. Docker builds the server image."
                if IS_LINUX else
                "Start Docker in Linux container mode with Compose. Use EVE build 3724492. "
                "Setup needs Node.js 26.13.1+ (26.x) with npm for certificate checks and 64-bit Python 3.10+ for client records.",
            )
            set_translatable_text(self.acknowledged, "I’m ready to create a new Docker project for this world."
                                  if IS_LINUX else "Create this Docker project and add its local certificate to my Windows account and LU client.")
        else:
            set_translatable_text(self.backend_help, "Requires Node.js 26.13.1 or later in the 26.x series and your own EVE client (build 3724492).")
            set_translatable_text(self.acknowledged, "I’ll read the setup console prompts before approving changes.")

    def _backend_changed(self):
        self.acknowledged.setChecked(False)
        self._show_backend_help()
        self.owner.inputs_changed()

    def path_row(self, layout, title, initial, callback, *, heading=False, hint=None):
        caption = label(title, heading=heading)
        layout.addWidget(caption)
        if hint is not None:
            layout.addWidget(hint)
        row=QHBoxLayout()
        edit=QLineEdit(initial)
        caption.setBuddy(edit)
        edit.setAccessibleName(title)
        if hint is not None:
            edit.setAccessibleDescription(hint.text())
        row.addWidget(edit,1)
        browse=QPushButton('Browse')
        browse.clicked.connect(callback)
        row.addWidget(browse)
        layout.addLayout(row)
        return edit

    def browse(self):
        parent=QFileDialog.getExistingDirectory(self,"Choose where to put the Living Universe folder")
        if parent:
            self.path_edit.setText(str(suggested_folder(parent, 'EveJS-LU')))

    def _source_changed(self):
        local = self.source_combo.currentData() == PACKAGE_SOURCE
        self.package_box.setVisible(local)
        self.github_link.setVisible(not local)
        set_translatable_text(
            self.source_help,
            "Choose an official LU release and its .sha256 file. Verification works offline. "
            "For an unfamiliar release, have the SHA-256 from GitHub ready. Setup may still need internet for dependencies."
            if local else "Downloads the latest public release and verifies its checksum. Includes the Standard Market.",
        )

    def browse_package(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a Living Universe archive", self.package_edit.text(), "LU archives (*.tar.zst)"
        )
        if path:
            self.package_edit.setText(path)

    def browse_sha(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose the checksum file", self.package_edit.text(), "SHA-256 (*.sha256)"
        )
        if path:
            self.sha_edit.setText(path)

    def current_package(self):
        archive = Path(self.package_edit.text().strip()).expanduser()
        if not archive.is_absolute() or not archive.name.lower().endswith(PACKAGE_SUFFIXES) or not archive.is_file():
            raise ValueError("Choose a numbered LU release ending in .tar.zst.")
        sha_text = self.sha_edit.text().strip()
        sha = Path(sha_text).expanduser() if sha_text else archive.with_name(archive.name + ".sha256")
        if sha is not None and (not sha.is_absolute() or not sha.is_file()):
            raise ValueError("The selected checksum file could not be found.")
        return archive, sha

    def browse_input(self, edit, title):
        path=QFileDialog.getExistingDirectory(self,title)
        if path:
            self.client_picker.setCurrentIndex(0)
            if IS_LINUX and edit is self.client_edit and self.use_existing.isChecked():
                from src.core.lu_linux_client import prepared_folder
                path = prepared_folder(path) or path
            edit.setText(path)

    def _copy_client(self):
        if HELD:
            return
        from src.widgets.client_copy_dialog import ClientCopyDialog

        dialog = ClientCopyDialog(self.owner.copy_sources, None, for_lu=True, parent=self)
        if dialog.exec() and dialog.result_path is not None:
            artifact = dialog.result_artifact
            if artifact is not None:
                self.owner._created_artifacts[artifact.path] = artifact
            self.client_picker.setCurrentIndex(0)
            if not IS_LINUX:
                self.copy_edit.clear()
            self.client_edit.setText(str(dialog.result_path))
            self.copied_confirmed.setChecked(False)
            self.owner.start_input_check()

    def current_inputs(self):
        from src.core.edition_clients import SuppliedLUClient
        client = self.client_edit.text().strip()
        choice = None
        if IS_LINUX and client and (self.use_existing.isChecked() or self.extracted_panel.isHidden()):
            from src.core.lu_linux_client import prepared_folder
            client = prepared_folder(client) or client
        if self.use_existing.isChecked() and client:
            choice = self.client_picker.currentData() or SuppliedLUClient(client)
        extracted = None
        if IS_LINUX and self.use_separate.isChecked() and not self.extracted_panel.isHidden():
            from src.core.lu_linux_client import ExtractedClient
            extracted = ExtractedClient(self.copy_edit.text().strip(), self.steam_edit.text().strip(),
                                        self.proton_edit.text().strip())
        elif (not IS_LINUX and self.backend_combo.currentData() == "docker"
              and self.use_separate.isChecked() and self.copy_edit.text().strip()):
            from src.core.lu_windows_client import ExtractedClient
            extracted = ExtractedClient(self.copy_edit.text().strip())
        return replace(self.owner.inputs, client_path=client, reuse=choice, extracted=extracted)

    def isComplete(self):
        return not HELD and self.acknowledged.isChecked() and self.copied_confirmed.isChecked() and self.owner.prerequisites_ok

    def _show_feedback(self, message: str) -> None:
        self.feedback.setText(message)
        self.feedback.parentWidget().layout().activate()
        self._body_scroll.ensureWidgetVisible(self.feedback)

    def validatePage(self):
        if not self.isComplete():
            self._show_feedback(translate_ui_phrase("Click Check files, then tick both boxes to continue."))
            return False
        source = self.source_combo.currentData()
        package = None
        trusted_digest = None
        try:
            if source == PACKAGE_SOURCE:
                package = self.current_package()
                trusted_digest = confirm_package(self, *package)
                if trusted_digest is None:
                    return False
            elif source != GITHUB_SOURCE:
                raise ValueError("Choose a download source.")
            if not self.path_edit.text().strip():
                raise ValueError("Choose a new folder for the Living Universe server.")
            target = resolve_linux_parent(Path(self.path_edit.text().strip()).expanduser())
            resume = False
            from src.core.public_context import check_location
            check_location(target)
            from src.core.public_context import check_destination
            check_destination(target, self.current_inputs(), getattr(self, "previous_world", None))
            client = Path(self.client_edit.text().strip()).expanduser().resolve()
            check_location(client)
            if target.is_relative_to(client) or client.is_relative_to(target):
                raise ValueError("Choose separate server and client folders.")
            empty = empty_folder(target)
            validate_destination(target, empty=empty)
        except (OSError,ValueError,KeyError,TypeError,RuntimeError) as error:
            self._show_feedback(str(error))
            return False
        self.owner.resuming = resume
        self.owner.sandbox_review = None
        self.owner.target = target
        self.owner.empty = empty
        self.owner.package = package
        self.owner.trusted_digest = trusted_digest
        self.owner.source = source
        self.owner.inputs=self.current_inputs()
        self.owner.backend=self.backend_combo.currentData()
        return True

    def nextId(self):
        return self.owner.download_id if self.owner.resuming else self.owner.sandbox_id


class DownloadPage(QWizardPage):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setTitle(translate_ui_phrase("2. Download Living Universe"))
        layout = _scrolling_page_layout(self)
        self.status = label('Waiting to start...')
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        layout.addWidget(self.progress)
        self.show_details = QCheckBox("Show build details", self)
        self.show_details.hide()
        self.origin = label("")
        self.origin.hide()
        self.show_details.toggled.connect(self.origin.setVisible)
        layout.addWidget(self.show_details)
        layout.addWidget(self.origin)
        self.retry = QPushButton('Retry download')
        self.retry.clicked.connect(owner.start_download)
        self.retry.setVisible(False)
        layout.addWidget(self.retry)
        self.source_summary = label("")
        layout.addWidget(self.source_summary)
        layout.addStretch()

    def initializePage(self):
        local = self.owner.source == PACKAGE_SOURCE
        self.setTitle(translate_ui_phrase("2. Prepare the local archive" if local else "2. Download Living Universe"))
        set_translatable_text(self.source_summary,
            "The launcher checks the local files before setup."
            if local else "The launcher verifies the latest public release and its Standard Market before setup."
        )
        set_translatable_text(self.retry, "Retry archive check" if local else "Retry download")
        self.owner.start_download()

    def isComplete(self):
        return not HELD and self.owner.download is not None and self.owner.download_thread is None


class AuthorSetupPage(QWizardPage):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setTitle(translate_ui_phrase("3. Set up server, market and copied client"))
        layout = _scrolling_page_layout(self)
        self.details = label('')
        layout.addWidget(self.details)
        self.instructions = label("")
        layout.addWidget(self.instructions)
        self.trading = QCheckBox("Enable NPC station trading for this Docker world")
        self.trading.setChecked(True)
        self.trading.hide()
        layout.addWidget(self.trading)
        self.skip_firewall=QCheckBox('Skip optional firewall installation (can be reviewed later)')
        self.skip_firewall.setChecked(True)
        layout.addWidget(self.skip_firewall)
        self.start_button = QPushButton('Run LU Native setup')
        self.start_button.clicked.connect(owner.start_author_setup)
        layout.addWidget(self.start_button)
        self.log_button=QPushButton('Open setup log')
        self.log_button.setEnabled(False)
        self.log_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.owner.target/'_local/lu-launcher-setup/latest.log'))))
        layout.addWidget(self.log_button)
        self.move_button = QPushButton("Bring over a world from LU 1.0.2…")
        self.move_button.hide()
        self.move_button.clicked.connect(self.bring_over)
        layout.addWidget(self.move_button)
        self.status = label('Setup has not run yet.')
        layout.addWidget(self.status)
        layout.addWidget(label("Finish adds the installation to Home."))
        layout.addStretch()

    def bring_over(self):
        from .lu_world_update_dialog import WorldMoveDialog
        if self.owner.busy or self.owner.backend == "docker":
            return
        dialog = WorldMoveDialog(self.owner.target, self)
        dialog.exec()
        if dialog.attempted:
            self.start_button.setEnabled(False)
            self.owner.setup_succeeded = dialog.moved
            self.move_button.setVisible(not dialog.moved)
            self.status.setText("World and market verified. Choose Finish to add this installation." if dialog.moved
                                else "Move incomplete. Keep both folders. Choose Bring over a world again to retry.")
            self.completeChanged.emit()
        dialog.deleteLater()

    def initializePage(self):
        docker = self.owner.backend == "docker"
        self.setSubTitle(translate_ui_phrase(
            "Build and start the isolated Docker world." if docker else "Follow the prompts in the setup console."
        ))
        set_translatable_text(
            self.instructions,
            "Stop other local EveJS services. Docker builds LU, prepares Market and checks both services."
            if docker else
            "Stop other local EveJS services. Select the copied client and review any certificate or firewall prompts.",
        )
        if self.owner.backend == "linux_native":
            self.setSubTitle(translate_ui_phrase("Prepare a new Linux Native world."))
            set_translatable_text(self.instructions, "Close Game, Market and EVE clients. Setup installs server dependencies, builds LU Market and creates new databases. This can take several minutes.")
        if self.owner.inputs.reuse and self.owner.backend == "native":
            self.instructions.setText("Reuse the selected LU client. Setup installs server files and adds this world's local certificate to Windows and the client. A temporary client copy needs about 400 MiB. Close all EVE clients first.")
        if docker and not IS_LINUX:
            self.instructions.setText("Close all EVE clients. Setup uses npm for certificate tools, starts Docker and adds this world's local certificate to your Windows account and selected LU client. Allow 450 MiB for a temporary client copy.")
        self.skip_firewall.setVisible(self.owner.backend == "native" and not self.owner.inputs.reuse)
        self.log_button.setVisible(self.owner.backend == "native")
        self.trading.setVisible(docker)
        self.trading.setEnabled(docker and not (self.owner.target / COMPOSE_NAME).exists())
        set_translatable_text(self.start_button, "Set up LU Docker" if docker else "Run LU Native setup")
        if docker and not IS_LINUX:
            set_translatable_text(self.start_button, "Set up LU Docker and trust its local certificate")
        if self.owner.download:
            self.details.setText('Folder: ' + str(self.owner.target) + '\nLU commit: ' + self.owner.download.commit)

    def isComplete(self):
        return not HELD and self.owner.setup_succeeded and not self.owner.busy


class LUInstallWizard(QWizard):
    installation_downloaded = pyqtSignal(str)

    def __init__(self, parent=None, *, inputs=None, copy_sources=(), clients=(), paused=False):
        super().__init__(parent)
        self.setObjectName('luDevelopmentWizard')
        self.setWizardStyle(QWizard.WizardStyle.ClassicStyle)
        self.setWindowTitle(translate_ui_phrase("Install Living Universe · Public release"))
        self.resize(820, 720)
        self.setButtonLayout([QWizard.WizardButton.Stretch, QWizard.WizardButton.BackButton, QWizard.WizardButton.NextButton,
                              QWizard.WizardButton.FinishButton, QWizard.WizardButton.CancelButton])
        self.target = None
        self.empty = None
        self.source = GITHUB_SOURCE
        self.package = None
        self.trusted_digest = None
        self.inputs = inputs or InstallationInputs()
        from src.core.client_copy import matching_classic_sources
        self.copy_sources = tuple(matching_classic_sources(copy_sources))
        self.clients = clients
        self.backend = "docker" if IS_LINUX else "native"
        self.docker_settings = None
        self.prerequisites_ok = False
        self._prerequisite_result = None
        self._prerequisite_done = False
        self._prerequisite_thread = None
        self.download: DevelopmentDownload | None = None
        self.download_thread = None
        self._download_result = None
        self._thread_done = False
        self._cancel_pending = False
        self._created_artifacts = {}
        self._cleanup_thread = None
        self._setup_started = False
        self.setup_process = None
        self._setup_thread = None
        self._setup_result = None
        self._setup_thread_done = False
        self.setup_succeeded = False
        self.destination_page = DestinationPage(self)
        self.download_page = DownloadPage(self)
        self.setup_page = AuthorSetupPage(self)
        self.destination_id = self.addPage(self.destination_page)
        setup_pages(self, _scrolling_page_layout)
        self.download_id = self.addPage(self.download_page)
        self.setup_id = self.addPage(self.setup_page)
        self.currentIdChanged.connect(self._page_changed)
        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(300)
        self.poll_timer.timeout.connect(self.poll_setup)
        register_translatable_widget_tree(self)
        if HELD:
            title, message = notice()
            page = self.destination_page
            page.setTitle(title)
            page.setSubTitle("")
            inner = page._body_scroll.widget()
            for item in inner.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
                item.hide()
                item.setEnabled(False)
            page.hold_notice = label(message)
            page.hold_notice.setAccessibleName(message)
            inner.layout().insertWidget(0, page.hold_notice)
            self.setButtonLayout([QWizard.WizardButton.Stretch, QWizard.WizardButton.CancelButton])
            inner.layout().insertWidget(1, page.sandbox_button)
            self.resize(670, 394)
            self.sandbox_page.more.toggled.connect(lambda _: self._fit_preview(self.currentId()))
            signal = getattr(getattr(parent, "_status_bar", None), "language_changed", None)
            if signal is not None:
                signal.connect(self.retranslate_hold)
            self.retranslate_hold()
        else:
            signal = getattr(getattr(parent, "_status_bar", None), "language_changed", None)
            if signal is not None:
                signal.connect(self.retranslate_hold)
            if not paused:
                self.start_input_check()

        from .lu_setup_style import decorate
        decorate(self)

    def prepare_migration(self, previous, archive):
        """Preselect the Native route without reusing the old world's writable folders."""
        page = self.destination_page
        page.previous_world = Path(previous)
        page.setTitle(translate_ui_phrase("Move your Living Universe world"))
        page.setSubTitle(translate_ui_phrase(
            "Keep a copy of the stopped server. Install into a different folder, then choose Bring over a world before playing."
        ))
        page.backend_combo.setCurrentIndex(page.backend_combo.findData("linux_native" if IS_LINUX else "native"))
        if archive is not None:
            page.source_combo.setCurrentIndex(page.source_combo.findData(PACKAGE_SOURCE))
            page.package_edit.setText(str(archive))
        target = page.previous_world.with_name(page.previous_world.name + "-new")
        page.path_edit.setText("" if target.exists() else str(target))

    def restore_pending(self):
        from src.core import lu_pending
        lu_pending.restore(self)
        self.setStartId(self.setup_id)
        self.restart()
        self.setup_page.status.setText("Download restored. Review the settings, then run setup when ready.")

    def _pause_choice(self):
        from PyQt6.QtWidgets import QMessageBox
        from src.core import lu_pending
        box = QMessageBox(self)
        box.setWindowTitle("Living Universe setup")
        box.setText("Continue setup later?")
        mode = "Docker" if self.backend == "docker" else "Native"
        box.setInformativeText(f"Keep the download and your {mode} settings. Choose Living Universe "
                               "to continue at step 3, even after restarting the launcher.")
        role = QMessageBox.ButtonRole
        keep = box.addButton("Continue later", role.AcceptRole)
        discard = box.addButton("Discard installation", role.DestructiveRole)
        back = box.addButton("Go back", role.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(back)
        box.exec()
        try:
            if box.clickedButton() is keep:
                lu_pending.save(self)
                super().reject()
            elif box.clickedButton() is discard:
                folders = "\n".join(map(str, self._created_artifacts))
                if QMessageBox.question(self, "Discard installation?",
                        "Remove only the unchanged folders created by this setup?\n\n" + folders +
                        "\n\nExisting clients and shared graphics files will stay in place.",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                    lu_pending.consume(self, discard=True)
                    return True
        except (OSError, ValueError, RuntimeError) as error:
            QMessageBox.warning(self, "Setup is still open", str(error))
        return False

    def preview_sandbox(self):
        if HELD and not self.busy and self.currentPage() is self.destination_page:
            self._previewing = True
            try:
                self.next()
            finally:
                self._previewing = False

    def validateCurrentPage(self):
        if HELD and self.currentPage() is self.destination_page:
            return bool(getattr(self, '_previewing', False)) and not self.busy
        return super().validateCurrentPage()

    def retranslate_hold(self):
        translate_pages(self)
        if not HELD or not hasattr(getattr(self, "destination_page", None), "hold_notice"):
            return
        from src.core.lu_setup_hold import LinkLine
        from orbit_i18n import tr
        title, message = notice()
        page = self.destination_page
        self.setWindowTitle(LinkLine("setup"))
        page.setTitle(title)
        page.hold_notice.setText(message)
        page.hold_notice.setAccessibleName(message)
        self.setButtonText(QWizard.WizardButton.CancelButton, LinkLine("cancel"))
        if hasattr(page, "link_existing"):
            page.link_existing.setText(tr("Use existing LU setup"))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_hold()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        screen = self.screen()
        if screen is not None:
            # Leave room for the system title bar and window frame in logical pixels.
            available = screen.availableGeometry().size() - QSize(24, 48)
            self.resize(self.size().boundedTo(available))

    def inputs_changed(self):
        self.prerequisites_ok=False
        self.destination_page.copied_confirmed.setChecked(False)
        set_translatable_text(self.destination_page.prerequisite_status, "Your selection changed. Click Check files again.")
        self.destination_page.completeChanged.emit()

    def start_input_check(self):
        if HELD:
            return
        if self._prerequisite_thread is not None:
            return
        self.prerequisites_ok=False
        self._prerequisite_result=None
        self._prerequisite_done=False
        backend = self.destination_page.backend_combo.currentData()
        self._prerequisite_thread=_PrerequisiteThread(self.destination_page.current_inputs(),backend,self)
        self._prerequisite_thread.result_ready.connect(self._receive_prerequisite)
        self._prerequisite_thread.finished.connect(self._prerequisite_finished)
        self.destination_page.check_button.setEnabled(False)
        set_translatable_text(self.destination_page.prerequisite_status,
                              "Checking Docker and your EVE copy…" if backend == "docker" else
                              "Checking your EVE copy and Node.js…")
        self._prerequisite_thread.start()

    @property
    def busy(self):
        return (self.download_thread is not None or self.setup_process is not None
                or self._setup_thread is not None or self._prerequisite_thread is not None
                or self._cleanup_thread is not None)

    @pyqtSlot(object)
    def _receive_prerequisite(self, result):
        self._prerequisite_result = result
        self._finish_prerequisite()

    @pyqtSlot()
    def _prerequisite_finished(self):
        self._prerequisite_done = True
        self._finish_prerequisite()

    def _finish_prerequisite(self):
        if self._prerequisite_result is None or not self._prerequisite_done:
            return
        thread, self._prerequisite_thread = self._prerequisite_thread, None
        thread.deleteLater()
        self.destination_page.check_button.setEnabled(True)
        current = (thread.existing == self.destination_page.current_inputs()
                   and thread.server == self.destination_page.path_edit.text().strip()
                   and thread.backend == self.destination_page.backend_combo.currentData())
        self.prerequisites_ok = self._prerequisite_result.ok and current
        if not current:
            message = "Your selection changed. Click Check files again."
        elif self._prerequisite_result.ok:
            message = "Files checked. Tick both boxes to continue."
            if thread.existing.extracted is not None:
                message = "Files checked. Your separate client will be created after you review the setup."
            elif not IS_LINUX:
                from src.core.discovery import resolve_client_tq_path
                client = resolve_client_tq_path(thread.existing.client_path)
                if client:
                    cache = client.parent / 'ResFiles'
                    if cache.is_symlink() or cache.is_junction():
                        message = "Files checked. Using linked ResFiles without copying the cache. Tick both boxes to continue."
        else:
            message = self._prerequisite_result.message
        if current and not self._prerequisite_result.ok:
            self.destination_page.prerequisite_status.setText(message)
        else:
            set_translatable_text(self.destination_page.prerequisite_status, message)
        self.destination_page.completeChanged.emit()
        if self._cancel_pending:
            self.reject()

    def _fit_preview(self, page):
        if not HELD or self.isMaximized() or page < 0:
            return
        expanded = self.sandbox_page.more.isChecked()
        size = QSize(804, 720 if expanded else 536)
        if page == self.destination_id:
            size = QSize(670, 394)
        elif page == self.review_id:
            size = QSize(790, min(710, 380 + self.review_page.options.text().count(chr(10))*25))
        if self.screen():
            size = size.boundedTo(self.screen().availableGeometry().size() - QSize(24, 48))
        self.resize(size)

    def _page_changed(self, page):
        b = QWizard.WizardButton
        if HELD:
            buttons = [b.Stretch]
            if page in (self.sandbox_id, self.review_id):
                buttons.append(b.BackButton)
                if page == self.sandbox_id:
                    buttons.append(b.NextButton)
            self._fit_preview(page)
            self.setButtonLayout(buttons + [b.CancelButton])
            translate_pages(self)
        self.button(b.BackButton).setEnabled(page > 0 and not self.busy and self.download is None)

    def start_download(self):
        if HELD:
            return
        if self.busy or not self.prerequisites_ok:
            return
        if not self.resuming:
            try:
                if self.sandbox_review is None:
                    raise ValueError(line("changed"))
                self.sandbox_review.verify(self)
            except ValueError as exc:
                self.download_page.status.setText(str(exc))
                return
        self.download = None
        self.setup_succeeded = False
        self.docker_settings = None
        self._download_result = None
        self._thread_done = False
        self.download_page.retry.setVisible(False)
        self.download_page.show_details.setChecked(False)
        self.download_page.show_details.hide()
        self.download_page.origin.hide()
        self.download_page.progress.setRange(0, 0)
        self.download_thread = _DownloadThread(self.target, self)
        self.download_thread.progress.connect(self.download_page.status.setText)
        self.download_thread.result_ready.connect(self._receive_download)
        self.download_thread.finished.connect(self._download_finished)
        self.download_thread.start()

    @pyqtSlot(object)
    def _receive_download(self, result):
        self._download_result = result
        self._finalize_download()

    @pyqtSlot()
    def _download_finished(self):
        self._thread_done = True
        self._finalize_download()

    def _finalize_download(self):
        if not self._thread_done or self._download_result is None:
            return
        thread, self.download_thread = self.download_thread, None
        if thread.artifact is not None:
            self._created_artifacts[thread.artifact.path] = thread.artifact
        if thread.client_artifact is not None:
            self._created_artifacts[thread.client_artifact.path] = thread.client_artifact
        if self._download_result[0] and thread.client_artifact is not None:
            self.inputs = thread.inputs
        thread.deleteLater()
        self.download, error = self._download_result
        self.download_page.progress.setRange(0, 1)
        self.download_page.progress.setValue(1 if self.download else 0)
        if self.download:
            local = self.download.source == PACKAGE_SOURCE
            self.download_page.status.setText(
                "Archive ready. Click Next to continue." if local else "Download ready. Click Next to continue."
            )
            self.download_page.show_details.show()
            if local:
                name = self.download.package_name or "Living Universe archive"
                verified = "Checksum verified" if self.download.package_sha256_verified else "No checksum file supplied"
                source = f"Local archive: {name}\n{verified}"
            else:
                source = f"GitHub: {self.download.repository} · {self.download.package_name}"
            self.download_page.origin.setText(
                f"{source}\nCommit: {self.download.commit}\nArchive SHA-256: {self.download.archive_sha256}"
            )
        else:
            self.download_page.status.setText(error or "Could not prepare Living Universe.")
            self.download_page.retry.setVisible(True)
        self.download_page.completeChanged.emit()
        self._page_changed(self.currentId())
        if self._cancel_pending:
            self.reject()

    def start_author_setup(self):
        if HELD:
            return
        if self.busy or self.download is None:
            return
        from src.core import lu_pending
        try:
            lu_pending.consume(self)
        except (OSError, ValueError, RuntimeError) as error:
            self.setup_page.status.setText(str(error))
            return
        self.setup_succeeded = False
        self.setup_page.skip_firewall.setEnabled(False)
        self.setup_page.start_button.setEnabled(False)
        self.setup_page.status.setText("Checking the download and Docker..." if self.backend == "docker" else
                                       "Checking the download and local service ports before opening setup...")
        self.setup_page.completeChanged.emit()
        self.setup_page.trading.setEnabled(False)
        self._setup_started = True
        self._begin_setup_action("start" if self.backend == "native" else self.backend)

    def _begin_setup_action(self, action, code=None):
        if HELD:
            return
        self._setup_result = None
        self._setup_thread_done = False
        self._setup_thread = _SetupActionThread(action, self.target, code, self)
        self._setup_thread.result_ready.connect(self._receive_setup_action)
        self._setup_thread.progress.connect(self.setup_page.status.setText)
        self._setup_thread.finished.connect(self._setup_action_finished)
        self._page_changed(self.currentId())
        self._setup_thread.start()

    @pyqtSlot(object)
    def _receive_setup_action(self, result):
        self._setup_result = result
        self._finalize_setup_action()

    @pyqtSlot()
    def _setup_action_finished(self):
        self._setup_thread_done = True
        self._finalize_setup_action()

    def _finalize_setup_action(self):
        if not self._setup_thread_done or self._setup_result is None:
            return
        thread, self._setup_thread = self._setup_thread, None
        action = thread.action
        thread.deleteLater()
        result, error = self._setup_result
        if error:
            self.setup_succeeded = False
            self.setup_page.status.setText(error)
            self.setup_page.start_button.setEnabled(True)
        elif action == "docker":
            self.docker_settings = result
            self.setup_succeeded = True
            self.setup_page.status.setText("The Docker game server, proxy and market are responding. Choose Finish to add this installation.")
        elif action == 'start':
            self.setup_process = result
            self.setup_page.log_button.setEnabled(True)
            self.setup_page.status.setText('Author setup is running in its own console. Complete its prompts to continue.')
            self.poll_timer.start()
        else:
            self.setup_succeeded = result['code'] == 0
            self.setup_page.status.setText(result['message'] if self.setup_succeeded else
                                          f'Author setup exited with code {result["code"]}. Open the setup log, review prerequisites and retry. Files are kept.')
            self.setup_page.start_button.setEnabled(True)
        if not self.busy:
            self.setup_page.skip_firewall.setEnabled(True)
            from .lu_world_update_dialog import accepts_native_move
            self.setup_page.move_button.setVisible(self.setup_succeeded and self.backend != "docker"
                                                   and accepts_native_move(self.target))
        self._page_changed(self.currentId())
        self.setup_page.completeChanged.emit()

    def poll_setup(self):
        if self.setup_process is None:
            return
        code = self.setup_process.poll()
        if code is None:
            return
        self.poll_timer.stop()
        self.setup_process = None
        self.setup_page.status.setText('Recording setup and verifying the prepared LU files...')
        self._begin_setup_action('record', code)

    def _client_exit_choice(self):
        """Only completed copies made here, before a server download exists."""
        from PyQt6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setWindowTitle("Living Universe setup")
        box.setText("Keep the copied client for later?")
        box.setInformativeText(
            "Next time, choose Use an existing Living Universe TQ and browse to the copied tq folder. "
            "Your Classic client and shared ResFiles will stay in place.")
        box.setDetailedText("\n".join(map(str, self._created_artifacts)))
        role = QMessageBox.ButtonRole
        keep = box.addButton("Keep client copy", role.AcceptRole)
        discard = box.addButton("Remove copied files", role.DestructiveRole)
        back = box.addButton("Go back", role.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(back)
        box.exec()
        if box.clickedButton() is keep:
            self._created_artifacts.clear()
            super().reject()
            return False
        return box.clickedButton() is discard

    def reject(self):
        if self._cleanup_thread is not None:
            return
        if self._prerequisite_thread is not None:
            self._cancel_pending = True
            return
        if self.download_thread is not None:
            self._cancel_pending = True
            self.download_thread.cancel.set()
            self.download_page.status.setText('Cancelling download safely...')
            return
        if self.setup_process is not None or self._setup_thread is not None:
            self.setup_page.status.setText("Docker setup is still running." if self.backend == "docker" else
                                          "Linux Native setup is still running. Wait for it to finish." if self.backend == "linux_native" else
                                          "Setup is still running. Finish it or close its console before closing this wizard.")
            return
        if self.download and not self._setup_started:
            self._cancel_pending = False
            if not self._pause_choice():
                return
        elif (not self._setup_started and self._created_artifacts
              and all(item.shared_assets for item in self._created_artifacts.values())):
            self._cancel_pending = False
            if not self._client_exit_choice():
                return
        if self._created_artifacts and not self._setup_started:
            self._cancel_pending = True
            self._cleanup_thread = ArtifactCleanupThread(self._created_artifacts.values(), self)
            self._cleanup_thread.finished.connect(self._cleanup_finished)
            for page, widget in ((self.destination_page, self.destination_page.prerequisite_status),
                                 (self.download_page, self.download_page.status),
                                 (self.setup_page, self.setup_page.status)):
                page.setEnabled(False)
                widget.setText("Removing files created by this setup…")
            for which in (QWizard.WizardButton.CancelButton, QWizard.WizardButton.BackButton, QWizard.WizardButton.NextButton):
                self.button(which).setEnabled(False)
            self._cleanup_thread.start()
            return
        super().reject()

    def _cleanup_finished(self):
        cleanup, self._cleanup_thread = self._cleanup_thread, None
        cleanup.report(self)
        cleanup.deleteLater()
        self._created_artifacts.clear()
        super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
            self.reject()
        else:
            super().closeEvent(event)

    def accept(self):
        if HELD:
            return
        if not self.busy and self.setup_succeeded:
            if hasattr(self, "register_public"):
                try:
                    self.register_public()
                except (OSError, RuntimeError, TypeError, KeyError, ValueError) as error:
                    self.setup_page.status.setText(str(error)[:350])
                    return
            self.installation_downloaded.emit(str(self.target))
            super().accept()
