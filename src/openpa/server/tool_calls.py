"""What another program (Claude Code, through `openpa mcp`) may do in the app's session.

It may look, ask for work, stop work and read what its own work did. The user
is asked once before any of that. It can't answer a question, change a
setting, pick the AI, see the user's own tasks, or turn undo off: those
operations do not exist here, and what is not in OPS is refused.
"""

from __future__ import annotations

import asyncio
import uuid
from contextvars import ContextVar

from ..undo import journal as j
from ..undo import receipt
from ..undo.approval import HANDS

OPS = {"observe", "tasks", "task_status", "receipt", "stop", "act", "run_task", "decide", "undo"}
QUERIES = {"observe", "tasks", "task_status", "receipt"}  # the caller waits 10 s for these (mcp.QUERY_TIMEOUT)
ASK_S = 60
MAX_ASKS = 3  # nobody answered: not again and again
# How much a mode can touch. Another program may ask for the same or less.
REACH = {"dry-run": 0, "guide": 0, "background": 1, "drive": 2}

NOT_ALLOWED = (
    "Another program can't do that. Only the user can answer Open PA's questions, change its settings, "
    "or choose the AI, in the Open PA app."
)
WAITING = "Open PA is asking the user whether this program may use it. Try again when they have answered."
SAID_NO = "The user did not allow other programs to use Open PA. They are asked again after Open PA restarts."
NO_ANSWER = "Nobody answered Open PA's question on the screen, so nothing was done. Ask the user to look at Open PA."


NO_WAY_BACK = "Other programs can't use Open PA here, because this app keeps no way back. The user can update Open PA."
NOT_RUNNING = "This program has nothing running in Open PA. It can only stop its own work."

# The program a call came from. The jobs a call starts keep it.
CALLER: ContextVar[tuple[str, str] | None] = ContextVar("openpa_caller", default=None)


def check_mode(wanted: str | None, current: str) -> None:
    if wanted is not None and REACH.get(wanted, 9) > REACH[current]:
        raise ValueError(
            f"Open PA is in {current} mode, and another program can't ask for {wanted}. "
            "The user picks the mode in the Open PA app."
        )


def _name(client) -> str:
    name = receipt.one_line(client, 60).strip() if isinstance(client, str) else ""
    return "".join(c for c in name if c.isprintable() and c not in '"“”') or "no name given"


class Started(dict[int, tuple[str, str] | None]):
    """The tasks other programs started: task id -> which program."""

    def add(self, task_id: int, who: tuple[str, str] | None = None) -> None:
        self.setdefault(task_id, who or CALLER.get())

    def add_all(self, ids) -> None:
        for task_id in ids:
            self.add(task_id)


class OwnTasks:
    """The task list as another program's lines and its AI see it: only that
    program's tasks. A task they add is that program's too."""

    def __init__(self, store, door: ToolDoor):
        self._store, self._door = store, door

    @property
    def _ids(self) -> set[int]:
        return self._door.ids(self._door.at_work())

    def __getattr__(self, name):
        return getattr(self._store, name)

    def add(self, *args, **kw):
        task = self._store.add(*args, **kw)
        self._door.tasks.add(task.id, self._door.at_work())
        return task

    def get(self, task_id):
        return self._store.get(task_id) if task_id in self._ids else None

    def active(self):
        task = self._store.active()
        return task if task is not None and task.id in self._ids else None

    def activate(self, task_id):
        return self._store.activate(task_id) if task_id in self._ids else None

    def done(self, task_id, **kw):
        return self._store.done(task_id, **kw) if task_id in self._ids else None

    def list(self, status=None):
        return [t for t in self._store.list(status) if t.id in self._ids]

    def summary(self, current=""):
        return self._store.summary(current, only=self._ids)


class ToolDoor:
    """One per app session, so a yes ends when the app or its brain restarts."""

    def __init__(self, session):
        self.s = session
        # (name, proof) of each program the user said yes to. Any program can
        # give any name; the proof is a random secret only that one knows.
        self.allowed: set[tuple[str, str]] = set()
        self.refused = False
        self.asks = 0
        self.asking: dict[tuple[str, str], asyncio.Task] = {}
        self._one = asyncio.Lock()
        self.tasks = Started()
        self.kept: list[tuple[str, tuple[str, str] | None]] = []  # their entries in the undo history, oldest first
        self.direct: tuple[str, str] | None = None  # the program whose direct lines run now

    # -- whose work it is: one program never sees, stops or undoes another's

    def ids(self, who) -> set[int]:
        return {i for i, owner in self.tasks.items() if owner == who}

    def at_work(self) -> tuple[str, str] | None:
        """The program whose task or direct lines run now."""
        return self.tasks.get(self.s.current) or CALLER.get()

    def keep(self, name: str) -> None:
        """`name`: the undo history's name of the work that starts now."""
        self.kept.append((name, self.at_work()))

    # -- the user's yes

    async def _ask(self, summary: str, action: str, content: str) -> bool | None:
        """True, False, or None when nobody answered. Only a hand counts: a
        voice can come from a video, or from the program itself."""
        s, key = self.s, uuid.uuid4().hex
        # Not "can't be undone": the card would say so, and an undo is the opposite.
        more = dict(action_class=j.UNSURE, action=action, target="This computer", content=content)
        async with self._one:
            yes = await s.request(
                key, "confirm.request", ASK_S, confirm_id=key, cmd_id=None, summary=summary, countdown_s=ASK_S, **more
            )
        if s.undo.confirm_by.pop(key, None) not in HANDS and yes:
            await s.emit(
                "error", code="needs_click", message="Please click the button. A spoken yes is not enough here."
            )
            return None
        return yes

    async def _may_enter(self, who: tuple[str, str]) -> None:
        name = who[0]
        self.asks += 1
        what = f'Let another program use Open PA? It calls itself "{name}"'
        means = (
            "It gets pictures of your screen and the names of what is on it, and they go to the AI it uses. It can ask for work here, and see and "
            "undo only its own. Open PA still asks you before a risky step. It can't say yes for you, change "
            "settings or turn undo off. This holds until that program or Open PA restarts."
        )
        yes = await self._ask(f"{what}. {means}", what, means)
        if yes:
            self.allowed.add(who)
            self.asks = 0  # the user is there
        elif yes is False:
            self.refused = True

    async def enter(self, op: str, client, proof) -> None:
        who = _name(client), proof if isinstance(proof, str) and len(proof) <= 200 else ""
        if not self.s.undo.wanted:
            raise ValueError(NO_WAY_BACK)
        if who in self.allowed:
            return
        if self.refused:
            raise ValueError(SAID_NO)
        if op == "stop":
            raise ValueError(NOT_RUNNING)
        self.s.here()  # nobody could answer
        asking = self.asking.get(who)
        if asking is None or asking.done():
            if self.asks >= MAX_ASKS:
                raise ValueError(NO_ANSWER)
            asking = self.asking[who] = asyncio.create_task(self._may_enter(who))
        await asyncio.wait([asking], timeout=5 if op in QUERIES else ASK_S + 10)
        if who in self.allowed:
            return
        if not asking.done():
            raise ValueError(WAITING)
        asking.result()  # a fault here is not the user's silence
        raise ValueError(SAID_NO if self.refused else NO_ANSWER)

    def close(self) -> None:
        for task in self.asking.values():
            task.cancel()

    # -- the operations

    async def call(self, op: str, client=None, proof=None, **args):
        if op not in OPS:
            raise ValueError(NOT_ALLOWED)
        s = self.s
        if op == "run_task":
            if args.get("provider") is not None or args.get("decider") is not None:
                raise ValueError(NOT_ALLOWED)
            check_mode(args.get("mode"), s.mode)
            args = {"text": args["text"], "mode": args.get("mode"), "outside": True}
        if op not in ("tasks", "task_status", "receipt", "stop"):
            s.here()  # not behind a locked screen
        await self.enter(op, client, proof)
        who = (_name(client), proof if isinstance(proof, str) else "")
        CALLER.set(who)
        if op in ("act", "run_task") and self._one.locked():
            # A real click could land on that question (both apps refuse it too).
            raise ValueError("busy: Open PA is asking the user something. Wait for their answer.")
        match op:
            case "observe":
                seen = await s.call("observe")
                return {**seen, "tasks": self._mine(seen["tasks"])}
            case "tasks":
                return self._mine(await s.call("tasks"))
            case "task_status":
                self._own(args["id"])
                return await s.call("task_status", id=args["id"])
            case "receipt":
                return self._receipt(self._entry(args.get("id")))
            case "undo":
                return await self._undo(self._entry(args.get("id")), _name(client))
            case "act":
                # File commands too: the user knows this program, and each one
                # asks, because its words name no folder for the limits.
                s.idle()
                self.direct = who
                try:
                    return await s.call("act", lines=args["lines"], files=True, controls_id=args.get("controls_id"))
                finally:
                    self.direct = None
            case "decide":
                return await s.call("decide", questions=args["questions"])
            case "run_task":
                return await s.call("run_task", **args)
            case "stop":
                own = self.ids(who)
                waiting = {e[0] for e in s.list[1]} if s.list is not None else set()
                # A stop ends all that runs and waits, so all of it has to be this program's.
                if not (self.direct == who or s.current in own) or waiting - own:
                    raise ValueError(NOT_RUNNING)
                return await s.call("stop")

    def _mine(self, tasks: list[dict]) -> list[dict]:
        own = self.ids(CALLER.get())
        return [t for t in tasks if t["task_id"] in own]

    def _own(self, task_id) -> None:
        if task_id not in self.ids(CALLER.get()):
            # The user's own too: never say that it exists.
            raise ValueError("unknown task: not started in this app session")

    def _entry(self, task_id) -> str:
        """The undo history's name for a task, or for the last thing done.
        A task that ran again has a newer entry, `<id>-2`."""
        kept = [name for name, who in self.kept if who == CALLER.get()]
        if task_id is None:
            if not kept:
                raise ValueError("no receipt yet: this program has changed nothing in this app session")
            return kept[-1]
        self._own(task_id)
        for name in reversed(kept):
            if name.split("-")[0] == str(task_id):
                return name
        raise ValueError("this task has no receipt: it has not started, or this app keeps none")

    def _receipt(self, name: str) -> dict:
        if self.s.undo.journal is None:
            raise ValueError("the undo history can't be read now")
        r = receipt.build(self.s.undo.journal, name)
        return dict(text=r.as_text(), outcome=r.outcome, changes=len(r.lines), can_undo=r.can_undo)

    async def _undo(self, name: str, client: str) -> dict:
        s = self.s
        s.idle()
        before = self._receipt(name)
        n = before["can_undo"]
        if not n:
            return {**before, "undone": 0}
        many = f"{n} change{'' if n == 1 else 's'}"
        asked = receipt.one_line(receipt.build(s.undo.journal, name).request, 200)
        what = f"Undo {many}"
        yes = await self._ask(f'"{client}" asks to undo {many}. {asked}', what, asked)
        if not yes:
            raise ValueError("The user did not say yes, so nothing was undone.")
        s.idle()  # a task of the user's may have started meanwhile: never stop it for this
        job = await s.start_undo("task", name)
        if job is None:
            raise ValueError("Open PA is still undoing something else. Try again in a moment.")
        await asyncio.wait([job])
        after = self._receipt(name)
        return {**after, "undone": n - after["can_undo"]}
