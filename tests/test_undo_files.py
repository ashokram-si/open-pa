import asyncio
import os
import random
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from openpa.undo import FileActions, Journal, Refused, UndoEngine, osfile
from openpa.undo import journal as j
from openpa.undo import files as f

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
# Tests share the real Trash, so parallel runs need their own names.
TAG = uuid.uuid4().hex[:8]


@pytest.fixture(autouse=True, scope="module")
def _leave_the_real_trash_clean():
    """Even when a test fails. Only names that carry this run's own tag."""
    yield
    if sys.platform == "darwin":
        import pwd

        for left in (Path(pwd.getpwuid(os.getuid()).pw_dir) / ".Trash").glob(f"*{TAG}*"):
            shutil.rmtree(left) if left.is_dir() else left.unlink()


desktop = pytest.mark.skipif(sys.platform not in ("darwin", "win32"), reason="needs a Trash")


class Box:
    def __init__(self, tmp_path):
        self.root = tmp_path / "Named"
        self.root.mkdir()
        self.log = Journal(tmp_path / "data" / "j.db")
        self.files = FileActions(self.log, [self.root])
        self.engine = UndoEngine(self.log, {"file": self.files})

    def undo(self, task="t"):
        return asyncio.run(self.engine.undo_task(task))

    def put(self, name, text="x"):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p


@pytest.fixture
def box(tmp_path):
    b = Box(tmp_path)
    yield b
    b.log.close()


def tree(root):
    out = {}
    for p in sorted(root.rglob("*")):
        st = os.lstat(p)
        out[str(p.relative_to(root))] = (
            ("dir",) if p.is_dir() and not p.is_symlink()
            else (os.readlink(p),) if p.is_symlink()
            else (p.read_bytes(), st.st_mtime_ns)
        )  # fmt: skip
    return out


def test_a_hundred_mixed_files_move_and_undo_exactly(box):
    rnd = random.Random(7)
    names = ["é accents", "emoji 😀", "spaces  two", "UPPER", ".hidden", "dots.in.name"]
    for i in range(100):
        p = box.put(f"{rnd.choice(names)} {i}.{rnd.choice(['pdf', 'jpg', 'txt', 'py'])}", "z" * i)
        os.utime(p, ns=(1_600_000_000_123_456_700 + i * 1000,) * 2)
    before = tree(box.root)
    items = [p for p in box.root.iterdir()]
    for folder in ("PDFs", "Other"):
        box.files.create_folder("t", box.root / folder)
    for p in items:
        box.files.move("t", p, box.root / ("PDFs" if p.suffix == ".pdf" else "Other") / p.name)
    assert tree(box.root) != before
    report = box.undo()
    assert (report.undone, report.stopped) == (102, False)
    assert tree(box.root) == before
    box.log.verify()


def test_nothing_is_ever_overwritten(box):
    a, b = box.put("a.txt", "A"), box.put("b.txt", "B")
    for act in (
        lambda: box.files.move("t", a, b),
        lambda: box.files.rename("t", a, "b.txt"),
        lambda: box.files.copy("t", a, b),
        lambda: box.files.create_folder("t", b),
    ):
        with pytest.raises(Refused):
            act()
    assert (a.read_text(), b.read_text()) == ("A", "B")


@pytest.mark.parametrize("what", ["move", "copy"])
def test_a_name_taken_at_the_last_moment_is_not_overwritten(box, monkeypatch, what):
    a, b = box.put("a.txt", "A"), box.root / "b.txt"
    real = osfile.rename_new

    def late(src, dst):
        b.write_text("someone else")
        real(src, dst)

    monkeypatch.setattr(osfile, "rename_new", late)
    with pytest.raises(Refused):
        getattr(box.files, what)("t", a, b)
    assert (a.read_text(), b.read_text()) == ("A", "someone else")
    assert box.log.task("t")[0].state == j.FAILED
    assert not [p for p in box.root.iterdir() if p.name.startswith(".openpa")]


def test_undo_never_overwrites_newer_work(box):
    a = box.put("a.txt", "old")
    box.files.move("t", a, box.root / "b.txt")
    (box.root / "b.txt").write_text("edited by the user")
    report = box.undo()
    assert report.stopped and report.rows[0].outcome == "conflict"
    assert (box.root / "b.txt").read_text() == "edited by the user"
    assert box.log.task("t")[0].state == j.DONE  # still listed, so it can be tried again


def test_undo_stops_if_the_old_place_is_taken(box):
    a = box.put("a.txt", "old")
    box.files.move("t", a, box.root / "b.txt")
    a.write_text("new file")
    assert box.undo().rows[0].outcome == "conflict"
    assert (a.read_text(), (box.root / "b.txt").read_text()) == ("new file", "old")


def test_a_folder_with_new_files_is_kept(box):
    box.files.create_folder("t", box.root / "New")
    box.put("New/mine.txt")
    assert box.undo().rows[0].outcome == "conflict"
    assert (box.root / "New/mine.txt").exists()


def test_stays_inside_the_named_folder(box, tmp_path):
    out = tmp_path / "outside"
    out.mkdir()
    (out / "private.txt").write_text("p")
    a = box.put("a.txt")
    for bad in (out / "x.txt", box.root / ".." / "outside" / "x.txt", box.root, "relative.txt"):
        with pytest.raises(Refused):
            box.files.move("t", a, bad)
    try:
        (box.root / "door").symlink_to(out, target_is_directory=True)
    except OSError:
        pytest.skip("links need extra rights here")
    with pytest.raises(Refused):
        box.files.move("t", a, box.root / "door" / "a.txt")
    with pytest.raises(Refused):
        box.files.move("t", box.root / "door" / "private.txt", box.root / "p.txt")
    # The link itself can move. What it points to stays put.
    box.files.move("t", box.root / "door", box.root / "door2")
    assert (out / "private.txt").read_text() == "p"
    assert a.exists() and box.undo().undone == 1


def test_a_folder_swapped_for_a_link_stops_undo(box, tmp_path):
    out = tmp_path / "outside"
    out.mkdir()
    a = box.put("in/a.txt")
    box.files.move("t", a, box.root / "a.txt")
    os.rmdir(box.root / "in")
    try:
        (box.root / "in").symlink_to(out, target_is_directory=True)
    except OSError:
        pytest.skip("links need extra rights here")
    report = box.undo()
    assert report.stopped and not list(out.iterdir()) and (box.root / "a.txt").exists()


@pytest.mark.parametrize(
    "name", [".env", ".env.local", "server.pem", "id_ed25519", "My passwords.txt", "x.kdbx", ".ssh/config"]
)
def test_secret_files_are_left_alone(box, name):
    p = box.put(name)
    with pytest.raises(Refused):
        box.files.trash("t", p)
    assert p.exists() and not box.log.task("t")


@pytest.mark.parametrize("name", ["seedlings.jpg", "tokenizer notes.txt", "monkey.png", "keynote.pdf"])
def test_ordinary_names_are_fine(box, name):
    box.files.move("t", box.put(name), box.root / f"new {name}")


@pytest.mark.parametrize("name", ["a.exe", "a.command", "a.APP", "../up.txt", "", "con", "x.", "a:b"])
def test_bad_new_names(box, name):
    with pytest.raises(Refused):
        box.files.rename("t", box.put("a.txt"), name)


def test_case_only_rename_and_undo(box):
    a = box.put("photo.jpg", "pic")
    box.files.rename("t", a, "Photo.jpg")
    assert os.listdir(box.root) == ["Photo.jpg"]
    assert box.undo().undone == 1
    assert os.listdir(box.root) == ["photo.jpg"]


def test_folder_moves_with_its_content(box):
    box.put("Trip/day1/a.txt", "1")
    (box.root / "Keep").mkdir()
    before = tree(box.root)
    with pytest.raises(Refused):
        box.files.move("t", box.root / "Trip", box.root / "Trip" / "day1" / "Trip")
    box.files.move("t", box.root / "Trip", box.root / "Keep" / "Trip")
    assert box.undo().undone == 1 and tree(box.root) == before


@desktop
def test_copy_and_undo(box):
    a = box.put("a.txt", "A")
    os.utime(a, ns=(10**18, 10**18))
    before = tree(box.root)
    box.files.copy("t", a, box.root / f"copy {TAG}.txt")
    assert (box.root / f"copy {TAG}.txt").stat().st_mtime_ns == 10**18
    made = f.identity(box.root / f"copy {TAG}.txt")
    assert box.undo().undone == 1 and tree(box.root) == before
    os.unlink(osfile.find_trashed(box.root / f"copy {TAG}.txt", made))  # leave the real Trash clean


@desktop
def test_trash_and_undo(box):
    p = box.put(f"openpa test é {TAG}.txt", "keep me")
    folder = box.put(f"openpa test folder {TAG}/in.txt", "inside").parent
    before = tree(box.root)
    box.files.trash("t", p)
    box.files.trash("t", folder)
    assert not list(box.root.iterdir())
    assert box.undo().undone == 2 and tree(box.root) == before


@desktop
def test_a_crash_before_the_trash_place_is_saved(box, monkeypatch):
    p = box.put(f"openpa crash test {TAG}.txt", "keep me")
    a = box.log.prepare("t", "file.trash", j.UNDOABLE, {
        "src": str(p), "before": f.identity(p), "roots": {"src": str(box.files.roots[0])},
    })  # fmt: skip
    box.log.mark(a.id, j.RUNNING)
    osfile.trash(p)
    found = asyncio.run(box.engine.recover())
    assert found["t"][0].state == j.DONE
    assert box.undo().undone == 1 and p.read_text() == "keep me"


@desktop
def test_a_wrong_trash_place_is_corrected(box, monkeypatch):
    """macOS can name another app's file when both trash the same name."""
    p, other = box.put(f"openpa mixup {TAG}.txt", "mine"), box.put(f"other/openpa mixup {TAG}.txt", "not mine")
    real = osfile.trash
    monkeypatch.setattr(osfile, "trash", lambda q: (real(q), str(other))[1])
    box.files.trash("t", p)
    assert box.undo().undone == 1
    assert (p.read_text(), other.read_text()) == ("mine", "not mine")


def test_across_drives(box, monkeypatch):
    """A second drive, faked by failing the rename the way the system does."""
    import errno

    real, lstat = osfile.rename_new, os.lstat
    far = box.root / "far"
    far.mkdir()

    def rename(src, dst):
        if src.parent != dst.parent:
            raise OSError(errno.EXDEV, "cross-device")
        real(src, dst)

    class St:
        def __init__(self, st):
            self._st = st

        def __getattr__(self, k):
            return self._st.st_dev + 1 if k == "st_dev" else getattr(self._st, k)

    monkeypatch.setattr(osfile, "rename_new", rename)
    monkeypatch.setattr(f.os, "lstat", lambda p: St(lstat(p)) if str(far) in str(p) else lstat(p))
    a = box.put("a.txt", "A" * 5000)
    os.utime(a, ns=(10**18, 10**18))
    box.files.move("t", a, far / "a.txt")
    assert not a.exists() and (far / "a.txt").stat().st_mtime_ns == 10**18
    assert box.undo().undone == 1
    assert a.read_text() == "A" * 5000 and not list(far.iterdir())


def test_undo_last_undoes_one(box):
    a, b = box.put("a.txt"), box.put("b.txt")
    box.files.rename("t", a, "a2.txt")
    box.files.rename("t", b, "b2.txt")
    assert asyncio.run(box.engine.undo_last()).undone == 1
    assert b.exists() and not a.exists()
    assert asyncio.run(box.engine.undo_last()).undone == 1
    assert a.exists() and asyncio.run(box.engine.undo_last()) is None


def test_undo_works_after_a_restart_without_naming_folders(box):
    a = box.put("a.txt")
    box.files.rename("t", a, "b.txt")
    fresh = UndoEngine(box.log, {"file": FileActions(box.log, [])})
    assert asyncio.run(fresh.undo_task()).undone == 1 and a.exists()


def test_what_cannot_be_undone_is_said_and_the_rest_continues(box):
    a = box.put("a.txt")
    box.files.rename("t", a, "b.txt")
    sent = box.log.prepare("t", "ui.press", j.FINAL, {})
    box.log.mark(sent.id, j.RUNNING)
    box.log.mark(sent.id, j.DONE)
    assert [r.outcome for r in box.undo().rows] == ["not_possible", "undone"]


WORKER = """
import asyncio, os, sys
from pathlib import Path
from openpa.undo import *
from openpa.undo import journal as jm
root, db, stop, mode = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4]
log = Journal(db); files = FileActions(log, [root])
n = 0
def tick():
    global n
    n += 1
    if n == stop: os._exit(9)
mark, prep = log._append, os.mkdir
def append(*a):
    tick(); mark(*a); tick()
log._append = append
if mode == "do":
    for i in range(100): files.move("t", root / f"{i}.txt", root / "Sorted" / f"{i}.txt")
else:
    asyncio.run(UndoEngine(log, {"file": files}).undo_task("t"))
"""


@pytest.mark.parametrize("mode", ["do", "undo"])
@pytest.mark.parametrize("stop", [1, 2, 3, 4, 5, 6, 151, 152, 153, 154, 155, 156])
def test_killed_during_a_hundred_moves_loses_nothing(box, tmp_path, mode, stop):
    if mode == "undo" and stop > 6:
        stop += 40
    (box.root / "Sorted").mkdir()
    for i in range(100):
        box.put(f"{i}.txt", f"content {i}")
    before = tree(box.root)
    run = lambda s, m: subprocess.run(  # noqa: E731
        [sys.executable, "-c", WORKER, str(box.root), str(tmp_path / "data" / "j.db"), str(s), m],
        env={**os.environ, "PYTHONPATH": SRC}, capture_output=True, text=True,
    ).returncode  # fmt: skip
    if mode == "undo":
        assert run(0, "do") == 0
    assert run(stop, mode) == 9
    asyncio.run(box.engine.recover())
    assert not box.log.unfinished()
    report = box.undo()
    assert not report.stopped and tree(box.root) == before
    box.log.verify()
