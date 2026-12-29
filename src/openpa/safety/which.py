"""Which one, and to whom: fixed rules over the app's own list of controls.

Two controls can fit what the user asked for ("press Accept", with an Accept
in two rows). The AI's pick is a guess then, so Open PA asks. And a question
about a send names who gets it, when the app shows that. No AI is asked."""

from __future__ import annotations

import re
import unicodedata

from ..commands import element_name, element_names, element_role
from ..undo.said import said

# Things picked by what they are called: "Ana Lopez" and "Ana Ruiz" both fit "Ana".
ITEMS = {"row", "cell", "listitem", "list item", "option", "treeitem", "tree item", "outlinerow", "outline row",
         "menuitem", "menu item"}  # fmt: skip
# Words that say nothing about which one.
SMALL = set(
    "the a an to of and or in on at for from with my this that is it as by der die das le la les el los las".split()
)
# The user said which one, or that it is not one.
SAID = set(
    "all both every each any first second third last next previous top bottom upper lower left right "
    "alle beide jede erste erster letzte oben unten links rechts tous toutes chaque premier dernier gauche droite "
    "todos todas ambos cada primero primera último última izquierda derecha tutti entrambi primo ultimo".split()
)
RECIPIENTS = {
    "to", "cc", "bcc", "recipient", "recipients", "an", "empfänger", "à", "destinataire", "destinataires", "para",
    "destinatario", "destinatarios", "a", "destinatari", "til", "till", "aan", "do", "кому", "宛先", "收件人", "받는 사람",
}  # fmt: skip


# A request that only wants to know something (OPA-ai-71). "Can you ..." is a
# request to do it, and any of these verbs may ask for a change.
_ASKS = re.compile(
    r"(?:please |hey |tell me |show me |read me |do you know |can you tell me )*"
    r"(?:what|which|who|whose|whom|when|where|why|how|is|are|was|were|do|does|did|has|have)(?:'s|'re|s)?\b"
)
_CHANGES = re.compile(
    r"\b(?:add|write|type|enter|fill|put|insert|paste|make|create|change|edit|update|replace|rename|correct|fix|set|save|"
    r"note|append|remove|delete|clear|reply|answer|send|draft|translate|rewrite|sort|format|move|copy|convert|calculate|"
    r"ask|search|look up|find)\w*\b"
)
ONLY_ASKED = said("ask.only_asked", "You asked a question, and this would change the text here")


def only_asks(request: str) -> bool:
    said = _plain(request).replace("\u2019", "'")
    return bool(_ASKS.match(said)) and not _CHANGES.search(said)


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", _plain(text)))


def _quote(text: str, most: int = 60) -> str:
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split()).replace('"', "'")
    return f'"{text if len(text) <= most else text[: most - 3] + "..."}"'


def recipients(table) -> str:
    """`to "ben@example.com"`, from the app's own fields; "" when it shows none."""
    out: list[str] = []
    for el in (*table.elements.values(), *table.offscreen) if table is not None else ():
        value = el.get("value")
        if not value or not any(_plain(n).rstrip(":： ") in RECIPIENTS for n in element_names(el)):
            continue
        if (text := _quote(value)) not in out:
            out.append(text)
    return "to " + ", ".join(out[:3]) + (f" and {len(out) - 3} more" if len(out) > 3 else "") if out else ""


def at(table, x: int, y: int) -> dict | None:
    """The smallest listed control under a point."""
    under = [e for e in table.elements.values() if e["x"] <= x < e["x"] + e["w"] and e["y"] <= y < e["y"] + e["h"]]
    return min(under, key=lambda e: e["w"] * e["h"], default=None)


def is_item(el: dict) -> bool:
    """Something picked by its name: a row, a file, a suggestion in a menu."""
    return element_role(el) in ITEMS


def _far(a: dict, b: dict) -> int:
    """How far apart; what stands in the same row is near."""
    return abs(2 * a["x"] + a["w"] - 2 * b["x"] - b["w"]) + 4 * abs(2 * a["y"] + a["h"] - 2 * b["y"] - b["h"])


def _overlap(a: dict, b: dict) -> bool:
    return (a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]) and (
        a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]
    )


def unsure_which(table, el: dict | None, request: str) -> str:
    """Why to ask which one, or "" when only `el` fits the request."""
    name = element_name(el) if el else ""
    if table is None or not name or not request:
        return ""
    asked, mine = _words(request), _words(name)
    named = bool(mine) and mine <= asked or _plain(name) in _plain(request)
    item = is_item(el)
    shared = (mine & asked) - SMALL

    def fits(o: dict) -> bool:
        other = _words(element_name(o))
        if named:
            return _plain(element_name(o)) == _plain(name)
        # Neither is named in full, and the request says as much about the one as about the other.
        return item and bool(shared) and shared == (other & asked) - SMALL and bool(other - asked)

    def like(o: dict) -> bool:
        return (
            o is not el
            and o.get("enabled") is not False
            and element_role(o) == element_role(el)
            and all(o.get(k) == el.get(k) for k in ("layer", "dialog"))
            and not _overlap(o, el)
        )

    others = [o for o in table.elements.values() if like(o) and fits(o)]
    if not others or (asked - mine) & SAID:
        return ""
    rest = [o for o in table.elements.values() if o is not el and o not in others and element_name(o)]
    more = {w for w in asked - mine - SMALL if len(w) > 2}
    # "delete the March row": March stands next to this one. A button says what is done, not to which one:
    # "send this to Sam" is no reason to take the Sam nearest to Send.
    for o in (o for o in rest if not element_role(o).endswith("button")):
        if _words(element_name(o)) & more and all(_far(el, o) < _far(other, o) for other in others):
            return ""
    near = min(rest, key=lambda o: _far(el, o), default=None)
    if named:
        many, same = (
            dict(n=len(others) + 1, name=_quote(name)),
            "There are {n} controls called {name} here. This is the one ",
        )
        if near:
            return said("ask.same.near", same + "next to {near}", **many, near=_quote(element_name(near)))
        return said("ask.same", same + "at the place Open PA picked", **many)
    both = "{name} and {other} both fit what you asked for. This is {name}"
    return said("ask.both", both, name=_quote(name), other=_quote(element_name(others[0])))
