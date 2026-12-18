"""Silent Lyra bubbles. Only read the accepted roster already held by the host."""
from collections import Counter
from math import isfinite
from random import randint, shuffle
from time import monotonic
import unicodedata

from PyQt6.QtCore import QEvent, QObject, QLocale, QTimer, Qt
from PyQt6.QtWidgets import QApplication, QWidget
from empires import PALETTES
from orbit_i18n import tr, language
from src.core.dashboard import visible_character_rows

TIP = "Click for controls. Drag to move. Right-click for my menu, or hold the right button for my settings."
HELP = "Use visible pilots for Lyra’s remarks. Hide a pilot to leave them out."
TIPS = ("Scroll over the music button to adjust the volume.",
        "Press Ctrl+K to find a launcher command.",
        "Drag me anywhere on Home. Mind the medals.",
        "Press F1 to replay the tour, Captain.",
        "Mute my voice separately with the Lyra button.")
JOKES = ("I named a drone after you. It ignores me too.",
         "I blinked first. The asteroid wins.",
         "I put the kettle on. It’s now in warp.",
         "If anyone asks, this is a tactical nap.",
         "I saw a great deal in Jita. Then I counted the zeros.",
         "One more module. Those were the last words of the power grid.",
         "I sorted the cargo by colour. You’re welcome.",
         "The ship is aligned. My sleep schedule isn’t.")
TOTAL = "Visible pilots · {n}\nAbout {isk} ISK in their wallets. I counted twice."
# EveJS DatabaseCreator, buildLocalAccountsAndCharacters. A player-made
# administrator is distinct from the bundled GM Elysian on test2.
SEED_ACCOUNTS = {"test", "test2"}
SEED_CHARACTERS = {140000001, 140000002, 140000003, 140000004}


def clean(value):
    if not isinstance(value, str):
        return ""
    value = " ".join(value.split())
    if not value or len(value) > 48 or any(unicodedata.category(c).startswith("C") for c in value):
        return ""
    return "" if value.casefold() in {"—", "-", "unknown", "none", "n/a"} else value


def ready(w):
    token = w._last_roster_token
    data = w._data_selection
    return (token is not None and data is not None and not w._data_load_error
            and not w._data_load_warning and w._data_token_is_current(token)
            and w._docker_data_selection_is_current(data)
            and (not w._docker_mode() or token.target_identity == data.target_identity))


def visible(w):
    if not ready(w):
        return []
    rows = visible_character_rows(w._accounts, w._effective_hidden_characters())
    pilots, seen = [], set()
    for account, pilot in rows:
        key = account.username.strip().casefold()
        if (key in SEED_ACCOUNTS or pilot.char_id in SEED_CHARACTERS or
                key.startswith(("test", "playerbot", "qa-", "qa_"))):
            continue
        if (not pilot.statistics_available or pilot.char_id in seen or
                pilot.char_id <= 0 or account.account_id <= 0):
            return []
        seen.add(pilot.char_id)
        pilots.append(pilot)
    return pilots


def facts(w):
    """Build one small set of candidates on request, never on the animation clock."""
    crew = visible(w)
    if not crew:
        return {}
    locale = QLocale(language())
    def fmt(value):
        return locale.toString(int(value))
    def numbers(field):
        values = [getattr(p, field) for p in crew]
        if all(type(v) in (int, float) and abs(v) < 10**18 and isfinite(v) for v in values):
            return [int(v) for v in values]
        return []
    result = {}
    def leader(series, line, **extra):
        if len(series) > 1 and max(series) > 0 and series.count(max(series)) == 1:
            name = clean(crew[series.index(max(series))].name)
            if name:
                result[line] = dict(name=name, **extra)

    balances = numbers("isk")
    if balances and abs(sum(balances)) < 2**63:
        result[TOTAL] = dict(n=fmt(len(crew)), isk=fmt(sum(balances)))
        leader(balances, "{name} has the most ISK. Coffee’s on them.")
    skills = numbers("skill_points")
    if skills and min(skills) >= 0 and 0 < sum(skills) < 2**63:
        leader(skills, "{name} leads with {sp} SP. Still no skill for finding the undock button.", sp=fmt(max(skills)))
        result["{sp} SP between your visible pilots. How many went into mining, Captain?"] = dict(sp=fmt(sum(skills)))
    systems = Counter(clean(p.location) for p in crew)
    ships = Counter(clean(p.ship_name) for p in crew)
    for counts, field, line in (
        (systems, "system", "{n} pilots in {system}. Is there a sale I missed?"),
        (ships, "ship", "{n} ships named “{ship}”. This is going to be fun on comms."),
    ):
        counts.pop("", None)
        if counts:
            common, n = counts.most_common(1)[0]
            if n > 1:
                result[line] = {field:common, "n":fmt(n)}
    for pilot in crew:
        name, ship, place = clean(pilot.name), clean(pilot.ship_name), clean(pilot.location)
        if name and ship:
            result["{name} is flying “{ship}”. I’ve called dibs on the window seat."] = dict(name=name,ship=ship)
        if name and place:
            result["{name} is in {system}. Tell them to bring snacks."] = dict(name=name,system=place)
        if name and (ship or place):
            break
    return result


class Briefings(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.o, self.w = owner, owner.window
        self.line = None
        self.personal = False
        self.bag = []
        self.last = None
        self.idles = self.index = self.tips = 0
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.idle)
        owner.fade.timeout.connect(self.clear)
        owner.sign.setProperty("orbitUserText", True)
        owner.sign.setWordWrap(True)
        owner.sign.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        owner.doll.setToolTip(tr(TIP))
        self.w._status_bar.language_changed.connect(self.translate)
        self.w._stack.currentChanged.connect(self.interrupt)
        self.w._watch_ui(self, QEvent.Type.Hide, QEvent.Type.WindowDeactivate, QEvent.Type.WindowStateChange,
                         QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress, QEvent.Type.Wheel,
                         QEvent.Type.MouseMove, QEvent.Type.TouchBegin, QEvent.Type.WindowActivate)
        self.due = 0.
        self.arm()

    def arm(self, seconds=None):
        if self.o.stopped or self.w.audit or not self.o.idleChatter:
            self.timer.stop()
            return
        delay = seconds or randint(75,105)
        self.due = monotonic() + delay
        self.timer.start(delay * 1000)

    def clear(self):
        self.line = None
        self.personal = False
        self.o.sign.hide()
        self.o.sign.clear()

    def interrupt(self, *_):
        if self.line:
            self.clear()
        self.arm()

    def eventFilter(self, obj, e):
        kind = e.type()
        if obj is self.w and kind in (QEvent.Type.Hide, QEvent.Type.WindowDeactivate, QEvent.Type.WindowStateChange):
            self.interrupt()
        elif kind in (QEvent.Type.MouseButtonPress,QEvent.Type.KeyPress,QEvent.Type.Wheel,
                      QEvent.Type.MouseMove,QEvent.Type.TouchBegin,QEvent.Type.WindowActivate):
            if isinstance(obj, QWidget) and (obj is self.w or self.w.isAncestorOf(obj)):
                # No global input hooks, coordinates, key capture or per-frame timers.
                if self.due - monotonic() < 73:
                    self.arm()
        return False

    def available(self):
        w, o = self.w, self.o
        return (not w._close_in_progress and not o.stopped and not o.suspended and
                o.mascot and o.doll.isVisible() and o.picker is None and
                not getattr(w,"tour_active",False) and not w.isMinimized() and
                not w.orbit_errors.pending and not QApplication.activeModalWidget()
                and not QApplication.activePopupWidget() and not w._requires_chooser()
                and not (getattr(w,"entrance_overlay",None) and w.entrance_overlay.isVisible()))

    def idle(self):
        self.arm(randint(170,260))
        o, w = self.o, self.w
        if (not o.idleChatter or o.shortcuts.panel is not None or o.shortcuts.origin is not None
                or not self.available() or not w.isActiveWindow() or not w.deck.isVisible()
                or o.voice_active or o.sign.isVisible() or o.doll.press is not None
                or o.client_count or not o.watch.consent_known or w._home_page._launch_in_progress
                or getattr(w, "_mod_operation_request", None) or monotonic() - o.last_pose < 10):
            return
        self.say("fact" if self.idles % 2 == 0 else "joke")
        self.idles += 1

    def request(self,kind="tip"):
        if not self.available():
            return
        self.arm()
        self.say(kind)

    def say(self, kind):
        choices = facts(self.w) if kind == "fact" and self.o.pilotFacts else {}
        self.o.pose("tips")
        if choices:
            keys = list(choices)
            key = keys[self.index % len(keys)]
            self.index += 1
            if key == self.last and len(keys)>1:
                key = keys[self.index % len(keys)]
                self.index += 1
            self.last = key
            self.show(key,choices[key],personal=True)
        elif kind == "tip" or (kind=="fact" and self.last in JOKES):
            self.show(TIPS[self.tips % len(TIPS)],{})
            self.tips += 1
        else:
            if not self.bag:
                self.bag = list(JOKES)
                shuffle(self.bag)
                if self.bag[-1] == self.last:
                    self.bag.reverse()
            self.last = self.bag.pop()
            self.show(self.last,{})
        self.o.fade.start(7300)

    def validate(self):
        if not self.personal or not self.line:
            return
        key, values = self.line
        if not self.o.pilotFacts or facts(self.w).get(key) != values:
            self.clear()

    def translate(self, *_):
        self.o.doll.setToolTip(tr(TIP))
        if self.line and self.o.sign.isVisible():
            key, values = self.line
            if self.personal:
                values = facts(self.w).get(key)
                if not values:
                    return self.clear()
            self.show(key,values,self.personal)

    def show(self, key, values, personal=False):
        o, w = self.o, self.w
        self.personal = personal
        self.line = (key, values)
        bubble = o.sign
        ink, base, edge = PALETTES[w.empire]
        bubble.setStyleSheet(f"background:{base};color:#f5f6f8;border:1px solid {edge};"
                             f"border-left:3px solid {ink};border-radius:9px;padding:10px 14px;font-size:14px;")
        text = tr(key, **values)
        bubble.setText(text)
        bubble.ensurePolished()
        rect = o.doll.geometry()
        left = rect.center().x() > w.width()//2
        room = rect.left() if left else w.width()-rect.right()
        desired = max(bubble.fontMetrics().horizontalAdvance(s) for s in text.splitlines()) + 40
        width = max(110, min(360, room-14, desired))
        bubble.setFixedWidth(width)
        # A QLabel's previous minimum height feeds back into heightForWidth.
        bubble.setMinimumHeight(0)
        bubble.setMaximumHeight(16777215)
        bubble.setFixedHeight(max(44,bubble.heightForWidth(width)+4))
        x = rect.left()-width-3 if left else rect.right()+3
        y = rect.bottom()+8 if rect.width()<65 else rect.y()+14
        bubble.move(max(6,min(x,w.width()-width-6)), max(6,min(y,w.height()-bubble.height()-6)))
        bubble.show()
        bubble.raise_()
        o.fade.start(4500)
