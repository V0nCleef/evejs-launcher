"""On-demand, non-editable asset tree scoped to the currently inspected pilot."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QHeaderView, QLineEdit,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)
from .pilot_text import tr


class InventoryTree(QWidget):
    def __init__(self):
        super().__init__()
        self.setProperty("i18nIgnore", True)
        self.setMinimumWidth(210)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setIndentation(13)
        self.tree.setMinimumHeight(147)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tree.setStyleSheet("QTreeWidget {padding: 3px} QTreeWidget::item {min-height: 23px}")
        self.nodes = []
        self.search.textChanged.connect(self.filter)
        layout.addWidget(self.search)
        layout.addWidget(self.tree,1)
        self.translate()
        self.hide()

    def translate(self):
        self.search.setPlaceholderText(tr("findItem"))
        self.search.setAccessibleName(tr("findItem"))
        self.tree.setAccessibleName(tr("assets"))
        self.tree.setHeaderLabels([tr("assets"),tr("type"),tr("amount")])

    def reset(self):
        self.nodes.clear()
        self.tree.clear()
        self.search.clear()
        self.hide()

    def load(self, inventory):
        self.reset()
        if not inventory.verified_rows or not inventory.items:
            node = QTreeWidgetItem(self.tree,[tr("unreadable" if not inventory.verified_rows else "emptyAssets")])
            node.setToolTip(0,node.text(0))
            self.search.setEnabled(False)
            return
        self.search.setEnabled(True)
        items, locations = {}, {}
        for record in inventory.items:
            parent = items.get(record.parent)
            if parent is None:
                if record.parent not in locations:
                    key = "station" if record.parent == inventory.station else "system" if record.parent == inventory.system else "place"
                    description = f"{tr(key)} {record.parent}"
                    if key == "station" and inventory.system:
                        description = f"{tr('system')} {inventory.system}  /  {description}"
                    root = QTreeWidgetItem(self.tree,[description])
                    root.setFirstColumnSpanned(True)
                    root.setToolTip(0,description)
                    root.setExpanded(True)
                    locations[record.parent] = root
                    self.nodes.append((root,description.casefold()))
                parent = locations[record.parent]
            kind = tr(record.kind)
            if record.kind == "flag":
                kind += " " + str(record.flag)
            if record.item_id == inventory.ship:
                kind = tr("activeShip")
            node = QTreeWidgetItem(parent,[f"{kind}  #{record.item_id}",str(record.type_id),f"{record.quantity:,}"])
            node.setToolTip(0,f"{node.text(0)}  ·  {tr('flag')} {record.flag}")
            node.setTextAlignment(2,Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            items[record.item_id] = node
            node.setExpanded(record.item_id == inventory.ship)
            self.nodes.append((node,f"{kind} {record.item_id} {record.type_id}".casefold()))

    def filter(self, text):
        term = text.strip().casefold()
        for node, label in self.nodes:
            node.setHidden(bool(term) and term not in label)
        if term:
            # Ancestors are always before their children in the checked projection.
            for node, _ in reversed(self.nodes):
                if not node.isHidden() and (parent := node.parent()) is not None:
                    parent.setHidden(False)
                    parent.setExpanded(True)


from .pilot_text import LANG,current_language
from PyQt6.QtWidgets import QLabel,QSizePolicy

TRAINING = {
    "tab":"Skills|Vaardigheden|Skills|Compétences|Навыки|技能|スキル|스킬",
    "reported":"Wallet · Reported SP|Saldo · Gemelde SP|Konto · Gemeldete SP|Solde · PC indiqués|Баланс · ОН в сводке|余额 · 记录的技能点|残高 · 表示SP|지갑 · 표시 SP",
    "trained":"Trained SP|Getrainde SP|Trainierte SP|PC entraînés|Изучено ОН|已训练技能点|訓練済みSP|훈련한 SP",
    "level":"Level|Niveau|Stufe|Niveau|Уровень|等级|レベル|레벨",
    "find":"Find skill, group or type ID|Zoek vaardigheid, groep of type-ID|Skill, Gruppe oder Typ-ID suchen|Chercher compétence, groupe ou ID|Поиск навыка, группы или ID типа|搜索技能、分组或类型 ID|スキル、グループ、タイプIDを検索|스킬, 그룹 또는 유형 ID 검색",
    "unnamed":"Names unavailable|Namen niet beschikbaar|Namen nicht verfügbar|Noms indisponibles|Названия недоступны|名称不可用|名前なし|이름 없음",
    "none":"No matching skills|Geen passende vaardigheden|Keine passenden Skills|Aucune compétence trouvée|Навыки не найдены|未找到匹配技能|該当するスキルなし|일치하는 스킬 없음",
    "different":"Reported SP differs from the sum of trained skills.|Gemelde SP wijken af van de som van getrainde vaardigheden.|Gemeldete SP weichen von der Summe trainierter Skills ab.|Les PC indiqués diffèrent du total des compétences entraînées.|ОН в сводке отличаются от суммы по навыкам.|记录的技能点与已训练的技能点总数不符。|表示SPと訓練済みスキルの合計が異なります。|표시 SP가 훈련한 스킬의 합계와 다릅니다.",
}

def training_text(key):
    return TRAINING[key].split("|")[LANG.index(current_language())]


class TrainingTree(QWidget):
    """The selected pilot's verified skill rows. A filter never changes the total."""
    def __init__(self):
        super().__init__()
        self.setProperty("i18nIgnore",True)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.total=QLabel()
        self.total.setTextFormat(Qt.TextFormat.PlainText)
        self.total.setWordWrap(True)
        self.total.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.search=QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setMaxLength(96)
        self.tree=QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setUniformRowHeights(True)
        self.tree.setIndentation(13)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tree.setAlternatingRowColors(True)
        self.tree.setStyleSheet("QTreeWidget {padding: 3px} QTreeWidget::item {min-height: 23px}")
        for w in (self.total,self.search,self.tree):
            layout.addWidget(w)
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.focus_match)
        self.translate()
        self.reset()

    def translate(self):
        self.search.setPlaceholderText(training_text("find"))
        self.search.setAccessibleName(training_text("find"))
        self.tree.setAccessibleName(training_text("tab"))
        self.tree.setHeaderLabels([training_text("tab"),training_text("level"),"SP"])

    def reset(self):
        self.rows=[]
        self.expanded=None
        self.summary=""
        self.search.clear()
        self.total.clear()
        self.tree.clear()
        self.hide()

    def load(self,skills,labels,reported):
        self.reset()
        self.search.setEnabled(bool(skills))
        self.tree.setEnabled(bool(skills))
        if not skills:
            self.total.setText(tr("noSkills"))
            return
        names={k:(n,g) for k,n,g in labels}
        groups={}
        for sid,level,points in skills:
            name,group=names.get(sid,("",training_text("unnamed")))
            title=f"{name}  ·  {sid}" if name else f"{tr('type')} {sid}"
            groups.setdefault(group,[]).append((title,level,points))
        for group,entries in sorted(groups.items(),key=lambda x:x[0].casefold()):
            parent=QTreeWidgetItem(self.tree,[f"{group}  ·  {len(entries)}"])
            parent.setFirstColumnSpanned(True)
            for title,level,points in sorted(entries):
                row=QTreeWidgetItem(parent,[title,str(level),f"{points:,}"])
                row.setToolTip(0,title)
                row.setTextAlignment(1,Qt.AlignmentFlag.AlignCenter)
                row.setTextAlignment(2,Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                self.rows.append((row,f"{group} {title}".casefold()))
            parent.setExpanded(True)
        trained=sum(points for sid,level,points in skills)
        self.summary=f"{training_text('trained')}  {trained:,}"
        if reported!="—" and reported!=f"{trained:,}":
            self.summary+="\n"+training_text("different")
        self.filter("")

    def focus_match(self):
        for row,_ in self.rows:
            if not row.isHidden():
                row.parent().setExpanded(True)
                self.tree.setCurrentItem(row)
                self.tree.scrollToItem(row)
                self.tree.setFocus()
                return

    def filter(self,text):
        term=text.strip().casefold()
        parents=[self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        if term and self.expanded is None:
            self.expanded=[item.isExpanded() for item in parents]
        visible=0
        for row,source in self.rows:
            show=term in source
            row.setHidden(not show)
            visible+=int(show)
        for i,group in enumerate(parents):
            group.setHidden(not any(not group.child(j).isHidden() for j in range(group.childCount())))
            if term:group.setExpanded(True)
            elif self.expanded is not None:group.setExpanded(self.expanded[i])
        if not term:self.expanded=None
        self.total.setText((f"{visible} / {len(self.rows)}     " if visible else training_text("none")+"\n")+self.summary)

