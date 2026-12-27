"""The product's name as people say it and as speech to text writes it.

"Open PA" is two words and its first is a command verb, so the name is read
before anything looks for a request: "Open PA, stop" is a stop, not an `open`.
Only the whole name counts: "open pages" and "open Pandora" are requests.
"""

from __future__ import annotations

import re

# Open PA, OpenPA, open-pa, Open P.A., open p a.
NAME = r"\bopen[\s-]?p(?:\.\s?a\b\.?|\s?a\b)"

_NAME = re.compile(NAME, re.I)


def one_word(text: str) -> str:
    """`text` with the name written as the single word `openpa`."""
    return _NAME.sub("openpa", text)
