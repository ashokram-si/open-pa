"""Watch the screen without AI: "Tell me when “Export finished” appears".

Only words that can be compared with the screen are a match, and they are read
back. The check runs on this computer, has an end time and never acts
(server/watching.py).
"""

from __future__ import annotations

import re
from .lazy_re import lazy

from .instant import _FOR_ME, _PLEASE_SUFFIX, _POLITE, InstantError, Intent
from .instant_reminders import _DUR, _duration, _form

USUAL = 30 * 60.0
MOST = 4 * 3600.0
LONGEST = 100
WORDS = "I can only watch for exact words. Put them in quotes, such as: tell me when “Export finished” appears. Nothing is being watched."
TOO_LONG = "I can watch for up to 4 hours. Nothing is being watched."

_ASK = r"(?:tell\s+me|let\s+me\s+know|notify\s+me|alert\s+me|say\s+something)\s+(?:when|once|as\s+soon\s+as)"
_ON = r"(?:\s+(?:on|from)\s+(?:the|my)\s+screen)"
_COMES = r"(?:appears?|shows?\s+up|pops?\s+up|comes?\s+up|(?:is|are)(?=\s+on\s+(?:the|my)\s+screen))"
_GOES = r"(?:disappears?|goes\s+away|go\s+away|(?:is|are)\s+gone|vanish(?:es)?)"
_FOR = rf"(?:\s*,?\s+(?:in|within|for|during)\s+(?:the\s+next\s+)?(?P<dur>{_DUR}))"
WATCH = _form(rf"{_ASK}\s+(?P<what>.+?)\s+(?:(?P<comes>{_COMES})|(?P<goes>{_GOES})){_ON}?{_FOR}?")
QUOTED = lazy(r"[\"“”'‘](?P<q>.+)[\"“”'’]")
NAMED = _form(r"(?:the\s+)?(?:words?|text|message)\s+(?P<q>.+)")
# "the download", "a new email": what is meant, not what is written.
MEANT = _form(r"(?:the|a|an|my|his|her|their|our|your|it|this|that|these|those|something|anything|someone|any|new)\b.*")


def match(text: str) -> Intent | None:
    """The watch the words ask for, None when they ask for something else.
    Raises InstantError with the reason when it is one that can't be done."""
    said = _POLITE.sub("", text.strip())
    said = _FOR_ME.sub("", _PLEASE_SUFFIX.sub("", said)).strip().rstrip(".!?").strip()
    if (m := WATCH.fullmatch(said)) is None:
        return None
    what = m["what"].strip()
    if (q := QUOTED.fullmatch(what) or NAMED.fullmatch(what)) is not None:
        what = q["q"].strip()
        if (inner := QUOTED.fullmatch(what)) is not None:
            what = inner["q"].strip()
    elif MEANT.fullmatch(what):
        raise InstantError(WORDS)
    if not 2 <= len(what) <= LONGEST or not plain(what):
        raise InstantError(WORDS)
    seconds = _duration(m["dur"]).total_seconds() if m["dur"] else USUAL
    if not 0 < seconds <= MOST:
        raise InstantError(TOO_LONG)
    return Intent("watch", text=what, at=seconds, gone=m["goes"] is not None)


def plain(s: str) -> str:
    """For comparing: no case, plain quotes, single spaces, no mark at the ends."""
    s = s.translate({0x201C: '"', 0x201D: '"', 0x2018: "'", 0x2019: "'", 0x2026: "..."})
    return " ".join(s.casefold().split()).strip(" .,:;!?\"'")


def shows(what: str, texts) -> bool:
    """Whole words only, in one text or over two that follow each other (a
    line that wraps)."""
    want = re.compile(rf"(?<!\w){re.escape(plain(what))}(?!\w)")
    rows = [p for t in texts if (p := plain(t))]
    return any(want.search(r) for r in rows) or any(
        want.search(f"{a} {b}") for a, b in zip(rows, rows[1:], strict=False)
    )


def lasting(seconds: float) -> str:
    n, unit = (round(seconds / 60), "minute") if seconds >= 60 else (round(seconds), "second")
    if n >= 60 and n % 60 == 0 and unit == "minute":
        n, unit = n // 60, "hour"
    return f"{n} {unit}{'' if n == 1 else 's'}"
