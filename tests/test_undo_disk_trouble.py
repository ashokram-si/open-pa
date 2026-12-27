"""X03: when the disk is full, a file is locked or a call fails halfway, no
file is lost, and what undo reports is what is on the disk."""

import asyncio
import errno
import os
import random
import subprocess
import sys

import pytest
from test_undo_files import Box, tree

from openpa.undo import FileActions, Refused, UndoEngine, osfile
from openpa.undo import journal as j

mac = pytest.mark.skipif(sys.platform != "darwin", reason="uses a Mac disk image or a Mac lock")
CODES = (errno.ENOSPC, errno.EACCES, errno.EPERM, errno.EIO, errno.EBUSY)


def faults(monkeypatch, rnd, bin_, rate):
    """Every call that changes the disk may fail, before or after it worked."""
    real = {n: getattr(osfile, n) for n in ("rename_new", "copy_new")}
    bin_.mkdir()

    def trash(path):
        to = bin_ / f"{len(os.listdir(bin_))} {path.name}"
        os.rename(path, to)
        return str(to)

    def shaky(fn):
        def call(*a):
            code = rnd.choice(CODES)
            when = rnd.random()
            if when < rate["now"] / 2:
                raise OSError(code, os.strerror(code))
            out = fn(*a)
            if when < rate["now"]:
                raise OSError(code, os.strerror(code))
            return out

        return call

    def find(src, before):
        same = [p for p in bin_.iterdir() if os.lstat(p).st_ino == before["ino"]]
        return str(same[0]) if same else None

    for name, fn in {**real, "trash": trash}.items():
        monkeypatch.setattr(osfile, name, shaky(fn))
    monkeypatch.setattr(osfile, "find_trashed", find)
    monkeypatch.setattr(osfile, "has_bin", lambda p: True)
    monkeypatch.setattr(osfile, "forget_trash_record", lambda p: None)


def texts(*roots):
    return {p.read_text() for r in roots for p in r.rglob("*") if p.is_file()}


@pytest.mark.parametrize("block", range(10))
def test_a_hundred_random_runs_with_failing_calls_lose_nothing(tmp_path, block):
    for n in range(100):
        rnd, rate = random.Random(block * 100 + n), {"now": 0.3}
        home = tmp_path / str(n)
        home.mkdir()
        with pytest.MonkeyPatch.context() as mp:
            faults(mp, rnd, home / "bin", rate)
            box = Box(home)
            for i in range(4):
                box.put(f"{i}.txt", f"content {i}")
            (box.root / "sub").mkdir()
            before, wanted, clear = tree(box.root), texts(box.root), True
            for k in range(rnd.randint(1, 6)):
                files = [p for p in box.root.rglob("*") if p.is_file()]
                if not files:
                    break
                src, dst = rnd.choice(files), box.root / rnd.choice(["", "sub"]) / f"new {k}.txt"
                act = rnd.choice(["move", "copy", "trash", "create_folder"])
                args = {"trash": (src,), "create_folder": (dst.with_suffix(""),)}.get(act, (src, dst))
                try:
                    getattr(box.files, act)("t", *args)
                except (Refused, OSError):
                    pass
                assert wanted <= texts(box.root, home / "bin"), (block, n, act)
            clear = all(a.state != j.UNKNOWN for a in box.log.task("t"))
            report = box.undo()
            assert wanted <= texts(box.root, home / "bin"), (block, n)
            if clear and not report.stopped:
                assert tree(box.root) == before, (block, n)
            else:  # it says so, and once the disk works again undo can go on
                assert report.stopped or not clear
                rate["now"] = 0
                again = box.undo()
                assert wanted <= texts(box.root, home / "bin"), (block, n)
                if clear and not again.stopped and all(a.state != j.UNKNOWN for a in box.log.task("t")):
                    assert tree(box.root) == before, (block, n)
            assert not [p for p in box.root.rglob(".openpa-*")], (block, n)
            box.log.close()


@mac
def test_a_locked_file_stays_and_undo_says_so(tmp_path):
    box = Box(tmp_path)
    a = box.put("a.txt", "mine")
    subprocess.run(["chflags", "uchg", a], check=True)
    try:
        for act in (lambda: box.files.move("t", a, box.root / "b.txt"), lambda: box.files.trash("t", a)):
            with pytest.raises(Refused):
                act()
        assert a.read_text() == "mine" and {x.state for x in box.log.task("t")} == {j.FAILED}
    finally:
        subprocess.run(["chflags", "nouchg", a], check=True)
    box.files.move("t2", a, box.root / "b.txt")
    subprocess.run(["chflags", "uchg", box.root / "b.txt"], check=True)
    try:
        report = box.undo("t2")
        assert report.stopped and report.undone == 0
        assert (box.root / "b.txt").read_text() == "mine" and not a.exists()
    finally:
        subprocess.run(["chflags", "nouchg", box.root / "b.txt"], check=True)
    assert box.undo("t2").undone == 1 and a.read_text() == "mine"
    box.log.close()


@mac
def test_a_drive_that_is_really_full(tmp_path):
    """A small disk image, filled to the last block."""
    image, small = tmp_path / "small.dmg", tmp_path / "small"
    small.mkdir()
    run = lambda *a: subprocess.run(["hdiutil", *map(str, a)], check=True, capture_output=True)  # noqa: E731
    run("create", "-size", "4m", "-fs", "HFS+", "-volname", "openpa-test", image)
    run("attach", image, "-mountpoint", small, "-nobrowse", "-noautofsck")
    try:
        box = Box(tmp_path)
        files = FileActions(box.log, [box.root, small])
        engine = UndoEngine(box.log, {"file": files})
        big = box.put("big.txt", "b" * 3_000_000)
        files.move("t", big, small / "big.txt")
        assert not big.exists()
        second = box.put("second.txt", "s" * 3_000_000)
        for act in (files.move, files.copy):
            with pytest.raises(Refused, match="full"):
                act("t2", second, small / "second.txt")
        assert len(second.read_text()) == 3_000_000 and {x.state for x in box.log.task("t2")} == {j.FAILED}
        assert [p.name for p in small.iterdir() if not p.name.startswith(".f")] == ["big.txt"]
        assert asyncio.run(engine.undo_task("t")).undone == 1
        assert len(big.read_text()) == 3_000_000 and not (small / "big.txt").exists()
        box.log.close()
    finally:
        run("detach", small, "-force")
