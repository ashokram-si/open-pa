"""A reply whose connection closed early never runs its last, half line.

Seen in other projects: NOCA 147 and 207 (a broken stream taken as a full
answer), OpenJarvis pull request 1381 (last chunk with empty `choices`).
"""

import asyncio
import functools
import json

import httpx
import pytest

from openpa.providers import _http
from openpa.providers.base import ProviderError
from openpa.providers.gemini import GeminiProvider
from openpa.providers.openai_compatible import OpenAICompatibleProvider
from openpa.types import Message


def chat(text=None, finish=None):
    return {"choices": [{"delta": {"content": text} if text else {}, "finish_reason": finish}]}


def gem(text, finish=None):
    return {"candidates": [{"content": {"parts": [{"text": text}]}} | ({"finishReason": finish} if finish else {})]}


def read(monkeypatch, provider, events, done=False):
    body = "".join(f"data:{json.dumps(e)}\n\n" for e in events) + ("data: [DONE]\n\n" if done else "")
    reply = httpx.MockTransport(lambda _: httpx.Response(200, text=body, headers={"content-type": "text/event-stream"}))
    monkeypatch.setattr(_http, "client", lambda *_: httpx.AsyncClient(transport=reply))

    async def go():
        return "".join([t async for t in provider.stream([Message("user", "x")])])

    return asyncio.run(go())


def ollama():
    return OpenAICompatibleProvider("m", None, "http://127.0.0.1:11434/v1", vendor="ollama")


def gemini():
    return GeminiProvider("gemini-3-flash", "k", "https://example.test")


@pytest.mark.parametrize("make, event", [(ollama, chat), (gemini, gem)])
def test_a_stream_that_just_stops_is_marked_cut(monkeypatch, make, event):
    p = make()
    assert read(monkeypatch, p, [event("click 640 3")]) == "click 640 3"
    assert p.timing.truncated


@pytest.mark.parametrize("make, events, done", [
    (ollama, [chat("done"), chat(finish="stop")], False),
    (ollama, [chat("done")], True),
    (ollama, [chat("done"), chat(finish="stop"), {"choices": [], "usage": {"prompt_tokens": 3}}], True),
    (ollama, [chat("done") | {"error": None}, chat(finish="stop")], True),
    (gemini, [gem("done", "STOP")], False),
])  # fmt: skip
def test_a_stream_that_says_it_ended_is_whole(monkeypatch, make, events, done):
    p = make()
    assert read(monkeypatch, p, events, done) == "done"
    assert not p.timing.truncated


def test_a_piece_that_cannot_be_read_fails_the_reply(monkeypatch):
    """Skipping it would join the text around it into a command nobody wrote."""
    good = f"data: {json.dumps(chat('click 1'))}\n\ndata: {{broken\n\ndata: {json.dumps(chat('0 20'))}\n\n"
    reply = httpx.MockTransport(lambda _: httpx.Response(200, text=good, headers={"content-type": "text/event-stream"}))
    monkeypatch.setattr(_http, "client", lambda *_: httpx.AsyncClient(transport=reply))

    async def go():
        return "".join([t async for t in ollama().stream([Message("user", "x")])])

    with pytest.raises(_http.ProviderError):
        asyncio.run(go())


@pytest.mark.parametrize("sign", ["\u2028", "\u2029", "\x85", "\x1e"])
def test_an_unusual_line_sign_inside_the_text_does_not_break_the_reply(monkeypatch, sign):
    """OpenJarvis pull request 1495: splitting at every Unicode line sign cuts
    a piece of the reply in two, and both halves are lost."""
    p = ollama()
    events = [chat('type "a'), chat(f"b{sign}c"), chat('d"', "stop")]
    monkeypatch.setattr(json, "dumps", functools.partial(json.dumps, ensure_ascii=False))
    assert read(monkeypatch, p, events, done=True) == f'type "ab{sign}cd"'


def test_line_ends_split_between_pieces():
    async def go():
        async def body():
            for piece in (b"data: a\r", b"\n\r\ndata: b\n", b"\nda", b"ta: \xe2\x80", b"\xa8c\r"):
                yield piece

        return [line async for line in _http.stream_lines(httpx.Response(200, content=body()))]

    assert asyncio.run(go()) == ["data: a", "", "data: b", "", "data: \u2028c"]


def test_an_error_sent_as_a_good_answer_is_shown(monkeypatch):
    """OpenJarvis 970: status 200 with an error and no reply."""
    text = '{"error":\n{"message": "model not loaded", "sent": "Bearer abcdef0123456789"}}'
    reply = httpx.MockTransport(lambda _: httpx.Response(200, text=text, headers={"content-type": "application/json"}))
    monkeypatch.setattr(_http, "client", lambda *_: httpx.AsyncClient(transport=reply))

    async def go():
        return [t async for t in ollama().stream([Message("user", "x")])]

    with pytest.raises(ProviderError) as e:
        asyncio.run(go())
    assert "model not loaded" in str(e.value) and "abcdef0123" not in str(e.value)
