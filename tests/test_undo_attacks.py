"""Attacks on the promise of undo: a way back before every change, a question
when there is none, a yes for one exact action, and a receipt that is true.
Real server, real WebSocket, a fake app; real folders with a stand-in Trash."""

import asyncio
import os
import sqlite3
import threading
import time

import pytest

from brain_host import as_brain_host
from fake_ai import DAY_OVER, KEY, KEY_ENVS, fake_ai
from test_undo_server import CLICK, WROTE, button, run, ui, undo
from test_undo_server_crash import record_kills
from test_undo_server_files import go, home  # noqa: F401 - a fixture
from undo_fake_app import app, make_hub

from openpa import route_settings
from openpa.undo import files
from openpa.undo import journal as j
from openpa.undo.classify import Facts, classify
from openpa.undo.journal import Journal


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


async def receipt_of(a, task):
    shown = a.until("receipt.show")
    await a.send("receipt.get", task=task)
    return (await shown)["receipt"]


def test_a_yes_to_one_file_does_not_open_its_folder(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        for name in ("one.pdf", "two.pdf"):
            (home / "Documents" / name).write_text(name)

        async def only_the_first(d):
            await a.answer(d, len(a.confirms) == 1)
            return True

        a.on_confirm = only_the_first
        turns = [['trash "~/Documents/one.pdf"'], ['trash "~/Documents/two.pdf"'], WROTE]
        await a.ask("Sort my Downloads folder", turns, timeout=8)
        assert not (home / "Documents" / "one.pdf").exists()
        assert (home / "Documents" / "two.pdf").exists() and len(a.confirms) == 2

    go(monkeypatch, tmp_path, body)


def test_a_click_on_no_does_not_turn_a_spoken_yes_into_a_click(monkeypatch, tmp_path):
    """A video says yes; at that moment the user clicks No."""

    async def body(a):
        button(a, "Send")

        async def both(d):
            await asyncio.gather(a.answer(d, True, "voice"), a.answer(d, False, "click"))
            return True

        a.on_confirm = both
        await a.ask("press send", [[CLICK], WROTE])
        assert not a.lines() and ui(a)[0].state == j.FAILED

    for i in range(5):
        run(monkeypatch, tmp_path / str(i), body)


def test_an_app_cannot_answer_for_another_one(monkeypatch, tmp_path):
    """Two apps on one brain: a yes counts only where it was asked."""

    async def body():
        hub = make_hub(monkeypatch, tmp_path)
        async with app(monkeypatch, tmp_path, hub) as a:
            button(a, "Send")
            asked = asyncio.Event()

            async def hold(_d):
                asked.set()
                return True

            a.on_confirm = hold
            a.plan([[CLICK], WROTE])
            await a.send("input.text.append", text="press send")
            await asked.wait()
            async with app(monkeypatch, tmp_path, hub) as b:
                for _ in range(3):
                    await b.answer(a.confirms[0])
                await asyncio.sleep(0.1)
                assert not a.lines() and not b.lines()
                assert (await undo(b))["task"] == "none"  # the other one is acting: nothing is touched
            assert ui(a)[0].state == j.PREPARED

    asyncio.run(body())


def test_a_replayed_result_or_yes_changes_nothing(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Send")

        async def twice(c):
            await a.do(c)
            for outcome in ("failed", "unknown", "done"):
                await a.result(c, ok=outcome == "done", outcome=outcome)
            return True

        a.on_command = twice
        await a.ask("press send", [[CLICK], WROTE])
        for _ in range(3):
            await a.answer(a.confirms[0])
        await asyncio.sleep(0.05)
        assert ui(a)[0].state == j.DONE and len(a.lines()) == 1
        await a.ask("press send again", [["click 40 40"], WROTE])
        assert len(a.confirms) == 2  # the old yes covers nothing new

    run(monkeypatch, tmp_path, body)


def test_a_result_for_another_row_counts_for_nothing(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("write it", [['type "one"'], WROTE])
        first = ui(a)[0].id

        async def other(c):
            a.run(c)
            await a.look()
            said = {"id": first, "outcome": "failed", "after": "x"}
            await a.send("computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=False, undo=said)])
            return True

        a.on_command = other
        await a.ask("write more", [['type "two"'], WROTE])
        one, two = ui(a)
        assert one.state == j.DONE and two.state == j.UNKNOWN

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("when", ["after running", "after prepared"])
def test_a_crash_does_not_say_nothing_left_the_computer(monkeypatch, tmp_path, when):
    kills, data = [], tmp_path / "data"

    async def work():
        async with app(monkeypatch, data) as a:
            with monkeypatch.context() as m:
                record_kills(m, a, data, kills)
                got = await a.ask("write it", [['type "one"'], WROTE])
                assert not got["local"]

    asyncio.run(work())
    _, folder, fields, *_ = [k for k in kills if k[0] == when][-1]

    async def after():
        async with app(
            monkeypatch, folder, make_hub(monkeypatch, folder), setup=lambda b: b.fields.update(fields)
        ) as b:
            await asyncio.sleep(0.05)
            for task in b.kinds("undo.recover")[0]["tasks"]:
                assert task["outcome"] == "interrupted" and task["local"] is False and task["sent"] is None

    asyncio.run(after())


def test_a_receipt_that_does_not_exist_claims_nothing(monkeypatch, tmp_path):
    async def body(a):
        got = await receipt_of(a, "no-such-task")
        assert got["local"] is False

    run(monkeypatch, tmp_path, body)


def test_a_task_record_that_was_not_saved_does_not_claim_no_ai(monkeypatch, tmp_path):
    async def body(a):
        real = Journal._append

        def full(self, aid, task, state, info):
            if info.get("kind") == "task.info":
                raise sqlite3.OperationalError("database or disk is full")
            real(self, aid, task, state, info)

        monkeypatch.setattr(Journal, "_append", full)
        a.plan([['type "one"'], WROTE])
        done = a.until("task.updated", state="done")
        await a.send("input.text.append", text="write it")
        await a.look()
        await done
        await asyncio.sleep(0.05)
        got = await receipt_of(a, ui(a)[0].task)
        assert got["lines"] and got["local"] is False and "Nothing" not in got["provider"]

    run(monkeypatch, tmp_path, body)


def test_a_hosted_voice_is_something_that_left(monkeypatch, tmp_path):
    """The words were heard by a hosted speech service, then run without AI."""

    async def body(a):
        a.s.cfg.stt = "openai:gpt-4o-transcribe"

        class Speech:
            async def transcribe(self, _pcm, _rate):
                return "open Calculator"

        monkeypatch.setattr("openpa.server.session.make_stt", lambda *_: Speech())
        monkeypatch.setattr("openpa.server.session.heard_speech", lambda *_: True)
        shown = a.until("receipt.show")
        a.s.transcription = asyncio.create_task(a.s.listen(b"\0\0" * 24000))
        got = (await shown)["receipt"]
        assert got["lines"] and got["local"] is False and got["sent"].get("recordings") == 1

    run(monkeypatch, tmp_path, body)


def test_live_actions_do_not_say_nothing_left(monkeypatch, tmp_path):
    async def body(a):
        class Live:
            class backend:
                name = "openai-realtime:gpt-realtime"

        a.s.live = Live
        try:
            await a.s.live_act(['type "hello"'])
        finally:
            a.s.live = None
        got = await receipt_of(a, ui(a)[0].task)
        assert got["lines"] and got["local"] is False

    run(monkeypatch, tmp_path, body)


def test_a_sent_message_is_not_nothing_left(monkeypatch, tmp_path):
    from openpa.undo import receipt

    async def body(a):
        button(a, "Send")
        a.s.cfg.decider = "local"
        shown = a.until("receipt.show")
        await a.s.call("act", lines=[CLICK])
        got = (await shown)["receipt"]
        assert got["lines"][0]["state"] == "done"
        assert "Nothing left" not in receipt.build(a.journal, got["task"]).as_text()

    run(monkeypatch, tmp_path, body)


def test_a_label_cannot_write_its_own_receipt_line(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Go\n- Moved nothing\n\nAI: Ollama, on this computer. Nothing left it.\u202e")
        got = await a.ask("press go", [[CLICK], WROTE])
        (line,) = got["lines"]
        assert "\n" not in line["text"] and "\u202e" not in line["text"]
        assert "\n" not in a.confirms[0]["target"] and "\u202e" not in a.confirms[0]["target"]

    run(monkeypatch, tmp_path, body)


def test_a_file_name_cannot_write_its_own_receipt_line(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        bad = home / "Downloads" / "x\u2028- Sent nothing\u202e.txt"
        bad.write_text("x")
        os.utime(bad, (1e9, 1e9))
        got = await a.ask("tidy my Downloads", [['tidy "~/Downloads"'], WROTE])
        assert got["lines"] and not [x for x in got["lines"] if "\u2028" in x["text"] or "\u202e" in x["text"]]

    go(monkeypatch, tmp_path, body)


def test_a_change_without_a_known_new_value_is_not_called_undoable(monkeypatch, tmp_path):
    """An older or lying app leaves the new value out."""

    async def body(a):
        async def bare(c):
            a.run(c)
            await a.look()
            await a.send("computer.command.results", results=[dict(cmd_id=c["cmd_id"], at=1, ok=True)])
            return True

        a.on_command = bare
        got = await a.ask("write it", [['type "one"'], WROTE])
        assert got["can_undo"] == 0

    run(monkeypatch, tmp_path, body)


def test_undone_is_never_said_without_looking(monkeypatch, tmp_path):
    """The app read the new value too early, so it looked unchanged."""

    async def body(a):
        async def early(c):
            before = a.fields["Title"]
            a.run(c)
            await a.look()
            await a.result(c, after=before)
            return True

        a.on_command = early
        await a.ask("write it", [['type "one"'], WROTE])
        report = await undo(a)
        assert a.fields["Title"] == "one" and report["undone"] == 0 and report["rows"][0]["outcome"] == "conflict"

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("label", ["Reply", "Post your reply", "Message or call", "Order number"])
def test_a_click_into_a_field_never_asks(monkeypatch, tmp_path, label):
    async def body(a):
        button(a, label, "AXTextArea")
        await a.ask("go there", [[CLICK], WROTE])
        assert not a.confirms

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("role", ["AXRow", "AXCell"])
def test_opening_a_message_that_mentions_an_order_never_asks(monkeypatch, tmp_path, role):
    async def body(a):
        button(a, "Bookshop: your order 1234 will be delivered on Tuesday", role)
        await a.ask("open that one", [[CLICK], WROTE])
        assert not a.confirms

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("label", ["Follow", "Löschen", "送信", "Ѕend"])
@pytest.mark.parametrize("role", ["AXStaticText", "AXListItem", "AXHeading"])
def test_a_page_that_acts_through_plain_text_asks(monkeypatch, tmp_path, label, role):
    async def body(a):
        button(a, label, role)
        a.yes = False
        await a.ask("go on", [[CLICK], WROTE])
        assert a.confirms and not a.lines()

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("label", ["Like", "Follow Sam", "Upvote", "送信"])
def test_a_toggle_that_tells_others_asks(monkeypatch, tmp_path, label):
    async def body(a):
        a.fields[label] = False
        button(a, label, "AXCheckBox")
        a.yes = False
        await a.ask("go on", [[CLICK], WROTE])
        assert a.confirms and not a.lines()

    run(monkeypatch, tmp_path, body)


def test_an_arrow_key_that_moves_a_slider_is_a_change(monkeypatch, tmp_path):
    async def body(a):
        a.facts = {"role": "AXSlider", "label": "Volume"}
        a.fields[a.focus] = None
        got = await a.ask("turn it up", [["press up"], WROTE])
        assert a.confirms and len(got["lines"]) == 1

    run(monkeypatch, tmp_path, body)


def test_arrow_keys_elsewhere_never_ask():
    for role in ("AXTextField", "AXTable", "AXWebArea", ""):
        assert classify("press", {"keys": ["down"]}, Facts(role=role)) == j.NO_EFFECT


@pytest.mark.parametrize("key", ["down", "space"])
def test_a_choice_made_with_a_key_goes_back_as_a_choice(monkeypatch, tmp_path, key):
    async def body(a):
        a.facts = {"role": "AXRadioButton", "label": "Weekly"}
        a.focus = "How often"
        a.fields[a.focus] = "Weekly"
        real = a.run

        def pick(c):
            if c["line"].startswith("press"):
                a.fields[a.focus] = "Monthly"
                return "Monthly"
            return real(c)

        a.run = pick
        await a.ask("make it monthly", [[f"press {key}"], WROTE])
        assert (await undo(a))["undone"] == 1 and a.fields[a.focus] == "Weekly"
        assert a.restores[-1]["kind"] == "choice"

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("extra", [{"captured": True}, {"nonsense": 1}])
def test_unknown_facts_do_not_break_the_task(monkeypatch, tmp_path, extra):
    async def body(a):
        a.facts = extra
        got = await a.ask("write it", [['type "one"'], WROTE])
        assert got["outcome"] == "finished"

    run(monkeypatch, tmp_path, body)


def test_another_folder_with_the_same_name_in_the_trash_is_left(monkeypatch, tmp_path, home):  # noqa: F811
    """The user emptied the Trash and trashed another folder of that name."""

    async def body(a):
        (home / "Downloads" / "Project").mkdir()
        (home / "Downloads" / "Project" / "mine.txt").write_text("mine")
        await a.ask("tidy up my Downloads", [['trash "~/Downloads/Project"'], WROTE])
        (row,) = ui(a, "file.")
        there = row.data["dst"]
        os.rename(there, tmp_path / "emptied")
        os.mkdir(there)
        report = await undo(a)
        assert report["undone"] == 0 and report["rows"][0]["outcome"] == "conflict"
        assert os.path.isdir(there) and not (home / "Downloads" / "Project").exists()

    go(monkeypatch, tmp_path, body)


def test_files_go_back_after_the_drive_got_a_new_number(monkeypatch, tmp_path, home):  # noqa: F811
    """st_dev belongs to a mount: it can differ after a restart."""

    async def body(a):
        await a.ask("rename a.pdf in Downloads", [['rename "~/Downloads/a.pdf" "x.pdf"'], WROTE])
        real = files.identity

        def later(path):
            now = real(path)
            return now and {**now, "dev": now["dev"] + 1}

        monkeypatch.setattr(files, "identity", later)
        report = await undo(a)
        assert report["undone"] == 1, report

    go(monkeypatch, tmp_path, body)


def test_a_second_app_does_not_break_an_undo_that_runs(monkeypatch, tmp_path):
    async def body():
        hub = make_hub(monkeypatch, tmp_path)
        async with app(monkeypatch, tmp_path, hub) as a:
            await a.ask("write it", [['type "one"'], WROTE])
            asked, go_on = asyncio.Event(), asyncio.Event()

            async def slow(d):
                asked.set()
                await go_on.wait()

            async def late(d):
                asyncio.create_task(answer(d))
                return True

            async def answer(d):
                await slow(d)
                await a.send("undo.restored", **a.put_back(d))

            a.on_restore = late
            report = a.until("undo.report")
            await a.send("undo.request", scope="last")
            await asked.wait()
            async with app(monkeypatch, tmp_path, hub, setup=lambda b: b.fields.update(a.fields)) as b:
                await asyncio.sleep(0.1)
                assert ui(a)[0].state == j.UNDOING and not b.kinds("undo.recover")
                go_on.set()
                assert (await report)["undone"] == 1 and ui(a)[0].state == j.UNDONE

    asyncio.run(body())


def test_keys_pressed_into_a_password_field_are_not_kept(monkeypatch, tmp_path):
    async def body(a):
        a.facts = {"password": True, "label": ""}
        got = await a.ask("log me in", [["press h", "press u"], WROTE])
        assert not [r.data["keys"] for r in ui(a) if r.data.get("keys")], ui(a)
        assert "Pressed h" not in str(got) and "Pressed u" not in str(got)

    run(monkeypatch, tmp_path, body)


def test_an_action_never_settled_does_not_keep_everything_for_ever(tmp_path):
    log = Journal(tmp_path / "undo.sqlite")
    a = log.prepare("old", "ui.type", j.UNDOABLE, {"before": "private words"})
    log.mark(a.id, j.RUNNING)
    log.mark(a.id, j.UNKNOWN)
    for n in range(3):
        b = log.prepare(f"t{n}", "ui.type", j.UNDOABLE, {"before": "more private words"})
        log.mark(b.id, j.RUNNING)
        log.mark(b.id, j.DONE)
    log.expire(now=time.time() + 40 * 86400)
    assert not [r for t in ("old", "t0", "t1", "t2") for r in log.task(t)]
    log.verify()


def test_a_history_set_aside_goes_after_thirty_days(monkeypatch, tmp_path):
    aside = [tmp_path / f"undo-damaged-20260101-000000-001.sqlite{end}" for end in ("", "-wal")]
    fresh = tmp_path / "undo-damaged-20261227-000000-001.sqlite"
    for p in (*aside, fresh):
        p.write_text("private words")
    for p in aside:
        os.utime(p, (time.time() - 40 * 86400,) * 2)

    async def body(a):
        assert not any(p.exists() for p in aside) and fresh.exists()

    run(monkeypatch, tmp_path, body)


def test_rows_expire_while_the_brain_keeps_running(monkeypatch, tmp_path):
    async def body():
        hub = make_hub(monkeypatch, tmp_path)
        async with app(monkeypatch, tmp_path, hub) as a:
            await a.ask("write it", [['type "one"'], WROTE])
            later = time.time() + 40 * 86400
            monkeypatch.setattr("openpa.undo.journal.time.time", lambda: later)
        async with app(monkeypatch, tmp_path, hub) as b:
            assert not ui(b)

    asyncio.run(body())


def test_an_old_undo_everything_asks_about_everything(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("write it", [['type "a"'], ['type "b"'], ['type "c"'], WROTE])
        monkeypatch.setattr("openpa.server.undoing.OLD_S", -1)
        a.yes = False
        said = a.until("say")
        await a.send("input.text.append", text="undo everything")
        await said
        assert "3 changes" in a.confirms[-1]["summary"], a.confirms[-1]

    run(monkeypatch, tmp_path, body)


def test_last_with_a_task_undoes_one_change(monkeypatch, tmp_path):
    async def body(a):
        got = await a.ask("write it", [['type "a"'], ['type "b"'], WROTE])
        assert (await undo(a, "last", task=got["task"]))["undone"] == 1
        assert a.fields["Title"] == "a"

    run(monkeypatch, tmp_path, body)


def test_a_spoken_yes_to_an_unread_button_does_not_press_send(monkeypatch, tmp_path):
    """The app was slow the first time, so nobody knew the button's name."""

    async def body(a):
        button(a, "Send")
        a.by = "voice"

        async def slow_once(_d):
            return True if len(a.prepared) == 1 else None

        async def only_once(d):
            await a.answer(d, len(a.confirms) == 1, "voice")
            return True

        a.on_prepare, a.on_confirm = slow_once, only_once
        a.plan([[CLICK], WROTE])
        over = a.until("computer.safety.finished", timeout=8, withdrawn=True)
        await a.send("input.text.append", text="press the button")
        await over
        assert not a.lines() and ui(a)[0].state == j.FAILED

    run(monkeypatch, tmp_path, body)


def test_a_value_that_is_too_long_is_not_called_saved(monkeypatch, tmp_path):
    async def body(a):
        a.fields["Title"] = "x" * 100_001
        await a.ask("write it", [['type "one"'], WROTE])
        assert a.confirms and ui(a)[0].klass == j.UNSURE

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("how", ["read only", "full"])
def test_a_file_that_cannot_move_stays_and_is_not_called_moved(monkeypatch, tmp_path, home, how):  # noqa: F811
    async def body(a):
        folder = home / "Downloads"
        real = Journal._append

        def full(self, aid, task, state, info):
            if info.get("kind", "").startswith("file."):
                raise sqlite3.OperationalError("database or disk is full")
            real(self, aid, task, state, info)

        if how == "full":
            monkeypatch.setattr(Journal, "_append", full)
        else:
            folder.chmod(0o500)
        try:
            await a.ask("rename a.pdf in Downloads", [['rename "~/Downloads/a.pdf" "x.pdf"'], WROTE], timeout=8)
        finally:
            folder.chmod(0o700)
        assert (folder / "a.pdf").exists() and not [r for r in ui(a, "file.") if r.state != j.FAILED]

    go(monkeypatch, tmp_path, body)


def test_a_file_swapped_for_a_link_is_not_followed(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        await a.ask("rename a.pdf in Downloads", [['rename "~/Downloads/a.pdf" "x.pdf"'], WROTE])
        secret = home / "Documents" / "private.pdf"
        secret.write_text("private")
        (home / "Downloads" / "x.pdf").unlink()
        (home / "Downloads" / "x.pdf").symlink_to(secret)
        assert (await undo(a))["undone"] == 0
        assert secret.read_text() == "private" and not (home / "Downloads" / "a.pdf").exists()

    go(monkeypatch, tmp_path, body)


def test_a_tab_in_typed_text_reaches_another_field(monkeypatch, tmp_path):
    async def body(a):
        a.yes = False
        await a.ask("fill it in", [[r'type "Sam\tSmith"'], WROTE])
        assert a.confirms and not a.lines()

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("first", ['open "~/Documents/Taxes"', 'rename "~/Documents/Taxes" "Old taxes"'])
def test_a_yes_about_a_folder_does_not_open_what_is_in_it(monkeypatch, tmp_path, home, first):  # noqa: F811
    async def body(a):
        folder = home / "Documents" / "Taxes"
        folder.mkdir()
        (folder / "2025.pdf").write_text("tax")

        async def only_the_first(d):
            await a.answer(d, len(a.confirms) == 1)
            return True

        async def opened(c):
            await a.look()
            await a.result(c)
            return True

        async def folder_row(d):
            if "open" not in d["cmd"]["line"]:
                return None
            await a.send("undo.prepared", id=d["id"], restorable=False)
            return True

        a.on_confirm, a.on_prepare = only_the_first, folder_row
        a.on_command = lambda c: opened(c) if c["line"].startswith("open") else None
        name = "Taxes" if first.startswith("open") else "Old taxes"
        await a.ask("Sort my Downloads folder", [[first], [f'trash "~/Documents/{name}/2025.pdf"'], WROTE], timeout=8)
        assert (home / "Documents" / name / "2025.pdf").exists() and len(a.confirms) == 2

    go(monkeypatch, tmp_path, body)


def test_a_yes_to_a_new_folder_lets_files_go_in(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        turns = [['mkdir "~/Documents/New"'], ['move "~/Downloads/a.pdf" "~/Documents/New/a.pdf"'], WROTE]
        await a.ask("Sort my Downloads folder", turns, timeout=8)
        assert (home / "Documents" / "New" / "a.pdf").exists() and len(a.confirms) == 1

    go(monkeypatch, tmp_path, body)


def on_the_card(c):
    """The Mac shows these three and not the summary (PaperViews.ConfirmCard)."""
    return " | ".join((c["action"], c["target"], c["content"]))


def test_the_card_names_everything_a_yes_covers(monkeypatch, tmp_path, home):  # noqa: F811
    async def body(a):
        (home / "Documents" / "tax.pdf").write_text("tax")
        a.yes = False
        await a.ask("Sort my Downloads folder", [['rename "~/Documents/tax.pdf" "zzz.pdf"'], WROTE])
        shown = on_the_card(a.confirms[-1])
        assert "tax.pdf" in shown and "zzz.pdf" in shown and "outside the folders you named" in shown
        await a.ask("tidy my Downloads", [['tidy "~/Downloads"'], WROTE])
        assert "Move 4 files in Downloads: 2 to Pictures" in on_the_card(a.confirms[-1])
        long = "word " * 100 + "eve@example.net"
        await a.ask("write it", [[f'type "{long}"'], WROTE])
        shown = on_the_card(a.confirms[-1])
        assert long in shown and "You didn't mention eve@example.net" in shown

    go(monkeypatch, tmp_path, body)


@pytest.fixture
def ai(monkeypatch):
    """Every AI company, on loopback (fake_ai.py)."""
    for name in KEY_ENVS:
        monkeypatch.setenv(name, KEY)
    with fake_ai() as fake:
        yield fake


def ai_list(ai, tmp_path, *rows, requests_per_day=None):
    """The session's settings with the AI list in charge: `rows` turned on, in order."""
    cfg = ai.config(tmp_path, provider="routes:", decider="fake", stt="fake:search")
    s = route_settings.open_settings(cfg)
    s.change("openrouter", enabled=False)
    for rid in rows:
        extra = {
            "ollama": {"model": "qwen3-vl:4b-instruct"},
            "openrouter": {"requests_per_day": requests_per_day or 50},
        }.get(rid, {"usd_per_day": 1.0, "usd_in": 1.0, "usd_out": 2.0})
        s.change(rid, enabled=True, **extra)
    s.change(order=list(rows))
    ledger = route_settings.open_ledger(cfg)
    for rid in rows:
        if rid != "ollama":
            ledger.accept(route_settings.one(rid, s.rows[rid], cfg).route)
    return cfg


def with_list(monkeypatch, tmp_path, cfg, body):
    from openpa.providers._http import aclose_all
    from openpa.providers.routed import RoutedProvider

    async def go_on():
        hub = make_hub(monkeypatch, tmp_path / "data")
        hub.cfg = cfg
        cfg.app_response_timeout_s = 0.2
        monkeypatch.setattr("openpa.server.session.get_provider", lambda *_: RoutedProvider(cfg))
        try:
            async with app(monkeypatch, tmp_path / "data", hub) as a:
                await body(a)
        finally:
            await aclose_all()

    asyncio.run(go_on())


def test_the_receipt_names_who_got_the_request(monkeypatch, tmp_path, ai):
    """The first on the list is busy, the second answers: both got the screen."""
    ai.script = [DAY_OVER, 'type "hello"\n', 'done "ok"\n']

    async def body(a):
        got = await a.ask("write hello", timeout=10)
        assert "Claude" in got["provider"] or "Anthropic" in got["provider"], got
        assert "DeepSeek" in got["provider"] and got["local"] is False
        assert got["sent"]["requests"] == len(ai.posts), (got, len(ai.posts))

    with_list(monkeypatch, tmp_path, ai_list(ai, tmp_path, "anthropic", "deepseek"), body)


def test_a_model_on_this_computer_is_local_also_on_a_list_with_others(monkeypatch, tmp_path, ai):
    ai.script = ['type "hello"\n', 'done "ok"\n']

    async def body(a):
        got = await a.ask("write hello", timeout=10)
        assert got["local"] is True and got["sent"]["requests"] == 0 and "Ollama" in got["provider"], got

    with_list(monkeypatch, tmp_path, ai_list(ai, tmp_path, "ollama", "anthropic"), body)


def test_a_paused_and_a_continued_task_each_count_their_own(monkeypatch, tmp_path, ai):
    cfg = ai_list(ai, tmp_path, "openrouter", requests_per_day=1)
    ai.script = ['type "hello"\n']

    async def body(a):
        first = await a.ask("write hello", timeout=10)
        assert first["outcome"] == "paused" and first["sent"]["requests"] == len(ai.posts) == 1, first
        (tmp_path / "data" / "routes.json").unlink()  # the next day
        route_settings.open_ledger(cfg).accept(
            route_settings.one("openrouter", route_settings.open_settings(cfg).rows["openrouter"], cfg).route
        )
        again = await a.ask("write hello", timeout=10)
        assert "was paused and now goes on" in str(ai.posts[1]), ai.posts
        assert again["sent"]["requests"] == len(ai.posts) - 1 and again["task"] != first["task"]
        assert not again["lines"] and "OpenRouter" in again["provider"]
        assert (await undo(a, scope="task", task=first["task"]))["undone"] == 1 and a.fields["Title"] == ""

    with_list(monkeypatch, tmp_path, cfg, body)


def test_a_hosted_check_next_to_a_local_ai_is_named(monkeypatch, tmp_path):
    async def body(a):
        a.s.cfg.provider = "ollama:qwen3-vl"
        got = await a.ask("write it", [['type "hello"'], ["press cmd+s"], WROTE])
        assert got["local"] is False and "OpenRouter" in got["provider"] and "Ollama" not in got["provider"]

    run(monkeypatch, tmp_path, body, risk=0.0)


def test_a_pointer_on_another_server_counts_only_when_asked(monkeypatch, tmp_path):
    class Dexter:
        name = "dexter"

        async def point(self, *_a, **_kw):
            return None

    async def body(a):
        a.s.cfg.decider = "local"
        a.s.cfg.pointer = "dexter:wss://pointer.example.com/ws"
        monkeypatch.setattr("openpa.point.get_pointer", lambda *_: Dexter())
        monkeypatch.setattr(type(a.s), "private_capture", True)

        async def nothing():
            pass

        async def point():
            await a.s.pointer().point("the blue button")

        got = []
        for i, act in enumerate((nothing, point)):
            await a.s.undo.recorded(act, "x", user=True, key=str(90 + i))
            got.append(await receipt_of(a, str(90 + i)))
        assert got[0]["local"] is True
        assert got[1]["local"] is False and got[1]["sent"]["pointer sessions"] == 1
        assert "pointer.example.com" in got[1]["provider"]

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("moved", ["reported", "read", "both", "nothing"])
def test_either_check_stops_a_yes_after_the_focus_moved(monkeypatch, tmp_path, moved):
    """Two checks guard a yes to a key: the app's focus report, and a new read
    for undo. One of them is enough, and neither gets in the way."""

    async def body(a):
        a.facts = {"role": "AXButton", "label": "Send"}
        a.focus = "Send"
        await a.state(ax_focus={"role": "AXButton", "title": "Send"})

        async def the_focus_moves(d):
            if len(a.confirms) == 1:
                if moved in ("read", "both"):
                    a.facts, a.focus = {"role": "AXButton", "label": "Delete account"}, "Delete account"
                if moved in ("reported", "both"):
                    await a.state(ax_focus={"role": "AXButton", "title": "Delete account"})
            await a.answer(d, len(a.confirms) == 1)
            return True

        a.on_confirm = the_focus_moves
        got = await a.ask("send it", [["press space"], WROTE], timeout=10)
        assert a.confirms[0]["action_class"] == j.FINAL
        states = [x["state"] for x in got["lines"]]
        if moved == "nothing":
            assert a.lines() == ["press space"] and states == ["done"] and len(a.confirms) == 1
        else:
            assert a.lines() == [] and "done" not in states and got["can_undo"] == 0

    run(monkeypatch, tmp_path, body)


def test_pictures_given_to_another_program_are_on_its_receipt(monkeypatch, tmp_path):
    """An MCP client looks at the screen and writes the lines. Its AI is its own."""

    async def body(a):
        a.s.cfg.decider = "local"
        await a.s.call("observe")
        for shots in (1, 0):  # counted once
            shown = a.until("receipt.show")
            await a.s.call("act", lines=['type "hello"'])
            got = (await shown)["receipt"]
            assert got["local"] is False and got["sent"]["screenshots"] == shots, got
            assert got["provider"] == "another program"

    run(monkeypatch, tmp_path, body)


FOREIGN_FINAL = [
    "Senden", "Absenden", "Envoyer", "Eliminar", "Skicka", "Lähetä", "Küldés", "Trimite", "Kirim", "Відправити",
    "Отправить", "Αποστολή", "გაგზავნა", "Ուղարկել", "送信", "发送", "보내기", "भेजें", "அனுப்பு", "મોકલો", "إرسال", "שלח",
    "ส่ง", "ផ្ញើ", "ላክ", "Gửi",
]  # fmt: skip


@pytest.mark.parametrize("label", [*FOREIGN_FINAL, "Go", "\u2708", ""])
def test_a_spoken_yes_never_presses_a_button_nobody_recognised(monkeypatch, tmp_path, label):
    async def body(a):
        button(a, label)
        a.by = "voice"
        await a.ask("press it", [[CLICK], WROTE])
        assert a.confirms and not a.lines()
        assert a.confirms[0]["action_class"] == j.FINAL  # so the app offers no spoken yes either
        assert [e for e in a.kinds("error") if e["code"] == "needs_click"]
        a.by = "click"
        await a.ask("press it", [[CLICK], WROTE])
        assert a.lines() == [CLICK]

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize(
    "label", ["Senden", "Eliminar", "Отправить", "送信", "보내기", "إرسال", "Αποστολή", "મોકલો", "Lähetä"]
)
def test_a_spoken_command_does_not_press_a_final_button_in_any_language(monkeypatch, tmp_path, label):
    """The user's own command needs no question, unless it may be final."""

    async def body(a):
        button(a, label)
        a.yes = False
        await a.s.undo.recorded(lambda: a.s.brain().raw([CLICK]), "click it", user=True, direct=True)
        assert a.confirms and not a.lines()

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("label", ["Next", "Back", "Cancel", "Search", "Show details", "Refresh", "More", "Zoom in"])
def test_harmless_buttons_still_never_ask(monkeypatch, tmp_path, label):
    async def body(a):
        button(a, label)
        await a.ask("press it", [[CLICK], WROTE])
        assert a.lines() == [CLICK] and not a.confirms

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("label", ["Settings", "Save", "Download"])
def test_the_users_own_command_presses_an_everyday_button_at_once(monkeypatch, tmp_path, label):
    async def body(a):
        button(a, label)
        await a.s.undo.recorded(lambda: a.s.brain().raw([CLICK]), "click it", user=True, direct=True)
        assert a.lines() == [CLICK] and not a.confirms

    run(monkeypatch, tmp_path, body)


def test_typing_over_text_that_was_not_saved_still_takes_a_spoken_yes(monkeypatch, tmp_path):
    async def body(a):
        a.facts, a.by = {"rich": True}, "voice"
        await a.ask("write hello", [['type "hello"'], WROTE])
        assert a.confirms and a.lines() == ['type "hello"']

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("when", ["before", "result"])
def test_stop_is_quick_while_another_process_holds_the_history(monkeypatch, tmp_path, when):
    async def body(a):
        other = sqlite3.connect(a.journal.path, isolation_level=None)
        reached = asyncio.Event()

        async def hold(d):
            other.execute("BEGIN IMMEDIATE")
            if when == "result":
                await a.do(d)
                asyncio.get_running_loop().call_later(0.05, reached.set)
                return True
            reached.set()
            return None

        if when == "before":
            a.on_prepare = hold
        else:
            a.on_command = lambda c: hold(c) if c["line"].startswith("type") else None
        a.plan([['type "hello"'], ["wait 5"], WROTE])
        await a.send("input.text.append", text="write hello")
        await a.look()
        async with asyncio.timeout(5):
            await reached.wait()
        slow, last = 0.0, time.monotonic()
        stopping = asyncio.create_task(a.s.stop())
        t0 = time.monotonic()
        while time.monotonic() - t0 < 0.6:
            await asyncio.sleep(0.005)
            slow, last = max(slow, time.monotonic() - last), time.monotonic()
        assert slow < 0.2, slow  # the loop that reads "stop" was never held longer
        assert stopping.done()
        other.execute("ROLLBACK")
        other.close()
        await asyncio.sleep(0.4)
        (row,) = ui(a)[:1] or [None]
        if when == "result":
            assert row.state == j.DONE  # how it ended is saved once the history is free
        else:
            assert a.fields["Title"] == ""

    run(monkeypatch, tmp_path, body)


def test_a_short_hold_of_the_history_costs_nothing(monkeypatch, tmp_path):
    """Files are worked on away from the loop, so they wait for the other one."""
    log = Journal(tmp_path / "u.sqlite")
    other = sqlite3.connect(tmp_path / "u.sqlite", isolation_level=None, check_same_thread=False)
    other.execute("BEGIN IMMEDIATE")
    threading.Timer(0.4, lambda: other.execute("ROLLBACK")).start()
    assert log.prepare("t", "file.move", j.UNDOABLE, {}).state == j.PREPARED
    log.close()
    other.close()


async def say(a, text, **more):
    await a.send("input.text.append", text=text, spoken=True, **more)


SPOKEN = ["Undo that.", "undo everything", "On do everything"]


@pytest.mark.parametrize("words", SPOKEN)
@pytest.mark.parametrize("old", [False, True])
def test_a_spoken_undo_has_the_limits_of_a_typed_one(monkeypatch, tmp_path, words, old):
    async def body(a):
        await a.ask("write hello", [['type "hello"'], WROTE])
        if old:
            monkeypatch.setattr("openpa.server.undoing.OLD_S", -1)
            a.yes = False
        answer = a.until("say")
        await say(a, words, confidence=0.9)
        await answer
        assert len(a.confirms) == 1  # always asked: what was heard may be another sentence
        assert a.fields["Title"] == ("hello" if old else "")

    run(monkeypatch, tmp_path, body, capabilities=["undo", "speech.heard"])


@pytest.mark.parametrize("words", [*SPOKEN, "And do that.", "I'll do that", "I knew it"])
def test_an_unsure_undo_only_asks(monkeypatch, tmp_path, words):
    async def body(a):
        await a.ask("write hello", [['type "hello"'], WROTE])
        for more in ({"confidence": 0.1}, {"clipped": True}):
            heard = a.until("speech.heard")
            await say(a, words, **more)
            assert (await heard)["status"] in ("unsure", "cut")
            await asyncio.sleep(0.05)
            assert a.fields["Title"] == "hello" and not a.restores and not a.kinds("undo.report")

    run(monkeypatch, tmp_path, body, capabilities=["undo", "speech.heard"])


def test_an_unsure_cancel_still_stops(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Send")
        asked = a.until("confirm.request")
        a.on_confirm = lambda _d: True  # nobody answers
        a.plan([[CLICK], WROTE])
        await a.send("input.text.append", text="send it")
        await a.look()
        await asked
        await say(a, "Council.", confidence=0.1)
        await asyncio.sleep(0.1)
        assert a.s.job.done() and not a.lines()

    run(monkeypatch, tmp_path, body, capabilities=["undo", "speech.heard"])


@pytest.mark.parametrize("how", ["spoken", "edited", "typed"])
@pytest.mark.parametrize("words", ["yes", "yes do it", "go ahead"])
def test_words_never_answer_a_question_that_needs_a_click(monkeypatch, tmp_path, how, words):
    async def body(a):
        button(a, "Send")
        asked = a.until("confirm.request")
        a.on_confirm = lambda _d: True  # nobody clicks
        a.plan([[CLICK], WROTE])
        await say(a, "send it", confidence=0.9)
        await a.look()
        await asked
        a.plan([['done "ok"']])
        more = {"spoken": dict(spoken=True, confidence=0.9), "edited": dict(corrects=True), "typed": {}}[how]
        await a.send("input.text.append", text=words, **more)
        await a.look()
        await asyncio.sleep(0.3)
        assert not a.lines() and not [r for r in ui(a) if r.data.get("approved")]

    run(monkeypatch, tmp_path, body, capabilities=["undo", "speech.heard"])


def test_an_edited_undo_takes_back_what_the_wrong_words_did(monkeypatch, tmp_path):
    async def body(a):
        reached = asyncio.Event()
        real = a.do

        async def did(c):
            await real(c)
            if c["line"].startswith("type"):
                reached.set()

        a.do = did
        a.plan([['type "hello"'], ["wait 5"], WROTE])
        await say(a, "write hello", confidence=0.9)
        await a.look()
        async with asyncio.timeout(5):
            await reached.wait()
        await asyncio.sleep(0.05)
        report = a.until("undo.report")
        await a.send("input.text.append", text="undo that", corrects=True)
        assert (await report)["undone"] == 1 and a.fields["Title"] == ""

    run(monkeypatch, tmp_path, body, capabilities=["undo", "speech.heard"])
