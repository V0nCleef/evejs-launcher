"""One introduction per Orbit redesign, shared by the two Lab editions."""
from orbit_i18n import tr
from PyQt6.QtCore import Qt,QTimer,QSettings
from PyQt6.QtWidgets import QApplication,QDialog,QLabel,QHBoxLayout,QVBoxLayout,QPushButton
from lyra import _Doll

REVISION='launcher-2-tour'

def pending(w):
    return w.intro_prefs.value('tourRevision','')!=REVISION

def bind(w):
    """Old 'skip tour' preferences never substitute for completing this guide."""
    if not hasattr(w,'intro_prefs'):w.intro_prefs=w.prefs
    if w.audit:return
    lyra=w.lyra
    lyra.intro_prefs=store=w.intro_prefs
    lyra.voice=store.value('voiceAllowed',False,type=bool)
    lyra.muted=store.value('masterMuted',lyra.muted,type=bool)
    lyra.watch.reset_quiet()
    lyra.watch.consent_known=store.contains('voiceAllowed')
    lyra.changed.emit()

def start(w):
    if w.audit:return
    if getattr(w,'orbit_shell',None) is not None and not w.isVisible():return
    # Keep manual pause and master mute independent of the voice choice.
    if w.lab_mode:
        w.lyra.start_music()
    else:
        # main.py restores existing clients after constructing the window.
        QTimer.singleShot(0,w._start_launcher_ambience)
    store=w.intro_prefs
    reminder=QTimer(w)
    reminder.setSingleShot(True)
    def prompt():
        if w._close_in_progress:return
        shell=getattr(w,'orbit_shell',None)
        if (not w.isVisible() or w.window().isMinimized() or QApplication.activeModalWidget()
                or hasattr(w,'connected_selector') and (w.connected_selector.isVisible() or w._requires_chooser())
                or getattr(w,'tour_active',False) or shell and shell.split.phase!='closed'):
            reminder.start(500)
            return
        if not store.contains('voiceAllowed'):
            introduce(w)
            if w._close_in_progress:return
        if pending(w) or not store.value('skip',True,type=bool):
            w.tour(intro=True)
    reminder.timeout.connect(prompt)
    reminder.start(2250 if w.lab_mode and not w._pref_reduced else 350)

def introduce(w):
    dlg=QDialog(w,Qt.WindowType.Dialog|Qt.WindowType.FramelessWindowHint)
    dlg.setWindowTitle(tr('Meet Lyra'))
    dlg.setObjectName('orbitWelcome')
    dlg.setFixedWidth(578)
    dlg.setStyleSheet("""
        QDialog#orbitWelcome {background:#0b1826;border:1px solid ACCENT;}
        QDialog#orbitWelcome QLabel {background:transparent;color:#bfd0de;font-size:14px;}
        QDialog#orbitWelcome QPushButton {border-radius:4px;padding:11px 16px;font-weight:bold;
            color:#e7f2ff;background:#152838;border:1px solid #3e586c;font-size:14px;}
        QDialog#orbitWelcome QPushButton#allow {background:ACCENT;color:#061320;}
        QDialog#orbitWelcome QPushButton:focus,QDialog#orbitWelcome QPushButton:hover {border:1px solid white;}
    """.replace('ACCENT',w.orbit_accent))
    box=QVBoxLayout(dlg);box.setContentsMargins(25,24,25,24);box.setSpacing(21)
    heads=QHBoxLayout();heads.setSpacing(18);box.addLayout(heads)
    doll=_Doll(w.lyra,dlg);doll.setFixedSize(134,148)
    doll.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    doll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    doll.setToolTip('');doll.setAccessibleName('Lyra')
    heads.addWidget(doll)
    copy=QVBoxLayout();copy.setSpacing(8);heads.addLayout(copy,1)
    tag=QLabel(tr('SHIPBOARD ASSISTANT    /    LYRA'))
    tag.setStyleSheet('font-size:11px;font-weight:bold;letter-spacing:1px;color:'+w.orbit_accent)
    tag.setWordWrap(True);copy.addWidget(tag)
    title=QLabel(tr('Permission to speak, Captain?'))
    title.setWordWrap(True)
    title.setStyleSheet('font-size:22px;font-weight:600;color:#f6fafc;')
    copy.addWidget(title)
    def text(line):
        item=QLabel(line);item.setWordWrap(True);copy.addWidget(item)
    text(tr('I can announce launches, updates and service changes. I’ll keep it brief.'))
    text(tr('This won’t change your music. You can adjust my voice in Settings.'))
    actions=QHBoxLayout();actions.setSpacing(12);box.addLayout(actions)
    for yes,label in ((False,tr('Keep Lyra quiet')),(True,tr('Allow announcements'))):
        btn=QPushButton(label,objectName='allow' if yes else 'quiet')
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda _,v=yes:dlg.done(2 if v else 1))
        actions.addWidget(btn,1)
    w.lyra.pose('hello')
    result=dlg.exec()
    dlg.deleteLater()
    if not result:return False
    w.lyra.watch.reset_quiet()
    w.lyra._set('voice',result==2)
    if result==2:w.lyra.event_cue('checkIn')
    else:w.lyra.pose('mute')
    return True
