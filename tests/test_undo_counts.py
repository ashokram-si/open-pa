"""The receipt and the undo count every change once, also in unlucky cases.

A full run once showed 4 of 5 file changes (OPA-ff-undo-4of5): the random name
of a temporary copy looked like a card number, so the copy was refused."""

import asyncio
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from brain_host import as_brain_host
from test_undo_server import undo
from test_undo_server_files import home, tree  # noqa: F401 - a fixture
from undo_fake_app import app

from openpa.undo import files, osfile
from openpa.undo import journal as j
from openpa.undo.service import is_secret

UNLUCKY = "9c7d498a8f76dc87564274036988f668"  # has a run of digits that passes as a card number
SORT = [
    ['mkdir "~/Downloads/Pictures"', 'move "~/Downloads/b.jpg" "~/Downloads/Pictures/b.jpg"'],
    ['rename "~/Downloads/a.pdf" "Letter.pdf"', 'copy "~/Downloads/c.jpg" "~/Downloads/c2.jpg"'],
    ['trash "~/Downloads/song.mp3"', 'done "sorted"'],
]


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


def go(monkeypatch, tmp_path, body):
    async def run():
        async with app(monkeypatch, tmp_path / "data") as a:
            await body(a)

    asyncio.run(run())


class Same:
    """uuid with one fixed id, for the names in undo/files.py only."""

    hex = UNLUCKY

    @classmethod
    def uuid4(cls):
        return cls


def test_an_unlucky_temporary_name_does_not_stop_a_copy(monkeypatch, tmp_path, home):  # noqa: F811
    assert is_secret(f"/Users/sam/Downloads/.openpa-{UNLUCKY}.part")
    monkeypatch.setattr(files, "uuid", Same)

    async def body(a):
        before = tree(home)
        got = await a.ask("Sort my Downloads folder", SORT)
        assert got["can_undo"] == 5, got["lines"]
        assert (await undo(a, "task"))["undone"] == 5 and tree(home) == before

    go(monkeypatch, tmp_path, body)


def test_an_unlucky_temporary_name_does_not_stop_a_move_to_another_drive(monkeypatch, tmp_path):
    monkeypatch.setattr(files, "uuid", Same)
    here, there = tmp_path / "here", tmp_path / "there"
    here.mkdir(), there.mkdir()
    (here / "a.txt").write_text("a")
    real = os.lstat

    def lstat(path, *a, **k):
        st = real(path, *a, **k)
        if Path(path) != there:
            return st
        return type("St", (), {**{n: getattr(st, n) for n in dir(st) if n.startswith("st_")}, "st_dev": -1})()

    monkeypatch.setattr(files.os, "lstat", lstat)
    actions = files.FileActions(j.Journal(tmp_path / "undo.sqlite", is_secret), [here, there])
    row = actions.move("t", here / "a.txt", there / "a.txt")
    assert row.state == j.DONE and row.data["far"] and "withheld" not in row.data


def test_no_temporary_name_ever_looks_like_a_secret():
    names = {files.part_name() for _ in range(5000)}
    assert len(names) == 5000
    for name in names:
        # `check` finds a leftover by its start; no digits, so no card, phone or code in it.
        assert re.fullmatch(r"\.openpa-[a-z]{32}\.part", name) and not is_secret("/Users/sam/Downloads/" + name)


@pytest.fixture
def odd_trash(monkeypatch, tmp_path):
    """A Trash whose path the history will not keep."""
    place = tmp_path / "4111111111111111"
    place.mkdir()

    def trash(path):
        to = place / Path(path).name
        os.rename(path, to)
        return str(to)

    monkeypatch.setattr(osfile, "trash", trash)
    return place


def test_a_trashed_file_comes_back_when_its_place_was_not_saved(monkeypatch, tmp_path, home, odd_trash):  # noqa: F811
    monkeypatch.setattr(osfile, "find_trashed", lambda src, before: str(odd_trash / src.name))

    async def body(a):
        before = tree(home)
        got = await a.ask("Trash the song in Downloads", [['trash "~/Downloads/song.mp3"', 'done "ok"']])
        assert got["can_undo"] == 1 and "dst" not in a.journal.task(got["task"])[-1].data
        assert (await undo(a, "task"))["undone"] == 1 and tree(home) == before

    go(monkeypatch, tmp_path, body)


def test_undo_says_so_when_a_trashed_file_can_not_be_found(monkeypatch, tmp_path, home, odd_trash):  # noqa: F811
    monkeypatch.setattr(osfile, "find_trashed", lambda src, before: None)

    async def body(a):
        await a.ask("Trash the song in Downloads", [['trash "~/Downloads/song.mp3"', 'done "ok"']])
        report = await undo(a, "task")
        assert report["undone"] == 0 and report["stopped"] and "in the Trash" in report["rows"][0]["reason"]

    go(monkeypatch, tmp_path, body)


@pytest.fixture
def slow_row(monkeypatch):
    """Another process holds the history just when a change is saved as done:
    that row is written later, off the loop. Everything after it is free."""
    write, late = j.Journal._write, []

    def held(self, aid, task, state, data):
        kind = "" if state == j.PREPARED else self.get(aid).kind
        if state == j.DONE and kind.startswith("ui.") and self.get(aid).state == j.RUNNING:
            if j._on_a_loop():
                late.append(aid)
                raise sqlite3.OperationalError("database is locked")
            time.sleep(0.4)
        return write(self, aid, task, state, data)

    monkeypatch.setattr(j.Journal, "_write", held)
    return late


def test_the_receipt_waits_for_a_row_that_is_written_late(monkeypatch, tmp_path, slow_row):
    async def body(a):
        got = await a.ask("Write the title", [['type "Plan"', 'done "ok"']])
        assert slow_row, "the row was not late"
        assert got["can_undo"] == 1 and [x["state"] for x in got["lines"]] == ["done"], got["lines"]

    go(monkeypatch, tmp_path, body)


def test_undo_waits_for_a_row_that_is_written_late(monkeypatch, tmp_path, slow_row):
    async def body(a):
        shown = a.until("receipt.show")
        await a.ask("Write the title", [['type "Plan"', 'done "ok"']], state=True)
        await shown
        report = await undo(a, "task")
        assert report["undone"] == 1 and a.fields["Title"] == ""
        await asyncio.sleep(0.5)
        assert [x.state for x in a.journal._select("") if x.kind == "ui.type"] == [j.UNDONE]
        a.journal.verify()

    go(monkeypatch, tmp_path, body)


def test_undo_does_nothing_while_the_history_stays_blocked(monkeypatch, tmp_path, slow_row):
    """It says so. It never undoes around a row that is still to be written."""
    monkeypatch.setattr("openpa.server.undoing.SAVED_S", 0.1)

    async def body(a):
        await a.ask("Write the title", [['type "Plan"', 'done "ok"']], state=True)
        a.hub.undo.saving.add(never := asyncio.get_running_loop().create_future())
        error = a.until("error")
        assert (await undo(a, "task"))["undone"] == 0
        assert (await error)["code"] == "undo" and a.fields["Title"] == "Plan" and not a.restores
        never.set_result(None)
        a.hub.undo.saving.discard(never)
        assert (await undo(a, "task"))["undone"] == 1 and a.fields["Title"] == ""

    go(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("stops", [1, 2, 4])
def test_undo_waits_for_the_file_in_progress_after_two_stops(monkeypatch, tmp_path, home, stops):  # noqa: F811
    """A spoken "stop" and the Esc key can come together. The file being moved
    is finished all the same, and only then the undo looks at it."""
    (home / "Downloads" / "Old").mkdir()
    rename, moving, go_on = osfile.rename_new, threading.Event(), threading.Event()

    def slow(*a):
        if not moving.is_set():
            moving.set()
            assert go_on.wait(10)
        rename(*a)

    monkeypatch.setattr(osfile, "rename_new", slow)

    async def body(a):
        before = tree(home)
        a.plan([['move "~/Downloads/b.jpg" "~/Downloads/Old/b.jpg"', 'done "ok"']])
        await a.look()
        await a.send("input.text.append", text="Sort my Downloads folder")
        assert await asyncio.to_thread(moving.wait, 10)
        waiting = []
        for _ in range(stops):
            waiting.append(asyncio.create_task(a.s.stop()))
            await asyncio.sleep(0.03)
        assert not any(w.done() for w in waiting)
        asyncio.get_running_loop().call_later(0.3, go_on.set)
        assert (await undo(a, "task"))["undone"] == 1
        await asyncio.gather(*waiting)
        assert tree(home) == before
        assert [x.state for x in a.journal._select("") if x.kind == "file.move"] == [j.UNDONE]

    go(monkeypatch, tmp_path, body)
