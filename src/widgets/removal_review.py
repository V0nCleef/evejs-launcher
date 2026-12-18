"""Consent UI. No automatic provider, shell invocation or direct removal."""
from pathlib import Path
import os
import re
import time
from PyQt6.QtCore import Qt, QObject, QRunnable, QThreadPool, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import (QCheckBox, QLabel, QLineEdit, QMessageBox, QPushButton, QRadioButton,
                             QTreeWidgetItem, QVBoxLayout, QWidget)
from ..core.retirement import Review
from ..core.retirement_session import Envelope
from ..core.volume_review import Pair
from ..i18n import current_language
from .data_review_text import label


class ExitSession(QObject):
    """Single-use channel for an already-supervised, verified process.

    review() runs off the GUI thread. reserve() must use a nonblocking,
    authenticated broker. close() must take the normal guarded close route
    and return False for deferral, cancellation or tray minimization.
    """
    def __init__(self, app, *, review, reserve, close, send):
        super().__init__(app)
        self.review = review
        self._reserve = reserve
        self._close = close
        self._send = send
        self._pending = None
        self.prepare = lambda digest, erase: None
        self._used = False
        self._ended = False
        app.aboutToQuit.connect(self._finish, Qt.ConnectionType.DirectConnection)

    def request_exit(self, digest, erase):
        if self._used or self._ended:
            return False
        self._used = True
        token = self._reserve(digest, erase)
        now = time.monotonic_ns()
        if (type(token) is not Envelope or token.digest != digest or token.erase is not erase
                or token.pid != os.getpid() or not now < token.expires <= now + 120_000_000_000
                or not re.fullmatch('[a-f0-9]{64}', token.tag)):
            return False
        if self._close() is not True or self._ended:
            return False
        self._pending = token
        return True

    @pyqtSlot()
    def _finish(self):
        token, self._pending = self._pending, None
        self._ended = True
        if token is not None and time.monotonic_ns() <= token.expires:
            try:
                # The supervisor must still wait on the actual process handle,
                # verify successful exit, and re-check the entire review.
                self._send(token)
            except Exception:
                pass  # Failed handoff conveys no authority.


class _Signals(QObject):
    ready = pyqtSignal(int, object)


class _Inspect(QRunnable):
    def __init__(self, number, session, args, current, erase, final):
        super().__init__()
        self.number = number
        self.session = session
        self.args = args
        self.current = current
        self.erase = erase
        self.final = final
        self.signals = _Signals()

    def run(self):
        try:
            plan, pairs = self.session.review(self.args, self.current, self.erase)
            if (type(plan) is not Review or plan.erase is not self.erase or not plan.targets or
                    type(pairs) is not tuple or not all(type(p) is Pair for p in pairs) or
                    (self.erase and (bool(pairs) != any(r.kind in ('volume','compose') for r in self.current.rows)
                                      or (pairs and not getattr(self.session,'verified_pair',False))))):
                raise ValueError()
            roots, cfg, _ = self.args
            if (plan.targets[0].kind != 'portable' or plan.targets[0].path != str(roots.app)
                    or (not self.erase and len(plan.targets) != 1)):
                raise ValueError()
            if pairs:
                registered = cfg.get('installation_profiles', [dict(id='default', settings=cfg)])
                managed = {(item['id'], item['settings']['docker_project_name']) for item in registered
                           if item['settings'].get('runtime_backend') == 'docker_compose'
                           and item['settings'].get('docker_control_policy') == 'managed'}
                if len({p.profile for p in pairs}) != len(pairs) or any(
                        (p.profile, p.project) not in managed for p in pairs):
                    raise ValueError()
            value = plan, pairs
            if self.final is not None:
                if self.final != value:
                    raise ValueError()
                # The desktop must never wait for the supervisor on the GUI thread.
                self.session.prepare(plan.digest, self.erase)
        except Exception:
            value = None
        self.signals.ready.emit(self.number, value)


class RemovalReview(QWidget):
    """The host may inject an independently verified, single-use exit channel."""
    def __init__(self, panel):
        super().__init__(panel.body)
        self.panel = panel
        self.session = None
        self.guide = None
        self.serial = 0
        self.plan = None
        self.final = None
        self.latched = False
        self.keep = QRadioButton()
        self.erase = QRadioButton()
        self.keep.setChecked(True)
        self.risk = QLabel()
        self.review = QPushButton()
        self.note = QLabel()
        self.ack = QCheckBox()
        self.code = QLineEdit()
        self.code.setMaxLength(8)
        self.confirm = QPushButton()
        stack = QVBoxLayout(self)
        stack.setContentsMargins(0, 0, 0, 0)
        for obj in (self.keep, self.erase, self.risk, self.review, self.note,
                    self.ack, self.code, self.confirm):
            stack.addWidget(obj)
            obj.setProperty('i18nIgnore', True)
            if isinstance(obj, QPushButton):
                obj.setAutoDefault(False)
            if isinstance(obj, QLabel):
                obj.setWordWrap(True)
                obj.setTextFormat(Qt.TextFormat.PlainText)
        panel.body.layout().addWidget(self)
        self.keep.toggled.connect(self.changed)
        self.review.clicked.connect(self.begin)
        self.ack.toggled.connect(self.enable)
        self.code.textChanged.connect(self.enable)
        self.confirm.clicked.connect(self.submit)

    def bind(self, session):
        if self.session is not session:
            self.latched = False
        self.session = session
        self.panel.reset()

    def invalidate(self):
        if self.guide is not None:
            self.guide.reject()
        self.serial += 1
        self.plan = self.final = None
        self.ack.setChecked(False)
        self.code.clear()
        for w in self.ack, self.code, self.confirm:
            w.hide()
        self.confirm.setEnabled(False)
        self.review.setEnabled(False)

    def reset(self):
        self.invalidate()
        self.hide()
        self.keep.blockSignals(True)
        self.keep.setChecked(True)
        self.keep.blockSignals(False)

    def changed(self, *_):
        self.invalidate()
        if self.panel.current:
            self.panel.render()

    def render(self):
        self.invalidate()
        self.show()
        self.keep.setText(label('choice_keep'))
        self.erase.setText(label('choice_erase'))
        self.review.setText(label('manual' if self.session is None else 'inspect'))
        self.risk.setText(label('risk'))
        self.risk.setVisible(self.erase.isChecked())
        self.ack.setText(label('ack'))
        current = self.panel.current
        guarded = any(r.kind in ('volume','compose') for r in current.rows)
        self.note.setText(label('busy') if current.busy else label('preview'))
        if self.erase.isChecked() and guarded and not getattr(self.session,"verified_pair",False):
            self.note.setText(label('docker'))
        self.review.setEnabled(not self.latched and not current.busy)
        tree = self.panel.tree
        for i in range(tree.topLevelItemCount()):
            group = tree.topLevelItem(i)
            for j in range(group.childCount()):
                group.child(j).setText(3, label('retain'))

    def live(self):
        return (not self.latched and self.panel.current is not None and self.isVisible()
                and self.panel._matches_request() and not self.panel.current.busy
                and self.panel.page._lifecycle_busy is False)

    def begin(self, *_):
        if not self.live():
            return
        self.panel.render()
        if self.session is None:
            from .manual_guide import Guide
            self.guide=Guide(self.panel,self.erase.isChecked())
            self.guide.open()
            return
        if self.erase.isChecked() and not getattr(self.session,"verified_pair",False) and any(r.kind in ('volume','compose') for r in self.panel.current.rows):
            self.note.setText(label('docker') + '\n' + label('steps'))
            return
        self.launch(None)

    def launch(self, final):
        self.invalidate()
        self.final = final
        self.locale = current_language()
        self.source = self.session
        self.note.setText(label('loading'))
        task = _Inspect(self.serial, self.session, self.panel.request, self.panel.current,
                        self.erase.isChecked(), final)
        task.signals.ready.connect(self.done, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(task)

    def refuse(self):
        self.panel.reset()
        self.panel.message('refused')
        self.panel.info.setText(label('refused') + '\n' + label('steps'))

    @pyqtSlot(int, object)
    def done(self, serial, answer):
        if self.serial != serial:
            return
        if (not self.live() or answer is None or self.source is not self.session
                or self.locale != current_language() or answer[0].erase is not self.erase.isChecked()):
            self.refuse()
            return
        if self.final is not None:
            if answer != self.final:
                self.refuse()
                return
            if not self.consent_after_refresh(answer):
                self.refuse()
                return
            self.latched = True
            try:
                # The verified channel only hands off an exit request. It cannot
                # remove anything until the external supervisor joins this child.
                if self.session.request_exit(answer[0].digest, answer[0].erase) is not True:
                    self.refuse()
                    return
            except Exception:
                self.refuse()
                return
            self.panel.reset()
            return
        self.plan = answer
        plan, pairs = answer
        requested = {u.path for u in plan.targets}
        for u in plan.targets:
            requested.update(str(Path(u.path)/name) for name, *_ in (*u.regular, *u.aliases))
        tree = self.panel.tree
        groups = {}
        for i in range(tree.topLevelItemCount()):
            group = tree.topLevelItem(i)
            for j in range(group.childCount()):
                row = group.child(j)
                if pairs and row.text(0)==label('volume') and not row.text(1):
                    row.setHidden(True)
                if row.text(1) in requested:
                    groups[row.text(1)] = group.text(0)
                    row.setHidden(True)
            if all(group.child(j).isHidden() for j in range(group.childCount())):
                group.setHidden(True)
        for pair in pairs:
            parent = QTreeWidgetItem(tree, [pair.project])
            for role, name in pair.members:
                QTreeWidgetItem(parent, [role, name, label('volume'), label('asked' if plan.erase else 'retain')])
            parent.setExpanded(True)
        for u in reversed(plan.targets):
            group = QTreeWidgetItem([label(u.kind), u.path, '', label('asked')])
            tree.insertTopLevelItem(0, group)
            for name in u.names:
                location = str(Path(u.path)/name)
                title = Path(name).name
                if any(r.kind == 'favorites' and r.path == location for r in self.panel.current.rows):
                    title += ' · ' + label('favorites')
                QTreeWidgetItem(group, [title, location,
                                        label('present'), label('asked')])
            # Use a normal text child so the root stays selectable even if all
            # its original inventory entries were replaced.
            description = groups.get(u.path, '')
            group.setText(2, description[:22] + '…' if len(description) > 24 else description)
            group.setToolTip(2, description.replace('<', '‹').replace('>', '›'))
            group.setExpanded(u.kind != 'portable')
        tree.setCurrentItem(tree.topLevelItem(0))
        tree.scrollToTop()
        self.ack.setVisible(plan.erase)
        self.code.setVisible(plan.erase)
        notice = label('files') if plan.erase else label('preserve')
        if plan.erase:
            challenge = label('repeat').format(plan.digest[:8].upper())
            self.code.setPlaceholderText(challenge)
            self.code.setAccessibleName(challenge)
            notice += '\n' + challenge
        self.note.setText(notice)
        self.confirm.setText(label('confirm' if plan.erase else 'exit_keep'))
        self.confirm.show()
        self.enable()

    def consent_after_refresh(self, answer):
        return (answer is not None and answer == self.final and
                self.keep.isChecked() is not answer[0].erase and
                self.erase.isChecked() is answer[0].erase)

    def consent(self):
        return (self.plan is not None and self.erase.isChecked() is self.plan[0].erase and
                self.keep.isChecked() is not self.plan[0].erase and
                (not self.plan[0].erase or
                 (self.ack.isChecked() and self.code.text() == self.plan[0].digest[:8].upper())))

    def enable(self, *_):
        self.confirm.setEnabled(self.consent())

    def submit(self):
        answer = self.plan
        if not self.live() or not self.consent():
            return
        self.confirm.setEnabled(False)
        box = QMessageBox(self)
        box.setWindowTitle(label('title'))
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(label('choice_erase' if answer[0].erase else 'choice_keep'))
        box.setInformativeText(self.note.text() if not answer[0].erase else label('risk') + '\n' + label('files'))
        no = box.addButton(label('cancel'), QMessageBox.ButtonRole.RejectRole)
        yes = box.addButton(self.confirm.text(), QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        confirmed = box.clickedButton() == yes
        box.deleteLater()
        if not confirmed or not self.live() or answer is not self.plan or not self.consent():
            self.panel.reset()
            return
        self.launch(answer)
