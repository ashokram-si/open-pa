"""Typed text never reaches a file or a log: only its length and a kind.

The brain types values for the running task (a search, a reply, a password
after the user said yes, a card number) and keeps them in memory while it
needs them. Every log goes through `scrub` first: the run logs
(runs/*.jsonl), task notes written to tasks.sqlite, and the brain's console
output, which the app keeps as brain.log. Task titles are the user's own
requests and are never scrubbed: a task is re-run from its title. `scrub`
replaces

1. the text of every type line in a string, quoted (`type "..."`,
   `type #N "..."`, `write "..."`) anywhere, unquoted (`type x`,
   `type: x`) where a command line stands, also a line that was refused, and
2. every value this brain typed or was asked to type (the parser and the
   instant commands call `remember`), wherever it appears: a done summary,
   an error, a decider's reason,

with `[typed 12 chars: text]`. The kind is `password` for a password field,
`credential` for a line the credentials rule asked about, `payment` for one
the payments rule asked about, `card number` for 13 to 19 digits that pass
the card checksum, and `text` otherwise. The values are held in this
process's memory only, the newest `MAX_VALUES`, and are never written.
"""

from __future__ import annotations

import re
import sys
import threading
from collections import OrderedDict
from datetime import datetime
from typing import Any, TextIO

MAX_VALUES = 512
# Values shorter than this are scrubbed only inside type lines: a two-letter
# value ("ok", "42") would also scrub every ordinary word or number like it.
MIN_VALUE_CHARS = 3
# Values shorter than this are scrubbed only as a whole word, so a typed
# "done" does not eat the middle of "undone". Longer ones go wherever they are.
WORD_ONLY_BELOW = 6
KINDS = ("text", "payment", "credential", "password", "card number")  # weakest first

_lock = threading.Lock()
_values: OrderedDict[str, str] = OrderedDict()
_pattern: re.Pattern[str] | None = None

_QUOTES = {'"': '"', "'": "'", "“": "”", "”": "”", "‘": "’", "’": "’", "`": "`"}
# type / write, an optional element id, a space or a colon, then a quote: the
# rest of the line is the value (to its closing quote when there is one). The
# space or colon keeps a JSON key ("type": "object") out.
_TYPE_LINE = re.compile(r"""\b(type|write)(\s*#\s*\d+)?(?:\s+|\s*:\s*)(["'“”‘’`])([^\r\n]*)""", re.I)
# The unquoted forms the parser also takes (`type hunter2`, `type: hunter2`,
# `type #3 hunter2`), lowercase like a command, where a command line stands:
# at the start of a line (after bullets), after ": " (a summary, an error) or
# after two spaces (a printed command, a table column).
_TYPE_BARE = re.compile(
    r"""(?:^|(?<=: )|(?<=  ))([\s>*`-]*)(type|write)(\s*#\s*\d+)?(?:\s*:\s*|\s+)(?![\[#"'“”‘’`])([^\r\n]+)""", re.M
)
# "password: hunter2", "my PIN is 1234": a value no key shape knows.
# Said aloud it is often several words ("my password is Blue Horse Staple"),
# so all of it goes, up to the end of the sentence or the next such name.
_SECRET_NAME = r"(?:passwords?|pass ?code|pass ?phrase|pass word|pin|cvv|cvc|secret|(?:recovery|one.time|security|verification) code|otp)\b"
_SECRET_END = rf"(?=[.;!?](?:\s|$)|[\r\n]|$|\s+and\s+(?:my |the )?{_SECRET_NAME}\s*(?:is\b|=|:))"
_SAID_SECRET = re.compile(
    rf"\b({_SECRET_NAME}\s*(?:is\b|:)\s*(?!\[hidden\]|\[typed )(?=\S))[^\r\n]+?{_SECRET_END}"
    rf"|\b({_SECRET_NAME}\s*=\s*)(?!\[hidden\]|\[typed )\S+",
    re.I,
)
# "type my password hunter two": no "is", but not "type my password into the box".
_ENTER_SECRET = re.compile(
    rf"\b((?:type|enter|use|write|fill in|put in) (?:in )?(?:my|the|this) {_SECRET_NAME},?\s+)"
    r"(?!\[|(?:is|in|into|on|onto|for|to|at|from|with|here|there|and|again|now|please|when|if|field|box|manager|settings?|page|app)\b)"
    rf"[^\r\n]+?{_SECRET_END}",
    re.I,
)
# "Time my passcode 7139": "type" is misheard as almost any word, but a number
# right after the name is the secret. Words there may be an ordinary sentence
# ("remind me my password expired yesterday"), so those stay.
_SAID_NUMBER = re.compile(
    rf"\b((?:my|me|the|this) (?!secret){_SECRET_NAME}[\s,:]+)(?!\[)\d(?:[ ,.-]{{0,2}}\d){{2,}}", re.I
)
# A card number as speech recognizers write it: commas, words, a digit lost.
# After "card" it goes without the checksum.
_DIGIT = r"(?:\d|\b(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)\b)"
_SAID_CARD = re.compile(
    rf"\b(cards?\b(?:\s+number)?[\s,:]*(?:is\b[\s,:]*)?){_DIGIT}(?:[ ,.-]{{0,2}}{_DIGIT}){{7,}}", re.I
)
_DIGITS = re.compile(r"\d(?:[ -]?\d){12,18}")
_PLACEHOLDER = re.compile(r"\[typed \d+ chars?: [a-z ]+\]")


def kind_of(value: str, hint: str = "text") -> str:
    """The kind a placeholder names: a card number by its shape, else `hint`."""
    digits = re.sub(r"[\s-]", "", value)
    if 13 <= len(digits) <= 19 and digits.isdigit() and _luhn(digits):
        return "card number"
    return hint if hint in KINDS else "text"


# How apps name photos: a time in milliseconds, 2001 to 2033, or a date and a
# time of day, with up to three digits after it. Cards that start with 1 have
# 15 or more digits. None starts with 2001 to 2033, but for enRoute: 2014, 15 digits.
_TIME_NAME = re.compile(r"1\d{12}")
_DATE_NAME = re.compile(r"(20\d\d)[ -]?(\d\d)[ -]?(\d\d)[ -]?(\d\d)[ -]?(\d\d)[ -]?(\d\d)(?:[ -]?\d{1,3})?")
_ENROUTE = re.compile(r"2014\d{11}")


def _is_time(run: str) -> bool:
    if _TIME_NAME.fullmatch(run):
        return True
    m = _DATE_NAME.fullmatch(run)
    if m is None or _ENROUTE.fullmatch(re.sub(r"[ -]", "", run)):
        return False
    try:
        return 2001 <= datetime(*map(int, m.groups())).year <= 2033
    except ValueError:
        return False


def _is_card(digits: str, file_name: bool) -> bool:
    return kind_of(digits) == "card number" and not (file_name and _is_time(digits))


def is_card_number(digits: str) -> bool:
    return _is_card(digits, False)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def placeholder(value: str, kind: str | None = None) -> str:
    """`[typed 12 chars: text]`: what is kept of a typed value."""
    n = len(value)
    return f"[typed {n} char{'' if n == 1 else 's'}: {kind or _known_kind(value)}]"


def _known_kind(value: str) -> str:
    with _lock:
        hint = _values.get(value, "text")
    return kind_of(value, hint)


def remember(value: Any, kind: str = "text") -> None:
    """Scrub `value` from everything written from now on. A stronger kind
    (a password) replaces a weaker one (text) for the same value."""
    global _pattern
    if not isinstance(value, str) or not value:
        return
    kind = kind if kind in KINDS else "text"
    with _lock:
        old = _values.pop(value, None)
        if old is not None and KINDS.index(old) > KINDS.index(kind):
            kind = old
        _values[value] = kind
        while len(_values) > MAX_VALUES:
            _values.popitem(last=False)
        _pattern = None


def forget_all() -> None:
    """Drop every remembered value (tests)."""
    global _pattern
    with _lock:
        _values.clear()
        _pattern = None


def _value_pattern() -> re.Pattern[str] | None:
    global _pattern
    with _lock:
        if _pattern is None:
            parts = []
            # Longest first, so a value that holds a shorter one is replaced whole.
            for v in sorted((v for v in _values if len(v) >= MIN_VALUE_CHARS), key=len, reverse=True):
                e = re.escape(v)
                parts.append(rf"(?<!\w){e}(?!\w)" if len(v) < WORD_ONLY_BELOW else e)
            _pattern = re.compile("|".join(parts)) if parts else re.compile(r"(?!)")
        return _pattern


def _line(m: re.Match[str]) -> str:
    verb, el, quote, body = m.group(1), m.group(2) or "", m.group(3), m.group(4)
    end = body.rfind(_QUOTES.get(quote, quote))
    value, tail = (body[:end], body[end + 1 :]) if end >= 0 else (body, "")
    if _PLACEHOLDER.fullmatch(value.strip()):
        return m.group(0)
    return f"{verb}{el} {placeholder(value)}{tail}"


def hide_secrets(text: str, *, file_name: bool = False) -> str:
    """`text` without card numbers and what follows "password is": for what
    is written down and may hold the user's own words. `file_name`: it is the
    path of a file, where a date or a time is not a card number."""
    text = _SAID_SECRET.sub(lambda m: f"{m.group(1) or m.group(2)}[hidden]", text)
    text = _ENTER_SECRET.sub(r"\1[hidden]", text)
    text = _SAID_NUMBER.sub(r"\1[hidden]", text)
    text = _SAID_CARD.sub(r"\1[hidden]", text)
    return _DIGITS.sub(lambda m: "[hidden]" if _is_card(m.group(0), file_name) else m.group(0), text)


def scrub(text: Any) -> Any:
    """`text` with every typed value replaced by its placeholder, and without
    secrets. Anything that is not a string comes back as it is."""
    if not isinstance(text, str) or not text:
        return text
    out = _TYPE_LINE.sub(_line, text)
    out = _TYPE_BARE.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3) or ''} {placeholder(m.group(4))}", out)
    pattern = _value_pattern()
    if pattern is not None and pattern.pattern != "(?!)":
        out = pattern.sub(lambda m: placeholder(m.group(0)), out)
    return hide_secrets(out)


class ScrubbedStream:
    """A text stream that scrubs what is written to it, then passes it on."""

    def __init__(self, inner: TextIO):
        self._inner = inner

    def write(self, s: str) -> int:
        self._inner.write(scrub(s))
        return len(s)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def scrub_console() -> None:
    """Scrub everything this process prints on stdout and stderr (the brain
    the app starts: its output is brain.log). Safe to call twice."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is not None and not isinstance(stream, ScrubbedStream):
            setattr(sys, name, ScrubbedStream(stream))


def scrub_obj(obj: Any, keep: frozenset[str] = frozenset()) -> Any:
    """`scrub` on every string in nested dicts, lists and tuples. Dict keys
    and the values of the keys in `keep` stay as they are."""
    if isinstance(obj, str):
        return scrub(obj)
    if isinstance(obj, dict):
        return {k: (v if k in keep else scrub_obj(v)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [scrub_obj(v) for v in obj]
    return obj


def holds_secret(text: str, *, file_name: bool = False) -> bool:
    """`text` holds a password, credential or card value this brain typed, or
    a card number. For what must never be saved (undo/service.py)."""
    if not text:
        return False
    with _lock:
        known = [v for v, k in _values.items() if k in ("password", "credential", "payment", "card number")]
    if any(len(v) >= MIN_VALUE_CHARS and v in text for v in known):
        return True
    return any(_is_card(m, file_name) for m in _DIGITS.findall(text))
