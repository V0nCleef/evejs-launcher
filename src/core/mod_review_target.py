"""Freeze the target of an open removal prompt without retaining launch authority."""
from dataclasses import dataclass
from pathlib import Path
from .application_operations import active_mutations

_FIELDS = ("active_installation_profile", "installation_kind", "evejs_root", "client_path",
           "runtime_backend", "game_port", "proxy_url", "docker_compose_file",
           "docker_project_name", "docker_control_policy")


def _directory(value):
    p = Path(value)
    if not p.is_absolute():
        raise ValueError("Invalid installation path")
    path = p.resolve(strict=True)
    identity = path.stat()
    return path, identity.st_dev, identity.st_ino


def _selection(window, page):
    cfg = window._cfg
    root = _directory(cfg["evejs_root"])
    if page is not None:
        if _directory(page._evejs_root) != root or not page._can_mutate():
            raise ValueError("Stale Mods page")
        listed = getattr(getattr(page, "_inventory", None), "root", None)
        if listed and _directory(listed) != root:
            raise ValueError("Stale mod inventory")
    docker = window._docker_mode()
    if docker and not window._docker_managed():
        raise ValueError("Connect-only mode")
    return (root, tuple(cfg.get(k) for k in _FIELDS), getattr(window, "_monitor_generation", 0),
            getattr(page, "_runtime_backend", None), getattr(page, "_docker_policy", None),
            window._current_observed_docker_target_identity() if docker else None)


def _live(process):
    return process is not None and process.poll() is None


@dataclass(frozen=True)
class Review:
    selection: tuple
    page: object
    game: object
    market: object
    live_game: bool
    live_market: bool

    @classmethod
    def capture(cls, window, page, root):
        try:
            selected = _selection(window, page)
            if selected[0] != _directory(root):
                return None
            game = getattr(window, "_server_proc", None)
            market = getattr(window, "_market_proc", None)
            return cls(selected, page, game, market, _live(game), _live(market))
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError):
            return None

    def current(self, window, page, *, after_stop=False):
        if (page is not self.page or getattr(window, "_close_in_progress", False)
                or active_mutations(window) or window._lifecycle_active()):
            return False
        if not after_stop and getattr(page, "_lifecycle_busy", False):
            return False
        try:
            if _selection(window, page) != self.selection:
                return False
            for name, old, alive in (("_server_proc", self.game, self.live_game),
                                     ("_market_proc", self.market, self.live_market)):
                current = getattr(window, name, None)
                if after_stop and alive:
                    if current is not None:
                        return False
                elif current is not old or _live(current) != alive:
                    return False
            return True
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError):
            return False


def recovery_options(records):
    # A user can remove several versions of the same mod. Qt returns the
    # selected text, so never allow two different records to have one label.
    paths = [record.relative_path for record in records]
    if len(set(paths)) == len(paths):
        return dict(zip(paths, records))
    return {f"{index}  ·  {row.relative_path}  ·  #{row.record_id[:8]}": row
            for index, row in enumerate(records, 1)}
