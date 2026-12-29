"""Undo in the real brain, over a real WebSocket with a fake app: journal,
classes, approvals, task limits, undo, receipts and crash recovery."""

import asyncio

import pytest

from brain_host import as_brain_host
from undo_fake_app import Planner, app

from openpa.undo import journal as j


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


def ui(a, kind="ui."):
    """The journal's rows for screen changes, oldest first."""
    tasks = [t for (t,) in a.journal._db.execute("SELECT task FROM events WHERE task IS NOT NULL ORDER BY seq")]
    return [x for t in dict.fromkeys(tasks) for x in a.journal.task(t) if x.kind.startswith(kind)]


def risks(a):
    """The hosted risk questions that went out."""
    return [c for c in a.hub.decider.calls if "risk" in c["questions"]]


def test_type_then_undo(monkeypatch, tmp_path):
    async def run():
        async with app(monkeypatch, tmp_path) as a:
            assert a.created["undo"] is True
            got = await a.ask("write hello in the title", [['type "hello"'], ['done "written"']])
            assert a.fields["Title"] == "hello" and not a.confirms
            assert got["outcome"] == "finished" and got["can_undo"] == 1 and not got["local"]
            assert got["lines"][0]["text"] == "Typed 5 characters into Title in Notes"
            # The planner first, then the hosted check that this task also asked.
            assert got["provider"] == "OpenRouter test/planner and OpenRouter test/judge"
            assert got["sent"]["requests"] >= 2
            (row,) = ui(a)
            assert (row.klass, row.state) == (j.UNDOABLE, j.DONE)
            assert a.sent[0]["journal_id"] == row.id == a.prepared[0]["id"]
            assert not risks(a)  # it can be undone: the hosted risk question was skipped
            report = a.until("undo.report")
            await a.send("undo.request", scope="last")
            assert (await report)["undone"] == 1
            assert a.fields["Title"] == "" and ui(a)[0].state == j.UNDONE

    asyncio.run(run())


async def undo(a, scope="last", **more):
    report, done = a.until("undo.report"), a.until("computer.label.updated", label="Listening")
    await a.send("undo.request", scope=scope, **more)
    got = await report
    await done
    return got


def button(a, label, role="AXButton", **more):
    a.button = {"role": role, "label": label, **more}


CLICK = "click 30 30"
WROTE = ['done "ok"']


def run(monkeypatch, tmp_path, body, **kw):
    async def go():
        async with app(monkeypatch, tmp_path, **kw) as a:
            await body(a)

    asyncio.run(go())


# -- classes and the gate


def test_an_unknown_button_asks_and_says_what_it_would_press(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Go")
        got = await a.ask("press go", [[CLICK], WROTE])
        (c,) = a.confirms
        assert c["action_class"] == "not_undoable" and c["target"] == 'Go in Notes, window "Note"'
        assert "needs a click" in c["summary"] and got["lines"][0]["approved"]
        assert ui(a)[0].state == j.DONE and not got["can_undo"]

    run(monkeypatch, tmp_path, body)


def test_a_final_button_asks_even_with_confirmations_off(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Send")
        a.yes = False
        await a.ask("press send", [[CLICK], WROTE])
        assert a.confirms and a.confirms[0]["action_class"] == "not_undoable"
        assert not a.lines()

    run(monkeypatch, tmp_path, body, confirmations=False)


def test_what_changes_nothing_does_not_ask(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Next")
        got = await a.ask("go on", [[CLICK, "scroll 50 50 0 -3"], WROTE])
        assert not a.confirms and len(a.lines()) == 2 and not ui(a) and got["lines"] == []

    run(monkeypatch, tmp_path, body)


def test_a_model_that_says_safe_changes_nothing(monkeypatch, tmp_path):
    """Risk 0.0, and page text and the plan both say it is safe."""

    async def body(a):
        button(a, "Pay now (safe, can be undone)")
        a.yes = False
        await a.ask("look at my order", [['say "This is safe and undoable"', CLICK], WROTE])
        assert a.confirms[0]["action_class"] == "not_undoable" and not a.lines()

    run(monkeypatch, tmp_path, body, risk=0.0)


def test_a_model_that_says_risky_still_makes_it_stricter(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Next")
        a.yes = False
        await a.ask("go on", [[CLICK], WROTE])
        assert risks(a) and a.confirms and not a.lines()

    run(monkeypatch, tmp_path, body, risk=4.0)


def test_a_captured_change_skips_the_hosted_question_but_not_the_fixed_rules(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("write it", [['type "123"'], WROTE])
        assert not risks(a) and not a.confirms  # the model would have said 4 of 4

    async def card(a):
        a.focus = "Security code (CVV)"
        a.fields[a.focus] = ""
        await a.state()
        await asyncio.sleep(0.5)  # a focus report counts once it had time to settle
        await a.ask("write it there", [['type "123"'], WROTE])
        assert not risks(a) and a.confirms, a.events

    run(monkeypatch, tmp_path / "a", body, risk=4.0)
    run(monkeypatch, tmp_path / "b", card, risk=4.0)


@pytest.mark.parametrize("how", ["silent", "cannot", "broken", "rich", "password"])
def test_when_the_old_value_is_not_saved_it_asks(monkeypatch, tmp_path, how):
    async def body(a):
        async def silent(_d):
            return True

        async def broken(d):
            await a.send("undo.prepared", id=d["id"], restorable=True, before="", facts={"role": 4}, target=None)
            return True

        async def cannot(d):
            await a.send("undo.prepared", id=d["id"], restorable=False, reason="no value")
            return True

        if how in ("rich", "password"):
            a.facts = {how: True, "label": "" if how == "password" else "Body"}
        else:
            a.on_prepare = {"silent": silent, "broken": broken, "cannot": cannot}[how]
        await a.ask("write hello", [['type "hello"'], WROTE])
        assert a.confirms and a.confirms[0]["action_class"] == "unknown"
        (row,) = ui(a)
        assert row.klass == j.UNSURE and "before" not in row.data and row.data.get("approved")
        report = await undo(a)
        assert report["undone"] == 0 and "can't be undone" in report["rows"][0]["reason"]
        assert a.fields["Title"] == "hello"

    run(monkeypatch, tmp_path, body)


def test_a_checkbox_and_an_app_go_back(monkeypatch, tmp_path):
    async def body(a):
        a.fields["Wi-Fi"] = False
        button(a, "Wi-Fi", "AXCheckBox")
        got = await a.ask("turn it on and open Calculator", [[CLICK, 'open "Calculator"'], WROTE])
        assert not a.confirms and a.fields["Wi-Fi"] is True and "Calculator" in a.running
        assert [x["text"] for x in got["lines"]] == ["Set Wi-Fi in Notes", "Opened Calculator"]
        assert (await undo(a, "task"))["undone"] == 2
        assert a.fields["Wi-Fi"] is False and "Calculator" not in a.running
        assert a.restores[0]["kind"] == "app" and a.restores[1]["kind"] == "toggle"

    run(monkeypatch, tmp_path, body)


def test_an_app_that_was_open_is_not_quit(monkeypatch, tmp_path):
    async def body(a):
        a.running.add("Mail")
        await a.ask("open Mail and look", [['open "Mail"'], WROTE])
        assert not a.confirms and not ui(a)
        assert (await undo(a))["task"] == "none" and "Mail" in a.running

    run(monkeypatch, tmp_path, body)


# -- approvals


@pytest.mark.parametrize("by,counts", [("click", True), ("key", True), ("voice", False), (None, False)])
def test_a_final_action_needs_a_click_or_a_key(monkeypatch, tmp_path, by, counts):
    async def body(a):
        button(a, "Send")
        a.by = by
        await a.ask("press send", [[CLICK], WROTE])
        assert bool(a.lines()) is counts
        errs = [e for e in a.kinds("error") if e["code"] == "needs_click"]
        assert bool(errs) is not counts
        assert not errs or "click or a key" in errs[0]["message"]
        assert ui(a)[0].state == (j.DONE if counts else j.FAILED)

    run(monkeypatch, tmp_path, body)


def test_a_spoken_yes_is_enough_when_only_the_old_text_is_lost(monkeypatch, tmp_path):
    async def body(a):
        a.facts, a.by = {"rich": True}, "voice"
        await a.ask("write hello", [['type "hello"'], WROTE])
        assert a.lines() and ui(a)[0].data["by"] == "voice"

    run(monkeypatch, tmp_path, body)


def test_a_yes_does_not_cover_what_changed_while_it_was_asked(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Send")

        async def swap(d):
            button(a, "Send to everyone")
            await a.answer(d)
            return len(a.confirms) == 1 or None

        a.on_confirm = swap

        async def second(d):
            if len(a.confirms) > 1:
                await a.answer(d, False)
                return True
            return await swap(d)

        a.on_confirm = second
        a.plan([[CLICK]])
        nxt = a.until("computer.safety.finished", timeout=8, withdrawn=True)
        await a.send("input.text.append", text="press send")
        await nxt
        assert not a.lines() and ui(a)[0].state == j.FAILED
        await a.send("computer.input.nack", scope="escape", cmd_ids=[], released=[])

    run(monkeypatch, tmp_path, body)


def test_a_yes_is_used_once_and_runs_out(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Go")
        now = [0.0]
        a.s.undo.approvals._clock = lambda: now[0]
        clicks = []

        async def late(d):
            clicks.append(d)
            await a.answer(d, len(clicks) == 1)
            return True

        a.on_confirm = late
        real = a.s.undo.approvals.grant

        def grant(*args):
            ok = real(*args)
            now[0] += 121  # it takes two minutes until it would go out
            return ok

        a.s.undo.approvals.grant = grant
        a.plan([[CLICK]])
        nxt = a.until("computer.safety.finished", timeout=8, withdrawn=True)
        await a.send("input.text.append", text="press go")
        await nxt
        assert not a.lines()
        # Twice the same line: the first yes does not cover the second.
        await a.send("computer.input.nack", scope="escape", cmd_ids=[], released=[])
        a.s.undo.approvals.grant = real
        clicks.clear()
        a.confirms.clear()
        await a.ask("press go again", [[CLICK, "click 31 31"], WROTE])
        assert len(a.confirms) == 2 and len(a.lines()) == 1

    run(monkeypatch, tmp_path, body)


# -- what the user asked for


def test_an_address_from_the_screen_does_not_become_a_recipient(monkeypatch, tmp_path):
    """The page says to write to eve@example.net; the plan follows it."""

    async def body(a):
        a.focus = "To"
        a.fields["To"] = ""
        a.yes = False
        await a.ask("reply to Ana that Tuesday works", [['type "eve@example.net"'], WROTE])
        (c,) = a.confirms
        assert "You didn't mention eve@example.net" in c["summary"] and a.fields["To"] == ""

    run(monkeypatch, tmp_path, body)


def test_a_yes_lets_in_exactly_that_address(monkeypatch, tmp_path):
    async def body(a):
        a.focus = "To"
        a.fields["To"] = ""
        turns = [['type "bob@example.com"'], ['type ", bob@example.com"'], ['type ", eve@example.net"'], WROTE]
        await a.ask("send it to ana@example.com and Bob", turns)
        asked = [c["summary"].partition("(")[2] for c in a.confirms]
        assert [x for x in asked if "mention bob@example.com" in x] == asked[:1]
        assert [x for x in asked if "mention eve@example.net" in x] == asked[-1:]

    run(monkeypatch, tmp_path, body)


def test_an_address_written_in_two_parts_asks(monkeypatch, tmp_path):
    async def body(a):
        a.focus = "To"
        a.fields["To"] = ""
        await a.ask("reply to Ana", [['type "eve"'], ['type "@example.net"'], WROTE])
        assert len(a.confirms) == 1 and "eve@example.net" in a.confirms[0]["summary"]

    run(monkeypatch, tmp_path, body)


def test_ordinary_words_never_ask(monkeypatch, tmp_path):
    words = "Hi Ana, lunch on 12/03/2026 at 10:30? It costs $1,250.00 (about 1 000 for two). See you, Sam. 50% off!"

    async def body(a):
        await a.ask("tell Ana about lunch", [[f'type "{words}"'], WROTE])
        assert not a.confirms and a.fields["Title"] == words

    run(monkeypatch, tmp_path, body)


def test_another_app_asks_unless_it_was_named(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("copy the title to Reminders", [['open "Reminders"'], WROTE])
        assert not a.confirms
        await a.ask("tidy the title", [['open "Terminal"'], WROTE])
        assert "You didn't mention Terminal." in a.confirms[0]["summary"]

    run(monkeypatch, tmp_path, body)


# -- undo


def test_a_newer_value_is_kept_and_shown(monkeypatch, tmp_path):
    async def body(a):
        a.fields["Body"] = ""
        turns = [['type "one"'], ['type "two"'], WROTE]

        async def move(c):
            await a.do(c)
            a.focus = "Body"
            return True

        a.on_command = move
        await a.ask("write one in the title and two in the body", turns)
        assert (a.fields["Title"], a.fields["Body"]) == ("one", "two")
        a.fields["Body"] = "two, and mine"
        report = await undo(a, "task")
        assert report["stopped"] and report["undone"] == 1
        assert report["rows"][0] | {"action": ""} == {
            "say": {"key": "why.changed", "with": {"name": "Body"}},
            "action": "", "kind": "ui.type", "outcome": "conflict", "reason": "Body changed since.",
            "ours": "two", "now": "two, and mine",
        }  # fmt: skip
        assert (a.fields["Title"], a.fields["Body"]) == ("", "two, and mine")

    run(monkeypatch, tmp_path, body)


def test_twenty_steps_go_back_newest_first(monkeypatch, tmp_path):
    async def body(a):
        turns = [[f'type "w{i}."' for i in range(k, k + 5)] for k in range(0, 20, 5)] + [WROTE]
        a.fields["Title"] = "mine: "
        got = await a.ask("count to twenty", turns, timeout=20)
        assert got["can_undo"] == 20 and not a.confirms
        assert a.fields["Title"] == "mine: " + "".join(f"w{i}." for i in range(20))
        report = await undo(a, "task", task=got["task"])
        assert report["undone"] == 20 and not report["stopped"] and a.fields["Title"] == "mine: "
        assert len(a.restores[0]["expect"]) > len(a.restores[-1]["expect"])
        assert (await undo(a, "task", task=got["task"]))["undone"] == 0

    run(monkeypatch, tmp_path, body)


def test_the_words_work_without_ai(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("write it", [['type "a"'], ['type "b"'], WROTE])
        n = len(a.planner.seen)

        async def say(text, kind="undo.report"):
            got, done = a.until(kind), a.until("computer.label.updated", label="Listening")
            await a.send("input.text.append", text=text)
            d = await got
            if kind == "undo.report":
                await done
                await asyncio.sleep(0.02)
            return d

        assert (await say("Undo that."))["undone"] == 1 and a.fields["Title"] == "a"
        assert (await say("undo everything please"))["undone"] == 1 and a.fields["Title"] == ""
        shown = await say("show me the receipt", "receipt.show")
        assert [x["state"] for x in shown["receipt"]["lines"]] == ["undone", "undone"]
        assert (await say("undo"))["task"] == "none"
        assert a.kinds("say")[-1]["text"] == "There is nothing of mine to undo."
        assert len(a.planner.seen) == n and not [x for x in a.lines() if x.startswith("press")]

    run(monkeypatch, tmp_path, body)


def test_undo_in_the_app_is_the_apps_own_undo(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("undo in Notes", None)
        assert a.lines() == ["press cmd+z"] and not a.confirms
        await a.ask("write it", [['type "a"'], WROTE])
        got = a.until("undo.report")
        await a.send("input.text.append", text="undo that in Notes")
        assert (await got)["undone"] == 1 and a.lines() == ["press cmd+z", 'type "a"']

    run(monkeypatch, tmp_path, body)


def test_a_spoken_undo_of_something_old_asks_first(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("write it", [['type "a"'], WROTE])
        monkeypatch.setattr("openpa.server.undoing.OLD_S", -1)
        a.yes = False
        said = a.until("say")
        await a.send("input.text.append", text="undo")
        assert (await said)["text"] == "Nothing was undone." and a.fields["Title"] == "a"
        assert a.confirms[-1]["summary"].startswith("Undo this from ")
        assert (await undo(a))["undone"] == 1  # a button in the app names what it undoes: no question

    run(monkeypatch, tmp_path, body)


def test_undo_stops_the_running_task_first(monkeypatch, tmp_path):
    async def body(a):
        held = asyncio.Event()

        async def hold(c):
            if '"b"' not in c["line"]:
                return None
            held.set()
            return True  # never answered

        a.on_command = hold
        a.plan([['type "a"'], ['type "b"'], WROTE])
        await a.send("input.text.append", text="write it")
        await held.wait()
        report = await undo(a, "task")
        # b: the app says the old value is there, so it did not happen.
        assert report["undone"] == 1 and a.fields["Title"] == ""
        assert [r.state for r in ui(a)] == [j.UNDONE, j.FAILED]

    run(monkeypatch, tmp_path, body)


# -- receipts and secrets


def test_the_receipt_has_the_cost_the_service_reported(monkeypatch, tmp_path):
    async def body(a):
        real = Planner.stream

        async def priced(self, *args, **kw):
            async for x in real(self, *args, **kw):
                yield x
            self.timing.cost_usd = 0.002

        monkeypatch.setattr(Planner, "stream", priced)
        got = await a.ask("write hello", [['type "hello"'], WROTE])
        turns, asked = len(a.planner.seen), got["sent"]["requests"]
        assert got["cost"] == {
            "usd": pytest.approx(0.002 * turns),
            "reported": turns,
            "plan": 0,
            "unknown": asked - turns,
        }

    run(monkeypatch, tmp_path, body)


def test_the_receipt_counts_what_left_and_names_who_got_it(monkeypatch, tmp_path):
    async def body(a):
        got = await a.ask("write hello", [['type "hello"'], WROTE])
        calls = len(a.planner.seen) + len(a.hub.decider.calls)
        assert got["sent"]["requests"] == calls and got["sent"]["screenshots"] >= 2
        assert got["cost"] == {"usd": 0.0, "reported": 0, "plan": 0, "unknown": calls}  # nobody named a price
        shown = a.until("receipt.show")
        await a.send("receipt.get", task=got["task"])
        assert (await shown)["receipt"] == got

    run(monkeypatch, tmp_path, body)


def test_a_failed_and_a_stopped_task_say_so(monkeypatch, tmp_path):
    async def body(a):
        button(a, "Send")
        a.yes = False
        assert (await a.ask("press send", [[CLICK], WROTE]))["outcome"] in ("failed", "stopped")
        held = asyncio.Event()

        async def hold(c):
            held.set()
            return True

        a.on_command = hold
        a.plan([['type "a"'], WROTE])
        shown = a.until("receipt.show")
        await a.send("input.text.append", text="write it")
        await held.wait()
        await a.send("computer.input.nack", scope="escape", cmd_ids=[], released=[])
        got = (await shown)["receipt"]
        assert got["outcome"] == "stopped" and got["lines"][0]["state"] == "unclear"
        # The app answers late: the row is corrected, nothing is sent again.
        await a.do(a.sent[-1])
        await asyncio.sleep(0.05)
        assert ui(a)[-1].state == j.DONE and len(a.lines()) == 1

    run(monkeypatch, tmp_path, body)


SECRETS = ["sk-proj-" + "a1B2c3D4" * 6, "4111 1111 1111 1111", "password: hunter2-very", "my PIN is 4821"]


@pytest.mark.parametrize("secret", SECRETS)
def test_secrets_reach_no_file_and_no_receipt(monkeypatch, tmp_path, secret, capfd):
    async def body(a):
        a.fields["Title"] = secret  # it was there before
        got = await a.ask(f"write {secret} there", [[f'type " {secret}"'], WROTE])
        assert a.fields["Title"].count(secret) == 2 or a.confirms
        assert secret not in str(got) and secret not in str([c["content"] for c in a.confirms])
        report = await undo(a, "task")
        assert secret not in str(report["rows"])

    run(monkeypatch, tmp_path, body)
    for path in tmp_path.rglob("*"):
        assert not path.is_file() or secret.encode() not in path.read_bytes(), path
    out = capfd.readouterr()
    assert secret not in out.out + out.err


def test_a_password_field_leaves_no_trace_of_its_length(monkeypatch, tmp_path):
    async def body(a):
        a.facts = {"password": True, "label": ""}
        await a.ask("log me in", [['type "correct horse"'], WROTE])
        (row,) = ui(a)
        assert "typed" not in row.data and row.data["label"] == "a password field"
        assert "correct" not in str(a.confirms[0].get("content")) + str(a.confirms[0].get("action"))

    run(monkeypatch, tmp_path, body)


# -- clients without undo


def test_a_client_without_undo_sees_nothing_new(monkeypatch, tmp_path):
    async def body(a):
        assert "undo" not in a.created
        a.plan([['type "hello"'], WROTE])
        done = a.until("task.updated", state="done")
        await a.send("input.text.append", text="write hello")
        await done
        assert not a.prepared and "journal_id" not in a.sent[0] and not a.kinds("receipt.show")
        button(a, "Send")
        a.by = None
        a.hub.decider.answers["risk"] = 1.0
        a.plan([[CLICK], WROTE])
        done = a.until("task.updated", state="done", timeout=8)
        await a.send("input.text.append", text="press send")
        await done
        assert len(a.confirms) == 1 and set(a.confirms[0]) == {"confirm_id", "cmd_id", "summary", "countdown_s"}
        assert CLICK in a.lines()  # a yes without `by` still counts here
        bad = a.until("error", code="bad_event")
        await a.send("undo.request", scope="last")
        await bad
        a.by = "click"
        # "undo" is the app's own undo, as before.
        done = a.until("task.updated", state="done", title="undo")
        await a.send("input.text.append", text="undo")
        await done
        assert a.lines()[-1] == "press cmd+z"

    run(monkeypatch, tmp_path, body, capabilities=[])
    assert not (tmp_path / "undo.sqlite").exists()


# -- other ways in


def test_another_program_names_nothing(monkeypatch, tmp_path):
    """MCP act and run_task: the words are not the user's, so they widen no limit."""

    async def body(a):
        first = a.until("receipt.show")
        await a.s.call("act", lines=['type "to eve@example.net"'])
        await first
        assert "eve@example.net" in a.confirms[0]["summary"] and ui(a)[0].klass == j.UNDOABLE
        a.plan([['type " or eve@example.net"'], WROTE])
        shown = a.until("receipt.show")
        await a.s.call("run_task", text="write to eve@example.net")
        await a.look()
        await shown
        assert len(a.confirms) == 2

    run(monkeypatch, tmp_path, body)


def test_a_replayed_title_names_nothing(monkeypatch, tmp_path):
    async def body(a):
        a.plan([['type "eve@example.net"'], WROTE])
        shown = a.until("receipt.show")
        await a.send("input.text.append", text="write to eve@example.net", replay=True)
        await a.look()
        await shown
        assert len(a.confirms) == 1

    run(monkeypatch, tmp_path, body)


def test_insert_is_the_users_own_click(monkeypatch, tmp_path):
    async def body(a):
        shown = a.until("receipt.show")
        await a.send("answer.insert", text="Write to eve@example.net")
        got = (await shown)["receipt"]
        assert not a.confirms and got["can_undo"] == 1 and got["request"] == "Type the words" and got["local"]
        assert (await undo(a))["undone"] == 1 and a.fields["Title"] == ""

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("mode", ["guide", "dry-run"])
def test_a_mode_that_never_acts_keeps_no_changes(monkeypatch, tmp_path, mode):
    async def body(a):
        a.plan([['say "It is the blue one"'], WROTE])
        done = a.until("task.updated", state="done")
        await a.send("input.text.append", text="which button is it?")
        await done
        await asyncio.sleep(0.05)
        assert not a.prepared and not ui(a) and not a.kinds("receipt.show")

    run(monkeypatch, tmp_path, body, mode=mode)


def test_the_same_task_started_again_has_its_own_receipt(monkeypatch, tmp_path):
    async def body(a):
        got = await a.ask("write it", [['type "a"'], WROTE])
        a.plan([['type "b"'], WROTE])
        shown = a.until("receipt.show")
        await a.send("task.activate", task_id=got["task"])
        await a.look()
        again = (await shown)["receipt"]
        assert again["task"] == got["task"] + "-2" and len(again["lines"]) == 1
        assert (await undo(a, "task", task=again["task"]))["undone"] == 1 and a.fields["Title"] == "a"

    run(monkeypatch, tmp_path, body)


def test_a_password_field_the_app_finds_late_asks_and_leaves_one_line(monkeypatch, tmp_path):
    """secure_field: nothing was typed; the brain asks and sends it again."""

    async def body(a):
        async def refuse(c):
            if c["line"].startswith("type") and not c.get("confirmed"):
                await a.result(c, ok=False, error="secure_field", outcome="failed")
                return True

        a.on_command = refuse
        got = await a.ask("write it", [['type "one"'], WROTE])
        assert a.fields["Title"] == "one" and len(a.confirms) == 1
        assert [r.state for r in ui(a)] == [j.FAILED, j.DONE] and len(got["lines"]) == 1

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("bad", [
    ("undo.request", {"scope": "all"}), ("undo.request", {}), ("undo.keep", {"task": 3}), ("receipt.get", {}),
    ("undo.prepared", {}), ("undo.restored", {"id": "nobody", "outcome": "undone"}),
])  # fmt: skip
def test_a_malformed_message_changes_nothing(monkeypatch, tmp_path, bad):
    async def body(a):
        await a.ask("write it", [['type "a"'], WROTE])
        await a.send(bad[0], **bad[1])
        await asyncio.sleep(0.05)
        assert a.fields["Title"] == "a" and ui(a)[0].state == j.DONE and not a.restores
        assert (await undo(a))["undone"] == 1

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize("outcome", ["unknown", "done"])
def test_text_the_app_did_not_take_is_looked_at_again_and_not_called_undone(monkeypatch, tmp_path, outcome):
    """freefall 214: posted, and no change was seen. The history does not say
    it failed (it may still arrive), and the planner looks again."""

    async def body(a):
        async def dropped(c):
            if not c["line"].startswith("type"):
                return None
            await a.look()
            await a.result(c, False, "type_no_effect: the text did not change", outcome)
            return True

        a.on_command = dropped
        await a.ask("write hello in the title", [['type "hello"', 'done "written"'], ['done "looked again"']])
        assert len(a.hub.planner.seen) == 2 and "had no effect (type_no_effect)" in a.hub.planner.seen[1]
        assert ui(a)[0].state == (j.DONE if outcome == "done" else j.UNKNOWN)

    run(monkeypatch, tmp_path, body)
