"""Simulated apps for the 20 everyday tasks (Plane Q01): Notes, Safari, System
Settings, Mail and Finder as lists of named controls. It answers the brain
as the Mac app does (undo.prepare, results, undo.restore, element tables), so
the real brain, safety checks and undo run. No real app, key or screen."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from io import BytesIO

from PIL import Image, ImageDraw
from test_server import HEADER
from undo_fake_app import App

from openpa.commands import parse_line
from openpa.providers.fake import FakeProvider

W, H = 640, 480
TEXT = {"AXTextField", "AXTextArea", "AXSearchField"}


@dataclass
class Control:
    label: str
    role: str
    value: str | bool | None = None
    choices: tuple[str, ...] = ()
    looks: str = ""  # formatted text: how each letter looks. As in the Mac app, only typing comes back
    page: str = ""  # a link: the page it opens; a button: what it does


def desk() -> dict[str, list[Control]]:
    c = Control
    return {
        "Finder": [c("Downloads", "AXRow"), c("Documents", "AXRow")],
        "Notes": [
            c("Search", "AXSearchField", ""),
            c("Title", "AXTextField", "Shopping"),
            c("Note", "AXTextArea", "milk"),
        ],
        "TextEdit": [c("Letter", "AXTextArea", "Dear Ana, ", looks="bbbbbbbbb.")],
        "Safari": [
            c("Address and Search", "AXTextField", "https://example.com/trains"),
            c("Search trains", "AXSearchField", ""),
            c("Your name", "AXTextField", ""),
            c("Show only direct trains", "AXCheckBox", False),
            c("Timetable", "AXLink", page="https://example.com/timetable"),
        ],
        "System Settings": [
            c("Dark Mode", "AXCheckBox", False),
            c("Bluetooth", "AXCheckBox", True),
            c("Text size", "AXPopUpButton", "Default", choices=("Default", "Large", "Small")),
        ],
        "Mail": [
            c("To", "AXTextField", "ben@example.com"),
            c("Subject", "AXTextField", "Lunch"),
            c("Message", "AXTextArea", ""),
            c("Send", "AXButton", page="send"),
        ],
    }


@dataclass
class World:
    apps: dict[str, list[Control]] = field(default_factory=desk)
    volume: int = 5
    sent: list[str] = field(default_factory=list)
    folder: str = ""  # the folder Finder shows
    page: str = "https://example.com/trains"
    menu: str = ""  # an open pop-up's name: its choices are on the screen too

    def at(self, app: str, label: str) -> Control:
        return next(c for c in self.apps[app] if c.label == label)

    def values(self) -> dict:
        """Everything a task may change and an undo has to bring back."""
        return {f"{app}/{c.label}": c.value for app, cs in self.apps.items() for c in cs if c.value is not None}


class Planner(FakeProvider):
    """The scripted AI: one string of lines per turn, with {Label} where the
    line names a control, looked up on the screen as a model would."""

    def __init__(self, turns, app):
        super().__init__([])
        self.turns, self.app, self.asked = [*turns], app, 0

    async def stream(self, *_a, **_kw):
        self.asked += 1
        lines = self.turns.pop(0) if self.turns else 'done "finished"'
        for line in lines.strip().splitlines():
            for n, el in enumerate(self.app.shown(), 1):
                line = line.replace("{" + el.label + "}", f"#{n}")
            assert "{" not in line, (line, [e.label for e in self.app.shown()])
            yield line.strip() + "\n"


class Desk(App):
    """The Mac app's side of the wire, over a World."""

    def __init__(self, *a):
        super().__init__(*a)
        self.world, self.app, self.focused = World(), "Finder", None
        self.tables: dict[str, tuple[str, list[Control]]] = {}
        self.running = {"Finder"}
        self.presses: list[str] = []

    # -- the screen

    def shown(self) -> list[Control]:
        out = list(self.world.apps.get(self.app, []))
        if self.world.menu:
            out += [Control(c, "AXMenuItem") for c in self.world.at(self.app, self.world.menu).choices]
        return out

    def box(self, i):
        return dict(x=20, y=20 + 40 * i, w=300, h=30)

    async def look(self):
        self.seq += 1
        shown = self.shown()
        img = Image.new("RGB", (W, H), (250, 250, 250))
        draw = ImageDraw.Draw(img)
        draw.text((330, 2), f"{self.app} {self.world.folder if self.app == 'Finder' else ''}", fill=(0, 0, 0))
        for i, c in enumerate(shown):
            b = self.box(i)
            draw.rectangle((b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]), outline=(90, 90, 90))
            draw.text((b["x"] + 6, b["y"] + 9), f"{c.label}: {'' if c.value is None else c.value}"[:60], fill=(0, 0, 0))
        draw.text((330, 460), f"volume {self.world.volume} page {self.world.page}", fill=(0, 0, 0))
        raw = BytesIO()
        img.save(raw, "JPEG")
        await self.ws.send(HEADER.pack(1, float(self.seq), self.seq) + raw.getvalue())
        await self.send("media.frame.meta", seq=self.seq, display=7)
        table = f"t{self.seq}"
        self.tables[table] = (self.app, shown)
        els = []
        for i, c in enumerate(shown):
            el = dict(n=i + 1, role=c.role, title=c.label, id=c.label, **self.box(i))
            if c.value not in (None, ""):
                el["value"] = {True: "1", False: "0"}.get(c.value, c.value) if isinstance(c.value, bool) else c.value
            els.append(el)
        await self.send("ax.elements", table=table, frame_seq=self.seq, frame=[W, H], elements=els)

    async def state(self, app=None, **more):
        focus = {"role": self.focused.role, "title": self.focused.label} if self.focused else None
        focus = focus or {"role": "AXWindow", "title": self.app}
        focus["bundle"] = "com.x." + self.app
        more |= dict(frontmost_bundle=focus["bundle"], keys_bundle=focus["bundle"])
        if self.sent:
            focus["after_cmd"] = self.sent[-1]["cmd_id"]
        await super().state(app, ax_focus=focus, **more)

    # -- lines

    def parsed(self, cmd):
        el = cmd.get("element")
        if not el:
            return parse_line(cmd["line"], width=W, height=H)
        _app, shown = self.tables[el["table"]]
        c = shown[el["n"] - 1]
        items = {el["n"]: {"n": el["n"], "role": c.role, "title": c.label, "x": 0, "y": 0, "w": 9, "h": 9}}
        return parse_line(cmd["line"], width=W, height=H, elements=items)

    def subject(self, cmd) -> Control | None:
        if el := cmd.get("element"):
            return self.tables[el["table"]][1][el["n"] - 1]
        c = self.parsed(cmd)
        if c.verb in ("click", "double"):
            i = (c.args["y"] - 20) // 40
            shown = self.shown()
            return shown[i] if 0 <= i < len(shown) else None
        return self.focused

    def on(self, cmd):
        c = self.parsed(cmd)
        base = dict(role="", label="", password=False, rich=False, search=False, editor=False)
        if c.verb == "open":
            name = c.args["text"]
            up = name in self.running
            return {**base, "role": "AXApplication", "label": name, "was_running": up}, self.place(name), up
        el = self.subject(cmd)
        if el is None:
            return base, None, None
        facts = {
            **base,
            "role": el.role,
            "label": el.label,
            "search": el.role == "AXSearchField" or el.label.startswith("Address"),
        }
        holder = el
        if el.role == "AXMenuItem":
            holder = self.world.at(self.app, self.world.menu)
            facts["role"] = holder.role
        pressed = c.verb in ("click", "double", "el_press")
        if holder.role in TEXT:
            facts["rich"], facts["editor"] = (
                bool(holder.looks),
                holder.role == "AXTextArea" and self.app in ("Notes", "TextEdit"),
            )
        kept = holder.looks and c.verb not in ("type", "el_type")
        before = None if kept or (pressed and holder.role in TEXT) else holder.value
        return facts, self.target(holder.label, holder.role), before

    async def do(self, c, ok=True, error=None, outcome="done"):
        """A real AI also types where no text goes: nothing happens, and the app says so."""
        if ok and self.parsed(c).verb in ("type", "el_type"):
            el = self.subject(c)
            if el is None or el.role not in TEXT:
                ok, error = False, "ax_focus_failed"
        await super().do(c, ok, error, outcome)

    def run(self, c):
        cmd, w = self.parsed(c), self.world
        el = self.subject(c)
        if cmd.verb == "open":
            name = cmd.args["text"]
            if name in w.apps:
                super().run(c)
                self.app, self.focused, w.menu = name, None, ""
            elif name.startswith("https://"):
                self.running.add("Safari")
                self.app, w.page = "Safari", name
                w.at("Safari", "Address and Search").value = name
            else:
                self.app, w.folder = "Finder", name
            return True if name in w.apps else None
        if cmd.verb in ("type", "el_type"):
            self.focused = el
            el.value = (el.value or "") + cmd.args["text"]
            if el.looks:
                el.looks += "." * len(cmd.args["text"])
            return el.value
        if cmd.verb == "press":
            keys = "+".join(cmd.args["keys"])
            self.presses.append(keys)
            w.volume += {"volumeup": 1, "volumedown": -1}.get(keys, 0)
            if keys == "cmd+a" and el:
                self.selected = el
            if keys == "delete" and el and getattr(self, "selected", None) is el:
                el.value, self.selected = "", None
                return None if el.looks else el.value
            if keys == "return" and el and el.label.startswith("Search trains"):
                w.page = "https://example.com/trains?q=" + el.value.replace(" ", "+")
            return None if not el or el.looks else el.value
        if cmd.verb == "el_focus":
            self.focused = el
        if cmd.verb in ("click", "double", "el_press") and el:
            if el.role == "AXMenuItem":
                holder = w.at(self.app, w.menu)
                holder.value, w.menu = el.label, ""
                return holder.value
            if isinstance(el.value, bool):
                el.value = not el.value
                return el.value
            if el.role == "AXPopUpButton":
                w.menu = el.label
                return el.value
            if el.role in TEXT:
                self.focused = el
            elif el.page == "send":
                w.sent.append(w.at("Mail", "Message").value)
            elif el.page:
                w.page = el.page
        return None

    async def send(self, kind, **data):
        if kind == "computer.command.results":
            r = data["results"][0]
            line = next(c["line"] for c in self.sent if c["cmd_id"] == r["cmd_id"])
            if line.startswith("open ") and r["ok"]:
                folder = self.app == "Finder" and self.world.folder
                r["observed"] = (
                    {"via": "workspace", "open": "folder"}
                    if folder
                    else {"via": "workspace", "open": "app", "opened_app": self.app}
                )
        await super().send(kind, **data)

    def put_back(self, d):
        if d["kind"] == "app":
            return super().put_back(d)
        t, out = d["target"], dict(id=d["id"])
        el = next((c for c in self.world.apps.get(t["app"], []) if c.label == t["label"]), None)
        if el is None:
            return {**out, "outcome": "gone"}
        if el.value != d["expect"]:
            return {**out, "outcome": "conflict", "now": el.value}
        if el.looks:  # takes out the typed end and leaves the rest
            if not el.value.startswith(d["value"]):
                return {**out, "outcome": "conflict", "now": el.value}
            el.looks = el.looks[: len(d["value"])]
        el.value = d["value"]
        return {**out, "outcome": "undone", "now": el.value}

    def read(self, d):
        said = super().read(d)
        if said["facts"]["rich"]:  # restorable for typing at the end (UndoReader.swift)
            _facts, _target, before = self.on(d["cmd"])
            said |= dict(restorable=before is not None, before=before)
        return said

    async def bring(self, app: str):
        """The task starts with this app in front."""
        self.running.add(app)
        self.app, self.focused = app, None
        await self.look()
        await self.state()
        await asyncio.sleep(0.02)

    def copy(self) -> dict:
        w = self.world
        looks = {f"{a}/{c.label} looks": c.looks for a, cs in w.apps.items() for c in cs if c.looks}
        return {**w.values(), **looks, "sent": len(w.sent), "running": sorted(self.running)}


__all__ = ["Control", "Desk", "Planner", "World", "replace"]
