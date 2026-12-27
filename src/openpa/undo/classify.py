"""Can this action be undone? Decided here, by fixed rules, never by the AI.

The model's opinion can only make a class stricter. Anything the rules do not
know is UNSURE, and UNSURE asks. Treating unknown tools as changing things
follows NOCA `executor.py` (Apache-2.0).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .journal import FINAL, NO_EFFECT, UNDOABLE, UNSURE

ORDER = [NO_EFFECT, UNDOABLE, UNSURE, FINAL]

LOOK = {
    "move", "scroll", "wait", "inspect", "say", "done", "task", "note", "focus", "el_focus",
    "point", "point_at", "el_point", "circle", "arrow", "highlight", "clear", "box", "ellipse",
    "line", "stroke", "step", "label", "card", "text", "pen", "marker", "erase", "answer", "ink",
}  # fmt: skip
FILES = {"mkdir", "move", "rename", "copy", "trash"}

# Reaches other people, moves money or removes something for good.
FINAL_WORDS = re.compile(
    r"(?<![a-z])(send|sent|reply|reply all|forward|post|tweet|publish|share|submit|pay|buy|purchase|"
    r"order|checkout|check out|subscribe|unsubscribe|donate|transfer|withdraw|deposit|book|reserve|"
    r"delete|erase|remove|discard|empty|wipe|reset|format|uninstall|destroy|revoke|deactivate|"
    r"sign|agree|accept|authori[sz]e|approve|confirm|grant|allow|invite|call|dial|apply|"
    r"log ?out|sign ?out|shut ?down|restart|merge|deploy|release|place order|don.t save)(?![a-z])",
    re.I,
)
# Buttons that only change what is shown.
SHOW_WORDS = re.compile(
    r"^(back|forward|next|previous|prev|search|find|open|show|hide|view|more|less|expand|collapse|"
    r"cancel|refresh|reload|home|menu|sidebar|zoom (in|out)|filter|sort|details|help|"
    r"(show|hide|view|open|toggle) [\w ]{1,30}|new tab|page \d+|go (back|forward)|"
    r"play|pause|mute|unmute)$",
    re.I,
)
SHOW_ROLES = {"tab", "row", "cell", "outlinerow", "disclosuretriangle", "treeitem", "listitem",
              "menubaritem", "scrollbar", "statictext", "heading"}  # fmt: skip
VALUE_ROLES = {"checkbox", "switch", "toggle", "radiobutton", "radio", "popupbutton", "combobox",
               "slider", "incrementor", "stepper", "togglebutton"}  # fmt: skip
TEXT_ROLES = {"textfield", "textarea", "searchfield", "combobox", "field", "document", "edit"}
QUIET_KEYS = {"up", "down", "left", "right", "tab", "escape", "pageup", "pagedown", "home", "end"}
MODS = {"cmd", "control", "option", "shift", "win"}
QUIET_CHORDS = {
    frozenset(x.split("+"))
    for x in ("cmd+c", "control+c", "cmd+f", "control+f", "cmd+l", "control+l", "cmd+a", "control+a",
              "cmd+t", "control+t", "cmd+r", "control+r", "control+tab", "control+shift+tab",
              "cmd+shift+[", "cmd+shift+]", "cmd+[", "cmd+]", "cmd+=", "cmd+-", "cmd+0",
              "control+=", "control+-", "control+0")
}  # fmt: skip


@dataclass(frozen=True)
class Facts:
    """What the app reported about the target. Never what the model said."""

    role: str = ""
    label: str = ""
    captured: bool = False  # the old value was read and can be put back
    rich: bool = False  # formatted text: plain text would lose the formatting
    password: bool = False
    search: bool = False  # a search or address field: Return only looks something up
    editor: bool = False  # a document's own text: Return adds a line
    was_running: bool | None = None  # for `open`


def _role(role: str) -> str:
    role = role.lower().replace(" ", "").replace("_", "").replace("-", "")
    return role[2:] if role.startswith("ax") else role


def stricter(a: str, b: str) -> str:
    return max(a, b, key=ORDER.index)


def classify(verb: str, args: Mapping[str, Any], facts: Facts | None = None, model_says: str | None = None) -> str:
    ruled = _rules(verb, args, facts or Facts())
    return stricter(ruled, model_says) if model_says in ORDER else ruled


def _edit(facts: Facts) -> str:
    ok = facts.captured and not facts.rich and not facts.password and _role(facts.role) in TEXT_ROLES
    return UNDOABLE if ok else UNSURE


def _rules(verb: str, args: Mapping[str, Any], facts: Facts) -> str:
    if verb.startswith("file."):
        return UNDOABLE if verb[5:] in FILES else UNSURE
    if verb in LOOK:
        return NO_EFFECT
    if verb == "open":
        text = str(args.get("text", "")).strip()
        if re.match(r"https?://", text, re.I):
            # Shows a page, as pressing a link does. Its words count as a label.
            return FINAL if FINAL_WORDS.search(re.sub(r"[_%+-]", " ", text)) else NO_EFFECT
        if args.get("folder"):  # the brain looked: it is a folder, not a program
            return NO_EFFECT
        return {True: NO_EFFECT, False: UNDOABLE}.get(facts.was_running, UNSURE)
    if verb in ("type", "el_type"):
        return stricter(_edit(facts), _return(facts) if re.search(r"[\r\n]", str(args.get("text", ""))) else NO_EFFECT)
    if verb == "press":
        return _keys(args, facts)
    if verb == "hold" and str(args.get("key") or "mouse") != "mouse":
        key = str(args["key"]).lower()
        # Shift or Cmd alone does nothing; the key pressed with it is checked with it.
        return NO_EFFECT if key in MODS else _keys({"keys": [key]}, facts)
    if verb in ("click", "double", "el_press"):
        if verb != "el_press" and args.get("button", "left") == "right":
            return NO_EFFECT  # a context menu; choosing from it is its own action
        return _press(facts)
    return UNSURE  # drag, hold, release, copy (replaces the clipboard) and anything new


def _return(facts: Facts) -> str:
    if facts.search:
        return NO_EFFECT
    return _edit(facts) if facts.editor else FINAL


def _keys(args: Mapping[str, Any], facts: Facts) -> str:
    keys = args.get("keys") or args.get("key") or ()
    keys = frozenset(str(k).lower() for k in (keys.split("+") if isinstance(keys, str) else keys))
    if not keys:
        return UNSURE
    if keys <= QUIET_KEYS | {"shift"} or keys in QUIET_CHORDS:
        return NO_EFFECT
    if keys & {"return", "enter"}:
        return (
            FINAL if keys & (MODS - {"shift"}) else _return(facts) if _role(facts.role) in TEXT_ROLES else _press(facts)
        )
    if keys == {"space"} and _role(facts.role) not in TEXT_ROLES:
        return _press(facts)
    if keys <= {"space", "delete", "forwarddelete"}:
        return _edit(facts)
    return UNSURE


def _press(facts: Facts) -> str:
    role, label = _role(facts.role), " ".join(facts.label.split())
    if FINAL_WORDS.search(label):
        return FINAL
    if role in TEXT_ROLES or role in SHOW_ROLES:
        return NO_EFFECT  # puts the cursor there or picks what is shown
    if role in VALUE_ROLES:
        return UNDOABLE if facts.captured else UNSURE
    if label and SHOW_WORDS.match(label):
        return NO_EFFECT
    return NO_EFFECT if role == "link" and label else UNSURE


def must_ask(klass: str) -> bool:
    return klass in (UNSURE, FINAL)
