"""Text on the screen, read from the picture on this computer by the app.

Only for a model that gets no pictures, and only when the app in front lists
almost no controls (freefall 123). The app reads the same picture the brain
has, so password managers and other hidden windows are not in it. The words
are untrusted, like every name on the screen, and name no control: a click on
one is a click on a point, which the safety gate checks as such.
"""

from __future__ import annotations

from typing import Any

from .commands import element_name, quote
from .elements import _clean_text, _int
from .redact import redact_value

CAPABILITY = "screen.text"
WAIT_S = 3.0
FEW = 5  # fewer named controls than this (a bare window has three) say too little
MAX_LINES = 120
MAX_CHARS = 160


def says_little(table) -> bool:
    return table is None or sum(bool(element_name(e)) for e in table.elements.values()) < FEW


def lines(reply: Any, width: int, height: int, space: str = "pixels") -> list[str]:
    """Prompt lines such as `"Total 12 EUR" @734,144`, from top to bottom."""
    rows = reply.get("lines") if isinstance(reply, dict) else None
    out = []
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict) or len(out) >= MAX_LINES:
            continue
        text = _clean_text(row.get("text"))
        box = [_int(row.get(k)) for k in ("x", "y", "w", "h")]
        if not text or None in box or box[2] <= 0 or box[3] <= 0:
            continue
        cx, cy = box[0] + box[2] // 2, box[1] + box[3] // 2
        if not (0 <= cx < width and 0 <= cy < height):
            continue
        if space == "norm1000":
            cx, cy = round(cx * 1000 / width), round(cy * 1000 / height)
        out.append(f"{quote(redact_value(text)[:MAX_CHARS])} @{cx},{cy}")
    return out
