"""What another program's lines never do, whatever the user would answer.

Claude Code and others reach the app through server/tool_calls.py. Their lines
may not start Open PA or a terminal, type into one, or touch the settings of
Open PA or Claude Code: any of these would be a way around the questions the
user is asked. The gate refuses such a line; there is no yes for it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Sequence
from pathlib import Path

from ..safety.gate import TERMINAL_LIKE, element_names, element_surroundings, starts_openpa_agent

WHO = "another program"
OPENPA = "never starts, changes or answers Open PA"
TERMINAL = "never opens a terminal or types into one"
SETTINGS = "never changes the settings of Open PA or Claude Code"
SYSTEM_FOLDER = "never changes hidden folders or folders where programs keep their settings"

KEY_VERBS = {"type", "el_type", "press", "hold"}
SEEN_ONLY = {"say", "done", "note", "task", "wait", "inspect", "move", "release", "scroll", "copy", "el_point"}

_TERMINALS = (
    r"(?:windows |gnome[- ])?terminal|iterm ?2?|warp|ghostty|kitty|alacritty|wezterm|hyper|tabby|konsole|xterm|tilix|"
    r"terminator|rio|wave|console|conhost|conemu|cmder|mintty|git bash|msys2?|wsl|cmd|(?:.* )?command prompt(?: for .*)?|(?:ana|mini)conda prompt.*|"
    r"(?:ubuntu|debian|kali|opensuse|fedora|arch)(?: .*)?|registry editor|regedit|task scheduler|"
    r"(?:windows )?powershell(?: ise| 7)?|pwsh|bash|zsh|fish|wt|putty|termius|run|"
    r"eingabeaufforderung|invite de commandes|s[ií]mbolo del sistema|prompt dei comandi|prompt de comando|"
    r"script editor|skripteditor|automator|shortcuts"
)
# Editors with a terminal of their own, and the apps that hold Claude Code: a
# key there can run a command, and nothing outside shows where it went.
_EDITORS = (
    r"(?:visual studio )?code(?: - insiders)?|vs ?code|vscodium|cursor|windsurf|zed|intellij.*|pycharm.*|webstorm|"
    r"phpstorm|goland|clion|rider|rubymine|rustrover|datagrip|android studio|fleet|emacs|macvim|nova|"
    r"claude(?: code)?|codex"
)
_IS_TERMINAL = re.compile(rf"(?:{_TERMINALS}|{_EDITORS})", re.I)
_BUNDLES = re.compile(
    r"(?i)terminal|iterm|warp|ghostty|kitty|alacritty|wezterm|co\.zeit\.hyper|scripteditor|automator|"
    r"com\.microsoft\.vscode|vscodium|todesktop|cursor|windsurf|dev\.zed|com\.jetbrains|android\.studio|"
    r"org\.gnu\.emacs|macvim|panic\.nova|com\.anthropic|com\.openai\.codex"
)
_OURS = re.compile(r"(?i)open ?pa")
# What opens one from inside another app: a menu item or a file's own name.
_OPENS_TERMINAL = re.compile(
    r"(?i)(?:new |open (?:in )?|toggle |show )?(?:integrated )?"
    r"(?:(?:windows )?(?:terminal|powershell)|iterm ?2?|ghostty|alacritty|wezterm|git bash|command prompt|cmd|pwsh|"
    r"eingabeaufforderung|invite de commandes|s[ií]mbolo del sistema)"
    r"(?: window| tab| here|\.app|\.exe|\.lnk|…|\.\.\.)*"
)
_FILES = re.compile(
    r"(?i)(?:^|[\s\\/\"'~])\.claude(?:\.json|[\\/\s\"']|$)|claude_desktop_config|\.mcp\.json|"
    r"(?:^|[\\/\s\"'~])\.openpa(?:[\\/\s\"']|$)|[\\/]\.config[\\/]openpa|openpa\.toml"
)
_RUN_BOX = re.compile(r"(?i)(?:run|ausführen|exécuter|ejecutar|esegui|executar)")
_WINDOW = re.compile(
    r"(?i)\.claude\b|claude_desktop_config|\.mcp\.json|settings(?:\.local)?\.json|openpa\.toml|providers\.json"
)
_RUNS = re.compile(
    r"(?ix)(?:^|[;&|\n(`]\s*|\b(?:sudo|nohup|exec|start|call|open)\s+(?:-a\s+)?)[\"']?(?:[^\s\"']*[\\/])?"
    r"(?:open\ ?pa(?:-\w+)?|claude)(?:\.app|\.exe|\.cmd)?[\"']?(?:\s+[\w-]|\s*$)"
)
# Spotlight, the Run box, the power menu, Linux's terminal shortcut, and the
# terminal panel of an editor.
_LAUNCHERS = ({"cmd", "space"}, {"control", "option", "t"}, {"control", "`"})
_WINDOWS_LAUNCHERS = (
    {"cmd", "r"},
    {"cmd", "x"},
    {"cmd", "s"},
    {"cmd"},
    {"control", "escape"},
)  # the Win key is named cmd
_OUT_OF_BOUNDS = {"library", "appdata", "programdata", "start menu", "startup"}


def _app_name(name: str) -> str:
    base = re.split(r"[\\/]", name.strip().rstrip("\\/"))[-1]
    return re.sub(r"(?i)\.(?:app|exe|lnk|desktop|com)$", "", base).strip()


def app_refused(name: str = "", bundle: str = "") -> str:
    """Why a line may not go to this app, or ""."""
    name = _app_name(name or "")
    if _OURS.fullmatch(name) or _OURS.search(bundle or ""):
        return OPENPA
    if _IS_TERMINAL.fullmatch(name) or TERMINAL_LIKE.search(name) or _BUNDLES.search(bundle or ""):
        return TERMINAL
    return ""


def text_refused(text: str) -> str:
    if _FILES.search(text):
        return SETTINGS
    if starts_openpa_agent(text):
        return OPENPA
    for line in re.split(r"[\r\n\u2028\u2029\x0b\x0c\x85]+", text):
        words = line.strip().strip("\"'")
        if _OURS.fullmatch(_app_name(words)):
            return OPENPA
        if words and _OPENS_TERMINAL.fullmatch(_app_name(words)):
            return TERMINAL
        if m := _RUNS.search(line):
            # "Claude is" and "Open PA works" are prose: only a word that is a command.
            if re.search(
                r"(?i)\b(?:run|serve|connect|mcp|config|settings|plugin|update|doctor|undo|keys?|-\S)",
                line[m.start() :],
            ):
                return OPENPA if _OURS.search(m[0]) else SETTINGS
    return ""


def refused(cmd, *, targets: Sequence[dict] = (), focus: Sequence[dict] = (), apps: Iterable[tuple[str, str]] = (),
            window: str = "", typed: str = "", keys: Iterable[str] = (), windows: bool = False) -> str:  # fmt: skip
    """Why another program may not do this line, or "".

    `targets`: the elements it lands on. `focus`: where keys go. `apps`: (name,
    bundle) of the app it goes to, as far as known. `typed`: the line typed so
    far. `keys`: every key that is down with it."""
    verb, args = cmd.verb, cmd.args
    if verb in SEEN_ONLY:
        return ""
    if verb == "open":
        name = args.get("text", "")
        if re.match(r"(?i)https?://", name):
            return ""
        return app_refused(name) or text_refused(name)
    for name, bundle in apps:
        if why := app_refused(name, bundle):
            return why
    if _WINDOW.search(window or ""):
        return SETTINGS
    if _RUN_BOX.fullmatch((window or "").strip()):
        return TERMINAL
    down = {k.removeprefix("left").removeprefix("right") for k in keys}
    if any(chord <= down for chord in _LAUNCHERS) or (windows and down in _WINDOWS_LAUNCHERS):
        return TERMINAL
    own = args.get("element")
    landed = [*targets, *([own] if isinstance(own, dict) else [])]
    if verb in KEY_VERBS:
        for el in [*landed, *focus]:
            if any(TERMINAL_LIKE.search(n.replace("_", " ")) for n in element_surroundings(el)):
                return TERMINAL
        text = args.get("text", "") if verb in ("type", "el_type") else ""
        return text_refused(text) or text_refused(typed + text)
    for el in landed:
        for n in element_names(el):
            if _OURS.fullmatch(_app_name(n)):
                return OPENPA
            if _OPENS_TERMINAL.fullmatch(n.strip()):
                return TERMINAL
            if _FILES.search(n) or _WINDOW.search(n):
                return SETTINGS
    return ""


def path_refused(path: str) -> str:
    """Why another program's file command may not touch this path, or ""."""
    p = Path(path).expanduser()
    for q in (p, Path(os.path.realpath(p))):
        # Below the home folder; a hidden folder above it is not the program's choice.
        home = next((h for h in (Path.home(), Path(os.path.realpath(Path.home()))) if q.is_relative_to(h)), None)
        parts = q.relative_to(home).parts if home else q.parts[1:]
        if any(x.startswith(".") or x.casefold() in _OUT_OF_BOUNDS for x in parts):
            return SETTINGS if _FILES.search(str(q)) else SYSTEM_FOLDER
    return ""
