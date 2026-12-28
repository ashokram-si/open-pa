"""Instant commands: a small English grammar matched before any model call.

    open <app or folder>       -> open "<name>"
    scroll up|down [N]         -> scroll X Y 0 DY   (N notches of 3 lines, default 3)
    scroll down a [full] page | page down | scroll up 2 pages | half a page
                               -> scroll X Y 0 DY   (a page is 85% of the frame height)
    next tab | previous tab    -> press control+tab | press control+shift+tab
    zoom in | zoom out         -> press cmd+= | press cmd+-   (ctrl on Windows and Linux)
    find | open the find bar | go back | go forward | reload | new tab | undo
    (and Spanish: buscar en esta página, atrás, adelante, recargar, nueva pestaña, deshacer)
                               -> press cmd+f | cmd+[ | cmd+] | cmd+r | cmd+t | cmd+z
                                  (ctrl+f, alt+left, alt+right, ctrl+r, ctrl+t, ctrl+z off macOS)
                                  all but undo only in a known browser (is_browser)
    volume up | turn the volume down | mute the sound
                               -> press volumeup (2 steps; a bit: 1, a lot: 5) | volumedown | mute | unmute
    pause the music | resume the music | next song | previous song
                               -> press playpause | nexttrack | previoustrack
    take a screenshot          -> press cmd+shift+3 (win+printscreen off macOS)
    press <key chord>          -> press <chord>
    click | double click | right click   -> at the pointer
    type <text>                -> type "<text>"
    again | a little more      -> within 15 s of a scroll: the same scroll
                                  (a little more: half of it)
    another page | one more page -> the same scroll again within 15 s, else one page down

A match becomes ordinary command lines. The session runs them through the
safety gate and its mode (dry-run, background, drive) exactly like lines a
model wrote. Anything else, including a phrase that only looks like one of
these ("open the settings and turn on dark mode", "type a reply to Anna"),
returns None and goes to the model as before. No model, network or key is
needed for a match.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

from .act.keys import parse_combo
from .platforms import resolve_platform
from .commands import MAX_TYPE_CHARS, quote
from .commands import MAX_OPEN_CHARS as MAX_LINK_CHARS
from .open_links import instant_link, link_error
from .wake import NAME

REPEAT_WINDOW_S = 15.0
LINE_PX = 40
NOTCH_PX = 120  # one scroll notch: 3 lines of 40 px in screenshot space
DEFAULT_NOTCHES = 3
MAX_NOTCHES = 30
MAX_OPEN_CHARS = 60
PAGE_FRACTION = 0.85  # a page: this much of the frame height, so a little context stays
MAX_PAGES = 10

# Words that make a phrase a task for the model rather than an instant command.
_TASKY = re.compile(
    r"\b(and|then|in|into|on|onto|to|with|for|from|at|about|after|before|until|so|that|which|if)\b|[,;:!?]", re.I
)
_ARTICLE = re.compile(r"^(a|an|the|my|some|this|that|new)\b", re.I)
_OPEN_NAME = re.compile(r"^[\w .'&+~/-]+$")
# Folder names the client resolves itself (OpenTarget.folders): "applications
# folder" means /Applications there, not ~/Applications.
_CLIENT_FOLDERS = frozenset(
    "home|home folder|desktop|documents|downloads|pictures|music|movies|public|applications".split("|")
)
_POLITE = re.compile(rf"^(?:please\s+|(?:hey\s+)?{NAME}[,\s]+|can you\s+|could you\s+)+", re.I)
# For trailing words (also app, folder and key below), match only the last
# separator and strip the rest. On a miss, \s+ retries at every space in a run.
_PLEASE_SUFFIX = re.compile(r"\splease[.!]*$", re.I)
_FOR_ME = re.compile(r"\sfor\s+me[.!]*$", re.I)  # not after "type": those are words to type
# With re.I alone a dotless i counts as an i, and other letters likewise.
_ASCII_I = re.I | re.A
_SCROLL = re.compile(
    r"^scroll\s+(up|down)(?:\s+(?:by\s+)?(\d{1,3})(?:\s+(?:times|notches|steps|(?P<lines>lines?)))?|\s+(a\s+(?:little\s+)?bit|a\s+little|a\s+lot|more))?$",
    _ASCII_I,
)
_NUM = {"a": 1, "one": 1, "1": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_PAGE_SCROLL = re.compile(
    r"^(?:scroll|go|move)\s+(up|down)\s+(?:by\s+)?"
    r"(?:(half)\s+(?:a\s+|of\s+a\s+)?|(a|one|two|three|four|five|\d{1,2})\s+(?:full\s+|whole\s+|entire\s+)?)"
    r"(?:page|screen)s?$",
    _ASCII_I,
)
_PAGE_KEY = re.compile(r"^page\s+(up|down)$", _ASCII_I)
_ANOTHER_PAGE = re.compile(
    r"^(?:another|one\s+more|next)\s+(?:full\s+)?(?:page|screen)$|^another(?:\s+one)?$", _ASCII_I
)
_TAB = re.compile(r"^(?:(?:go|switch)\s+to\s+)?(?:the\s+)?(next|previous|prev)\s+tab$", _ASCII_I)
_SWITCH = re.compile(r"^switch\s+to\s+(.+)$", re.I)
# "switch to <these>" is not an app: it stays with the model. Any other name
# no app or folder has goes to the planner too (Session.switch_fallback).
_NOT_AN_APP = frozenset(
    {"tab", "tabs", "window", "windows", "mode", "theme", "view", "account", "profile", "desktop", "space", "screen"}
    | {"page", "list", "grid", "column", "columns", "one", "other", "next", "previous", "last", "first"}
    | {"incognito", "fullscreen", "full", "split", "dark", "light", "english", "language", "keyboard", "layout"}
    | {"drive", "background", "guide", "private", "dry-run", "it", "this", "that", "them", "him", "her"}
)
_ZOOM = re.compile(r"^zoom\s+(in|out)$", _ASCII_I)
_CLICK = re.compile(r"^(?:(double|right)[\s-]+)?click(?:\s+(?:here|there|it|that))?$", _ASCII_I)
# Common app shortcuts, English and Spanish, by exact phrasing only: anything
# longer ("find Jev on this page", "go back to the inbox") goes to the model.
# Each is one key chord, so nothing is typed and no text field is involved.
_SHORTCUT_PHRASES = {
    "find": (
        r"find|find\s+(?:on|in)\s+(?:this\s+|the\s+)?page|(?:open|show)\s+(?:the\s+)?find(?:\s+bar)?"
        r"|search\s+(?:on\s+)?(?:this|the)\s+page"
        r"|abr[ea]\s+(?:la\s+)?barra\s+de\s+b[uú]squeda|buscar\s+en\s+(?:la|esta)\s+p[aá]gina"
    ),
    "back": r"(?:go\s+)?back|go\s+back\s+a\s+page|(?:ir\s+)?atr[aá]s|vuelve\s+atr[aá]s|volver(?:\s+atr[aá]s)?|regresar",
    "forward": r"go\s+forward|(?:ir\s+)?adelante|avanzar",  # a bare "forward" could mean an email
    "reload": (
        r"(?:reload|refresh)(?:\s+(?:the|this)\s+page)?"
        r"|(?:recarga|recargar|actualiza|actualizar)(?:\s+(?:la|esta)\s+p[aá]gina)?"
    ),
    "new_tab": r"(?:open\s+)?(?:a\s+)?new\s+tab|(?:abr[ea]\s+)?(?:una\s+)?nueva\s+pesta[nñ]a",
    "close_tab": r"close\s+(?:the|this|my|the\s+current|this\s+current)?\s*tab",
    "reopen_tab": r"(?:reopen|restore|bring\s+back)\s+(?:the|my|that)\s+(?:(?:last|closed|last\s+closed)\s+)?tab",
    "new_window": r"(?:open\s+)?(?:a\s+)?new\s+(?:browser\s+)?window",
    "copy": r"copy(?:\s+(?:that|this|it))?",
    "cut": r"cut(?:\s+(?:that|this|it))?",
    "paste": r"paste(?:\s+(?:that|this|it))?(?:\s+here)?",
    "select_all": r"select\s+(?:all|everything|all\s+of\s+it|all\s+the\s+text)",
    "save": r"save(?:\s+(?:this|it|(?:the|this|my)\s+(?:file|document)))?",
    "minimize": r"minimi[sz]e(?:\s+(?:the|this|my)\s+window|\s+(?:this|it))?",
    "hide": r"hide\s+(?:this|the)\s+app",
    "undo": r"undo(?:\s+(?:that|it|this))?|deshac(?:er|e)(?:\s+eso)?",
}
_SHORTCUT = re.compile(
    "^(?:" + "|".join(f"(?P<{name}>{rx})" for name, rx in _SHORTCUT_PHRASES.items()) + ")$", _ASCII_I
)
# These keys mean something else outside a browser: cmd+r is Run in Xcode and
# Reply in Mail, cmd+[ outdents in code editors, cmd+t opens the Fonts panel
# in Mail, cmd+f finds in the source, not on a page. They run locally only
# when the app input goes to is a known browser; anywhere else (or when the
# brain does not know the app) the phrase goes to the model. Undo is global.
# Keys that wait for no AI risk score when the user's words were exactly this
# (gate.own_keys). The keys themselves, so `press cmd+q` is not one.
OWN_WORDS = frozenset({"cut", "paste", "save", "minimize", "hide", "new_window", "close_tab"})
BROWSER_ONLY = frozenset({"find", "back", "forward", "reload", "new_tab", "close_tab", "reopen_tab", "new_window"})
# One key on a Mac. On Windows the keys depend on the window's state, so the AI looks first.
MAC_ONLY = frozenset({"minimize", "hide"})
# Ctrl+C stops a program in a terminal, and the others mean something else there too.
_TERMINAL = re.compile(r"terminal|iterm|powershell|console|cmd|kitty|alacritty|wezterm|ghostty|warp|mintty|putty|bash|ubuntu", re.I)  # fmt: skip
_TERMINAL_KEYS = frozenset({"copy", "cut", "paste", "select_all", "save"})
# Browser app names as the clients report them (macOS localizedName, the
# Windows and Linux target's name), lowercased, without ".exe".
_BROWSER_NAMES = frozenset(
    {
        "chrome",
        "msedge",
        "edge",
        "arc",
        "orion",
        "zen",
        "zen browser",
        "duckduckgo",
        "librewolf",
        "tor browser",
        "mullvad browser",
        "waterfox",
        "floorp",
        "vivaldi",
        "sigmaos",
        "dia",
        "comet",
        "thorium",
        "yandex",
        "whale",
        "naver whale",
        "epiphany",
        "gnome web",
        "konqueror",
    }
)
# Families with channels and editions: "Google Chrome Canary", "Firefox
# Developer Edition", "Safari Technology Preview", "Microsoft Edge Beta".
_BROWSER_FAMILY = re.compile(
    r"^(?:google\s+chrome|chromium|microsoft\s+edge|mozilla\s+firefox|firefox|safari|brave(?:\s+browser)?|opera)"
    r"(?:\s.*)?$"
)


def is_browser(app: str | None) -> bool:
    """True when `app` (a reported or target app name) is a known web browser."""
    if not isinstance(app, str):
        return False
    name = re.sub(r"\.exe$", "", app.strip().lower()).strip()
    return name in _BROWSER_NAMES or bool(_BROWSER_FAMILY.match(name))


def _shortcut_keys(name: str, platform: str | None) -> tuple[str, ...]:
    mac = resolve_platform(platform) == "macos"
    if name == "back":
        return ("cmd", "[") if mac else ("alt", "left")
    if name == "forward":
        return ("cmd", "]") if mac else ("alt", "right")
    if name == "reopen_tab":
        return ("cmd" if mac else "control", "shift", "t")
    if name in MAC_ONLY:
        return ("cmd", {"minimize": "m", "hide": "h"}[name])
    key = {
        "find": "f", "reload": "r", "new_tab": "t", "undo": "z", "close_tab": "w", "new_window": "n",
        "copy": "c", "cut": "x", "paste": "v", "select_all": "a", "save": "s",
    }[name]  # fmt: skip
    return ("cmd" if mac else "control", key)


_REPEAT = re.compile(
    r"^(?:(again|once\s+more|one\s+more\s+time|keep\s+going|keep\s+scrolling|scroll\s+more|more)"
    r"|((?:a\s+)?(?:little|tiny|bit|wee)(?:\s+bit)?\s+more))$",
    re.I,
)


# Volume, music and a picture of the screen, by exact phrasing only. A bare
# "mute", "pause" or "play", "turn it up" and "mute the call" stay with the AI:
# they may mean a microphone, a download or the lights.
_THE_SOUND = r"(?:the\s+|my\s+)?(?:volume|sound)"
_VOLUME = re.compile(
    rf"^(?:volume\s+(up|down)|turn\s+(up|down)\s+{_THE_SOUND}|turn\s+{_THE_SOUND}\s+(up|down)"
    rf"|(raise|increase|lower|decrease|reduce)\s+{_THE_SOUND}|make\s+it\s+(louder|quieter))"
    r"(?:\s+(a\s+(?:little\s+)?bit|a\s+little|a\s+lot))?$",
    _ASCII_I,
)
_MUTE = re.compile(r"^(un)?mute\s+(?:the\s+|my\s+)?(?:sound|volume|computer|speakers?)$", _ASCII_I)
_TUNE = r"(?:the\s+|this\s+)?(?:music|song|track|video|podcast)"
_MEDIA = re.compile(
    rf"^(?:(?P<playpause>(?:pause|resume|unpause)\s+{_TUNE}|play\s*/\s*pause)"
    r"|(?P<nexttrack>(?:play\s+)?(?:the\s+)?next\s+(?:song|track)|skip\s+(?:this\s+|the\s+)?(?:song|track))"
    r"|(?P<previoustrack>(?:play\s+|go\s+back\s+to\s+)?(?:the\s+)?previous\s+(?:song|track)))$",
    _ASCII_I,
)
_SCREENSHOT = re.compile(
    r"^(?:(?:take|make)\s+(?:a\s+)?)?screen\s?shot(?:\s+of\s+(?:the|my)\s+(?:whole\s+|entire\s+)?screen)?$", _ASCII_I
)
_LOUDER = {"up", "raise", "increase", "louder"}
_STEPS = {"a lot": 5, "": 2}  # presses of the volume key; anything else asks for a bit: 1
# "launch Safari": names as they are written, so "launch the campaign" is not one.
_LAUNCH = re.compile(r"^[Ll]aunch\s+([A-Z][\w.]*(?:\s[A-Z][\w.]*){0,2})$")
# "start the calculator app": only with the word app, so "start the timer" and
# "run the tests" are not one (OPA-ai-69).
_START = re.compile(r"^(?:launch|start|run)\s+((?:the\s+|my\s+)?[\w .&+-]+?\s(?:app|application))$", re.I)
# "open my resume", "open the last file": a thing to look for, never an app or folder.
_A_THING = re.compile(
    r"^(?:last|latest|newest|recent|next|previous|first|same|other)\b"
    r"|\b(?:file|document|screenshot|picture|photo|image|email|mail from|message|attachment|link|pdf|resume|receipt|"
    r"invoice|letter|report|presentation|spreadsheet)$",
    re.I,
)


class InstantError(ValueError):
    """A matched command that cannot run here; the message is for the user."""


@dataclass(frozen=True)
class Intent:
    kind: str  # open | scroll | press | click | type | repeat
    text: str = ""  # open: the name; type: the text
    keys: tuple[str, ...] = ()
    dx: int = 0
    dy: int = 0
    button: str = "left"
    count: int = 1  # click: 2 is a double click; press: this many times
    scale: float = 1.0  # repeat: 1 = again, 0.5 = a little more
    pages: float = 0.0  # scroll: signed pages (down > 0); plan() turns it into pixels of the frame
    lines: tuple[str, ...] = ()  # files: the file commands to run (instant_files.py)
    at: float = 0.0  # reminder: when it rings, seconds since 1970 (instant_reminders.py)
    gone: bool = False  # watch: until the words are gone; `at` is then how many seconds (instant_watch.py)
    own: bool = False  # press: OWN_WORDS; open: a search the user asked for
    switch: bool = False  # open: said as "switch to <name>" (a name no app has goes to the planner)


def _quoted(s: str) -> str | None:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'“":
        return s[1:-1]
    if len(s) >= 2 and s[0] + s[-1] in ("“”", "‘’", '“"', "‘'"):  # match() writes some of them plain
        return s[1:-1]
    return None


_GO_TO = re.compile(r"(?:go\s+to|visit|take\s+me\s+to)\s+(?:the\s+)?(\S+?)(?:\s+(?:website|site))?", re.I)
_SEARCH = re.compile(
    r"(?:search\s+(?P<a>google|youtube)\s+for|(?P<b>google)(?:\s+for)?)\s+(?P<q>\S.*)"
    r"|(?:search\s+(?:for\s+)?|look\s+up\s+|find\s+)(?P<q2>\S.*?)\s+on\s+(?P<c>google|youtube)",
    re.I,
)
_SEARCH_AT = {"google": "https://www.google.com/search?q=", "youtube": "https://www.youtube.com/results?search_query="}
# Google's other products ("google docs"), words that point at the screen, and
# anything that goes on with a second step: the AI reads those.
_NO_SEARCH = re.compile(
    r"^(?:chrome|docs?|drive|maps?|calendar|meet|photos?|sheets?|slides?|translate|earth|play|keep|home|search|accounts?|mail"
    r"|news|pixel|classroom|forms?|pay|wallet|lens|gemini|analytics|ads|cloud|workspace|voice|chat|scholar|fonts?"
    r"|assistant|store|tasks|contacts|results?)\b"
    r"|\b(?:this|these|that|those|it|them|him|her|selected|selection|screen|clipboard|here|and|then|or)\b|[,;\n]",
    re.I,
)


def _web(request: str) -> str | None:
    """The page for "go to example.com", "google lofi" or "search YouTube for
    lofi", or None. Only a search engine the user named gets the words."""
    if m := _GO_TO.fullmatch(request.rstrip(" .!")):
        link = instant_link(m[1])
        return link if link and link.startswith("https://") else None
    m = _SEARCH.fullmatch(request.rstrip(" .!"))
    if m is None:
        return None
    words = (m["q"] or m["q2"]).strip()
    if len(words) > 200 or not words.isprintable() or _NO_SEARCH.search(words):
        return None
    return _SEARCH_AT[(m["a"] or m["b"] or m["c"]).lower()] + quote_plus(words)


def _open_name(rest: str) -> str | None:
    """The app or folder name in `open <rest>` or `switch to <rest>`, or None
    when it reads like a task, a link or something that is not a name."""
    name = re.sub(r"^(the|my)\s+", "", rest, flags=re.I).strip()
    name = re.sub(r"\s(app|application)$", "", name, flags=re.I).strip()
    name = re.sub(r"\sfolder$", "", name, flags=re.I).strip()
    if (
        not name
        or len(name) > MAX_OPEN_CHARS
        or len(name.split()) > 4
        or not _OPEN_NAME.match(name)
        or _ARTICLE.match(name)
        or _TASKY.search(name)
        or _A_THING.search(name)
        or name.lower() in {"tab", "window", "it", "this", "that", "up", "a new tab", "new tab"}
    ):
        return None
    return name


def _home_folder(home: Path, name: str) -> str | None:
    """The folder in `home` that `name` says, in its own spelling, or None.

    One visible name only (no separator, no ".."), and never a link that
    leads out of the home folder."""
    if "/" in name or "\\" in name or ".." in name or name.startswith((".", "~")):
        return None
    if name.casefold() in _CLIENT_FOLDERS:
        return None
    try:
        root = home.resolve()
        # The exact spelling first: a disk may hold both "Projects" and "projects".
        for entry in sorted(home.iterdir(), key=lambda p: (p.name != name, p.name)):
            if entry.name.casefold() == name.casefold() and entry.is_dir() and entry.resolve().is_relative_to(root):
                return entry.name
    except OSError:
        return None
    return None


def match(
    text: str,
    *,
    last_scroll: tuple[float, int, int] | None = None,
    now: float | None = None,
    platform: str | None = None,
    app: str | None = None,
    home: Path | None = None,
) -> Intent | None:
    """The instant command `text` asks for, or None (send it to the model).

    `last_scroll` is (time, dx, dy) of the last scroll that ran in this
    session; "again" and "a little more" match only within 15 s of it.
    `platform` (session.create; None: the brain's own OS): zoom uses ctrl off macOS.
    `app` is the app input goes to (the target app, else the frontmost app
    the client reports; None: unknown). Find, back, forward, reload and new
    tab match only when it is a known browser (BROWSER_ONLY).
    `home` is the user's home folder on a Mac (None: not known): "open my
    Projects folder" then opens ~/Projects when that folder exists.
    """
    if not isinstance(text, str) or "\n" in text.strip() or len(text) > MAX_TYPE_CHARS + 16:
        return None
    # Do this before stripping sentence punctuation: a final dot or ! may
    # belong to the address. Keep multi-part requests on the planner path.
    request = _POLITE.sub("", text.strip())
    if please := _PLEASE_SUFFIX.search(request):
        request = request[: please.start()].rstrip().removesuffix(",")
    if (mine := _FOR_ME.search(request)) and not re.match(r"type\b", request, re.I):
        request = request[: mine.start()].rstrip()
    if match_open := re.fullmatch(r"open\s+(.+)", request, re.I):
        rest = match_open[1]
        quoted = _quoted(rest)
        if quoted is not None or not any(c.isspace() for c in rest):
            link = instant_link(quoted or rest)
            # A dictated sentence ends in a full stop: "Open Amazon.com."
            # Retry an unquoted bare name without one trailing period, and
            # keep the result only when it is an https link to a host with a
            # real TLD. Quoted addresses and anything with a path, query or
            # fragment keep the period, which may belong to the address.
            # App names win: "Notes." and "Safari.app." are no host, so they
            # stay app names below. The retry runs before accepting a
            # scheme-like reading ("example.org:8443." reads as a scheme).
            if (
                quoted is None
                and rest.endswith(".")
                and not any(c in rest for c in "/#?")
                and (link is None or not link.startswith("https://"))
            ):
                retry = instant_link(rest[:-1])
                if retry is not None and retry.startswith("https://"):
                    link = retry
            if link:
                return Intent("open", text=link)
    if link := _web(request):
        return Intent("open", text=link, own=link.startswith(tuple(_SEARCH_AT.values())))
    s = request.replace("’", "'").rstrip(" .!").strip()
    if not s:
        return None
    low = re.sub(r"\s", " ", s.lower())  # the patterns take only plain spaces
    # Split the verb on any whitespace run, not just a literal space: pasted
    # or dictated text may carry a tab or nonbreaking space after the verb
    # ("press\tcmd+t"), which must not send the command to the model (#422).
    verb_match = re.match(r"^(\S+)(?:\s+(.*))?$", s, re.S)
    if verb_match is None:
        return None
    verb = verb_match.group(1).lower()
    rest = (verb_match.group(2) or "").strip()
    if verb == "hit" and rest and re.fullmatch(r"(?:the\s+)?(?:enter|return|escape|tab|space)(?:\s+key)?", rest, re.I):
        verb = "press"

    # Quoted words are text to act on, never a shortcut ("search 'undo'").
    if not any(q in s for q in "\"'“”‘«»"):
        # Dictation and some keyboards send decomposed accents ("atra" plus a
        # combining acute), which the phrases below never match. Normalise
        # only this copy: the text that gets typed must stay as it was sent.
        m = _SHORTCUT.match(unicodedata.normalize("NFC", low).lstrip("¡¿").strip())
        if m and m.lastgroup:
            if m.lastgroup in BROWSER_ONLY and not is_browser(app):
                # Not here, and not as anything else either: "open the find
                # bar" must not become `open "find bar"`.
                return None
            mac = resolve_platform(platform) == "macos"
            if m.lastgroup in MAC_ONLY and not mac:
                return None
            if m.lastgroup == "paste" and (app is None or _TERMINAL.search(app)):
                return None  # a line break in it runs a command there
            if m.lastgroup in _TERMINAL_KEYS and not mac and (app is None or _TERMINAL.search(app)):
                return None
            return Intent("press", keys=_shortcut_keys(m.lastgroup, platform), own=m.lastgroup in OWN_WORDS)

    if verb == "type" and rest:
        q = _quoted(rest)
        if q is not None:
            body = q
        else:
            # Unquoted: literal text only when it does not read like a task
            # ("type a reply to Anna" goes to the model; quote it to type it).
            body = rest
            if _ARTICLE.match(body) or _TASKY.search(body):
                return None
            # "type out hello world" is no request for the word "out".
            if re.match(r"out\b(?! of\b)", body, re.I):
                return None
        if not body or len(body) > MAX_TYPE_CHARS or "\n" in body or not body.isprintable():
            return None
        return Intent("type", text=body)

    if m := _LAUNCH.match(s):
        return Intent("open", text=m[1])
    if (m := _START.match(s)) and (name := _open_name(m[1])):
        if not {"app", "application", "the", "a", "an", "my", "new", "another"} & set(name.lower().split()):
            return Intent("open", text=name, switch=True)  # no such app: the AI reads the request

    if verb == "open" and rest:
        name = _open_name(rest)
        if not name:
            return None
        # "open my Projects folder": ~/Projects when that folder exists (open only, not switch).
        said = re.sub(r"^(the|my)\s+", "", rest, flags=re.I).strip()
        said = re.sub(r"\s(app|application)$", "", said, flags=re.I).strip()
        folder = re.search(r"\sfolder$", said, flags=re.I) is not None
        if folder and home is not None and (found := _home_folder(home, name)):
            return Intent("open", text="~/" + found)
        return Intent("open", text=name)

    # "switch to Safari": the app, as `open` (it opens the app or switches
    # to it). Tabs, windows, modes and the like go to the model.
    if (to := _SWITCH.match(s)) and not _TAB.match(low):
        name = _open_name(to[1])
        if name and "." not in name and "/" not in name and not set(name.lower().split()) & _NOT_AN_APP:
            return Intent("open", text=name, switch=True)
        return None

    if m := _VOLUME.match(low):
        way = next(g for g in m.groups()[:-1] if g)
        steps = _STEPS.get(re.sub(r"\s+", " ", m[len(m.groups())] or ""), 1)
        return Intent("press", keys=("volumeup" if way in _LOUDER else "volumedown",), count=steps)
    if m := _MUTE.match(low):
        return Intent("press", keys=("unmute" if m[1] else "mute",))
    if (m := _MEDIA.match(low)) and m.lastgroup:
        return Intent("press", keys=(m.lastgroup,))
    if _SCREENSHOT.match(low):
        mac = resolve_platform(platform) == "macos"
        return Intent("press", keys=("cmd", "shift", "3") if mac else ("cmd", "printscreen"))

    m = _SCROLL.match(low)
    if m:
        sign = 1 if m.group(1) == "down" else -1
        notches = DEFAULT_NOTCHES
        if m.group(2):
            notches = int(m.group(2))
            if not 1 <= notches <= MAX_NOTCHES:
                return None
            if m["lines"]:
                return Intent("scroll", dy=sign * notches * LINE_PX)
        elif m.group(4):
            word = m.group(4)
            notches = 8 if "lot" in word else DEFAULT_NOTCHES if word == "more" else 1
        return Intent("scroll", dy=sign * notches * NOTCH_PX)

    m = _PAGE_SCROLL.match(low)
    if m:
        sign = 1 if m.group(1) == "down" else -1
        if m.group(2):
            return Intent("scroll", pages=sign * 0.5)
        n = _NUM.get(m.group(3)) or int(m.group(3))
        if not 1 <= n <= MAX_PAGES:
            return None
        return Intent("scroll", pages=float(sign * n))

    m = _PAGE_KEY.match(low)
    if m:
        return Intent("scroll", pages=1.0 if m.group(1) == "down" else -1.0)

    if re.fullmatch(r"(?:the\s+)?previous\s+(?:page|screen)", low):
        return Intent("scroll", pages=-1.0)

    if _ANOTHER_PAGE.match(low):
        if last_scroll is not None and now is not None:
            t, dx, dy = last_scroll
            if 0 <= now - t <= REPEAT_WINDOW_S and (dx or dy):
                return Intent("repeat", dx=dx, dy=dy)
        if low.startswith("another") and "page" not in low and "screen" not in low:
            return None  # a bare "another" means nothing without a scroll just before
        return Intent("scroll", pages=1.0)

    m = _TAB.match(low)
    if m:
        keys = ("control", "tab") if m.group(1) == "next" else ("control", "shift", "tab")
        return Intent("press", keys=keys)

    m = _ZOOM.match(low)
    if m:
        shortcut = "cmd" if resolve_platform(platform) == "macos" else "control"  # ctrl on Windows and Linux
        return Intent("press", keys=(shortcut, "=") if m.group(1) == "in" else (shortcut, "-"))

    if verb == "press" and rest:
        chord = re.sub(r"^(the\s+)", "", rest, flags=re.I)
        chord = re.sub(r"\s(key|keys)$", "", chord, flags=re.I).strip()
        words = chord.replace("+", " ").split()
        if not words or len(words) > 5:
            return None
        combo = "+".join(words)
        if chord.endswith("++"):
            # The last + is the key itself. Word breaks count before it too:
            # "ctrl+f 4++" is not F4.
            if not all(part.strip() for part in chord[:-2].split("+")):
                return None
            combo += "++"
        keys = parse_combo(combo)
        if keys is None:
            return None
        return Intent("press", keys=tuple(keys))

    m = _CLICK.match(low)
    if m:
        modifier = m.group(1)
        if modifier == "double":
            return Intent("click", count=2)
        if modifier == "right":
            return Intent("click", button="right")
        return Intent("click")

    m = _REPEAT.match(low)
    if m and last_scroll is not None and now is not None:
        t, dx, dy = last_scroll
        if 0 <= now - t <= REPEAT_WINDOW_S and (dx or dy):
            return Intent("repeat", dx=dx, dy=dy, scale=0.5 if m.group(2) else 1.0)
    return None


def _scaled(v: int, k: float) -> int:
    """`v` times `k`, at least one 40 px line, same direction."""
    if not v:
        return 0
    return int(math.copysign(max(40, round(abs(v) * k)), v))


def plan(intent: Intent, width: int, height: int, pointer: tuple[int, int] | None = None) -> list[str]:
    """Command lines for `intent` on a frame of `width` x `height` pixels.

    `pointer` is the user's pointer in that frame's pixels, or None when it
    is unknown or outside the frame. Scrolls land at the pointer when known
    (the pointer then does not jump), else at the frame centre. A click
    needs the pointer.
    """
    if intent.kind == "files":
        return list(intent.lines)
    if width <= 0 or height <= 0:
        raise InstantError("no screen frame yet")
    if pointer is not None and not (0 <= pointer[0] < width and 0 <= pointer[1] < height):
        pointer = None
    x, y = pointer if pointer is not None else (width // 2, height // 2)
    k = intent.kind
    if k == "scroll":
        dy = intent.dy
        if intent.pages:
            dy = int(math.copysign(max(NOTCH_PX, round(abs(intent.pages) * height * PAGE_FRACTION)), intent.pages))
        return [f"scroll {x} {y} {intent.dx} {dy}"]
    if k == "repeat":
        return [f"scroll {x} {y} {_scaled(intent.dx, intent.scale)} {_scaled(intent.dy, intent.scale)}"]
    if k == "press":
        return ["press " + ("plus" if intent.keys == ("+",) else "+".join(intent.keys))] * intent.count
    if k == "type":
        return ["type " + quote(intent.text)]
    if k == "open":
        if error := link_error(intent.text):
            raise InstantError(error)
        if len(intent.text) > MAX_LINK_CHARS:
            raise InstantError(f"open address exceeds {MAX_LINK_CHARS} characters")
        return ["open " + quote(intent.text)]
    if k == "click":
        if pointer is None:
            raise InstantError(
                "Point at what to click, then hold the talk keys and say “click”: "
                "the pointer is not over the screen Open PA sees."
            )
        if intent.count == 2:
            return [f"double {x} {y}"]
        return [f"click {x} {y}" + (" right" if intent.button == "right" else "")]
    raise InstantError(f"unknown instant command {k!r}")


def _finite_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def pointer_in_frame(gx: float, gy: float, frame, displays: dict) -> tuple[int, int] | None:
    """Global Quartz point -> pixels of `frame`, or None when outside it.

    A cropped frame (target-app capture) carries `region` [x, y, w, h] in
    global points; a whole-display frame maps through its display's origin
    and size from `session.create`.
    """
    if not (_finite_number(gx) and _finite_number(gy)):
        return None
    region = frame.meta.get("region")
    if isinstance(region, list) and len(region) == 4 and all(_finite_number(v) for v in region):
        ox, oy, w_pt, h_pt = region
    else:
        d = displays.get(frame.meta.get("display"))
        if not d:
            return None
        try:
            ox, oy = d["origin"][0], d["origin"][1]
            w_pt, h_pt = d["width_pt"], d["height_pt"]
        except (KeyError, IndexError, TypeError):
            return None
        if not all(_finite_number(v) for v in (ox, oy, w_pt, h_pt)):
            return None
        ox, oy, w_pt, h_pt = float(ox), float(oy), float(w_pt), float(h_pt)
    if not (w_pt > 0 and h_pt > 0):
        return None
    lx, ly = gx - ox, gy - oy
    if not (0 <= lx < w_pt and 0 <= ly < h_pt):
        return None
    return int(lx * frame.width / w_pt), int(ly * frame.height / h_pt)
