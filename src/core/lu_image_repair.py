"""Read-only legacy LU Compose format recognition for rollback and update."""
from copy import deepcopy
import json


def _formats(expected):
    edge = expected["services"]["server"]["ports"][1]
    port = int(edge["published"])
    if port == 26001 or edge["target"] != port:
        return
    old = deepcopy(expected)
    old["services"]["server"]["ports"][1]["target"] = 26001
    # Setup writes indented native text. The updater writes compact json.dumps.
    for indent, newline in ((2, "\r\n"), (2, "\n"), (None, "\n")):
        yield tuple(json.dumps(item, indent=indent).replace("\n", newline).encode()
                    for item in (old, expected))


def legacy_bytes(raw, expected):
    return any(raw == old for old, _ in _formats(expected))
