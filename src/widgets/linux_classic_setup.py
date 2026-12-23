"""EveJS Classic installation controls, shared by first run and Tools."""
from pathlib import Path
from uuid import uuid4

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                             QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)

from ..core.linux_maintenance import LinuxSetupMode, LinuxSetupRequest
from ..core.lu_linux_client import ExtractedClient, find_proton, steam_paths
from .localized_dialogs import LocalizedFileDialog as Files


class ClassicSetupDialog(QDialog):
    def __init__(self, parent, *, docker=False, selected="", root=None):
        super().__init__(parent)
        self.setWindowTitle("Set up EveJS Classic")
        self.setMinimumWidth(660)
        self.setMaximumWidth(1050)
        self.resize(790, 500)
        self.existing = root
        self.request = None
        box = QVBoxLayout(self)
        box.setSpacing(12)
        title = QLabel("EVEJS CLASSIC    /    LINUX")
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        box.addWidget(title)
        note = QLabel("Choose your Classic server files and the extracted EVE game. "
                      "The launcher creates a separate TQ folder and Proton profile. "
                      "It shares the large ResFiles folder, so keep that folder in place.")
        note.setWordWrap(True)
        box.addWidget(note)
        form = QFormLayout()
        form.setVerticalSpacing(9)
        box.addLayout(form)

        def field(label, value="", *, release=False, executable=False):
            entry = QLineEdit(str(value))
            entry.setAccessibleName(label)
            row = QHBoxLayout()
            row.addWidget(entry, 1)
            if release:
                pick = QPushButton("ZIP…")
                def archive():
                    name, _ = Files.getOpenFileName(self, label, "", "EveJS release (*.zip)")
                    if name:
                        entry.setText(name)
                pick.clicked.connect(archive)
                row.addWidget(pick)
            browse = QPushButton("Folder…" if release else "Browse…")
            def choose():
                if executable:
                    name, _ = Files.getOpenFileName(self, label, self.steam.text(), "Proton (proton);;All files (*)")
                else:
                    name = Files.getExistingDirectory(self, label, entry.text())
                if name:
                    entry.setText(name)
            browse.clicked.connect(choose)
            row.addWidget(browse)
            field_box = QWidget()
            field_box.setLayout(row)
            row.setContentsMargins(0, 0, 0, 0)
            form.addRow(label, field_box)
            return entry, field_box

        self.backend = QComboBox()
        self.backend.addItem("Directly on Linux (Native)", False)
        self.backend.addItem("Managed Docker", True)
        self.backend.setCurrentIndex(int(docker))
        form.addRow("Server runtime", self.backend)
        self.release, release_row = field("EveJS Classic release (including 261223.2)", release=True)
        self.server, server_row = field("Server folder", root or Path.home() / "EveJS-Classic")
        if root:
            self.backend.setEnabled(False)
            server_row.setEnabled(False)
            form.setRowVisible(release_row, False)
        self.prepared = QCheckBox("Reuse a client already prepared for Classic")
        form.addRow("", self.prepared)
        self.source, source_row = field("EVE folder or tq", selected)
        steam, proton = steam_paths()
        self.client, client_row = field("New Classic client", Path.home() / "EveJS-Classic-Client")
        self.steam, steam_row = field("Steam folder", steam)
        self.proton, proton_row = field("Proton executable", proton, executable=True)

        def toggle(reuse):
            for row in (client_row, steam_row, proton_row):
                form.setRowVisible(row, not reuse)
            label = "Prepared Classic folder" if reuse else "EVE folder or tq"
            form.labelForField(source_row).setText(label)
            self.source.setAccessibleName(label)

        self.prepared.toggled.connect(toggle)
        self.steam.textChanged.connect(lambda value: self.proton.setText(find_proton(value)))
        hint = QLabel("Use new or empty destination folders. Setup installs server dependencies, "
                      "reads EVE data through Proton and builds a new Jita and New Caldari Market. "
                      "Local trust is limited to the separate client. Close Game, Market and EVE first.")
        hint.setWordWrap(True)
        box.addWidget(hint)
        self.problem = QLabel()
        self.problem.setTextFormat(Qt.TextFormat.PlainText)
        self.problem.setWordWrap(True)
        box.addWidget(self.problem)
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        actions.addButton("Start setup", QDialogButtonBox.ButtonRole.AcceptRole)
        actions.accepted.connect(self._submit)
        actions.rejected.connect(self.reject)
        box.addWidget(actions)

    def _submit(self):
        def read(edit):
            value = edit.text().strip()
            if not value or not Path(value).expanduser().is_absolute():
                raise ValueError(f"Choose an absolute path for {edit.accessibleName()}.")
            return Path(value).expanduser()
        try:
            from ..core.lu_linux_client import prepared_folder
            root = read(self.server)
            if not self.existing:
                from ..core.lu_destination import empty_folder
                empty_folder(root)
            if self.prepared.isChecked():
                folder = prepared_folder(str(read(self.source)))
                if not folder:
                    raise ValueError("Select the Classic folder with the saved Linux client paths.")
                options = dict(client_root=Path(folder))
            else:
                options = dict(source_client=read(self.source), extracted=ExtractedClient(
                    str(read(self.client)), str(read(self.steam)), str(read(self.proton))))
            docker = self.backend.currentData()
            from ..core.new_playthrough import release_version
            if not self.existing:
                options["version"] = release_version(read(self.release))
            self.request = LinuxSetupRequest(
                LinuxSetupMode.PREPARE if self.existing else LinuxSetupMode.INSTALL,
                root, release=None if self.existing else read(self.release),
                docker=docker, project="evejs-"+uuid4().hex if docker else "", **options)
        except (ValueError, OSError, RuntimeError) as exc:
            self.problem.setText(str(exc))
            return
        self.accept()
