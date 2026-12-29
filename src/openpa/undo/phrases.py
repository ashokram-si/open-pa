"""The undo words, matched whole and without AI."""

from __future__ import annotations

import re
from ..lazy_re import lazy
from typing import NamedTuple

POLITE = lazy(r"^(?:(?:hey|ok|okay|please|can you|could you|por favor)[\s,]+)+|[\s,]+(?:please|now|por favor)$", re.I)
LAST = lazy(
    r"undo(?:\s+(?:that|it|this|(?:the\s+)?last(?:\s+(?:one|thing|action|change|step))?))?|deshac(?:er|e)(?:\s+eso)?",
    re.I,
)
TASK = lazy(
    r"undo\s+(?:everything|all(?:\s+of\s+(?:it|that|this))?|it\s+all|(?:the|that|this)\s+(?:whole\s+)?task|"
    r"(?:the|my)\s+last\s+task)|(?:roll\s*back|reverse)\s+(?:the|my)\s+last\s+task|desha(?:cer|z|ce)\s+todo",
    re.I,
)
RECEIPT = lazy(r"(?:show|see|open|give)(?:\s+me)?(?:\s+(?:the|my|a))?(?:\s+last)?\s+receipt|receipt", re.I)
IN_APP = lazy(r"undo\s+(?:(?:that|it|this)\s+)?in\s+(?:the\s+|this\s+)?(?P<app>[\w][\w .+&-]{0,60})", re.I)


class Said(NamedTuple):
    what: str  # last | task | receipt | app
    app: str = ""  # for `app`: its name, "" for the app in front


def match(text: str) -> Said | None:
    said = " ".join(text.split()).strip(" .!?")
    while (cut := POLITE.sub("", said).strip(" ,.!?")) != said:
        said = cut
    for what, rx in (("task", TASK), ("last", LAST), ("receipt", RECEIPT)):
        if rx.fullmatch(said):
            return Said(what)
    if m := IN_APP.fullmatch(said):
        name = m["app"].strip()
        return Said("app", "" if name.casefold() in ("app", "application", "window") else name)
    return None
