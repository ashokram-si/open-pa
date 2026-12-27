"""freefall 3397: in Drive, after a click was refused as stale, the next key
was refused too. The refused line was never posted, so no report from the
client would ever name it, and every older report counted as out of date."""

from __future__ import annotations

import asyncio

import pytest
from brain_host import as_brain_host
from test_drive_keys_front import client
from test_server import send

from openpa.commands import parse_line


@pytest.mark.parametrize(
    "stale, in_front, refused",
    [
        (True, "Notes", False),  # asked: the same app is still in front
        (True, "Mail", True),  # another app came forward
        (True, None, True),  # no answer: still refused
        (False, "Notes", True),  # a line that did run: its own report is needed
    ],
)
def test_the_app_in_front_is_asked_for_after_a_stale_refusal(monkeypatch, stale, in_front, refused):
    as_brain_host(monkeypatch, "macos")

    async def run():
        async with client("drive", platform="macos", drive_consent=True) as (ws, s):
            await send(ws, "client.state", held=[], frontmost_app="Notes")
            for _ in range(100):
                if s.state.get("frontmost_app") == "Notes":
                    break
                await asyncio.sleep(0.01)
            s.capabilities.add("ax.query")
            asked = []

            async def window_query(timeout=0.5):
                asked.append(timeout)
                return {"app": in_front, "windows": []} if in_front else None

            monkeypatch.setattr(s, "window_query", window_query)
            b = s.brain(planning=True)
            b._key_app = "Notes"
            await asyncio.sleep(0.01)
            b._note_focus_moved(stale=stale)
            out = await b.keys_elsewhere(parse_line("press cmd+s", width=128, height=96))
            assert len(asked) == (1 if stale else 0)
            return out

    assert asyncio.run(run()) is refused
