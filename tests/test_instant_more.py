"""More everyday words without AI (OPA-ai-83): copy, paste, save, tabs, the
time, the date and simple sums. Near misses still go to the AI."""

import asyncio
import functools
from datetime import datetime

import pytest
from brain_host import as_brain_host
from undo_fake_app import app

from openpa import instant, instant_answers
from openpa.commands import parse_line
from openpa.decide.fake import FakeDecider
from openpa.decide.local import LocalDecider
from openpa.safety.gate import SafetyGate
from openpa.undo import classify as c

NOW = datetime(2026, 12, 28, 18, 5)
KEYS = [
    ("copy", "cmd+c"), ("Copy that.", "cmd+c"), ("please copy this", "cmd+c"), ("cut it", "cmd+x"), ("paste", "cmd+v"),
    ("paste it here", "cmd+v"), ("select all", "cmd+a"), ("select everything", "cmd+a"), ("save", "cmd+s"),
    ("Save the file.", "cmd+s"), ("save this document", "cmd+s"), ("hit return", "return"), ("hit the escape key", "escape"),
    ("minimize", "cmd+m"), ("minimise this window", "cmd+m"), ("hide this app", "cmd+h"),
]  # fmt: skip
BROWSER = [
    ("close this tab", "cmd+w"), ("close tab", "cmd+w"), ("reopen the last tab", "cmd+shift+t"),
    ("bring back the closed tab", "cmd+shift+t"), ("new window", "cmd+n"), ("open a new window", "cmd+n"),
]  # fmt: skip


def keys(text, front="Notes", platform="macos"):
    got = instant.match(text, app=front, platform=platform)
    return "+".join(got.keys) if got and got.kind == "press" else got


@pytest.mark.parametrize("text, want", KEYS)
def test_these_are_one_key(text, want):
    assert keys(text) == want


@pytest.mark.parametrize("text, want", BROWSER)
def test_tabs_and_windows_only_in_a_browser(text, want):
    assert keys(text, front="Google Chrome") == want
    assert keys(text, front="Notes") is None and keys(text, front=None) is None


def test_windows():
    assert keys("copy", "Notepad", "windows") == "control+c"
    assert keys("reopen the last tab", "Google Chrome", "windows") == "control+shift+t"
    assert keys("minimize", "Notepad", "windows") is None
    for front in ("Windows Terminal", "powershell", "cmd.exe", None):  # Ctrl+C stops a program there
        assert keys("copy", front, "windows") is None and keys("paste", front, "windows") is None


@pytest.mark.parametrize(
    "text",
    ["copy the link", "copy that to Ana", "copy machine", "cut the video", "cut and paste", "paste it into Notes", "paste the address",
     "select all emails from Ana", "select all photos", "save the date", "save as PDF", "save my work and close", "save money",
     "save this page as a PDF", "close all tabs", "close the window", "close the tab with the invoice", "close other tabs",
     "new window for Ana", "reopen the case", "reopen tab groups", "hide safari", "hide the sidebar", "minimize the risk", "hit the brakes",
     "hit send", "redo", "print this", "copy 'this'"],
)  # fmt: skip
def test_near_misses_go_to_the_ai(text):
    for front in ("Notes", "Safari"):
        assert instant.match(text, app=front, platform="macos") is None


G, Y = "https://www.google.com/search?q=", "https://www.youtube.com/results?search_query="
WEB = [
    ("go to youtube.com", "https://youtube.com"), ("Go to example.org.", "https://example.org"), ("visit example.com/a?b=1", "https://example.com/a?b=1"),
    ("google the weather in Delhi", G + "the+weather+in+Delhi"), ("Google for flights to Goa.", G + "flights+to+Goa"),
    ("search Google for 50% & more", G + "50%25+%26+more"), ("search for red shoes on google", G + "red+shoes"),
    ("search YouTube for lofi", Y + "lofi"), ("find lofi beats on youtube", Y + "lofi+beats"), ("please google தமிழ்", G + "%E0%AE%A4%E0%AE%AE%E0%AE%BF%E0%AE%B4%E0%AF%8D"),
]  # fmt: skip


@pytest.mark.parametrize("text, link", WEB)
def test_a_named_site_or_search_opens(text, link):
    got = instant.match(text, app="Notes", platform="macos")
    assert got == instant.Intent("open", text=link, own=link.startswith((G, Y)))
    line = parse_line(instant.plan(got, 100, 100)[0], width=100, height=100)
    assert line.verb == "open" and line.args["text"] == link


@pytest.mark.parametrize(
    "text",
    ["go to the settings", "go to finder", "go to sleep", "go to localhost", "go to file:///etc/passwd", "go to javascript:alert(1)",
     "go to youtube.com and play lofi", "google docs", "google chrome", "Google Maps to the airport", "google this", "google the selected text",
     "google lofi and play the first one", "google pizza, then order it", "search for flights to goa", "search youtube", "search the web for lofi",
     "find the invoice on google drive", "search google", "write google the weather", "find Ana on this page"],
)  # fmt: skip
def test_other_web_words_go_to_the_ai(text):
    got = instant.match(text, app="Notes", platform="macos")
    assert got is None or not got.text.startswith("http"), got


ANSWERS = [
    ("What time is it?", "It is 6:05 pm."), ("what’s the time now", "It is 6:05 pm."), ("Open PA, what time is it", "It is 6:05 pm."),
    ("What's the date today?", "Today is Monday, 28 December 2026."), ("what day is it today", "Today is Monday, 28 December 2026."),
    ("What's 15% of 240?", "15% of 240 is 36."), ("what is 12 times 9", "12 × 9 is 108."), ("calculate 45 plus 18", "45 + 18 is 63."),
    ("1,500 minus 0.5", "1,500 - 0.5 is 1,499.5."), ("how much is 1,20,000 divided by 12", "120,000 ÷ 12 is 10,000."),
    ("10 divided by 3", "10 ÷ 3 is about 3.3333."), ("0.1 + 0.2", "0.1 + 0.2 is 0.3."), ("5 / 0.0", "Nothing can be divided by 0."),
    ("-5 + 3", "-5 + 3 is -2."), ("1 divided by 3000", "1 ÷ 3,000 is about 0.0003333."), ("5 minus 5", "5 - 5 is 0."),
]  # fmt: skip


@pytest.mark.parametrize("text, said", ANSWERS)
def test_answers(text, said):
    assert instant_answers.match(text, NOW).text == said


def test_midnight_and_noon():
    assert instant_answers.match("what time is it", datetime(2026, 1, 1, 0, 7)).text == "It is 12:07 am."
    assert instant_answers.match("what time is it", datetime(2026, 1, 1, 12, 0)).text == "It is 12:00 pm."


@pytest.mark.parametrize(
    "text",
    ["what time is it in Tokyo", "what time is the meeting", "what's the date of Easter", "what day is Christmas", "time", "9/11", "24/7",
     "2024-12", "2 plus 2 plus 2", "15% of my salary", "what is 5", "1,5 plus 2", "what is 12 times", "write 2 plus 2", "add 2 and 2",
     "what's the time and the weather", "12 x", "5 plus 3 apples", "the date", ""],
)  # fmt: skip
def test_other_questions_go_to_the_ai(text):
    assert instant_answers.match(text, NOW) is None


def test_what_counts_as_changing_nothing():
    def k(combo, **more):
        return c.classify("press", {"keys": combo.split("+"), **more})

    for combo in ("cmd+m", "cmd+h"):
        assert k(combo, said=True) == "no_effect" != k(combo)
    for combo in ("cmd+shift+t", "cmd+n", "control+n"):
        assert k(combo, said=True, browser=True) == "no_effect"
        assert "no_effect" not in (k(combo, said=True, browser=False), k(combo, browser=True), k(combo))
    link = {"text": G + "how+to+delete+a+file"}
    assert c.classify("open", {**link, "said": True, "search": True}) == "no_effect"
    assert "no_effect" not in (c.classify("open", {**link, "said": True}), c.classify("open", {**link, "search": True}))
    for combo in ("cmd+v", "cmd+x", "cmd+s", "cmd+w"):
        assert k(combo, said=True, browser=True) != "no_effect"


# -- through the whole brain, with a stand-in app


def in_a_loop(test):
    @functools.wraps(test)
    def run(monkeypatch, tmp_path):
        as_brain_host(monkeypatch, "macos")
        asyncio.run(test(monkeypatch, tmp_path))

    return run


async def say(a, text, spoken):
    done = a.until("computer.label.updated", 5, label="Listening")
    await a.look()
    assert await a.s.ring.wait_for(lambda f: f.seq >= a.seq, 5)
    more = dict(spoken=True, confidence=1.0) if spoken else {}
    await a.send("input.text.append", text=text, **more)
    await done


@in_a_loop
async def test_a_key_runs_without_an_ai_and_asks_only_when_it_should(monkeypatch, tmp_path):
    async with app(monkeypatch, tmp_path) as a:
        a.running.add("Google Chrome")
        for text, front, spoken, asks in [
            ("copy", "Notes", True, 0), ("select all", "Notes", True, 0), ("minimize", "Notes", True, 0),
            ("new window", "Google Chrome", True, 0), ("reopen the last tab", "Google Chrome", True, 0),
            ("paste", "Notes", False, 0), ("save", "Notes", False, 0), ("close this tab", "Google Chrome", False, 0),
            ("paste", "Notes", True, 1), ("save", "Notes", True, 1), ("close this tab", "Google Chrome", True, 1),
        ]:  # fmt: skip
            await a.state(front)
            await asyncio.sleep(0.05)
            before, sent = len(a.confirms), len(a.lines())
            await say(a, text, spoken)
            assert (len(a.confirms) - before, a.planner_used()) == (asks, False), (text, spoken)
            assert len(a.lines()) - sent == 1 or a.lines() == [], text
        assert not a.hub.decider.calls, "no AI scored the user's own words"


@in_a_loop
async def test_another_program_gets_no_such_trust(monkeypatch, tmp_path):
    async with app(monkeypatch, tmp_path, risk=4) as a:
        await a.look()
        t = await a.s.start("minimize", user=False, outside=True)
        async with asyncio.timeout(5):
            while a.s.job and not a.s.job.done():
                await asyncio.sleep(0.01)
        assert t and a.hub.decider.calls, "its words are scored like any other line"


def test_the_gate_trusts_one_key_only(monkeypatch):
    as_brain_host(monkeypatch, "macos")

    async def body():
        decider = FakeDecider({"risk": 4})
        gate = SafetyGate(decider, platform="macos")

        async def verdict(line, held=()):
            return (await gate.assess(parse_line(line, width=100, height=100), held=held)).action

        gate.own_keys = frozenset({"cmd", "s"})
        assert await verdict("press cmd+s") == "allow" and not decider.calls
        assert await verdict("press cmd+s", held=["shift"]) == "confirm"
        assert await verdict("press cmd+shift+s") == "confirm"
        gate.own_keys = frozenset({"cmd", "w"})
        assert await verdict("press cmd+w") == "allow"
        assert await verdict("press cmd+q") == "confirm" and await verdict("press cmd+option+w") == "confirm"
        gate.own_link = G + "how+to+delete"
        assert await verdict(f'open "{G}how+to+delete"') == "allow"
        assert await verdict(f'open "{G}how+to+delete+all"') == "confirm", "only that page"
        gate.own_link = ""
        assert await verdict(f'open "{G}how+to+delete"') == "confirm"
        gate.own_keys = frozenset()
        assert await verdict("press cmd+w") == "confirm" and await verdict("press cmd+s") == "confirm"

    asyncio.run(body())


@pytest.mark.parametrize("front", ["Terminal", "iTerm2", "Warp", None])
def test_paste_in_a_terminal_is_left_to_the_checked_way(front):
    assert keys("paste", front) is None


@in_a_loop
async def test_an_answer_touches_nothing(monkeypatch, tmp_path):
    async with app(monkeypatch, tmp_path) as a:
        await say(a, "What's 15% of 240?", True)
        assert a.kinds("say")[-1]["text"] == "15% of 240 is 36."
        assert not a.planner_used() and not a.confirms and not a.kinds("computer.commands")


@pytest.mark.parametrize("spoken", [False, True])
def test_a_search_opens_without_an_ai(monkeypatch, tmp_path, spoken):
    @in_a_loop
    async def body(monkeypatch, tmp_path):
        async with app(monkeypatch, tmp_path) as a:
            a.hub.decider = LocalDecider()  # what the app's own setup uses
            await say(a, "Google how to delete a file", spoken)
            assert a.lines() == [f'open "{G}how+to+delete+a+file"']
            assert not a.planner_used() and not a.confirms

    body(monkeypatch, tmp_path)
