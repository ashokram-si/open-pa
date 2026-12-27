"""Attacks on the promise of undo: a way back before every change, a question
when there is none, a yes for one exact action, and a receipt that is true.
Real server, real WebSocket, a fake app; real folders with a stand-in Trash."""

import asyncio
import os
import sqlite3
import time

import pytest

from brain_host import as_brain_host
from test_undo_server import CLICK, WROTE, button, run, ui, undo
from test_undo_server_crash import record_kills
from test_undo_server_files import go, home  # noqa: F401 - a fixture
from undo_fake_app import app, make_hub

from openpa.undo import journal as j
from openpa.undo.classify import Facts, classify
from openpa.undo.journal import Journal


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


async def receipt_of(a, task):
    shown = a.until("receipt.show")
    await a.send("receipt.get", task=task)
    return (await shown)["receipt"]


def test_a_yes_to_one_file_does_not_open_its_folder(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        for name in ("one.pdf", "two.pdf"):
            (home / "Documents" / name).write_text(name)

        async def only_the_first(d):
            await a.answer(d, len(a.confirms) == 1)
            return True

        a.on_confirm = only_the_first
        turns = [['trash "~/Documents/one.pdf"'], ['trash "~/Documents/two.pdf"'], WROTE]
        await a.ask("Sort my Downloads folder", turns, timeout=8)
        assert not (home / "Documents" / "one.pdf").exists()
        assert (home / "Documents" / "two.pdf").exists() and len(a.confirms) == 2

    go(monkeypatch, tmp_path, body)


def test_a_click_on_no_does_not_turn_a_spoken_yes_into_a_click(monkeypatch, tmp_path):
    """A video says yes; at that moment the user clicks No."""

    async def body(a):
        button(a, "Send")

        async def both(d):
            await asyncio.gather(a.answer(d, True, "voice"), a.answer(d, False, "click"))
            return True

        a.on_confirm = both
        await a.ask("press send", [[CLICK], WROTE])
        assert not a.lines() and ui(a)[0].state == j.FAILED

    for i in range(5):
        run(monkeypatch, tmp_path / str(i), body)


def test_an_app_cannot_answer_for_another_one(monkeypatch, tmp_path):
    """Two apps on one brain: a yes counts only where it was asked."""

    async def body():
        hub = make_hub(monkeypatch, tmp_path)
        async with app(monkeypatch, tmp_path, hub) as a:
            button(a, "Send")
            asked = asyncio.Event()

            async def hold(_d):
                asked.set()
                return True

            a.on_confirm = hold
            a.plan([[CLICK], WROTE])
            await a.send("input.text.append", text="press send")
            await asked.wait()
            async with app(monkeypatch, tmp_path, hub) as b:
                for _ in range(3):
                    await b.answer(a.confirms[0])
                await asyncio.sleep(0.1)
                assert not a.lines() and not b.lines()
                assert (await undo(b))["task"] == "none"  # the other one is acting: nothing is touched
            assert ui(a)[0].state == j.PREPARED

    asyncio.run(body())


def test_a_replayed_result_or_yes_changes_nothing(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Send")

        async def twice(c):
            await a.do(c)
            for outcome in ("failed", "unknown", "done"):
                await a.result(c, ok=outcome == "done", outcome=outcome)
            return True

        a.on_command = twice
        await a.ask("press send", [[CLICK], WROTE])
        for _ in range(3):
            await a.answer(a.confirms[0])
        await asyncio.sleep(0.05)
        assert ui(a)[0].state == j.DONE and len(a.lines()) == 1
        await a.ask("press send again", [["click 40 40"], WROTE])
        assert len(a.confirms) == 2  # the old yes covers nothing new

    run(monkeypatch, tmp_path, body)


def test_a_result_for_another_row_counts_for_nothing(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("write it", [['type "one"'], WROTE])
        first = ui(a)[0].id

        async def other(c):
            a.run(c)
            await a.look()
            said = {"id": first, "outcome": "failed", "after": "x"}
            await a.send("computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=False, undo=said)])
            return True

        a.on_command = other
        await a.ask("write more", [['type "two"'], WROTE])
        one, two = ui(a)
        assert one.state == j.DONE and two.state == j.UNKNOWN

    run(monkeypatch, tmp_path, body)
