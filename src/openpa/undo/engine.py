"""Undo a task, newest action first. No AI and no network."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .journal import (
    DONE,
    FAILED,
    KEPT,
    NO_EFFECT,
    PREPARED,
    RUNNING,
    UNDOABLE,
    UNDOING,
    UNDONE,
    UNKNOWN,
    Action,
    Journal,
)
from .said import said, say

CONFLICT, NOT_POSSIBLE = "conflict", "not_possible"
LAST_IS_FINAL = said(
    "why.last_final", 'The last change can\'t be undone. Say "undo everything" to undo what came before it.'
)
KEPT_TOO = said("why.kept_too", "A newer change to the same thing was kept, so this was kept too.")
NOT_SURE = said("why.not_sure", "We can't tell if this happened.")
FINAL_TOO = said("why.final", "This can't be undone.")


@dataclass
class RowResult:
    action: str
    kind: str
    outcome: str  # undone | conflict | not_possible | unknown
    reason: str = ""
    ours: Any = None  # what we left there
    now: Any = None  # what is there now

    def as_dict(self) -> dict[str, Any]:
        out = {k: v for k, v in self.__dict__.items() if v is not None and v != ""}
        how = say(self.reason)
        return {**out, "say": how} if how else out


@dataclass
class Report:
    task: str
    rows: list[RowResult] = field(default_factory=list)
    stopped: bool = False  # something was left as it is; its row says why

    @property
    def undone(self) -> int:
        return sum(r.outcome == UNDONE for r in self.rows)


class Conflict(Exception):
    """The thing changed since we left it. Nothing was touched."""

    def __init__(self, reason: str, ours: Any = None, now: Any = None):
        super().__init__(reason)
        self.reason, self.ours, self.now = reason, ours, now


def overlap(a: tuple, b: tuple) -> bool:
    n = min(len(a), len(b))
    return a[:n] == b[:n]


async def _call(fn: Callable, *args: Any) -> Any:
    out = fn(*args)
    return await out if inspect.isawaitable(out) else out


class UndoEngine:
    """`handlers` maps the first part of an action's kind (`file` in
    `file.move`) to an object with:

    undo(action)   put it back; raise Conflict before touching anything if the
                   thing changed since
    check(action)  look at the real state: DONE, FAILED (did not happen) or
                   UNKNOWN, or (state, facts to save)
    touches(action)  optional: the things it changed, each as a tuple such as
                   ("file", "/", "Users", "sam"). A tuple that starts another
                   one contains it, as a folder contains a file.

    When something can't be put back, older changes to the same things stay
    too, and everything else is still undone. Without `touches`, older changes
    by any handler stay.
    """

    def __init__(self, journal: Journal, handlers: dict[str, Any], ready: Callable | None = None):
        self.journal, self.handlers = journal, handlers
        self.ready = ready  # awaited before each step of an undo

    def _handler(self, action: Action) -> Any:
        return self.handlers.get(action.kind.split(".", 1)[0])

    async def undo_last(self, task: str | None = None) -> Report | None:
        """Undo the newest change (of `task`), or say that it can't be undone."""
        if task:
            return await self._undo(task, 1)
        newest = self.journal.last_change()
        return await self._undo(newest.task, 1) if newest else None

    async def undo_task(self, task: str | None = None) -> Report | None:
        task = task or self.journal.last_task()
        return await self._undo(task, None) if task else None

    async def _undo(self, task: str, limit: int | None) -> Report:
        report = Report(task)
        kept: list[tuple] = []  # what older changes must leave alone; () is everything
        for action in reversed(self.journal.task(task)):
            if limit is not None and report.undone >= limit:
                break
            if self.ready is not None:
                await self.ready()
            if action.state in (PREPARED, RUNNING, UNDOING, UNKNOWN):
                action = await self.settle(action)
            if action.state in (FAILED, UNDONE, KEPT) or action.klass == NO_EFFECT:
                continue
            if action.state == UNKNOWN:
                report.rows.append(RowResult(action.id, action.kind, UNKNOWN, NOT_SURE))
                report.stopped = True
                if limit is not None:
                    break
                kept += self._touches(action)
                continue
            handler = self._handler(action)
            if action.klass != UNDOABLE or handler is None:
                if limit is not None:
                    # "Undo that" is about the newest change. Undoing an older
                    # one instead would surprise the user.
                    report.rows.append(RowResult(action.id, action.kind, NOT_POSSIBLE, LAST_IS_FINAL))
                    report.stopped = True
                    break
                report.rows.append(RowResult(action.id, action.kind, NOT_POSSIBLE, FINAL_TOO))
                continue
            things = self._touches(action)
            if any(overlap(a, b) for a in things for b in kept):
                kept += things
                report.rows.append(RowResult(action.id, action.kind, CONFLICT, KEPT_TOO))
                continue
            row = await self._undo_one(action, handler)
            report.rows.append(row)
            if row.outcome != UNDONE:
                report.stopped = True
                if limit is not None:
                    break
                kept += things
        return report

    def _touches(self, action: Action) -> list[tuple]:
        find = getattr(self._handler(action), "touches", None)
        return (find(action) if find else None) or [()]

    async def _undo_one(self, action: Action, handler: Any) -> RowResult:
        await asyncio.to_thread(self.journal.mark, action.id, UNDOING)
        try:
            await _call(handler.undo, action)
        except Conflict as e:
            await asyncio.to_thread(self.journal.mark, action.id, DONE)
            return RowResult(action.id, action.kind, CONFLICT, e.reason, e.ours, e.now)
        except Exception as e:  # noqa: BLE001 - look at the real state instead of guessing
            settled = await self.settle(self.journal.get(action.id))
            if settled.state != UNDONE:
                return RowResult(action.id, action.kind, UNKNOWN, str(e) or type(e).__name__)
            return RowResult(action.id, action.kind, UNDONE)
        await asyncio.to_thread(self.journal.mark, action.id, UNDONE)
        return RowResult(action.id, action.kind, UNDONE)

    # -- after a crash

    async def settle(self, action: Action) -> Action:
        """Bring an unfinished action in line with what is really there. It
        never repeats the action."""
        if action.state == PREPARED:
            return await asyncio.to_thread(self.journal.mark, action.id, FAILED, note="never started")
        handler = self._handler(action)
        real = await _call(handler.check, action) if handler else UNKNOWN
        real, found = real if isinstance(real, tuple) else (real, {})
        if action.state == UNDOING:
            # check() speaks about the action: FAILED means its effect is gone.
            state = {DONE: DONE, FAILED: UNDONE}.get(real, UNKNOWN)
        else:
            state = real
        return (
            action if state == action.state else await asyncio.to_thread(self.journal.mark, action.id, state, **found)
        )

    async def recover(self, skip: Callable[[str], bool] = lambda _task: False) -> dict[str, list[Action]]:
        """Run at start. Returns the interrupted tasks and their actions, so
        the user can choose to undo or keep each one. `skip`: tasks that are
        running right now."""
        tasks: dict[str, list[Action]] = {}
        for action in self.journal.unfinished():
            if skip(action.task):
                continue
            await self.settle(action)
            tasks.setdefault(action.task, [])
        return {t: self.journal.task(t) for t in tasks}

    def keep(self, task: str) -> None:
        """Leave an interrupted task as it is."""
        for action in self.journal.task(task):
            if action.state == UNKNOWN:
                self.journal.mark(action.id, KEPT)
