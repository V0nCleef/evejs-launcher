"""Regular launcher playthrough actions. Use the existing settings editor and busy guards."""
from copy import deepcopy
from pathlib import Path
import sys
import re
from PyQt6.QtCore import QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QVBoxLayout, QDialogButtonBox, QComboBox)
from .. import config
from . import market_ui
from ..core.installation_profiles import add_profile, sync_active_profile
from ..core.edition_saves import living
from .save_lessons import phrase
from ..core.mod_evejs_compatibility import installed_evejs_version
from ..core import pilot_transaction as tx
from ..widgets.localized_dialogs import LocalizedMessageBox as Message, LocalizedFileDialog as Files
from ..widgets.pilot_surface import tint, film, line
from PyQt6.QtGui import QPainter,QLinearGradient,QColor,QFont
from PyQt6.QtCore import QRectF
from PyQt6.QtWidgets import QSizePolicy


class Banner(QLabel):
    def __init__(self,w,heading,tag,color):
        super().__init__()
        self.setFixedHeight(86)
        self.photo=film(w.empire)
        self.tag=tag
        self.heading=heading
        self.color=color
        self.setAccessibleName(tag+" • "+heading)

    def paintEvent(self,event):
        painter=QPainter(self)
        try:
            rect=QRectF(self.rect())
            painter.fillRect(rect,QColor('#10151b'))
            if not self.photo.isNull():
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                scale=max(self.width()/self.photo.width(),self.height()/self.photo.height())
                width=self.photo.width()*scale
                height=self.photo.height()*scale
                painter.drawPixmap(QRectF(self.width()-width,(self.height()-height)*.5,width,height),self.photo,QRectF(self.photo.rect()))
            shade=QLinearGradient(0,0,self.width(),0)
            shade.setColorAt(0,QColor(11,14,18,249))
            shade.setColorAt(.46,QColor(11,14,18,217))
            shade.setColorAt(1,QColor(10,12,16,30))
            painter.fillRect(rect,shade)
            painter.fillRect(QRectF(0,0,3,self.height()),QColor(self.color))
            line(painter,self.tag,QRectF(20,12,self.width()-44,22),12,QColor(self.color),QFont.Weight.DemiBold)
            line(painter,self.heading,QRectF(19,31,self.width()-42,42),23,QColor('#f2f5f7'),QFont.Weight.DemiBold)
        finally:painter.end()


class PathField(QLineEdit):
    def __init__(self,value):
        super().__init__()
        self.setReadOnly(True)
        self.setText(value)

    def setText(self,value):
        self.raw=value
        self.setToolTip(value)
        self.setAccessibleName(value)
        visible=value if self.hasFocus() else self.fontMetrics().elidedText(
            value,Qt.TextElideMode.ElideMiddle,max(40,self.width()-24))
        super().setText(visible)
        self.setCursorPosition(0)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.setText(self.raw)

    def focusInEvent(self,event):
        super().focusInEvent(event)
        self.setText(self.raw)
        self.selectAll()

    def focusOutEvent(self,event):
        super().focusOutEvent(event)
        self.setText(self.raw)


def path_label(value):
    field=PathField(value)
    field.setStyleSheet('border:none;background:transparent;color:#becbd5;font-size:12px;padding:0 6px')
    field.setFixedHeight(24)
    return field


def active(w):
    cfg=sync_active_profile(w._cfg)
    return cfg,next(e for e in cfg["installation_profiles"] if e["id"]==cfg["active_installation_profile"])


def version(root):
    try:
        return installed_evejs_version(Path(root)) if root else None
    except (ValueError,RuntimeError,OSError):
        return None


def label(text):
    item=QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setWordWrap(True)
    item.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return item


class Panel(QDialog):
    def __init__(self,w,heading,tag):
        super().__init__(w)
        self.setObjectName('worldPanel')
        self.setWindowTitle(heading)
        self.setMinimumWidth(475)
        self.setMaximumWidth(660)
        self.setWindowFlag(Qt.WindowType.WindowMinMaxButtonsHint,True)
        self.box=QVBoxLayout(self)
        self.box.setContentsMargins(20,16,20,17)
        self.box.setSpacing(10)
        from settings_views import color_set
        c=color_set(w.empire)
        self.setStyleSheet('QDialog#worldPanel{background:'+c['deep']+'} QLabel#worldTag{color:'+c['ink']+';font-weight:600;letter-spacing:1px} QPushButton#worldChoice{text-align:left;padding:13px;border:1px solid '+c['dim']+';background:'+c['card']+';border-radius:4px} QPushButton#worldChoice:hover,QPushButton#worldChoice:focus{border-color:'+c['ink']+';}')
        from .save_lessons import phrase
        self.box.addWidget(Banner(w,heading,phrase("experimental").upper()+"    /    "+tag,c["ink"]))
        self.resize(610,350)

    def exec(self):
        self.ensurePolished()
        self.layout().activate()
        h=max(self.sizeHint().height()+28,self.layout().totalHeightForWidth(self.width())+30)
        self.resize(self.width(),min(max(h,self.height()),self.screen().availableGeometry().height()-38))
        return super().exec()

    def option(self,title,help_text,action):
        b=QPushButton(title)
        b.setObjectName('worldChoice')
        b.setMinimumHeight(51)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setAutoDefault(False)
        b.setToolTip(help_text)
        b.clicked.connect(action)
        self.box.addWidget(b)
        if help_text:
            self.box.addWidget(path_label(help_text) if Path(help_text).is_absolute() else label(help_text))
        return b

    def finish(self,title):
        actions=QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        b=actions.addButton(title,QDialogButtonBox.ButtonRole.AcceptRole)
        b.setAutoDefault(False)
        actions.button(QDialogButtonBox.StandardButton.Cancel).setDefault(True)
        actions.accepted.connect(self.accept)
        actions.rejected.connect(self.reject)
        self.box.addWidget(actions)
        return b


class Job(QThread):
    progress=pyqtSignal(str)
    def __init__(self,parent,fn):
        super().__init__(parent)
        self.fn=fn
        self.error=''
        self.result=None
        self.kind=''

    def run(self):
        try:
            self.result=self.fn(self.progress.emit)
        except Exception as exc:
            self.kind=type(exc).__name__
            self.error=str(exc) or self.kind


def with_paused_readers(entries,fn,progress):
    from contextlib import ExitStack
    from ..core.mod_lifecycle_lock import pause_docker_offline_exports
    with ExitStack() as stack:
        for entry in entries:
            s=entry['settings']
            if s.get('runtime_backend')=='docker_compose':
                stack.enter_context(pause_docker_offline_exports(Path(s['evejs_root'])))
        return fn(progress)


def run(w,fn,done):
    page=w._save_migration_page
    if page.busy or not w._can_start_save_migration():
        return
    job=Job(page,fn)
    def finish():
        worker=page._finish_worker()
        try:
            done(worker)
        except Exception as exc:
            Message.warning(w,"Playthroughs",str(exc) or type(exc).__name__)
    page._start_worker(job,finish)


def _fresh_action(is_lu, ver):
    if is_lu:
        from ..core.lu_pending import pending
        if pending():
            return phrase("resume_lu"), phrase("resume_lu_body"), True
        return phrase("fresh_lu"), phrase("fresh_lu_body"), True
    help_text = phrase("fresh_classic_body") if ver else "Choose the current EveJS folder with Edit first."
    return phrase("fresh_classic"), help_text, bool(ver)


def manager(bar):
    from PyQt6.QtWidgets import QScrollArea, QWidget
    w=bar._launcher
    cfg,current=active(w)
    dialog=Panel(w,'Playthrough Manager','PLAYTHROUGHS    /    '+str(len(cfg['installation_profiles'])))
    dialog.setMaximumWidth(1100)
    dialog.resize(790,600)
    dialog.setObjectName("worldPanel")
    dialog.box.addWidget(label("Choose a world to switch to it. Each playthrough keeps its own save and Market."))
    area=QScrollArea()
    area.setWidgetResizable(True)
    area.setMinimumHeight(130)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    dialog.box.addWidget(area,1)
    sheet=QWidget()
    rows=QVBoxLayout(sheet)
    rows.setContentsMargins(0,0,8,0)
    rows.setSpacing(9)
    area.setWidget(sheet)
    choice=[]
    def select(cmd):
        choice.append(cmd)
        dialog.accept()
    for entry in cfg['installation_profiles']:
        s=entry['settings']
        root=s.get('evejs_root','')
        ver=version(root) if root else None
        name=entry['name']
        running=entry['id']==current['id']
        layout=QHBoxLayout()
        backend='Docker' if s['runtime_backend']=='docker_compose' else 'Native'
        info=('ACTIVE    /    ' if running else '') + name + '\n' + ('EveJS '+ver if ver else 'Setup needed')+'    ·    '+backend
        from ..core.pilot_roster import heading
        info=("ACTIVE    /    " if running else "")+heading(entry).replace("  ·  ","\n")+"   ·   "+backend
        card=QPushButton(info.replace('&','&&'))
        card.setObjectName('worldChoice')
        card.setMinimumHeight(70)
        card.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        if not running:
            card.setStyleSheet("QPushButton#worldChoice{border-color:#38434d;background:#141a20;} QPushButton#worldChoice:hover{background:#242d34;}")
        card.setToolTip(root)
        card.setAccessibleName(name)
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.clicked.connect(lambda _,key=entry['id']:select(key))
        layout.addWidget(card,1)
        is_lu = living(s)
        title, detail, available = _fresh_action(is_lu, ver)
        fork=QPushButton(title)
        fork.setToolTip(detail)
        fork.setAccessibleDescription(detail)
        fork.setAutoDefault(False)
        fork.setEnabled(available)
        action = 'lu_setup' if is_lu else ('fork',entry['id'])
        fork.clicked.connect(lambda _,key=action:select(key))
        layout.addWidget(fork)
        if not is_lu:
            market_ui.add_restore(layout,entry,select)
            if running:
                market_ui.add_rebuild(layout,entry,select)
        rows.addLayout(layout)
        path=path_label(root or 'No server folder selected')
        rows.addWidget(path)
    rows.addStretch()
    line=QHBoxLayout()
    for title,key in [('Add playthrough…','+'),('Edit active…','='),('Character Manager…','>')]:
        button=QPushButton(title)
        button.clicked.connect(lambda _,k=key:select(k))
        line.addWidget(button)
    dialog.box.addLayout(line)
    if not dialog.exec() or not choice:
        dialog.deleteLater()
        return
    dialog.deleteLater()
    if active(w)!= (cfg,current):
        return Message.information(w,'Playthroughs','Playthroughs changed. Open the manager again.')
    action=choice[0]
    if action=='+':return bar.add()
    if action=='lu_setup':return w._open_lu_installer()
    if action=='=' or action==current['id']:return edit(bar)
    if action=='>':
        w.go_page(w._stack.indexOf(w._save_migration_page))
        page=w._save_migration_page
        if w._stack.currentWidget() is page:
            page.sections.setCurrentWidget(page.pilot_hangar)
        return
    if isinstance(action,tuple):
        reason=bar.rejection()
        if reason:return Message.information(w,'Playthroughs',reason)
        if action[0]=='restore':return market_ui.review(bar,cfg,action[1])
        if action[0]=='rebuild':return market_ui.rebuild(bar,current)
        return create(bar,cfg,current,True,action[1])
    index=bar.selector.findData(action)
    if index>=0:bar.selector.setCurrentIndex(index)


def edit(bar):
    w=bar._launcher
    _,entry=active(w)
    settings=entry['settings']
    root=settings['evejs_root']
    ver=version(root) or 'Unknown version'
    runtime="Docker Compose" if settings['runtime_backend']=='docker_compose' else 'Native'
    from ..core.pilot_roster import heading
    panel=Panel(w,'Edit playthrough',heading(entry))
    selected=[]
    def focus(index,field):
        selected.append((index,field))
        panel.accept()
    p=w._settings_page
    panel.option('Server folder',root or 'Choose the EveJS server folder',lambda:focus(0,p.evejs_root_edit))
    panel.option('EVE client',settings['client_path'] or 'Choose a prepared EVE client',lambda:focus(3,p.client_path_edit))
    panel.option('Runtime',runtime,lambda:focus(4,p.runtime_backend_combo))
    panel.box.addWidget(label('Changes apply to this playthrough when you save in Settings.'))
    if panel.exec() and selected and active(w)[1]==entry:
        index,field=selected[0]
        w.settings_views.open(index)
        def reveal():
            if w._stack.currentWidget() is p and active(w)[1]==entry:
                w.settings_views.restore(index)
                p.settings_scroll.ensureWidgetVisible(field,24,64)
                field.setFocus()
                if isinstance(field,QLineEdit):
                    field.selectAll()
        QTimer.singleShot(240,reveal)
    panel.deleteLater()


def choose(bar):
    w=bar._launcher
    try:
        cfg,src=active(w)
        why=bar.rejection()
        if why:
            return Message.information(w,'Playthroughs',why)
        root=src['settings']['evejs_root']
        ver=version(root)
        panel=Panel(w,"Add playthrough","PLAYTHROUGHS   /   "+src["name"])
        picked=[]
        def pick(value):
            picked.append(value)
            panel.accept()
        panel.option("Add existing installation","Choose a prepared EveJS folder. It can be an older or newer version.",lambda:pick('existing'))
        is_lu = living(src['settings'])
        title, detail, available = _fresh_action(is_lu, ver)
        new=panel.option(title, detail, lambda:pick('new'))
        new.setEnabled(available)
        ok=panel.exec()
        panel.deleteLater()
        if not ok or not picked or active(w)!=(cfg,src):
            return
        if picked[0]=='new' and is_lu:
            return w._open_lu_installer()
        why=bar.rejection()
        if why:return Message.information(w,'Playthroughs',why)
        create(bar,cfg,src,picked[0]=='new')
    except (OSError,ValueError,RuntimeError) as e:
        Message.warning(w,'Playthroughs',str(e))


def create(bar,cfg,src,fresh,preselect=None):
    w=bar._launcher
    folder=Path(src["settings"]["evejs_root"])
    title="New playthrough" if fresh else "Add existing installation"
    panel=Panel(w,title,"01    /    CHOOSE A VERSION" if fresh else "REGISTER A SERVER FOLDER")
    if fresh:
        panel.box.addWidget(label("Use the EveJS version installed in"))
        donor=QComboBox()
        for e in cfg['installation_profiles']:
            if living(e['settings']):continue
            root=e['settings'].get('evejs_root')
            v=version(root) or 'unknown'
            kind='Docker' if e['settings']['runtime_backend']=='docker_compose' else 'Native'
            donor.addItem(f"{e['name']}   ·   EveJS {v}   ·   {kind}",e['id'])
        donor.setCurrentIndex(max(0,donor.findData(preselect or src['id'])))
        panel.box.addWidget(donor)
        panel.box.addWidget(label('02    /    NAME AND LOCATION'))
    name=QLineEdit()
    name.setPlaceholderText("Playthrough name")
    name.setMaxLength(80)
    panel.box.addWidget(name)
    panel.box.addWidget(label("Create in this parent folder" if fresh else "Installed EveJS server folder"))
    row=QHBoxLayout()
    path=QLineEdit(str(folder.parent) if fresh and folder.is_absolute() else "")
    pick=QPushButton("Browse…")
    pick.setAutoDefault(False)
    row.addWidget(path,1)
    row.addWidget(pick)
    panel.box.addLayout(row)
    hint=path_label('')
    panel.box.addWidget(hint)
    mode=QComboBox()
    mode.addItem('Native','native')
    mode.addItem('Docker Compose','docker_compose')
    mode.setCurrentIndex(int(cfg['runtime_backend']=='docker_compose'))
    from ..core.edition_clients import choices, validate_reuse, reject_other_edition
    from ..core.lu_client_guard import world_build
    clients = choices(cfg, False)
    reuse = QComboBox()
    reuse.setAccessibleName("EveJS Classic client")
    reuse.addItem("Choose a client later in Settings", None)
    for option in clients:
        reuse.addItem(option.title, option)
    if not fresh:panel.box.addWidget(mode)
    else:
        panel.box.addWidget(label("This creates a clean server folder. Complete setup before starting services. Your current client and trust settings stay untouched."))
    if fresh:
        panel.box.addWidget(label('03    /    MARKET'))
        market=QComboBox()
        market.addItem('Generate a fresh Market during setup','new')
        market.addItem('Copy the selected playthrough’s Market','copy')
        market_ui.choices(panel,market,donor,cfg)
        def select_donor():
            from ..core.installation_profiles import select_profile
            selected=select_profile(cfg,donor.currentData())
            path.setText(str(Path(selected['evejs_root']).parent) if selected['evejs_root'] else '')
        donor.currentIndexChanged.connect(select_donor)
        select_donor()

    def browse():
        value=Files.getExistingDirectory(panel,title,path.text() or str(folder.parent))
        if value:
            path.setText(value)
            if not fresh and not name.text():name.setText(Path(value).name)
    pick.clicked.connect(browse)
    if clients:
        panel.box.addWidget(label("Classic client  ·  compatible playthroughs can use the same tq"))
        panel.box.addWidget(reuse)
        def suggest(*_):
            if fresh:
                selected = next((e["settings"] for e in cfg["installation_profiles"] if e["id"] == donor.currentData()), {})
                desired = selected.get("client_path", "")
            else:
                desired = cfg.get("client_path", "")
            pick_index = next((i for i,c in enumerate(clients,1) if c.tq == desired),0)
            reuse.setCurrentIndex(pick_index)
        if fresh:donor.currentIndexChanged.connect(suggest)
        suggest()
    confirm=panel.finish("Create playthrough" if fresh else "Add playthrough")
    def resolve():
        n=name.text().strip()
        root=Path(path.text().strip())
        if not n or not root.is_absolute() or not root.is_dir():
            raise ValueError("Enter a name and choose an existing folder.")
        if fresh and (not re.fullmatch(r'[\w -][\w .-]{0,63}',n) or n.endswith('.') or Path(n).is_reserved()):
            raise ValueError("Use up to 64 letters, numbers, spaces, dots, hyphens or underscores.")
        dest=root/n if fresh else root
        if fresh and (dest.exists() or dest.is_symlink()):
            raise ValueError("Choose a new folder name. Existing folders are never overwritten.")
        selected_client = reuse.currentData()
        if selected_client:
            source_root = next((e['settings']['evejs_root'] for e in cfg['installation_profiles']
                                if e['id'] == donor.currentData()), '') if fresh else dest
            if selected_client.build != world_build(Path(source_root)):
                raise ValueError("This playthrough needs a different EVE build. Select a matching Classic client or choose one later.")
        add_profile(cfg,n,dict(evejs_root=str(dest)))
        return n,dest
    def validate():
        try:
            n,dest=resolve()
            hint.setText(str(dest) if fresh else "EveJS "+(version(dest) or 'unknown version'))
            hint.setToolTip(hint.raw)
            confirm.setEnabled(True)
        except (OSError,RuntimeError,ValueError) as exc:
            hint.setText(str(exc))
            confirm.setEnabled(False)
    name.textChanged.connect(validate)
    path.textChanged.connect(validate)
    reuse.currentIndexChanged.connect(validate)
    if fresh:donor.currentIndexChanged.connect(validate)
    validate()
    if not panel.exec():
        panel.deleteLater()
        return
    panel.deleteLater()
    n,dest=resolve()
    def unchanged():
        now,e=active(w)
        return (e==src and now['installation_profiles']==cfg['installation_profiles'] and not bar.rejection())
    if not unchanged():raise ValueError("The selected playthrough changed. Start again.")
    client_choice = reuse.currentData()
    def register(settings):
        if client_choice:
            from ..core.host import IS_LINUX
            cache = None
            if IS_LINUX:
                from ..core.linux_installation import LinuxInstallation
                cache = LinuxInstallation.load(client_choice.setup).cache
                if settings['runtime_backend'] == 'docker_compose':
                    settings['linux_setup_root'] = client_choice.setup
            validate_reuse(client_choice, Path(client_choice.tq), world_build(dest), cache=cache)
            reject_other_edition(cfg, client_choice.tq, False)
            settings['client_path'] = client_choice.tq
        if not unchanged():raise ValueError(f"Playthroughs changed. Add the prepared folder manually.\n{dest}")
        current=add_profile(w._cfg,n,settings)
        config.save(current)
        w._cfg.update(current)
        bar.refresh()
    if not fresh:
        tx.plain(dest)
        from ..core.edition_saves import require_stock
        require_stock(dict(evejs_root=str(dest)))
        if not (dest/'server').is_dir() or not version(dest):
            raise ValueError("Choose the server folder containing a recognized EveJS installation.")
        register(dict(evejs_root=str(dest),runtime_backend=mode.currentData(),client_path='',
                      auto_start_server=False,auto_start_market=False,
                      auto_login_enabled=cfg.get("auto_login_enabled", True) is True))
        return
    from ..core import new_playthrough as factory
    from ..core.installation_profiles import select_profile
    donor_settings=select_profile(cfg,donor.currentData())
    copying=market.currentData()=='copy'
    def attempt(options):
        def work(progress):
            progress("Preparing a clean EveJS folder…")
            return market_ui.create(options,dest,n,copying,progress)
        def finished(job):
            if job.kind=='ArchiveRequired' and not options.get('playthrough_archive'):
                Message.information(w,title,job.error)
                archive=Files.getOpenFileName(w,"Choose the matching original EveJS archive",str(dest.parent),"ZIP files (*.zip)")[0]
                if archive and unchanged():
                    attempt(dict(options,playthrough_archive=archive))
                return
            if job.error:
                return Message.warning(w,title,job.error)
            register(job.result)
            done=Panel(w,"Playthrough created",n+'   /   EveJS '+(version(dest) or '—'))
            done.box.addWidget(label(str(dest)))
            done.box.addWidget(label(market_ui.instructions(job.result,copying)))
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QDesktopServices
            done.option('Open folder','',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(dest))))
            launch=sys.platform in ('win32','linux')
            if launch:
                done.option('Run EveJS Setup…',market_ui.setup_help(copying),done.accept)
            if done.exec() and launch and unchanged_after_create(w,src,n,dest):
                prepared=job.result
                def setup(progress):
                    progress("Checking the new installation…")
                    factory.open_setup(prepared,donor_settings,skip_market=copying)
                def started(worker):
                    if worker.error:Message.warning(w,'Setup',worker.error)
                run(w,setup,started)
            done.deleteLater()
        run(w,work,finished)
    attempt(deepcopy(donor_settings))


def unchanged_after_create(w,src,name,dest):
    cfg,entry=active(w)
    return entry==src and any(e['name']==name and Path(e['settings']['evejs_root'])==dest for e in cfg['installation_profiles'])


def review(v,picked,target,*,source=None):
    w=v.host()
    cfg,current=active(w)
    left=deepcopy(source or current)
    right=deepcopy(target)
    issue=v.destinations.problem(left,right)
    if issue:
        return v.destinations.say(issue)
    pilots=tuple(picked)
    def unchanged():
        now,e=active(w)
        return (e==current and now['installation_profiles']==cfg['installation_profiles'] and v.isVisible()
                and model.target_current(w,left,right) and model.target_current(w,right,left)
                and (source is not None or v.destination.currentData()==right['id']) and not w._close_in_progress)
    from ..core import pilot_roster as model
    if not v.safe() or not unchanged() or current['id']!=v.active or not pilots:
        return
    def launch(approved=None):
        def work(progress):
            return with_paused_readers((left,right),lambda emit:tx.process(
                left,right,pilots,approved=approved,progress=emit),progress)
        def finished(job):
            if job.error:
                v.sheet.setPlainText(job.error)
                if tx.pending():
                    Message.warning(w,"Recovery needed","Keep both worlds stopped. Restart the launcher for recovery.\n"+job.error)
                else:
                    Message.warning(w,"Transfer stopped",job.error)
                return
            if approved is not None:
                v.page._last_backup=job.result
                v.page.backup_button.show()
                v.clear_selection()
                v.destinations.invalidate()
                v.sync()
                Message.information(w,"Pilots moved",f"{len(pilots)} moved to {right['name']}. Markets stayed in place.\nBackups\n{job.result}")
                return
            if not unchanged():
                Message.warning(w,"Playthroughs changed","Review the pilots again.")
                return
            report=job.result
            dialog=Panel(w,"Move pilots",f"{left['name']}  →  {right['name']}")
            dialog.box.addWidget(label("EveJS "+"   →   ".join(report.versions)))
            def count(value,noun):
                return f"{value:,} {noun}"+('' if value==1 else 's')
            listing=label('\n'.join(f"{r['name']}   ·   {count(r['ships'],'ship')}   ·   {count(r['items'],'item')}   ·   {r['skill_points']:,} SP   ·   {r['wallet_cents']/100:,.2f} ISK" for r in report.details))
            from PyQt6.QtWidgets import QScrollArea
            scroll=QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(listing)
            scroll.setFixedHeight(min(180,46+24*len(pilots)))
            dialog.box.addWidget(scroll)
            dialog.box.addWidget(label("The selected pilots, wallets, skills and personal assets will leave the source. Both saves are backed up. Markets, orders, login accounts, mods and scripts stay with their playthroughs."))
            consent=QCheckBox("I understand these pilots will leave "+left['name'].replace('&','&&'))
            dialog.box.addWidget(consent)
            go=dialog.finish("Move pilots")
            go.setEnabled(False)
            consent.toggled.connect(go.setEnabled)
            accept=dialog.exec() and consent.isChecked()
            dialog.deleteLater()
            if accept and unchanged():
                launch(report)
        run(w,work,finished)
    launch()


def startup(w,cfg):
    if not market_ui.startup(w,cfg):
        return False
    if not tx.pending():
        return True
    if Message.question(w,"Interrupted pilot transfer","Keep both games stopped. Verify both playthroughs and restore any incomplete move from its backups now?",Message.StandardButton.Yes|Message.StandardButton.No,Message.StandardButton.No)!=Message.StandardButton.Yes:
        return False
    try:
        state=tx.recover(sync_active_profile(cfg)['installation_profiles'])
    except Exception as e:
        Message.warning(w,"Transfer recovery stopped",f"{e}\nBackups\n{tx.area()}")
        return False
    Message.information(w,"Transfer recovery","Move verified." if state=='verified' else "Both original saves restored.")
    return True
