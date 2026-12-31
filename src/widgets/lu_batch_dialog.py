"""One checked LU release, one explicit selection, one background operation."""
from __future__ import annotations

from functools import partial
from threading import Event
import time

from PyQt6.QtCore import QThread, QTimer, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from src.core.lu_world_update import release_label
from src.i18n import translate_ui_phrase as tr
from src.translations_installations import recovery_detail
from src.widgets import lu_setup_style as style


class _Worker(QThread):
    progress = pyqtSignal(str, str, object)

    def __init__(self, owner, operation):
        super().__init__(owner)
        self.operation = operation
        self.cancel = Event()
        self.started_at = time.monotonic()
        self.result = None
        self.error = ""

    def report(self, identity, message, percent=None):
        self.progress.emit(identity or "", message, percent)

    def run(self):
        try:
            self.result = self.operation(self.report, self.cancel)
        except Exception as error:
            self.error = str(error) or type(error).__name__


def _label(text="", name=""):
    label = QLabel()
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setText(text)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def _button(text, clicked):
    button = QPushButton(tr(text))
    button.setAutoDefault(False)
    button.clicked.connect(clicked)
    return button


class LUBatchDialog(QDialog):
    """Keep the live profile unchanged while selecting playthroughs by stable ID."""

    def __init__(self, rows, *, check, run, parent=None):
        super().__init__(parent)
        self._check, self._run = check, run
        self.worker = self.next_page = self.offer = None
        self._mode = "initial"
        self.results = {}
        self.checks, self.notes, self.versions = {}, {}, {}
        self._targets = ()
        self.setWindowTitle(tr("Update Living Universe"))
        self.resize(760, 455 if len(rows) <= 1 else 570)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)

        self.release = _label(tr("Checking GitHub…"))
        layout.addWidget(style.Strip(self, self.release))
        self.heading = _label()
        self.heading.setProperty("setupHeading", True)
        layout.addWidget(self.heading)
        self.list = QScrollArea()
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setWidgetResizable(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setMinimumHeight(98)
        layout.addWidget(self.list, 1)
        self.notice = _label(tr("The launcher stops managed services and backs up your world and market. "
                                "If migration is needed, it creates a separate folder."))
        layout.addWidget(self.notice)
        activity = QHBoxLayout()
        self.status = _label()
        self.elapsed = _label()
        self.elapsed.setWordWrap(False)
        activity.addWidget(self.status, 1)
        activity.addWidget(self.elapsed)
        layout.addLayout(activity)
        self.progress_bar = QProgressBar()
        self.progress_bar.setAccessibleName(tr("Update progress"))
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(8)
        layout.addWidget(self.progress_bar)
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._tick)

        buttons = QHBoxLayout()
        self.advanced_button = _button("Local file, rollback or recovery…", lambda: self._route("advanced"))
        self.close_button = _button("Close", self.reject)
        self.update_button = _button("Update", self._primary)
        self.update_button.setProperty("setupPrimary", True)
        buttons.addWidget(self.advanced_button)
        buttons.addStretch()
        buttons.addWidget(self.close_button)
        buttons.addWidget(self.update_button)
        layout.addLayout(buttons)
        style.apply(self, style.faction(self))
        self._display(rows)
        self._controls()

    def showEvent(self, event):
        super().showEvent(event)
        if self._mode == "initial":
            self._start("checking", self._check)

    def _display(self, rows):
        self.rows = tuple(rows)
        self.checks.clear()
        self.notes.clear()
        self.versions.clear()
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 6, 0)
        column.setSpacing(7)
        for row in self.rows:
            frame = QFrame()
            frame.setObjectName("world")
            frame.setStyleSheet("QFrame#world {background:%s; border-radius:5px;}" % self.property("luFrameColor"))
            grid = QGridLayout(frame)
            grid.setContentsMargins(13, 9, 13, 9)
            grid.setVerticalSpacing(4)
            grid.setHorizontalSpacing(10)
            grid.setColumnStretch(1, 1)
            if len(self.rows) > 1:
                choice = QCheckBox()
                choice.setAccessibleName(row.name)
                choice.setChecked(row.active and not row.blocked)
                choice.toggled.connect(self._controls)
                grid.addWidget(choice, 0, 0, 2, 1)
                self.checks[row.id] = choice
            name = _label(row.name)
            name.setProperty("setupHeading", True)
            name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            grid.addWidget(name, 0, 1)
            tag = tr(row.backend) + ("  ·  " + tr("Current") if row.active else "")
            grid.addWidget(_label(tag), 0, 2, Qt.AlignmentFlag.AlignRight)
            self.versions[row.id] = _label(row.version)
            grid.addWidget(self.versions[row.id], 1, 1, 1, 2)
            note = self.notes[row.id] = _label(tr(row.blocked))
            note.setVisible(bool(row.blocked))
            grid.addWidget(note, 2, 1, 1, 2)
            column.addWidget(frame)
        column.addStretch()
        self.list.setWidget(body)

    def _selected(self):
        return tuple(row.id for row in self.rows if not row.blocked and
                     (len(self.rows) == 1 or self.checks[row.id].isChecked()))

    def _controls(self):
        busy = self.worker is not None
        selecting = self._mode == "select"
        multiple = len(self.rows) > 1
        for row in self.rows:
            if multiple:
                self.checks[row.id].setEnabled(selecting and not row.blocked)
        self.heading.setText(tr("Playthroughs") if multiple else tr("Installed"))
        self.advanced_button.setEnabled(not busy)
        self.close_button.setText(tr("Cancel safely" if busy else "Close"))
        self.close_button.setEnabled(not busy or not self.worker.cancel.is_set())
        self.progress_bar.setVisible(busy)
        self.notice.setVisible(selecting)
        self.update_button.setVisible(not busy)
        if selecting:
            count = len(self._selected())
            self.update_button.setText(tr("Update selected") + f" ({count})" if multiple else tr("Update"))
            self.update_button.setEnabled(count > 0)
            self.status.setText(tr("Choose the playthroughs to update.") if multiple else tr("Ready to update"))
        else:
            self.update_button.setEnabled(not busy)
            self.update_button.setText(tr("Go to Home" if self._mode == "results" else "Check again"))

    def _route(self, page):
        if self.worker is None:
            self.next_page = page
            self.accept()

    def _primary(self):
        if self.worker is not None:
            return
        if self._mode == "results":
            self._route("home")
        elif self._mode == "select":
            self._targets = self._selected()
            if self._targets and self.offer is not None:
                for key in self._targets:
                    self._note(key, tr("Queued"))
                self._start("running", partial(self._run, self._targets, self.offer))
        else:
            self._start("checking", self._check)

    def _start(self, mode, operation):
        self._mode = mode
        if mode == "checking":
            self._targets = ()
            self.offer = None
            self.release.setText(tr("Checking GitHub…"))
        self.worker = _Worker(self, operation)
        self.worker.progress.connect(self._progress)
        self.worker.finished.connect(self._finished)
        self.status.setText(tr("Checking for updates…" if mode == "checking" else "Preparing update…"))
        self.progress_bar.setRange(0, 0)
        self._controls()
        self._tick()
        self._timer.start()
        self.worker.start()

    def _tick(self):
        if self.worker:
            elapsed = int(time.monotonic() - self.worker.started_at)
            self.elapsed.setText(f"{tr('Elapsed')}   {elapsed // 60:02}:{elapsed % 60:02}")

    def _note(self, key, text):
        note = self.notes[key]
        note.setText(text)
        note.show()

    @pyqtSlot(str, str, object)
    def _progress(self, key, message, percent):
        if self.worker is None or self.sender() is not self.worker:
            return
        measured = type(percent) is int and 0 <= percent <= 100
        self.progress_bar.setRange(0, 100 if measured else 0)
        if measured:
            self.progress_bar.setValue(percent)
        text = tr(message) + (f"  ·  {percent}%" if measured else "")
        if key in self.notes:
            self._note(key, text)
            self.list.ensureWidgetVisible(self.notes[key])
            name = next(row.name for row in self.rows if row.id == key)
            text = f"{name}  ·  {text}"
        if not self.worker.cancel.is_set():
            self.status.setText(text)

    @pyqtSlot()
    def _finished(self):
        self._tick()
        self._timer.stop()
        worker, self.worker = self.worker, None
        worker.deleteLater()
        if self._mode == "checking" and worker.cancel.is_set():
            super().reject()
            return
        if worker.error:
            self._mode = "error"
            self.status.setText(recovery_detail(worker.error)[:600])
            if self._targets:
                for key in self._targets:
                    self._note(key, tr("Check status before retrying."))
            else:
                self.release.setText(tr("Release unavailable"))
        elif self._mode == "checking":
            self.offer, rows = worker.result
            self._display(rows)
            self.release.setText(tr("Available release") + "   " + release_label(self.offer.version)
                                 if self.offer else tr("Release unavailable"))
            if self.offer and any(not row.blocked for row in self.rows):
                self._mode = "select"
            else:
                self._mode = "idle"
                if self.offer and self.rows and all(row.blocked == "Up to date" for row in self.rows):
                    self.status.setText(tr("Up to date"))
                elif not self.offer:
                    self.status.setText(tr("Could not check for updates. Try again or choose a local file."))
                else:
                    self.status.setText(tr("No playthroughs available to update."))
        else:
            self._mode = "results"
            self.results = worker.result
            complete = 0
            for key in self._targets:
                summary = self.results.get(key, tr("No result returned. Check the update log."))
                if summary.startswith("Updated"):
                    complete += 1
                    self.versions[key].setText(release_label(self.offer.version))
                self._note(key, recovery_detail(summary))
            if not complete:
                self._mode = "idle"
            self.status.setText(f"{tr('Updated')}   {complete} / {len(self._targets)}")
        self._controls()

    def reject(self):
        if self.worker is None:
            super().reject()
        elif not self.worker.cancel.is_set():
            self.worker.cancel.set()
            self.close_button.setEnabled(False)
            self.status.setText(tr("Cancelling safely. Waiting for the current step to finish…"))

    def closeEvent(self, event):
        if self.worker is not None:
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)
