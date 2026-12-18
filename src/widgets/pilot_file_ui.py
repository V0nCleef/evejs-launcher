"""Choose paths on the host. A ZIP never names a playthrough to install into."""
from copy import deepcopy
from pathlib import Path
from PyQt6.QtWidgets import QFileDialog,QPlainTextEdit,QCheckBox,QDialogButtonBox
from ..ui.world_dialog import run,Panel,label,Message,active,with_paused_readers


def _result(shelf,job,folder=None):
    v=shelf.rail.view
    w=v.host()
    if job.error:return Message.warning(w,"Pilot files",job.error)
    exporting=folder is not None
    good=[x for x in job.result if x.success]
    errors=[x for x in job.result if not x.success]
    if good and not exporting:
        shelf.show_latest([x.stored for x in good])
    verb="exported" if exporting else "imported"
    title="Export results" if exporting else "Import results"
    dlg=Panel(w,title,f"{len(good)} {verb}    /    {len(errors)} failed")
    if exporting:
        dlg.box.addWidget(label("One ZIP per pilot. Originals unchanged.\n"+str(folder)))
    elif good:
        dlg.box.addWidget(label("The new pilots are selected in the Character Hangar. Drag them to a playthrough to check compatibility. Ctrl-click to adjust your selection."))
    else:
        dlg.box.addWidget(label("No pilots were added. Your Hangar and playthroughs are unchanged."))
    output=QPlainTextEdit()
    output.setReadOnly(True)
    output.setAccessibleName("Result for each pilot ZIP")
    output.setPlainText('\n\n'.join(
        ('Imported' if not exporting else 'Exported')+'   ·   '+x.item+'\n'+x.detail if x.success else
        'Failed   ·   '+x.item+'\n'+x.detail for x in (*errors,*good)))
    output.setFixedHeight(min(228,70*len(job.result)+20))
    dlg.box.addWidget(output)
    dlg.finish("Done").setDefault(True)
    dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Cancel).hide()
    dlg.exec()
    dlg.deleteLater()


def import_pilots(shelf):
    from ..core.pilot_files import import_files
    v=shelf.rail.view
    w=v.host()
    if v.page.busy:return
    files,_=QFileDialog.getOpenFileNames(w,"Import pilots into the Character Hangar","","EveJS pilot ZIPs (*.zip *.ZIP)")
    if not files:return
    count="1 ZIP file" if len(files)==1 else f"{len(files)} ZIP files"
    dlg=Panel(w,"Import pilots",count+"    →    Character Hangar")
    dlg.box.addWidget(label("The launcher checks each file separately. A valid ZIP can still contain edited game data. Only import files from a source you trust."))
    dlg.box.addWidget(label("No playthrough will change. Restoring a pilot later requires a compatible EveJS version and matching login permissions."))
    trust=QCheckBox("I trust the source of these pilot files")
    dlg.box.addWidget(trust)
    go=dlg.finish("Import into Hangar")
    go.setEnabled(False)
    trust.toggled.connect(go.setEnabled)
    agreed=dlg.exec() and trust.isChecked()
    dlg.deleteLater()
    if agreed and v.isVisible() and not v.page.busy:
        run(w,lambda progress:import_files(tuple(files),progress),lambda job:_result(shelf,job))


def export_pilots(shelf,rows,entry=None):
    from ..core.pilot_files import export_stored,export_world
    v=shelf.rail.view
    w=v.host()
    if v.page.busy or not rows:return
    original=deepcopy(entry)
    folder=QFileDialog.getExistingDirectory(w,f"Export pilots · Choose a folder for {len(rows)} ZIP files")
    if not folder or v.page.busy or not v.isVisible():return
    if original is not None and original not in active(w)[0]['installation_profiles']:
        return Message.warning(w,"Export stopped","The playthrough changed. Select the pilots again.")
    def work(progress):
        if original is None:return export_stored(Path(folder),rows,progress)
        return with_paused_readers((original,),lambda emit:export_world(Path(folder),original,rows,emit),progress)
    run(w,work,lambda job:_result(shelf,job,folder))
