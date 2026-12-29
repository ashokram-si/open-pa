"""A sentence for the user that also names itself.

It is the English text, everywhere: in the journal, the logs and what the AI
reads. An app may show it in the user's language instead, from its locale file
(clients/app/locales), by its key and the values of its blanks. It shows the
English text when it does not know the key.
"""

from __future__ import annotations

from typing import Any


class Said(str):
    key: str
    blanks: dict[str, str]


def said(key: str, english: str, **blanks: Any) -> Said:
    """`english` is the text of `key` in en.json; a test compares the two.
    A name in a blank is never read as a sentence with blanks of its own."""
    kept = {k: str(v) for k, v in blanks.items()}
    out = Said(english.format(**kept) if kept else english)
    out.key, out.blanks = key, kept
    return out


def say(text: str) -> dict[str, Any] | None:
    """How an app says it in another language (protocol `Said`)."""
    return {"key": text.key, "with": text.blanks} if isinstance(text, Said) else None


def part(text: str) -> dict[str, Any]:
    """One sentence of a question (protocol `SaidPart`)."""
    how = say(text)
    return {"text": str(text).rstrip("."), **({"say": how} if how else {})}
