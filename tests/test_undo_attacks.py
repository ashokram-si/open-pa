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
