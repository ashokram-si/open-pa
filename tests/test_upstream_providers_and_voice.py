"""More bugs reported against Freefall that were still in this copy: proxies,
model servers, speech and MCP calls."""

from __future__ import annotations

import array
import asyncio
import ssl
import sys
import time
import wave
from types import SimpleNamespace

import httpx
import pytest

from openpa.audio import languages, local_speech, sources
from openpa.brain import settle
from openpa.commands import parse_line
from openpa.config import Config, ws_proxy
from openpa.instant import match
from openpa.providers import _http, base, gemini
from openpa.providers.base import ProviderError


@pytest.fixture
def proxy(monkeypatch):
    for name in ("http_proxy", "https_proxy", "all_proxy", "no_proxy", "ws_proxy", "wss_proxy"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)
    _http._clients.clear()
    yield lambda value: monkeypatch.setenv("ALL_PROXY", value)
    _http._clients.clear()


@pytest.mark.parametrize("value", ["socks4://127.0.0.1:1080", "ftp://user:secret" + "@" + "proxy.example:21"])
def test_a_proxy_httpx_cannot_use_is_named_not_a_crash(proxy, value):
    """freefall 3132."""
    proxy(value)

    async def go():
        with pytest.raises(ProviderError) as e:
            _http.client("https://api.example/v1")
        assert "proxy" in str(e.value) and "secret" not in str(e.value)
        _http.client("http://127.0.0.1:11434/v1")  # a server on this computer needs no proxy

    asyncio.run(go())


def test_doctor_survives_a_proxy_it_cannot_use(proxy):
    """freefall 3132."""
    from openpa import cli

    proxy("socks4://127.0.0.1:1080")
    found = dict(asyncio.run(cli._local_servers(Config())))
    assert set(found) == {"ollama", "lmstudio", "vllm"}


def test_live_reads_a_socks_proxy_from_the_system(proxy, monkeypatch):
    """freefall 3286: Windows writes `socks://`, which websockets refuses."""
    proxy("socks://127.0.0.1:1080")
    assert ws_proxy("wss://api.example/v1") == "socks5h://127.0.0.1:1080"
    assert ws_proxy("ws://127.0.0.1:9/v1") is None
    monkeypatch.setenv("NO_PROXY", "api.example")
    assert ws_proxy("wss://api.example/v1") in (True, None)


def chained(cause):
    try:
        try:
            raise cause
        except Exception as inner:
            raise ProviderError("model call failed") from inner
    except ProviderError as e:
        return e


def test_a_dropped_tls_stream_is_retried_and_a_bad_certificate_is_not():
    """freefall 2049."""
    assert base.blip_delay(chained(ssl.SSLEOFError(8, "EOF occurred in violation of protocol"))) is not None
    bad = ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
    assert base.blip_delay(chained(bad)) is None
    wrapped = httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
    assert base.blip_delay(chained(wrapped)) is None
    assert "certificate" in base.next_step(chained(wrapped))


@pytest.mark.parametrize("host, local", [("127.0.0.1:11434", True), ("localhost:1234", True), ("api.example", False)])
def test_a_local_server_that_is_off_is_not_called_a_network_fault(host, local):
    """freefall 2712."""
    e = httpx.ConnectError("refused", request=httpx.Request("POST", f"http://{host}/v1/chat/completions"))
    step = base.next_step(chained(e))
    assert ("model server" in step) is local and ("proxy" in step) is not local


@pytest.mark.parametrize("model", ["gemini-helium", "gemini-neon-preview"])
def test_named_gemini_4_models_get_their_lowest_thinking(model):
    """freefall 3422."""
    assert gemini.default_thinking(model) == {"thinkingLevel": "low"}


@pytest.mark.parametrize(
    "model, sent",
    [
        ("gemini-helium", False),
        ("gemini-4-hydrogen", False),
        ("gemini-3.6-flash", False),
        ("gemini-3.5-flash-lite", False),
        ("gemini-3.1-flash-lite", True),
        ("gemini-2.5-flash", True),
    ],
)
def test_temperature_is_left_out_where_gemini_dropped_it(model, sent, monkeypatch):
    """freefall 3422."""
    seen = {}

    async def fake(url, *, payload, **k):
        seen.update(payload)
        yield {"candidates": [{"content": {"parts": [{"text": "wait 1"}]}, "finishReason": "STOP"}]}

    monkeypatch.setattr(gemini, "sse_json", fake)

    async def go():
        provider = gemini.GeminiProvider(model, api_key="k", base_url="https://example.invalid/v1beta")
        async for _ in provider.stream([base.Message("user", "hi")]):
            pass

    asyncio.run(go())
    assert ("temperature" in seen["generationConfig"]) is sent


def test_a_language_without_a_name_is_said_to_be_a_language():
    """freefall 3313: the prompt said "in my"."""
    assert languages.language_name("my") == "Burmese"
    assert "language" in languages.language_name("tl") and "tl" in languages.language_name("tl")
    assert languages.language_name("fr") == "French" and languages.language_name("") == ""


def wav(path, frames, channels, rate=16000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array.array("h", frames).tobytes())


def test_opposite_channels_do_not_cancel_the_voice(tmp_path):
    """freefall 3218."""
    voice = [8000 if (i // 40) % 2 else -8000 for i in range(16000)]
    wav(tmp_path / "a.wav", [x for v in voice for x in (v, -v)], 2)
    pcm, _ = sources.read_wav(tmp_path / "a.wav")
    assert max(array.array("h", pcm)) == 8000
    wav(tmp_path / "b.wav", [x for v in voice for x in (v, 0)], 2)
    pcm, _ = sources.read_wav(tmp_path / "b.wav")
    assert max(array.array("h", pcm)) == 4000  # an ordinary recording is averaged as before


def test_the_next_speech_model_is_tried_when_the_first_cannot_start(monkeypatch):
    """freefall 3249."""
    from openpa.server import session as server_session

    s = server_session.Session(Config(stt="openai:gpt-4o-mini-transcribe"))
    monkeypatch.setattr(local_speech, "problem", lambda spec: None)
    first, second = list(local_speech.MODELS)[:2]
    tried = []

    class STT:
        def __init__(self, spec):
            self.spec = spec

        async def transcribe(self, pcm, rate):
            tried.append(self.spec)
            if self.spec != second:
                raise RuntimeError("could not start")
            return "open notes"

    monkeypatch.setattr(s, "speech", lambda: STT("configured"))
    monkeypatch.setattr(server_session, "make_stt", lambda spec, cfg: STT(spec))
    assert asyncio.run(s.transcribe(b"\0\0" * 100)) == "open notes"
    assert tried == ["configured", first, second]


def test_a_repaired_speech_model_is_loaded_again(monkeypatch, tmp_path):
    """freefall 3305."""
    spec = next(iter(local_speech.MODELS))
    folder = tmp_path / "model"
    folder.mkdir()
    for name in local_speech.MODELS[spec].files:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"old")
    monkeypatch.setattr(local_speech, "model_dir", lambda s: folder)
    monkeypatch.setattr(local_speech, "problem", lambda s: None)
    monkeypatch.setattr(local_speech, "_model", None)
    loads = []

    class Fake:
        def __init__(self, s):
            self.spec = s
            loads.append(s)

        def transcribe(self, *a):
            return "hi"

    monkeypatch.setattr(local_speech, "Model", Fake)
    assert local_speech._run(spec, b"") == "hi" and local_speech._run(spec, b"") == "hi"
    assert len(loads) == 1
    target = folder / next(iter(local_speech.MODELS[spec].files))
    target.unlink()
    target.write_bytes(b"new files")
    local_speech._run(spec, b"")
    assert len(loads) == 2
    monkeypatch.setattr(local_speech, "problem", lambda s: "not downloaded")
    target.unlink()
    with pytest.raises(local_speech.LocalSpeechError):
        local_speech._run(spec, b"")


@pytest.mark.parametrize("said", ["Open", "open.", "Open the", "open a…"])
def test_a_request_cut_after_open_asks_what_to_open(said, monkeypatch):
    """freefall 3439."""
    from openpa.server.session import Session

    s = Session(Config())
    sent, started = [], []

    async def emit(kind, **data):
        sent.append((kind, data))

    async def start(text, **k):
        started.append(text)

    monkeypatch.setattr(s, "emit", emit)
    monkeypatch.setattr(s, "start", start)
    asyncio.run(s.listen(b"", transcript=said))
    assert not started and "open" in sent[-1][1]["message"].lower()
    asyncio.run(s.listen(b"", transcript="open notes"))
    assert started == ["open notes"]


def test_curly_quotes_around_instant_text_are_not_typed():
    """freefall 1092."""
    assert match("type ‘hello’").text == "hello"
    assert match("type “hello”").text == "hello"


def test_a_line_glued_to_an_app_name_is_refused():
    """freefall 865."""
    parsed = parse_line('open "App"wait 1000')
    assert "one command per line" in parsed.reason


def test_waits_at_the_end_of_a_turn_run_in_full():
    """freefall 3297."""
    wait, done = parse_line("wait 500"), parse_line("done")
    assert not settle.may_end_early([wait]) and not settle.may_end_early([wait, wait])
    assert settle.may_end_early([wait, done]) and not settle.may_end_early(None)


def test_a_sign_in_check_keeps_only_the_first_part_of_its_output(monkeypatch):
    """freefall 3446: everything the tool printed was held in memory first."""
    from openpa import accounts

    code = "import sys\nfor _ in range(400): sys.stdout.write('x' * 65536)"
    import tracemalloc

    tracemalloc.start()
    result = accounts.run_status([sys.executable, "-c", code], {}, "/", timeout=20)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert result is not None and result[0] == 0 and len(result[1]) == accounts.LIMIT
    assert peak < 4 * accounts.LIMIT
    t0 = time.monotonic()
    assert accounts.run_status([sys.executable, "-c", "import time; time.sleep(30)"], {}, "/", timeout=0.3) is None
    assert time.monotonic() - t0 < 5


@pytest.mark.parametrize("lines", [[], ["   "], ["click 1 2\nclick 3 4"], ["wait 1"] * 13])
def test_a_bad_mcp_call_never_reaches_the_screen(lines):
    """freefall 3326."""
    pytest.importorskip("mcp")
    from openpa import mcp as openpa_mcp

    calls = []

    async def call(name, **k):
        calls.append(name)
        return []

    tools = openpa_mcp.build(bridge=SimpleNamespace(call=call))
    with pytest.raises(Exception, match="openpa_act"):
        asyncio.run(tools.call_tool("openpa_act", {"lines": lines}))
    assert calls == []
