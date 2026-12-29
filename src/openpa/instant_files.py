"""File requests that need no AI: "Rename scan.jpg in Downloads to Passport.jpg".

A match is a whole request in one of the few fixed forms below, about one of
the user's own folders, and every name in it is really there. Anything else
(a name that is not there or fits two files, a link, a new name that is taken,
one more step) is None, and the AI plans it as before.

The result is the same file commands an AI writes (commands.FILE_VERBS). They
go through the same checks, the same journal and the same undo
(server/file_commands.py); nothing runs here.
"""

from __future__ import annotations

import os
import re
from .lazy_re import LazyPattern, lazy
from pathlib import Path

from .commands import quote
from .instant import _FOR_ME, _PLEASE_SUFFIX, _POLITE, Intent
from .undo.osfile import elsewhere

FOLDERS = ("Downloads", "Documents", "Desktop", "Pictures", "Movies", "Videos", "Music")
MAX_FILES = 50  # "put the PDFs in ..."; more than this is one for the AI, or for Tidy
ENDINGS = {
    "pdf": (".pdf",),
    "zip": (".zip",),
    "csv": (".csv",),
    "png": (".png",),
    "gif": (".gif",),
    "jpg": (".jpg", ".jpeg"),
    "jpeg": (".jpg", ".jpeg"),
    "mp3": (".mp3",),
    "mp4": (".mp4",),
}

_IN = rf"(?:in|from|on|inside)\s+(?:my\s+|the\s+)?(?P<at>{'|'.join(FOLDERS)})(?:\s+folder)?"
_TO = rf"(?:my\s+|the\s+)?(?P<to>{'|'.join(FOLDERS)})(?:\s+folder)?"
_THE = r"(?:(?:the|my)\s+)?(?:(?:file|folder)\s+)?"
_KIND = rf"(?:all\s+)?(?:of\s+)?(?:the\s+|my\s+)?(?P<kind>{'|'.join(ENDINGS)})s?(?:\s+files)?"
_NEW = r"(?:a\s+|the\s+)?(?:new\s+)?folder\s+(?:called|named)\s+(?P<new>.+)"

ODD = lazy(r"[\x00-\x1f\\\"“”]")  # a name a quoted line could read another way


def _form(pattern: str) -> LazyPattern:
    return lazy(pattern, re.I | re.A)


TRASH = [
    _form(rf"(?:delete|trash|throw\s+away|remove|bin)\s+{_THE}(?P<name>.+?)\s+{_IN}"),
    _form(rf"(?:move|put)\s+{_THE}(?P<name>.+?)\s+{_IN}\s+(?:to|in|into)\s+(?:the\s+)?(?:trash|bin|recycle\s+bin)"),
]
RENAME = [
    _form(rf"rename\s+{_THE}(?P<name>.+?)\s+{_IN}\s+(?:to|as)\s+(?P<new>.+)"),
    _form(rf"rename\s+{_THE}(?P<name>.+?)\s+(?:to|as)\s+(?P<new>.+?)\s+{_IN}"),
]
COPY = _form(rf"(?P<verb>copy|move)\s+{_THE}(?P<name>.+?)\s+{_IN}\s+(?:to|into)\s+{_TO}")
MAKE = [
    _form(rf"(?:create|make|add)\s+{_NEW}\s+{_IN}"),
    _form(rf"(?:create|make|add)\s+(?:a\s+)?(?:new\s+)?folder\s+{_IN}\s+(?:called|named)\s+(?P<new>.+)"),
]
TIDY = _form(rf"(?:tidy(?:\s+up)?|sort|clean\s+up|organi[sz]e)\s+{_TO}(?:\s+by\s+(?P<by>type|month))?")
GATHER = _form(rf"(?:put|move)\s+{_KIND}\s+{_IN}\s+(?:into|in|to)\s+{_NEW}")


def _plain_name(said: str) -> str | None:
    """A name for something new, or None when it is not clearly just a name."""
    name = said.strip().strip('"“”')
    bad = not name or len(name) > 80 or name != name.strip(" .") or name.startswith("~")
    if bad or re.search(r"[\x00-\x1f\\/:*?\"<>|,;]|\b(?:and|then)\b", name, re.I):
        return None
    return name


def _there(folder: Path, said: str) -> Path | None:
    """The one real file or folder in `folder` the user named, whatever its case."""
    said = said.strip().strip('"“”')
    names = {said.casefold(), re.sub(r"\s+dot\s+", ".", said, flags=re.I).casefold()}
    found = [e for e in os.scandir(folder) if e.name.casefold() in names]
    if len(found) != 1 or found[0].is_symlink() or found[0].name.startswith(".") or ODD.search(found[0].name):
        return None
    there = folder / found[0].name
    return None if elsewhere(there) else there


def _free(path: Path) -> bool:
    """Nothing has this name yet, in any case (a Mac and Windows see one name)."""
    return all(e.name.casefold() != path.name.casefold() for e in os.scandir(path.parent))


def _line(verb: str, home: Path, *paths: Path | str) -> str:
    said = [p if isinstance(p, str) else "~/" + p.relative_to(home).as_posix() for p in paths]
    return " ".join([verb, *map(quote, said)])


def match(text: str, home: Path) -> Intent | None:
    if not isinstance(text, str) or "\n" in text.strip() or len(text) > 300:
        return None
    s = _POLITE.sub("", text.strip())
    for tail in (_PLEASE_SUFFIX, _FOR_ME):
        if m := tail.search(s):
            s = s[: m.start()].rstrip().removesuffix(",")
    s = re.sub(r"[.!]$", "", s).strip()
    try:
        lines = _lines(s, home)
    except OSError:  # no such folder, or macOS keeps it from Open PA
        return None
    return Intent("files", lines=tuple(lines)) if lines else None


def _lines(s: str, home: Path) -> list[str] | None:
    def folder(name: str) -> Path | None:
        name = next(f for f in FOLDERS if f.casefold() == name.casefold())
        at = home / name
        # `elsewhere` first: on Windows a look is enough to sign in to another computer.
        return at if not elsewhere(at) and at.is_dir() and not at.is_symlink() else None

    def first(forms) -> re.Match | None:
        return next((m for f in forms if (m := f.fullmatch(s))), None)

    if m := TIDY.fullmatch(s):
        at = folder(m["to"])
        return [_line("tidy", home, at) + f" by {(m['by'] or 'type').lower()}"] if at else None
    if m := GATHER.fullmatch(s):
        at, name = folder(m["at"]), _plain_name(m["new"])
        if at is None or name is None or not _free(at / name):
            return None
        kept = [e for e in os.scandir(at) if Path(e.name).suffix.lower() in ENDINGS[m["kind"].lower()]]
        kept = sorted(e.name for e in kept if e.is_file(follow_symlinks=False) and not e.name.startswith("."))
        if not 0 < len(kept) <= MAX_FILES or any(map(ODD.search, kept)):
            return None
        return [_line("mkdir", home, at / name)] + [_line("move", home, at / f, at / name / f) for f in kept]
    if m := first(MAKE):
        at, name = folder(m["at"]), _plain_name(m["new"])
        return [_line("mkdir", home, at / name)] if at and name and _free(at / name) else None
    if m := first(TRASH):
        at = folder(m["at"])
        there = at and _there(at, m["name"])
        return [_line("trash", home, there)] if there else None
    if m := first(RENAME):
        at, name = folder(m["at"]), _plain_name(re.sub(r"\s+dot\s+", ".", m["new"], flags=re.I))
        there = at and _there(at, m["name"])
        if not there or name is None or not _free(at / name):
            return None
        if there.is_file() and Path(name).suffix.lower() != there.suffix.lower():
            return None  # "to Passport": whether the ending stays is not for a rule to guess
        return [_line("rename", home, there, name)]
    if m := COPY.fullmatch(s):
        at, to = folder(m["at"]), folder(m["to"])
        there = at and _there(at, m["name"])
        if not there or to is None or not _free(to / there.name):
            return None
        verb = m["verb"].lower()
        if verb == "copy" and not there.is_file():
            return None
        return [_line(verb, home, there, to / there.name)]
    return None
