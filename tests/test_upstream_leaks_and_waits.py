"""Freefall issues: connections and tasks left open, waits, and speech settings. Offline, no app, no keys."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from openpa import bench_live
from openpa.config import Config
from openpa.live import agent
from openpa.live.openai import OpenAIRealtimeBackend
from openpa.providers import _http
from openpa.providers.anthropic import AnthropicProvider
from openpa.providers.base import Message, ProviderError
from openpa.providers.gemini import GeminiProvider
from openpa.providers.openai_compatible import OpenAICompatibleProvider
from openpa.providers.vercel import VercelProvider
from openpa.server import check_serve_host
from brain_host import as_brain_host


class Body(httpx.AsyncByteStream):
    """One event, then nothing: the server keeps the connection open."""

    def __init__(self, event):
        self.event, self.closed = event, False

    async def __aiter__(self):
        yield f"data: {json.dumps(self.event)}\n\n".encode()
        await asyncio.sleep(30)

    async def aclose(self):
        self.closed = True


def serve_body(monkeypatch, body):
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, stream=body, headers={"content-type": "text/event-stream"})
    )
    http = httpx.AsyncClient(transport=transport)
    monkeypatch.setattr(_http, "client", lambda base_url: http)


@pytest.mark.parametrize(
    "make, event",
    [
        (lambda: OpenAICompatibleProvider("m", None, "https://a.test"), {"error": {"message": "busy"}}),
        (lambda: VercelProvider("m", "k", "https://a.test"), {"error": {"message": "busy"}}),
        (
            lambda: AnthropicProvider("m", "k", "https://a.test"),
            {"type": "error", "error": {"type": "overloaded_error"}},
        ),
        (lambda: GeminiProvider("m", "k", "https://a.test"), {"error": {"code": 500, "message": "busy"}}),
    ],
    ids=["compatible", "vercel", "anthropic", "gemini"],
)
def test_an_error_in_the_stream_closes_the_connection_at_once(monkeypatch, make, event):
    """freefall 2798: it stayed open until the garbage collector ran."""
    body = Body(event)

    async def run():
        serve_body(monkeypatch, body)
        with pytest.raises(ProviderError) as caught:
            async for _ in make().stream([Message("user", "hi")]):
                pass
        return caught, body.closed

    assert asyncio.run(run())[1]


@pytest.mark.parametrize("key", ["reasoning_content", "reasoning"])
def test_a_model_that_only_thinks_is_named(monkeypatch, key):
    """freefall 2895: all tokens went to thinking, and the user read only "returned no text"."""
    from test_repeat_sends import _brain

    as_brain_host(monkeypatch, "macos")
    text = f'data: {{"choices": [{{"delta": {{"{key}": "hmm"}}, "finish_reason": "length"}}]}}\n\ndata: [DONE]\n\n'

    async def run():
        http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, text=text)))
        monkeypatch.setattr(_http, "client", lambda base_url: http)
        brain, *_ = _brain(["x"], max_turns=1)
        brain.provider = OpenAICompatibleProvider("m", None, "https://a.test")
        return await brain.run("say hi")

    try:
        said = str(asyncio.run(run()))
    except ProviderError as exc:
        said = str(exc)
    assert "only thinking" in said and "hmm" not in said


# --- OpenAI Realtime ------------------------------------------------------------------------------------------------


def realtime():
    backend = OpenAIRealtimeBackend(api_key="offline")
    sent, incoming = [], asyncio.Queue()

    async def send(data):
        sent.append(json.loads(data)["type"])

    async def recv():
        return json.dumps(await incoming.get())

    backend._ws = Mock(send=send, recv=recv)
    return backend, incoming, lambda: sent.count("response.create")


async def pump(backend, incoming, *events):
    """Feed server events and read what the backend yields until it has taken them all."""

    async def read():
        async for _ in backend.events():
            pass

    task = asyncio.create_task(read())
    for e in events:
        incoming.put_nowait(e)
    await asyncio.sleep(0.02)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


def test_live_asks_for_the_next_reply_only_when_the_last_one_ended():
    """freefall 1634: the API refuses a second reply while one is running, and the follow-up was lost."""

    async def run():
        backend, incoming, asked = realtime()
        await pump(backend, incoming, {"type": "response.created"})
        await backend.send_tool_result("c1", "act", {"ok": True})
        await backend.send_tool_result("c2", "act", {"ok": True})
        await backend.send_text("and then?")
        assert asked() == 0
        await pump(backend, incoming, {"type": "response.done", "response": {}})
        assert asked() == 1  # one reply answers all three
        await backend.send_text("more")
        assert asked() == 1  # that reply is still running
        await pump(backend, incoming, {"type": "response.done", "response": {}})
        assert asked() == 2
        await pump(backend, incoming, {"type": "response.done", "response": {}})
        await backend.send_text("last")
        assert asked() == 3

    asyncio.run(run())


def test_live_goes_on_after_a_refused_reply():
    async def run():
        backend, incoming, asked = realtime()
        await backend.send_text("one")
        await pump(backend, incoming, {"type": "error", "error": {"code": "rate_limit"}})
        await backend.send_text("two")
        assert asked() == 2  # the refused request never started a reply
        await pump(backend, incoming, {"type": "response.created"}, {"type": "error", "error": {"code": "bad_item"}})
        await backend.send_text("three")
        assert asked() == 2  # an error about something else: the reply still runs

    asyncio.run(run())


def test_a_stopped_tool_starts_no_reply_later():
    async def run():
        backend, incoming, asked = realtime()
        await pump(backend, incoming, {"type": "response.created"})
        await backend.send_tool_result("c1", "act", {"cancelled": True})
        await pump(backend, incoming, {"type": "response.done", "response": {}})
        assert asked() == 0

    asyncio.run(run())


def test_live_is_told_it_can_open_a_link():
    """freefall 3027: it asked the user to open the browser."""
    if "open " in agent.LIVE_PROMPT:  # the Mac text
        assert 'open "https://' in agent.LIVE_PROMPT
        assert 'open "https://' in agent.TOOLS[0].description


# --- The Live benchmark ---------------------------------------------------------------------------------------------


def test_bench_audio_arrives_when_a_microphone_would_have_it(monkeypatch):
    """freefall 1611."""
    now, packets = [0.0], []

    async def sleep(s):
        now[0] += s

    monkeypatch.setattr(bench_live, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(bench_live, "asyncio", SimpleNamespace(sleep=sleep))
    s = SimpleNamespace(
        clock=SimpleNamespace(now=lambda: now[0]), media=lambda packet: packets.append(round(now[0] * 1000))
    )
    asyncio.run(bench_live.Bench.stream_audio(None, s, b"\0\1" * 1560, 24000, tail_s=0, stop=asyncio.Event()))
    assert packets == [40, 65] and round(now[0] * 1000) == 65


def test_bench_never_shows_a_time_below_zero():
    """freefall 3304: the time of posting is an estimate from the other clock."""
    r = bench_live.RunResult("planner", 1, "headless", ok=True)
    bench_live.first_marks(r, [dict(frame_t=10.0, decided_t=11.0, posted_t=11.095, acked_t=11.079)])
    assert r.posted_to_acked_ms is None and r.frame_to_decided_ms == 1000


def test_bench_stops_sending_audio_when_a_live_run_fails(monkeypatch, tmp_path):
    """freefall 3177: it went on while the session closed."""
    seen = {}

    async def run():
        running = asyncio.Event()

        async def audio(*a, **k):
            running.set()
            try:
                await asyncio.sleep(30)
            finally:
                seen["stopped"] = True

        async def labels(*a, **k):
            await running.wait()
            raise RuntimeError("no label")

        async def live_stop():
            seen["at_stop"] = seen.get("stopped", False)

        frame = SimpleNamespace(jpeg=b"")
        s = SimpleNamespace(
            ring=SimpleNamespace(newest=lambda: frame),
            clock=SimpleNamespace(now=lambda: 0.0),
            live_start=AsyncMock(),
            live=SimpleNamespace(),
            live_stop=live_stop,
            stop=AsyncMock(),
            acted=[],
            action_times=[],
        )
        proc = SimpleNamespace(returncode=0, terminate=lambda: None, wait=AsyncMock())
        bench = object.__new__(bench_live.Bench)
        bench.cfg, bench.out_dir = Config(provider="fake:scripted"), tmp_path
        bench.fixture_up = AsyncMock()
        bench.client_up = AsyncMock(return_value=(proc, s, Mock()))
        bench.stream_audio, bench.watch_labels = audio, labels
        guard = SimpleNamespace(tripped=None, passed=0, blocked=0, held=0, worst=0.0, by_size={}, log=[])
        monkeypatch.setattr(bench_live, "assert_private", AsyncMock(return_value=guard))
        monkeypatch.setattr(bench_live, "guard_watchdog", AsyncMock())
        with pytest.raises(RuntimeError, match="no label"):
            await bench.run_one(
                "live", 1, b"\0\0", 24000, (0.0, 0.1), live_provider="fake", planner="fake:scripted", timeout_s=1
            )

    asyncio.run(run())
    assert seen["at_stop"]


# --- Speech and the server address ----------------------------------------------------------------------------------


def test_a_downloaded_speech_model_is_used_when_none_is_named(monkeypatch):
    """freefall 2321: speech was reported off, and the model loaded only after the first words."""
    from openpa.audio import local_speech
    from openpa.safety.egress import keep_unnamed_local

    monkeypatch.setattr(local_speech, "downloaded", lambda *a, **k: "parakeet:v3")
    cfg = Config(stt="openai:gpt-4o-mini-transcribe", decider="local", named=set())
    notes = keep_unnamed_local(cfg, "why")
    assert cfg.stt == "parakeet:v3" and "parakeet:v3" in notes[0] and "on this computer" in notes[0]
    named = Config(stt="openai:gpt-4o-mini-transcribe", decider="local", named={"stt"})
    assert keep_unnamed_local(named, "why") == [] and named.stt.startswith("openai:")
    monkeypatch.setattr(local_speech, "downloaded", lambda *a, **k: None)
    none = Config(stt="openai:gpt-4o-mini-transcribe", decider="local", named=set())
    keep_unnamed_local(none, "why")
    assert none.stt == "off"


@pytest.mark.parametrize("host", ["", " ", "a" * 64 + ".example", "a..example"])
def test_serve_refuses_a_host_that_is_no_host(host):
    """freefall 3374: an empty one listened on every network."""
    with pytest.raises(ValueError, match="--host"):
        check_serve_host(host, 8765, allow_remote=True)


def test_serve_still_takes_real_hosts():
    for host in ("127.0.0.1", "::1", "localhost"):
        assert check_serve_host(host, 8765) is None
    for host in ("0.0.0.0", "::", "192.168.1.2", "my-mac.local", "a" * 63 + ".example"):
        assert "no authentication" in check_serve_host(host, 8765, allow_remote=True)


def test_a_long_wait_keeps_only_the_latest_speech_records():
    """freefall 3355."""
    from openpa.audio.voice import MAX_RECORDS, VoicePipeline

    async def run():
        pipe = VoicePipeline(stt=SimpleNamespace(transcribe=AsyncMock(side_effect=RuntimeError("busy"))), decider=None)
        for _ in range(MAX_RECORDS + 20):
            await pipe._final(b"\0\0", 16000, 0.0)
        return pipe

    pipe = asyncio.run(run())
    assert len(pipe.events) == MAX_RECORDS and len(pipe.stt_failures) == MAX_RECORDS


def test_deepseek_gets_a_sample_rate_it_takes(monkeypatch):
    """freefall 3320: its guide lists 8, 16, 22.05, 24, 32, 44.1 and 48 kHz."""
    import io
    import wave

    from openpa.audio import stt

    rates = []

    async def post(url, *, files, **_):
        with wave.open(io.BytesIO(files["file"][1])) as w:
            rates.append((w.getframerate(), round(w.getnframes() / w.getframerate(), 2)))
        return httpx.Response(200, json={"text": "ok"})

    monkeypatch.setattr(stt, "client", lambda base: SimpleNamespace(post=post))
    for rate in (11025, 96000, 16000, 44100):
        asyncio.run(stt.DeepSeekTranscription("k", "https://a.test").transcribe(b"\0\1" * (rate // 5), rate))
    assert rates == [(16000, 0.2), (16000, 0.2), (16000, 0.2), (44100, 0.2)]


def extensible(path, bits=16, kind=1):
    fmt = (0xFFFE).to_bytes(2, "little") + b"\1\0" + (16000).to_bytes(4, "little") + (32000).to_bytes(4, "little")
    fmt += b"\2\0" + bits.to_bytes(2, "little") + b"\x16\0" + bits.to_bytes(2, "little") + b"\4\0\0\0"
    fmt += kind.to_bytes(2, "little") + bytes.fromhex("000000001000800000aa00389b71")
    body = b"WAVEfmt " + len(fmt).to_bytes(4, "little") + fmt + b"data\4\0\0\0" + b"\1\0\2\0"
    path.write_bytes(b"RIFF" + len(body).to_bytes(4, "little") + body)


def test_a_wav_with_the_longer_header_is_read_on_python_3_11(monkeypatch, tmp_path):
    """freefall 3359: `wave` on 3.11 knows only the short header."""
    import wave

    from openpa.audio import sources

    real = wave.Wave_read._read_fmt_chunk

    def as_3_11(self, chunk):
        real(self, chunk)
        if self._framesize and b"\xfe\xff" in head[0]:
            raise wave.Error("unknown format: 65534")

    path = tmp_path / "a.wav"
    extensible(path)
    head = [path.read_bytes()[:40]]
    monkeypatch.setattr(wave.Wave_read, "_read_fmt_chunk", as_3_11)
    real_open = wave.open

    def opened(f, mode="rb"):
        head[0] = Path(f).read_bytes()[:40] if isinstance(f, str) else f.getvalue()[:40]
        return real_open(f, mode)

    monkeypatch.setattr(sources.wave, "open", opened)
    assert sources.read_wav(path) == (b"\1\0\2\0", 16000)
    extensible(path, kind=3)  # floating point samples: still refused
    with pytest.raises(wave.Error):
        sources.read_wav(path)
