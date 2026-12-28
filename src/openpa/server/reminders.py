"""Set and cancel a reminder through the app, which gives it to the system.

The app is connected only while a task runs, so the brain could not ring
later. The system rings, also after a restart or when Open PA is closed.
Every reminder is in the undo history; undo cancels it.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from contextlib import suppress
from datetime import datetime

from ..instant import InstantError
from ..instant_reminders import when
from ..undo import journal as j
from ..undo.engine import Conflict

CAPABILITY = "reminders"
SET_S = 60.0  # the first time, the system asks the user whether Open PA may notify
CANCEL_S = 8.0
REFUSED = "The system does not let Open PA send notifications, so nothing was set. Allow them for Open PA in System Settings > Notifications, then ask again."
FAILED = "The reminder could not be set."
UNSURE = "I can't tell if the reminder was set. Please check, or set it again."


async def _ask(s, do: str, reminder: str, timeout: float, **more) -> str:
    rid = uuid.uuid4().hex
    reply = await s.request("reminder:" + rid, "reminder.ask", timeout, id=rid, do=do, reminder=reminder, **more)
    return reply.get("outcome", "") if isinstance(reply, dict) else ""


async def set_one(s, intent) -> str:
    """Journal it, set it, and return the sentence for the user."""
    if not intent.at:
        raise InstantError(intent.text)
    undo = s.undo
    if not undo.on or undo.journal is None or undo.key is None:
        raise InstantError("The undo history can't be saved now, so nothing was set.")
    journal, reminder = undo.journal, uuid.uuid4().hex
    data = {"at": intent.at, "text": intent.text, "reminder": reminder}
    row = (await asyncio.to_thread(journal.prepare, undo.key, "reminder.set", j.UNDOABLE, data)).id
    await asyncio.to_thread(journal.mark, row, j.RUNNING)
    try:
        got = await _ask(s, "set", reminder, SET_S, at=intent.at, text=intent.text)
        if got not in ("set", "refused", "failed"):
            # No answer: take it back, so that it can't ring without being in the history.
            got = "failed" if await _ask(s, "cancel", reminder, CANCEL_S) in ("cancelled", "gone") else ""
    except BaseException:  # a stop, or the app went away
        with suppress(Exception):
            journal.mark(row, j.UNKNOWN)
        with suppress(Exception):
            await s.emit("reminder.ask", id=uuid.uuid4().hex, do="cancel", reminder=reminder)
        raise
    state = {"set": j.DONE, "refused": j.FAILED, "failed": j.FAILED}.get(got, j.UNKNOWN)
    await asyncio.to_thread(journal.mark, row, state)
    if state != j.DONE:
        raise InstantError({"refused": REFUSED, "failed": FAILED}.get(got, UNSURE))
    at = when(datetime.fromtimestamp(intent.at), datetime.now())
    return f"I'll remind you {at}: {intent.text}." if intent.text else f"The timer rings {at}."


class ReminderHandler:
    """For the undo engine: cancels a reminder that has not rung yet."""

    def __init__(self, session):
        self.s = session

    def touches(self, action: j.Action) -> list[tuple]:
        return [("reminder", action.data.get("reminder") or action.id)]

    def check(self, _action: j.Action) -> str:
        return j.UNKNOWN  # only the app can look, and it may not be there yet

    async def undo(self, action: j.Action) -> None:
        if action.data.get("at", 0) <= time.time():
            raise Conflict("The reminder has already rung.")
        if CAPABILITY not in self.s.capabilities:
            raise Conflict("This app can't cancel reminders.")
        match await _ask(self.s, "cancel", action.data["reminder"], CANCEL_S):
            case "cancelled":
                return
            case "gone":
                raise Conflict("The reminder isn't there any more.")
        raise RuntimeError("The app didn't say what happened.")
