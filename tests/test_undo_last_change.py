"""\"Undo that\" is about the newest change of all tasks, not the newest one
that happens to be undoable."""

import asyncio

from openpa.undo import Journal, UndoEngine
from openpa.undo import journal as j


class Screen:
    def __init__(self):
        self.undone = []

    def undo(self, action):
        self.undone.append(action.data["label"])

    def check(self, _action):
        return j.UNKNOWN


def done(log, task, klass, label, state=j.DONE):
    a = log.prepare(task, "ui.press", klass, {"label": label})
    log.mark(a.id, j.RUNNING)
    log.mark(a.id, state)


def test_an_older_task_is_not_undone_in_place_of_a_final_one(tmp_path):
    log, screen = Journal(tmp_path / "j.db"), Screen()
    engine = UndoEngine(log, {"ui": screen})
    done(log, "old", j.UNDOABLE, "Title")
    done(log, "new", j.FINAL, "Send")
    report = asyncio.run(engine.undo_last())
    assert report.task == "new" and report.undone == 0 and not screen.undone
    assert "can't be undone" in report.rows[0].reason
    done(log, "newer", j.UNSURE, "Go", j.UNKNOWN)
    report = asyncio.run(engine.undo_last())
    assert report.task == "newer" and report.rows[0].outcome == j.UNKNOWN and not screen.undone
    assert asyncio.run(engine.undo_task()).undone == 1  # "undo everything" says so and goes on
