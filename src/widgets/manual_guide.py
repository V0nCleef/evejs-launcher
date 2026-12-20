"""A read-only guide for portable copies with no independent removal authority."""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import threading
from PyQt6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QApplication,QDialog,QHBoxLayout,QLabel,QLineEdit,
                             QPlainTextEdit,QPushButton,QVBoxLayout)

from ..constants import APP_NAME, APP_VERSION
from ..core.application_operations import update_blocked, running_runtime_components
from ..core.data_locations import check_path, local_path
from ..core.package_compare import compare
from ..core.service_status import ServiceState
from ..i18n import current_language
from .data_review_text import label


def _offline(panel):
    try:
        w=panel.page.window()
        status=w._runtime_snapshot
        return (panel.current is not None and not panel.current.busy and
                panel.page._lifecycle_busy is False and not panel.page.is_dirty() and
                status.game is ServiceState.OFFLINE and status.market is ServiceState.OFFLINE and
                status.running_clients==0 and w._tracker.running_count==0 and
                not running_runtime_components(w) and not update_blocked(w))
    except Exception:
        return False


def _safe(p):
    return p and local_path(p)==p and not re.search(r'[\u0080-\u009f\u2028\u2029\ufeff]',str(p))


def _known(panel):
    return bool(panel.current and any(r.kind=='portable' and r.status=='present' and r.path
                                      for r in panel.current.rows) and
                not panel.request[1].get('_invalid_registry') and
                not any(r.group and r.kind=='world' and r.status in ('unknown','redirected','shared')
                        for r in panel.current.rows))


def selected_row(panel):
    item=panel.tree.currentItem()
    row=item.data(1, Qt.ItemDataRole.UserRole) if item else None
    if (row is not None and panel.current and row in panel.current.rows and row.path
            and item.text(1)==row.path==panel.path.text() and _safe(Path(row.path))):
        return row
    return None


def same_location(row):
    if row.status=='external':
        # These are saved references only. Never probe external registrations.
        return True
    if row.status not in ('present','absent','shared','unverified') or not row.stamp:
        return False
    actual,stamp=check_path(Path(row.path))
    expected='absent' if row.status=='absent' else 'present'
    return actual==expected and stamp==row.stamp


def guide_paths(panel):
    # No automatic export of profile names, worlds, accounts, or user-entered paths.
    roots=panel.request[0]
    named=(roots.app,roots.config,roots.state/'logs',roots.state/'logs/launcher.log',
           roots.config/'logs',roots.config/'logs/native',roots.config/'backups',roots.cache)
    seen=set()
    for row in panel.current.rows:
        if row.group or row.status!='present' or row.path in seen or not row.path:
            continue
        path=Path(row.path)
        if path in named and _safe(path):
            seen.add(row.path)
            yield row


def _candidate(panel):
    # Only open existing, directly attested launcher directories. Never invoke a file
    # handler on a saved game, configuration, client, arbitrary path or mounted volume.
    if not panel.current or not panel.request or not _offline(panel):
        return None
    roots=panel.request[0]
    options=(roots.app,roots.config,roots.cache,roots.config/'logs',roots.state/'logs')
    path=next((x for x in options if _safe(x) and str(x)==panel.path.text()),None)
    row=selected_row(panel)
    if path and row is not None:
        return next((r for r in panel.current.rows if r==row and r.path==str(path) and
                     not r.group and r.kind in ('portable','settings','logs','cache') and
                     r.status=='present' and r.stamp),None)


def reveal(panel):
    try:
        if not panel._matches_request():
            return
        row=_candidate(panel)
        if row is not None:
            path=Path(row.path)
            if (check_path(path)==('present',row.stamp) and stat.S_ISDIR(path.lstat().st_mode)
                    and path.resolve(strict=True)==path and _offline(panel)):
                url=QUrl.fromLocalFile(str(path)+os.sep)
                if (url.isLocalFile() and not url.host() and not url.hasQuery() and
                        not url.hasFragment() and Path(url.toLocalFile())==path and
                        check_path(path)==('present',row.stamp) and QDesktopServices.openUrl(url)):
                    return
    except Exception:
        pass
    panel.message('unable')


def text(panel,erase,approved):
    lines=[label('guide'),APP_NAME+'  '+APP_VERSION,'',label('still')]
    lines.extend(('',label('erase_block') if erase else label('choice_keep'),label('rules'),
                  label('review_rows'),label('blocked'),''))
    for row in guide_paths(panel):
        lines.append(label(row.kind)+'  ·  '+row.path)
    lines.append('')
    steps=['stop','verified_backup']
    if erase:
        steps.extend(('world_review','consent'))
    else:
        steps.extend(('package_only','new_copy'))
        if approved:
            steps.append('retire_copy')
    lines.extend(str(i)+'. '+label(k) for i,k in enumerate(steps,1))
    lines.extend(('',label('keep_external')))
    if any(r.kind in ('volume','compose') for r in panel.current.rows):
        lines.append(label('docker_note'))
    lines.append(label('private_import'))
    if not approved and not erase:
        lines.extend(('',label('mismatch')))
    lines.extend(('',label('recovery')))
    return '\n'.join(lines)


class _Signals(QObject):
    done=pyqtSignal(int,object)


class Compare(QRunnable):
    def __init__(self,serial,args,cancel):
        super().__init__()
        self.serial=serial
        self.args=args
        self.cancel=cancel
        self.signals=_Signals()

    def run(self):
        try:
            result=compare(*self.args,APP_VERSION,self.cancel)
        except Exception:
            result=None
        self.signals.done.emit(self.serial,result)


class Guide(QDialog):
    def __init__(self,panel,erase):
        super().__init__(panel)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(label('guide'))
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setProperty('i18nIgnore',True)
        self.panel=panel
        self.locale=current_language()
        self.current=panel.current
        self.request=panel.request
        self.erase=erase
        self.working=False
        self.copy_after_check=False
        self.number=0
        self.stop=threading.Event()
        self.ready=False
        layout=QVBoxLayout(self)
        self.body=QPlainTextEdit()
        self.body.setReadOnly(True)
        self.body.setAccessibleName(label('guide'))
        layout.addWidget(self.body,1)
        self.head=QLabel(label('reference'))
        self.path=QLineEdit()
        self.path.setMaxLength(4096)
        self.hash=QLineEdit()
        self.hash.setMaxLength(128)
        self.compare=QPushButton(label('compare'))
        self.result=QLabel()
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setWordWrap(True)
        self.copy=QPushButton(label('copy_guide'))
        self.close_btn=QPushButton(label('close_guide'))
        layout.addWidget(self.head)
        for field,key in ((self.path,'archive_path'),(self.hash,'expected_sum')):
            field.setAccessibleName(label(key))
            field.setPlaceholderText(label(key))
            field.textChanged.connect(self.invalidate)
            layout.addWidget(field)
        layout.addWidget(self.compare)
        layout.addWidget(self.result)
        footer=QHBoxLayout()
        footer.addWidget(self.copy)
        footer.addStretch(1)
        footer.addWidget(self.close_btn)
        layout.addLayout(footer)
        for w in self.compare,self.copy,self.close_btn:
            w.setAutoDefault(False)
        self.close_btn.clicked.connect(self.reject)
        self.copy.clicked.connect(self.copy_text)
        self.compare.clicked.connect(self.start)
        self.finished.connect(self.ended)
        if erase:
            # File equality can only inform program retirement, never data erasure.
            for field in (self.head,self.path,self.hash,self.compare,self.result):
                field.hide()
        self.timer=QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.check)
        self.timer.start()
        self.offline=_offline(self.panel)
        self.invalidate()
        self.resize(690,560)

    def alive(self):
        p=self.panel
        return (p.current is self.current and p.request is self.request and
                p.uninstall.session is None and p.uninstall.erase.isChecked() is self.erase and
                self.locale==current_language() and p._matches_request())

    def check(self):
        if not self.alive():
            self.reject()
            return
        offline=_offline(self.panel)
        if offline!=self.offline:
            self.offline=offline
            self.invalidate()

    def ended(self,*_):
        self.timer.stop()
        self.number+=1
        self.stop.set()
        if self.panel.uninstall.guide is self:
            self.panel.uninstall.guide=None

    def invalidate(self,*_):
        self.stop.set()
        self.copy_after_check=False
        self.number+=1
        self.ready=False
        enabled=not self.erase and _known(self.panel) and _offline(self.panel)
        self.result.setText('' if enabled else label('blocked'))
        self.copy.setText(label('copy_guide'))
        if self.panel.current is self.current:
            self.body.setPlainText(text(self.panel,self.erase,False))
        self.compare.setEnabled(bool(enabled and not self.working and self.path.text().strip() and
                                     re.fullmatch('[a-fA-F0-9]{64}',self.hash.text().strip())))

    def start(self,*,copy_after_check=False):
        if self.working or not self.alive() or not self.compare.isEnabled():
            return
        self.invalidate()
        if not self.compare.isEnabled():
            return
        self.working=True
        self.copy_after_check=copy_after_check
        self.compare.setEnabled(False)
        self.result.setText(label('comparing'))
        self.stop=threading.Event()
        task=Compare(self.number,(self.path.text(),self.hash.text().strip().lower(),
                                 self.request,self.current),self.stop)
        task.signals.done.connect(self.done_comparing,Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(task)

    @pyqtSlot(int,object)
    def done_comparing(self, serial, result):
        self.working=False
        if not self.alive():
            self.reject()
            return
        if serial!=self.number or not _offline(self.panel):
            self.invalidate()
            return
        self.compare.setEnabled(True)
        ok=(type(result) is tuple and len(result)==2 and type(result[0]) is int and
            result[0]>0 and type(result[1]) is int and result[1]>=0)
        self.ready=ok
        self.body.setPlainText(text(self.panel,self.erase,ok))
        self.copy.setText(label('copy_guide'))
        self.result.setText(label('matched').format(*result) if ok else label('mismatch'))
        if self.copy_after_check:
            self.copy_after_check=False
            self._copy()

    def copy_text(self):
        if not self.alive():
            self.reject()
            return
        if self.working:
            return
        if self.ready and not _offline(self.panel):
            self.invalidate()
        if self.ready:
            # Re-read the archive and file set so a late extra file or a
            # replaced directory cannot get stale retirement instructions.
            self.start(copy_after_check=True)
            return
        self._copy()

    def _copy(self):
        if not self.alive():
            self.reject()
            return
        if not all(same_location(row) for row in guide_paths(self.panel)):
            self.reject()
            self.panel.reset()
            self.panel.message('fail')
            return
        current=text(self.panel,self.erase,self.ready)
        if self.ready:
            current+='\n\n'+self.result.text()+'\nSHA-256  '+self.hash.text().strip().lower()
        QApplication.clipboard().setText(current)
        self.copy.setText(label('copied'))
