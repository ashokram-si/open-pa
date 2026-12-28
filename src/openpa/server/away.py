"""A locked screen, or another user at the computer (`screen.lock`).

Nobody the user knows of may be there, and the user sees nothing. So a task
stops before its next step, no picture or button list is taken in or sent, no
question can be answered and nothing new starts. When the screen is back the
task still waits until the user presses Continue (`task.continue`); then it
looks at a fresh picture first. Stop always works, and what already ran is
still written down: results and the undo history keep coming in."""

from __future__ import annotations

import asyncio

LOCKED, PAUSED = "locked", "paused"
REASON = "the screen was locked"
MESSAGE = "The screen is locked. Open PA does nothing until you are back."
CONTINUE = "This task was paused while the screen was locked. Press Continue or Stop in Open PA first."

# Nothing else from the app counts while the screen is locked: what ends work,
# what says how a step already sent ended, and settings with no yes in them.
TAKEN = frozenset(
    "screen.lock client.state computer.command.results computer.input.nack undo.prepared undo.restored reminder.answer undo.keep "
    "receipt.get task.dismiss task.finish live.stop ax.result memory.set routines.set providers.list ollama.cancel".split()
)
# Dropped without a word: these come by themselves, not from the user.
QUIET = frozenset("media.frame.meta ax.elements screen.text draw.event task.continue confirm.reply drive.reply".split())
QUESTIONS = frozenset({"confirm.request", "drive.request"})


class Away:
    def __init__(self, session):
        self.s = session
        self.state: str | None = None  # None: the user is here
        self.back = asyncio.Event()
        self.back.set()
        self.watch: asyncio.Task | None = None

    @property
    def locked(self) -> bool:
        return self.state == LOCKED

    def lock(self) -> None:
        """At once, before anything is awaited: no step may slip through."""
        s = self.s
        if self.watch is not None:
            self.watch.cancel()
            self.watch = None
        first, self.state = self.state is None, LOCKED
        self.back.clear()
        if first:
            s.note_frames_held(REASON)  # no line, picture or answer from before counts any more
        s.drop_audio()
        for key in s.asking:
            s.resolve(key, None)  # withdrawn, not refused: the task asks again after a fresh look
        if s.planning is not None:
            s.planning.interrupt(REASON)

    def unlock(self) -> bool:
        """True when a task waits for Continue."""
        if self.state != LOCKED:
            return self.state is not None
        if not self.s.turn_busy():
            self.go_on()
            return False
        self.state = PAUSED
        self.watch = asyncio.create_task(self._until_idle())
        return True

    def go_on(self) -> None:
        self.state = None
        self.s.held.clear()  # the app let go of every key and button at the lock
        if self.s.planning is not None:
            self.s.planning._held_at = None
        self.s.note_frames_held(self.s.client_hold)
        self.back.set()

    async def _until_idle(self) -> None:
        """Stopped, or it had no step left: then there is nothing to continue."""
        while self.s.turn_busy():
            await asyncio.sleep(0.05)
        if self.state == PAUSED:
            self.go_on()
            await self.tell()

    async def tell(self) -> None:
        await self.s.emit("task.hold", state=self.state or "none")

    async def wait(self, brain=None) -> None:
        """Before each step. The time counts for no limit of the task."""
        while self.state is not None:
            with self.s.user_wait(brain):
                await self.back.wait()

    def close(self) -> None:
        if self.watch is not None:
            self.watch.cancel()
