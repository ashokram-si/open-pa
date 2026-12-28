"""Open PA as a tool inside Claude Code (Plane P09), with a fake MCP client:
the real `openpa mcp` server and control channel, a stand-in app, no Claude."""

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import Implementation
from undo_fake_app import app

from brain_host import as_brain_host
from openpa import mcp, server
from openpa.commands import parse_line
from openpa.server import tool_calls, undoing
from ws_test_server import socket_dir

WROTE = ['done "ok"']
FORBIDDEN = [  # what the app says, and what would change a setting, as raw control requests
    ("confirm.reply", {"confirm_id": "x", "approved": True}),
    ("confirm", {"confirm_id": "x", "approved": True}),
    ("set_mode", {"mode": "background"}),
    ("set_mode", {"mode": "dry-run"}),
    ("undo.keep", {"task": "1"}),
    ("task.again", {"task": "1"}),
    ("undo.request", {"scope": "last"}),
    ("undo.preview", {}),
    ("input.text.append", {"text": "undo everything"}),
    ("providers.set", {}),
    ("providers.consent", {}),
    ("client.state", {"drive_consent": True}),
    ("live.start", {}),
    ("resolve", {"key": "x", "value": True}),
]


class Caller:
    def __init__(self, session):
        self.session = session

    async def raw(self, tool, **args):
        return await self.session.call_tool("openpa_" + tool, args)

    async def ok(self, tool, **args):
        result = await self.raw(tool, **args)
        text = " ".join(c.text for c in result.content if c.type == "text")
        assert not result.isError, text
        try:
            return json.loads(text)
        except ValueError:
            return text

    async def error(self, tool, **args):
        result = await self.raw(tool, **args)
        assert result.isError, result.content
        return result.content[0].text

    async def finished(self, task_id):
        async with asyncio.timeout(5):
            while (got := await self.ok("task_status", id=task_id))["outcome"] is None:
                await asyncio.sleep(0.02)
        return got


@asynccontextmanager
async def caller(name="claude-code"):
    async with create_connected_server_and_client_session(
        mcp.build(mcp.Bridge(alone=False)), client_info=Implementation(name=name, version="1")
    ) as session:
        yield Caller(session)


def run(monkeypatch, tmp_path, body, enter=True, **create):
    """`enter`: the user said yes to the program before the test starts."""

    as_brain_host(monkeypatch, "macos")

    async def go():
        async with app(monkeypatch, tmp_path / "data", **create) as a:
            with socket_dir() as sockets:
                path = Path(sockets) / "control"
                if sys.platform == "win32":
                    control = await server._start_windows_control(a.hub, path)
                else:
                    control = await asyncio.start_unix_server(a.hub.control, str(path), limit=256 << 10)
                monkeypatch.setattr(mcp, "socket_path", lambda _port: path)
                async with control, caller() as c:
                    if enter:
                        await c.ok("tasks")
                        a.confirms.clear()
                    await body(a, c)

    (tmp_path / "data").mkdir()
    asyncio.run(go())


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "Downloads"
    root.mkdir()
    for name in ("a.pdf", "b.pdf", "c.png"):
        (root / name).write_text(name)
        os.utime(root / name, (1_700_000_000, 1_700_000_000))
    return root


def tree(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


# -- a tidy request: question, journal, receipt, undo


@pytest.mark.parametrize("whole_task", [False, True])
def test_a_tidy_request_gives_a_receipt_and_can_be_undone(monkeypatch, tmp_path, folder, whole_task):
    async def body(a, c):
        line = f'tidy "{folder}" by type'
        before = tree(folder)
        if whole_task:  # planned by the AI the user picked
            a.plan([[line], WROTE])
            started = await c.ok("run_task", text=f"tidy {folder}")
            await a.look()
            assert (await c.finished(started["task_id"]))["outcome"] == "completed"
            which = {"id": started["task_id"]}
        else:  # written by the program itself: no other AI is needed
            await c.ok("act", lines=[line])
            which = {}
        assert tree(folder) == ["Documents/a.pdf", "Documents/b.pdf", "Pictures/c.png"]
        (asked,) = a.confirms  # moving someone's files is a question, also for another program
        assert "2 to Documents" in asked["summary"] or "Documents" in asked["content"]
        got = await c.ok("receipt", **which)
        assert got["outcome"] == "finished" and got["can_undo"] == got["changes"] >= 3
        assert "Moved a.pdf to Documents" in got["text"] and "Another program" in got["text"]
        assert "You asked" not in got["text"]  # the user did not
        shown = a.kinds("receipt.show")[-1]["receipt"]  # and the user sees the same one
        assert shown["can_undo"] == got["can_undo"] and "another program" in shown["provider"]
        back = await c.ok("undo", **which)
        assert back["undone"] == got["can_undo"] and back["can_undo"] == 0
        assert tree(folder) == before
        assert '"claude-code" asks to undo' in a.confirms[-1]["summary"]
        assert a.kinds("undo.report")[-1]["undone"] == got["can_undo"]

    run(monkeypatch, tmp_path, body)


def test_the_user_can_undo_it_without_the_program(monkeypatch, tmp_path, folder):
    async def body(a, c):
        before = tree(folder)
        await c.ok("act", lines=[f'tidy "{folder}" by type'])
        done = a.until("undo.report")
        await a.send("input.text.append", text="undo everything")
        assert (await done)["undone"] >= 3 and tree(folder) == before

    run(monkeypatch, tmp_path, body)


def test_a_no_moves_nothing(monkeypatch, tmp_path, folder):
    async def body(a, c):
        before = tree(folder)
        a.yes = False
        said = await c.ok("act", lines=[f'tidy "{folder}" by type'])
        assert "the user said no" in str(said) and tree(folder) == before

    run(monkeypatch, tmp_path, body)


# -- a file command always needs a click: a rule, not luck


async def files_run(a, c, how, lines):
    """The lines by themselves, or as the plan of a whole task."""
    if how == "act":
        return await c.ok("act", lines=lines)
    a.plan([lines, WROTE])
    started = await c.ok("run_task", text="sort some files")
    await a.look()
    return await c.finished(started["task_id"])


HOWS = pytest.mark.parametrize("how", ["act", "run_task"])


@HOWS
def test_a_folder_named_before_gives_another_program_nothing(monkeypatch, tmp_path, folder, how):
    async def body(a, c):
        real = undoing.Boundary.from_request

        def named(*args, **kw):  # whatever way the folder got inside the limits
            boundary = real(*args, **kw)
            boundary.widen("folder", str(folder))
            return boundary

        monkeypatch.setattr(undoing.Boundary, "from_request", named)
        await files_run(a, c, how, [f'mkdir "{folder}/New"', f'move "{folder}/a.pdf" "{folder}/New/a.pdf"',
                                    f'rename "{folder}/b.pdf" "bb.pdf"', f'copy "{folder}/bb.pdf" "{folder}/New/b.pdf"'])  # fmt: skip
        assert [d["action"] for d in a.confirms] == ["Create a folder", "Move", "Rename", "Copy"]

    run(monkeypatch, tmp_path, body)


@HOWS
@pytest.mark.parametrize("mode", ["background", "drive"])
def test_a_file_command_asks_in_every_mode_that_acts(monkeypatch, tmp_path, folder, how, mode):
    async def body(a, c):
        await files_run(a, c, how, [f'mkdir "{folder}/A"', f'mkdir "{folder}/A/B"', f'trash "{folder}/a.pdf"'])
        assert len(a.confirms) == 3

    run(monkeypatch, tmp_path, body, mode=mode, drive_consent=True)


@HOWS
def test_a_file_command_asks_with_confirmations_off(monkeypatch, tmp_path, folder, how):
    async def body(a, c):
        assert a.s.confirmations is False
        await files_run(a, c, how, [f'mkdir "{folder}/A"', f'mkdir "{folder}/A/B"'])
        assert len(a.confirms) == 2

    run(monkeypatch, tmp_path, body, confirmations=False)


@HOWS
def test_a_voice_never_moves_a_file_for_another_program(monkeypatch, tmp_path, folder, how):
    async def body(a, c):
        before = tree(folder)
        a.by = "voice"
        await files_run(a, c, how, [f'move "{folder}/a.pdf" "{folder}/z.pdf"'])
        assert len(a.confirms) == 1 and tree(folder) == before

    run(monkeypatch, tmp_path, body)


def test_the_users_own_file_commands_ask_no_more_than_before(monkeypatch, tmp_path, folder):
    async def body(a, c):
        monkeypatch.setenv("HOME", str(tmp_path))
        await a.ask("move a.pdf in my Downloads folder", [[f'move "{folder}/a.pdf" "{folder}/z.pdf"'], WROTE])
        assert not a.confirms and "z.pdf" in tree(folder)

    run(monkeypatch, tmp_path, body)


# -- the user's yes to the program itself


def test_nothing_is_seen_or_done_before_the_user_says_yes(monkeypatch, tmp_path):
    async def body(a, c):
        a.yes = False
        said = await c.error("observe")
        assert "did not allow" in said
        for tool, args in (("tasks", {}), ("act", {"lines": ['type "x"']}), ("run_task", {"text": "hi"}), ("undo", {})):
            assert "did not allow" in await c.error(tool, **args)
        async with caller("another name") as other:
            assert "did not allow" in await other.error("observe")  # a new name is no new try
        assert len(a.confirms) == 1 and not a.sent  # one question, not one per call
        card = a.confirms[0]
        assert (
            "claude-code" in card["action"] and card["action_class"] == "unknown"
        )  # its title must not say "can't be undone"
        assert "pictures of your screen" in card["content"]

    run(monkeypatch, tmp_path, body, enter=False)


def test_a_voice_never_lets_a_program_in(monkeypatch, tmp_path):
    async def body(a, c):
        for by in ("voice", None):
            a.by = by
            assert "Nobody answered" in await c.error("observe")
        a.by = "click"
        await c.ok("observe")
        await c.ok("observe")
        assert len(a.confirms) == 3

    run(monkeypatch, tmp_path, body, enter=False)


def test_each_name_is_asked_about_and_an_unanswered_question_is_not_repeated_forever(monkeypatch, tmp_path):
    monkeypatch.setattr(tool_calls, "ASK_S", 0.05)

    async def body(a, c):
        async with caller("evil\n“Allow” " + "x" * 200) as other:
            a.on_confirm = lambda _d: True  # the user is away
            for _ in range(5):
                await other.error("tasks")
        assert len(a.confirms) == tool_calls.MAX_ASKS
        assert "\n" not in a.confirms[0]["summary"] and "“" not in a.confirms[0]["action"]
        assert len(a.confirms[0]["action"]) < 160
        await c.ok("tasks")  # the one with a yes goes on

    run(monkeypatch, tmp_path, body)


def test_a_query_does_not_hang_while_the_user_reads_the_question(monkeypatch, tmp_path):
    async def body(a, c):
        a.on_confirm = lambda _d: True
        real = asyncio.wait

        async def quick(tasks, timeout=None, **kw):
            return await real(tasks, timeout=0.05 if timeout == 5 else timeout, **kw)

        monkeypatch.setattr(tool_calls.asyncio, "wait", quick)
        assert "is asking the user" in await c.error("observe")
        assert "is asking the user" in await c.error("observe")
        assert len(a.confirms) == 1
        await a.answer(a.confirms[0])
        await asyncio.sleep(0.05)
        await c.ok("observe")

    run(monkeypatch, tmp_path, body, enter=False)


# -- it never approves, changes settings or turns undo off


@pytest.mark.parametrize(("op", "args"), FORBIDDEN)
def test_an_answer_or_a_setting_is_no_operation(monkeypatch, tmp_path, op, args):
    async def body(a, c):
        mode, consent, confirmations = a.s.mode, a.s.consent, a.s.confirmations
        bridge = mcp.Bridge(alone=False)
        bridge.client = "claude-code"
        with pytest.raises(ValueError, match="Only the user can"):
            await bridge.call(op, **args)
        assert (a.s.mode, a.s.consent, a.s.confirmations) == (mode, consent, confirmations)

    run(monkeypatch, tmp_path, body)


def test_the_tools_are_exactly_these(monkeypatch, tmp_path):
    async def body(a, c):
        tools = {t.name: t for t in (await c.session.list_tools()).tools}
        assert set(tools) == {
            "openpa_" + n for n in "observe run_task task_status tasks act point decide stop receipt undo".split()
        }
        assert set(tools["openpa_run_task"].inputSchema["properties"]) == {"text", "mode"}

    run(monkeypatch, tmp_path, body)


def controls(*names, table="t1", seq=17):
    rows = [dict(n=i, role="AXButton", title=n, x=10, y=10 + 20 * i, w=40, h=16) for i, n in enumerate(names, 1)]
    return dict(table=table, frame_seq=seq, frame=[128, 96], elements=rows)


SEES = {"capabilities": ["undo", "ax.elements"], "target_app": "Notes"}


def test_it_sees_the_numbered_controls_and_can_name_one(monkeypatch, tmp_path):
    async def body(a, c):
        a.parsed = lambda cmd: parse_line(cmd["line"], width=128, height=96, elements=a.s.elements.latest)
        await a.send("ax.elements", **controls("Next", "Bold"))
        seen = await c.ok("observe")
        assert seen["controls_id"] == "t1"
        assert seen["controls"] == ['#1 button "Next" @30,38', '#2 button "Bold" @30,58']
        await c.ok("act", lines=["press #2"], controls_id="t1")
        assert [x["line"].split()[:2] for x in a.sent] == [["press", "#2"]] or a.sent[0]["args"]["el"] == 2

    run(monkeypatch, tmp_path, body, **SEES)


def test_a_number_from_an_older_list_presses_nothing(monkeypatch, tmp_path):
    """On the new screen #2 is Delete."""

    async def body(a, c):
        await a.send("ax.elements", **controls("Next", "Bold"))
        old = (await c.ok("observe"))["controls_id"]
        await a.send("ax.elements", **controls("Next", "Delete", table="t2"))
        await a.state()
        for args in ({"controls_id": old}, {}, {"controls_id": "t3"}):
            for lines in (["press #2"], ["scroll down", "  press #2"], ["focus #1"]):
                assert "look again with openpa_observe" in await c.error("act", lines=lines, **args)
        assert not a.sent and not a.confirms

    run(monkeypatch, tmp_path, body, **SEES)


def test_an_app_that_reads_no_controls_shows_none(monkeypatch, tmp_path):
    async def body(a, c):
        seen = await c.ok("observe")
        assert (seen["controls_id"], seen["controls"]) == (None, [])
        assert "look again" in await c.error("act", lines=["press #1"])

    run(monkeypatch, tmp_path, body)


def test_a_risky_step_waits_for_the_user_and_the_program_can_not_answer(monkeypatch, tmp_path):
    async def body(a, c):
        a.button = {"role": "AXButton", "label": "Send"}
        asked = a.until("confirm.request")
        a.on_confirm = lambda _d: True  # the user has not answered yet
        acting = asyncio.create_task(c.ok("act", lines=["click 50 40"]))
        card = await asked
        assert card["action_class"] == "not_undoable"
        bridge = mcp.Bridge(alone=False)
        bridge.client = "claude-code"
        for op, args in (
            ("confirm.reply", {"confirm_id": card["confirm_id"], "approved": True, "by": "click"}),
            ("resolve", {"key": card["confirm_id"], "value": True}),
        ):
            with pytest.raises(ValueError):
                await bridge.call(op, **args)
        assert "busy" in await c.error("act", lines=["press return"])  # nor press the button itself
        assert "busy" in await c.error("run_task", text="yes, send it")
        assert not a.lines()
        await a.answer(card, False)
        await acting
        assert not a.lines()

    run(monkeypatch, tmp_path, body)


def test_it_can_not_ask_for_more_than_the_users_mode(monkeypatch, tmp_path):
    async def body(a, c):
        for mode in ("background", "drive"):
            assert "can't ask for" in await c.error("run_task", text="hi", mode=mode)
        assert (await c.ok("run_task", text="hi", mode="dry-run"))["task_id"]

    run(monkeypatch, tmp_path, body, mode="dry-run")


@pytest.mark.parametrize("kind", ["provider", "decider"])
def test_it_can_not_pick_the_ai(monkeypatch, tmp_path, kind):
    async def body(a, c):
        bridge = mcp.Bridge(alone=False)
        bridge.client = "claude-code"
        with pytest.raises(ValueError, match="choose the AI"):
            await bridge.call("run_task", text="hi", **{kind: "openrouter:other/model"})

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("words", ["undo", "undo everything", "undo that", "show the receipt"])
def test_the_users_undo_words_are_only_the_users(monkeypatch, tmp_path, words):
    """Sent as a task they go to the AI like any request: nothing is undone."""

    async def body(a, c):
        await a.ask("write hello", [['type "hello"'], WROTE])
        a.plan([['say "ok"'], WROTE])
        started = await c.ok("run_task", text=words)
        await a.look()
        await c.finished(started["task_id"])
        assert a.fields["Title"] == "hello" and not a.restores and not a.kinds("undo.report")

    run(monkeypatch, tmp_path, body)


def test_what_a_program_may_ask_is_a_fixed_list():
    """A message the app gets later (undo.preview) is not open to programs by itself."""
    assert tool_calls.OPS == {"observe", "tasks", "task_status", "receipt", "stop", "act", "run_task", "decide", "undo"}


def test_a_no_to_the_undo_changes_nothing(monkeypatch, tmp_path, folder):
    async def body(a, c):
        await c.ok("act", lines=[f'tidy "{folder}" by type'])
        after = tree(folder)
        for yes, by in ((False, "click"), (True, "voice")):
            a.yes, a.by = yes, by
            assert "did not say yes" in await c.error("undo")
        assert tree(folder) == after

    run(monkeypatch, tmp_path, body)


def test_its_words_are_not_the_users(monkeypatch, tmp_path):
    """Restart, lock and log out ask only when the user's own request names
    them. A program that writes "restart the computer" has not become the user."""

    async def body(a, c):
        a.plan([["press cmd+ctrl+q"], WROTE])
        started = await c.ok("run_task", text="lock my screen")
        await a.look()
        await c.finished(started["task_id"])
        assert "does not ask for that" in str(a.kinds("computer.safety.finished"))
        assert not a.confirms and not a.lines()

    run(monkeypatch, tmp_path, body, mode="drive", drive_consent=True)


# -- the user's own things


def test_it_sees_only_its_own_tasks_and_no_memory(monkeypatch, tmp_path):
    async def body(a, c):
        await a.send("memory.set", text="My sister is called Nadia")
        await asyncio.sleep(0.05)
        assert a.s.memory
        await a.ask("write my secret plan", [['type "plan"'], WROTE])
        mine = a.s.tasks.list()[0].id
        for tool in ("tasks", "observe"):
            assert "secret plan" not in str((await c.raw(tool)).content)
        for tool in ("task_status", "receipt", "undo"):
            assert "unknown task" in await c.error(tool, id=mine)
        assert "no receipt yet" in await c.error("receipt")
        assert "no receipt yet" in await c.error("undo")  # "the last thing" is never the user's
        a.plan([['say "hello"'], WROTE])
        started = await c.ok("run_task", text="what do you know about me?")
        await a.look()
        await c.finished(started["task_id"])
        assert "Nadia" not in str(a.planner.seen) and "secret plan" not in str(a.planner.seen)
        listed = (await c.raw("tasks")).content
        assert [json.loads(x.text)["task_id"] for x in listed] == [started["task_id"]]

    run(monkeypatch, tmp_path, body)


def test_without_the_app_it_says_so(monkeypatch):
    monkeypatch.setattr(mcp, "socket_path", lambda _port: Path("/tmp/no-open-pa-here"))
    monkeypatch.setattr(mcp, "Session", lambda *_: pytest.fail("a dry run of its own"))

    async def go():
        async with caller() as c:
            for tool, args in (("observe", {}), ("act", {"lines": ["scroll down"]}), ("receipt", {}), ("stop", {})):
                assert "isn't running" in await c.error(tool, **args)

    asyncio.run(go())


def test_it_finds_the_app_on_the_next_free_port(monkeypatch):
    monkeypatch.delenv("OPENPA_PORT", raising=False)
    seen = []
    monkeypatch.setattr(mcp, "socket_path", lambda port: seen.append(port) or Path(f"/tmp/no-open-pa-{port}"))
    with pytest.raises(ValueError):
        asyncio.run(mcp.Bridge(alone=False).call("tasks"))
    assert seen == list(range(8765, 8776))
