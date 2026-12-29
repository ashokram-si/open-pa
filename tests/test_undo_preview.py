"""The undo shortcut: it shows the last task first (undo.preview), and an old
one is asked about again (undo.request with ask_old). Nothing is undone by the
shortcut alone."""

import asyncio

import pytest

from brain_host import as_brain_host
from test_undo_server import CLICK, WROTE, button, run


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


def test_the_preview_shows_the_last_task_and_changes_nothing(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("write one", [['type "one"'], WROTE])
        await a.ask("write more", [['type " two"'], ['type " three"'], WROTE])
        for _ in range(3):  # pressed again and again
            shown = a.until("receipt.show")
            await a.send("undo.preview")
            got = (await shown)["receipt"]
            assert got["request"] == "write more" and got["can_undo"] == 2
        await asyncio.sleep(0.05)
        assert a.fields["Title"] == "one two three" and not a.restores and not a.kinds("undo.report")

    run(monkeypatch, tmp_path, body)


def test_the_preview_never_offers_an_older_task_in_place_of_a_final_one(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("write one", [['type "one"'], WROTE])
        button(a, "Send")
        await a.ask("send it", [[CLICK], WROTE])
        shown = a.until("receipt.show")
        await a.send("undo.preview")
        got = (await shown)["receipt"]
        assert got["request"] == "send it" and got["can_undo"] == 0

    run(monkeypatch, tmp_path, body)


def test_a_task_that_changed_nothing_does_not_hide_the_one_before(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("write one", [['type "one"'], WROTE])
        await a.ask("look at it", [WROTE])
        shown = a.until("receipt.show")
        await a.send("undo.preview")
        assert (await shown)["receipt"]["request"] == "write one"

    run(monkeypatch, tmp_path, body)


def test_nothing_to_undo_is_said(monkeypatch, tmp_path):
    async def body(a):
        error = a.until("error", code="undo")
        await a.send("undo.preview")
        assert "nothing to undo" in (await error)["message"].lower()

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("old", [False, True])
@pytest.mark.parametrize("yes", [False, True])
def test_an_old_task_is_asked_about_again(monkeypatch, tmp_path, old, yes):
    async def body(a):
        got = await a.ask("write it", [['type "a"'], ['type "b"'], WROTE])
        if old:
            monkeypatch.setattr("openpa.server.undoing.OLD_S", -1)
        a.yes = yes
        no = old and not yes
        end = a.until("error", code="undo", message="Nothing was undone.") if no else a.until("undo.report")
        await a.send("undo.request", scope="task", task=got["task"], ask_old=True)
        report = await end  # always one of them: the app waits for it
        assert len(a.confirms) == old
        assert not old or "Undo 2 changes from" in a.confirms[0]["summary"]
        assert a.fields["Title"] == ("ab" if no else "")
        assert no or report["undone"] == 2

    run(monkeypatch, tmp_path, body)


def test_the_age_is_that_of_the_task_shown_not_of_the_newest(monkeypatch, tmp_path):
    async def body(a):
        first = await a.ask("write one", [['type "one"'], WROTE])
        await a.ask("write two", [['type " two"'], WROTE])
        monkeypatch.setattr("openpa.server.undoing.OLD_S", -1)
        a.yes = False
        end = a.until("error", code="undo")
        await a.send("undo.request", scope="task", task=first["task"], ask_old=True)
        await end
        asked = a.confirms[-1]
        assert "Undo this from" in asked["summary"] and "action" not in asked
        keys = [p["say"]["key"] for p in asked["parts"]]
        assert keys[:2] == ["ask.undo.one", "ask.undo.from"] and keys[2].startswith("step.type")

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("bad", ["yes", 1, None])
def test_ask_old_is_true_or_false(monkeypatch, tmp_path, bad):
    async def body(a):
        await a.ask("write it", [['type "a"'], WROTE])
        await a.send("undo.request", scope="last", ask_old=bad)
        await asyncio.sleep(0.05)
        assert a.fields["Title"] == "a" and not a.kinds("undo.report")

    run(monkeypatch, tmp_path, body)
