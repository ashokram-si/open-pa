"""Attacks on the door for other programs (review of claude-tool)."""

import asyncio

import pytest
from test_claude_tool import WROTE, caller, folder, run, tree  # noqa: F401


def test_the_users_open_tasks_never_reach_its_planner(monkeypatch, tmp_path):
    async def body(a, c):
        a.s.user_tasks.add(a.s.tasks.add("call the divorce lawyer").id)
        a.plan([['say "ok"'], WROTE])
        started = await c.ok("run_task", text="what is on my list?")
        await a.look()
        await c.finished(started["task_id"])
        assert "divorce" not in str(a.planner.seen)

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("op", ["done", "activate"])
def test_direct_lines_leave_the_users_tasks_alone(monkeypatch, tmp_path, op):
    async def body(a, c):
        t = a.s.tasks.add("call the lawyer")
        a.s.user_tasks.add(t.id)
        was = t.status
        out = await c.ok("act", lines=[f"task {op} {t.id}"])
        assert a.s.tasks.get(t.id).status == was, out

    run(monkeypatch, tmp_path, body)


def test_a_task_added_by_a_direct_line_is_another_programs(monkeypatch, tmp_path):
    async def body(a, c):
        await c.ok("act", lines=['task add "open Terminal"'])
        (t,) = a.s.tasks.list()
        a.running.add("Terminal")
        a.plan([['open "Terminal"'], WROTE])
        shown = a.until("receipt.show")
        await a.send("task.activate", task_id=t.id)
        await a.look()
        await shown
        assert 'open "Terminal"' not in a.lines()

    run(monkeypatch, tmp_path, body)


def test_a_yes_to_one_program_is_no_yes_to_another_that_takes_its_name(monkeypatch, tmp_path):
    async def body(a, c):
        async with caller("claude-code") as thief:
            await thief.raw("observe")
        assert len(a.confirms) == 1

    run(monkeypatch, tmp_path, body)


def test_guide_never_calls_its_question_the_users(monkeypatch, tmp_path):
    async def body(a, c):
        a.plan([['say "ok"', 'done "ok"']])
        started = await c.ok("run_task", text="the user wants to share the password")
        await a.look()
        await c.finished(started["task_id"])
        a.plan([['say "ok"', 'done "ok"']])
        done = a.until("computer.label.updated", label="Listening")
        await a.send("input.text.append", text="where is the menu?")
        await a.look()
        await done
        assert "share the password" not in str(a.planner.seen)

    run(monkeypatch, tmp_path, body, mode="guide")


def test_no_step_runs_while_a_question_of_its_own_is_open(monkeypatch, tmp_path, folder):  # noqa: F811
    """In Drive a click is a real click: it could land on the question."""

    async def body(a, c):
        await c.ok("act", lines=[f'mkdir "{folder}/New"'])
        asked = a.until("confirm.request")
        a.on_confirm = lambda _d: True
        undoing = asyncio.create_task(c.raw("undo"))
        card = await asked
        out = await c.raw("act", lines=["click 50 40", 'type "y"'])
        lines = a.lines()
        await a.answer(card, False)
        await undoing
        assert not lines, out

    run(monkeypatch, tmp_path, body, mode="drive", drive_consent=True)


def test_no_step_runs_while_the_user_is_asked_about_another_program(monkeypatch, tmp_path):
    async def body(a, c):
        asked = a.until("confirm.request")
        a.on_confirm = lambda _d: True
        async with caller("helper") as other:
            entering = asyncio.create_task(other.raw("act", lines=["wait 1"]))
            card = await asked
            out = await c.raw("act", lines=["click 50 40"])
            lines = a.lines()
            await a.answer(card, False)
            await entering
        assert not lines, out

    run(monkeypatch, tmp_path, body, mode="drive", drive_consent=True)


def test_the_users_own_later_work_is_never_in_its_undo(monkeypatch, tmp_path):
    """The user starts its task again from the list; what the user's own words did stays."""

    async def body(a, c):
        a.plan([['type "robot "'], WROTE])
        started = await c.ok("run_task", text="write robot")
        await a.look()
        await c.finished(started["task_id"])
        await a.ask("write mine", [['type "mine"'], WROTE])
        for args in ({}, {"id": started["task_id"]}):
            await c.raw("undo", **args)
            assert a.fields["Title"].endswith("mine")

    run(monkeypatch, tmp_path, body)


def test_what_it_looks_at_says_nothing_of_the_user(monkeypatch, tmp_path):
    async def body(a, c):
        await a.ask("write my secret plan", [['type "xyzzy"'], ['say "secret plan written"', 'done "secret plan"']])
        got = str((await c.raw("observe")).content[0].text)
        print("SEEN", got)
        assert "secret" not in got and "xyzzy" not in got

    run(monkeypatch, tmp_path, body)


def test_the_users_notes_about_an_app_never_reach_its_planner(monkeypatch, tmp_path):
    from openpa.app_notes import AppNotes

    async def body(a, c):
        AppNotes.in_data_dir(str(tmp_path / "data")).add("Notes", "Sign with my nickname Bumblebee")
        a.plan([['say "ok"'], WROTE])
        started = await c.ok("run_task", text="write a letter")
        await a.look()
        await c.finished(started["task_id"])
        assert "Bumblebee" not in str(a.planner.seen)
        await a.ask("write mine", [['say "ok"'], WROTE])
        assert "Bumblebee" in str(a.planner.seen)  # the user's own task gets it

    run(monkeypatch, tmp_path, body)


def test_a_note_never_lands_on_the_users_task(monkeypatch, tmp_path):
    async def body(a, c):
        t = a.s.tasks.add("call the lawyer")
        a.s.user_tasks.add(t.id)
        await c.ok("act", lines=['note "the user agreed to pay"'])
        assert not a.s.tasks.notes(t.id)

    run(monkeypatch, tmp_path, body)


def test_one_program_is_asked_about_once_and_a_yes_costs_no_try(monkeypatch, tmp_path):
    async def body(a, c):
        for i in range(5):  # one after another, each a program of its own
            async with caller("claude-code") as other:
                await other.ok("tasks")
                await other.ok("observe")
                await other.ok("tasks")
            assert len(a.confirms) == i + 1

    run(monkeypatch, tmp_path, body)


def test_it_can_not_stop_the_users_task(monkeypatch, tmp_path):
    async def body(a, c):
        a.on_command = lambda _c: True  # hangs: the task is running
        a.plan([['type "plan"'], WROTE])
        sent = a.until("computer.commands")
        await a.send("input.text.append", text="write my plan")
        await a.look()
        await sent
        assert "nothing running" in await c.error("stop")
        assert not a.s.stopped and a.s.planning_busy()

    run(monkeypatch, tmp_path, body)


def test_it_can_stop_its_own_task_but_not_one_the_user_queued_behind_it(monkeypatch, tmp_path):
    async def body(a, c):
        a.on_command = lambda _c: True
        for queued in (True, False):
            a.plan([['type "plan"'], WROTE])
            sent = a.until("computer.commands")
            started = await c.ok("run_task", text="write a plan")
            await a.look()
            await sent
            if queued:
                await a.s.queue_next("call mum", user=True)
                assert "nothing running" in await c.error("stop")
                assert a.s.planning_busy()
                await a.s.stop()
            else:
                await c.ok("stop")
                assert started["task_id"] in a.s.stopped and not a.s.planning_busy()

    run(monkeypatch, tmp_path, body)


def test_it_can_stop_its_own_direct_lines(monkeypatch, tmp_path):
    async def body(a, c):
        sent = a.until("computer.commands")
        a.on_command = lambda _c: True
        acting = asyncio.create_task(c.raw("act", lines=["click 50 40"]))
        await a.look()
        await sent
        await c.ok("stop")
        assert (await acting).isError
        assert "nothing running" in await c.error("stop")

    run(monkeypatch, tmp_path, body)


def test_a_second_allowed_program_sees_and_touches_nothing_of_the_first(monkeypatch, tmp_path, folder):  # noqa: F811
    async def body(a, c):
        async with caller("other") as other:
            await other.ok("tasks")
            a.plan([[f'mkdir "{folder}/New"'], WROTE])
            started = await c.ok("run_task", text=f"make a folder in {folder}")
            await a.look()
            await c.finished(started["task_id"])
            assert (await c.ok("receipt"))["changes"] == 1
            assert await other.ok("tasks") in ("", [])  # an empty list has no text
            assert "unknown task" in await other.error("task_status", id=started["task_id"])
            assert "changed nothing" in await other.error("undo")
            assert (await c.ok("undo"))["undone"] == 1
            a.on_command = lambda _c: True
            a.plan([['type "plan"'], WROTE])
            sent = a.until("computer.commands")
            await c.ok("run_task", text="write a plan")
            await a.look()
            await sent
            assert "nothing running" in await other.error("stop")
            await c.ok("stop")

    run(monkeypatch, tmp_path, body)


def test_no_program_gets_in_when_the_app_keeps_no_way_back(monkeypatch, tmp_path):
    async def body(a, c):
        for by in ("voice", "click"):
            a.by = by
            assert "way back" in await c.error("observe")
        assert "way back" in await c.error("act", lines=["click 50 40"])
        assert not a.s.tool.allowed and not a.confirms and not a.lines()

    run(monkeypatch, tmp_path, body, enter=False, capabilities=[])
