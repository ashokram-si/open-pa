"""File commands from the planner, tidy, and the demo, over a real WebSocket.
Real folders under a temporary home; the Trash is a stand-in."""

import asyncio
import os
import time
from pathlib import Path

import pytest

from brain_host import as_brain_host
from test_undo_server import WROTE, ui, undo
from undo_fake_app import app

from openpa.commands import Command, LineParser, Rejected, parse_file_line
from openpa.undo import journal as j
from openpa.undo import osfile
from openpa.undo.files import identity


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


@pytest.fixture
def home(monkeypatch, tmp_path):
    home, bin_ = tmp_path / "home", tmp_path / "bin"
    for d in (home / "Downloads", home / "Documents", bin_):
        d.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))

    def trash(path):
        to = bin_ / f"{len(list(bin_.iterdir()))}-{Path(path).name}"
        os.rename(path, to)
        return str(to)

    monkeypatch.setattr(osfile, "trash", trash)
    monkeypatch.setattr(osfile, "forget_trash_record", lambda _p: None)
    old = time.time() - 9999
    for i, name in enumerate(["a.pdf", "b.jpg", "c.jpg", "song.mp3"]):
        p = home / "Downloads" / name
        p.write_text(name)
        os.utime(p, (old + i, old + i))
    return home


def tree(root):
    return {str(p.relative_to(root)): p.is_file() and (p.read_bytes(), p.stat().st_mtime_ns) for p in root.rglob("*")}


def go(monkeypatch, tmp_path, body, **kw):
    async def run():
        async with app(monkeypatch, tmp_path / "data", **kw) as a:
            await body(a)

    asyncio.run(run())


@pytest.mark.parametrize(
    "line,want",
    [
        ('mkdir "~/Downloads/New"', ("file.mkdir", {"path": "~/Downloads/New"})),
        ('move "~/a b.txt" "/x/y"', ("file.move", {"path": "~/a b.txt", "to": "/x/y"})),
        (r'move "C:\Work\a.txt" "C:\Work\b\a.txt"',
         ("file.move", {"path": r"C:\Work\a.txt", "to": r"C:\Work\b\a.txt"})),
        ('rename "~/a.txt" "b.txt"', ("file.rename", {"path": "~/a.txt", "to": "b.txt"})),
        ('tidy "~/Downloads"', ("file.tidy", {"path": "~/Downloads", "by": "type"})),
        ('tidy "~/Downloads" by month', ("file.tidy", {"path": "~/Downloads", "by": "month"})),
        ('trash "~/a.txt"', ("file.trash", {"path": "~/a.txt"})),
    ],
)  # fmt: skip
def test_the_file_lines_parse(line, want):
    got = parse_file_line(line)
    assert (got.verb, got.args) == want


@pytest.mark.parametrize(
    "line",
    ['trash "a.txt"', 'move "~/a"', 'mkdir "~/a" "~/b"', 'move "~/a" "~/../../etc/x"', 'trash "~/a', 'tidy "~/a" by size',
     'trash "~/a"; rm -rf /', 'mkdir "https://x.com/a"', 'copy "~/a" "b"'],
)  # fmt: skip
def test_a_wrong_file_line_is_refused_with_the_right_form(line):
    assert isinstance(parse_file_line(line), Rejected)


def test_the_screen_lines_keep_their_meaning_and_others_see_no_change():
    on = LineParser(width=100, height=100, files=True)
    assert [c.verb for c in on.feed('move 10 20\ncopy 1 2 30 40\ntype "mkdir"\n')] == ["move", "copy", "type"]
    assert on.feed('mkdir "~/x"\n')[0].verb == "file.mkdir"
    off = LineParser(width=100, height=100)
    assert not [c for c in off.feed('mkdir "~/x"\ntrash "~/x"\n') if isinstance(c, Command)]


def test_files_move_and_all_go_back(monkeypatch, tmp_path, home):
    async def body(a):
        before = tree(home)
        turns = [
            ['mkdir "~/Downloads/Pictures"', 'move "~/Downloads/b.jpg" "~/Downloads/Pictures/b.jpg"'],
            ['rename "~/Downloads/a.pdf" "Letter.pdf"', 'copy "~/Downloads/c.jpg" "~/Downloads/c2.jpg"'],
            ['trash "~/Downloads/song.mp3"', 'done "sorted"'],
        ]
        got = await a.ask("Sort my Downloads folder", turns)
        assert got["outcome"] == "finished" and got["can_undo"] == 5 and not a.confirms and not a.lines()
        assert "Pictures/b.jpg" in str(tree(home / "Downloads")) and "file.mkdir" not in str(a.sent)
        assert 'mkdir "~/Downloads/New folder"' in a.planner.seen[0]
        report = await undo(a, "task")
        assert report["undone"] == 5 and tree(home) == before

    go(monkeypatch, tmp_path, body)


def test_a_folder_the_user_did_not_name_asks(monkeypatch, tmp_path, home):
    async def body(a):
        (home / "Documents" / "tax.pdf").write_text("tax")
        a.yes = False
        got = await a.ask("Sort my Downloads folder", [['trash "~/Documents/tax.pdf"'], WROTE])
        (c,) = a.confirms
        assert "tax.pdf is outside the folders you named." in c["summary"]
        assert c["action"] == "Move to the Trash. tax.pdf is outside the folders you named"
        assert [p["say"]["key"] for p in c["parts"]] == ["ask.file.trash", "ask.outside"]
        assert (home / "Documents" / "tax.pdf").exists() and got["outcome"] == "stopped" and not got["lines"]
        a.yes = True
        await a.ask("Sort my Downloads folder", [['trash "~/Documents/tax.pdf"'], WROTE])
        assert not (home / "Documents" / "tax.pdf").exists()

    go(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("line", ['trash "~/Downloads/id_rsa"', 'move "~/Downloads/a.pdf" "~/Downloads/b.jpg"',
                                  'trash "~/Downloads/none.txt"', 'trash "~/Downloads"', 'tidy "~"'])  # fmt: skip
def test_a_refusal_changes_nothing_and_the_planner_hears_why(monkeypatch, tmp_path, home, line):
    async def body(a):
        (home / "Downloads" / "id_rsa").write_text("k")
        before = tree(home)
        await a.ask("Sort my Downloads folder and home", [[line, 'done "all sorted"'], WROTE], timeout=8)
        assert tree(home) == before and not ui(a, "file.")
        assert "did not run" in a.planner.seen[-1]

    go(monkeypatch, tmp_path, body)


def test_tidy_shows_the_plan_first(monkeypatch, tmp_path, home):
    async def body(a):
        before = tree(home)
        a.yes = False
        await a.ask("tidy my Downloads", [['tidy "~/Downloads" by type'], WROTE])
        plan = "Move 4 files in Downloads: 2 to Pictures, 1 to Documents, 1 to Music."
        assert a.confirms[0]["summary"] == plan and a.confirms[0]["action_class"] == "undoable"
        assert tree(home) == before
        a.yes = True
        got = await a.ask("tidy my Downloads", [['tidy "~/Downloads" by type'], WROTE])
        assert got["can_undo"] == 7 and len(a.confirms) == 2
        assert "moved 4 of 4 files" in a.planner.seen[-1]
        assert (await undo(a, "task"))["undone"] == 7 and tree(home) == before

    go(monkeypatch, tmp_path, body)


def test_a_yes_to_a_plan_is_only_for_that_plan(monkeypatch, tmp_path, home):
    async def body(a):
        async def meanwhile(d):
            (home / "Downloads" / "a.pdf").write_text("newer words")
            await a.answer(d)
            return True

        a.on_confirm = meanwhile
        await a.ask("tidy my Downloads", [['tidy "~/Downloads"'], WROTE])
        assert not ui(a, "file.") and [e for e in a.kinds("error") if e["code"] == "changed"]

    go(monkeypatch, tmp_path, body)


def test_stop_in_a_tidy_finishes_one_file_and_no_more(monkeypatch, tmp_path, home):
    for i in range(60):
        p = home / "Downloads" / f"n{i}.txt"
        p.write_text("x")
        os.utime(p, (1e9, 1e9))
    before = tree(home)
    real = osfile.rename_new

    def slow(a, b):
        time.sleep(0.02)
        real(a, b)

    async def body(a):
        monkeypatch.setattr(osfile, "rename_new", slow)
        a.plan([['tidy "~/Downloads"'], WROTE])
        shown = a.until("receipt.show")
        await a.send("input.text.append", text="tidy my Downloads")
        while len(ui(a, "file.move")) < 5:
            await asyncio.sleep(0.01)
        await a.send("computer.input.nack", scope="escape", cmd_ids=[], released=[])
        got = (await shown)["receipt"]
        rows = ui(a, "file.")
        assert got["outcome"] == "stopped" and 5 <= len(ui(a, "file.move")) < 60
        assert {r.state for r in rows} == {j.DONE}
        monkeypatch.setattr(osfile, "rename_new", real)
        assert (await undo(a, "task"))["undone"] == len(rows) and tree(home) == before

    go(monkeypatch, tmp_path, body)


def test_a_changed_file_stays_and_the_rest_go_back(monkeypatch, tmp_path, home):
    async def body(a):
        turns = [['rename "~/Downloads/a.pdf" "x.pdf"', 'rename "~/Downloads/b.jpg" "y.jpg"'], WROTE]
        await a.ask("rename things in Downloads", turns)
        (home / "Downloads" / "y.jpg").write_text("my new work")
        report = await undo(a, "task")
        assert report["stopped"] and report["undone"] == 1
        assert (home / "Downloads" / "y.jpg").read_text() == "my new work" and (home / "Downloads" / "a.pdf").exists()

    go(monkeypatch, tmp_path, body)


def test_no_file_commands_without_undo_or_from_other_programs(monkeypatch, tmp_path, home):
    async def old(a):
        a.plan([['trash "~/Downloads/a.pdf"'], WROTE])
        done = a.until("computer.label.updated", timeout=8, label="Listening")
        await a.send("input.text.append", text="trash a.pdf in Downloads")
        await done
        assert (home / "Downloads" / "a.pdf").exists() and "Files: these lines" not in a.planner.seen[0]

    async def other(a):
        with pytest.raises(ValueError):
            await a.s.call("act", lines=['trash "~/Downloads/a.pdf"'])
        assert (home / "Downloads" / "a.pdf").exists()

    go(monkeypatch, tmp_path, old, capabilities=[])
    go(monkeypatch, tmp_path, other)


def test_the_demo_runs_with_no_model(monkeypatch, tmp_path, home):
    async def body(a):
        before = tree(home)
        report = a.until("undo.report")
        end = a.until("say", text="Undid 19 changes. Every file is back exactly as it was.")
        first = a.until("say", text="Made 7 folders and moved 12 files, 19 changes in all. Now I undo everything.")
        await a.send("demo.start")
        await first
        got = await report
        assert got["undone"] == 19 and not got["stopped"]
        await end
        assert not a.hub.planner.seen and not a.hub.decider.calls and tree(home) == before
        shown = a.kinds("receipt.show")[-1]["receipt"]
        assert shown["local"] is True and len(shown["lines"]) == got["undone"]
        said = [m["say"]["key"] for m in a.kinds("say")]
        assert said == ["demo.made", "demo.plan", "demo.moved.now", "demo.undone"]

    go(monkeypatch, tmp_path, body)


def test_the_demo_from_the_command_line(home, capsys):
    from openpa.cli import main

    before = identity(home)
    assert main(["demo-undo"]) in (0, None)
    out = capsys.readouterr().out
    assert "moved 12 files, 19 changes in all." in out and "No AI used. Nothing was sent to an AI service." in out
    assert "Undid 19 changes. Every file is back exactly as it was." in out and identity(home) == before
    assert not (home / ".openpa" / "undo.sqlite").exists()


def test_a_plain_file_request_needs_no_ai_and_comes_back(monkeypatch, tmp_path, home):
    """OPA-ai-77, through the real server: no AI request, no question, a receipt, and undo."""
    before = tree(home)

    async def body(a):
        a.plan([])
        got = await a.ask("Rename b.jpg in Downloads to Rome.jpg")
        assert (home / "Downloads" / "Rome.jpg").exists() and not (home / "Downloads" / "b.jpg").exists()
        assert not a.planner.seen and not a.confirms
        assert got["outcome"] == "finished" and got["can_undo"] == 1, got
        assert got["sent"] == {"requests": 0, "screenshots": 0}
        report = a.until("undo.report", 10)
        await a.send("undo.request", scope="task")
        await report
        assert tree(home) == before

    go(monkeypatch, tmp_path, body)
