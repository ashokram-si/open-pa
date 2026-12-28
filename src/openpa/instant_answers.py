"""The time, the date and one simple sum, answered on this computer.

Only a question that is exactly that. Anything longer ("what time is it in
Tokyo") goes to the AI. The sum is read back, so a misheard number shows.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import TYPE_CHECKING

from .instant import _FOR_ME, _PLEASE_SUFFIX, _POLITE, Intent

if TYPE_CHECKING:
    from decimal import Decimal

_ASK = r"(?:what(?:'s|\s+is)|tell\s+me)\s+"
_NOW = r"(?:\s+(?:now|right\s+now|today))?"
TIME = re.compile(rf"what\s+time\s+is\s+it{_NOW}|{_ASK}the\s+time{_NOW}|the\s+time", re.I | re.A)
DATE = re.compile(rf"(?:what\s+(?:day|date)\s+is\s+(?:it|today)|{_ASK}(?:the|today's)\s+date){_NOW}|today's\s+date", re.I | re.A)  # fmt: skip
# 1,500 and the Indian 1,20,000 are thousands; 1,5 is not read at all.
_N = r"-?(?:\d{1,3}(?:,\d{2,3})*,\d{3}|\d{1,15})(?:\.\d{1,9})?"
_OPS = {
    "+": r"\+|plus", "-": r"[-−–]|minus", "×": r"[x×*]|times|multiplied\s+by", "÷": r"[/÷]|divided\s+by|over",
}  # fmt: skip
_HEAD = r"(?:(?:what(?:'s|\s+is)|how\s+much\s+is|calculate|compute|work\s+out)\s+)?"
SUM = re.compile(rf"{_HEAD}(?P<a>{_N})\s*(?P<op>{'|'.join(_OPS.values())})\s*(?P<b>{_N})\s*(?:=|equals)?", re.I | re.A)
PERCENT = re.compile(rf"{_HEAD}(?P<a>{_N})\s*(?:%|percent|per\s+cent)\s+of\s+(?P<b>{_N})", re.I | re.A)
# "9/11", "24/7", "2024-12": written this way they are more often a name or a date than a sum.
_BARE = re.compile(r"\s*\d+\s*[-−–/]\s*\d+\s*")


def _shown(n: Decimal) -> tuple[str, bool]:
    """The number, and whether it was rounded."""
    from decimal import Decimal

    short = n.quantize(Decimal("0.0001")) if n == 0 or abs(n) >= Decimal("0.01") else Decimal(f"{n:.4g}")
    text = f"{short:,f}"
    return (text.rstrip("0").rstrip(".") if "." in text else text), short != n


def _number(s: str) -> Decimal:
    from decimal import Decimal

    return Decimal(s.replace(",", ""))


def _sum(s: str) -> str | None:
    if _BARE.fullmatch(s):
        return None
    m = PERCENT.fullmatch(s) or SUM.fullmatch(s)
    if not m:
        return None
    from decimal import InvalidOperation, localcontext  # only a sum needs it: a fresh brain starts without

    try:
        with localcontext() as ctx:
            ctx.prec = 50
            a, b = _number(m["a"]), _number(m["b"])
            if "op" not in m.groupdict():
                asked, n = f"{_shown(a)[0]}% of {_shown(b)[0]}", a * b / 100
            else:
                sign = next(k for k, rx in _OPS.items() if re.fullmatch(rx, m["op"], re.I))
                if sign == "÷" and b == 0:
                    return "Nothing can be divided by 0."
                n = {"+": lambda: a + b, "-": lambda: a - b, "×": lambda: a * b, "÷": lambda: a / b}[sign]()
                asked = f"{_shown(a)[0]} {sign} {_shown(b)[0]}"
            text, rounded = _shown(n)
    except (InvalidOperation, ArithmeticError):
        return None
    return f"{asked} is {'about ' if rounded else ''}{text}."


def match(text: str, now: datetime) -> Intent | None:
    """The answer to `text`, or None (send it to the model)."""
    if not isinstance(text, str) or len(text) > 80 or "\n" in text.strip():
        return None
    s = _POLITE.sub("", text.strip())
    s = _FOR_ME.sub("", _PLEASE_SUFFIX.sub("", s)).replace("’", "'").rstrip(" .!?,").strip()
    said = None
    if TIME.fullmatch(s):
        said = f"It is {now.hour % 12 or 12}:{now:%M} {'am' if now.hour < 12 else 'pm'}."
    elif DATE.fullmatch(s):
        said = f"Today is {now:%A}, {now.day} {now:%B} {now.year}."
    else:
        said = _sum(s)
    return Intent("answer", text=said) if said else None
