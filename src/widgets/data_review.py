"""Locations and optional externally authorized uninstall review."""
from pathlib import Path
import sys
from PyQt6.QtCore import Qt, QObject, QRunnable, QThreadPool, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import (QApplication,QGroupBox,QVBoxLayout,QHBoxLayout,QWidget,
    QLabel,QPushButton,QTreeWidget,QTreeWidgetItem,QHeaderView,QLineEdit)
from ..core import host
from ..core.data_locations import Roots,inventory
from .data_review_text import label

def snapshot(page):
    roots=Roots(Path(sys.executable).parent if getattr(sys,'frozen',False) else None,
                host.config_directory(),host.state_directory(),host.cache_directory())
    cfg=getattr(page.window(),'_cfg',None)
    # Snapshot only fields that describe a location. Never hand account settings to a worker.
    fields=('evejs_root','client_path','shared_settings_folder','runtime_backend',
            'docker_project_name','docker_compose_file','docker_control_policy','lu_docker_previous_root')
    def safe(settings):
        if type(settings) is dict:
            return {k:settings[k] for k in fields if type(settings.get(k)) is str}
    data=safe(cfg) or {}
    if type(cfg) is not dict or cfg.get('installation_profile_error'):
        data['_invalid_registry'] = True
    if type(cfg) is dict and 'active_installation_profile' in cfg:
        import hashlib
        ident=cfg['active_installation_profile']
        if type(ident) is not str or len(ident)>64:
            raise ValueError('invalid-selection')
        data['_selection']=hashlib.sha256(ident.encode()).hexdigest()
    if type(cfg) is dict and 'character_hangar_favorites' in cfg:
        data['_has_favorites_setting'] = True
    entries=cfg.get('installation_profiles') if type(cfg) is dict else None
    if entries is not None:
        data['installation_profiles']=[
            dict(id=p.get('id') if type(p.get('id')) is str else None,
                 name=p.get('name') if type(p.get('name')) is str else None,settings=safe(p.get('settings')))
            if type(p) is dict else None for p in entries
        ] if type(entries) is list and len(entries)<=64 else []
    if getattr(getattr(getattr(page,'data_review',None),'uninstall',None),'session',None) is None:
        data['_portable_review']=True
    return roots,data,dict(busy=getattr(page,'_lifecycle_busy',True),
        extra_config=(('profiles','normal-launcher-import.json'),('runtime','lu-docker-updates'),
                      ('runtime','lu-update-reviews'),('backup','backups/character_creation'),
                      ('backup','backups/character_deletion')),
        extra_world=(('backup','_backup/lu-data'),('runtime','_local/lu-launcher-setup/linux-native.json')))

class Signals(QObject):
    ready=pyqtSignal(int,object)

class Scan(QRunnable):
    def __init__(self,serial,args):
        super().__init__()
        self.serial=serial
        self.args=args
        self.signals=Signals()

    def run(self):
        try:
            roots,cfg,options=self.args
            result=inventory(roots,cfg,**options)
        except Exception:
            result=None   # Never expose raw paths or exceptions to the UI.
        self.signals.ready.emit(self.serial,result)

class DataReview(QGroupBox):
    """An ordinary portable install has no authority to remove files."""
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.serial = 0
        self.current = None
        self.note = 'info'
        self.setProperty('i18nIgnore', True)
        self.setObjectName('localDataReview')
        outer = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        outer.addWidget(self.info)
        self.outcome = QLabel()
        self.outcome.setWordWrap(True)
        self.outcome.setTextFormat(Qt.TextFormat.PlainText)
        self.outcome.setProperty('i18nIgnore', True)
        outer.addWidget(self.outcome)
        self.start = QPushButton()
        outer.addWidget(self.start)
        self.body = QWidget()
        outer.addWidget(self.body)
        box = QVBoxLayout(self.body)
        box.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setUniformRowHeights(True)
        self.tree.setMinimumHeight(232)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for i in (0, 2, 3):
            header.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        box.addWidget(self.tree)
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        box.addWidget(self.path)
        row = QHBoxLayout()
        box.addLayout(row)
        self.copy, self.rescan, self.cancel = QPushButton(), QPushButton(), QPushButton()
        self.reveal = QPushButton()
        self.reveal.setProperty('i18nIgnore', True)
        from .manual_guide import reveal
        self.reveal.clicked.connect(lambda: reveal(self))
        for button in (self.copy, self.reveal, self.rescan, self.cancel):
            row.addWidget(button)
        for widget in (self.info, self.tree, self.path, self.start, self.copy, self.rescan, self.cancel):
            widget.setProperty('i18nIgnore', True)
            if isinstance(widget, QPushButton):
                widget.setAutoDefault(False)
        self.start.clicked.connect(self.scan)
        self.rescan.clicked.connect(self.scan)
        self.cancel.clicked.connect(self.reset)
        self.tree.currentItemChanged.connect(self.selected)
        self.copy.clicked.connect(self.copy_path)
        from .removal_review import RemovalReview
        self.uninstall = RemovalReview(self)
        self.reset()
        self.refresh()

    def refresh(self, colors=None):
        if colors is None:
            from wardrobe import color_set
            colors = color_set(getattr(self.page.window(), 'empire', 'Amarr'))
        self.setStyleSheet("""
            QTreeWidget {{ background:{deep}; border:1px solid {border};
                selection-background-color:{card}; selection-color:{ink} }}
            QTreeWidget::item {{ padding:3px }}
            QHeaderView::section {{ background:{card}; color:{ink}; padding:5px; border:0 }}
        """.format(**colors))
        self.setTitle(label('title'))
        from .retirement_channel import last_outcome
        notice = last_outcome(QApplication.instance())
        self.outcome.setText(notice)
        self.outcome.setVisible(bool(notice))
        self.start.setText(label('open'))
        self.copy.setText(label('copy'))
        self.reveal.setText(label('open_dir'))
        self.rescan.setText(label('refresh'))
        self.cancel.setText(label('cancel'))
        self.tree.setHeaderLabels([label(k) for k in ('kind', 'path', 'status', 'plan')])
        self.tree.setAccessibleName(label('title'))
        self.path.setAccessibleName(label('path'))
        if self.current:
            self.render()
        self.message(self.note)

    def message(self, key):
        self.note = key
        self.info.setText(label(key))

    def selected(self, *_):
        item = self.tree.currentItem()
        self.path.setText(item.text(1) if item else '')
        self.path.home(False)
        row=item.data(1, Qt.ItemDataRole.UserRole) if item else None
        self.copy.setEnabled(bool(row and row.path and row.status not in ('unknown','redirected')))
        from .manual_guide import _candidate
        self.reveal.setEnabled(_candidate(self) is not None)

    def _matches_request(self):
        try:
            if self.request is not None and snapshot(self.page) == self.request:
                return True
        except Exception:
            pass
        self.reset()
        self.message('fail')
        return False

    def copy_path(self):
        if not self.path.text() or not self.current or not self._matches_request():
            return
        from .manual_guide import selected_row, same_location
        row=selected_row(self)
        if row is not None and same_location(row):
            QApplication.clipboard().setText(row.path)
            return
        self.reset()
        self.message('fail')

    def hideEvent(self, event):
        self.reset()
        super().hideEvent(event)

    def reset(self):
        self.uninstall.reset()
        self.serial += 1
        self.current = None
        self.request = None
        self.body.hide()
        self.start.show()
        self.tree.clear()
        self.selected()
        self.message('info')

    def scan(self):
        self.uninstall.reset()
        self.serial += 1
        self.start.hide()
        self.body.show()
        self.current = None
        self.tree.clear()
        self.selected()
        self.rescan.setEnabled(False)
        self.message('loading')
        try:
            self.request = snapshot(self.page)
            task = Scan(self.serial, self.request)
            task.signals.ready.connect(self.done, Qt.ConnectionType.QueuedConnection)
            QThreadPool.globalInstance().start(task)
        except Exception:
            self.done(self.serial, None)

    @pyqtSlot(int, object)
    def done(self, serial, result):
        if self.serial != serial:
            return
        self.rescan.setEnabled(True)
        if result is None:
            self.message('fail')
            return
        if not self._matches_request():
            return
        self.current = result
        self.message('busy' if result.busy else 'info')
        self.render()

    def render(self):
        self.tree.clear()
        groups = {}
        self.tree.setUpdatesEnabled(False)
        try:
            for row in sorted(self.current.rows, key=lambda row: (row.group, row.status == 'absent')):
                if row.group not in groups:
                    node = groups[row.group] = QTreeWidgetItem(self.tree, [row.group or label('launcher')])
                    node.setFirstColumnSpanned(True)
                    node.setExpanded(True)
                    font = node.font(0)
                    font.setBold(True)
                    node.setFont(0, font)
                shown = row.path
                if row.kind == "market" and not shown and row.status == "unknown":
                    shown = "market-server.local.toml → [storage] database_path"
                item=QTreeWidgetItem(groups[row.group], [label(row.kind), shown, label(row.status)])
                item.setData(1, Qt.ItemDataRole.UserRole, row)
            self.tree.setCurrentItem(groups[''].child(0))
        finally:
            self.tree.setUpdatesEnabled(True)
        self.uninstall.render()
