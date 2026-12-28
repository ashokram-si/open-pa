"""The overview counts what the journal holds, and nothing else."""

import json
import time

import pytest

from openpa.undo import journal as j
from openpa.undo import overview
from openpa.undo.receipt import TaskRecord


@pytest.fixture
def log(tmp_path):
    log = j.Journal(tmp_path / "undo.db")
    yield log
    log.close()


def act(log, kind="ui.type", klass=j.UNDOABLE, end=j.DONE, task="t", **data):
    a = log.prepare(task, kind, klass, data)
    if end == j.PREPARED:
        return
    log.mark(a.id, j.RUNNING)
    if end == j.UNDONE:
        log.mark(a.id, j.DONE)
        log.mark(a.id, j.UNDOING)
    if end != j.RUNNING:
        log.mark(a.id, end)


def test_an_empty_history_is_all_zeros(log):
    o = overview.build(log)
    assert (o["made"], o["undone"], o["tasks"], o["tape"], o["apps"], o["sent"]) == (0, 0, 0, [], [], {})
    assert len(o["days"]) == j.KEEP_DAYS and len(o["hours"]) == 24


def test_only_what_really_happened_is_counted(log):
    act(log, app="Notes", typed=4)
    act(log, app="Notes", end=j.UNDONE, typed=5)
    act(log, "file.move", src="/a/x", dst="/b/x", approved=True)
    act(log, app="Mail", klass=j.FINAL)
    act(log, app="Mail", end=j.FAILED)  # did not happen
    act(log, app="Mail", end=j.UNKNOWN)  # nobody knows
    act(log, "ui.scroll", klass=j.NO_EFFECT, app="Mail")  # changes nothing
    o = overview.build(log)
    assert (o["made"], o["undone"], o["can_undo"], o["approved"]) == (4, 1, 2, 1)
    assert o["apps"] == [{"name": "Notes", "made": 2}, {"name": "Files", "made": 1}, {"name": "Mail", "made": 1}]
    assert [x["state"] for x in o["tape"]] == ["unclear", "not done", "done", "done", "undone", "done"]
    assert o["days"][-1]["made"] == 4 == sum(o["hours"]) and o["days"][-1]["undone"] == 1


def test_what_was_sent_is_added_up_and_what_was_not_counted_is_said(log):
    TaskRecord(log, "a", "x", "Claude", local=False).end("finished", {"requests": 3, "screenshots": 2})
    TaskRecord(log, "b", "x", "Claude", local=False).end("finished", {"requests": 1, "screenshots": 0})
    TaskRecord(
        log,
        "c",
        "x",
        "none",
        local=True,
    ).end("finished")
    TaskRecord(log, "d", "x", "Claude", local=False)  # cut off
    o = overview.build(log)
    assert (o["tasks"], o["local_tasks"], o["uncounted"]) == (4, 1, 1)
    assert o["sent"] == {"requests": 4, "screenshots": 2}


def test_what_is_too_old_is_left_out(log):
    act(log, app="Notes")
    assert overview.build(log, time.time() + (j.KEEP_DAYS + 1) * 86400)["made"] == 0


def test_typed_words_and_keys_never_show(log):
    act(log, app="Notes", label="sk-ant-REDACTED", typed=9)
    o = overview.build(log)
    assert "sk-ant" not in str(o) and "9 characters" in o["tape"][0]["text"]


def test_reading_changes_no_file_and_makes_none(tmp_path):
    assert overview.read(tmp_path)["made"] == 0 and not list(tmp_path.iterdir())
    log = j.Journal(tmp_path / "undo.sqlite")
    act(log, app="Notes", typed=4)
    assert overview.read(tmp_path)["made"] == 1  # while the brain still has it open
    log.close()
    before = (tmp_path / "undo.sqlite").read_bytes()
    assert overview.read(tmp_path)["made"] == 1
    assert (tmp_path / "undo.sqlite").read_bytes() == before


def test_the_command_says_so_when_the_history_was_changed(tmp_path, monkeypatch, capsys):
    from openpa.cli import main

    monkeypatch.setenv("OPENPA_DATA_DIR", str(tmp_path))
    log = j.Journal(tmp_path / "undo.sqlite")
    act(log, app="Notes", typed=4)
    assert main(["overview"]) == 0 and json.loads(capsys.readouterr().out)["made"] == 1
    log._db.execute("UPDATE events SET at = at - 1 WHERE seq = 1")
    log.close()
    assert main(["overview"]) == 1
    said = json.loads(capsys.readouterr().out)
    assert said == {"error": "The undo history could not be read.", "detail": "JournalTampered"}
