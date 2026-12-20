"""Copy choices, template editor and destination order summary."""
from copy import deepcopy
import re
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap,QIntValidator
from PyQt6.QtWidgets import (QCheckBox,QDialogButtonBox,QFormLayout,QLabel,QLineEdit,
    QPushButton,QSpinBox,QTabWidget,QTreeWidget,QTreeWidgetItem,QVBoxLayout,QWidget)
from ..ui.world_dialog import Message,Panel,label,run,active,with_paused_readers
from ..core import copy_modes as modes,pilot_template as template


def money(cents):
    return f"{cents//100:,}.{cents%100:02d}"


def order_lines(details,lines):
    losses=[]
    for d in details:
        report=d.get("orders")
        if not report:continue
        eligible=report.get('eligible')
        orders=report['details']
        if eligible is not None:orders=[i for i in orders if i['order_id'] in eligible]
        buys=sum(i['side']=='buy' for i in orders)
        lines.append(f"{d['name']}   ·   {buys} buy orders   ·   {len(orders)-buys} sell orders")
        for rejected in report.get("losses",[]):
            effect=(money(rejected['reserved_cents'])+" ISK of escrow will be absent from this copy."
                    if rejected['side']=='buy' else "The items stay with the pilot, unlisted.")
            losses.append(f"{d['name']}   ·   {rejected['side'].upper()} #{rejected['order_id']}   ·   {rejected['quantity']} × type {rejected['type_id']} at {rejected['station_id']}\n{rejected['reason']} {effect}")
    return losses


class Editor(Panel):
    def __init__(self,w,snap,suggested):
        d=snap.info
        super().__init__(w,"Create from template",d['name']+"    /    EveJS "+d['origin_version'])
        self.resize(645,534)
        self.setObjectName("worldPanel")
        self.tabs=QTabWidget()
        self.tabs.setDocumentMode(True)
        self.box.addWidget(self.tabs)
        body=QWidget()
        self.tabs.addTab(body,"Identity")
        form=QFormLayout(body)
        form.setContentsMargins(8,16,8,10)
        form.setSpacing(10)
        self.name=QLineEdit()
        self.name.setMaxLength(37)
        self.name.setPlaceholderText("Choose a new pilot name")
        self.ident=QLineEdit(str(suggested))
        self.ident.setValidator(QIntValidator(140000005,199999998,self.ident))
        self.wallet=QLineEdit(money(d['wallet_cents']).replace(',',''))
        self.wallet.setMaxLength(16)
        form.addRow("Pilot name",self.name)
        form.addRow("New character ID",self.ident)
        form.addRow("Wallet  ·  ISK",self.wallet)
        self.redesign=QCheckBox("Redesign this pilot")
        form.addRow("",self.redesign)
        self.avatar=QLabel()
        self.avatar.setFixedSize(64,64)
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar.setStyleSheet("font-size:26px;background:#17222d;border:1px solid #536474;border-radius:4px")
        self.original=QPixmap()
        if snap.photo:self.original.loadFromData(snap.photo,"PNG")
        self.help=label("")
        form.addRow(self.avatar,self.help)
        self.redesign.toggled.connect(self.appearance)
        self.appearance(False)
        self.skills={}
        options=template.skill_options(snap.blob)
        skill_page=self.table("Skills",["Skill","Level"],"Change a trained level. Skills without verified training data keep their original values." if options else "No editable skill ranks on this pilot. Training will carry over unchanged.")
        for tid,name,level in sorted(options,key=lambda e:e[1].casefold()):
            row=QTreeWidgetItem(skill_page,[name,""])
            row.setToolTip(0,"Type "+str(tid))
            level_box=QSpinBox()
            level_box.setRange(0,5)
            level_box.setValue(level)
            level_box.setAccessibleName(name)
            skill_page.setItemWidget(row,1,level_box)
            self.skills[tid]=(level,level_box)
        assets=self.table("Assets",["Ship or item","Units"],"The active ship stays with this pilot. Uncheck a container to leave out its contents.")
        self.items={}
        values=template.asset_options(snap.blob)
        for key,name,qty,parent,required in values:
            item=QTreeWidgetItem([str(name)+("  ·  Active ship" if required else ""),str(qty)])
            item.setCheckState(0,Qt.CheckState.Checked)
            item.setToolTip(0,"Original item "+str(key))
            if required:item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            self.items[key]=item
        for key,_,_,parent,_ in values:
            if parent is None:assets.addTopLevelItem(self.items[key])
            else:self.items[parent].addChild(self.items[key])
        assets.expandToDepth(0)
        assets.itemChanged.connect(self.check_items)
        self.box.addWidget(label("New pilots go to the Character Hangar. Orders and transaction history stay behind. The destination checks the login, name and IDs when you drop."))
        self.error=label("")
        self.error.setStyleSheet("color:#ffb48c")
        self.box.addWidget(self.error)
        self.go=self.finish("Create in Hangar")
        self.original_name=d['name']
        self.original_id=d['pilot_id']
        for field in (self.name,self.ident,self.wallet):field.textChanged.connect(self.validate)
        self.validate()
        self.name.setFocus()

    def table(self,caption,headers,note):
        body=QWidget()
        self.tabs.addTab(body,caption)
        layout=QVBoxLayout(body)
        layout.addWidget(label(note))
        tree=QTreeWidget()
        tree.setHeaderLabels(headers)
        tree.setAlternatingRowColors(True)
        tree.setColumnWidth(0,394)
        tree.setMinimumHeight(190)
        layout.addWidget(tree,1)
        return tree

    def check_items(self,item,column):
        tree=item.treeWidget()
        tree.blockSignals(True)
        try:
            state=item.checkState(0)
            todo=[item]
            while todo:
                node=todo.pop()
                for i in range(node.childCount()):
                    child=node.child(i)
                    child.setCheckState(0,state)
                    todo.append(child)
            if state==Qt.CheckState.Checked:
                while item.parent():
                    item=item.parent()
                    item.setCheckState(0,state)
        finally:tree.blockSignals(False)

    def appearance(self,on):
        if on or self.original.isNull():self.avatar.setText("?")
        else:self.avatar.setPixmap(self.original.scaledToWidth(64,Qt.TransformationMode.SmoothTransformation))
        self.help.setText("On first launch, choose this pilot in EVE and save their new appearance. Auto-login can enter the game after that." if on else "Keep the original appearance. Enable redesign to start fresh on first login.")

    def validate(self):
        name=self.name.text().strip()
        error=""
        if (not re.fullmatch(r"[a-zA-Z0-9' -]{3,37}",name) or name.casefold()==self.original_name.casefold()
                or name.count(' ')>2 or '  ' in name):error="Choose a different name with 3 to 37 characters."
        elif not self.ident.hasAcceptableInput() or int(self.ident.text())==self.original_id:
            error="Choose a different ID between 140000005 and 199999998."
        elif not re.fullmatch(r"[0-9]{1,13}([.][0-9]{1,2})?",self.wallet.text()):
            error="Enter ISK with up to two decimals, for example 12500.50."
        self.error.setText(error)
        self.go.setEnabled(not error)

    def fields(self):
        units,_,fraction=self.wallet.text().partition('.')
        return dict(name=self.name.text().strip(),character_id=int(self.ident.text()),
            wallet_cents=int(units)*100+int(fraction.ljust(2,'0')),
            skill_levels={tid:box.value() for tid,(initial,box) in self.skills.items() if initial!=box.value()},
            item_ids={key for key,item in self.items.items() if item.checkState(0)==Qt.CheckState.Checked},
            recustomize=self.redesign.isChecked())


def choose(shelf,entry,rows):
    v=shelf.rail.view
    w=v.host()
    if not rows or v.page.busy:return
    tag=rows[0].name if len(rows)==1 else f"{len(rows)} selected pilots"
    dlg=Panel(w,"Create copy",tag)
    choice=[]
    def select(key):
        choice.append(key)
        dlg.accept()
    dlg.option("Exact copy","Keep identity, skills, wallet, assets and live orders. Check compatibility when placing the copy.",lambda:select('exact'))
    t=dlg.option("Use as template","Create a new pilot. Change the name, ID, appearance, ISK, skills or equipment. No orders." if len(rows)==1 else "Select one pilot to customize a template.",lambda:select('template'))
    t.setEnabled(len(rows)==1)
    actions=QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
    actions.rejected.connect(dlg.reject)
    dlg.box.addWidget(actions)
    ok=dlg.exec()
    dlg.deleteLater()
    if not ok or not choice or v.page.busy or not v.isVisible():return
    if choice[0]=='exact' and entry is not None:return shelf.review(entry,rows,True,True)
    bound=deepcopy(entry)
    if entry and bound not in active(w)[0]['installation_profiles']:return
    def load(progress):
        if choice[0]=='exact':return modes.exact(None,rows,progress=progress)
        if not bound:return modes.prepare(None,rows[0],progress)
        return with_paused_readers((bound,),lambda emit:modes.prepare(bound,rows[0],emit),progress)
    def finished(job):
        if job.error:return Message.warning(w,"Copy unavailable",job.error)
        if not v.isVisible():return
        if choice[0]=='exact':
            report=job.result
            return run(w,lambda progress:modes.exact(None,rows,approved=report,progress=progress),completed)
        snap,suggestion=job.result
        def edit():
            editor=Editor(w,snap,suggestion)
            accepted=editor.exec()
            if not accepted or not editor.go.isEnabled():
                editor.deleteLater()
                return
            values=editor.fields()
            def applied(job):
                if job.error:
                    editor.error.setText(job.error)
                    editor.tabs.setCurrentIndex(0)
                    if v.isVisible() and editor.exec() and editor.go.isEnabled():
                        return run(w,lambda progress:modes.commit_template(snap,editor.fields_cached),applied)
                else:completed(job)
                editor.deleteLater()
            def cache():editor.fields_cached=editor.fields()
            editor.accepted.connect(cache)
            run(w,lambda progress:modes.commit_template(snap,values),applied)
        edit()
    def completed(job):
        if job.error:return Message.warning(w,"Copy unavailable",job.error)
        shelf.show_latest([] if isinstance(job.result,tuple) else [job.result])
        shelf.rail.say("Copy created in the Character Hangar.")
    run(w,load,finished)
