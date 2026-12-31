"""Compatibility belongs to a server and save format together, not a release number."""
from types import MappingProxyType


WORLD_LEVELS = MappingProxyType({"261130.2": 1, "261223.2": 2})
EVEJS_VERSIONS = tuple(WORLD_LEVELS)


def supported(evejs, level):
    return isinstance(evejs, str) and type(level) is int and WORLD_LEVELS.get(evejs) == level


def needs_move(current, candidate):
    return (supported(current.evejs, current.world_data_level)
            and supported(candidate.evejs, candidate.world_data_level)
            and current.world_data_level < candidate.world_data_level)
