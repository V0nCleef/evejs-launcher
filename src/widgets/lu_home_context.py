"""Prototype-only installation choices in the existing Deep Signal shell."""
from functools import lru_cache
import json
from pathlib import Path
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QWidget,QFrame,QLabel,QPushButton,QHBoxLayout,QVBoxLayout,QDialog,QSizePolicy,QComboBox
from src.ui.installation_coordinator import InstallationBar
from src.core.host import IS_LINUX

@lru_cache(maxsize=128)
def installation_kind(root):
    from src.core.lu_authors import lu_source_registration
    return 'living_universe' if lu_source_registration(root) is not None else 'evejs'


@lru_cache(maxsize=128)
def official_lu_installation(root):
    from src.core.lu_installation import LU_REPOSITORY, LU_DEVELOPMENT_BRANCH, RECEIPT_FILE
    try:
        path=Path(root)/RECEIPT_FILE
        if path.stat().st_size>65536:
            return False
        data=json.loads(path.read_text(encoding='utf-8'))
        return (isinstance(data,dict) and data.get('schema')=='evejs-lu-prototype-install.v1'
                and data.get('repository')==LU_REPOSITORY
                and data.get('branch')==LU_DEVELOPMENT_BRANCH)
    except (OSError,ValueError):
        return False

def installation_label(entry):
    kind=entry.get('settings',{}).get('installation_kind')
    if kind!='living_universe':kind=installation_kind(entry.get('settings',{}).get('evejs_root',''))
    return ('Living Universe' if kind=='living_universe' else 'EveJS Classic')+' - '+entry['name']

class InstallationChoices(QWidget):
    manual_requested = pyqtSignal()
    lu_requested = pyqtSignal()
    existing_lu_requested = pyqtSignal()
    installation_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('prototypeInstallationChoices')
        self.setProperty('deepSignal', True)
        self.setStyleSheet("""
            QWidget#prototypeInstallationChoices { background: transparent; }
            QFrame[luChoice="true"] {
                background-color: rgba(5, 14, 23, 172);
                border: 1px solid rgba(89, 148, 171, 155);
                border-radius: 6px;
            }
            QFrame[luChoice="true"]:hover {
                background-color: rgba(6, 20, 31, 188);
                border-color: #4acfe5;
            }
            QLabel { background: transparent; border: none; }
            QLabel[choiceRole="eyebrow"] {
                color: #61dcee; font-size: 12px; font-weight: 700;
            }
            QLabel[choiceRole="title"] {
                color: #f3f8fc; font-size: 28px; font-weight: 600;
            }
            QLabel[choiceRole="description"] {
                color: #e0edf5; font-size: 14px;
            }
            QPushButton {
                background-color: rgba(9, 31, 44, 220);
                color: #f3f8fc; border: 1px solid #40839a;
                border-radius: 4px; padding: 10px 14px;
                font-size: 13px; font-weight: 600;
            }
            QPushButton:hover {
                background-color: rgba(13, 58, 73, 235);
                border-color: #66e3f3; color: #ffffff;
            }
            QPushButton:focus { border: 2px solid #66e3f3; }
            QPushButton:pressed { background-color: #123b4b; }
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(20)
        self.manual_button = self._choice(
            layout, 'EXISTING INSTALLATION', 'EveJS',
            'Use an EveJS folder you already have. Keep its version, settings and saved world.',
            'Choose EveJS folder', self.manual_requested.emit)
        self.lu_button = self._choice(
            layout, 'NEW OR EXISTING SETUP', 'Living Universe',
            'Start a fresh LU world with its matching EveJS server and market included.',
            'Install Living Universe', self.lu_requested.emit)
        from src.widgets.ui_translation import set_translatable_text

        self.existing_lu_button = QPushButton(self.lu_button.parentWidget())
        set_translatable_text(self.existing_lu_button, "Use existing LU setup")
        self.existing_lu_button.setMinimumHeight(34)
        self.existing_lu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.existing_lu_button.clicked.connect(self.existing_lu_requested.emit)
        self.lu_button.parentWidget().layout().addWidget(self.existing_lu_button)
        self.evejs_selector,self.open_evejs_button=self._registered_choice(self.manual_button,'Open EveJS')
        self.lu_selector,self.open_lu_button=self._registered_choice(self.lu_button,'Open Living Universe')
        self._registry_signature=None
        if IS_LINUX:
            self.lu_button.setText("Set up LU with Docker")
            self.existing_lu_button.setMinimumHeight(46)
            for label in self.lu_button.parentWidget().findChildren(QLabel):
                if label.property('choiceRole')=='description':
                    label.setText('Set up LU in Docker or select an existing Linux installation. Launch with a prepared Proton client.')


    def _registered_choice(self,setup_button,title):
        card=setup_button.parentWidget();box=card.layout()
        selector=QComboBox(card)
        selector.setAccessibleName(title+' installation')
        selector.setMinimumHeight(34);selector.setMinimumWidth(0)
        selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        selector.setMinimumContentsLength(12)
        selector.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        button=QPushButton(title,card);button.setMinimumHeight(46)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False:self.installation_selected.emit(selector.currentData() or ''))
        box.insertWidget(box.indexOf(setup_button),selector)
        box.insertWidget(box.indexOf(setup_button),button)
        selector.hide();button.hide()
        return selector,button

    def set_installations(self,entries,active):
        groups={'evejs':[],'living_universe':[]}
        for entry in entries:
            settings=entry.get('settings',{});root=settings.get('evejs_root','')
            if not root:continue
            kind=settings.get('installation_kind')
            if kind!='living_universe':kind=installation_kind(root)
            groups[kind].append((entry['id'],entry['name']))
        signature=(tuple(groups['evejs']),tuple(groups['living_universe']),active)
        if signature==self._registry_signature:return
        self._registry_signature=signature
        for kind,selector,button in (('evejs',self.evejs_selector,self.open_evejs_button),
                                     ('living_universe',self.lu_selector,self.open_lu_button)):
            selected=selector.currentData();items=groups[kind]
            selector.blockSignals(True);selector.clear()
            for identity,name in items:selector.addItem(name,identity)
            preferred=active if any(identity==active for identity,_ in items) else selected
            index=selector.findData(preferred)
            selector.setCurrentIndex(index if index>=0 else 0)
            selector.blockSignals(False)
            selector.setVisible(bool(items));button.setVisible(bool(items))
        self.manual_button.setText('Choose another EveJS folder' if groups['evejs'] else 'Choose EveJS folder')


    def _choice(self, layout, eyebrow, title, description, action, callback):
        frame = QFrame(self)
        frame.setProperty('luChoice', True)
        frame.setMinimumHeight(260)
        frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        box = QVBoxLayout(frame)
        box.setContentsMargins(24, 24, 24, 24)
        box.setSpacing(14)
        for role, text in (('eyebrow', eyebrow), ('title', title),
                           ('description', description)):
            label = QLabel(text, frame)
            label.setProperty('choiceRole', role)
            label.setWordWrap(True)
            box.addWidget(label)
        box.addStretch(1)
        button = QPushButton(action, frame)
        button.setMinimumHeight(46)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(callback)
        box.addWidget(button)
        layout.addWidget(frame, 1)
        return button


class InstallationWelcome(QWidget):
    """Center the installation chooser, including registered worlds."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('installationWelcome')
        self.setProperty('deepSignal', True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet("""
            QWidget#installationWelcome, QWidget#welcomeContent {
                background: transparent;
            }
            QLabel#welcomeEyebrow, QLabel#welcomeTitle,
            QLabel#welcomeSubtitle, QLabel#welcomeHint {
                background: transparent; border: none;
            }
            QLabel#welcomeEyebrow { color: #6be2f0; font-size: 12px; font-weight: 700; }
            QLabel#welcomeTitle { color: #f3f8fc; font-size: 34px; font-weight: 600; }
            QLabel#welcomeSubtitle { color: #e0edf5; font-size: 14px; }
            QLabel#welcomeHint { color: #c4d8e5; font-size: 12px; }
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 12, 0, 12)
        outer.addStretch(1)
        self.content = QWidget(self)
        self.content.setObjectName('welcomeContent')
        self.content.setMaximumWidth(900)
        self.content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        box = QVBoxLayout(self.content)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        for name, text in (
            ('welcomeEyebrow', 'DEEP SIGNAL // GET STARTED'),
            ('welcomeTitle', 'CHOOSE YOUR INSTALLATION'),
            ('welcomeSubtitle', 'Bring your own EveJS server, or begin a new Living Universe.'),
        ):
            label = QLabel(text, self.content)
            label.setObjectName(name)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            box.addWidget(label)
        box.addSpacing(18)
        self.choices = InstallationChoices(self.content)
        box.addWidget(self.choices)
        box.addSpacing(8)
        hint = QLabel('Your installations stay separate. Add and switch them from the footer.', self.content)
        hint.setObjectName('welcomeHint')
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        box.addWidget(hint)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(self.content, 100)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)


class PrototypeInstallationBar(InstallationBar):
    def select(self, index):
        from src.core.discovery import installation_folder_present
        from src.widgets.localized_dialogs import LocalizedMessageBox as Message
        identity = self.selector.itemData(index)
        cfg = self._launcher._cfg
        if identity and identity != cfg.get("active_installation_profile"):
            entry = next((p for p in cfg.get("installation_profiles", []) if p["id"] == identity), None)
            if entry is None or not installation_folder_present(entry["settings"].get("evejs_root")):
                # The footer and Playthrough Manager share this combo. Never
                # replace a valid current profile with a disconnected target.
                self.refresh()
                picker = getattr(self._launcher, "connected_selector", None)
                if picker is not None and picker.phase == "closed":
                    for side, rows in enumerate(picker.registry()):
                        row = next((r for r in rows if r[0] == identity), None)
                        if row is not None:
                            picker.missing_installation(row, side, anchor=self.selector)
                            return
                Message.information(self._launcher, "Choose installation",
                                    "This folder is unavailable. Reconnect the drive or add an installation.")
                return
        super().select(index)

    def refresh(self):
        # The base bar caches every registry entry; this bar hides empty inactive
        # entries. Rebuild if the active entry makes that filtered set change.
        entries=self._launcher._cfg.get('installation_profiles',[])
        expected=tuple(entry['id'] for entry in entries
                       if entry['settings'].get('evejs_root') or len(entries)==1
                       or entry['id']==self._launcher._cfg.get('active_installation_profile'))
        shown=tuple(self.selector.itemData(index) for index in range(self.selector.count()))
        if expected!=shown:
            self._displayed_entries=None
        super().refresh()
        entries={e['id']:e for e in self._launcher._cfg.get('installation_profiles',[])}
        self.selector.blockSignals(True)
        for index in range(self.selector.count()-1,-1,-1):
            entry=entries.get(self.selector.itemData(index))
            if entry:
                if not entry['settings'].get('evejs_root') and len(entries)>1 and entry['id']!=self._launcher._cfg.get('active_installation_profile'):self.selector.removeItem(index)
                else:self.selector.setItemText(index,installation_label(entry))
        self.selector.setToolTip(self.selector.currentText());self.selector.blockSignals(False)
        self._launcher._refresh_lu_home()
    def _apply(self,cfg):
        super()._apply(cfg)
        self._launcher._lu_chooser_open=False
        self._launcher._switch_page_now(0);self._launcher._refresh_lu_home()
    def add(self):
        picker = getattr(self._launcher, "connected_selector", None)
        if picker is not None:
            add = self.management_buttons[0]
            picker.management(anchor=add if add.isVisible() else self.menu_button)
