"""Reminders and timers without AI: "Remind me at 5 pm to call Ana".

Only a request with one exact moment is a match, and that moment is read back.
One that is clearly a reminder but has no clear moment gets a sentence that
says what is missing: nothing is guessed, and nothing is promised that will
not ring. The app gives the reminder to the system (server/reminders.py).
"""

from __future__ import annotations

import re
from .lazy_re import LazyPattern, lazy
from datetime import datetime, timedelta

from .instant import _FOR_ME, _PLEASE_SUFFIX, _POLITE, InstantError, Intent

MOST = timedelta(days=30)  # the undo history keeps 30 days, so every reminder can be taken back
LONGEST = 200
EXACT = "I need an exact time, such as “at 5 pm” or “in 20 minutes”. Nothing was set."
HALF_DAY = "Morning or evening? Say it with am or pm, such as “at 5 pm”. Nothing was set."
ONCE = "I can only remind you once, not again and again. Nothing was set."
TOO_FAR = "I can set a reminder up to 30 days ahead. Nothing was set."
PAST = "That time has passed. Nothing was set."

_ONES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_WORDS = {w: n for n, w in enumerate(_ONES, 1)}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
_WORDS |= _TENS | {f"{t}{sep}{w}": n + _WORDS[w] for t, n in _TENS.items() for w in _ONES[:9] for sep in (" ", "-")}
_WORDS["sixty"], _WORDS["ninety"] = 60, 90
_NUM = r"(?:\d{1,4}|" + "|".join(sorted(map(re.escape, _WORDS), key=len, reverse=True)) + ")"
_UNIT = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)"
_DUR = rf"(?:half\s+an\s+hour|an?\s+hour\s+and\s+a\s+half|(?:an?|{_NUM})\s+{_UNIT}(?:\s+(?:and\s+)?{_NUM}\s+{_UNIT})?)"
_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_DAY = rf"(?:today|tonight|tomorrow|(?:on\s+)?(?:{'|'.join(_DAYS)}))"
_HALF = r"(?:a\.?\s?m\.?|p\.?\s?m\.?)"
_CLOCK = rf"(?:noon|midnight|{_NUM}(?:[:.]\d\d|\s+{_NUM})?(?:\s*o'?clock)?(?:\s*{_HALF})?)"
_WHEN = rf"(?:in\s+{_DUR}|(?:{_DAY}\s+)?at\s+{_CLOCK}|at\s+{_CLOCK}\s+{_DAY})"


def _form(pattern: str) -> LazyPattern:
    return lazy(pattern, re.I | re.A)


_START = r"(?:remind\s+me|(?:set|add|create|make)\s+(?:a|me\s+a)\s+reminder(?:\s+for\s+me)?)"
_ABOUT = r"(?:to|about|that|of)"
FIRST = _form(rf"{_START}\s+(?:for\s+)?(?P<when>{_WHEN})\s*,?\s+{_ABOUT}\s+(?P<what>.+)")
LAST = _form(rf"{_START}\s+{_ABOUT}\s+(?P<what>.+?)\s*,?\s+(?P<when>{_WHEN})")
TIMER = _form(rf"(?:(?:set|start)\s+)?(?:a\s+|the\s+)?timer\s+(?:for|of)\s+(?P<dur>{_DUR})")
TIMER_2 = _form(rf"(?:set|start)\s+an?\s+(?P<dur>{_NUM}[\s-]+{_UNIT})\s+timer")
# Clearly a reminder, whatever is wrong with its time.
MEANT = _form(rf"{_START}(?:\s+(?:for\s+)?.+)?\s+{_ABOUT}\s+.+|(?:set|start)\s+(?:a\s+|the\s+)?timer(?:\s+for\s+.+)?")
# The user names where it belongs: that is a task in that app.
IN_AN_APP = _form(
    r".*\b(?:in|on|to|with|using)\s+(?:my\s+|the\s+|apple\s+|google\s+)*(?:reminders|calendar|notes|\w+\s+app)\b.*"
)
AGAIN = _form(r".*\b(?:every|each|daily|weekly|hourly|monthly)\b.*")


def _number(s: str) -> int:
    s = re.sub(r"\s+", " ", s.strip().lower())
    return int(s) if s.isdigit() else _WORDS[s]


def _duration(s: str) -> timedelta:
    s = re.sub(r"\s+", " ", s.strip().lower()).replace("-", " ")
    if s == "half an hour":
        return timedelta(minutes=30)
    if s.endswith("hour and a half"):
        return timedelta(minutes=90)
    total = timedelta()
    for n, unit in re.findall(rf"(an?|{_NUM})\s+({_UNIT})", s, re.I):
        count = 1 if n in ("a", "an") else _number(n)
        name = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}[unit[0]]
        total += timedelta(**{name: count})
    return total


def _clock(s: str) -> tuple[int, int, bool]:
    """Hour, minute, and whether morning or evening is still open."""
    s = re.sub(r"\s+", " ", s.strip().lower())
    if s in ("noon", "midnight"):
        return (12 if s == "noon" else 0), 0, False
    half = re.search(rf"\s*({_HALF})$", s)
    body = re.sub(r"\s*o'?clock$", "", s[: half.start()] if half else s).strip()
    if m := re.fullmatch(r"(\d{1,2})[:.](\d\d)", body):
        hour, minute, zero = int(m[1]), int(m[2]), m[1].startswith("0")
    elif body.isdigit() or body in _WORDS and _WORDS[body] <= 24:
        hour, minute, zero = _number(body), 0, body.startswith("0")
    else:  # "five thirty", "5 30"
        a, _, b = body.partition(" ")
        hour, minute, zero = _number(a), _number(b), False
    if hour > 23 or minute > 59 or half and not 1 <= hour <= 12:
        raise InstantError(EXACT)
    if half:
        return hour % 12 + (12 if half[1].startswith("p") else 0), minute, False
    return hour, minute, 1 <= hour <= 12 and not zero


def _moment(said: str, now: datetime) -> datetime:
    s = re.sub(r"\s+", " ", said.strip().lower())
    if s.startswith("in "):
        return now + _duration(s[3:])
    day = re.search(rf"\b(today|tonight|tomorrow|{'|'.join(_DAYS)})\b", s)
    clock = re.sub(rf"\s*\b(?:on )?(?:today|tonight|tomorrow|{'|'.join(_DAYS)})\b\s*", " ", s).strip()
    hour, minute, open_ = _clock(clock.removeprefix("at ").strip())
    name = day[1] if day else ""
    if name == "tonight":
        if open_ and hour < 5 or not open_ and hour < 17:
            raise InstantError(HALF_DAY if open_ else EXACT)
        hour, open_ = (hour + 12 if open_ and hour < 12 else hour), False
        if hour == 12:
            raise InstantError(HALF_DAY)
    if open_ and name not in ("", "today"):
        raise InstantError(HALF_DAY)
    at = now.replace(hour=hour % 24, minute=minute, second=0, microsecond=0)
    if open_:  # "at 5": the next time a clock shows it
        at = at.replace(hour=hour % 12)
        while at <= now:
            at += timedelta(hours=12)
        if name == "today" and at.date() != now.date():
            raise InstantError(PAST)
        return at
    if name == "tomorrow":
        at += timedelta(days=1)
    elif name in _DAYS:
        ahead = (_DAYS.index(name) - now.weekday()) % 7
        if ahead == 0:  # today or in a week: not for a rule to guess
            raise InstantError(EXACT)
        at += timedelta(days=ahead)
    elif at <= now:
        if name:
            raise InstantError(PAST)
        at += timedelta(days=1)
    return at


def when(at: datetime, now: datetime) -> str:
    """The moment in words the user can check."""
    clock = f"{at:%H:%M}" + (f":{at:%S}" if at - now < timedelta(minutes=2) else "")
    days = (at.date() - now.date()).days
    if days == 0:
        return f"today at {clock}"
    if days == 1:
        return f"tomorrow at {clock}"
    return f"on {at:%A} {at.day} {at:%B} at {clock}"


def match(text: str, now: datetime) -> Intent | None:
    """The reminder in `text`, None when it is no reminder, or InstantError
    with what is missing. `now` is the local time, without a time zone."""
    if not isinstance(text, str) or "\n" in text.strip() or len(text) > 400:
        return None
    if not any(word in text.casefold() for word in ("remind", "timer")):
        return None  # most requests: the patterns below need not even be built
    s = _POLITE.sub("", text.strip()).replace("’", "'")
    for tail in (_PLEASE_SUFFIX, _FOR_ME):
        if m := tail.search(s):
            s = s[: m.start()].rstrip().removesuffix(",")
    s = re.sub(r"(?<![ap]\.m)[.!]$", "", s, flags=re.I).strip()
    if not MEANT.fullmatch(s) and not TIMER.fullmatch(s) and not TIMER_2.fullmatch(s) or IN_AN_APP.fullmatch(s):
        return None
    if m := TIMER.fullmatch(s) or TIMER_2.fullmatch(s):
        what, at = "", now + _duration(m["dur"])
    elif m := FIRST.fullmatch(s) or LAST.fullmatch(s):
        what = m["what"].strip().strip('"“”').strip()
        if AGAIN.fullmatch(s.replace(m["what"], "")) or LAST.fullmatch(s) and re.search(r"\bevery\s+\w+$", what, re.I):
            raise InstantError(ONCE)
        at = _moment(m["when"], now)
    else:
        raise InstantError(ONCE if AGAIN.fullmatch(s) else EXACT)
    if at <= now:
        raise InstantError(PAST)
    if at - now > MOST:
        raise InstantError(TOO_FAR)
    if len(what) > LONGEST or re.search(r"[\x00-\x1f]", what):
        raise InstantError(f"A reminder can have up to {LONGEST} characters. Nothing was set.")
    return Intent("reminder", text=what, at=at.timestamp())
