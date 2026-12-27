"""All kinds of undo in one task, and what can happen around them: a newer
task in the same app, two undos at once, a locked screen, another program."""

import asyncio

import pytest

from test_claude_tool import run as with_program
from test_undo_server import WROTE, ui, undo
from test_undo_server_files import _host, go, home, tree  # noqa: F401
from undo_fake_app import App

from openpa.undo import journal as j

ALL = [
    ['open "Mail"'],
    ['type "Hello"', 'mkdir "~/Downloads/Work"', 'move "~/Downloads/a.pdf" "~/Downloads/Work/a.pdf"'],
    ["click 30 30", 'rename "~/Downloads/b.jpg" "c1.jpg"', 'trash "~/Downloads/song.mp3"', 'done "ok"'],
]
WORDS = "Open Mail and sort my Downloads folder"


class Mixed(App):
    """Fields that belong to an app, and a switch."""

    def __init__(self, *a):
        super().__init__(*a)
        self.fields["Wrap"] = False
        self.button = {"role": "AXCheckBox", "label": "Wrap"}
        self.app_of = "Mail"

    def target(self, label, role="AXTextField", app=None):
        return super().target(label, role, app or self.app_of)

    def now(self):
        return dict(self.fields), "Mail" in self.running


async def all_kinds(a, home):  # noqa: F811
    before = tree(home), a.now()
    got = await a.ask(WORDS, ALL)
    assert got["outcome"] == "finished" and got["can_undo"] == 7, (got, a.confirms)
    return before


def test_every_kind_goes_back_together(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        files, screen = await all_kinds(a, home)
        report = await undo(a, "task")
        assert report["undone"] == 7 and not report["stopped"]
        assert (tree(home), a.now()) == (files, screen)
        assert (await undo(a, "task"))["undone"] == 0

    go(monkeypatch, tmp_path, body, kind=Mixed)


def test_the_users_work_in_the_app_and_folder_is_kept(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        await all_kinds(a, home)
        a.fields["Title"] += ", and mine"
        (home / "Downloads" / "Work" / "mine.txt").write_text("mine")
        report = await undo(a, "task")
        # The text and its app, and the folder, stay. The rest goes back.
        assert report["undone"] == 4 and len(report["rows"]) == 7
        assert a.now() == ({"Title": "Hello, and mine", "Wrap": False}, True)
        assert (home / "Downloads" / "Work" / "mine.txt").exists() and (home / "Downloads" / "a.pdf").exists()

    go(monkeypatch, tmp_path, body, kind=Mixed)


def test_an_app_with_newer_work_of_another_task_is_not_closed(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        first = await a.ask("Open Mail", [['open "Mail"', 'done "ok"']])
        await a.ask("write it", [['type "Hello"'], WROTE])
        report = await undo(a, "task", task=first["task"])
        assert report["undone"] == 0 and "Mail" in a.running and a.fields["Title"] == "Hello", report
        # Newest first, all of it goes back.
        assert (await undo(a, "last"))["undone"] == 1
        assert (await undo(a, "task", task=first["task"]))["undone"] == 1 and "Mail" not in a.running

    go(monkeypatch, tmp_path, body, kind=Mixed)


def test_an_older_undo_does_not_take_back_a_newer_task(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        turns = [["click 30 30"], WROTE]
        first = await a.ask("switch wrap on", turns)
        a.fields["Wrap"] = False  # the user
        await a.ask("switch wrap on", turns)
        report = await undo(a, "task", task=first["task"])
        assert report["undone"] == 0 and a.fields["Wrap"] is True, report
        assert (await undo(a, "last"))["undone"] == 1 and a.fields["Wrap"] is False

    go(monkeypatch, tmp_path, body, kind=Mixed)


def test_two_quick_undos_take_back_no_older_task(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        await a.ask("write it", [['type "old"'], WROTE])
        await all_kinds(a, home)
        busy, report = a.until("error", code="undo_busy"), a.until("undo.report")
        for _ in range(3):
            await a.send("undo.request", scope="task")
        assert (await report)["undone"] == 7
        await busy
        await asyncio.sleep(0.1)
        assert a.fields["Title"] == "old" and len(a.kinds("undo.report")) == 1

    go(monkeypatch, tmp_path, body, kind=Mixed)


@pytest.mark.parametrize("at", [0, 1, 2])
def test_an_undo_waits_while_the_screen_is_locked(monkeypatch, tmp_path, home, at):  # noqa: F811
    async def body(a):
        files, screen = await all_kinds(a, home)
        locked, seen = asyncio.Event(), 0

        async def lock(d):
            nonlocal seen
            seen += 1
            if seen == at + 1:
                await a.send("screen.lock", locked=True)
                locked.set()

        a.on_restore = lock
        report = a.until("undo.report", 10)
        await a.send("undo.request", scope="task")
        await locked.wait()
        await asyncio.sleep(0.2)
        then = tree(home), a.now(), len(a.restores)
        await asyncio.sleep(0.3)
        assert (tree(home), a.now(), len(a.restores)) == then and not report.done()
        await a.send("screen.lock", locked=False)
        await asyncio.sleep(0.2)
        assert not report.done() and (tree(home), a.now(), len(a.restores)) == then
        await a.send("task.continue")
        assert (await report)["undone"] == 7 and (tree(home), a.now()) == (files, screen)

    go(monkeypatch, tmp_path, body, kind=Mixed)


def test_undo_while_another_task_runs(monkeypatch, tmp_path, home):  # noqa: F811
    """The running task stops first; an answer that comes late changes nothing."""

    async def body(a):
        await all_kinds(a, home)
        held = asyncio.get_running_loop().create_future()

        def hold(c):
            if "two" in c["line"]:
                held.set_result(c)
                return True

        a.on_command = hold
        a.plan([['type " one"'], ['type " two"'], WROTE])
        await a.send("input.text.append", text="write more")
        await a.look()
        c = await held
        report = a.until("undo.report", 10)
        await a.send("undo.request", scope="task")
        got = await report
        assert a.fields["Title"] == "Hello" and got["undone"] == 1, (got, a.fields)
        await a.result(c, after="Hello one two")
        await asyncio.sleep(0.1)
        assert ui(a)[-1].state in (j.FAILED, j.UNKNOWN) and "Mail" in a.running
        assert (await undo(a, "task"))["undone"] == 7

    go(monkeypatch, tmp_path, body, kind=Mixed)


def test_another_program_undoes_only_its_own_and_not_behind_a_lock(monkeypatch, tmp_path):
    async def body(a, c):
        await a.ask("write it", [['type "mine"'], WROTE])
        await c.ok("act", lines=['type " theirs"'])
        assert a.fields["Title"] == "mine theirs"
        a.confirms.clear()

        async def lock(d):
            await a.send("screen.lock", locked=True)
            return True

        a.on_confirm = lock
        await c.error("undo")
        assert a.fields["Title"] == "mine theirs"
        gone = a.until("task.hold", state="none")
        await a.send("screen.lock", locked=False)
        await gone
        a.on_confirm = lambda d: None
        assert (await c.ok("undo"))["undone"] == 1 and a.fields["Title"] == "mine"
        assert (await c.ok("undo"))["undone"] == 0 and a.fields["Title"] == "mine"

    with_program(monkeypatch, tmp_path, body)
