"""Reminders and timers: the exact time, what is refused, the undo history,
and what happens when the app does not answer. The app is a stand-in."""

import asyncio
import functools
import time
from datetime import datetime

import pytest
from brain_host import as_brain_host
from undo_fake_app import App, app

from openpa import instant_reminders as r
from openpa.instant import InstantError
from openpa.server import reminders


def in_a_loop(test):
    @functools.wraps(test)
    def run(*a, **kw):
        asyncio.run(test(*a, **kw))

    return run


NOW = datetime(2026, 12, 28, 16, 47, 30)  # a Monday


@pytest.mark.parametrize(
    "text, at, what",
    [
        ("Remind me at 5 pm to call Ana", "28 17:00:00", "call Ana"),
        ("remind me to call Ana at 5pm.", "28 17:00:00", "call Ana"),
        ("Remind me to call Ana at 5 p.m.", "28 17:00:00", "call Ana"),
        ("Remind me at 5 to call Ana", "28 17:00:00", "call Ana"),
        ("Remind me at 4 to call Ana", "29 04:00:00", "call Ana"),
        ("Remind me at 12 to eat", "29 00:00:00", "eat"),
        ("Remind me at noon to eat", "29 12:00:00", "eat"),
        ("Remind me at 09:15 to stand up", "29 09:15:00", "stand up"),
        ("Remind me at 17:30 to leave", "28 17:30:00", "leave"),
        ("Remind me at five thirty pm to leave", "28 17:30:00", "leave"),
        ("please remind me tomorrow at 9 am to pay the rent", "29 09:00:00", "pay the rent"),
        ("Remind me to pay the rent at 9 am tomorrow", "29 09:00:00", "pay the rent"),
        ("Remind me to swim on Thursday at 7 am", "31 07:00:00", "swim"),
        ("Remind me tonight at 8 to call mum", "28 20:00:00", "call mum"),
        ("Remind me in 20 minutes to check the oven", "28 17:07:30", "check the oven"),
        ("Remind me to check the oven in twenty five minutes", "28 17:12:30", "check the oven"),
        ("Remind me in an hour and a half about the oven", "28 18:17:30", "the oven"),
        ("Remind me in 1 hour and 10 minutes to go", "28 17:57:30", "go"),
        ("Set a reminder for tomorrow at 9 am to call Ana", "29 09:00:00", "call Ana"),
        ("Remind me at 5 pm to ask Ana about the meeting at 6", "28 17:00:00", "ask Ana about the meeting at 6"),
        ("Set a timer for 10 minutes", "28 16:57:30", ""),
        ("start a 90 second timer", "28 16:49:00", ""),
        ("Could you set a timer for half an hour please", "28 17:17:30", ""),
    ],
)
def test_the_exact_time(text, at, what):
    got = r.match(text, NOW)
    assert (f"{datetime.fromtimestamp(got.at):%d %H:%M:%S}", got.text) == (at, what)


@pytest.mark.parametrize(
    "text, why",
    [
        ("Remind me to call Ana", r.EXACT),
        ("Remind me to call Ana next week", r.EXACT),
        ("Remind me at 25:00 to call Ana", r.EXACT),
        ("Remind me at 5:75 to call Ana", r.EXACT),
        ("Set a timer", r.EXACT),
        ("Remind me tomorrow at 5 to call Ana", r.HALF_DAY),
        ("Remind me on Monday at 5 pm to call Ana", r.EXACT),  # today is Monday
        ("Remind me today at 9 am to call Ana", r.PAST),
        ("Remind me every day at 9 am to stretch", r.ONCE),
        ("Remind me to stretch every day at 9 am", r.ONCE),
        ("Remind me in 40 days to call Ana", r.TOO_FAR),
        ("Remind me in 0 minutes to call Ana", r.PAST),
    ],
)
def test_an_unclear_time_is_said_and_nothing_is_guessed(text, why):
    with pytest.raises(InstantError) as e:
        r.match(text, NOW)
    assert str(e.value) == why


@pytest.mark.parametrize(
    "text",
    [
        "Remind me what this page is about",
        "Add call Ana to my reminders",
        "Remind me to call Ana at 5 pm in the Reminders app",
        "Set a reminder in my calendar to call Ana at 5 pm",
        "Write to Ana: remind me at 5 pm to call",
        "Open the timer",
        "Stop the timer",
        "What time is it",
    ],
)
def test_anything_else_is_no_reminder(text):
    assert r.match(text, NOW) is None


class Rings(App):
    """Also answers reminder.ask, as the Mac app does."""

    def __init__(self, *a):
        super().__init__(*a)
        self.set, self.asked, self.reply = {}, [], None

    async def answer_reminder(self, d):
        self.asked.append(d)
        if d["do"] == "set":
            out = self.reply or "set"
            if out == "set":
                self.set[d["reminder"]] = (d["at"], d["text"])
        else:
            out = "cancelled" if self.set.pop(d["reminder"], None) else "gone"
        if out != "silence":
            await self.send("reminder.answer", id=d["id"], outcome=out)


def ringing(monkeypatch, tmp_path, **kw):
    return app(monkeypatch, tmp_path, kind=Rings, capabilities=["undo", "reminders"], **kw)


@in_a_loop
async def test_set_receipt_and_undo(monkeypatch, tmp_path):
    async with ringing(monkeypatch, tmp_path) as a:
        said = a.until("say")
        got = await a.ask("Remind me in 20 minutes to call Ana")
        assert len(a.set) == 1 and next(iter(a.set.values()))[1] == "call Ana"
        assert abs(next(iter(a.set.values()))[0] - time.time() - 1200) < 5
        words = (await said)["text"]
        assert words.startswith("I'll remind you to") and words.endswith("call Ana.")
        assert got["can_undo"] == 1 and "call Ana" in got["lines"][0]["text"]
        assert "No AI used" in got["file"]["text"]
        assert not a.planner_used() and not a.lines()
        report = a.until("undo.report")
        await a.send("undo.request", scope="last")
        assert (await report)["undone"] == 1 and not a.set


@in_a_loop
async def test_a_refused_permission_is_said(monkeypatch, tmp_path):
    async with ringing(monkeypatch, tmp_path) as a:
        a.reply = "refused"
        error = a.until("error")
        got = await a.ask("Set a timer for 10 minutes")
        assert (await error)["message"] == reminders.REFUSED
        assert got["can_undo"] == 0 and not a.set


@in_a_loop
async def test_no_answer_takes_it_back(monkeypatch, tmp_path):
    monkeypatch.setattr(reminders, "SET_S", 0.1)
    async with ringing(monkeypatch, tmp_path) as a:
        a.reply = "silence"
        error = a.until("error")
        got = await a.ask("Remind me in 20 minutes to call Ana")
        assert [d["do"] for d in a.asked] == ["set", "cancel"]
        assert (await error)["message"] == reminders.FAILED and got["can_undo"] == 0


@in_a_loop
async def test_a_stop_while_macos_asks_takes_it_back(monkeypatch, tmp_path):
    async with ringing(monkeypatch, tmp_path) as a:
        a.reply = "silence"
        asked = a.until("reminder.ask", do="set")
        await a.look()
        await a.send("input.text.append", text="Remind me in 20 minutes to call Ana")
        await asked
        back = a.until("reminder.ask", do="cancel")
        await a.send("computer.input.nack", reason="user_stop")
        await back


@in_a_loop
async def test_one_that_rang_or_was_removed_is_no_undo(monkeypatch, tmp_path):
    async with ringing(monkeypatch, tmp_path) as a:
        await a.ask("Remind me in 20 minutes to call Ana")
        a.set.clear()  # removed in the system
        report = a.until("undo.report")
        await a.send("undo.request", scope="last")
        assert (await report)["undone"] == 0
        later = time.time() + 3600
        monkeypatch.setattr(reminders.time, "time", lambda: later)
        row = next(x for x in a.journal.task(a.journal.newest_task()) if x.kind == "reminder.set")
        with pytest.raises(Exception, match="already rung"):
            await reminders.ReminderHandler(a.s).undo(row)


@in_a_loop
async def test_an_unclear_time_starts_nothing(monkeypatch, tmp_path):
    async with ringing(monkeypatch, tmp_path) as a:
        error = a.until("error")
        await a.send("input.text.append", text="Remind me to call Ana")
        assert (await error)["message"] == r.EXACT
        await asyncio.sleep(0.05)
        assert not a.asked and not a.planner_used()


@in_a_loop
async def test_an_app_without_reminders_is_never_asked(monkeypatch, tmp_path):
    as_brain_host(monkeypatch, "macos")
    async with app(monkeypatch, tmp_path, kind=Rings) as a:
        await a.ask("Remind me in 20 minutes to call Ana")
        assert a.planner_used() and not a.asked
