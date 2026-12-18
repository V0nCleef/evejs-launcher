"""Review and move pilots between registered worlds. The host owns the roster, data worker and shutdown."""
from copy import deepcopy
from math import ceil

from PyQt6.QtCore import Qt, QTimer, QPointF
from PyQt6.QtGui import QPainter,QPen,QColor
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout,
                             QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy,
                             QSplitter, QVBoxLayout, QWidget, QTabBar)

from ..core import pilot_roster as model
from .pilot_text import tr
from .pilot_surface import Header, Card, value
from .pilot_routes import PilotAction
from .inventory_board import Inventories as Destinations


def label(value="", *, wrap=False):
    w = QLabel()
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setText(value)
    w.setWordWrap(wrap)
    w.setProperty("i18nIgnore", True)
    w.setMinimumWidth(0)
    w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return w


def button(text, fn):
    w = QPushButton(text)
    w.setProperty("i18nIgnore", True)
    w.clicked.connect(lambda _: fn())
    return w


class Check(QCheckBox):
    """Keep the check visible when the theme supplies only an indicator fill."""
    def paintEvent(self,event):
        super().paintEvent(event)
        if self.isChecked():
            from PyQt6.QtWidgets import QStyleOptionButton, QStyle
            opt = QStyleOptionButton()
            self.initStyleOption(opt)
            rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator,opt,self)
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(rect.topLeft())
            p.scale(rect.width()/18,rect.height()/18)
            p.setPen(QPen(QColor("#09131a"),2))
            p.drawPolyline(QPointF(4,9),QPointF(8,13),QPointF(14,5))
            p.end()


class PilotName(QPushButton):
    def __init__(self, callback):
        super().__init__()
        self.setProperty("i18nIgnore", True)
        self.held = False
        self.hold = QTimer(self)
        self.hold.setSingleShot(True)
        self.hold.setTimerType(Qt.TimerType.PreciseTimer)
        self.hold.setInterval(650)
        def delayed():
            if self.isVisible() and self.isEnabled() and self.isDown():
                self.held = True
                callback()
        def press():
            self.held = False
            self.hold.start()
        self.hold.timeout.connect(delayed)
        self.pressed.connect(press)
        self.released.connect(self.hold.stop)
        self.clicked.connect(lambda: None if self.held else callback())

    def hideEvent(self, event):
        self.hold.stop()
        super().hideEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self.click()
            event.accept()
            return
        super().keyPressEvent(event)


class Tile(PilotAction, Card):
    def __init__(self, view, pilot, row):
        super().__init__(view, pilot)
        self.setObjectName("pilotTile")
        self.setProperty("i18nIgnore", True)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setProperty("picked",pilot.identity in view.selected)
        self.setProperty("attention",bool(pilot.issue))
        self.setup_gesture(view)
        self.row=pilot
        self.name=pilot.name
        self.identity=pilot.identity
        self.setMinimumWidth(86)
        self.setMaximumWidth(152)
        self.setFixedHeight(view.tile_height)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(pilot.name)
        info=f"{pilot.name}   /   {pilot.ship}   /   {pilot.location}"+chr(10)
        info+=f"{value(pilot.isk)} ISK   ·   {value(pilot.points)} SP"
        if pilot.issue:info+=chr(10)+tr(pilot.issue)
        self.info=info
        self.setToolTip(info+chr(10)+"Hold to inspect · Right-click for actions")
        self.setAccessibleDescription(info)
        layout=QHBoxLayout(self)
        layout.setContentsMargins(4,3,3,0)
        self.select=Check()
        self.select.setAccessibleName(tr("choose")+" · "+pilot.name)
        self.select.setChecked(self.identity in view.selected)
        self.select.toggled.connect(lambda checked:view.choose(self,checked))
        self.select.setFixedSize(20,21)
        layout.addWidget(self.select,0,Qt.AlignmentFlag.AlignTop)
        layout.addStretch()
        self.star=button("★" if self.identity in view.stars else "☆",lambda:view.favorite(self))
        self.star.setObjectName("pilotStar")
        self.star.setCheckable(True)
        self.star.setChecked(self.identity in view.stars)
        self.star.setEnabled(view.star_ok)
        self.star.setAccessibleName(tr("favorite")+" · "+pilot.name)
        self.star.setToolTip(self.star.accessibleName())
        self.star.setFixedSize(23,23)
        self.star.setStyleSheet("background:rgba(3,8,14,174);border-radius:4px;padding:0")
        layout.addWidget(self.star,0,Qt.AlignmentFlag.AlignTop)

    def event(self,e):
        from PyQt6.QtCore import QEvent
        if e.type()==QEvent.Type.ToolTip and hasattr(self,'info'):
            hint="Hold to inspect · Right-click for actions" if self.photo else "Launch this pilot and save a portrait in EVE. It will refresh here automatically."
            self.setToolTip(self.info+chr(10)+hint)
        return super().event(e)

    def contextMenuEvent(self,e):
        self._board.destinations.shelf.menu(e.globalPos(),self._board.source(),self.row,tile=self)
        e.accept()

    def keyPressEvent(self,e):
        if e.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter):
            self._board.inspect(self)
        elif e.key()==Qt.Key.Key_Space:
            self.select.toggle()
        else:super().keyPressEvent(e)


class PilotHangar(QWidget):
    SIZE = 4
    columns = 4
    tile_height = 102

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setObjectName("pilotInventory")
        self.setProperty("i18nIgnore", True)
        self.setStyleSheet("""
            QFrame#pilotTile { background:rgba(127,159,180,18); border:1px solid rgba(151,187,209,64); border-radius:5px }
            QFrame#pilotTile[picked=true] { border-color:palette(highlight); background:rgba(131,171,192,34) }
            QFrame#pilotTile[picked=true][attention=true] { border-color:#ff9184; background:rgba(255,97,77,32) }
            QPushButton#pilotName { text-align:left; font-weight:600; padding:2px; background:transparent; border:1px solid transparent }
            QPushButton#pilotStar { padding:0; font-size:18px; background:transparent; border:1px solid transparent }
            QPushButton#pilotStar:checked { color:#ffd481 }
            QPushButton#pilotName:hover, QPushButton#pilotStar:hover,
            QPushButton#pilotName:focus, QPushButton#pilotStar:focus { border-color:palette(highlight) }
            QPlainTextEdit { padding:8px; border:1px solid rgba(151,187,209,64); background:rgba(14,22,32,144) }
        """)
        self.base_style = self.styleSheet()
        self.photos = {}
        self.active = None
        self.worlds = []
        self.rows = ()
        self.tiles = {}
        self.selected = set()
        self.stars = frozenset()
        self.star_ok = False
        self.pending = self.captured = self.snapshot = None
        self.valid = False
        self.cursor = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0,10,0,0)
        self.world = Header(self)
        font = self.world.font()
        font.setBold(True)
        self.world.setFont(font)
        outer.addWidget(self.world)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        outer.addWidget(split,1)
        left = QWidget()
        left.setMinimumWidth(432)
        left.setObjectName("activeInventory")
        left.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
        a = QVBoxLayout(left)
        a.setContentsMargins(10,9,10,9)
        split.addWidget(left)
        tool = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        tool.addWidget(self.search,1)
        self.prev = button("‹",lambda: self.turn(-1))
        self.next = button("›",lambda: self.turn(1))
        self.prev.setFixedWidth(32)
        self.next.setFixedWidth(32)
        for control in (self.prev,self.next):
            control.setStyleSheet("padding:0px;font-size:18px")
        self.count = QLabel()
        self.count.setProperty("i18nIgnore",True)
        for obj in (self.prev,self.count,self.next):
            tool.addWidget(obj)
        a.addLayout(tool)
        self.grid = QGridLayout()
        self.grid.setSpacing(5)
        self.grid.setColumnStretch(0,1)
        self.grid.setColumnStretch(1,1)
        a.addLayout(self.grid)
        self.empty = label(wrap=True)
        a.addWidget(self.empty)
        a.addStretch()
        controls = QHBoxLayout()
        self.chosen = label()
        self.clear = button("",self.clear_selection)
        self.review = button("",self.evaluate)
        controls.addWidget(self.chosen,1)
        controls.addWidget(self.clear)
        controls.addWidget(self.review)
        a.insertLayout(1,controls)
        right = QWidget()
        right.setMinimumWidth(265)
        split.addWidget(right)
        b = QVBoxLayout(right)
        b.setContentsMargins(8,0,0,0)
        self.to = label()
        self.to.setParent(self)
        self.destination = QComboBox(self)
        self.destination.setProperty("i18nIgnore",True)
        self.destination.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.destination.setMinimumContentsLength(12)
        self.destination.currentIndexChanged.connect(self.route)
        self.sheet = QPlainTextEdit()
        self.sheet.setReadOnly(True)
        self.sheet.setProperty("i18nIgnore",True)
        self.sheet.setMinimumHeight(140)
        self.sheet.setMinimumWidth(210)
        self.sheet.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.safety = label(wrap=True)
        self.views = QTabBar()
        self.views.setProperty("i18nIgnore",True)
        self.views.setDocumentMode(True)
        self.views.setExpanding(False)
        self.views.addTab("")
        self.views.addTab("")
        self.views.addTab("")
        self.views.addTab("")
        self.views.setUsesScrollButtons(True)
        self.views.hide()
        self.views.currentChanged.connect(self.view_changed)
        self.inspected = None
        self.details = ""
        self.report = QCheckBox()
        self.report.setProperty("i18nIgnore",True)
        self.report.hide()
        self.result = self.diagnostic = ""
        self.report.clicked.connect(self.flip_report)
        self.to.hide()
        self.destination.hide()
        self.destinations = Destinations(self)
        self.destinations.install(outer,split,left,right)
        self.destinations.back.clicked.connect(self.reset_sheet)
        b.addWidget(self.views)
        from .pilot_tree import InventoryTree, TrainingTree
        self.assets = InventoryTree()
        self.training = TrainingTree()
        self.findings = {}
        self.portrait = label()
        self.portrait.setObjectName("pilotPortrait")
        self.portrait.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.portrait.setFixedSize(56,56)
        self.portrait.setStyleSheet("border: 1px solid rgba(151,187,209,90); background: rgba(15,26,38,190); font-size: 15px;")
        self.portrait.hide()
        heading = QHBoxLayout()
        heading.setContentsMargins(0,0,0,0)
        heading.setSpacing(12)
        self.portrait.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        heading.addWidget(self.portrait)
        self.pilot_label = label()
        self.pilot_label.setObjectName("pilotIdentity")
        self.pilot_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.pilot_label.hide()
        heading.addWidget(self.pilot_label,1)
        b.addLayout(heading)
        b.addWidget(self.sheet,1)
        b.addWidget(self.assets,1)
        b.addWidget(self.training,1)
        b.insertWidget(1,self.report)
        b.insertWidget(0,self.safety)
        split.setSizes([540,510])
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.check)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.failed)
        self._size_policies = {}

    def fit_page(self,index):
        # Long path labels on the other tabs must not widen the pilot workspace.
        tabs = self.page.sections
        self.page.page_header.setVisible(tabs.widget(index) is not self)
        if tabs.widget(index) is self:
            for i in range(tabs.count()):
                w = tabs.widget(i)
                if w is not self:
                    self._size_policies.setdefault(w,w.sizePolicy())
                    w.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
        else:
            for w,policy in self._size_policies.items():
                w.setSizePolicy(policy)
            self._size_policies.clear()
        if tabs.widget(index) is self:
            self.destinations.fit_height()
        else:
            tabs.setMinimumHeight(0)
            tabs.setMaximumHeight(16777215)
        tabs.updateGeometry()

    def translate(self):
        self.page.sections.setTabText(self.page.sections.indexOf(self),tr("title"))
        self.destinations.translate()
        self.search.setPlaceholderText(tr("search"))
        self.search.setAccessibleName(tr("search"))
        self.prev.setAccessibleName(tr("prev"))
        self.next.setAccessibleName(tr("next"))
        self.to.setText(tr("dest"))
        self.destination.setAccessibleName(tr("dest"))
        self.clear.setText(tr("clear"))
        self.review.setText(tr("review"))
        self.sheet.setAccessibleName(tr("inspect"))
        self.report.setText(tr("report"))
        self.views.setTabText(0,tr("inspect"))
        self.views.setTabText(1,tr("compatibility"))
        self.views.setTabText(2,tr("assets"))
        from .pilot_tree import training_text
        self.views.setTabText(3,training_text('tab'))
        self.assets.translate()
        self.training.translate()
        self.safety.setText(tr("help"))
        if self.isVisible():
            self.sync()

    def set_worlds(self, entries, active):
        if self.worlds == entries and self.active == active:
            return
        self.worlds = deepcopy(entries)
        self.active = active
        self.forget()
        if self.isVisible():
            self.sync()

    def source(self):
        return next((e for e in self.worlds if e["id"] == self.active),None)

    def host(self):
        return self.page.window()

    def showEvent(self,event):
        super().showEvent(event)
        self.sync()
        self.timer.start()

    def hideEvent(self,event):
        self.timer.stop()
        self.destinations.invalidate()
        self.forget()
        super().hideEvent(event)

    def forget(self):
        self.valid = False
        self.selected.clear()
        self.findings.clear()
        self.photos.clear()
        self.rows = ()
        self.captured = self.snapshot = None
        self.cursor = 0
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.reset_sheet()
        self.render()

    def stamp(self):
        h = self.host()
        src = self.source()
        return (model.scope(h,src), id(h._last_roster_token), id(h._data_selection),
                id(h._accounts), h._settings_generation, h._data_load_warning,h._data_selection.target_identity,
                h._monitor_generation if h._docker_mode() else None)

    def check(self):
        if not self.isVisible():
            return
        self.world.refresh_theme()
        self.destinations.update_frame()
        self.destinations.retry_photos()
        try:
            if self.captured == self.stamp():
                if self.pending is not None and (self.host()._detail_request_token is not self.pending
                                                or not model.available(self.host())):
                    self.failed()
                return
        except (ValueError,TypeError,KeyError,AttributeError,OSError,RuntimeError):
            if self.captured is None:
                return
        self.sync()

    def safe(self):
        try:
            return (self.valid and self.isVisible() and self.captured == self.stamp()
                    and self.rows == model.read(self.host(),self.source()))
        except (ValueError,TypeError,KeyError,AttributeError,OSError,RuntimeError):
            return False

    def describe(self,entry):
        settings = entry["settings"]
        backend = "Docker" if settings["runtime_backend"] == "docker_compose" else "Native"
        return model.heading(entry)+"  ·  "+backend

    def sync(self):
        if not self.isVisible():
            return
        old = self.destination.currentData()
        self.destination.blockSignals(True)
        self.destination.clear()
        self.destination.addItem(tr("same"),None)
        for e in self.worlds:
            if e["id"] != self.active:
                self.destination.addItem(self.describe(e),e["id"])
        self.destination.setCurrentIndex(max(0,self.destination.findData(old)))
        self.destination.blockSignals(False)
        self.destinations.rebuild()
        self.reset_sheet()
        src = self.source()
        self.world.setText(self.describe(src)+"  ·  "+tr("unknown") if src else tr("unavailable"))
        self.world.setToolTip(self.world.text())
        self.destinations.update_frame()
        try:
            captured = self.stamp()
            rows = model.read(self.host(),src)
        except (ValueError,TypeError,KeyError,AttributeError,OSError,RuntimeError):
            self.forget()
            return
        if self.captured != captured:
            self.forget()
        self.captured = captured
        self.rows = rows
        self.valid = True
        self.findings.clear()
        self.selected.intersection_update(p.identity for p in rows)
        try:
            self.stars = model.favorites(self.host()._cfg)
            self.star_ok = True
        except ValueError:
            self.stars = frozenset()
            self.star_ok = False
            self.destinations.show_sheet(True)
            self.sheet.setPlainText(tr("invalid"))
        self.render()

    def filter(self):
        self.cursor = 0
        self.reset_sheet()
        term = self.search.text().strip().casefold()
        self.selected.intersection_update(p.identity for p in self.rows
                                          if term in " ".join((p.name,p.ship,p.location)).casefold())
        self.render()

    def turn(self,amount):
        self.cursor += amount
        self.render()

    def render(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        self.tiles.clear()
        self.destinations.invalidate_if_needed()
        term = self.search.text().strip().casefold()
        matches = [p for p in self.rows if term in " ".join((p.name,p.ship,p.location)).casefold()]
        matches.sort(key=lambda p: p.identity not in self.stars)
        pages = max(1,ceil(len(matches)/self.SIZE))
        self.cursor = min(max(self.cursor,0),pages-1)
        for col in range(max(self.grid.columnCount(),self.columns)):
            self.grid.setColumnStretch(col,int(col<self.columns))
        first = self.cursor*self.SIZE
        for offset,p in enumerate(matches[first:first+self.SIZE]):
            tile = Tile(self,p,offset)
            self.tiles[p.identity] = tile
            self.grid.addWidget(tile,offset//self.columns,offset%self.columns)
        self.count.setText(f"{len(matches)}   ·   {self.cursor+1}/{pages}")
        self.prev.setEnabled(self.cursor > 0)
        self.next.setEnabled(self.cursor+1 < pages)
        self.empty.setText(tr("empty" if self.valid else "unavailable"))
        self.empty.setVisible(not matches)
        self.update_choice()

    def update_choice(self):
        self.destinations.update_selection()
        self.chosen.setText(tr("picked")+f"  {len(self.selected)}")
        self.destinations.request()
        self.clear.setEnabled(bool(self.selected))
        self.review.setEnabled(bool(self.selected and self.destinations.buttons))

    def clear_selection(self):
        self.selected.clear()
        self.reset_sheet()
        self.render()

    def pilot(self,tile):
        if self.tiles.get(tile.identity) is not tile:
            return None
        if not self.safe():
            self.sync()
            return None
        return next(p for p in self.rows if p.identity == tile.identity)

    def choose(self,tile,checked):
        if self.pilot(tile) is not None:
            (self.selected.add if checked else self.selected.discard)(tile.identity)
            tile.setProperty("picked",checked)
            tile.style().unpolish(tile)
            tile.style().polish(tile)
            tile.update()
            self.reset_sheet()
            self.update_choice()

    def favorite(self,tile):
        p = self.pilot(tile)
        if p is None:
            return
        try:
            if self.page.busy or not model.available(self.host()):
                self.sheet.setPlainText(tr("busy"))
                return
            model.toggle(self.host(),p.identity)
            self.stars = model.favorites(self.host()._cfg)
        except (ValueError,TypeError,RuntimeError,OSError):
            self.destinations.show_sheet(True)
            self.sheet.setPlainText(tr("invalid"))
        finally:
            self.render()
            if tile.identity in self.tiles:
                self.tiles[tile.identity].star.setFocus()

    def reset_sheet(self):
        self.destinations.show_sheet(False)
        self.portrait.clear()
        self.portrait.hide()
        self.pilot_label.clear()
        self.pilot_label.hide()
        self.assets.reset()
        self.training.reset()
        self.sheet.show()
        self.pending = self.snapshot = None
        self.timeout.stop()
        self.inspected = None
        self.details = ""
        self.views.hide()
        self.views.blockSignals(True)
        self.views.setCurrentIndex(0)
        self.views.blockSignals(False)
        self.report.setChecked(False)
        self.report.hide()
        self.result = self.diagnostic = ""
        self.sheet.setPlainText(tr("help")+"\n\n"+tr("limits"))

    def route(self):
        self.destinations.update_selection()
        if self.inspected is not None:
            self.view_changed(self.views.currentIndex())
        else:
            self.reset_sheet()

    def view_changed(self,index):
        if self.inspected is None:
            return
        if not self.safe():
            return self.sync()
        self.report.setChecked(False)
        self.assets.setVisible(index==2)
        self.sheet.setVisible(index not in (2,3))
        self.training.setVisible(index==3)
        if index == 1:
            self.review_rows((self.inspected,))
        else:
            self.report.hide()
            self.sheet.setPlainText(self.details)

    def flip_report(self,checked):
        if not self.safe():
            self.sync()
            return
        self.sheet.setPlainText(self.diagnostic if checked else self.result)

    def evaluate(self):
        if not self.safe():
            self.sync()
            return
        self.reset_sheet()
        picked = tuple(p for p in self.rows if p.identity in self.selected)
        target = next((e for e in self.worlds if e["id"] == self.destination.currentData()),None)
        if target is None:
            self.destinations.hint.setText(tr("same"))
            return
        from ..ui.world_dialog import review
        review(self,picked,target)

    def review_rows(self,picked):
        target = next((e for e in self.worlds if e["id"]==self.destination.currentData()),None)
        if not model.target_current(self.host(),self.source(),target):
            self.reset_sheet()
            self.sheet.setPlainText(tr("unavailable"))
            self.destinations.show_sheet(True)
            return
        issues = model.assess(picked,self.source(),target,self.page.busy or not model.available(self.host()))
        lines = [self.destination.currentText(),tr("safe"),""]
        evidence = []
        for pilot,(name,local,route) in zip(picked,issues):
            notes = self.findings.get(pilot.identity,("notInspected",))
            evidence.append(notes)
            lines.append("  ·  ".join((name,*(tr(k) for k in (local,route) if k))))
            if notes:
                lines.append("    " + tr("observed")+"  ·  "+"  ·  ".join(tr(k) for k in notes))
        self.result = "\n".join(lines)+"\n\n"+tr("limits")
        self.diagnostic = model.report(issues,self.source(),target,evidence)
        self.report.show()
        self.sheet.setPlainText(self.result)

    def inspect(self,tile):
        pilot = self.pilot(tile)
        if pilot is None:
            return
        self.reset_sheet()
        h = self.host()
        if not model.available(h) or self.page.busy:
            self.sheet.setPlainText(tr("busy"))
            return
        self.destinations.show_sheet(True)
        self.findings.pop(pilot.identity,None)
        self.destinations.update_selection()
        self.sheet.setPlainText(pilot.name+"  …")
        previous = h._detail_request_token
        h._on_character_selected(pilot.username,pilot.name,pilot.char_id)
        token = h._detail_request_token
        if token is None or token is previous or token.character_id != pilot.char_id:
            return self.failed()
        self.pending = h._hangar_token = token
        self.snapshot = pilot
        self.timeout.start(20000)

    def failed(self):
        self.pending = self.snapshot = None
        self.timeout.stop()
        self.sheet.setPlainText(tr("failed"))

    def received(self,token,raw,provider):
        if token is not self.pending or token is None:
            return
        p = self.snapshot
        self.timeout.stop()
        self.pending = self.snapshot = None
        if not self.safe():
            self.sync()
            return
        if not model.available(self.host()) or self.page.busy:
            return self.failed()
        try:
            from ..core.runtime.data import DockerExportDataSource
            display_only = (self.host()._docker_mode() and type(provider) is DockerExportDataSource
                            and type(raw) is dict and "characterName" not in raw)
            from ..core.pilot_skills import unpack, FIELD
            from ..core.pilot_inventory import Inventory
            facts = raw.get(FIELD) if type(raw) is dict else None
            raw,skills,corporation,station = unpack(p,raw)
            inventory = facts.assets if facts is not None else Inventory()
            if "wallet" in inventory.issues or facts is None:
                raw.pop("balance",None)
            lines = model.detail(p,raw,display_only=display_only)
            if display_only:
                lines = tuple((k,str(corporation) if k=="corp" and corporation else a,
                               str(station) if k=="location" and station else b) for k,a,b in lines)
        except (ValueError,TypeError,OverflowError):
            return self.failed()
        from .pilot_tree import training_text
        reported = next(b for k,a,b in lines if k=="stats")
        self.training.load(skills,facts.labels if facts else (),reported)
        display = [p.name,"",*((training_text("reported") if k=="stats" else tr(k))+"    "+"  ·  ".join(v for v in (a,b) if v) for k,a,b in lines),
                   "",tr(p.issue or "unverified")]
        if skills:
            display += ["",training_text("tab")+"  ·  "+str(len(skills)),self.training.summary]
        else:
            display += ["",tr("noSkills")]
        notes = inventory.issues + (() if skills else ("noSkills",))
        self.findings[p.identity] = notes
        self.destinations.update_selection()
        self.assets.load(inventory)
        display.extend(["", *[tr(key) for key in inventory.issues]])
        from PyQt6.QtGui import QPixmap
        self.pilot_label.setText(p.name)
        self.pilot_label.show()
        self.portrait.setText("?")
        self.portrait.setToolTip("Start this pilot in EVE and finish creating the portrait." if facts is None or facts.photo is None else p.name)
        if facts is not None and facts.photo is not None:
            self.portrait.setPixmap(QPixmap.fromImage(facts.photo).scaledToWidth(54,Qt.TransformationMode.SmoothTransformation))
        self.portrait.show()
        # A picture is valid only on the current roster and target generation.
        self.photos.pop(p.identity, None)
        if facts is not None and facts.photo is not None:
            if len(self.photos) >= 24:
                self.photos.pop(next(iter(self.photos)))
            self.photos[p.identity] = QPixmap.fromImage(facts.photo).scaled(
                180, 180, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        visible = self.tiles.get(p.identity)
        if visible is not None:
            visible.photo = self.photos.get(p.identity)
            visible.update()
        self.inspected = p
        self.details = "\n".join(display)
        self.views.show()
        self.sheet.setPlainText(self.details)

