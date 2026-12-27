"""Bugs reported against Freefall that were still in this copy: lines and
replies read wrongly, a stop that was missed, and state that outlived its task."""

from __future__ import annotations

import asyncio
import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from openpa.audio.utterance import is_stop
from openpa.capture import backends
from openpa.commands import Command, Rejected, parse_line
from openpa.config import Config
from openpa.elements import ElementStore
from openpa.providers.base import Message
from openpa.providers.openai_responses import OpenAIResponses
from openpa.server.session import Session
from openpa.tasks import TaskStore


@pytest.mark.parametrize(
    "line",
    [
        "click 10 20 press return",
        "click 10 20 type hi",
        "move 10 20 click 30 40",
        "double 10 20 now",
        "drag 1 2 3 4 5",
        "scroll 1 2 0 5 press return",
        "press return click 10 20",
        "press cmd tab",
        "hold shift press a",
        "release all press a",
        "wait 100 press return",
        "copy 1 2 300 300 5",
        "inspect 1 2 300 300 5",
        'type "hello" press return',
        'say "done" press return',
        'task add "one" press return',
    ],
)
def test_words_after_a_finished_command_are_refused(line):
    """freefall 1052 and 1763: the second command was dropped, or typed."""
    parsed = parse_line(line)
    assert isinstance(parsed, Rejected), parsed
    assert "one command per line" in parsed.reason


@pytest.mark.parametrize(
    "line",
    [
        "click 10 20 right x2",
        "wait 100 ms",
        "wait 100",
        "press cmd + a",
        "press cmd+a",
        "hold mouse left",
        "scroll 1 2 0 5",
        "type 'it's fine'",
        'type "say \\"hi\\" now"',
        "type 3 cats",
        'task add "one two"',
    ],
)
def test_complete_commands_still_parse(line):
    assert isinstance(parse_line(line), Command)


def test_prose_that_starts_with_a_verb_is_still_prose():
    assert parse_line("Press Enter to submit the form") is None


@pytest.mark.parametrize(
    "said", ["停停停", "やめてやめて", "停止停止", "停 停停", "ｓｔｏｐ", "ｽﾄｯﾌﾟ", "\u200fstop\u200f", "\ufeffstop"]
)
def test_repeated_and_other_width_stops_are_stops(said):
    """freefall 3081 and 3155: each of these started a new task instead."""
    assert is_stop(said)


@pytest.mark.parametrize("said", ["停车场在哪里", "stopwatch", "やめてほしい仕事"])
def test_words_that_contain_a_stop_are_not_stops(said):
    assert not is_stop(said)


def reply(monkeypatch, *events):
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
    transport = httpx.MockTransport(
        lambda _r: httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})
    )
    real = httpx.AsyncClient
    monkeypatch.setattr(
        "openpa.providers.openai_responses.httpx.AsyncClient", lambda *a, **k: real(*a, transport=transport, **k)
    )

    async def run():
        return "".join([c async for c in OpenAIResponses(api_key="test-key").stream([Message("user", "hi")])])

    return asyncio.run(run())


def delta(text, index):
    return {"type": "response.output_text.delta", "delta": text, "output_index": index}


def test_the_first_command_of_a_second_message_is_not_lost(monkeypatch):
    """freefall 3420: it joined the sentence before it."""
    text = reply(monkeypatch, delta("I will", 0), delta(" click it.", 0), delta("click 1 2\n", 1), delta("done", 1))
    assert text == "I will click it.\nclick 1 2\ndone"


def table(seq, title, number=1):
    return {
        "table": f"t{seq}",
        "frame_seq": seq,
        "frame": [100, 100],
        "elements": [{"n": number, "role": "button", "title": title, "x": 1, "y": 1, "w": 10, "h": 10}],
    }


def test_a_late_element_table_does_not_replace_a_newer_one():
    """freefall 3171: #1 then named the control of an older screen."""
    store = ElementStore()
    store.receive(table(5, "New"), ordered=True)
    store.receive(table(4, "Old"), ordered=True)
    assert store.latest.table == "t5"
    store.clear()
    store.receive(table(4, "Old"), ordered=True)
    assert store.latest.table == "t4"


@pytest.mark.parametrize("prefer", ["mss", "auto"])
def test_exclude_app_is_never_dropped(monkeypatch, prefer):
    """freefall 3150: the excluded app was captured without a word."""
    monkeypatch.setattr(sys, "platform", "darwin")

    def no_sck(*_a, **_k):
        raise RuntimeError("no ScreenCaptureKit")

    monkeypatch.setattr(backends, "SCKBackend", no_sck)
    monkeypatch.setattr(backends, "MSSBackend", lambda *a, **k: "mss")
    with pytest.raises(backends.CaptureError, match="exclude-app"):
        backends.make_backend(prefer, ["com.example.private"])


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_the_task_database_is_for_its_owner_only(tmp_path):
    """freefall 1760: other users of the computer could read every request."""
    folder = tmp_path / "data"
    folder.mkdir(mode=0o755)
    store = TaskStore(folder / "tasks.sqlite")
    store.add("a private request")
    assert (folder / "tasks.sqlite").stat().st_mode & 0o077 == 0
    store.close()


def session(mode):
    s = Session(Config(provider="openai:gpt-test", decider="fake", stt="fake"))
    s.modes = {"dry-run", "background", "drive", "guide"}
    s.require_key = lambda *_: None
    s.mode = mode
    return s


@pytest.mark.parametrize("end", ["done", "error", "cancel"])
@pytest.mark.parametrize("instant", [False, True])
def test_a_task_mode_ends_with_its_task(monkeypatch, end, instant):
    """freefall 2268: a Drive task over MCP left the app in Drive."""

    async def run():
        s = session("dry-run")
        s.consent = True
        seen = []

        async def work(*_a, **_k):
            seen.append(s.mode)
            if end == "error":
                raise RuntimeError("no")
            if end == "cancel":
                await asyncio.Future()

        monkeypatch.setattr(s, "planning_brain", lambda *a, **k: SimpleNamespace(cfg=SimpleNamespace(guide=False)))
        monkeypatch.setattr(s, "run_instant" if instant else "plan", work)
        try:
            await s.start("scroll down" if instant else "write a letter", mode="drive")
            assert s.mode == "drive"
            await asyncio.sleep(0)
            if end == "cancel":
                s.job.cancel()
            await asyncio.gather(s.job, return_exceptions=True)
            assert seen == ["drive"] and s.mode == "dry-run"
        finally:
            await s.close()

    asyncio.run(run())


def test_a_task_mode_never_brings_back_drive_after_consent_ended(monkeypatch):
    async def run():
        s = session("drive")
        s.consent = True

        async def work(*_a, **_k):
            s.consent = False

        monkeypatch.setattr(s, "planning_brain", lambda *a, **k: SimpleNamespace(cfg=SimpleNamespace(guide=False)))
        monkeypatch.setattr(s, "plan", work)
        await s.start("write a letter", mode="background")
        await s.job
        assert s.mode == "dry-run"
        await s.close()

    asyncio.run(run())
