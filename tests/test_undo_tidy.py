import asyncio
import os
import random
import socket
import threading
import time

import pytest

from openpa.undo import FileActions, Journal, Refused, UndoEngine, osfile, tidy
from openpa.undo.demo import SAMPLES, demo, moved_words, snapshot, undone_words


@pytest.fixture
def box(tmp_path):
    root = tmp_path / "Downloads"
    root.mkdir()
    log = Journal(tmp_path / "data" / "j.db")
    yield root, log, FileActions(log, [root])
    log.close()


def put(root, *names, age=3600):
    for n in names:
        (root / n).parent.mkdir(exist_ok=True, parents=True)
        (root / n).write_text(n)
        os.utime(root / n, (time.time() - age,) * 2)


def undo(log, files, task="t"):
    return asyncio.run(UndoEngine(log, {"file": files}).undo_task(task))


def test_a_thousand_files_quickly_and_back(box):
    root, log, files = box
    rnd = random.Random(1)
    put(root, *[f"file {i}.{rnd.choice(['pdf', 'JPG', 'zip', 'weird', 'mp3'])}" for i in range(1000)])
    before = snapshot(root)
    start = time.perf_counter()
    todo = tidy.plan(root)
    moved, problems = tidy.run(files, "t", todo)
    took = time.perf_counter() - start
    assert (moved, problems) == (1000, [])
    assert not [p for p in root.iterdir() if p.is_file()]
    assert took < 5 * (6 if os.environ.get("CI") else 1), took
    assert undo(log, files).undone == 1000 + len(todo.new_folders)
    assert snapshot(root) == before and all(p.is_file() for p in root.iterdir())
    print(f"1,000 files in {took:.2f} s")


def test_plan_says_what_it_will_do_and_touches_nothing(box):
    root, _, _ = box
    put(root, "a.pdf", "b.pdf", "c.jpg", "my passwords.txt", "x.crdownload", ".hidden", "Folder/in.txt")
    put(root, "fresh.pdf", age=0)
    before = snapshot(root)
    todo = tidy.plan(root)
    assert todo.counts == {"Documents": 2, "Pictures": 1}
    assert "Move 3 files in Downloads: 2 to Documents, 1 to Pictures." in todo.as_text()
    assert "1 that may hold passwords or keys" in todo.as_text() and "2 still in use" in todo.as_text()
    assert snapshot(root) == before


def test_clashes_get_a_new_name(box):
    root, log, files = box
    put(root, "a.pdf", "documents/A.PDF", "documents/a (2).pdf")
    before = snapshot(root)
    todo = tidy.plan(root)
    assert not todo.new_folders  # "documents" is used, whatever its case
    assert todo.moves[0][1].name == "a (3).pdf"
    assert tidy.run(files, "t", todo) == (1, [])
    assert undo(log, files).undone == 1 and snapshot(root) == before


def test_one_problem_does_not_stop_the_rest(box):
    root, _, files = box
    put(root, "a.pdf", "b.pdf")
    todo = tidy.plan(root)
    (root / "a.pdf").unlink()
    moved, problems = tidy.run(files, "t", todo)
    assert moved == 1 and problems == ["a.pdf: a.pdf isn't there."]


def test_stop_stops_at_once_and_can_be_undone(box):
    root, log, files = box
    put(root, *[f"{i}.pdf" for i in range(20)])
    before = snapshot(root)
    seen = []
    moved, _ = tidy.run(files, "t", tidy.plan(root), lambda: len(seen) >= 5, lambda d, _a: seen.append(d))
    assert moved == 5
    undo(log, files)
    assert snapshot(root) == before


def test_fifty_stops_while_files_move(tmp_path, monkeypatch):
    """X02: at 50 different moments. The file being moved arrives whole, no
    other one starts, and everything that moved can be put back."""
    real, took, cut = osfile.rename_new, [], 0
    done_at = []

    def slow(src, dst):
        time.sleep(0.004)  # a slow disk
        real(src, dst)
        done_at.append(time.perf_counter())

    for i in range(50):
        root = tmp_path / f"d{i}"
        root.mkdir()
        log = Journal(tmp_path / f"data{i}" / "j.db")
        files = FileActions(log, [root])
        put(root, *[f"{n}.pdf" for n in range(30)])
        before = snapshot(root)
        todo = tidy.plan(root)
        done_at.clear()
        halt, at = threading.Event(), []

        def stop(halt=halt, at=at):
            at.append(time.perf_counter())
            halt.set()

        monkeypatch.setattr(osfile, "rename_new", slow)
        timer = threading.Timer(0.004 + i * 0.0025, stop)
        timer.start()
        moved, problems = tidy.run(files, "t", todo, stopped=halt.is_set)
        timer.join()
        monkeypatch.setattr(osfile, "rename_new", real)
        late = [t for t in done_at if t > at[0]]
        assert problems == [] and len(late) <= 1, i
        cut += moved < 30
        took.append((late[-1] - at[0]) * 1000 if late else 0.0)
        names = sorted(p.name for p in root.rglob("*") if p.is_file())
        assert names == sorted(f"{n}.pdf" for n in range(30))
        undo(log, files)
        assert snapshot(root) == before, i
        log.close()
    took.sort()
    print(
        f"X02 file move: 50 tries, {cut} mid-way, stop to last move median {took[25]:.1f} ms, worst {took[-1]:.1f} ms"
    )
    assert cut >= 45 and took[-1] < 200


def test_a_group_name_cannot_leave_the_folder(box):
    root, _, _ = box
    put(root, "a.pdf")
    assert tidy.plan(root, names={"Documents": "Papers"}).counts == {"Papers": 1}
    for bad in ("../up", "a/b", "..", ""):
        with pytest.raises(Refused):
            tidy.plan(root, names={"Documents": bad})


def test_by_month(box):
    root, _, _ = box
    put(root, "a.pdf")
    assert list(tidy.plan(root, by="month").counts) == [time.strftime("%Y-%m", time.localtime(time.time() - 3600))]


def test_the_demo_runs_offline_and_leaves_nothing(box, tmp_path, monkeypatch):
    _, log, _ = box

    def no_network(*_a, **_k):
        raise AssertionError("the demo used the network")

    async def go():
        monkeypatch.setattr(socket.socket, "connect", no_network)
        monkeypatch.setattr(socket, "getaddrinfo", no_network)
        return [x async for x in demo(log, tmp_path)]

    steps = dict(asyncio.run(go()))
    assert list(steps) == ["made", "plan", "moved", "receipt", "undone"]
    # The two sentences, the receipt and the undo count the same things.
    moved, receipt, undone = steps["moved"], steps["receipt"], steps["undone"]
    assert moved["files"] == len(SAMPLES) and undone["exact"]
    assert (
        moved["changes"]
        == moved["files"] + moved["folders"]
        == len(receipt.lines)
        == receipt.can_undo
        == undone["undone"]
    )
    assert f"{undone['undone']} changes" in moved_words(moved) and f"{undone['undone']} changes" in undone_words(undone)
    assert "No AI used. Nothing was sent to an AI service." in receipt.as_text()
    assert not steps["made"].exists() and not list(tmp_path.glob("Open PA demo*"))


def test_random_work_undoes_or_says_why(box):
    """Random actions, with the user changing things in between. Undo must
    restore everything, or stop and leave the newer work alone."""
    root, log, files = box
    runs = 1000
    rnd = random.Random(11)
    clean = conflicts = 0
    for n in range(runs):
        here = root / f"r{n}"
        here.mkdir()
        for i in range(4):
            (here / f"{i}.txt").write_text(f"{n}-{i}")
        before, task = snapshot(here), f"r{n}"
        for step in range(rnd.randint(1, 6)):
            items = [p for p in here.rglob("*") if p.is_file()]
            folders = [here, *[p for p in here.iterdir() if p.is_dir()]]
            p = rnd.choice(items)
            try:
                match rnd.randrange(4):
                    case 0:
                        files.create_folder(task, rnd.choice(folders) / f"d{step}")
                    case 1:
                        files.move(task, p, rnd.choice(folders) / f"m{step}.txt")
                    case 2:
                        files.rename(task, p, rnd.choice(["0.txt", "1.txt", f"n{step}.txt"]))
                    case 3:
                        files.move(task, p, rnd.choice(folders) / p.name)
            except Refused:
                pass
        mine = None
        if rnd.random() < 0.3:
            mine = rnd.choice([p for p in here.rglob("*") if p.is_file()])
            mine.write_text(f"newer {n}")
        report = undo(log, files, task)
        now = snapshot(here)
        content = sorted(v[0] for v in now.values())
        if mine is None:
            assert (report is None or not report.stopped) and now == before, n
            clean += 1
        else:
            assert f"newer {n}".encode() in content and len(content) == 4, n
            conflicts += bool(report and report.stopped)
            if report and report.stopped:
                assert all(r.reason for r in report.rows if r.outcome != "undone")
    assert clean > 500 and conflicts > 50
    log.verify()


def test_skipped_files_are_never_called_tidy(tmp_path):
    folder = tmp_path / "Inbox"
    folder.mkdir()
    assert tidy.plan(folder).as_text() == "Inbox is already tidy."
    for n in ("a.pdf", "b.jpg"):
        (folder / n).write_text("x")  # changed just now: maybe still being written
    todo = tidy.plan(folder)
    assert not todo.moves
    assert todo.as_text() == "Nothing to move in Inbox right now. Left alone: 2 still in use."
