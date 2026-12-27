"""Waits that only cost time are gone (S02); every check they stood for stays.

- a scroll needs no button list: it never waits for one. A click, a key and
  typing still do.
- the button list may prove a task done before the picture is sent: then
  neither the check nor the planner gets one.

What is not cut: the wait for new pixels after an action, however still the
screen is.

No model calls and no OS input.
"""

import asyncio
import json

import pytest
from test_elements import FIELD, SEARCH, SEND, client, payload
from test_server import frame, send, until
from test_table_proof import MENU_REPLIES, MENU_TASK, menu_world, run_task

from openpa.brain import table_proof
from openpa.brain.loop import without_copies
from openpa.providers.fake import FakeProvider
from openpa.server.session import HEADER
from openpa.types import Frame

W, H = 1280, 800


# ------------------------------------------------------------ a slow app
def seen_after_find(shows_at):
    """What the planner is shown on the turn after `press cmd+f`, in an app
    that redraws the same picture at once and shows its find bar `shows_at`
    seconds later (None: never)."""
    old, new = frame(color="white")[13:], frame(color="blue")[13:]
    pictures = []

    class Planner(FakeProvider):
        async def stream(self, messages, *, images=(), **kw):
            pictures.append(images[-1].jpeg)
            yield "press cmd+f\n" if len(pictures) == 1 else 'done "the find bar is open"\n'

    async def go(patch):
        patch.setattr("openpa.server.session.get_provider", lambda *_: Planner())
        async with client(decider="fake") as (ws, s):
            await send(ws, "ax.elements", **payload(FIELD, SEARCH))
            await send(ws, "input.text.append", text="open the find bar")

            async def show(seq, picture, at):
                await asyncio.sleep(at)
                await ws.send(HEADER.pack(1, 0.5 + seq, seq) + picture)
                await send(ws, "media.frame.meta", seq=seq, display=7, changed_rect=[10, 10, 60, 20])

            shows = []
            while True:
                event = json.loads(await ws.recv())
                if event["type"] == "computer.commands":
                    c = event["data"]["cmds"][0]
                    await send(ws, "computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=True)])
                    if c["line"].startswith("press"):
                        shows.append(asyncio.create_task(show(18, old, 0.05)))
                        if shows_at is not None:
                            shows.append(asyncio.create_task(show(19, new, shows_at)))
                elif event["type"] == "task.updated" and event["data"].get("state") in ("done", "failed", "stopped"):
                    await asyncio.gather(*shows)
                    return event["data"]["state"]

    async def bounded(patch):
        async with asyncio.timeout(15):
            return await go(patch)

    with pytest.MonkeyPatch.context() as patch:
        # The check never says done here: the picture the planner gets is the question.
        patch.setenv("OPENPA_FAKE_ANSWERS", json.dumps({"risk": 0, "step_done": 0.1}))
        state = asyncio.run(bounded(patch))
    return state, [("old" if p == old else "new" if p == new else "other") for p in pictures]


def test_a_slow_app_is_looked_at_after_it_reacted_not_before():
    """A redraw of the same picture, then 0.8 s of stillness: not the app's
    answer. (Ending the wait there, once the screen was still for 0.3 s,
    planned the next step on the old screen. It was tried and taken back.)"""
    _, pictures = seen_after_find(0.8)
    assert len(pictures) >= 2 and pictures[1] == "new"


def test_an_app_that_never_shows_the_change_is_not_called_done():
    state, pictures = seen_after_find(None)
    assert state != "done" and pictures[1] == "old"


# ------------------------------------------------------------ the button list
def acts(lines, monkeypatch):
    """The frames a wait for the button list named while `lines` ran, and the
    lines the client got. The newest picture's list never comes."""

    async def go():
        async with client() as (ws, s):
            await send(ws, "ax.elements", **payload(FIELD, SEARCH, SEND))
            await ws.send(frame(seq=18))
            await send(ws, "bad")
            await until(ws, "error")
            asked, real = [], s.elements.wait_for

            async def wait_for(seq, *a, **kw):
                asked.append(seq)
                return await real(seq, *a, **kw)

            monkeypatch.setattr(s.elements, "wait_for", wait_for)
            work, ran = asyncio.create_task(s.call("act", lines=lines)), []
            while len(ran) < len(lines):
                event = json.loads(await ws.recv())
                if event["type"] == "confirm.request":
                    await send(ws, "confirm.reply", confirm_id=event["data"]["confirm_id"], approved=True)
                elif event["type"] == "computer.commands":
                    c = event["data"]["cmds"][0]
                    ran.append(c["line"])
                    await send(ws, "computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=True)])
            await work
            return asked, ran

    async def bounded():
        async with asyncio.timeout(10):
            return await go()

    return asyncio.run(bounded())


def test_a_scroll_waits_for_no_button_list_and_everything_else_does(monkeypatch):
    scroll, click = "scroll 50 50 0 -3", "click 50 14"
    assert acts([scroll], monkeypatch) == ([], [scroll])
    asked, ran = acts([scroll, click], monkeypatch)
    assert ran == [scroll, click] and asked  # the click beside it was looked up
    asked, _ = acts(["press cmd+f"], monkeypatch)
    assert len(asked) == 2


# ------------------------------------------------------------ the proof first
def raced(holds, monkeypatch, shadow=False):
    monkeypatch.setattr(table_proof, "SHADOW", shadow)
    asked = []

    async def decide():
        asked.append(1)
        return []

    async def table():
        return "the list is here"

    proved, _ = asyncio.run(table_proof.race(decide, table, lambda t: None if holds else "no", lambda **kw: None))
    return proved, len(asked)


def test_a_list_that_already_proves_it_sends_no_picture(monkeypatch):
    assert raced(True, monkeypatch) == (True, 0)


def test_a_task_the_list_proves_asks_nobody_again(monkeypatch):
    """The finished task ends with no third planner request and no step_done:
    the list that shows it came before the picture's check."""
    monkeypatch.setattr(table_proof, "SHADOW", False)
    logs = []

    def list_first(brain):
        real = brain._settle

        async def settle_then_list():
            out = await real()
            await asyncio.sleep(0.1)  # the list for the new picture is in
            return out

        brain._settle = settle_then_list

    ran, end, planner = run_task(monkeypatch, MENU_TASK, MENU_REPLIES, world=menu_world, logs=logs, on_brain=list_first)
    assert end["state"] == "done" and ran == ["press #5", "press #7"]
    assert len(planner.calls) == 2
    asked = [e for e in logs if e["type"] == "decision" and "step_done" in str(e)]
    assert len(asked) <= 1  # after the first press only, which proved nothing


def test_a_list_that_proves_nothing_still_asks(monkeypatch):
    assert raced(False, monkeypatch) == (False, 1)
    assert raced(True, monkeypatch, shadow=True) == (False, 1)


# ------------------------------------------------------------ the pictures
def test_the_same_picture_is_sent_once_and_the_newest_always():
    a, b, c, d = (Frame(j, W, H, t) for t, j in enumerate((b"1", b"1", b"2", b"1")))
    assert without_copies([a, b, c, d]) == [b, c, d]
    assert without_copies([a, b])[-1] is b and without_copies([d]) == [d] and without_copies([]) == []
