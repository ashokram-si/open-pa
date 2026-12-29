"""A plain receipt for one task, built from the journal, never from what the
AI says it did."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..redact import redact, scrub_long_tokens
from .journal import DONE, FAILED, KEPT, NO_EFFECT, PREPARED, RUNNING, UNDOABLE, UNDONE, Action, Journal
from .said import Said, said, say

TASK = "task.info"
NOT_KNOWN = "not known"


# Line breaks, other control characters and marks that turn the text direction.
BREAKS = re.compile("[\\x00-\\x1f\\x7f-\\x9f\\u2028\\u2029\\u200e\\u200f\\u202a-\\u202e\\u2066-\\u2069]+")


OTHER_PROGRAM = "Another program"  # a request that starts so is not the user's


def one_line(text: str, most: int = 200) -> str:
    """A name from the screen or the disk, so that it can't add a line of its
    own to a receipt or a question."""
    text = " ".join(BREAKS.sub(" ", text).split())
    return text if len(text) <= most else text[: most - 3] + "..."


class TaskRecord:
    """The journal's own entry for a task: what was asked, and how it ended."""

    def __init__(
        self, journal: Journal, task: str, request: str, provider: str, local: bool, restart: dict | None = None
    ):
        """`restart`: only for the user's own task, what it needs to be started
        again after a crash ({"mode", "app", "typed"})."""
        self.journal = journal
        data = {"request": request, "provider": provider, "local": local}
        if restart is not None:
            data["restart"] = restart
        self.id = journal.prepare(task, TASK, NO_EFFECT, data).id
        journal.mark(self.id, RUNNING)

    def end(self, outcome: str, sent: dict[str, int] | None = None, **now_known: Any) -> None:
        """`outcome`: finished, stopped or failed. `sent`: what left the
        computer, such as {"screenshots": 2, "requests": 5}. `now_known`: a
        provider or local that turned out different while it ran."""
        self.journal.mark(self.id, DONE, outcome=outcome, sent=sent or {}, **now_known)


SCREENSHOT = "ui.screenshot"  # changes nothing, but leaves a file


class TaskHandler:
    """For the undo engine: closes a task record left open by a crash."""

    def check(self, _action: Action) -> tuple[str, dict]:
        return DONE, {"outcome": "interrupted", "sent": None}

    def undo(self, _action: Action) -> None:
        raise AssertionError("a task record has nothing to undo")


def cost_of(data: dict[str, Any]) -> dict[str, Any] | None:
    """What a task cost, as its services say: usd (dollars) from `reported`
    requests, `plan` requests that count toward a plan, and `unknown` ones that
    named no price. None: nothing went out, nobody counted, or an older task."""
    sent, paid = data.get("sent"), data.get("paid")
    if data.get("local") or not isinstance(sent, dict) or not isinstance(paid, dict):
        return None
    asked = sum(n for what, n in sent.items() if what != "screenshots")
    named = paid["reported"] + paid["plan"]
    return {**paid, "unknown": max(0, asked - named)} if asked or named else None


def dollars(usd: float) -> str:
    if 0 < usd < 0.0001:
        return "less than $0.0001"
    return f"${usd:.4f}" if usd < 0.1 else f"${usd:.2f}"


@dataclass
class Line:
    text: str
    state: str  # done | undone | not done | unclear
    can_undo: bool
    approved: bool
    say: dict[str, Any] | None = None  # the text in another language (said.py)

    def as_dict(self) -> dict[str, Any]:
        out = dict(self.__dict__)
        if self.say is None:
            del out["say"]
        return out


@dataclass
class Receipt:
    task: str
    request: str
    outcome: str
    provider: str
    local: bool
    sent: dict[str, int] | None
    started: float
    lines: list[Line] = field(default_factory=list)
    # What a saved copy would tell about the user: "text" (their words, names
    # on the screen), "files" (names of files and folders).
    holds: list[str] = field(default_factory=list)
    cost: dict[str, Any] | None = None  # cost_of
    again: bool = False  # a cut-off task the user may start again
    again_in: dict[str, str] | None = None  # {"mode", "app"} it ran in: it starts again only there

    @property
    def can_undo(self) -> int:
        return sum(x.can_undo for x in self.lines)

    def as_dict(self) -> dict[str, Any]:
        out = {**self.__dict__, "lines": [x.as_dict() for x in self.lines], "can_undo": self.can_undo}
        del out["holds"]
        if self.cost is None:
            del out["cost"]
        if not self.again:
            del out["again"], out["again_in"]
        return {**out, "file": self.as_file()}

    def as_file(self) -> dict[str, Any]:
        """For "Save as file": a name, the text, and what it holds, which the
        app says before it saves. Keys are hidden once more: the text leaves the
        journal here, and a key can be set after the task ran."""
        text = "\n".join(scrub_long_tokens(redact(x)) for x in self._lines())
        name = time.strftime("Open PA receipt %Y-%m-%d %H.%M.txt", time.localtime(self.started))
        return {"name": name, "text": text + "\n", "holds": self.holds}

    def as_text(self) -> str:
        out = self._lines()
        if self.can_undo:
            out.append(f"You can still undo {self.can_undo} of these.")
        return "\n".join(out)

    def _lines(self) -> list[str]:
        out = [f"Open PA receipt, {time.strftime('%d %b %Y %H:%M', time.localtime(self.started))}"]
        asked = one_line(self.request, 2000)
        if not asked.startswith(OTHER_PROGRAM):
            asked = f"You asked: {asked}"
        out += [asked, f"Result: {self.outcome}", ""]
        for x in self.lines:
            notes = [x.state] if x.state != "done" else []
            notes += ["you approved this"] if x.approved else []
            notes += ["can't be undone"] if x.state == "done" and not x.can_undo else []
            out.append(f"- {x.text}" + (f" ({', '.join(notes)})" if notes else ""))
        if not self.lines:
            out.append("Nothing was changed.")
        return [*out, "", self.privacy(), *([self.price()] if self.cost else [])]

    def privacy(self) -> str:
        if self.local:
            # Only about AI: the task itself may have sent a mail or opened a page.
            used = "No AI used" if self.provider.startswith("none") else f"AI: {self.provider}, on this computer"
            return f"{used}. Nothing was sent to an AI service."
        if self.sent is None:
            return f"AI: {self.provider}. The task was cut off or not saved, so what was sent wasn't counted."
        what = ", ".join(f"{n} {k if n != 1 else k.rstrip('s')}" for k, n in self.sent.items() if n)
        return f"AI: {self.provider}. Sent to {'them' if ' and ' in self.provider else 'it'}: {what or 'nothing'}."

    def price(self) -> str:
        c = self.cost or {}
        said = []
        if c["reported"]:
            said.append(
                f"{dollars(c['usd'])}, as the AI service reported" if c["usd"] else "free, as the AI service reported"
            )
        if c["plan"]:
            said.append(f"{c['plan']} counted toward your plan")
        if c["unknown"]:
            said.append(f"not reported for {c['unknown']}" if said else "not reported by the AI service")
        return f"Cost: {'; '.join(said)}."


def _name(path: Any) -> str:
    # A name that looked like a secret is not in the journal.
    return Path(str(path)).name if path else "(hidden name)"


def _folder(path: Any) -> str:
    return _name(Path(str(path)).parent) if path else "(hidden name)"


def describe(a: Action) -> str:
    d = a.data
    src, dst = d.get("src"), d.get("dst")
    if a.kind == "file.mkdir":
        return said("step.mkdir", "Created the folder {name}", name=_name(dst))
    if a.kind == "file.move":
        if src and dst and Path(src).parent == Path(dst).parent:
            return said("step.rename", "Renamed {name} to {to}", name=_name(src), to=_name(dst))
        return said("step.move", "Moved {name} to {to}", name=_name(src), to=_folder(dst))
    if a.kind == "file.copy":
        return said("step.copy", "Copied {name} to {to}", name=_name(src), to=_folder(dst))
    if a.kind == "file.trash":
        return said("step.trash", "Moved {name} to the Trash", name=_name(src))
    if a.kind == "reminder.set":
        at = time.strftime("%d %b %Y %H:%M", time.localtime(d.get("at", 0)))
        what = d.get("text")
        if what == "":
            return said("step.timer", "Set a timer for {at}", at=at)
        return said("step.reminder", "Set a reminder for {at}: {what}", at=at, what=what or "(hidden)")
    where, app = d.get("label") or d.get("role"), d.get("app")
    if a.kind == "ui.open":
        return said("step.open", "Opened {name}", name=app or where) if app or where else "Opened the screen"
    if a.kind == "ui.drag":
        return said("step.drag.in", "Dragged in {app}", app=app) if app else said("step.drag", "Dragged")
    if a.kind == "ui.copy":
        return said("step.picture", "Copied a picture to the clipboard")
    if a.kind == SCREENSHOT:
        return said("step.screenshot", "Took a screenshot of the whole screen")
    if a.kind == "ui.key":
        keys = d.get("keys") or "keys"
        if app:
            return said("step.keys.in", "Pressed {keys} in {app}", keys=keys, app=app)
        return said("step.keys", "Pressed {keys}", keys=keys)
    at = _place(where, app)
    if a.kind == "ui.type":
        # The length, never the words: they may be private.
        n = d.get("typed")
        if n is None:
            return _in(at, "step.type", "Typed into")
        if n == 1:
            return _in(at, "step.type.one", "Typed 1 character into")
        return _in(at, "step.type.many", "Typed {n} characters into", n=n)
    if a.klass == UNDOABLE:
        return _in(at, "step.set", "Set")
    return _in(at, "step.press", "Pressed")


def _place(where: str | None, app: str | None) -> dict[str, str]:
    return {k: v for k, v in (("where", where), ("app", app)) if v}


def _in(at: dict[str, str], key: str, did: str, **more: Any) -> Said:
    """What was done to a control: "Pressed Send in Mail"."""
    if "where" not in at:
        key, did = key + ".screen", did + " the screen"
    else:
        did += " {where}"
    if "app" in at:
        key, did = key + ".in", did + " in {app}"
    return said(key, did, **at, **more)


def _can_undo(a: Action) -> bool:
    if a.state != DONE or a.klass != UNDOABLE:
        return False
    # A screen change goes back only from a known new value; an app only when
    # it is known which copy was opened.
    d = a.data
    if a.kind == "reminder.set":
        return d.get("at", 0) > time.time()  # one that has rung can't be taken back
    if "restore" not in d:
        return True
    return "after" in d and (d["restore"] != "app" or d.get("target", {}).get("pid") is not None)


@dataclass
class Restart:
    """A cut-off task the user may start again. `unclear`: what may already
    have happened, for the user only; the planner never gets it."""

    request: str
    mode: str
    app: str
    typed: bool
    unclear: list[str]


def restart(journal: Journal, task: str) -> Restart | None:
    """None: not the user's own words, not all of them, or it was not cut off."""
    actions = journal.task(task)
    d = next((a.data for a in actions if a.kind == TASK), {})
    r = d.get("restart")
    if d.get("outcome") != "interrupted" or not isinstance(r, dict) or not d.get("request"):
        return None
    unclear = [x.text for x in build(journal, task).lines if x.state == "unclear"]
    return Restart(d["request"], r["mode"], r["app"], bool(r.get("typed")), unclear)


def build(journal: Journal, task: str) -> Receipt:
    actions = journal.task(task)
    info = next((a for a in actions if a.kind == TASK), None)
    d = info.data if info else {}
    # What nobody wrote down is not known. It is never "no AI" or "nothing left".
    receipt = Receipt(
        task,
        d.get("request", "(hidden, it held a secret)" if d.get("withheld") else "(not recorded)"),
        d.get("outcome", "still running" if info else "not recorded"),
        d.get("provider", NOT_KNOWN),
        bool(d.get("local")),
        d.get("sent"),
        actions[0].created if actions else time.time(),
        cost=cost_of(d),
    )
    if "request" in d:
        receipt.holds.append("text")
    words = {DONE: "done", KEPT: "unclear", UNDONE: "undone", FAILED: "not done", PREPARED: "not done"}
    for a in actions:
        if (a.klass == NO_EFFECT and a.kind != SCREENSHOT) or (a.state == FAILED and a.data.get("again")):
            continue  # the same line went out again as its own row
        state = words.get(a.state, "unclear")
        kind = "files" if a.kind.startswith("file.") else "text"
        if kind not in receipt.holds:
            receipt.holds.append(kind)
        text = describe(a)
        if a.state == FAILED and kind == "files" and a.data.get("why"):
            text += f": {a.data['why']}"
        shown, how = one_line(text, 400), say(text)
        if how:  # the same names, as clean as in the line itself
            how["with"] = {k: one_line(v, 400) for k, v in how["with"].items()}
        receipt.lines.append(Line(shown, state, _can_undo(a), bool(a.data.get("approved")), how))
    return receipt
