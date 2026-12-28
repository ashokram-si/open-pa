"""OPA-sec-82: a task that runs when the screen is locked or another user takes
the computer. It stops before its next step, nothing is looked at, answered or
started, and it goes on only after Continue, with a fresh picture."""

import asyncio
import os
import time
from pathlib import Path

import pytest
from brain_host import as_brain_host
from test_server import frame
from undo_fake_app import app, make_hub

from openpa.server import away


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


async def lock(a, locked=True):
    told = a.until("task.hold")
    await a.send("screen.lock", locked=locked)
    return (await told)["state"]


async def quiet(s=0.3):
    await asyncio.sleep(s)


async def go_on(a):
    """Continue, then the app's fresh picture."""
    told = a.until("task.hold", state="none")
    await a.send("task.continue")
    await told
    await a.look()


def begin(a, turns, text="Fill in the title"):
    """Start a task; its receipt is awaited later."""
    a.plan(turns)
    receipt = a.until("receipt.show", 10)

    async def send():
        await a.send("input.text.append", text=text)
        await a.look()

    return receipt, send()


TWO = [['type "one"', 'type "two"', 'done "ok"'], ['type "two"', 'done "ok"'], ['done "ok"']]


def held_at(a, first):
    """The app has the first line and does not answer yet."""
    got = asyncio.get_running_loop().create_future()

    def on(c):
        if c["line"] == first and not got.done():
            got.set_result(c)
            return True

    a.on_command = on
    return got


def test_a_running_task_waits_for_continue_and_looks_again(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path) as a:
            got = held_at(a, 'type "one"')
            receipt, sending = begin(a, TWO)
            await sending
            c = await asyncio.wait_for(got, 5)
            assert await lock(a) == "locked"
            await a.do(c)  # the step already under way ends, and is written down
            asked, newest = len(a.planner.seen), a.s.ring.newest()
            await a.look()  # a picture from behind the lock screen
            await quiet()
            assert a.s.ring.newest() is newest, "no picture is taken in"
            assert a.lines() == ['type "one"'] and len(a.planner.seen) == asked

            assert await lock(a, False) == "paused"
            await a.look()
            await quiet()
            assert a.lines() == ['type "one"'] and len(a.planner.seen) == asked, "unlocking is not Continue"

            await go_on(a)
            got = (await receipt)["receipt"]
            assert a.lines() == ['type "one"', 'type "two"']
            assert len(a.planner.seen) > asked, "it looked again; the old plan is gone"
            assert "locked" in a.planner.seen[asked]
            assert got["outcome"] == "finished" and got["can_undo"] == 2
            assert [x["state"] for x in got["lines"]] == ["done", "done"]

    asyncio.run(run())


def test_continue_waits_for_a_picture_taken_after_it(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path) as a:
            got = held_at(a, 'type "one"')
            receipt, sending = begin(a, TWO)
            await sending
            c = await asyncio.wait_for(got, 5)
            await lock(a)
            await a.do(c)
            await lock(a, False)
            asked = len(a.planner.seen)
            told = a.until("task.hold", state="none")
            await a.send("task.continue")
            await told
            await quiet()
            assert len(a.planner.seen) == asked, "nothing is planned on the old picture"
            await a.look()
            await receipt

    asyncio.run(run())


def test_continue_does_nothing_while_locked(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path) as a:
            got = held_at(a, 'type "one"')
            receipt, sending = begin(a, TWO)
            await sending
            c = await asyncio.wait_for(got, 5)
            await lock(a)
            await a.do(c)
            await a.send("task.continue")
            await a.look()
            await quiet()
            assert a.s.away.locked and a.lines() == ['type "one"']
            a.s.away.close()

    asyncio.run(run())


@pytest.mark.parametrize("stop_while", ["locked", "paused"])
def test_stop_always_works_and_the_receipt_and_undo_stay(monkeypatch, tmp_path, stop_while):
    async def run():
        async with app(monkeypatch, tmp_path) as a:
            got = held_at(a, 'type "one"')
            receipt, sending = begin(a, TWO)
            await sending
            c = await asyncio.wait_for(got, 5)
            await lock(a)
            await a.do(c)
            await quiet()
            if stop_while == "paused":
                assert await lock(a, False) == "paused"
            await a.send("computer.input.nack", scope="escape", cmd_ids=[], released=[])
            r = (await receipt)["receipt"]
            assert r["outcome"] == "stopped" and r["can_undo"] == 1
            if stop_while == "locked":
                assert await lock(a, False) == "none"
            else:
                await quiet(0.2)
                assert a.s.away.state is None, "nothing is left to continue"
            report = a.until("undo.report")
            await a.send("undo.request", scope="last")
            assert (await report)["undone"] == 1 and a.fields["Title"] == ""

    asyncio.run(run())


def test_an_open_question_is_withdrawn_and_asked_again(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path, risk=0.9) as a:
            a.on_confirm = lambda _d: True  # not answered yet
            a.button = {"role": "AXButton", "label": "Send"}
            turns = [["click 20 20", 'done "ok"'], ["click 20 20", 'done "ok"'], ['done "ok"']]
            asked = a.until("confirm.request")
            receipt, sending = begin(a, turns, "Press the button")
            await sending
            old = await asked
            await lock(a)
            await a.answer(old, True, "click")  # whoever is there now
            await quiet()
            assert a.lines() == []
            await lock(a, False)
            again = a.until("confirm.request")
            await go_on(a)
            new = await again
            assert new["confirm_id"] != old["confirm_id"]
            await a.answer(old, True, "click")
            await quiet(0.1)
            assert a.lines() == [], "the old yes counts for nothing"
            await a.answer(new, True, "click")
            assert (await receipt)["receipt"]["outcome"] == "finished"
            assert a.lines() == ["click 20 20"]

    asyncio.run(run())


def test_nothing_new_starts_behind_the_lock(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path) as a:
            assert await lock(a) == "locked"
            for kind, data in [
                ("input.text.append", {"text": "Fill in the title"}),
                ("undo.request", {"scope": "last"}),
                ("undo.preview", {}),
                ("demo.start", {}),
                ("answer.insert", {"text": "hi"}),
                ("live.start", {}),
            ]:
                said = a.until("error", code="screen_locked")
                await a.send(kind, **data)
                assert (await said)["message"] == away.MESSAGE
            for op in ("observe", "act", "run_task", "decide"):
                with pytest.raises(ValueError, match="locked"):
                    await a.s.call(op)
            assert not a.s.tasks.list() and not a.lines() and not a.confirms
            assert await lock(a, False) == "none", "no task ran, so there is nothing to continue"
            assert (await a.ask("Fill in the title", [['type "x"', 'done "ok"']]))["outcome"] == "finished"

    asyncio.run(run())


def test_another_program_asks_nothing_behind_the_lock(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path) as a:
            await lock(a)
            for op, args in [("observe", {}), ("tasks", {}), ("act", {"lines": ["click 1 1"]})]:
                with pytest.raises(ValueError, match="locked"):
                    await a.s.tool.call(op, client="Tool", proof="p", **args)
            assert not a.confirms and not a.s.tool.asks

    asyncio.run(run())


def test_a_queued_task_waits_too(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path) as a:
            got = held_at(a, 'type "one"')
            receipt, sending = begin(a, [['type "one"', 'done "ok"'], ['done "ok"']])
            await sending
            c = await asyncio.wait_for(got, 5)
            await a.send("input.text.append", text="Then write the second title")
            await quiet(0.1)
            assert len(a.s.tasks.list()) == 2
            await lock(a)
            await a.do(c)
            await quiet()
            await lock(a, False)
            await quiet()
            assert [t.status for t in a.s.tasks.list()].count("done") == 0
            await go_on(a)
            await receipt
            for _ in range(60):
                if all(t.status == "done" for t in a.s.tasks.list()):
                    break
                await a.look()
                await quiet(0.1)
            assert all(t.status == "done" for t in a.s.tasks.list())

    asyncio.run(run())


def test_a_lock_between_two_tasks_of_a_list(monkeypatch, tmp_path):
    """The next one does not start while the screen is locked."""

    async def run():
        async with app(monkeypatch, tmp_path) as a:
            s = a.s
            started = []
            old = s.start

            async def start(text, *args, **kw):
                started.append((text, s.away.state))
                if len(started) == 1:
                    out = await old(text, *args, **kw)
                    s.job.add_done_callback(lambda _t: s.away.lock())
                    return out
                return await old(text, *args, **kw)

            s.start = start
            a.plan([['done "ok"']])
            await a.send("input.text.append", text="1. Look at the title\n2. Look at the note")
            for _ in range(20):
                await a.look()
                await quiet(0.05)
            assert s.away.locked and len(started) <= 2
            first = len(started)
            await quiet()
            assert len(started) == first
            await lock(a, False)
            await go_on(a)
            for _ in range(40):
                if not s.turn_busy():
                    break
                await a.look()
                await quiet(0.05)
            assert len(started) > first and all(state is None for _, state in started)

    asyncio.run(run())


def test_file_commands_stop_between_files(monkeypatch, tmp_path):
    home = tmp_path / "home"
    folder = home / "Downloads"
    folder.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: home)
    for i in range(6):
        (folder / f"{i}.pdf").write_text(str(i))
        os.utime(folder / f"{i}.pdf", (time.time() - 9999,) * 2)  # not in use
    data = tmp_path / "data"

    async def run():
        from openpa.undo import files

        async with app(monkeypatch, data) as a:
            real = files.FileActions.move
            moved = []

            def slow(self, *args, **kw):
                out = real(self, *args, **kw)
                moved.append(1)
                if len(moved) == 2:
                    asyncio.run_coroutine_threadsafe(a.s.screen_lock(True), loop).result(5)
                    time.sleep(0.2)
                return out

            loop = asyncio.get_running_loop()
            monkeypatch.setattr(files.FileActions, "move", slow)
            turns = [['tidy "~/Downloads" by type', 'done "ok"'], ['done "ok"']]
            receipt, sending = begin(a, turns, "put my Downloads in order")
            await sending
            for _ in range(100):
                if moved and a.s.away.locked:
                    break
                await quiet(0.05)
            assert a.s.away.locked, a.events[-6:]
            await quiet(0.5)
            assert 2 <= len(moved) <= 3
            await lock(a, False)
            await go_on(a)
            r = (await receipt)["receipt"]
            assert r["can_undo"] >= len(moved), "each file moved is in the receipt"

    asyncio.run(run())


def test_an_undo_waits_between_steps(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path) as a:
            turns = [['type "one"'], ['type "two"', 'done "ok"'], ['done "ok"']]
            r = await a.ask("Fill in the title", turns)
            assert r["can_undo"] == 2

            async def first(d):
                if len(a.restores) == 1:
                    await a.send("screen.lock", locked=True)
                return False

            a.on_restore = first
            report = a.until("undo.report", 10)
            await a.send("undo.request", scope="task", task=r["task"])
            await quiet()
            assert len(a.restores) == 1 and a.fields["Title"] == "one"
            assert await lock(a, False) == "paused"
            await quiet()
            assert len(a.restores) == 1
            await go_on(a)
            assert (await report)["undone"] == 2 and a.fields["Title"] == ""

    asyncio.run(run())


def test_the_time_away_counts_for_no_limit(monkeypatch, tmp_path):
    async def run():
        hub = make_hub(monkeypatch, tmp_path)
        hub.cfg.max_seconds = 1.5
        async with app(monkeypatch, tmp_path, hub=hub) as a:
            got = held_at(a, 'type "one"')
            receipt, sending = begin(a, TWO)
            await sending
            c = await asyncio.wait_for(got, 5)
            await lock(a)
            await a.do(c)
            await quiet(2)
            await lock(a, False)
            await go_on(a)
            assert (await receipt)["receipt"]["outcome"] == "finished"

    asyncio.run(run())


def test_a_key_held_at_the_lock_is_forgotten(monkeypatch, tmp_path):
    """OPA-sec-84: the app let go of it, so the task must not count on it."""

    async def run():
        async with app(monkeypatch, tmp_path) as a:
            got = held_at(a, 'type "one"')
            turns = [["hold shift", 'type "one"', 'done "ok"'], ['type "two"', 'done "ok"'], ['done "ok"']]
            receipt, sending = begin(a, turns)
            await sending
            c = await asyncio.wait_for(got, 5)
            assert a.s.held == {"shift"}
            await lock(a)
            await a.do(c)
            await lock(a, False)
            await go_on(a)
            assert a.s.held == set()
            await receipt

    asyncio.run(run())


def test_live_ends_at_the_lock(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path) as a:

            class Agent:
                audio_overrun = False
                closed = False

                class backend:
                    name = "fake"

                async def close(self):
                    self.closed = True

                def cancel_tools(self):
                    return []

            agent = a.s.live = Agent()
            await lock(a)
            assert agent.closed and a.s.live is None

    asyncio.run(run())


def test_a_bad_lock_message_changes_nothing(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path) as a:
            for bad in ({}, {"locked": "yes"}, {"locked": 1}):
                await a.send("screen.lock", **bad)
            await quiet(0.1)
            assert a.s.away.state is None
            await a.ws.send(frame(a.seq + 1))

    asyncio.run(run())
