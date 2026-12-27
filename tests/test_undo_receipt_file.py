"""Save a receipt as a file (OPA-oth-12): the text, the warning, no secrets."""

from __future__ import annotations

import re

import pytest

from openpa.undo import Journal, receipt
from openpa.undo import journal as j


@pytest.fixture
def log(tmp_path):
    log = Journal(tmp_path / "undo.sqlite")
    yield log
    log.close()


def act(log, kind, klass=j.UNDOABLE, **data):
    a = log.prepare("t", kind, klass, data)
    log.mark(a.id, j.RUNNING)
    log.mark(a.id, j.DONE)


def saved(log):
    return receipt.build(log, "t").as_dict()["file"]


def test_the_file_says_what_the_receipt_says_and_nothing_about_undo(log):
    receipt.TaskRecord(log, "t", "Fill in the note", "Claude", local=False).end("finished", {"requests": 2})
    act(log, "ui.type", label="Title", app="Notes", typed=6)
    got = saved(log)
    for want in ("You asked: Fill in the note", "Typed 6 characters into Title in Notes", "Sent to it: 2 requests"):
        assert want in got["text"]
    assert "You can still undo" not in got["text"], "that is only true now"
    assert re.fullmatch(r"Open PA receipt \d{4}-\d\d-\d\d \d\d\.\d\d\.txt", got["name"])


def test_it_tells_what_it_holds(log):
    receipt.TaskRecord(log, "t", "tidy", "none", local=True).end("finished")
    assert saved(log)["holds"] == ["text"]
    act(log, "file.trash", src="/x/tax.pdf")
    assert saved(log)["holds"] == ["text", "files"]


def test_nothing_known_about_the_user_gives_no_warning(log):
    log.prepare("t", receipt.TASK, j.NO_EFFECT, {})
    assert saved(log)["holds"] == []


def test_a_key_set_after_the_task_is_hidden_too(log, monkeypatch):
    receipt.TaskRecord(log, "t", "put zebra-crossing-mango-42 in the box", "Claude", local=False).end("finished", {})
    act(log, "ui.press", label="Box zebra-crossing-mango-42")
    assert "zebra-crossing-mango-42" in saved(log)["text"]
    monkeypatch.setenv("OPENAI_API_KEY", "zebra-crossing-mango-42")
    assert "mango" not in saved(log)["text"]


def test_a_long_receipt_is_not_cut(log):
    for i in range(1200):
        act(log, "ui.press", label=f"Button number {i} with quite a long name to fill the space", app="Notes")
    text = saved(log)["text"]
    assert len(text) > 64 * 1024 and "Button number 1199 " in text
