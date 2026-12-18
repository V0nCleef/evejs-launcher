"""Launcher-private settings clipboard. No credentials or OS clipboard access."""
from dataclasses import dataclass
from copy import deepcopy
from PyQt6.QtWidgets import QCheckBox,QPlainTextEdit
from ..ui.world_dialog import Panel,Message,label,active,run,with_paused_readers
from ..ui import overview_copy as bridge
from ..core import overview_state


@dataclass(frozen=True)
class Overview:
    name:str
    entry_id:str
    pilot_id:int
    scope:dict
    snapshot:dict
    client:str


def overview_ready(v,entry,rows):
    w=v.host()
    if not v.safe() or v.source()!=entry or any(p not in v.rows for p in rows):
        raise ValueError("Open the playthrough first to use its Overview Bridge.")
    if bridge._busy(w):raise ValueError(bridge.CLOSE_CLIENTS)
    if w._cfg.get("client_settings_mode","separate")!="separate":raise ValueError(bridge.SEPARATE)
    scope=w._overview_kwargs()
    if scope is None:raise ValueError(bridge.DOCKER_ROSTER_REQUIRED)
    path=w._cfg.get("client_path","")
    if bridge.inspect_overview_patch(path).state is not bridge.OverviewPatchState.PATCHED:
        raise ValueError(bridge.PATCH_REQUIRED)
    ids=[p.char_id for p in rows]
    if not set(ids)<={cid for cid,_ in bridge._eligible_characters(w)}:
        raise ValueError("Refresh the visible pilots and try again.")
    return scope,path


def summary(dlg,items):
    if len(items)<=10:dlg.box.addWidget(label('\n'.join(items)))
    else:
        text=QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText('\n'.join(items))
        text.setFixedHeight(128)
        dlg.box.addWidget(text)


def accept(dlg,action):
    dlg.finish(action)
    result=dlg.exec()
    dlg.deleteLater()
    return result


def capture(shelf,entry,row):
    v=shelf.rail.view
    w=v.host()
    dlg=Panel(w,"Copy character settings",entry['name']+'    /    '+row.name)
    dlg.box.addWidget(label("Choose an overview or the settings files you want to copy. You can paste again until you copy new settings or exit the launcher."))
    overview=QCheckBox("Overview only · apply at next login")
    character=QCheckBox("Character preferences · entire character file")
    account=QCheckBox("Account preferences · affects every pilot on the receiving account")
    for control in (overview,character,account):dlg.box.addWidget(control)
    note=label("Overview uses the active playthrough’s Overview Bridge. File copies require separate settings and stopped services.")
    dlg.box.addWidget(note)
    go=dlg.finish("Copy settings")
    def update():
        overview.setEnabled(not (character.isChecked() or account.isChecked()))
        for btn in (character,account):btn.setEnabled(not overview.isChecked())
        go.setEnabled(any(c.isChecked() for c in (overview,character,account)))
    for c in (overview,character,account):c.toggled.connect(update)
    update()
    ok=dlg.exec()
    groups=tuple(g for c,g in ((character,'character'),(account,'account')) if c.isChecked())
    use_bridge=overview.isChecked()
    dlg.deleteLater()
    if not ok or not v.isVisible() or v.page.busy:return
    def saved(clip):
        shelf.clip=clip
        shelf.rail.say("Copied settings from "+clip.name+". Right-click a pilot to paste.")
    if use_bridge:
        try:
            scope,client=overview_ready(v,entry,(row,))
            snapshot=overview_state.snapshot_for_character(row.char_id,**scope)
            if not snapshot:raise ValueError(bridge.NO_SNAPSHOT)
            saved(Overview(row.name,entry['id'],row.char_id,scope,deepcopy(snapshot),client))
        except (RuntimeError,ValueError,OSError) as exc:Message.warning(w,"Overview unavailable",str(exc))
        return
    if groups:files(shelf,entry,(row,),groups)


def paste(shelf,entry,rows):
    v=shelf.rail.view
    w=v.host()
    clip=shelf.clip
    if not clip:return
    if not isinstance(clip,Overview):return files(shelf,entry,rows,None)
    def verify():
        scope,client=overview_ready(v,entry,rows)
        if clip is not shelf.clip or entry['id']!=clip.entry_id or scope!=clip.scope or clip.client!=client:
            raise ValueError("Paste an overview within its original playthrough.")
        if clip.pilot_id in {p.char_id for p in rows}:raise ValueError("Deselect the source pilot before pasting.")
        if (clip.pilot_id,clip.name) not in {(r.char_id,r.name) for r in v.rows}:
            raise ValueError("The original pilot changed. Copy the settings again.")
        return scope
    try:
        verify()
        dlg=Panel(w,"Paste overview",clip.name+"    →    "+entry['name'])
        summary(dlg,[p.name for p in rows])
        dlg.box.addWidget(label("Each selected pilot will import this overview once at their next login."))
        if not accept(dlg,"Queue overview"):return
        overview_state.queue_overview_copies(clip.pilot_id,[p.char_id for p in rows],captured=clip.snapshot,**verify())
        Message.information(w,"Overview queued",bridge.QUEUED)
    except (RuntimeError,ValueError,OSError) as exc:Message.warning(w,"Overview unavailable",str(exc))


def files(shelf,entry,rows,groups):
    v=shelf.rail.view
    w=v.host()
    cfg,current=active(w)
    entries=deepcopy(cfg['installation_profiles'])
    clip=shelf.clip
    bound=next((x for x in entries if x==entry),None)
    source=bound if groups else next((x for x in entries if x['id']==clip.entry_id),None)
    if not source or not bound:return Message.warning(w,"Settings unavailable","Refresh your playthroughs and copy again.")
    def start(approval=None):
        def work(progress):
            from ..core import pilot_settings
            def process(emit):
                emit("Checking the saved client profiles…")
                if groups:return pilot_settings.capture(bound,rows[0],groups)
                return pilot_settings.paste(bound,rows,clip,approved=approval,source_entry=source)
            return with_paused_readers((bound,) if bound==source else (source,bound),process,progress)
        def done(job):
            if job.error:return Message.warning(w,"Settings unavailable",job.error)
            if groups:
                shelf.clip=job.result
                shelf.rail.say("Copied settings from "+job.result.name+". Right-click a pilot to paste.")
                return
            if approval is not None:
                return Message.information(w,"Settings pasted","Restart the affected clients to use these settings. Backup saved in\n"+str(job.result))
            report=job.result
            dlg=Panel(w,"Paste character settings",clip.name+"    →    "+entry['name'])
            dlg.box.addWidget(label("Replace "+' and '.join(report.groups)+" preferences after backing up existing settings."))
            summary(dlg,["Selected pilots ("+str(len(report.names))+")",*report.names])
            if "account" in report.groups:
                if report.affected:
                    dlg.box.addWidget(label("Account changes apply to every pilot on each account below, including unselected pilots. Personal drone groups stay unchanged."))
                    summary(dlg,["Account of "+item for item in report.affected])
                else:
                    dlg.box.addWidget(label("No account files need updating. Only character settings will change."))
            if not accept(dlg,"Back up and paste"):return
            cfg2,now=active(w)
            if current!=now or entries!=cfg2['installation_profiles'] or shelf.clip is not clip or not v.isVisible():
                return Message.warning(w,"Selection changed","Review the receiving pilots again.")
            start(report)
        run(w,work,done)
    start()
