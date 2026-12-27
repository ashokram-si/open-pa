"""Whole tasks on a real folder and a simulated app, in random order, with the
user working at the same time. The rule never changes: after "undo
everything", our changes are gone, or the report says which one is not and
why. The user's own work is never lost."""

import asyncio
import itertools
import os
import random
import unicodedata

import pytest

from openpa.undo import FileActions, Journal, Refused, UndoEngine, osfile, receipt, tidy
from openpa.undo import journal as j
from openpa.undo.engine import Conflict

NAMES = ["a.txt", "B.txt", "résumé.pdf", "写真.jpg", "with space.doc", ".hidden", "no_ext", "x" * 200 + ".txt", "emoji 🎉.png",
         unicodedata.normalize("NFD", "naïve.txt"), "tab\tname.txt", "quote'\".txt", "-dash.txt", "100%.csv"]  # fmt: skip


def snapshot(root):
    out = {}
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root))
        out[rel] = "dir" if path.is_dir() else (path.read_bytes(), path.stat().st_mtime_ns, path.stat().st_mode)
    return out


class Screen:
    """Fields and checkboxes, as an app would report them."""

    def __init__(self):
        self.values = {"Subject": "", "Body": "Dear Sam,\n", "Wi-Fi": True, "Theme": "Light"}

    def undo(self, action):
        d = action.data
        now = self.values.get(d["label"])
        if now != d["after"]:
            raise Conflict("You changed this after Open PA did.", d["after"], now)
        self.values[d["label"]] = d["before"]

    def check(self, action):
        d, now = action.data, self.values.get(action.data["label"])
        return j.DONE if now == d.get("after") else j.FAILED if now == d["before"] else j.UNKNOWN

    def touches(self, action):
        return [("ui", action.data["label"])]

    def act(self, journal, task, label, value):
        a = journal.prepare(task, "ui.set", j.UNDOABLE, {"label": label, "before": self.values[label], "after": value})
        journal.mark(a.id, j.RUNNING)
        self.values[label] = value
        journal.mark(a.id, j.DONE)


def world(tmp_path, rng):
    root = tmp_path / "work"
    root.mkdir()
    for d in ("one", "two/deep", "three"):
        (root / d).mkdir(parents=True)
    for name in rng.sample(NAMES, 8):
        p = root / rng.choice(["", "one", "two/deep"]) / name
        p.write_bytes(name.encode() * rng.randint(0, 20))
        os.utime(p, ns=(10**18, 10**18 + rng.randint(0, 10**9)))
    journal = Journal(tmp_path / "j.db")
    files, screen = FileActions(journal, [root]), Screen()
    return (
        root,
        journal,
        files,
        screen,
        UndoEngine(journal, {"file": files, "ui": screen, "task": receipt.TaskHandler()}),
    )


def random_action(rng, root, journal, files, screen):
    items = [p for p in root.rglob("*") if p.exists()]
    folders = [root, *(p for p in items if p.is_dir())]
    what = rng.choice(["mkdir", "move", "move", "rename", "rename", "copy", "trash", "screen", "screen"])
    try:
        if what == "mkdir":
            files.create_folder("t", rng.choice(folders) / f"new {rng.randint(0, 5)}")
        elif what == "move":
            src = rng.choice(items)
            files.move("t", src, rng.choice(folders) / src.name)
        elif what == "rename":
            src = rng.choice(items)
            files.rename("t", src, rng.choice([src.name.upper()[:100], f"r{rng.randint(0, 9)}{src.suffix}"]))
        elif what == "trash":
            files.trash("t", rng.choice([p for p in items if p.is_file()] or items))
        elif what == "copy":
            files.copy("t", rng.choice(items), rng.choice(folders) / f"copy {rng.randint(0, 9)}")
        else:
            label = rng.choice(list(screen.values))
            screen.act(journal, "t", label, not screen.values[label] if label == "Wi-Fi" else f"v{rng.randint(0, 99)}")
    except (Refused, OSError):
        pass  # a refused action must also leave nothing behind


@pytest.mark.parametrize("seed", range(150))
def test_any_task_can_be_taken_back_exactly(tmp_path, seed):
    rng = random.Random(seed)
    root, journal, files, screen, engine = world(tmp_path, rng)
    before, fields = snapshot(root), dict(screen.values)
    for _ in range(rng.randint(1, 25)):
        random_action(rng, root, journal, files, screen)
    report = asyncio.run(engine.undo_task("t"))
    assert not report.stopped, report
    assert snapshot(root) == before and screen.values == fields
    journal.verify()
    assert asyncio.run(engine.undo_task("t")).rows == []  # twice changes nothing


@pytest.mark.parametrize("seed", range(450))
def test_the_users_own_work_survives_any_undo(tmp_path, bin_, seed):
    rng = random.Random(1000 + seed)
    root, journal, files, screen, engine = world(tmp_path, rng)
    mine = {}
    for n in range(rng.randint(3, 20)):
        random_action(rng, root, journal, files, screen)
        if rng.random() < 0.35:
            text = f"typed by the user {seed}-{n}".encode()
            spots = [p for p in root.rglob("*") if p.is_file()]
            target = rng.choice(spots) if spots and rng.random() < 0.6 else root / f"mine {n}.txt"
            mine = {k: v for k, v in mine.items() if v != target.stat().st_ino} if target.exists() else mine
            target.write_bytes(text)
            mine[text] = target.stat().st_ino
        if rng.random() < 0.15:
            screen.values["Subject"] = f"user {n}"
    fields, subject = dict(screen.values), screen.values["Subject"]
    report = asyncio.run(engine.undo_task("t"))
    left = {p.read_bytes() for p in root.rglob("*") if p.is_file()}
    if report.stopped:
        # A kept change can be "moved to the Trash": the file is still there.
        left |= {p.read_bytes() for p in bin_.rglob("*") if p.is_file()}
    assert set(mine) <= left, "a file the user wrote is gone"
    if subject.startswith("user"):
        assert screen.values["Subject"] == subject
    if report.stopped:
        assert all(r.reason for r in report.rows if r.outcome != "undone")
        shown = receipt.build(journal, "t").as_text()
        assert "undo" in shown or "unclear" in shown
    assert fields.keys() == screen.values.keys()
    journal.verify()


def test_one_edited_file_does_not_hold_back_the_other_99(tmp_path):
    root = tmp_path / "Downloads"
    root.mkdir()
    for n in range(100):
        p = root / f"{n}{['.pdf', '.jpg', '.zip', '.txt'][n % 4]}"
        p.write_text(str(n))
        os.utime(p, ns=(10**18, 10**18 + n))  # old enough to tidy
    before = snapshot(root)
    journal = Journal(tmp_path / "j.db")
    files = FileActions(journal, [root])
    tidy.run(files, "t", tidy.plan(root))
    moved = next(p for p in root.rglob("40.pdf"))
    assert moved.parent != root
    moved.write_text("my notes")
    report = asyncio.run(UndoEngine(journal, {"file": files}).undo_task("t"))
    now = snapshot(root)
    assert sum(now.get(k) == v for k, v in before.items()) == 99
    assert moved.read_text() == "my notes"
    why = [r.reason for r in report.rows if r.outcome != "undone"]
    assert "40.pdf" in why[0] and len(why) == 2  # the file, and the folder that holds it


@pytest.fixture(autouse=True)
def bin_(tmp_path, monkeypatch):
    """A stand-in for the Trash, so 300 random tasks never fill the real one."""
    folder, count = tmp_path / "bin", itertools.count()
    folder.mkdir()

    def trash(path):
        to = folder / f"{next(count)}"
        os.rename(path, to)
        return str(to)

    monkeypatch.setattr(osfile, "trash", trash)
    monkeypatch.setattr(osfile, "forget_trash_record", lambda path: None)
    return folder
