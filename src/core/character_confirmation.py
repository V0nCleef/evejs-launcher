"""One launcher review. This object cannot start a service or mutate a save."""
from dataclasses import dataclass

from .application_operations import active_mutations
from .mod_review_target import Review, _selection, _live
from .runtime.data import native_data_selection


def _identity(window, username):
    if (window._docker_mode() or window._data_load_error or getattr(window, "_data_load_warning", "")
            or getattr(window, "_close_in_progress", False) or window._tracker.running_count):
        raise ValueError("Unavailable")
    root = window._cfg["evejs_root"]
    target = window._data_selection.target_identity
    if native_data_selection(str(root)).target_identity != target:
        raise ValueError("Selection changed")
    account, = (a for a in window._accounts if a.username == username)
    if type(account.account_id) is not int or account.account_id <= 0:
        raise ValueError("Invalid account")
    roster = tuple((c.char_id, c.name) for c in account.characters)
    if (not roster or any(type(i) is not int or i <= 0 or not isinstance(n, str) or not n.strip()
                          for i, n in roster) or len({i for i, _ in roster}) != len(roster)):
        raise ValueError("Invalid character list")
    return target, account.account_id, tuple(sorted(roster))


@dataclass(frozen=True)
class Confirmation:
    review: Review
    username: str
    identity: tuple

    @classmethod
    def capture(cls, window, username, character_id, character_name):
        try:
            bound = Review.capture(window, None, window._cfg["evejs_root"])
            identity = _identity(window, username)
            if bound is None or (character_id, character_name) not in identity[2]:
                return None
            return cls(bound, username, identity)
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError):
            return None

    def current(self, window, *, reserved=False, stopped=False):
        try:
            if _identity(window, self.username) != self.identity:
                return False
            if not reserved:
                return self.review.current(window, None)
            if (active_mutations(window, exclude=("character_delete",))
                    or window._lifecycle_active() or window._character_deletion_thread is not None
                    or self.review.selection != _selection(window, None)):
                return False
            for name, old, alive in (("_server_proc", self.review.game, self.review.live_game),
                                     ("_market_proc", self.review.market, self.review.live_market)):
                current = getattr(window, name, None)
                if stopped and alive:
                    if current is not None:
                        return False
                elif current is not old or _live(current) != alive:
                    return False
            return True
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError):
            return False
