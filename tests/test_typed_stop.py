"""Typing "stop" stops, as saying it does (Plane OPA-ai-45)."""

import asyncio

from test_claude_tool import WROTE
from undo_fake_app import app

from brain_host import as_brain_host


def run(monkeypatch, tmp_path, body):
    as_brain_host(monkeypatch, "macos")

    async def go():
        async with app(monkeypatch, tmp_path) as a:
            await body(a)

    asyncio.run(go())


def test_typed_stop_stops_the_task_that_runs(monkeypatch, tmp_path):
    async def body(a):
        a.plan([["wait 5000"], ['type "late"'], WROTE])
        running = a.until("task.updated", state="active")
        await a.send("input.text.append", text="write a long letter")
        await a.look()
        await running
        stopped = a.until("task.updated", state="stopped")
        await a.send("input.text.append", text="stop")
        await stopped
        assert a.s.job is None or a.s.job.done()
        assert "late" not in str(a.lines()) and len(a.s.tasks.list()) == 1

    run(monkeypatch, tmp_path, body)


def test_typed_stop_with_nothing_running_starts_nothing(monkeypatch, tmp_path):
    async def body(a):
        a.plan([['type "no"'], WROTE])
        await a.send("input.text.append", text="Stop.")
        await a.look()
        await asyncio.sleep(0.1)
        assert not a.planner.seen and not a.s.tasks.list()

    run(monkeypatch, tmp_path, body)
