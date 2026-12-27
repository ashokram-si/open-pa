"""Whole-screen sessions read the buttons of the app in front (C01).

A client that says `ax.front` sends the front app's element table although no
app is shared. The planner may then press a control by its number, and the
gate knows what a pixel click lands on. The table covers one app of a screen
that shows several, so nothing that guards the rest of the screen may lean on
it: a click it does not name still asks as with no table, and a change is
never waved through because this one app looks the same.

No model calls and no OS input.
"""

import asyncio

import brain_host
import pytest
from test_elements import FIELD, SEARCH, SEND, client, payload
from test_no_table_click_asks import NO_TABLE, _brain
from test_no_table_commit_asks import SEND_DRAFT, ask
from test_replan_ax import _frame
from test_server import send, until

from openpa.commands import parse_line
from openpa.elements import ElementStore
from openpa.providers.fake import FakeProvider
from openpa.safety.gate import Verdict
from openpa.server.session import Session

FRONT = ["ax.query", "ax.elements", "ax.front"]


@pytest.fixture(autouse=True)
def _mac_brain(monkeypatch):
    brain_host.as_brain_host(monkeypatch, "macos")


def front_client(**kw):
    return client(mode="dry-run", target=None, capabilities=FRONT, **kw)


async def drive(ws, s):
    await send(ws, "bad")
    await until(ws, "error")  # the table before it has landed
    s.consent = True  # the app's own proof is not what this file checks
    await s.call("set_mode", mode="drive")


def test_the_front_apps_table_is_taken_only_from_a_client_that_says_so():
    async def run():
        async with front_client() as (ws, s):
            await send(ws, "ax.elements", **payload(FIELD, SEARCH))
            await asyncio.sleep(0.05)
            assert s.elements.latest.table == "t1"
        async with client(target=None) as (ws, s):
            await send(ws, "ax.elements", **payload(FIELD, SEARCH))
            assert await until(ws, "error") and s.elements.latest is None

    asyncio.run(run())


def test_a_whole_screen_drive_task_presses_by_number(monkeypatch):
    planner = FakeProvider(script=['type #1 "Jev"\npress #2\ndone "searched"\n'])
    monkeypatch.setattr("openpa.server.session.get_provider", lambda *_: planner)
    monkeypatch.setattr(Session, "scripted_ok", lambda *_: True)  # a scripted model never drives a real screen

    async def run():
        async with front_client() as (ws, s):
            await send(ws, "ax.elements", **payload(FIELD, SEARCH))
            await drive(ws, s)
            await s.start("search for Jev")
            for want in ('type #1 "Jev"', "press #2"):
                c = (await until(ws, "computer.commands"))["cmds"][0]
                assert c["line"] == want and c["element"]["table"] == "t1"
                assert s.planning.elements is s.elements and s.planning.cfg.front_tables
                await send(ws, "computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=True)])
            assert '#2 button "Search"' in str(planner.calls[0]["messages"])

    asyncio.run(run())


def test_send_by_number_and_by_point_still_asks():
    async def run():
        for line in ("press #3", "click 19 68"):
            async with front_client() as (ws, s):
                await send(ws, "ax.elements", **payload(FIELD, SEARCH, SEND))
                await drive(ws, s)
                work = asyncio.create_task(s.call("act", lines=[line]))
                q = await until(ws, "confirm.request")  # asserts no computer.commands went out first
                await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=False)
                assert "denied" in (await work)[-1]

    asyncio.run(run())


def _table(*els):
    store = ElementStore()
    store.receive({"table": "t1", "frame_seq": 1, "frame": [1280, 831], "elements": list(els)})
    return store


ARCHIVE = {"n": 1, "role": "AXButton", "title": "Archive", "x": 820, "y": 30, "w": 40, "h": 40}
UNNAMED = {"n": 2, "role": "AXButton", "x": 100, "y": 100, "w": 40, "h": 40}


@pytest.mark.parametrize("line", ["click 300 600", "click 110 110"], ids=["another-window", "an-unnamed-button"])
def test_a_click_the_front_table_cannot_name_asks_as_with_no_table(line):
    """The point may lie in a window of an app behind: its Send has no row."""
    store = _table(ARCHIVE, UNNAMED)
    brain, _, _ = _brain('done "ok"\n', judged="", elements=store)
    brain.task, brain.table = SEND_DRAFT, store.latest

    def verdict(at):
        return brain._blind_commit_verdict(parse_line(at), Verdict("allow", ""))

    assert verdict(line).action == "allow"  # one shared app: the table is all there is
    brain.cfg.front_tables = True
    assert verdict(line).reason == ask("send a message")
    assert verdict("click 843 51").action == "allow"  # named: the gate judged it by that name
    brain.gate.typed_in_task = True
    assert verdict(line).reason == NO_TABLE


def test_the_stale_screen_check_never_leans_on_the_front_table():
    """A dialog of another app leaves the front app's table as it was, and a
    whole-screen frame carries no window count to tell. The changed screen
    goes to the needs-replan question, as with no table."""
    store = _table(ARCHIVE)

    async def run():
        brain, _, _ = _brain('done "ok"\n', judged="", elements=store)
        brain.table = store.latest
        store.latest.frame_seq = 2
        f, base = _frame(2), _frame(1, 0.0)
        f.width, f.height = base.width, base.height = 1280, 831
        assert await brain._same_elements(f, base)
        brain.cfg.front_tables = True
        assert not await brain._same_elements(f, base)

    asyncio.run(run())


def test_a_change_in_the_app_in_front_is_no_reaction_to_a_background_action(monkeypatch):
    """The list is of whatever app is in front; the click went to another."""
    from test_background_change_behind_a_window import FOUND, run

    # `cfg` options reach BrainConfig: this session reads the front app only.
    _, planner, _, said = run(FOUND, front_tables=True)
    assert len(planner.calls) == 2 and "No visible screen change" in said
