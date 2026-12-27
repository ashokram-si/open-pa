import json
import os
import sqlite3
import statistics
import subprocess
import sys
import threading
import time

import pytest

from openpa.undo import journal as j
from openpa.undo.journal import Journal, JournalTampered

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")


@pytest.fixture
def log(tmp_path):
    db = Journal(tmp_path / "journal.db", is_secret=lambda s: "hunter2" in s)
    yield db
    db.close()


def done(log, task="t", **data):
    a = log.prepare(task, "x.y", j.UNDOABLE, data)
    log.mark(a.id, j.RUNNING)
    return log.mark(a.id, j.DONE)


def test_states_and_data(log):
    a = log.prepare("t", "ui.type", j.UNDOABLE, {"before": "old"})
    assert (a.state, a.data["before"]) == (j.PREPARED, "old")
    log.mark(a.id, j.RUNNING)
    a = log.mark(a.id, j.DONE, after="new")
    assert (a.state, a.data) == (j.DONE, {"before": "old", "after": "new"})
    assert log.last_task() == "t"
    log.verify()


@pytest.mark.parametrize("bad", [j.DONE, j.UNDOING, j.UNDONE])
def test_an_action_cannot_skip_a_step(log, bad):
    a = log.prepare("t", "x.y", j.UNDOABLE, {})
    with pytest.raises(ValueError):
        log.mark(a.id, bad)
    assert log.get(a.id).state == j.PREPARED


def test_secrets_never_reach_the_disk(tmp_path, log):
    a = log.prepare("t", "ui.type", j.UNDOABLE, {"before": {"deep": ["my hunter2"]}, "app": "Notes"})
    assert a.klass == j.UNSURE  # it can't come back, so it is not called undoable
    assert a.data == {"app": "Notes", "withheld": ["before"]}
    for f in tmp_path.iterdir():
        assert b"hunter2" not in f.read_bytes()


@pytest.mark.skipif(os.name != "posix", reason="Windows uses folder permissions")
def test_only_the_owner_can_read_it(tmp_path, log):
    done(log)
    for f in tmp_path.iterdir():
        assert f.stat().st_mode & 0o077 == 0, f.name


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE events SET data='{\"x\":1}' WHERE seq=2",
        "UPDATE events SET state='failed' WHERE seq=3",
        "UPDATE events SET at=1 WHERE seq=1",
        "DELETE FROM events WHERE seq=2",
        "DELETE FROM events WHERE seq=1",
        "DELETE FROM events WHERE seq=(SELECT max(seq) FROM events)",
        "DELETE FROM events",
    ],
)
def test_edits_are_noticed(tmp_path, log, sql):
    done(log)
    done(log)
    log.verify()
    with sqlite3.connect(tmp_path / "journal.db") as other:
        other.execute(sql)
    with pytest.raises(JournalTampered):
        log.verify()


def test_expiry_keeps_whole_tasks_and_the_chain(log):
    done(log, "old")
    first = done(log, "mixed")
    log.prepare("open", "x.y", j.UNDOABLE, {})
    done(log, "mixed")
    assert log.expire(days=1, now=time.time() + 5 * 86400) == 3  # only "old"
    log.verify()
    assert not log.task("old") and log.get(first.id)
    log.clear()
    log.verify()
    done(log, "new")
    log.verify()


def test_two_writers_keep_one_chain(tmp_path):
    logs = [Journal(tmp_path / "j.db") for _ in range(3)]
    ts = [threading.Thread(target=lambda l=l: [done(l) for _ in range(15)]) for l in logs]
    [t.start() for t in ts]
    [t.join() for t in ts]
    logs[0].verify()
    assert len(logs[0].task("t")) == 45


def test_writes_are_quick(log):
    took = []
    for i in range(150):
        t = time.perf_counter()
        log.prepare("t", "x.y", j.UNDOABLE, {"before": "a" * 500, "n": i})
        took.append(time.perf_counter() - t)
    assert statistics.median(took) < 0.005 * (4 if os.environ.get("CI") else 1)


@pytest.mark.parametrize("stop", [j.PREPARED, j.RUNNING, j.DONE, j.UNDOING])
def test_a_killed_process_leaves_a_readable_journal(tmp_path, stop):
    code = f"""
import os
from openpa.undo.journal import *
log = Journal({str(tmp_path / "k.db")!r})
a = log.prepare("t", "x.y", UNDOABLE, {{"before": 1}})
for s in ["running", "done", "undoing"]:
    if log.get(a.id).state == {stop!r}: os._exit(9)
    log.mark(a.id, s)
os._exit(9)
"""
    run = subprocess.run([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": SRC})
    assert run.returncode == 9
    log = Journal(tmp_path / "k.db")
    log.verify()
    assert log.task("t")[0].state == stop
    assert bool(log.unfinished()) == (stop != j.DONE)


def test_text_is_stored_exactly(log):
    text = 'naïve "é" 😀\n\t\\ \u2028'
    assert log.get(done(log, before=text).id).data["before"] == text
    assert json.dumps(text)
