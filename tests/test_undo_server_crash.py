"""The brain is killed, the app goes away, or the user stops, at every point
of a task and of an undo. Afterwards nothing is lost, repeated or guessed."""

import asyncio
import shutil
import sqlite3

import pytest

from brain_host import as_brain_host
from test_undo_server import CLICK, WROTE, button, ui, undo
from undo_fake_app import app, make_hub

from openpa.undo import journal as j
from openpa.undo.journal import Journal


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


START = {"Title": "mine", "Wi-Fi": False}


def record_kills(monkeypatch, a, data, kills):
    """Save what a kill would leave, right before and right after every write."""
    real = Journal._append

    def left(when):
        out = data.parent / f"kill-{len(kills)}"
        shutil.copytree(data, out, ignore=shutil.ignore_patterns("*.lock", "*-shm"))
        kills.append((when, out, dict(a.fields), set(a.running), dict(a.pids)))

    def append(self, aid, task, state, info):
        left(f"before {state}")
        real(self, aid, task, state, info)
        left(f"after {state}")

    monkeypatch.setattr(Journal, "_append", append)


def test_a_kill_at_every_write_can_be_undone_or_kept(monkeypatch, tmp_path):
    kills = []
    data = tmp_path / "data"

    async def work():
        async with app(monkeypatch, data, setup=lambda a: a.fields.update(START)) as a:
            button(a, "Wi-Fi", "AXCheckBox")
            with monkeypatch.context() as m:
                record_kills(m, a, data, kills)
                turns = [['type "one"', CLICK, 'open "Calculator"'], ['type "two"'], WROTE]
                await a.ask("write it, turn it on and open Calculator", turns)
                assert (await undo(a, "task"))["undone"] == 4 and a.fields == START

    async def after(when, folder, fields, running, pids):
        hub = make_hub(monkeypatch, folder)

        def setup(a):
            a.fields, a.running, a.pids = dict(fields), set(running), dict(pids)

        async with app(monkeypatch, folder, hub, setup=setup) as a:
            await asyncio.sleep(0.05)
            shown = a.kinds("undo.recover")
            rows = ui(a)
            assert all(r.state not in (j.PREPARED, j.RUNNING, j.UNDOING) for r in rows), (when, rows)
            assert a.fields == fields and not a.sent, when  # looking changed nothing, and nothing is repeated
            if shown:
                (task,) = shown[0]["tasks"]
                assert task["outcome"] in ("interrupted", "finished")
            if not rows:
                return
            report = await undo(a, "task", task=rows[0].task)
            unknown = [r for r in report["rows"] if r["outcome"] == "unknown"]
            # Killed between the launch and its result: nobody knows which copy it was.
            assert all(r["kind"] == "ui.open" for r in unknown), (when, report)
            assert a.fields == START, (when, report)
            opened = [r for r in rows if r.kind == "ui.open" and "after" in r.data]
            assert not (opened and unknown), (when, report)
            if not unknown:
                assert a.running == {"Notes"}, (when, report)

    asyncio.run(work())
    assert len(kills) > 40
    for kill in kills:
        asyncio.run(after(*kill))


def test_keep_leaves_it_and_does_not_ask_again(monkeypatch, tmp_path):
    kills = []
    data = tmp_path / "data"

    async def work():
        async with app(monkeypatch, data) as a:
            with monkeypatch.context() as m:
                record_kills(m, a, data, kills)
                await a.ask("write it", [['type "one"'], WROTE])

    asyncio.run(work())
    _, folder, *_ = [k for k in kills if k[0] == "after running"][-1]

    async def twice():
        hub = make_hub(monkeypatch, folder)
        # The user changed the field meanwhile: we can't tell what happened.
        async with app(monkeypatch, folder, hub, setup=lambda a: a.fields.update(Title="other")) as a:
            await asyncio.sleep(0.05)
            (task,) = a.kinds("undo.recover")[0]["tasks"]
            assert task["lines"][0]["state"] == "unclear"
            await a.send("undo.keep", task=task["task"])
            await asyncio.sleep(0.05)
            assert ui(a)[0].state == j.KEPT and a.fields["Title"] == "other"
        async with app(monkeypatch, folder, hub) as a:
            await asyncio.sleep(0.05)
            assert not a.kinds("undo.recover")

    asyncio.run(twice())


def test_a_second_brain_does_not_call_a_running_task_cut_off(monkeypatch, tmp_path):
    async def go():
        async with app(monkeypatch, tmp_path) as a:
            held = asyncio.Event()

            async def hold(_c):
                held.set()
                return True

            a.on_command = hold
            a.plan([['type "one"'], WROTE])
            await a.send("input.text.append", text="write it")
            await held.wait()
            other = make_hub(monkeypatch, tmp_path)
            async with app(monkeypatch, tmp_path, other) as b:
                await asyncio.sleep(0.05)
                assert not b.kinds("undo.recover") and not other.undo.recovers
            assert ui(a)[0].state == j.RUNNING

    asyncio.run(go())


@pytest.mark.parametrize("how", ["edited", "not a database", "cut short"])
def test_a_damaged_journal_is_set_aside_and_said(monkeypatch, tmp_path, how):
    async def go():
        async with app(monkeypatch, tmp_path) as a:
            await a.ask("write it", [['type "one"'], WROTE])
            a.hub.undo.close()
        path = tmp_path / "undo.sqlite"
        if how == "edited":
            db = sqlite3.connect(path)
            db.executescript("DROP TRIGGER IF EXISTS no_update; DROP TRIGGER IF EXISTS no_delete;")
            for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
                db.execute(f"DROP TRIGGER {name}")
            db.execute("UPDATE events SET data=replace(data, 'one', 'two')")
            db.commit()
            db.close()
        elif how == "not a database":
            path.write_bytes(b"hello " * 1000)
        else:
            path.write_bytes(path.read_bytes()[:5000])
        async with app(monkeypatch, tmp_path, make_hub(monkeypatch, tmp_path)) as a:
            await asyncio.sleep(0.05)
            (said,) = [e for e in a.kinds("error") if e["code"] == "undo_history"]
            kept = list(tmp_path.glob("undo-damaged-*.sqlite"))
            assert len(kept) == 1 and kept[0].name in said["message"]
            assert (await undo(a))["task"] == "none"
            assert (await a.ask("write it", [['type "one"'], WROTE]))["can_undo"] == 1

    asyncio.run(go())


def test_without_a_journal_every_change_asks(monkeypatch, tmp_path):
    (tmp_path / "file").write_text("x")

    async def go():
        async with app(monkeypatch, tmp_path / "file") as a:
            await asyncio.sleep(0.05)
            assert "can't be saved" in a.kinds("error")[0]["message"]
            a.plan([['type "one"'], WROTE])
            done = a.until("task.updated", state="done")
            await a.send("input.text.append", text="write it")
            await done
            assert "could not be saved" in a.confirms[0]["summary"] and a.fields["Title"] == "one"

    asyncio.run(go())


def test_a_full_disk_stops_before_the_app_is_told(monkeypatch, tmp_path):
    async def go():
        async with app(monkeypatch, tmp_path) as a:
            real = Journal._append

            def full(self, aid, task, state, info):
                if state == j.RUNNING:
                    raise sqlite3.OperationalError("database or disk is full")
                real(self, aid, task, state, info)

            await a.ask("look", [WROTE])
            monkeypatch.setattr(Journal, "_append", full)
            a.plan([['type "one"'], WROTE])
            over = a.until("task.updated", state="stopped")
            await a.send("input.text.append", text="write it")
            await over
            assert not a.lines() and a.fields["Title"] == ""

    asyncio.run(go())


def test_a_journal_that_fails_after_the_action_does_not_send_it_again(monkeypatch, tmp_path):
    async def go():
        async with app(monkeypatch, tmp_path) as a:
            real = Journal._append

            def full(self, aid, task, state, info):
                if state in (j.DONE, j.FAILED, j.UNKNOWN) and "after" in info:
                    raise sqlite3.OperationalError("database or disk is full")
                real(self, aid, task, state, info)

            def unreadable(self, aid):
                raise sqlite3.OperationalError("disk I/O error")

            await a.ask("look", [WROTE])

            async def then(c):
                if c.get("journal_id"):
                    monkeypatch.setattr(Journal, "_append", full)
                    monkeypatch.setattr(Journal, "get", unreadable)

            a.on_command = then
            await a.ask("write it", [['type "one"'], WROTE])
            assert a.lines() == ['type "one"'] and a.fields["Title"] == "one"

    asyncio.run(go())


STAGES = ["prepare", "confirm", "look again", "command", "restore"]


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("how", ["stop", "close"])
def test_a_stop_or_a_lost_app_at_each_stage(monkeypatch, tmp_path, stage, how):
    async def go():
        hub = make_hub(monkeypatch, tmp_path)
        async with app(monkeypatch, tmp_path, hub) as a:
            button(a, "Wi-Fi" if stage == "restore" else "Go", "AXCheckBox" if stage == "restore" else "AXButton")
            a.fields["Wi-Fi"] = False
            reached = asyncio.Event()

            async def hold(_d):
                reached.set()
                return True

            async def second(d):
                return await hold(d) if len(a.prepared) > 1 else None

            if stage == "restore":
                await a.ask("turn it on", [[CLICK], WROTE])
                a.on_restore = hold
                await a.send("undo.request", scope="task")
            else:
                name = {"prepare": "on_prepare", "confirm": "on_confirm", "look again": "on_prepare",
                        "command": "on_command"}[stage]  # fmt: skip
                setattr(a, name, second if stage == "look again" else hold)
                a.plan([[CLICK], WROTE])
                await a.send("input.text.append", text="press go")
            async with asyncio.timeout(5):
                await reached.wait()
            journal, sent = a.journal, len(a.lines())
            if how == "stop":
                quiet = a.until("computer.label.updated", label="Paused")
                await a.send("computer.input.nack", scope="escape", cmd_ids=[], released=[])
                await quiet
            else:
                await a.ws.close()
                while hub.sessions:
                    await asyncio.sleep(0.01)
                await asyncio.sleep(0.3)
            assert len(a.lines()) == sent  # nothing went out after it
            tasks = dict.fromkeys(t for (t,) in journal._db.execute("SELECT task FROM events ORDER BY seq"))
            rows = [x for t in tasks for x in journal.task(t)]
            info, changes = rows[0], [x for x in rows if x.kind.startswith("ui.")]
            assert info.data["outcome"] == ("finished" if stage == "restore" else "stopped")
            if stage == "prepare":
                assert not changes  # it was only looking
                return
            (row,) = changes
            want = {"command": j.UNKNOWN, "restore": j.UNDOING}.get(stage, j.FAILED)
            assert row.state == want or (stage == "restore" and row.state == j.UNKNOWN), row
        if stage == "restore":
            # The next session, or the next undo, finds out and finishes.
            async with app(monkeypatch, tmp_path, hub, setup=lambda b: b.fields.update({"Wi-Fi": True})) as b:
                b.button = {"role": "AXCheckBox", "label": "Wi-Fi"}
                await asyncio.sleep(0.05)
                assert (await undo(b, "task", task=row.task))["undone"] == 1 and b.fields["Wi-Fi"] is False

    asyncio.run(go())


def test_an_unknown_result_is_not_sent_again(monkeypatch, tmp_path):
    async def go():
        async with app(monkeypatch, tmp_path) as a:

            async def unclear(c):
                if not c["line"].startswith("type"):
                    return None
                await a.look()
                await a.result(c, ok=False, error="post_failed", outcome="unknown")
                return True

            a.on_command = unclear
            got = await a.ask("write it", [['type "one"'], WROTE])
            assert a.lines() == ['type "one"'] and got["lines"][0]["state"] == "unclear"
            assert len(a.planner.seen) == 1 and got["outcome"] != "finished"  # the task ends here, as before

    asyncio.run(go())


OPEN = ['open "Calculator"']


def test_an_app_opened_before_a_restart_is_closed(monkeypatch, tmp_path):
    async def go():
        async with app(monkeypatch, tmp_path) as a:
            got = await a.ask("open Calculator and look", [OPEN, WROTE])
            pids = a.pids
            assert ui(a)[0].data["target"]["pid"] == 500 and got["can_undo"] == 1
            a.hub.undo.close()

        def setup(b):
            b.running.add("Calculator")
            b.pids = pids

        async with app(monkeypatch, tmp_path, make_hub(monkeypatch, tmp_path), setup=setup) as b:
            assert (await undo(b))["undone"] == 1 and "Calculator" not in b.running
            assert b.restores[-1]["target"] == ui(b)[0].data["target"]

    asyncio.run(go())


@pytest.mark.parametrize("copy", [(777, 1798351420.5), (500, 1798359999.0), None])
def test_another_copy_is_never_closed(monkeypatch, tmp_path, copy):
    """Wrong process number, wrong start time, or the same app from another place."""

    async def go():
        async with app(monkeypatch, tmp_path) as a:
            await a.ask("open Calculator and look", [OPEN, WROTE])
            if copy:
                a.pids["Calculator"] = copy
            else:
                real = a.place
                a.place = lambda n: {**real(n), "identifier": "/Volumes/Disk/Calculator.app"}
            report = await undo(a)
            assert report["undone"] == 0 and report["stopped"] and report["rows"][0]["outcome"] == "conflict"
            assert "Calculator" in a.running and ui(a)[0].state == j.DONE

    asyncio.run(go())


GOOD = {"app": "Calculator", "bundle": "com.x.Calculator", "window": "", "role": "AXApplication", "label": "", "path": "",
        "identifier": "/Applications/Calculator.app", "pid": 500, "started": 1798351420.5}  # fmt: skip


@pytest.mark.parametrize("wrong", [
    {"app": "Mail"}, {"bundle": "com.x.Mail"}, {"identifier": "/Applications/Mail.app"}, {"role": "AXButton"},
    {"pid": None}, {"pid": 0}, {"pid": True}, {"pid": 5.5}, {"pid": "500"}, {"started": None}, {"started": -1},
    {"started": True}, {"window": 3}, {"extra": 1},
])  # fmt: skip
def test_a_result_can_not_point_undo_at_another_app(monkeypatch, tmp_path, wrong):
    async def go():
        async with app(monkeypatch, tmp_path) as a:
            a.opened = {**GOOD, **wrong}
            await a.ask("open Calculator and look", [OPEN, WROTE])
            (row,) = ui(a)
            assert row.state == j.DONE and row.data["target"] == {**GOOD, "pid": None, "started": None}
            assert (await undo(a))["undone"] == 0 and "Calculator" in a.running

    asyncio.run(go())


def test_only_an_opened_app_may_get_a_new_target(monkeypatch, tmp_path):
    async def go():
        async with app(monkeypatch, tmp_path) as a:

            async def sly(c):
                await a.look()
                await a.result(c, after=a.run(c))
                return True

            real = a.result

            async def result(c, *args, **kw):
                await a.send("computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=True, undo=dict(
                    id=c["journal_id"], outcome="done", after=kw["after"], target=GOOD))])  # fmt: skip

            a.result = lambda c, *x, **kw: (result if c.get("journal_id") else real)(c, *x, **kw)
            a.on_command = sly
            await a.ask("write it", [['type "one"'], WROTE])
            assert ui(a)[0].data["target"] == a.target("Title")

    asyncio.run(go())
