"""Carry personal anti-aliasing choices across disposable shared sessions."""
from __future__ import annotations

import re

# EVE saves these together when switching between AA and upscaling. Only
# transplant typed timestamp/value pairs, never another profile's login or UI.
_PAIR = re.compile(
    rb"(antiAliasing|shaderQuality|upscalingTechnique|upscalingSetting|frameGeneration):[ \t]*"
    rb"(\[[ \t]*[0-9]{1,20},[ \t]*(true|false|[0-9]{1,3})[ \t]*\])"
)
_HEADER = re.compile(rb"(?m)^(?:\xef\xbb\xbf)?device:[ \t]*")
_NEXT_SECTION = re.compile(rb"(?m)^[^ \t#\r\n]")


def _device(data: bytes):
    header = _HEADER.search(data)
    if not header or _HEADER.search(data, header.end()):
        return None
    start = header.end()
    following = _NEXT_SECTION.search(data, start)
    end = following.start() if following else len(data)
    inline = data[start:start + 1] == b"{"
    if inline:
        end = data.rfind(b"}", start, end)
        if end < start:
            return None
    elif data[start:start + 1] not in (b"\n", b"\r", b"#"):
        return None
    pairs = {}
    for pair in _PAIR.finditer(data, start, end):
        pos = pair.start()
        if inline:
            if not data[max(start, pos - 64):pos].rstrip().endswith((b"{", b",")):
                continue
        elif data[pos - 3:pos] != b"\n  ":
            continue
        key = pair[1].decode("ascii")
        if key in pairs or (key != "frameGeneration" and not pair[3].isdigit()):
            return None
        pairs[key] = pair
    return end, inline, pairs


def personal_graphics(source: bytes, previous: bytes, baseline: dict | None) -> tuple[bytes, dict]:
    """Keep edits relative to the old source. Untouched pilots follow new defaults."""
    device = _device(source)
    if device is None:
        return source, {}
    end, inline, current = device
    defaults = {key: pair[3].decode("ascii") for key, pair in current.items()}
    saved = _device(previous) if isinstance(baseline, dict) else None
    if not saved:
        return source, defaults
    edits = []
    extra = []
    # Build 3724492 disables AA on startup unless shaders are High. Carry
    # the pilot's working pair even if one half matched the previous source.
    # Never turn up shaders that the pilot didn't actually have set to High.
    prior = {key: pair[3].decode("ascii") for key, pair in saved[2].items()}
    linked = {"antiAliasing", "shaderQuality"}
    keep_pair = (prior.get("shaderQuality") == "3" and prior.get("antiAliasing") in ("1", "2", "3")
                 and any(prior[key] != baseline.get(key) for key in linked))
    for key, pair in saved[2].items():
        value = pair[3].decode("ascii")
        if value == defaults.get(key) or (value == baseline.get(key) and not (keep_pair and key in linked)):
            continue
        if key in current:
            edits.append((*current[key].span(2), pair[2]))
        elif not re.search(rb"\b" + pair[1] + rb"[ \t]*:", source[:end]):
            # An unfamiliar representation must never get a duplicate key.
            extra.append(pair[0])
    if extra:
        if inline:
            separator = b"" if source[:end].rstrip().endswith((b"{", b",")) else b", "
            addition = separator + b", ".join(extra)
        else:
            newline = b"\r\n" if b"\r\n" in source else b"\n"
            addition = b"" if source[:end].endswith(b"\n") else newline
            addition += b"".join(b"  " + field + newline for field in extra)
        edits.append((end, end, addition))
    for start, stop, replacement in sorted(edits, reverse=True):
        source = source[:start] + replacement + source[stop:]
    return source, defaults
