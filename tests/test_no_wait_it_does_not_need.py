"""Waits that only cost time are gone (S02); every check they stood for stays.

- a redraw that changed no pixel is the app's answer to a key: wait for the
  screen to stay still, not the whole 1.5 s. After a click or Return, whose
  "nothing changed" is a finding, the full wait stays.
- a scroll needs no button list: it never waits for one. A click, a key and
  typing still do.
- the button list may prove a task done before the picture is sent: then
  neither the check nor the planner gets one.

No model calls and no OS input.
"""

import asyncio
import json

import pytest
from test_act_or_wait import Always
from test_elements import FIELD, SEARCH, SEND, client, payload
from test_server import frame, send, until
from test_table_proof import MENU_REPLIES, MENU_TASK, menu_world, run_task

from openpa.brain import settle, table_proof
from openpa.brain.loop import without_copies
from openpa.brain.settle import ActOrWait
from openpa.capture.ring import FrameRing
from openpa.clock import SessionClock
from openpa.commands import parse_line
from openpa.types import Frame

W, H = 1280, 800
BAR = [900, 60, 300, 40]


# ------------------------------------------------------------ the reaction
def settled(*events, redraw_ends, before=()):
    """(the wait, seconds) for frames at (seconds after the action, area, new pixels)."""

    async def go():
        ring, clock = FrameRing(32), SessionClock()

        def push(area, changed):
            ring.push(Frame(b"x", W, H, clock.now(), changed=changed, meta={"changed_rect": area}))

        for area, changed in before:
            push(area, changed)
            await asyncio.sleep(0.01)
        t0 = clock.now()

        async def draw():
            for at, area, changed in events:
                await asyncio.sleep(max(0, at - (clock.now() - t0)))
                push(area, changed)

        drawing = asyncio.create_task(draw())
        out = await ActOrWait(ring, Always(), clock).wait(t0, **settle.settle_rule(1.5), redraw_ends=redraw_ends)
        await drawing
        return out

    return asyncio.run(go())


def test_a_redraw_with_the_same_pixels_ends_the_wait_once_the_screen_is_still():
    out = settled((0.1, BAR, False), redraw_ends=True)
    assert out.reason == "redrawn" and out.changed is None
    assert settle.QUIET_S <= out.waited_s < 1.0


def test_new_pixels_after_such_a_redraw_are_still_what_the_step_waits_for():
    out = settled((0.05, BAR, False), (0.25, BAR, True), redraw_ends=True)
    assert out.changed is not None and out.reason == "settled"


@pytest.mark.parametrize(
    "event",
    [(0.1, [], False), (0.1, [310, 306, 2, 18], False)],
    ids=["a heartbeat", "a caret"],
)
def test_what_is_no_answer_waits_in_full(event):
    out = settled(event, redraw_ends=True)
    assert out.reason == "no_change" and out.waited_s >= 1.4


def test_an_area_that_was_already_moving_is_no_answer():
    video = [100, 100, 640, 360]
    out = settled((0.1, video, False), redraw_ends=True, before=[(video, True), (video, True)])
    assert out.reason == "no_change" and out.waited_s >= 1.4


def test_after_a_click_or_return_a_redraw_is_not_enough():
    out = settled((0.1, BAR, False), redraw_ends=False)
    assert out.reason == "no_change" and out.waited_s >= 1.4
    for line in ("click 10 10", "double 10 10", "press return", "press cmd+return"):
        assert settle.needs_change(parse_line(line)), line
    for line in ("press cmd+f", "scroll 10 10 0 -3", 'type "a"'):
        assert not settle.needs_change(parse_line(line)), line
    assert not settle.needs_change(None)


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
