"""The commands that need no AI (Plane V04): volume, music, screenshot, open,
undo, receipt and stop. Unclear words go to the AI, never a guess."""

import asyncio
import json
import statistics
import time
from pathlib import Path

import pytest
from test_claude_tool import WROTE
from undo_fake_app import app

from brain_host import as_brain_host
from openpa import instant
from openpa.audio.utterance import is_stop
from openpa.commands import Command, parse_line
from openpa.undo import classify as c
from openpa.undo import phrases

ROOT = Path(__file__).parent
PHRASES = json.loads((ROOT / "fixtures" / "instant_phrases.json").read_text(encoding="utf-8"))
KEYS = {"volumeup", "volumedown", "mute", "unmute", "playpause", "nexttrack", "previoustrack"}
SHOT = {"macos": "press cmd+shift+3", "windows": "press cmd+printscreen"}


def said(text, platform="macos", **kw):
    """What happens without AI for these words, or None."""
    if is_stop(text):
        return "stop"
    if words := phrases.match(text):
        return "receipt" if words.what == "receipt" else "undo"
    intent = instant.match(text, platform=platform, **kw)
    if intent is None:
        return None
    lines = instant.plan(intent, 100, 100)
    if intent.kind == "open":
        return "open"
    if set(lines) == {SHOT[platform]}:
        return "screenshot"
    keys = {line.removeprefix("press ") for line in lines}
    return keys.pop() if len(keys) == 1 and keys <= KEYS else lines


@pytest.mark.parametrize("platform", ["macos", "windows"])
@pytest.mark.parametrize("text, what", PHRASES["runs"].items())
def test_clear_words_run_at_once(platform, text, what):
    assert said(text, platform) == what


@pytest.mark.parametrize("front", [None, "Safari", "Notes", "zoom.us"])
@pytest.mark.parametrize("text", PHRASES["ai"])
def test_unclear_words_go_to_the_ai(front, text):
    assert said(text, app=front) is None


def test_no_everyday_request_sets_one_off_by_accident():
    """Every request of the other test sets: none is taken for a volume, music,
    screenshot, undo or stop command."""
    texts = [json.loads(p.read_text(encoding="utf-8"))["goal"] for p in (ROOT / "e2e_macos").glob("*/*.json")
             if "goal" in p.read_text(encoding="utf-8")]  # fmt: skip
    for name in ("addressed_heldout", "addressed_set"):
        data = json.loads((ROOT / "fixtures" / "voice" / f"{name}.json").read_text(encoding="utf-8"))
        texts += [t for v in data.values() if isinstance(v, list) for t in v if isinstance(t, str)]
    assert len(texts) > 200
    taken = {t: w for t in texts if isinstance(w := said(t), str) and w != "open"}
    assert set(taken) <= CLEAR, taken


# Checked by hand: these say exactly that.
CLEAR = {
    "pause the video", "Pause the video", "skip this song", "turn the volume down a bit", "take a screenshot", "undo that",
}  # fmt: skip


def test_the_lines_are_real_and_change_nothing_to_undo():
    for key in sorted(KEYS):
        cmd = parse_line(f"press {key}", width=9, height=9)
        assert isinstance(cmd, Command) and c.classify("press", cmd.args) == "no_effect"
    assert c.classify("press", {"keys": ["cmd", "shift", "3"], "said": True}) == "no_effect"
    assert c.classify("press", {"keys": ["cmd", "printscreen"], "said": True}) == "no_effect"
    assert c.classify("press", {"keys": ["cmd", "volumeup"]}) == "unknown"
    assert [len(instant.plan(instant.match(t), 9, 9)) for t in ("volume up a bit", "volume up", "volume up a lot")] == [
        1,
        2,
        5,
    ]


def run(monkeypatch, tmp_path, body, **create):
    as_brain_host(monkeypatch, "macos")

    async def go():
        async with app(monkeypatch, tmp_path, **create) as a:
            await body(a)

    asyncio.run(go())


@pytest.mark.parametrize("spoken", [False, True])
@pytest.mark.parametrize("text", ["volume up", "pause the music", "take a screenshot"])
def test_it_runs_without_a_question_or_the_ai(monkeypatch, tmp_path, text, spoken):
    async def body(a):
        a.plan([['say "the AI ran"'], WROTE])
        done = a.until("task.updated", state="done")
        await a.send("input.text.append", text=text, **({"spoken": True, "confidence": 0.95} if spoken else {}))
        await a.look()
        await done
        assert a.lines() and all(line.startswith("press ") for line in a.lines())
        assert not a.confirms and not a.planner.seen

    run(monkeypatch, tmp_path, body)


def test_text_to_action_under_50_ms(monkeypatch, tmp_path):
    """From the typed words to the first line at the app (a stand-in on this
    computer; the undo check before each line included)."""
    took = []

    async def body(a):
        for text in ("volume up", "pause the music", "take a screenshot", "open Notes") * 4:
            line, done = a.until("computer.commands"), a.until("computer.label.updated", label="Listening")
            t0 = time.perf_counter()
            await a.send("input.text.append", text=text)
            await line
            took.append((time.perf_counter() - t0) * 1000)
            await done

    run(monkeypatch, tmp_path, body)
    print(f"text to action: median {statistics.median(took):.1f} ms, max {max(took):.1f} ms")
    assert statistics.median(took) < 50


@pytest.mark.parametrize("ok", [True, False])
def test_a_screenshot_is_on_the_receipt(monkeypatch, tmp_path, ok):
    """OPA-ai-54: it leaves a file. The receipt says so, and that undo can't take it back."""

    async def body(a):
        seen = a.do
        a.do = lambda c: seen(c) if ok or c["line"].startswith("open") else seen(c, ok=False, error="refused")
        for text in ("open Calculator", "take a screenshot"):
            shown = a.until("receipt.show")
            await a.send("input.text.append", text=text)
            await a.look()
            receipt = (await shown)["receipt"]
        (line,) = receipt["lines"]
        assert line.pop("say") == {"key": "step.screenshot", "with": {}}
        assert line == {"text": "Took a screenshot of the whole screen", "state": "done" if ok else "not done",
                        "can_undo": False, "approved": False}  # fmt: skip
        assert not a.confirms
        report = a.until("undo.report")
        await a.send("undo.request", scope="task", task=receipt["task"])
        assert (await report)["undone"] == 0
        report = a.until("undo.report")
        await a.send("undo.request", scope="last")  # the app opened before: the last thing undo can take back
        assert (await report)["undone"] == 1

    run(monkeypatch, tmp_path, body)


def test_a_screenshot_nobody_answered_for_is_unclear_and_never_asked_about(monkeypatch, tmp_path):
    async def body(a):
        sent, shown = a.until("computer.commands"), a.until("receipt.show")

        async def silent(_c):
            pass

        a.do = silent
        await a.send("input.text.append", text="take a screenshot")
        await sent
        await a.send("input.text.append", text="stop")
        assert [x["state"] for x in (await shown)["receipt"]["lines"]] == ["unclear"]
        assert not a.s.undo.journal.unfinished()

    run(monkeypatch, tmp_path, body)
