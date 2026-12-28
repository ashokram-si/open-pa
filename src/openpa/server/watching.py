"""Look at the screen until some words are there, or are gone.

Everything stays on this computer: the names of the controls the app lists,
and the words it reads in the picture (screen_text.py). No model, no command.
"""

from __future__ import annotations

import asyncio

from .. import screen_text
from ..commands import element_name
from ..instant_watch import lasting, shows

READ_EVERY_S = 3.0  # reading a picture takes the Mac about 70 ms
READ_ANYWAY_S = 30.0  # also when no frame said it changed
OWN = "Open PA"  # its own window shows the request


class Watch:
    def __init__(self, session, intent):
        self.s, self.what, self.gone, self.seconds = session, intent.text, intent.gone, intent.at
        self.over = False  # the user asked for something else
        self.looks = 0
        self._read_at = None
        self._changed = True
        self._read = None  # the words of the last reading, None before one

    def end(self) -> None:
        self.over = True
        self.s.ring.notify()

    def _table(self, frame):
        """Names and values in the app in front, or None when they aren't known for this frame."""
        t = self.s.elements.for_frame(frame.width, frame.height)
        if t is None or t.frame_seq < frame.seq or self.s.state.get("frontmost_app") == OWN:
            return None
        return [str(x) for e in t.elements.values() for x in (element_name(e), e.get("value")) if x], t.truncated

    async def _words(self, frame):
        """The words in the picture; the last ones while nothing changed."""
        now = asyncio.get_running_loop().time()
        since = None if self._read_at is None else now - self._read_at
        if since is not None and since < (READ_EVERY_S if self._changed else READ_ANYWAY_S):
            return self._read if not self._changed else None
        self._read_at = now
        key = f"watch{frame.seq}"
        reply = await self.s.request("text:" + key, "screen.text.get", screen_text.WAIT_S, id=key, frame_seq=frame.seq)
        rows = reply.get("lines") if isinstance(reply, dict) else None
        rows = [r["text"] for r in rows or () if isinstance(r, dict) and isinstance(r.get("text"), str)]
        # No words at all is also what the app answers when a newer picture came: ask again.
        self._read, self._changed = (rows, False) if rows else (None, True)
        return self._read

    async def _there(self, frame) -> bool | None:
        """None: not known. Something is only gone when all of the screen was looked at."""
        table = self._table(frame)
        if table is not None and shows(self.what, table[0]):
            return True
        if screen_text.CAPABILITY in self.s.capabilities:
            words = await self._words(frame)
            return None if words is None else shows(self.what, words)
        return None if table is None or not table[0] or table[1] else False

    async def run(self, started) -> str:
        """The sentence for the user. `started`: called once with the first one."""
        loop = asyncio.get_running_loop()
        end, seq, missed, told = loop.time() + self.seconds, -1, 0, False
        while not self.over:
            await self.s.away.wait()  # locked: nothing is looked at
            left = end - loop.time()
            if left <= 0:
                break
            frame = await self.s.ring.wait_for(lambda f, seq=seq: self.over or f.seq > seq, min(left, 5.0))
            if self.over or frame is None:
                continue
            frame = self.s.ring.newest()
            self._changed |= any(f.changed for f in self.s.ring.latest(8) if f.seq > seq)
            seq = frame.seq
            if self.s.frame_hold(frame) is not None:
                continue
            await self.s.elements.wait_for(frame.seq, frame.width, frame.height)
            there = await self._there(frame)
            if there is None or self.s.frame_hold(frame) is not None:
                continue
            self.looks += 1
            missed = 0 if there else missed + 1
            if not told:
                told = True
                if there is not self.gone:
                    return f"“{self.what}” is {'not' if self.gone else 'already'} on the screen."
                verb = "disappears" if self.gone else "appears"
                await started(f"I'll tell you when “{self.what}” {verb}. I'm watching for {lasting(self.seconds)}.")
            elif there and not self.gone:
                return f"“{self.what}” is on the screen."
            elif self.gone and missed >= 2:  # one look can fall in the middle of a redraw
                return f"“{self.what}” is no longer on the screen."
        if self.over:
            return f"I stopped watching for “{self.what}”."
        if not self.looks:
            return f"I could not read the screen, so I can't say anything about “{self.what}”."
        return f"“{self.what}” {'is still there' if self.gone else 'did not appear'} after {lasting(self.seconds)}. I stopped watching."
