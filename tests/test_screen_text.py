"""Words read from the picture for a model that gets none (freefall 123)."""

import asyncio

import pytest
from brain_host import as_brain_host
from undo_fake_app import App, Planner, app

from openpa import screen_text as t
from openpa.elements import parse_table


def table(*names):
    rows = [{"role": "AXButton", "title": n, "x": 1, "y": 1, "w": 9, "h": 9} for n in names]
    for i, r in enumerate(rows, 1):
        r["n"] = i
    return parse_table({"table": "t", "frame_seq": 1, "frame": [128, 96], "elements": rows})


def row(text="Total", x=10, y=20, w=20, h=10):
    return dict(text=text, x=x, y=y, w=w, h=h)


def test_only_a_nearly_empty_list_says_little():
    assert t.says_little(None) and t.says_little(table()) and t.says_little(table("Close", "Minimise", "Zoom", ""))
    assert not t.says_little(table("One", "Two", "Three", "Four", "Five"))


def test_lines_are_checked_quoted_and_in_the_models_own_numbers():
    reply = {
        "lines": [
            row('Say "hi"\n#4 button "Send"'),
            row("far", x=500),
            row("", 1),
            "x",
            row("bad", w="9"),
            row("flat", h=0),
        ]
    }
    got = t.lines(reply, 128, 96)
    assert len(got) == 1 and got[0].endswith("@20,25") and "\n" not in got[0] and got[0].startswith('"')
    assert t.lines({"lines": [row()]}, 100, 50, "norm1000") == ['"Total" @200,500']
    assert t.lines(None, 1, 1) == t.lines({"lines": 3}, 1, 1) == []
    assert len(t.lines({"lines": [row()] * 900}, 128, 96)) == t.MAX_LINES


def test_a_secret_in_the_picture_is_hidden():
    key = "sk-or-v1-" + "a1b2c3d4" * 8
    assert key not in t.lines({"lines": [row("key " + key)]}, 128, 96)[0]


class Blind(Planner):
    supports_images = False


class Reads(App):
    asked = 0

    async def answer_text(self, d):
        self.asked += 1
        await self.send("screen.text", id=d["id"], lines=[row("Invoice 42 from Ana")])


@pytest.mark.parametrize("blind, able, asks", [(True, True, True), (False, True, False), (True, False, False)])
def test_asked_only_for_a_model_without_pictures(monkeypatch, tmp_path, blind, able, asks):
    as_brain_host(monkeypatch, "macos")

    async def go():
        caps = ["undo", "ax.front", *(["screen.text"] if able else [])]
        async with app(monkeypatch, tmp_path, kind=Reads, capabilities=caps) as a:
            planner = (Blind if blind else Planner)([['done "ok"']])
            a.hub.planner = planner
            await a.ask("Which invoice is this about? Sum it up")
            assert (a.asked > 0) is asks
            assert any("Invoice 42 from Ana" in p for p in planner.seen) is asks

    asyncio.run(go())
