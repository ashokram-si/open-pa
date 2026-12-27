"""A yes counts for what was on screen when the question was asked.

Seen in other projects: OpenUltron pull request 169 (the target is found again
after the yes), NOCA 87 (approval for an old screen).
"""

import asyncio
import json
import time

import pytest

from openpa.providers.fake import FakeProvider

from brain_host import as_brain_host
from test_elements import client, payload
from test_gate_bypasses import FIELD, LOW, SEND, el
from test_server import send

DELETE = el(3, "AXButton", "Delete account", 60, 70, w=40)


async def ask_then(monkeypatch, line, *, before, after, front_after="FixtureApp", elements_after=None, platform="macos"):
    monkeypatch.setenv("OPENPA_FAKE_ANSWERS", json.dumps({"risk": LOW, "step_done": 1.0}))
    planner = FakeProvider(script=[f'{line}\ndone "sent"\n'])
    monkeypatch.setattr("openpa.server.session.get_provider", lambda *_: planner)
    ran, asked = [], []
    as_brain_host(monkeypatch, platform)
    async with client(decider="fake", mode="background", platform=platform) as (ws, s):
        table = [FIELD, SEND, DELETE]
        await send(ws, "ax.elements", **payload(*table))
        state = dict(held=[], pointer=dict(x=1, y=1))
        await send(ws, "client.state", frontmost_app="FixtureApp", ax_focus=before, **state)
        await asyncio.sleep(0.05)
        await send(ws, "input.text.append", text="Tidy up.")
        async with asyncio.timeout(8):
            while True:
                event = json.loads(await ws.recv())
                kind, data = event["type"], event["data"]
                if kind == "computer.commands":
                    for c in data["cmds"]:
                        ran.append(c["line"])
                        await send(ws, "computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=True)])
                elif kind == "confirm.request":
                    asked.append(data["summary"])
                    if len(asked) == 1:
                        await send(ws, "client.state", frontmost_app=front_after, ax_focus=after, **state)
                        await asyncio.sleep(0.05)
                    await send(ws, "confirm.reply", confirm_id=data["confirm_id"], approved=len(asked) == 1)
                elif kind == "task.updated" and data.get("state") in ("done", "failed", "stopped", "cancelled"):
                    return ran, asked


@pytest.mark.parametrize("line", ["press return", "press space"])
def test_a_yes_for_send_does_not_press_delete(monkeypatch, line):
    ran, asked = asyncio.run(
        ask_then(
            monkeypatch,
            line,
            before=dict(role="AXButton", title="Send"),
            after=dict(role="AXButton", title="Delete account"),
        )
    )
    assert asked[0] == f'{line} (button "Send")'
    assert line not in ran


def test_a_yes_still_counts_when_nothing_moved(monkeypatch):
    focus = dict(role="AXButton", title="Send")
    ran, asked = asyncio.run(ask_then(monkeypatch, "press return", before=focus, after=focus))
    assert asked == ['press return (button "Send")'] and "press return" in ran


def test_a_yes_for_ok_in_one_dialog_is_not_a_yes_in_another(monkeypatch):
    ran, asked = asyncio.run(
        ask_then(
            monkeypatch,
            "press return",
            before=dict(role="AXButton", title="OK", context="Send the report?"),
            after=dict(role="AXButton", title="OK", context="Delete the report?"),
        )
    )
    assert asked and "press return" not in ran


@pytest.mark.parametrize("confirmed", [True, False])
def test_a_confirmed_click_is_compared_with_the_newest_picture_however_recent(confirmed):
    """NOCA 87: a click approved for one picture landed on what covered it."""
    from io import BytesIO

    from PIL import Image, ImageDraw

    from openpa.commands import parse_line
    from openpa.server.dispatch import stale
    from openpa.types import Frame

    def frame(seq, t, label_x):
        im = Image.new("RGB", (200, 100), "white")
        ImageDraw.Draw(im).rectangle((label_x, 45, label_x + 12, 55), fill="black")
        out = BytesIO()
        im.save(out, "JPEG")
        return Frame(jpeg=out.getvalue(), width=200, height=100, t=t, seq=seq)

    click = parse_line("click 100,50", width=200, height=100)
    click.args.update(confirmed=confirmed)
    # The point itself looks the same; the label beside it does not.
    assert stale(click, frame(1, 10.0, 60), frame(2, 10.4, 125), 10.5) is confirmed
    assert stale(click, frame(1, 10.0, 60), frame(2, 10.4, 60), 10.5) is False
