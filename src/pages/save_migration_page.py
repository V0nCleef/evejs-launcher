"""Deep Signal controls for a verified, offline save transfer."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QThread, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QTextOption
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QPlainTextEdit, QPushButton, QRadioButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

from src.core.save_backup import BACKUP_FILTER, BACKUP_SUFFIX, backup_save, inspect_backup, restore_save, suggested_backup_name
from src.core.save_migration import SaveInstallation, SaveMigrationError, Transfer, migrate, review_transfer
from src.ui.page_reveal import PageReveal
from src.widgets.localized_dialogs import LocalizedFileDialog, LocalizedMessageBox as QMessageBox
from src.widgets.page_header import PageHeader
from src.widgets.save_transfer_flight import SaveTransferFlight
from src.i18n import current_language, translate_ui_phrase
from src.widgets.ui_translation import (
    mark_translatable, register_translatable_widget_tree, retranslate_widget_tree,
    set_translatable_text,
)


class _MigrationDialog(QDialog):
    def __init__(self, parent=None, *, title="Saves", accent="#63ddff", position=0.0):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(548)
        self.setStyleSheet("""
            QDialog { background: #0a121e; }
            QLabel, QCheckBox { background: transparent; }
            QFrame[class="signalInstrument"] {
                background: #101f30;
                border: 1px solid #324d63;
                border-radius: 6px;
            }
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.flight = SaveTransferFlight(self, accent=accent, position=position)
        outer.addWidget(self.flight)
        hero = QVBoxLayout(self.flight)
        hero.setContentsMargins(23, 14, 23, 0)
        self.heading = _label(title)
        self.heading.setStyleSheet("color: #f3f8ff; font-size: 25px; font-weight: 600;")
        hero.addWidget(self.heading)
        hero.addStretch()
        self.content = QVBoxLayout()
        self.content.setContentsMargins(20, 16, 20, 17)
        self.content.setSpacing(10)
        outer.addLayout(self.content)


class _TransferProgressDialog(_MigrationDialog):
    # Each waypoint is a real migration phase, not a percentage or an ETA.
    _WAYPOINTS = {
        "Checking that both installations are stopped…": .09,
        "Backing up and verifying the playthrough and market…": .23,
        "Checking the game and market formats…": .44,
        "Installing the verified save at the destination…": .71,
        "Removing the original save after verification…": .93,
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("saveMigrationProgress")
        self.message = _label("Preparing the transfer…")
        self.content.addWidget(self.message)

    def update_progress(self, text):
        set_translatable_text(self.message, text)
        waypoint = self._WAYPOINTS.get(text)
        if waypoint is not None:
            self.flight.set_position(waypoint)

    def reject(self):
        # A transfer may be between rename and verification. Esc must not
        # dismiss its progress window or offer an unsafe cancellation.
        pass

    def closeEvent(self, event):
        event.ignore()


class _TransferThread(QThread):
    progress = pyqtSignal(str)

    def __init__(self, request, verifier, parent):
        super().__init__(parent)
        self.request = request
        self.verifier = verifier
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = migrate(self.request, progress=self.progress.emit, verify_game=self.verifier)
        except Exception as error:
            self.error = str(error) or type(error).__name__


class _ArchiveThread(QThread):
    progress = pyqtSignal(str)

    def __init__(self, action, args, backup_path, title, parent):
        super().__init__(parent)
        self.action = action
        self.args = args
        self.backup_path = backup_path
        self.title = title
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = self.action(*self.args, progress=self.progress.emit)
        except Exception as error:
            self.error = str(error) or type(error).__name__


def _label(text="", *, subtle=False):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    if subtle:
        label.setStyleSheet("color: #afc3d2;")
    return mark_translatable(label)


def _translated_message(source):
    # The record path and unrecognized technical diagnostics remain literal.
    # Known launcher framing can be translated independently on each line.
    return "\n".join(translate_ui_phrase(line, allow_templates=True, template_min_literal=24)
                     for line in source.split("\n"))


def _panel(layout, heading):
    panel = QFrame()
    panel.setProperty("class", "signalInstrument")
    content = QVBoxLayout(panel)
    content.setContentsMargins(14, 11, 14, 12)
    content.setSpacing(8)
    label = _label(heading)
    label.setStyleSheet("color: #aee7ef; font-weight: 600;")
    content.addWidget(label)
    layout.addWidget(panel)
    return content


def _choice(label, group, parent):
    button = QRadioButton(label, parent)
    button.setStyleSheet("""
        QRadioButton { color: #d7e5ec; spacing: 8px; padding: 5px; }
        QRadioButton::indicator { width: 14px; height: 14px; border-radius: 8px;
            border: 1px solid #8296a5; background: #08111d; }
        QRadioButton::indicator:checked { border: 1px solid #00c8e0; background: #00c8e0; }
        QRadioButton:focus { border: 1px solid #00c8e0; border-radius: 3px; }
    """)
    group.addButton(button)
    return button


class SaveMigrationPage(QWidget):
    busy_changed = pyqtSignal(object)
    transfer_finished = pyqtSignal(object)

    def __init__(self, *, verifier, can_start, installation_label, parent=None,
                 installation_from_profile=SaveInstallation.from_profile):
        super().__init__(parent)
        self.setProperty("deepSignal", True)
        self._verifier = verifier
        self._can_start = can_start
        self._installation_label = installation_label
        self._installation_from_profile = installation_from_profile
        self._worker = None
        self._dialog = None
        self._seed = None
        self._last_backup = None
        self._status_source = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 14, 24, 14)
        layout.setSpacing(11)
        self.page_header = PageHeader(
            "Saves", "Back up, restore, or transfer an EveJS playthrough.",
            "", self,
        )
        layout.addWidget(self.page_header)
        from ..ui.save_guide import launch_button
        self.save_guide_button = launch_button(self)
        self.page_header.add_action(self.save_guide_button)
        self.save_guide_scroll = scroll

        self.sections = QTabWidget()
        self.sections.setDocumentMode(True)
        self.sections.setAccessibleName("Save actions")
        layout.addWidget(self.sections)
        self.backup_source, self.backup_action = self._archive_section(
            "Back Up Save", "Save the playthrough and Market together in a portable file.",
            "Back up from", "Create Save Backup…", self._back_up,
        )
        self.restore_target, self.restore_action = self._archive_section(
            "Restore from File", "Restore Game and Market to an installation on the version named in the backup.",
            "Restore to", "Choose Save Backup…", self._restore,
        )
        transfer_panel = QWidget()
        transfer_layout = QVBoxLayout(transfer_panel)
        transfer_layout.setContentsMargins(0, 14, 0, 0)
        transfer_layout.setSpacing(11)
        self.sections.addTab(transfer_panel, "Copy or Move")
        self._build_transfer(transfer_layout)
        transfer_layout.addStretch()
        from ..widgets.pilot_hangar import PilotHangar
        self.pilot_hangar = PilotHangar(self)
        self.sections.addTab(self.pilot_hangar, "")
        self.sections.currentChanged.connect(self.pilot_hangar.fit_page)
        self.sections.setCurrentIndex(0)
        self._section_reveal = PageReveal(self.sections)
        self.sections.currentChanged.connect(
            lambda index: self._section_reveal.start(self.sections.widget(index))
        )
        self.status = _label()
        self.status.setProperty("i18nIgnore", True)
        layout.addWidget(self.status)
        self.backup_button = QPushButton("Open backup folder")
        self.backup_button.hide()
        self.backup_button.clicked.connect(self._open_backup)
        layout.addWidget(self.backup_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()
        self._render()
        register_translatable_widget_tree(self)
        self.retranslate_ui()

    def _archive_section(self, title, summary, field, button_text, action):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 14, 0, 0)
        form = _panel(layout, title)
        form.setContentsMargins(20, 17, 20, 18)
        form.setSpacing(12)
        form.addWidget(_label(summary, subtle=True))
        picker = QComboBox()
        picker.setAccessibleName(field)
        form.addWidget(_label(field))
        form.addWidget(picker)
        form.addWidget(_label("Stop Game and Market for the selected installation first.", subtle=True))
        button = QPushButton(button_text)
        button.setProperty("class", "signalPrimary")
        button.clicked.connect(action)
        form.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()
        self.sections.addTab(panel, title)
        return picker, button

    def _build_transfer(self, layout):
        route = _panel(layout, "INSTALLATIONS")
        columns = QGridLayout()
        route.addLayout(columns)
        self.from_label = _label("COPY FROM")
        self.to_label = _label("COPY TO")
        self.source = QComboBox()
        self.target = QComboBox()
        self.source.setAccessibleName("Source installation")
        self.target.setAccessibleName("Destination installation")
        self.source_detail = _label(subtle=True)
        self.target_detail = _label(subtle=True)
        self.swap = QPushButton("⇄  Swap")
        self.swap.clicked.connect(self._swap)
        for column, title, picker, details in (
            (0, self.from_label, self.source, self.source_detail),
            (2, self.to_label, self.target, self.target_detail),
        ):
            columns.setColumnStretch(column, 1)
            columns.addWidget(title, 0, column)
            columns.addWidget(picker, 1, column)
            columns.addWidget(details, 2, column)
            picker.currentIndexChanged.connect(self._route_changed)
        columns.addWidget(self.swap, 1, 1)
        self.route_note = _label(subtle=True)
        route.addWidget(self.route_note)

        content_panel = _panel(layout, "WHAT TO BRING")
        content_panel.addWidget(_label("Playthrough · Always included"))
        content_panel.addWidget(_label("Characters, ships, inventories, wallets, portraits and world progress.", subtle=True))
        content_panel.addWidget(_label("Market"))
        self.market = QButtonGroup(self)
        self.fresh = _choice("Start with a fresh market", self.market, self)
        self.bring = _choice("Bring market data", self.market, self)
        self.fresh.setChecked(True)
        options = QHBoxLayout()
        options.addWidget(self.fresh, 1)
        options.addWidget(self.bring, 1)
        content_panel.addLayout(options)
        self.market_note = _label()
        content_panel.addWidget(self.market_note)
        self.seed_button = QPushButton("Choose a clean market seed…")
        self.seed_button.clicked.connect(self._choose_seed)
        self.seed_detail = _label(subtle=True)
        seed_row = QHBoxLayout()
        seed_row.addWidget(self.seed_button)
        seed_row.addWidget(self.seed_detail, 1)
        content_panel.addLayout(seed_row)
        self.market.buttonToggled.connect(self._render)
        self.copy_client_settings = QCheckBox("Copy overview, hotkeys and window layouts")
        content_panel.addWidget(self.copy_client_settings)
        self.client_settings_note = _label(subtle=True)
        content_panel.addWidget(self.client_settings_note)

        action = _panel(layout, "TRANSFER TYPE")
        self.mode = QButtonGroup(self)
        self.copy = _choice("Copy", self.mode, self)
        self.move = _choice("Move", self.mode, self)
        self.copy.setChecked(True)
        buttons = QHBoxLayout()
        buttons.addWidget(self.copy)
        buttons.addWidget(self.move)
        buttons.addStretch()
        self.review = QPushButton("Review transfer")
        self.review.setProperty("class", "signalPrimary")
        self.review.clicked.connect(self._review)
        buttons.addWidget(self.review)
        action.addLayout(buttons)
        self.mode_note = _label(subtle=True)
        action.addWidget(self.mode_note)
        self.mode.buttonToggled.connect(self._render)
        action.addWidget(_label("The destination is backed up before its save or market is replaced.", subtle=True))
    def retranslate_ui(self):
        self._render()
        self._set_status(self._status_source)
        retranslate_widget_tree(self, current_language())
        for index, phrase in enumerate(("Back Up Save", "Restore from File", "Copy or Move")):
            self.sections.setTabText(index, translate_ui_phrase(phrase))
        self.pilot_hangar.translate()

    def _set_status(self, source):
        self._status_source = source
        self.status.setText(_translated_message(source))

    @property
    def busy(self):
        return self._worker is not None

    def set_installations(self, profiles, active):
        if self.busy:
            return
        previous = (self.source.currentData(), self.target.currentData())
        entries = [entry for entry in profiles if entry["settings"].get("evejs_root")]
        self.pilot_hangar.set_worlds(entries, active)
        first = self.source.currentData(Qt.ItemDataRole.UserRole + 1) or active
        second = self.target.currentData(Qt.ItemDataRole.UserRole + 1)
        keys = [entry["id"] for entry in entries]
        if first not in keys:
            first = next(iter(keys), None)
        if second not in keys:
            second = next((identity for identity in keys if identity != first), None)
        for picker, desired in ((self.source, first), (self.target, second),
                                (self.backup_source, active), (self.restore_target, active)):
            picker.blockSignals(True)
            picker.clear()
            for entry in entries:
                picker.addItem(self._installation_label(entry), self._installation_from_profile(entry))
                picker.setItemData(picker.count() - 1, entry["id"], Qt.ItemDataRole.UserRole + 1)
            if desired in keys:
                picker.setCurrentIndex(keys.index(desired))
            picker.blockSignals(False)
        if previous != (self.source.currentData(), self.target.currentData()):
            self._seed = None
            self._set_status("")
        self._render()

    def _swap(self):
        left, right = self.source.currentIndex(), self.target.currentIndex()
        self.source.setCurrentIndex(right)
        self.target.setCurrentIndex(left)

    def _route_changed(self):
        self._seed = None
        self._set_status("")
        self._render()

    def _render(self, *_):
        source, target = self.source.currentData(), self.target.currentData()
        for record, label in ((source, self.source_detail), (target, self.target_detail)):
            mode = "Docker" if record and record.settings.get("runtime_backend") == "docker_compose" else "Native"
            if record:
                try:
                    version = record.version
                except (OSError, ValueError):
                    version = None
                version = version or translate_ui_phrase("Unknown version")
                label.setText(f"{translate_ui_phrase(mode)} · EveJS {version}\n{record.root}")
            else:
                label.clear()
        ready = bool(source and target and source.root != target.root)
        separate = bool(target and target.settings.get("client_settings_mode", "separate") == "separate")
        self.copy_client_settings.setEnabled(ready and separate and not self.busy)
        set_translatable_text(self.client_settings_note,
            "Copies saved client preferences into independent destination profiles."
            if separate else "Use Separate client settings at the destination to copy per-character preferences.")
        self.swap.setEnabled(ready)
        self.review.setEnabled(ready and not self.busy)
        self.backup_action.setEnabled(self.backup_source.count() > 0 and not self.busy)
        self.restore_action.setEnabled(self.restore_target.count() > 0 and not self.busy)
        if self.source.count() < 2:
            note = "Register two installations before starting a transfer."
        elif not ready:
            note = "Choose two different installations."
        else:
            note = ("Stop Game and Market on both installations before transferring.\n"
                    "Both installations must use the same verified EveJS base version and save format.")
        set_translatable_text(self.route_note, note)
        verb = "MOVE" if self.move.isChecked() else "COPY"
        set_translatable_text(self.from_label, verb + " FROM")
        set_translatable_text(self.to_label, verb + " TO")
        fresh = self.fresh.isChecked()
        set_translatable_text(self.market_note,
            "Items listed for sale won’t appear in the new inventory. "
            "Cancel active sell orders and collect the items in the source installation before transferring. "
            "ISK tied up in open buy orders stays behind too." if fresh else
            "Bring orders, escrow and market history when the source and destination formats match."
        )
        self.market_note.setStyleSheet("color: #ffd070;" if fresh else "color: #afc3d2;")
        self.seed_button.setVisible(fresh)
        self.seed_detail.setVisible(fresh)
        if self._seed:
            self.seed_detail.setText(self._seed.name)
            self.seed_detail.setProperty("i18nIgnore", True)
        else:
            self.seed_detail.setProperty("i18nIgnore", False)
            set_translatable_text(self.seed_detail, "Uses the destination market if it is still clean.")
        set_translatable_text(self.mode_note,
            "The original save is backed up and removed after the destination copy is verified."
            if self.move.isChecked() else "Your original playthrough stays where it is."
        )

    def _choose_seed(self):
        path, _ = LocalizedFileDialog.getOpenFileName(
            self, "Choose a clean market seed", "", "SQLite databases (*.sqlite *.db)"
        )
        if path:
            self._seed = Path(path)
            self._render()

    def _back_up(self):
        installation = self.backup_source.currentData()
        if self.busy or installation is None or not self._can_start():
            return
        selected, _ = LocalizedFileDialog.getSaveFileName(
            self, "Create Save Backup", suggested_backup_name(installation), BACKUP_FILTER,
        )
        if selected and self._can_start():
            path = Path(selected if selected.lower().endswith(BACKUP_SUFFIX) else selected + BACKUP_SUFFIX)
            self._start_worker(
                _ArchiveThread(backup_save, (installation, path), path, "Save backup verified.", self),
                self._archive_finished,
            )

    def _restore(self):
        installation = self.restore_target.currentData()
        if self.busy or installation is None or not self._can_start():
            return
        selected, _ = LocalizedFileDialog.getOpenFileName(self, "Choose Save Backup", "", BACKUP_FILTER)
        if not selected:
            return
        path = Path(selected)
        try:
            info = inspect_backup(path)
            if info.version != installation.version:
                raise SaveMigrationError(f"Prepare an installation on EveJS {info.version} to restore this backup.")
        except (OSError, RuntimeError, ValueError) as error:
            QMessageBox.warning(self, "Restore from File", str(error))
            return
        choice = QMessageBox.warning(
            self, "Restore this playthrough?",
            f"{path.name}\nEveJS {info.version} · {info.created}\n\n"
            f"{installation.name}\n{installation.root}\n\n"
            "Restore the Game and Market from this file? The current destination save is backed up first.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if choice == QMessageBox.StandardButton.Yes and self._can_start():
            self._start_worker(
                _ArchiveThread(restore_save, (installation, path, info), None, "Playthrough restored.", self),
                self._archive_finished,
            )

    def _review(self):
        if self.busy or not self._can_start():
            return
        source, target = self.source.currentData(), self.target.currentData()
        if not source or not target or source.root == target.root:
            return
        request = Transfer(source, target, self.move.isChecked(), self.bring.isChecked(), self._seed,
                           carry_client_settings=self.copy_client_settings.isEnabled() and self.copy_client_settings.isChecked())
        try:
            review_transfer(request)
        except (OSError, SaveMigrationError, ValueError) as error:
            self._set_status(str(error))
            self._show_outcome(request, "Save Migration stopped", str(error))
            return
        action = "Move playthrough" if request.move else "Copy playthrough"
        dialog = _MigrationDialog(self, title=action)
        dialog.setObjectName("saveMigrationReview")
        content = dialog.content
        route = QHBoxLayout()
        verb = "MOVE" if request.move else "COPY"
        for direction, name, installation in (
            ("FROM", self.source.currentText(), source),
            ("TO", self.target.currentText(), target),
        ):
            panel = _panel(route, f"{verb} {direction}")
            location = _label(subtle=True)
            location.setProperty("i18nIgnore", True)
            location.ensurePolished()
            location.setText(location.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, 210))
            location.setToolTip(name)
            location.setAccessibleName(name)
            panel.addWidget(location)
            path = str(installation.root)
            path_label = _label(subtle=True)
            path_label.setObjectName("saveMigrationPath")
            path_label.setProperty("i18nIgnore", True)
            path_label.ensurePolished()
            path_label.setText(path_label.fontMetrics().elidedText(
                path, Qt.TextElideMode.ElideMiddle, 210,
            ))
            path_label.setToolTip(path)
            path_label.setAccessibleName(path)
            panel.addWidget(path_label)
        content.addLayout(route)
        content.addWidget(_label(
            "Move the playthrough after verifying its destination copy." if request.move else
            "Copy the playthrough and keep the original."
        ))
        content.addWidget(_label("Any existing destination save and market are backed up first."))
        if request.carry_client_settings:
            content.addWidget(_label("Copy saved overview, hotkeys and window layouts. Existing destination preferences are backed up first."))
        if request.carry_market:
            content.addWidget(_label("Bring the market database if the formats match."))
        else:
            content.addWidget(_label("Start with a clean destination market. Orders and their escrow stay behind."))
        if request.move and not request.carry_market:
            content.addWidget(_label("The old market remains in the source installation."))
        acknowledge = QCheckBox("I’ve checked my open orders and understand what stays behind.")
        if not request.carry_market:
            content.addWidget(acknowledge)
        controls = QHBoxLayout()
        controls.addStretch()
        back = QPushButton("Back")
        back.clicked.connect(dialog.reject)
        back.setDefault(True)
        controls.addWidget(back)
        confirm = QPushButton(action)
        confirm.setAutoDefault(False)
        confirm.setProperty("class", "signalPrimary")
        confirm.setEnabled(request.carry_market)
        confirm.clicked.connect(dialog.accept)
        acknowledge.toggled.connect(confirm.setEnabled)
        controls.addWidget(confirm)
        content.addLayout(controls)
        register_translatable_widget_tree(dialog)
        if dialog.exec() == QDialog.DialogCode.Accepted and self._can_start():
            self._start(request)
        dialog.deleteLater()

    def _start(self, request):
        self._start_worker(_TransferThread(request, self._verifier, self), self._finished)

    def _start_worker(self, worker, finished):
        waiting = _TransferProgressDialog(self)
        waiting.setWindowModality(Qt.WindowModality.ApplicationModal)
        waiting.setWindowFlag(Qt.WindowType.CustomizeWindowHint, True)
        waiting.setWindowFlag(Qt.WindowType.WindowTitleHint, True)
        worker.progress.connect(waiting.update_progress)
        worker.finished.connect(finished)
        self._worker, self._dialog = worker, waiting
        self.busy_changed.emit(worker)
        register_translatable_widget_tree(waiting)
        waiting.show()
        try:
            worker.start()
        except Exception as error:
            worker.error = str(error) or type(error).__name__
            finished()

    def _finish_worker(self):
        worker, self._worker = self._worker, None
        dialog, self._dialog = self._dialog, None
        dialog.done(QDialog.DialogCode.Accepted)
        dialog.deleteLater()
        self.busy_changed.emit(None)
        worker.deleteLater()
        return worker

    def _archive_finished(self):
        worker = self._finish_worker()
        if worker.error:
            self._set_status(worker.error)
            QMessageBox.warning(self, "Saves", worker.error)
        else:
            path = worker.backup_path or worker.result
            self._last_backup = path.parent if worker.backup_path else path
            self.backup_button.show()
            self._set_status(f"{worker.title}\n{path}")
        self._render()

    def _finished(self):
        worker = self._finish_worker()
        request, result, error = worker.request, worker.result, worker.error
        if error:
            outcome, detail = "Save Migration stopped", error
        else:
            outcome = "Playthrough moved." if result.moved else "Playthrough copied."
            detail = result.note
            if result.client_settings_count:
                summary = translate_ui_phrase("Saved client settings copied.")
                detail = f"{detail}\n{summary}" if detail else summary
            self._last_backup = result.backup
            self.backup_button.show()
            self.transfer_finished.emit(request)
        self._set_status(detail or outcome)
        self._render()
        self._show_outcome(request, outcome, detail, warning=bool(result and result.note))

    def _show_outcome(self, request, outcome, detail="", *, warning=False):
        stopped = outcome == "Save Migration stopped"
        accent = "#ff8c96" if stopped else "#ffcf72" if warning else "#72f0c1"
        dialog = _MigrationDialog(self, title=outcome, accent=accent, position=0.0 if stopped else 1.0)
        dialog.setObjectName("saveMigrationOutcome")
        route = _label()
        route.setObjectName("saveMigrationRoute")
        route.setProperty("i18nIgnore", True)
        route.setStyleSheet(f"color: {accent}; font-size: 15px; font-weight: 600;")
        route.ensurePolished()
        route_name = f"{request.source.name}  →  {request.destination.name}"
        route.setText(route.fontMetrics().elidedText(route_name, Qt.TextElideMode.ElideMiddle, 480))
        route.setToolTip(route_name)
        route.setAccessibleName(route_name)
        dialog.content.addWidget(route)
        if detail:
            message = QPlainTextEdit(_translated_message(detail))
            message.setObjectName("saveMigrationDetail")
            message.setReadOnly(True)
            message.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            message.setMaximumHeight(140)
            dialog.content.addWidget(message)
        controls = QHBoxLayout()
        controls.addStretch()
        ok = QPushButton("OK")
        ok.setProperty("class", "signalPrimary")
        ok.setDefault(True)
        ok.clicked.connect(dialog.accept)
        controls.addWidget(ok)
        dialog.content.addLayout(controls)
        register_translatable_widget_tree(dialog)
        dialog.exec()
        dialog.deleteLater()

    def _open_backup(self):
        if self._last_backup is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_backup)))
