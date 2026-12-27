"""freefall 3442: a task that ended on a question reached the app as "done",
so it showed a check mark and "Completed". An app that asks for it is told
that the task needs an answer, and when that is settled."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from openpa.brain.loop import RunResult
from openpa.commands import parse_line
from openpa.config import Config
from openpa.server.session import Session

from test_protocol_spec import errors


def with_session(body, *capabilities):
    async def run():
        session = Session(Config(), ws=object())
        session.capabilities = set(capabilities)
        session.emit = AsyncMock()
        try:
            await body(session)
        finally:
            session.ws = None
            await session.close()

    asyncio.run(run())


async def ended(session, status, text="Which folder?"):
    async def run(_):
        return RunResult(status, summary=text, turns=1)

    task = session.tasks.add("Prepare a draft", activate=True)
    session.current = task.id
    await session.plan(SimpleNamespace(run=run, cfg=SimpleNamespace(guide=False), said=[]), task)
    await session.publish_tasks()
    return task


def updates(session, task):
    sent = [c.kwargs for c in session.emit.await_args_list if c.args[0] == "task.updated"]
    for data in sent:
        assert not errors(dict(type="task.updated", id="e1", session="s", ts=1, data=data))
    return [d for d in sent if d["task_id"] == task.id]


@pytest.mark.parametrize("status, outcome", [("asked", "needs_input"), ("done", "completed"), ("failed", "stopped")])
def test_the_app_is_told_how_a_task_ended(status, outcome):
    async def body(session):
        last = updates(session, await ended(session, status))[-1]
        assert last["outcome"] == outcome and last["notes"][-1]
        assert "mode" not in last

    with_session(body, "task.outcome")


def test_an_older_app_gets_what_it_got():
    async def body(session):
        task = await ended(session, "asked")
        assert updates(session, task) and all("outcome" not in d for d in updates(session, task))

    with_session(body)


def test_a_running_task_has_no_outcome():
    async def body(session):
        task = session.tasks.add("Prepare a draft", activate=True)
        await session.publish_tasks()
        assert "outcome" not in updates(session, task)[-1]

    with_session(body, "task.outcome")


def test_a_later_done_for_that_task_settles_the_question():
    async def body(session):
        task = await ended(session, "asked")
        brain = session.brain(model=SimpleNamespace(name="fake:none"))
        brain._task_cmd(parse_line(f"task done {task.id}"))
        await session.publish_tasks()
        assert updates(session, task)[-1]["outcome"] == "completed"
        assert session.describe_mcp(session.tasks.get(task.id))["outcome"] == "completed"

    with_session(body, "task.outcome")
