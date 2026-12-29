"""Bugs reported against Freefall that were still in this copy: a stop that
did not finish, and one odd message that ended a whole run or session."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from openpa import cli
from openpa.act.executor import Executor
from openpa.audio.early import EarlyTranscriber
from openpa.commands import parse_line
from openpa.config import Config
from openpa.providers import _http
from openpa.providers.base import Message, ProviderError, ToolSpec
from openpa.providers.openai_compatible import OpenAICompatibleProvider
from openpa.providers.vercel import VercelProvider
from openpa.server.dispatch import MAX_RECOVERIES
from openpa.server.session import Session
from openpa.tasks import queue
from openpa.types import Frame
from test_chatgpt_provider import MSGS, run_memory
from test_live import jpeg, local_session
from test_windows_drive_type_pacing import _run, _session


def test_a_key_that_could_not_be_released_is_kept_and_tried_again():
    """freefall 1796: it was forgotten, so it stayed down after the stop."""
    broken, posted = [True], []

    def post(ev):
        if broken[0] and ev.kind == "key_up":
            raise OSError("no access")
        posted.append(ev.kind)

    ex = Executor.__new__(Executor)
    ex.backend, ex.pointer, ex.pressed_at = SimpleNamespace(post=post), None, (5, 6)
    from openpa.act.events import HeldState

    ex.held = HeldState(keys=["shift"], button="left")
    done = ex.release_all()
    assert [e.kind for e in done] == ["mouse_drag", "mouse_up"]
    assert ex.held.keys == ["shift"] and ex.held.button is None
    assert len(ex.release_errors) == 1 and "no access" in ex.release_errors[0]
    broken[0] = False
    assert [e.kind for e in ex.release_all()] == ["key_up"]
    assert ex.held.keys == [] and ex.release_errors == []


def test_cancelling_early_speech_hands_back_the_run_to_wait_for():
    """freefall 3082."""

    async def run():
        early = EarlyTranscriber.__new__(EarlyTranscriber)
        early._task = task = asyncio.create_task(asyncio.sleep(60))
        early._valid, early._snap_noise_db = True, None
        assert early.cancel() is task and early.cancel() is None
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())


@pytest.mark.parametrize("released", [False, True])
def test_stop_waits_until_early_speech_has_ended(released):
    """freefall 3082: speech recognition went on after the stop."""

    async def run():
        s = Session(Config(provider="fake:demo", decider="fake", stt="fake"))
        ended = asyncio.Event()

        async def transcribing():
            try:
                await asyncio.Future()
            finally:
                await asyncio.sleep(0.05)
                ended.set()

        early = EarlyTranscriber.__new__(EarlyTranscriber)
        early._task, early._valid, early._snap_noise_db = asyncio.create_task(transcribing()), True, None
        await asyncio.sleep(0)
        s.early = early
        if released:
            await s.receive(json.dumps({"type": "input.audio.end", "data": {}}))
        await s.stop()
        assert ended.is_set()
        await s.close()

    asyncio.run(asyncio.wait_for(run(), 5))


def test_stop_before_codex_names_the_turn_still_stops_codex():
    """freefall 3259."""
    reader, interrupted = None, asyncio.Event()

    async def turn(t):
        reader.cancel()
        request = await t.to_codex.get()
        await t.from_codex.put({"id": request["id"], "result": {}})
        interrupted.set()

    async def consume(p):
        nonlocal reader
        reader = asyncio.ensure_future(anext(p.stream(MSGS)))
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(reader, 2)
        await asyncio.wait_for(interrupted.wait(), 2)

    _, t = run_memory(turn, consume)
    assert [m["params"] for m in t.sent if m.get("method") == "turn/interrupt"] == [{"threadId": "T", "turnId": ""}]


def test_a_refused_follow_up_leaves_the_running_task_alone():
    """freefall 3169: it had already turned the task into a list."""

    async def run():
        s = Session(Config(provider="fake:demo", decider="fake", stt="fake"))
        s.job = asyncio.create_task(asyncio.sleep(60))
        s.current = s.tasks.add("book a table", activate=True).id
        many = "\n".join(f"{i}. task {i}" for i in range(1, queue.MAX_ITEMS + 1))
        with pytest.raises(ValueError, match="at most"):
            await s.queue_next(many, user=True)
        with pytest.raises(ValueError, match="mode"):
            await s.queue_next("find a recipe", mode="invalid", user=True)
        assert s.list is None and s.list_job is None
        await s.stop()
        await s.close()

    asyncio.run(run())


def test_refused_long_text_counts_every_turn(monkeypatch):
    """freefall 3174: a click before each refusal reset the count for ever."""
    over = "a" * 1_001
    turns = [f'click {10 + i} 10\ntype "{over}"\n' for i in range(6)]
    result, brain, _ = _run(_session(monkeypatch), turns, task="paste the essay")
    assert brain.killswitch.stopped and result.turns == MAX_RECOVERIES + 1


@pytest.mark.parametrize("fails", [True, False])
def test_live_ends_when_its_event_stream_ends(monkeypatch, fails):
    """freefall 3269: Live stayed on and heard nothing."""
    from openpa.live.fake import FakeLiveBackend

    async def events(self):
        for ev in ():
            yield ev
        if fails:
            raise OSError("socket closed")

    async def run():
        s, _ = local_session()
        s.emit = AsyncMock()
        monkeypatch.setattr(FakeLiveBackend, "events", events)
        await s.live_start()
        await asyncio.wait({s.live.loops[0]}, timeout=2)
        assert s.live is None

    asyncio.run(run())


def test_a_failed_keepalive_frame_ends_live_with_a_reason():
    """freefall 3175: the frame loop died and Live went on blind."""

    async def run():
        s, _ = local_session()
        s.emit = AsyncMock()
        wait = s.ring.wait_for

        async def soon(pred, timeout=5):
            return await wait(pred, min(timeout, 0.05))

        s.ring.wait_for = soon
        await s.live_start()
        agent = s.live
        agent.keepalive_s = 0.0
        s.ring.push(Frame(jpeg(), 1280, 831, s.clock.now()))
        await asyncio.sleep(0.15)
        agent.backend.idle_s = 999.0
        agent.backend.send_frame = AsyncMock(side_effect=ConnectionError("closed"))
        for _ in range(40):
            await asyncio.sleep(0.05)
            if s.live is None:
                break
        assert s.live is None
        assert any("screen: ConnectionError" in e for e in agent.metrics.errors)

    asyncio.run(asyncio.wait_for(run(), 10))


def stream(monkeypatch, provider, *events, tools=()):
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})
        )
    )
    monkeypatch.setattr(_http, "client", lambda *_a: client)

    async def run():
        return "".join([c async for c in provider.stream([Message("user", "hi")], tools=tools)])

    return asyncio.run(run())


def vercel():
    return VercelProvider(model="m", api_key="test", base_url="https://v.example/v1")


def call(index, name="", arguments=""):
    return {
        "choices": [{"delta": {"tool_calls": [{"index": index, "function": {"name": name, "arguments": arguments}}]}}]
    }


@pytest.mark.parametrize("index", [None, "first"])
def test_a_tool_call_without_a_usable_index_keeps_the_others(monkeypatch, index):
    """freefall 3402: every call of the reply was lost."""
    tools = (ToolSpec(name="commands", description="run", parameters={"type": "object", "properties": {}}),)
    good = call(1, "commands", '{"a": 1}')
    text = stream(monkeypatch, vercel(), good, call(index, "commands", '{"b":'), call(index, "", " 2}"), tools=tools)
    lines = [line for line in text.splitlines() if line.strip()]
    assert len(lines) == 2, lines


@pytest.mark.parametrize(
    ("error", "shown"),
    [({"message": None, "code": "rate_limit"}, "rate_limit"), ({"message": {"detail": "bad request"}}, "bad request")],
)
def test_an_error_without_a_text_message_is_a_provider_error(monkeypatch, error, shown):
    """freefall 3170."""
    compatible = OpenAICompatibleProvider(vendor="lmstudio", model="m", api_key=None, base_url="http://127.0.0.1:1/v1")
    for provider in (compatible, vercel()):
        with pytest.raises(ProviderError, match=shown):
            stream(monkeypatch, provider, {"error": error})


def test_the_brain_keeps_only_declared_client_state(monkeypatch):
    """freefall 3407: unknown keys stayed and went to the model each turn."""

    async def run():
        s = Session(Config(provider="fake:demo", decider="fake", stt="fake"))
        await s.receive(json.dumps({"type": "client.state", "data": {"frontmost_app": "Mail", "junk": "x"}}))
        assert s.state.get("frontmost_app") == "Mail" and "junk" not in s.state
        await s.close()

    asyncio.run(run())
    schema = json.loads(
        (Path(__file__).parents[1] / "protocol" / "openpa-protocol.v1.json").read_text(encoding="utf-8")
    )
    from openpa.server.session import CLIENT_STATE_KEYS

    # front_after_cmd only times the report; the planner never sees it.
    assert CLIENT_STATE_KEYS == set(schema["$defs"]["ClientState"]["properties"]) - {"front_after_cmd"}


@pytest.mark.parametrize("as_json", [False, True])
def test_a_note_that_cannot_be_saved_is_a_message(tmp_path, monkeypatch, capsys, as_json):
    """freefall 3268: it ended in a traceback."""
    from openpa.app_notes import AppNotes

    monkeypatch.setenv("OPENPA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(AppNotes, "_write", lambda *_: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    code = cli.main(["notes", *(["--json"] if as_json else []), "add", "Mail", "use the archive"])
    out = capsys.readouterr()
    assert code in (1, 2) and "No space left on device" in out.out + out.err


def test_an_odd_open_reply_does_not_end_the_task():
    """freefall 3368: a dict or list in `observed.open` raised TypeError."""
    from openpa.server.dispatch import WireSink

    async def run():
        s = Session(Config(provider="fake:demo", decider="fake", stt="fake"))
        s.local, s.cmd_id, s.modes = False, "c1", {"background"}
        s.mode, s.request = "background", AsyncMock(return_value={"ok": True, "observed": {"open": ["app"]}})
        sink = WireSink(s) if WireSink.__init__ is not object.__init__ else WireSink.__new__(WireSink)
        sink.s = s
        frame = Frame(jpeg(), 1280, 831, s.clock.now())
        res = await sink.execute(parse_line('open "Safari"'), frame)
        assert res.error is None and res.opened_kind is None
        await s.close()

    asyncio.run(run())
