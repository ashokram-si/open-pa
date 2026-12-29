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
from urllib.parse import unquote_plus

from ..open_sites import SITES
from ..tlds import TLDS
from .osfile import elsewhere
from .said import said

EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w.])\+?\d(?:[\s().-]?\d){6,14}(?![\w])")
HANDLE = re.compile(r"(?<![\w@/.])@(?!\d)[\w.]{2,30}")
DATE = re.compile(
    r"(?<!\d)(?:\d{4}([-/.])\d{1,2}\1\d{1,2}|\d{1,2}([-/.])\d{1,2}\2\d{2,4})(?!\d)|(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)"
)
SITE = re.compile(
    r"(?:https?://|www\.)[^\s<>\"')]+"
    r"|(?<![\w@.-])(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?(?:[/?#\\][^\s<>\"')]*)?(?![\w.])"
    r"|(?<![\w@.-])(?:[\w-]+\.)+(?:xn--[\w-]+|[^\W\d_]{2,63})(?::\d+)?(?:[/?#\\][^\s<>\"')]*)?(?![\w-])",
    re.I,
)
# \\server\share, also with a variable Windows fills in (\\%USERNAME%.x\y).
NETWORK_NAME = re.compile(r"(?<![\w:\\])\\\\(?:[?.]\\UNC\\)?([\w.$()-]{2,}|[\w.$()-]*%[\w.$()%-]+)(?=[\\@]|\s*$)", re.I)
# Names people say for an app in place of its full name.
MAKERS = ("google ", "microsoft ", "adobe ", "apple ", "mozilla ")
APP_WORDS = {
    "browser": ("safari", "google chrome", "chrome", "firefox", "microsoft edge", "arc", "brave browser"),
    "website": ("safari", "google chrome", "chrome", "firefox", "microsoft edge", "arc", "brave browser"),
    "email": ("mail", "microsoft outlook", "outlook"),
    "vs code": ("visual studio code", "code"),
    "vscode": ("visual studio code", "code"),
    "folder": ("finder", "file explorer"),
    "files": ("finder", "file explorer"),
    "settings": ("system settings", "system preferences"),
}
# Asking for one of these is asking for the settings app. Two words at least,
# or a word that means nothing else.
SETTING = re.compile(
    r" (?:(?:dark|light|low power|airplane|flight) mode|bluetooth|wi ?fi|wallpaper|screen ?saver|night (?:shift|light)|"
    r"do not disturb|(?:text|font|cursor|pointer) size|(?:mouse|pointer|trackpad) speed|screen (?:resolution|brightness)|"
    r"natural scrolling) "
)
SEARCH_WORDS = {"search", "find", "look", "google", "online", "web", "website", "internet"}
SEARCH_SITES = {"google.com", "bing.com", "duckduckgo.com"}
# Endings that are far more often a file than a website, unless a path follows.
FILE_ENDINGS = {"py", "md", "rs", "sh", "pl", "ps", "zip", "mov", "cc", "so"}
KNOWN_FOLDERS = ("Desktop", "Documents", "Downloads", "Pictures", "Movies", "Videos", "Music")


def plain(text: str) -> str:
    """Same letters, same text: folds width, case and invisible marks."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub("[\u3002\uff61]", ".", text)  # browsers read these as a dot
    return "".join(c for c in text if unicodedata.category(c) != "Cf").casefold()


def _spaced(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text).strip()


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _phones(text: str) -> list[str]:
    """Phone numbers, not every long number: dates, times, prices and columns
    of figures are ordinary text."""
    found = []
    for raw in PHONE.findall(DATE.sub(" | ", text)):
        digits, groups = _digits(raw), re.findall(r"\d+", raw)
        if raw.startswith("+") or "(" in raw:
            found.append(raw)
        elif len(groups) == 1:
            if len(digits) in (10, 11, 12):
                found.append(raw)
        elif len(groups) == 2 and "." in raw:
            pass  # a decimal number
        elif len({len(g) for g in groups}) > 1 or [len(g) for g in groups] == [5, 5]:
            # 555 010 9999 or 98765 43210, never 2023 2024 2025. 1 000 000 and
            # 25.000.000 are one number written in threes.
            if not all(len(g) == 3 for g in groups[1:]) and len(digits) >= 7:
                found.append(raw)
    return found


def _host(site: str) -> str:
    # The host ends at the first of these, also when an @ or another name follows.
    host = re.split(r"[/?#\\]", re.sub(r"^https?://", "", site, flags=re.I))[0]
    host = host.rsplit("@", 1)[-1].split(":")[0]  # user@host tricks
    return host.lower().removeprefix("www.").rstrip(".")


def where(link: str) -> str:
    """The website of an address, without what may be written before its name."""
    return ".".join(_host(link).split(".")[-2:])


def sites(text: str) -> list[str]:
    """Every website or address on the internet named in `text`."""
    return [_host(link) for link in links(text)]


def links(text: str) -> list[str]:
    """The same, each with what follows it."""
    out = NETWORK_NAME.findall(text)
    text = NETWORK_NAME.sub(" ", text)
    for found in SITE.findall(EMAIL.sub(" ", text)):
        host = _host(found)
        end = host.rsplit(".", 1)[-1]
        named = re.match(r"https?://|www\.", found, re.I) or end.isdigit() or end.startswith("xn--")
        if named or (end in TLDS and (end not in FILE_ENDINGS or "/" in found)) or not end.isascii():
            out.append(found)
    return out


@dataclass
class Boundary:
    apps: set[str] = field(default_factory=set)
    folders: list[Path] = field(default_factory=list)
    people: set[str] = field(default_factory=set)
    sites: set[str] = field(default_factory=set)
    words: frozenset[str] = frozenset()
    said: str = ""  # the request with only its words, to look an app name up in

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
        start = r"(?:~?/|[A-Za-z]:\\)"
        quoted = rf"[\"“]({start}[^\"”\n]+)[\"”]|(?<!\w)['‘]({start}[^'’\n]+)['’](?!\w)"
        for a, b in re.findall(quoted, request):
            folders.append(Path(a or b).expanduser())  # a quoted path may have spaces
        for raw in re.findall(rf"(?<![\w./~:]){start}[^\"'”’\s]+", re.sub(quoted, " ", request)):
            folders.append(Path(raw.rstrip(".,;:!?")).expanduser())
        return cls(
            apps=apps,
            folders=folders,
            people={plain(p) for rx in (EMAIL, HANDLE) for p in rx.findall(text)}
            | {_digits(p) for p in PHONE.findall(request)},
            sites=set(sites(text)),
            words=frozenset(re.findall(r"\w{3,}", text)),
            said=padded,
        )

    # -- checks: "" is inside, anything else is a sentence for the user

    def app(self, name: str) -> str:
        wanted = plain(name).removesuffix(".app").strip()
        if wanted in self.apps or self._said(wanted):
            return ""
        return said("ask.not_named", "You didn't mention {name}.", name=name)

    def _said(self, app: str) -> bool:
        short = next((app[len(m) :] for m in MAKERS if app.startswith(m)), app)
        if app in ("settings", *APP_WORDS["settings"]) and SETTING.search(self.said):
            return True
        words = [w for w, apps in APP_WORDS.items() if app in apps]
        return any(f" {_spaced(w)} " in self.said for w in (app, short, *words) if _spaced(w))

    def folder(self, path: str | Path) -> str:
        if elsewhere(path):
            return said("ask.elsewhere", "{name} is on another computer.", name=Path(path).name)
        real = Path(path).expanduser().resolve()
        if any(real == f or real.is_relative_to(f) for f in (x.resolve() for x in self.folders if not elsewhere(x))):
            return ""
        return said("ask.outside", "{name} is outside the folders you named.", name=real.name)

    def content(self, text: str) -> str:
        """Typed text may only name people and sites the user named."""
        found = self.news(text)
        return found[0][2] if found else ""

    def news(self, text: str) -> list[tuple[str, str, str]]:
        """Everything in the text the user did not name, as (kind, value,
        sentence). `widen(kind, value)` takes each after the user's yes."""
        clean, out = plain(text), {}
        for found in EMAIL.findall(clean) + HANDLE.findall(clean):
            if found not in self.people:
                out[found] = ("person", found, said("ask.not_named", "You didn't mention {name}.", name=found))
        for found in _phones(clean):
            if _digits(found) not in self.people:
                found = found.strip()
                out[_digits(found)] = (
                    "person",
                    found,
                    said("ask.number", "You didn't mention the number {name}.", name=found),
                )
        for link in links(clean):
            host = _host(link)
            if not self._site_ok(host):
                out[host] = ("site", host, said("ask.not_named", "You didn't mention {name}.", name=host))
            elif self._carries(link, host):
                out[link] = (
                    "sent",
                    link,
                    said("ask.sends", "This address sends {name} something you didn't mention.", name=host),
                )
        return list(out.values())

    def _carries(self, link: str, host: str) -> bool:
        """Does the address hold words the user didn't say? Opening it tells
        the website all of it, and a page can ask for text from the screen."""
        rest = re.sub(r"^https?://", "", link, flags=re.I)
        rest = rest[len(re.split(r"[/?#\\]", rest)[0]) :]
        if host in SEARCH_SITES or any(host == _host(url) for url in SITES.values()):
            # A search says more than the user did, and its site is no
            # stranger. An address inside the address may lead to one.
            return any(not self._site_ok(_host(x)) for x in re.findall(r"https?://\S+", unquote_plus(rest), re.I))
        path, sent = re.match(r"([^?#]*)[?#]?(.*)", rest, re.S).groups()
        named = any(host == s or host.endswith("." + s) for s in self.sites)

        def new(text: str) -> list[str]:
            words = _spaced(plain(unquote_plus(text))).split()
            return [w for w in words if len(w) > 2 and f" {w} " not in self.said]

        if not named:  # only a word of the request looks like this website
            return bool(new(path) or new(sent))
        sub = host.removesuffix(max((s for s in self.sites if host.endswith(s)), key=len))
        values = " ".join(p.partition("=")[2] or p for p in re.split(r"[&;]", sent))
        # A page of a site has a name; a long number or an escaped sign in it is data.
        odd = [w for w in new(path + " " + sub) if re.search(r"\d{4}", w) and not re.fullmatch(r"(?:19|20)\d\d", w)]
        return bool(new(values) or odd or "%" in path)

    def _site_ok(self, host: str) -> bool:
        if any(host == s or host.endswith("." + s) for s in self.sites):
            return True
        if host in SEARCH_SITES and self.words & SEARCH_WORDS:
            return True  # "search for..." without saying where
        if any(host == _host(url) and f" {name} " in self.said for name, url in SITES.items()):
            return True  # "check my Gmail" is mail.google.com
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
        elif kind == "sent":
            pass  # a yes to sending this is for this address, once
        else:
            raise ValueError(kind)
