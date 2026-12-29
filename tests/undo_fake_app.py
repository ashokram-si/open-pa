"""A stand-in for the Mac app: real WebSocket frames, a few fields kept in
memory, and the undo messages answered as the app answers them. Nothing on
this computer is read, clicked or typed into."""

import asyncio
import json
import time
from contextlib import asynccontextmanager
from unittest.mock import patch

from test_protocol_spec import errors
from test_server import frame, send
from ws_test_server import APP_OWNER_TOKEN, owner_fields, socket_dir, ws_connection

from openpa.commands import Command, parse_line
from openpa.config import Config
from openpa.decide.fake import FakeDecider
from openpa.providers.fake import FakeProvider
from openpa.server import Hub


class Planner(FakeProvider):
    """Writes `turns[i]` in turn i (the last one again after that)."""

    def __init__(self, turns):
        super().__init__([])
        self.turns, self.seen = turns, []

    async def stream(self, messages, *a, **kw):
        self.seen.append("\n".join(str(m.content) for m in messages))
        for line in self.turns[min(len(self.seen), len(self.turns)) - 1]:
            yield line + "\n"


class App:
    def __init__(self, ws, session, hub):
        self.ws, self.s, self.hub = ws, session, hub
        self.fields = {"Title": ""}
        self.focus = "Title"
        self.button = {"role": "AXButton", "label": "Next"}  # what a click lands on
        self.facts = {}  # over the ones a field would give
        self.running = {"Notes"}
        self.ran = None  # the last command that finished here
        self.pids = {}  # name: (process number, start time) of a copy opened here
        self.app = "Notes"
        self.events, self.sent, self.confirms, self.prepared, self.restores = [], [], [], [], []
        self.yes, self.by = True, "click"
        # A test may answer these itself: return True when it did.
        self.on_prepare = self.on_command = self.on_confirm = self.on_restore = lambda _d: None
        self.opened = None  # what a result says about the app it opened, over the truth
        self.seq = 17
        self.acted = None  # when the first command came
        self.waiting = []

    # -- the wire

    async def listen(self):
        async for raw in self.ws:
            e = json.loads(raw)
            assert not errors(e), (e, errors(e))
            self.events.append(e)
            d = e["data"]
            match e["type"]:
                case "undo.prepare":
                    self.prepared.append(d)
                    if not await _maybe(self.on_prepare(d)):
                        await self.send("undo.prepared", **self.read(d))
                case "computer.commands":
                    self.acted = self.acted or time.perf_counter()
                    for c in d["cmds"]:
                        self.sent.append(c)
                        if not await _maybe(self.on_command(c)):
                            await self.do(c)
                case "confirm.request":
                    self.confirms.append(d)
                    if not await _maybe(self.on_confirm(d)):
                        await self.answer(d, self.yes, self.by)
                case "undo.restore":
                    self.restores.append(d)
                    if not await _maybe(self.on_restore(d)):
                        await self.send("undo.restored", **self.put_back(d))
                case "screen.text.get":
                    await self.answer_text(d)
                case "reminder.ask":
                    await self.answer_reminder(d)
            for check, future in self.waiting[:]:
                if not future.done() and check(e):
                    future.set_result(d)

    async def send(self, kind, **data):
        await send(self.ws, kind, **data)

    async def answer(self, d, yes=True, by="click"):
        await self.send("confirm.reply", confirm_id=d["confirm_id"], approved=yes, **({"by": by} if by else {}))

    def until(self, kind, timeout=5, **fields):
        """The next such event. Ask for it before causing it."""
        future = asyncio.get_running_loop().create_future()
        self.waiting.append((lambda e: e["type"] == kind and fields.items() <= e["data"].items(), future))

        async def wait():
            try:
                async with asyncio.timeout(timeout):
                    return await future
            except TimeoutError:
                last = [(e["type"], e["data"]) for e in self.events[-12:]]
                raise AssertionError(f"no {kind} {fields}; last: {last}") from None

        return asyncio.ensure_future(wait())

    # -- what the app sees and does

    def target(self, label, role="AXTextField", app=None):
        app = app or self.app
        return dict(app=app, bundle="com.x." + app, pid=4, started=1.5, window="Note", role=role, label=label,
                    identifier="", path="0.1")  # fmt: skip

    def place(self, name):
        """An app as a target: its path on disk says which one, and its process which copy."""
        pid, started = self.pids.get(name, (None, None))
        return {**self.target(name, "AXApplication", name), "window": "", "label": "", "path": "", "pid": pid,
                "started": started, "identifier": f"/Applications/{name}.app"}  # fmt: skip

    def parsed(self, cmd):
        return parse_line(cmd["line"], width=128, height=96)

    def on(self, cmd):
        """(facts, target, before) for a line."""
        c = self.parsed(cmd)
        assert isinstance(c, Command), cmd
        base = dict(role="AXTextField", label=self.focus, password=False, rich=False, search=False, editor=False)
        if c.verb == "open":
            name = c.args["text"]
            up = name in self.running
            return {**base, "label": name, "role": "", "was_running": up}, self.place(name), up
        if c.verb in ("click", "double"):
            value = self.fields.get(self.button["label"])
            return {**base, **self.button}, self.target(self.button["label"], self.button["role"]), value
        return {**base, **self.facts}, self.target(self.focus), self.fields.get(self.focus)

    def read(self, d):
        facts, target, before = self.on(d["cmd"])
        ok = before is not None and not facts["password"] and not facts["rich"]
        return dict(id=d["id"], restorable=ok, facts=facts, target=target, before=before if ok else None)

    def run(self, c):
        """Do it, and say what is there now."""
        cmd = self.parsed(c)
        if cmd.verb == "type":
            self.fields[self.focus] = self.fields.get(self.focus, "") + cmd.args["text"]
            return self.fields[self.focus]
        if cmd.verb == "open":
            name = cmd.args["text"]
            self.running.add(name)
            self.pids[name] = (500 + len(self.pids), 1798351420.5)
            return True
        if cmd.verb == "click" and isinstance(self.fields.get(self.button["label"]), bool):
            self.fields[self.button["label"]] = not self.fields[self.button["label"]]
            return self.fields[self.button["label"]]
        return None

    async def do(self, c, ok=True, error=None, outcome="done"):
        after = self.run(c) if ok else None
        self.ran = c["cmd_id"]
        await self.look()
        await self.result(c, ok, error, outcome if ok else "failed", after)
        await self.state()

    async def look(self):
        """A fresh picture of the screen."""
        self.seq += 1
        await self.ws.send(frame(self.seq, color=(self.seq * 7 % 255, 90, 90)))
        await self.send("media.frame.meta", seq=self.seq, display=7)

    async def result(self, c, ok=True, error=None, outcome="done", after=None):
        r = dict(cmd_id=c["cmd_id"], at=1, ok=ok)
        if error:
            r["error"] = error
        if c.get("journal_id"):
            r["undo"] = dict(id=c["journal_id"], outcome=outcome, **({} if after is None else {"after": after}))
            cmd = self.parsed(c)
            if cmd.verb == "open" and outcome == "done" and after is True:
                r["undo"]["target"] = self.opened or self.place(cmd.args["text"])
        await self.send("computer.command.results", results=[r])

    def put_back(self, d):
        label, out = d["target"]["label"], dict(id=d["id"])
        if d["kind"] == "app":
            t = d["target"]
            label, now = t["app"], self.place(t["app"])
            if label not in self.running or now["identifier"] != t["identifier"]:
                return {**out, "outcome": "gone", "now": False}
            if t["pid"] is None or t["started"] is None:
                return {**out, "outcome": "conflict", "now": True}
            if (t["pid"], t["started"]) != (now["pid"], now["started"]):
                return {**out, "outcome": "gone"}
            if d["value"] is False:
                self.running.discard(label)
                self.pids.pop(label)
            return {**out, "outcome": "undone", "now": d["value"]}
        if label not in self.fields:
            return {**out, "outcome": "gone"}
        if self.fields[label] != d["expect"]:
            return {**out, "outcome": "conflict", "now": self.fields[label]}
        self.fields[label] = d["value"]
        return {**out, "outcome": "undone", "now": d["value"]}

    # -- helpers

    async def answer_reminder(self, d):
        raise AssertionError("this app has no reminders")

    def planner_used(self):
        return bool(self.hub.planner.seen)

    async def ask(self, text, turns=None, timeout=5, state=None):
        """Say it, and wait for the task's receipt. With `turns` the AI plans
        it, also when Open PA could do it without one (instant_files)."""
        if turns is None:
            return await self._ask(text, None, timeout, state)
        with patch("openpa.instant_files.match", return_value=None):
            return await self._ask(text, turns, timeout, state)

    async def _ask(self, text, turns, timeout, state):
        if turns is not None:
            self.plan(turns)
        receipt = self.until("receipt.show", timeout)
        done = self.until("computer.label.updated", timeout, label="Listening")
        # The picture first, and only then the request: else a busy computer
        # starts the task on the blank picture from the start.
        await self.look()
        assert await self.s.ring.wait_for(lambda f: f.seq >= self.seq, 5), "the picture did not arrive"
        await self.send("input.text.append", text=text)
        got = (await receipt)["receipt"]
        if state is None:
            await done
        return got

    def plan(self, turns):
        self.planner = Planner(turns)
        self.hub.planner = self.planner

    async def state(self, app=None, **more):
        self.app = app or self.app
        more.setdefault("ax_focus", {"role": "AXTextField", "title": self.focus})
        if self.ran:
            more.setdefault("front_after_cmd", self.ran)
        await self.send("client.state", held=[], frontmost_app=self.app, pointer={"x": 1, "y": 1}, **more)

    def kinds(self, name):
        return [e["data"] for e in self.events if e["type"] == name]

    def lines(self):
        """Lines sent, without the ones that change nothing."""
        return [c["line"] for c in self.sent if not c["line"].startswith(("say", "done"))]

    @property
    def journal(self):
        return self.hub.undo.journal


async def _maybe(x):
    return await x if asyncio.iscoroutine(x) else x


def make_hub(monkeypatch, data_dir, risk=0.0):
    cfg = Config(provider="openrouter:test/planner", decider="openrouter:test/judge", stt="fake:search")
    cfg.data_dir = str(data_dir)
    cfg.app_response_timeout_s = 0.2
    hub = Hub(cfg, owner_token=APP_OWNER_TOKEN)
    hub.planner = Planner([['done "ok"']])
    hub.decider = FakeDecider({"risk": risk})
    monkeypatch.setattr("openpa.server.session.get_provider", lambda *_: hub.planner)
    monkeypatch.setattr("openpa.server.session.get_decider", lambda *_: hub.decider)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")  # stand-in: a task's start checks a key is set
    return hub


@asynccontextmanager
async def app(monkeypatch, data_dir, hub=None, risk=0.0, setup=None, kind=App, **create):
    hub = hub or make_hub(monkeypatch, data_dir, risk)
    create = {"mode": "background", "capabilities": ["undo"], "platform": "macos", **create}
    with socket_dir() as tmp:
        async with ws_connection(hub.websocket, tmp + "/ws") as ws:
            a = kind(ws, None, hub)
            if setup:
                setup(a)
            listening = asyncio.create_task(a.listen())
            created = a.until("session.created")
            await a.send(
                "session.create", modes=["dry-run", "background", "drive", "guide"], **owner_fields(), **create
            )
            a.created = await created
            a.s = next(iter(hub.sessions)) if hub.sessions else None
            while a.s is None:
                await asyncio.sleep(0.001)
                a.s = next(iter(hub.sessions), None)
            await a.ws.send(frame())
            await a.send("media.frame.meta", seq=17, display=7)
            await a.state()
            await a.s.ring.wait_first()
            await asyncio.sleep(0.02)
            try:
                yield a
            finally:
                if listening.done() and not listening.cancelled() and listening.exception():
                    raise listening.exception()
                listening.cancel()
