"""EveJS treatment of stock dialogs. Offline rehearsals never contact an updater."""
from types import SimpleNamespace
from PyQt6.QtCore import QEvent,QObject,Qt,QTimer
from PyQt6.QtWidgets import QDialog,QLabel,QApplication,QPushButton
from PyQt6.QtGui import QPainter,QLinearGradient,QColor
from lyra import _Doll
from src.constants import APP_VERSION
from orbit_i18n import bind,tr

class Updates(QObject):
    def __init__(self,w):
        super().__init__(w)
        self.w=w
        w._watch_ui(self, QEvent.Type.Show)

    def eventFilter(self,obj,ev):
        if ev.type()==QEvent.Type.Show and isinstance(obj,QDialog) and obj.objectName() in (
                "modUpdateDialog","updateAvailableDialog","updateProgressDialog") and not getattr(obj,"orbit_done",False):
            obj.orbit_done=True
            self.decorate(obj)
        return False

    def decorate(self,dlg):
        w=self.w
        ink=w.orbit_accent
        dlg.setStyleSheet(dlg.styleSheet()+"""
            QLabel#dialogEyebrow,QLabel#updateTitle,QLabel#availableVersion {color:%s;}
            QPlainTextEdit { background:#091321; padding:16px; border:1px solid #354354; }
            QProgressBar {background:#162433; color:#f6fafc; border-radius:4px;}
            QProgressBar::chunk {background:%s; border-radius:4px;}
            QPushButton#installUpdateAction {background:%s; color:#091320; border:0px; padding:10px 20px;}
        """%(ink,ink,ink))
        if dlg.objectName()=="modUpdateDialog":
            # The mod title is external text, even when it matches a UI phrase.
            title=dlg.findChild(QLabel,'updateTitle')
            if title:title.setProperty('orbitUserText',True)
            head=QLabel(tr("EveJS    /    MOD  DISTRIBUTION"))
            head.setStyleSheet("font-weight:600;letter-spacing:2px; color:#aabed2; font-size:11px;")
            head.setFixedHeight(46)
            dlg.layout().insertWidget(0,head)
            logo=QLabel(head);logo.setFixedSize(46,46)
            class Align(QObject):
                def eventFilter(self,o,e):
                    if e.type()==QEvent.Type.Resize:logo.move(head.width()-46,0)
                    return False
            dlg.align=Align(head)
            head.installEventFilter(dlg.align)
            dlg.orbit_running=False
            def notice():
                if dlg.running!=dlg.orbit_running:
                    dlg.orbit_running=dlg.running
                    w.cue("update" if dlg.running else ("updateDone" if dlg.progress.value()==100 else "updateFail"))
            poll=QTimer(dlg,interval=120)
            poll.timeout.connect(notice)
            dlg.finished.connect(lambda *_:poll.stop())
            poll.start()
        else:
            logo=dlg.findChild(QLabel,'updateLogo')
            label=dlg.findChild(QLabel,'dialogEyebrow')
            if label:label.setText(tr('EveJS    /    LAUNCHER UPDATE'))
            if dlg.objectName()=='updateProgressDialog':
                # The stock 620px panel assumes four short English phase names.
                # Reserve their measured widths before sharing out leftover space.
                for phase in dlg.findChildren(QLabel,'phaseLabel'):
                    phase.setMinimumWidth(phase.sizeHint().width())
                dlg.layout().activate()
                available=dlg.screen().availableGeometry().width()-32
                width=min(available,dlg.layout().minimumSize().width()+8)
                if width>dlg.width():
                    dlg.setFixedWidth(width)
                    dlg.layout().activate()
        if logo is not None and w.lyra.mascot:
            logo.clear()
            dlg.orbit_lyra=_Doll(w.lyra,logo)
            dlg.orbit_lyra.setFixedSize(logo.size())
            dlg.orbit_lyra.show()
        bind(dlg)

