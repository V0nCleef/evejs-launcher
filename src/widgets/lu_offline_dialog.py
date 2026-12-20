"""Edit the selected LU playthrough's next launch. No Monitor process is needed."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QLabel, QPushButton, QComboBox, QFrame, QVBoxLayout,
                             QHBoxLayout, QMessageBox, QApplication)
from ..core import lu_offline_settings as options
from ..core.living_universe import _DISPLAY_KEYS
from .lu_sandbox_text import PILOT_SIZE_LABELS
from orbit_i18n import tr
from wardrobe import color_set


class OfflineDialog(QDialog):
    def __init__(self, parent, record, name, race, focus=0):
        super().__init__(parent)
        self.record = record
        self.setWindowTitle(tr("Universe overview"))
        self.setObjectName("offlineSandbox")
        self.setProperty("ownPalette", True)
        c = color_set(race)
        ink, edge, panel = c["ink"], c["border"], c["card"]
        self.setStyleSheet(f"""
            QDialog#offlineSandbox {{background:{c['deep']};color:white;}}
            QLabel {{color:#eef1f3;background:transparent;font-size:14px;border:0;}}
            QLabel#sector {{font-size:11px;letter-spacing:2px;color:{ink};font-weight:600;}}
            QLabel#heading {{font-size:24px;font-weight:600;}}
            QLabel#hint {{color:#bfc7cf;font-size:13px;}}
            QFrame#settings {{background:{panel};border:1px solid {edge};}}
            QPushButton, QComboBox {{color:#edf1f4;background:{c['bg']};border:1px solid {edge};
                padding:6px 12px;min-height:21px;font-size:14px;}}
            QComboBox QAbstractItemView {{color:white;background:{c['deep']};selection-background-color:{edge};}}
            QPushButton:hover,QPushButton:focus,QComboBox:focus {{border:1px solid {ink};}}
            QPushButton:checked, QPushButton#save:enabled {{background:{ink};color:#111820;font-weight:600;}}
            QPushButton:disabled,QComboBox:disabled {{color:#99a3ae;background:{c['bg']};}}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(23,20,23,20)
        layout.setSpacing(11)
        def label(text, role=""):
            item = QLabel(text)
            item.setTextFormat(Qt.TextFormat.PlainText)
            item.setObjectName(role)
            item.setWordWrap(True)
            return item
        layout.addWidget(label("LIVING UNIVERSE    /    "+("DOCKER" if record.docker else "NATIVE"), "sector"))
        layout.addWidget(label(name, "heading"))
        layout.addWidget(label(tr("Save settings now. They take effect the next time you start Game."), "hint"))
        frame = QFrame()
        frame.setObjectName("settings")
        grid = QVBoxLayout(frame)
        grid.setContentsMargins(16,12,16,12)
        grid.setSpacing(9)
        self.fields = []
        self.original = []
        for i, (title, section, key, variable) in enumerate(_DISPLAY_KEYS):
            text = tr(title or "Configured pilots")
            line = QHBoxLayout()
            lab = label(text)
            line.addWidget(lab,1)
            value = record.values[i]
            if not i or value is None or record.docker:
                control = QComboBox()
                if record.docker:
                    control.addItem(tr("Use container setting"),None)
                elif value is None:
                    control.addItem(tr("Settings unverified"),None)
                if i:
                    for state in (True,False):
                        control.addItem(tr("Enabled" if state else "Disabled"),state)
                else:
                    for count in sorted(set(options.SIZES) | ({value} if value else set())):
                        text_count = self.locale().toString(count)
                        if PILOT_SIZE_LABELS.get(count) == "experimental":
                            text_count += " · " + tr("Experimental")
                        control.addItem(text_count,count)
                        if count not in options.SIZES:control.model().item(control.count()-1).setEnabled(False)
                control.setCurrentIndex(control.findData(value) if value is not None else 0)
                control.currentIndexChanged.connect(self.refresh)
            else:
                control = QPushButton()
                control.setAutoDefault(False)
                control.setCheckable(True)
                control.setChecked(value)
                control.toggled.connect(self.refresh)
            control.setFixedWidth(217)
            control.setAccessibleName(text)
            lab.setBuddy(control)
            if record.locked[i]:
                control.setDisabled(True)
                control.setToolTip(variable if value is not None else tr("Settings unverified"))
            line.addWidget(control)
            grid.addLayout(line)
            self.fields.append(control)
            self.original.append(self.value(control))
        layout.addWidget(frame)
        self.note = label("", "hint")
        self.note.setMinimumHeight(44)
        layout.addWidget(self.note)
        actions = QHBoxLayout()
        actions.addStretch()
        cancel = QPushButton(tr("Cancel"))
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.apply = QPushButton(tr("Save settings"))
        self.apply.setObjectName("save")
        self.apply.setAutoDefault(False)
        actions.addWidget(cancel)
        actions.addWidget(self.apply)
        layout.addLayout(actions)
        self.resize(550,446)
        self.fields[focus].setFocus()
        self.refresh()

    @staticmethod
    def value(widget):
        return widget.currentData() if isinstance(widget,QComboBox) else widget.isChecked()

    def changes(self):
        return {key:self.value(widget) for key,widget,old in zip(options.KEYS,self.fields,self.original)
                if widget.isEnabled() and self.value(widget)!=old}

    def refresh(self,*_):
        for widget in self.fields:
            if isinstance(widget,QPushButton):
                widget.setText(tr("Enabled" if widget.isChecked() else "Disabled"))
        self.apply.setEnabled(bool(self.changes()))
        message = tr("Lowering the pilot count can remove NPCs on the next start. Back up your world first.")
        if self.value(self.fields[1]) is False:
            message = tr("NPC pilots are off. Features that depend on them may be inactive.")
        elif self.record.docker:
            message = tr("Explicit choices override the container. Choose the container setting to release an override.")
        if any(self.record.locked):
            message += " "+tr("Locked values are unverified or set by the environment.")
        self.note.setText(message)


def edit(window, focus=0):
    page = window._lu_page
    def stopped():
        if (window._lu_preview or window._close_in_progress or page.scan_active
                or window._lu_world_update_dialog is not None or window._lu_install_dialog is not None
                or not getattr(window, "editions", None)):
            raise ValueError(options.STOP)
        if (window._cfg.get("evejs_root") != page.inspection.root or page.inspection.kind != 'current'
                or window._cfg.get("active_installation_profile") != (window._registered_lu() or {}).get("id")):
            raise ValueError(options.UNAVAILABLE)
        reason = window._installation_bar.rejection()
        if reason:
            raise ValueError(reason)
    try:
        stopped()
        record = options.review(window._cfg)
        dialog = OfflineDialog(window,record,window._registered_lu()["name"],window.empire,focus)
    except (OSError,ValueError,TypeError,KeyError,RuntimeError) as exc:
        QMessageBox.warning(window,tr("Universe overview"),str(exc))
        return
    def commit():
        changes = dialog.changes()
        if not changes:
            return
        count = changes.get(options.KEYS[0])
        if count is not None and (not record.values[0] or count < record.values[0]):
            if QMessageBox.question(dialog,tr("Configured pilots"),
                    tr("Lowering the pilot count can remove NPCs on the next start. Back up your world first.")
                    + "\n\n" + tr("Save settings") + "?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
                return
        dialog.apply.setDisabled(True)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            options.save(record,changes,lambda:window._cfg,stopped)
        except Exception as exc:
            dialog.note.setText(str(exc) if isinstance(exc,ValueError) else
                tr("Could not verify or save these settings. Refresh and check the selected world."))
            dialog.apply.setEnabled(True)
            return
        finally:
            QApplication.restoreOverrideCursor()
        dialog.accept()
    dialog.apply.clicked.connect(commit)
    if dialog.exec()==QDialog.DialogCode.Accepted:
        page.refresh()
    dialog.deleteLater()
