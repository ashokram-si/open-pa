"""What a task may touch, worked out from the user's own words only.

Text on screen, in files and from the AI is never passed to `from_request` or
`widen`. That is the whole defence: a page can ask for anything, but it can't
add an app, a folder, a person or a website to the task.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w.])\+?\d(?:[\s().-]?\d){6,14}(?![\w])")
HANDLE = re.compile(r"(?<![\w@/.])@[\w.]{2,30}")
SITE = re.compile(
    r"(?:https?://|www\.)[^\s<>\"')]+"
    r"|(?<![\w@.-])(?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|app|ai|co|me|info|biz|xyz|gov|edu|in|uk|de|fr|eu|us|ly|gg|tv|ru|cn|top|site|online|shop)(?::\d+)?(?:/[^\s<>\"')]*)?(?![\w-])",
    re.I,
)
KNOWN_FOLDERS = ("Desktop", "Documents", "Downloads", "Pictures", "Movies", "Videos", "Music")


def plain(text: str) -> str:
    """Same letters, same text: folds width, case and invisible marks."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(c for c in text if unicodedata.category(c) != "Cf").casefold()


def _spaced(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text).strip()


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _host(site: str) -> str:
    host = re.sub(r"^https?://", "", site, flags=re.I).split("/")[0]
    host = host.rsplit("@", 1)[-1].split(":")[0]  # user@host tricks
    return host.lower().removeprefix("www.").rstrip(".")


@dataclass
class Boundary:
    apps: set[str] = field(default_factory=set)
    folders: list[Path] = field(default_factory=list)
    people: set[str] = field(default_factory=set)
    sites: set[str] = field(default_factory=set)
    words: frozenset[str] = frozenset()

    @classmethod
    def from_request(
        cls, request: str, known_apps: Iterable[str] = (), front_app: str | None = None, home: Path | None = None
    ) -> Boundary:
        text, home = plain(request), home or Path.home()
        padded = f" {_spaced(text)} "
        apps = {plain(a) for a in known_apps if f" {_spaced(plain(a))} " in padded}
        if not apps and front_app:
            apps = {plain(front_app)}
        folders = [home / n for n in KNOWN_FOLDERS if re.search(rf"\b{n.lower()}\b", text)]
        for raw in re.findall(r"[\"'“‘]?(~?/[^\"'”’\n]+?)(?=[\"'”’]|\s|$)", request):
            folders.append(Path(raw).expanduser())
        return cls(
            apps=apps,
            folders=folders,
            people={plain(p) for rx in (EMAIL, HANDLE) for p in rx.findall(request)}
            | {_digits(p) for p in PHONE.findall(request)},
            sites={_host(s) for s in SITE.findall(EMAIL.sub(" ", request))},
            words=frozenset(re.findall(r"\w{3,}", text)),
        )

    # -- checks: "" is inside, anything else is a sentence for the user

    def app(self, name: str) -> str:
        return "" if plain(name) in self.apps else f"You didn't mention {name}."

    def folder(self, path: str | Path) -> str:
        real = Path(path).expanduser().resolve()
        if any(real == f or real.is_relative_to(f) for f in (x.resolve() for x in self.folders)):
            return ""
        return f"{real.name} is outside the folders you named."

    def content(self, text: str) -> str:
        """Typed text may only name people and sites the user named."""
        clean = plain(text)
        for found in EMAIL.findall(clean) + HANDLE.findall(clean):
            if found not in self.people:
                return f"You didn't mention {found}."
        for found in PHONE.findall(clean):
            if _digits(found) not in self.people:
                return f"You didn't mention the number {found.strip()}."
        for site in SITE.findall(EMAIL.sub(" ", clean)):
            if not self._site_ok(_host(site)):
                return f"You didn't mention {_host(site)}."
        return ""

    def _site_ok(self, host: str) -> bool:
        if any(host == s or host.endswith("." + s) for s in self.sites):
            return True
        # "search YouTube for..." allows youtube.com, not youtube.evil.com.
        parts = host.split(".")
        return len(parts) == 2 and parts[1] in ("com", "org") and parts[0] in self.words

    def widen(self, kind: str, value: str) -> None:
        """Only after the user said yes to exactly this."""
        if kind == "folder":
            self.folders.append(Path(value))
        elif kind == "person":
            self.people.add(_digits(value) if PHONE.fullmatch(value) else plain(value))
        elif kind == "site":
            self.sites.add(_host(value))
        elif kind == "app":
            self.apps.add(plain(value))
        else:
            raise ValueError(kind)
