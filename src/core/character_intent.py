"""Pin a character dialog to the playthrough in which it was opened."""
from dataclasses import dataclass
import hashlib
from pathlib import Path

from .application_operations import active_mutations
from .mod_evejs_compatibility import installed_evejs_version
from .mod_review_target import _selection, _directory, _live
from .runtime.data import native_data_selection

# Only a quick negative screen. The full helper must always revalidate on the worker.
_STOCK_INDEX = "4c28a5e35c1ab2eee2977fc346b45fcb580916980f05c87b3d43a939e07c9f1b"
CHANGED = "The playthrough changed. Close this window and start again."
UNSUPPORTED = "Offline character changes are unavailable for this server build."
CHECK = "The playthrough changed during the operation. Check the original playthrough before trying again."
OFFLINE_LABEL = "UNAVAILABLE"
OFFLINE_REASON = "This server build requires in-game creation."
_ERRORS = (ValueError, TypeError, OSError, RuntimeError, KeyError, AttributeError)


def offline_blocked(window):
    """Match the first source check in the launcher's shared GameStore helper."""
    try:
        root = _directory(window._cfg["evejs_root"])[0]
        expected = {
            "261130.2": _STOCK_INDEX,
            "261223.2": "9670dbd10f3ca9452f086c864fb421d36fe93e5ab7fcb8a3ac155266b1385c77",
        }.get(installed_evejs_version(root))
        if expected is None:
            return False
        path = root / "server/src/gameStore/index.js"
        if path.resolve(strict=True) != path:
            return True
        info = path.stat()
        if info.st_nlink != 1 or not path.is_file() or info.st_size > 4194304:
            return True
        with path.open("rb") as stream:
            content = stream.read(4194305)
        return len(content) != info.st_size or hashlib.sha256(
            content.replace(b"\r\n", b"\n")
        ).hexdigest() != expected
    except _ERRORS:
        return True


def _client(cfg):
    value = cfg.get("client_path")
    if not value:
        return None
    path = Path(value)
    return _directory(path) if path.is_dir() else str(path)


def _source(window, identifier):
    if identifier is None:
        return None
    selected = getattr(window, "_data_selection", None)
    if getattr(window, "_data_load_error", None) or getattr(window, "_data_load_warning", None):
        raise ValueError("Incomplete roster")
    if window._docker_mode():
        target = window._current_observed_docker_target_identity()
    else:
        target = native_data_selection(str(window._cfg["evejs_root"])).target_identity
    if not target or selected is None or selected.target_identity != target:
        raise ValueError("Roster changed")
    row, = ((a.account_id, a.username, c.char_id, c.name)
            for a in window._accounts for c in a.characters if c.char_id == identifier)
    return target, row


@dataclass(frozen=True)
class Target:
    selection: tuple
    client: object

    @classmethod
    def capture(cls, window):
        try:
            selection = _selection(window, None)
            if window._docker_mode() and not selection[-1]:
                return None
            return cls(selection, _client(window._cfg))
        except _ERRORS:
            return None

    def current(self, window):
        return self == self.capture(window)


@dataclass(frozen=True)
class Intent:
    target: Target
    dialog: object
    source_id: int | None
    source: object
    game: object
    market: object
    owned_game: bool
    owned_market: bool

    @classmethod
    def capture(cls, window, draft):
        dialog = window._new_character_dialog
        try:
            target = dialog._character_target
            if (not target or not target.current(window) or offline_blocked(window)
                    or getattr(window, "_close_in_progress", False) or active_mutations(window)):
                return None
            source_id = draft.overview_source_character_id
            source = _source(window, source_id)
            if source is not None and dialog._character_sources.get(source_id) != source[1]:
                return None
            game = getattr(window, "_server_proc", None)
            market = getattr(window, "_market_proc", None)
            return cls(target, dialog, source_id, source, game, market, _live(game), _live(market))
        except _ERRORS:
            return None

    def current(self, window, *, reserved=False, stopped=False):
        try:
            if (not self.target.current(window) or window._new_character_dialog is not self.dialog
                    or window._close_in_progress or window._tracker.running_count
                    or window._lifecycle_active() or getattr(window, "_character_creation_thread", None) is not None
                    or active_mutations(window, exclude=("character_create",) if reserved else ())
                    or self.source != _source(window, self.source_id) or offline_blocked(window)):
                return False
            for name, old, alive in (("_server_proc", self.game, self.owned_game),
                                     ("_market_proc", self.market, self.owned_market)):
                current = getattr(window, name, None)
                if stopped and alive:
                    if current is not None:
                        return False
                elif current is not old or _live(current) != alive:
                    return False
            return True
        except _ERRORS:
            return False


def bind(window, dialog):
    dialog._character_target = Target.capture(window)
    dialog._character_sources = {
        c.char_id: (a.account_id, a.username, c.char_id, c.name)
        for a in window._accounts for c in a.characters
    }
    if offline_blocked(window):
        dialog.set_offline_unavailable(OFFLINE_LABEL, OFFLINE_REASON, UNSUPPORTED)


def matches_dialog(window, dialog):
    target = getattr(dialog, "_character_target", None)
    return target is not None and target.current(window)
