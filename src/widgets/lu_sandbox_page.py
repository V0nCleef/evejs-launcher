"""In-memory choices for a new Living Universe world. No setup or file access."""
from __future__ import annotations

from decimal import Decimal
import re

from PyQt6.QtCore import QEvent, QLocale, QSignalBlocker, Qt
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QSizePolicy, QSlider, QToolButton,
    QVBoxLayout, QWidget, QWizardPage,
)

from .lu_setup_style import color_set, faction, words
from src.core.lu_sandbox import FIELDS, locked_keys
from src.i18n import current_language
from src.widgets.lu_sandbox_text import PILOT_SIZE_LABELS, tr


_POP = "livingUniversePopulationSize"
_ISK = "newCharacterStartingIsk"
_SOLO = "livingUniverseSoloPilotPercent"
_FIELDS = {f.key: f for f in FIELDS}
_GROUPS = (
    ("basics", "timing", ("skillTrainingSpeed", "industryJobSpeedMultiplier",
                           "sandboxRatLootChanceMultiplier", _ISK)),
    ("pilots", "soloHint", (_SOLO, "livingUniverseSoloSplitEnabled",
                           "livingUniverseNoobMinersEnabled", "livingUniverseSoloHaulerLandingEnabled",
                           "fleetOpFoeTagsEnabled")),
    ("mining", "crewHint", ("livingUniverseOreAnomalyMiningPercent", "miningMissionsStopAtOrderedAmount",
                            "industrialHirelingOreAnomaliesEnabled", "industrialHirelingBoosterParkingEnabled",
                            "industrialHirelingOreCompressionEnabled", "industrialHirelingGasSitesEnabled")),
)


def _unit(key):
    if key == _ISK:
        return "ISK"
    return "%" if key.endswith("Percent") else "×"


def _ticks(field):
    if field.key.endswith("Percent"):
        return tuple(range(int(field.minimum), int(field.maximum) + 1))
    steps = ((0, 10000, 100000, 500000, 10**6, 2*10**6, 5*10**6, 10**7, 5*10**7, 10**8,
              10**9, 10**10, 10**11, 10**12) if field.key == _ISK else
             (.01, .02, .05, .1, .2, .25, .5, .75, 1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 10, 20, 50, 100, 250, 500, 1000))
    return tuple(n for n in steps if field.minimum <= n <= field.maximum)


def _number(value):
    text = format(Decimal(str(value)), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", QLocale(current_language()).decimalPoint())


def _label(heading=False):
    item = QLabel()
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setWordWrap(True)
    item.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    if heading:
        item.setProperty("setupHeading", True)
    return item


class _Slider(QSlider):
    def wheelEvent(self, event):
        # Scroll the page without changing a value under the pointer.
        event.ignore()


class SandboxPage(QWizardPage):
    """Changes persist across Back/Next. Always read changes() again before staging."""

    def __init__(self, owner):
        super().__init__(owner)
        self._tones = color_set(faction(owner))
        self._busy = True
        self._complete = None
        self._bad_key = None
        self.controls = {}
        self.sliders = {}
        self.labels = {}
        self._captions = {}
        self._locks = {}
        self._active_locks = None
        self._lang = current_language()
        self.setObjectName("luSandbox")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = self._body_scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setObjectName("luWizardPageScroll")
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        outer.addWidget(self.scroll, 1)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(2, 2, 10, 6)
        layout.setSpacing(9)
        self._captions[_POP] = _label(True)
        layout.addWidget(self._captions[_POP])
        self.labels[_POP] = self._captions[_POP]
        self.population = self.controls[_POP] = QButtonGroup(self)
        self.population.setObjectName(_POP)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(grid)
        for i, size in enumerate(_FIELDS[_POP].choices):
            button = QPushButton()
            button.setAutoDefault(False)
            button.setCheckable(True)
            button.setObjectName(f"luPilotCount{size}")
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
            button.setProperty("setupChoice", True)
            self.population.addButton(button, size)
            grid.addWidget(button, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.population.idToggled.connect(self._edited)
        self.hint = _label()
        layout.addWidget(self.hint)
        self._locks[_POP] = _label()
        layout.addWidget(self._locks[_POP])
        tools = QHBoxLayout()
        layout.addLayout(tools)
        self.more = QToolButton()
        self.more.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.more.setCheckable(True)
        self.more.setObjectName("luMoreOptions")
        self.more.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.more.toggled.connect(self._expand)
        tools.addWidget(self.more)
        self.ask = QPushButton()
        self.ask.setObjectName("luAskLyra")
        self.ask.setAutoDefault(False)
        self.ask.setProperty("i18nIgnore", True)
        tools.addWidget(self.ask)
        tools.addStretch()
        self.reset_button = QPushButton()
        self.reset_button.setAutoDefault(False)
        self.reset_button.setObjectName("luResetDefaults")
        self.reset_button.clicked.connect(self.reset_defaults)
        tools.addWidget(self.reset_button)

        self.details = QWidget()
        layout.addWidget(self.details)
        details = QVBoxLayout(self.details)
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(8)
        for title, note, keys in _GROUPS:
            self._captions[title], self._captions[note] = _label(True), _label()
            details.addSpacing(6)
            details.addWidget(self._captions[title])
            details.addWidget(self._captions[note])
            for key in keys:
                self._add_field(details, _FIELDS[key])
        layout.addStretch()
        self.scroll.setWidget(body)
        for control in body.findChildren(QWidget):
            if control.focusPolicy() != Qt.FocusPolicy.NoFocus:
                control.installEventFilter(self)
        self.feedback = _label()
        self.feedback.setObjectName("luSandboxFeedback")
        outer.addWidget(self.feedback)
        self.reset_defaults()
        self.refresh_text()
        signal = getattr(getattr(owner, "_status_bar", None), "language_changed", None)
        if signal is not None:
            signal.connect(self.refresh_text)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.FocusIn and watched.isVisible():
            self.scroll.ensureWidgetVisible(watched, 0, 20)
        return super().eventFilter(watched, event)

    def _add_field(self, layout, field):
        key = field.key
        row = QGridLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setHorizontalSpacing(12)
        row.setVerticalSpacing(2)
        row.setColumnStretch(0, 1)
        layout.addLayout(row)
        name = self.labels[key] = _label()
        row.addWidget(name, 0, 0)
        if field.kind == "bool":
            ctrl = QCheckBox()
            ctrl.toggled.connect(self._edited)
            row.addWidget(ctrl, 0, 1, 1, 2, Qt.AlignmentFlag.AlignRight)
        else:
            ctrl = QLineEdit()
            ctrl.setAlignment(Qt.AlignmentFlag.AlignRight)
            ctrl.setFixedWidth(max(155, ctrl.fontMetrics().horizontalAdvance("1000000000000.00") + 32))
            ctrl.textChanged.connect(self._edited)
            row.addWidget(ctrl, 0, 1)
            row.addWidget(QLabel(_unit(key)), 0, 2)
            slider = self.sliders[key] = _Slider(Qt.Orientation.Horizontal)
            slider.setObjectName(key + "Presets")
            slider.setRange(0, len(_ticks(field)) - 1)
            slider.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            slider.valueChanged.connect(lambda index, f=field, e=ctrl: e.setText(_number(_ticks(f)[index])))
            row.addWidget(slider, 1, 0, 1, 3)
        self.controls[key] = ctrl
        ctrl.setObjectName(key)
        name.setBuddy(ctrl)
        self._locks[key] = _label()
        row.addWidget(self._locks[key], 2, 0, 1, 3)

    def _expand(self, opened):
        self.more.setText(tr("less" if opened else "more"))
        self.more.setArrowType(Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow)
        self.details.setVisible(opened)

    def reset_defaults(self):
        self._busy = True
        for key, ctrl in self.controls.items():
            value = _FIELDS[key].default
            if key == _POP:
                ctrl.button(value).setChecked(True)
            elif isinstance(ctrl, QCheckBox):
                ctrl.setChecked(value)
            else:
                ctrl.setText(_number(value))
        self._busy = False
        self._edited()

    def initializePage(self):
        self.refresh_text()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.LanguageChange and hasattr(self, "feedback"):
            self.refresh_text()

    def refresh_text(self, *_):
        self._busy = True
        self.ask.setText(words("help"))
        self.setTitle(tr("title"))
        self.setSubTitle(tr("subtitle"))
        self.reset_button.setText(tr("reset"))
        self._expand(self.more.isChecked())
        for key, caption in self._captions.items():
            caption.setText(tr(key))
        for button in self.population.buttons():
            size = self.population.id(button)
            tag = tr(PILOT_SIZE_LABELS[size])
            number = QLocale(current_language()).toString(size)
            button.setText(number + "\n" + tag)
            button.setAccessibleName(f"{tr(_POP)} · {number} · {tag}")
        for key, slider in self.sliders.items():
            ctrl, field = self.controls[key], _FIELDS[key]
            if self._lang != current_language() and re.fullmatch(r"[0-9]+[.,][0-9]+", ctrl.text()):
                old_point = QLocale(self._lang).decimalPoint()
                ctrl.setText(ctrl.text().replace(old_point, QLocale(current_language()).decimalPoint()))
            desc = f"{_number(field.minimum)} – {_number(field.maximum)} {_unit(key)}"
            ctrl.setToolTip(desc)
            slider.setToolTip(desc)
            slider.setAccessibleName(f"{tr(key)} · {_unit(key)}")
            slider.setAccessibleDescription(desc)
        for key, caption in self.labels.items():
            caption.setText(tr(key))
            if key != _POP:
                self.controls[key].setAccessibleName(tr(key))
            self._locks[key].setText(tr("locked"))
            self._locks[key].setStyleSheet("color:#ffbd71;")
        self._lang = current_language()
        self._active_locks = None
        self._busy = False
        self._edited()

    def _value(self, key):
        field, ctrl = _FIELDS[key], self.controls[key]
        if key == _POP:
            if ctrl.checkedId() not in field.choices:
                raise ValueError(tr("unavailable"))
            return ctrl.checkedId()
        if field.kind == "bool":
            return ctrl.isChecked()
        raw = ctrl.text().strip()
        if QLocale(current_language()).decimalPoint() == ",":
            raw = raw.replace(",", ".")
        if len(raw) <= 32 and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw):
            value = Decimal(raw)
            if (Decimal(str(field.minimum)) <= value <= Decimal(str(field.maximum))
                    and (key != _SOLO or value == int(value))
                    and value == Decimal(str(float(value)))):
                return float(value)
        raise ValueError(tr("invalid", field=tr(key), low=_number(field.minimum), high=_number(field.maximum)))

    def _locks_now(self):
        try:
            keys = locked_keys()
            if isinstance(keys, (set, frozenset)) and keys.issubset(_FIELDS):
                return frozenset(keys)
        except Exception:
            pass
        raise ValueError(tr("unavailable"))

    def _sync_locks(self, locked):
        if self._active_locks == locked:
            return
        self._active_locks = locked
        for key, ctrl in self.controls.items():
            disabled = key in locked
            self._locks[key].setVisible(disabled)
            for widget in ctrl.buttons() if key == _POP else (ctrl,):
                widget.setEnabled(not disabled)
                widget.setAccessibleDescription(tr("locked") if disabled else widget.toolTip())
            if key in self.sliders:
                self.sliders[key].setEnabled(not disabled)

    def changes(self):
        self._bad_key = None
        locked = self._locks_now()
        self._sync_locks(locked)
        result = {}
        for key, ctrl in self.controls.items():
            try:
                value = self._value(key)
                if value != _FIELDS[key].default:
                    if key in locked:
                        raise ValueError(tr("relocked", field=tr(key)))
                    result[key] = value
            except ValueError:
                self._bad_key = key
                if key in locked:
                    raise ValueError(tr("relocked", field=tr(key))) from None
                raise
        return result

    def summary(self):
        try:
            changes = self.changes()
        except ValueError as error:
            return str(error)
        lines = []
        for key, value in changes.items():
            if key == _POP:
                text = QLocale(current_language()).toString(value)
                if PILOT_SIZE_LABELS.get(value) == "experimental":
                    text += " · " + tr("experimental")
            elif type(value) is bool:
                text = tr("on" if value else "off")
            else:
                text = f"{_number(value)} {_unit(key)}"
            lines.append(f"{tr(key)}   {text}")
        if not lines:
            lines.append(tr("defaults"))
        if self._active_locks:
            lines.append(tr("locked") + " · " + ", ".join(tr(k) for k in self.controls if k in self._active_locks))
        return "\n".join(lines)

    def isComplete(self):
        if self._busy:
            return False
        try:
            values = self.changes()
            msg = tr("count", n=len(values)) if values else tr("defaults")
            valid = True
        except ValueError as error:
            msg, valid = str(error), False
        color = self._tones["ink"] if valid else "#ffbd71"
        if self.feedback.text() != msg:
            self.feedback.setText(msg)
        self.feedback.setStyleSheet(f"color: {color};")
        return valid

    def validatePage(self):
        if self.isComplete():
            return True
        key = self._bad_key
        ctrl = self.controls.get(key)
        if key and key != _POP and key not in (self._active_locks or ()):
            self.more.setChecked(True)
            ctrl.setFocus()
            self.scroll.ensureWidgetVisible(ctrl)
        else:
            self.reset_button.setFocus()
            self.scroll.ensureWidgetVisible(self.reset_button)
        return False

    def _edited(self, *_):
        if self._busy:
            return
        risk = PILOT_SIZE_LABELS.get(self.population.checkedId()) == "experimental"
        self.hint.setText(tr("risk" if risk else "pilotHint"))
        self.hint.setStyleSheet("color: " + ("#ffbd71" if risk else self._tones["muted"]) + ";")
        for key, ctrl in self.controls.items():
            if isinstance(ctrl, QCheckBox):
                ctrl.setText(tr("on" if ctrl.isChecked() else "off"))
            elif key in self.sliders:
                slider = self.sliders[key]
                try:
                    value = self._value(key)
                except ValueError:
                    continue
                ticks = _ticks(_FIELDS[key])
                with QSignalBlocker(slider):
                    slider.setValue(min(range(len(ticks)), key=lambda index: abs(ticks[index] - value)))
                slider.setAccessibleDescription(f"{_number(value)} {_unit(key)}")
        complete = self.isComplete()
        if self._complete != complete:
            self._complete = complete
            # QWizard can move focus to a title button when Next changes
            # availability mid-keystroke, e.g. while entering "0.25".
            focus = self.focusWidget()
            keep = isinstance(focus, QLineEdit) and focus.hasFocus()
            if keep:
                cursor = focus.cursorPosition()
            self.completeChanged.emit()
            if keep and not focus.hasFocus() and focus.isVisible() and focus.isEnabled():
                focus.setFocus()
                focus.setCursorPosition(cursor)
