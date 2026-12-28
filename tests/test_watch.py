"""Watching the screen for words: what is a watch, that it ends, that it never
acts, and that it says nothing it did not see. The app is a stand-in."""

import asyncio
import functools
import time

import pytest
from brain_host import as_brain_host
from undo_fake_app import App, app

from openpa import instant_watch as w
from openpa.instant import InstantError
from openpa.server import watching


def in_a_loop(test):
    @functools.wraps(test)
    def run(monkeypatch, tmp_path):
        as_brain_host(monkeypatch, "macos")
        monkeypatch.setattr(watching, "READ_EVERY_S", 0.0)
        asyncio.run(test(monkeypatch, tmp_path))

    return run


@pytest.mark.parametrize(
    "text, what, gone, seconds",
    [
        ('Tell me when "Export finished" appears', "Export finished", False, 1800),
        ("tell me when “Export finished” appears on my screen.", "Export finished", False, 1800),
        ("Let me know as soon as Export finished shows up", "Export finished", False, 1800),
        ("Please notify me when the words build failed pop up", None, False, 0),
        ("Notify me when the words build failed appear within 2 hours", "build failed", False, 7200),
        ('Tell me when "Uploading" disappears', "Uploading", True, 1800),
        ('Hey, tell me once "Uploading" is gone from the screen in the next 10 minutes', None, True, 0),
        ('Tell me once "Uploading" is gone in the next 10 minutes', "Uploading", True, 600),
        ('Tell me when "Done" is on my screen please', "Done", False, 1800),
        ("Tell me when the text “it's ready” appears for an hour", "it's ready", False, 3600),
    ],
)
def test_the_words_and_the_end(text, what, gone, seconds):
    got = w.match(text)
    if what is None:  # said another way: the AI gets it, nothing is misread
        assert got is None or got.gone is gone
        return
    assert (got.kind, got.text, got.gone, got.at) == ("watch", what, gone, seconds)


@pytest.mark.parametrize(
    "text, why",
    [
        ("Tell me when the download appears", w.WORDS),
        ("Tell me when a new email shows up", w.WORDS),
        ("Tell me when it disappears", w.WORDS),
        ('Tell me when "!" appears', w.WORDS),
        ('Tell me when "Done" appears in the next 5 hours', w.TOO_LONG),
        ('Tell me when "Done" appears in 0 minutes', w.TOO_LONG),
    ],
)
def test_what_cannot_be_watched_is_said(text, why):
    with pytest.raises(InstantError) as e:
        w.match(text)
    assert str(e.value) == why


@pytest.mark.parametrize(
    "text",
    [
        "Tell me what appears on the screen",
        "Tell me if Done is on my screen",
        "Tell me when the meeting starts",
        'When "Done" appears, click it',
        'Tell me when "Done" appears and then close the window',
        "Tell Ana when the report appears",
        "Remind me at 5 pm to call Ana",
        "Open Safari",
    ],
)
def test_anything_else_is_no_watch(text):
    assert w.match(text) is None


def test_whole_words_only():
    assert w.shows("Export finished", ["  EXPORT   finished. "]) and w.shows(
        "Export finished", ["The export", "finished now"]
    )
    assert not w.shows("done", ["Abandoned", "undone"]) and not w.shows("Export finished", ["Export", "x", "finished"])
    assert not w.shows("done", [])
    assert [w.lasting(s) for s in (45, 60, 1800, 3600, 7200, 5400)] == [
        "45 seconds",
        "1 minute",
        "30 minutes",
        "1 hour",
        "2 hours",
        "90 minutes",
    ]


class Shows(App):
    """Reads its picture, as the Mac app does."""

    words, reads = ["File", "Export running"], 0

    async def answer_text(self, d):
        self.reads += 1
        rows = [dict(text=t, x=1, y=9 * i + 1, w=60, h=8) for i, t in enumerate(self.words)]
        await self.send("screen.text", id=d["id"], lines=rows)

    async def watch(self, text):
        """Ask, and wait until it is watching."""
        said = self.until("say")
        await self.look()
        await self.send("input.text.append", text=text)
        return (await said)["text"]

    async def looks(self, n=4):
        for _ in range(n):
            await self.look()
            await asyncio.sleep(0.03)


def screen(monkeypatch, tmp_path, caps=("undo", "screen.text"), **kw):
    return app(monkeypatch, tmp_path, kind=Shows, capabilities=list(caps), **kw)


def nothing_done(a):
    return not a.sent and not a.confirms and not a.prepared and not a.planner_used()


@in_a_loop
async def test_it_says_so_when_the_words_come(monkeypatch, tmp_path):
    async with screen(monkeypatch, tmp_path) as a:
        first = await a.watch('Tell me when "Export finished" appears')
        assert first == "I'll tell you when “Export finished” appears. I'm watching for 30 minutes."
        await a.looks()
        assert len(a.kinds("say")) == 1
        said, receipt = a.until("say"), a.until("receipt.show")
        a.words = ["File", "Export finished"]
        await a.looks()
        assert (await said)["text"] == "“Export finished” is on the screen."
        got = (await receipt)["receipt"]
        assert got["can_undo"] == 0 and nothing_done(a) and a.s.watch is None


@in_a_loop
async def test_already_there_or_not_there_is_said_at_once(monkeypatch, tmp_path):
    async with screen(monkeypatch, tmp_path) as a:
        assert await a.watch('Tell me when "Export running" appears') == "“Export running” is already on the screen."
        await a.looks(1)
        assert await a.watch('Tell me when "Uploading" disappears') == "“Uploading” is not on the screen."


@in_a_loop
async def test_gone_needs_two_looks_that_worked(monkeypatch, tmp_path):
    async with screen(monkeypatch, tmp_path) as a:
        await a.watch('Tell me when "Export running" disappears')
        a.words = []  # nothing could be read: that is not "gone"
        await a.looks(6)
        assert len(a.kinds("say")) == 1
        said = a.until("say")
        a.words = ["File"]
        await a.looks(6)
        assert (await said)["text"] == "“Export running” is no longer on the screen." and nothing_done(a)


@in_a_loop
async def test_it_ends_by_itself(monkeypatch, tmp_path):
    async with screen(monkeypatch, tmp_path) as a:
        await a.watch('Tell me when "Export finished" appears in the next 1 second')
        said = a.until("say")
        await a.looks(2)
        assert (await said)["text"] == "“Export finished” did not appear after 1 second. I stopped watching."
        assert nothing_done(a) and a.s.watch is None


@in_a_loop
async def test_a_screen_it_cannot_read_is_said(monkeypatch, tmp_path):
    async with screen(monkeypatch, tmp_path, caps=["undo"]) as a:
        said = a.until("say")
        await a.look()
        await a.send("input.text.append", text='Tell me when "Done" appears in the next 1 second')
        assert (await said)["text"].startswith("I could not read the screen")


@in_a_loop
async def test_a_new_request_ends_it_and_runs(monkeypatch, tmp_path):
    async with screen(monkeypatch, tmp_path) as a:
        await a.watch('Tell me when "Export finished" appears')
        said = a.until("say", text="I stopped watching for “Export finished”.")
        a.plan([['done "ok"']])
        await a.send("input.text.append", text="Tidy my notes")
        await said
        async with asyncio.timeout(5):
            while not a.planner_used():
                await a.looks(1)
        assert a.s.watch is None


@in_a_loop
async def test_stop_ends_it(monkeypatch, tmp_path):
    async with screen(monkeypatch, tmp_path) as a:
        await a.watch('Tell me when "Export finished" appears')
        await a.send("input.text.append", text="stop")
        async with asyncio.timeout(5):
            while a.s.turn_busy():
                await asyncio.sleep(0.01)
        a.words = ["Export finished"]
        await a.looks()
        assert len(a.kinds("say")) == 1 and a.s.watch is None and not a.s.turn_busy()


@in_a_loop
async def test_nothing_is_read_behind_a_locked_screen(monkeypatch, tmp_path):
    async with screen(monkeypatch, tmp_path) as a:
        await a.watch('Tell me when "Export finished" appears')
        await a.send("screen.lock", locked=True)
        await asyncio.sleep(0.05)
        reads, a.words = a.reads, ["Export finished"]
        await a.looks()
        assert a.reads <= reads + 1 and len(a.kinds("say")) == 1


@in_a_loop
async def test_a_still_screen_is_not_read_again(monkeypatch, tmp_path):
    async with screen(monkeypatch, tmp_path) as a:
        await a.watch('Tell me when "Export finished" appears')
        await asyncio.sleep(0.1)
        reads, t = a.reads, time.monotonic()
        while time.monotonic() - t < 0.3:
            a.seq += 1
            await a.send("media.frame.meta", seq=a.seq, display=7, changed_rect=[])
            await asyncio.sleep(0.02)
        assert a.reads == reads


@in_a_loop
async def test_a_request_without_words_starts_no_ai(monkeypatch, tmp_path):
    async with screen(monkeypatch, tmp_path) as a:
        error = a.until("error")
        await a.send("input.text.append", text="Tell me when the download appears")
        assert (await error)["message"] == w.WORDS
        assert nothing_done(a) and not a.reads
