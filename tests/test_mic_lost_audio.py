"""freefall 3272 (test from Freefall PR 2852): words before and after lost microphone
audio must not become one request."""

import asyncio
import sys
from types import SimpleNamespace

import pytest

from openpa.audio import mic_chunks

RATE = 16_000


@pytest.mark.parametrize("cause", ["input overrun", "catch up"])
def test_microphone_does_not_yield_discontinuous_or_stale_audio(monkeypatch, cause):
    from openpa.audio import sources

    stream = {}

    class FakeStream:
        def __init__(self, *, callback, **_):
            self.callback = callback
            stream["active"] = self

        def __enter__(self):
            self.send()

        def __exit__(self, *_):
            stream["closed"] = True

        def send(self, overflow=False):
            self.callback(b"\x00\x20", 1, None, SimpleNamespace(input_overflow=overflow))

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(RawInputStream=FakeStream))
    monkeypatch.setattr(sources, "MAX_MIC_BACKLOG_MS", 30, raising=False)

    async def run():
        microphone = mic_chunks()
        try:
            assert await anext(microphone) == (b"\x00\x20", RATE)
            stream["active"].send()
            stream["active"].send(overflow=(cause == "input overrun"))
            await asyncio.sleep(0)  # let both callbacks reach the event loop
            with pytest.raises(RuntimeError, match=cause):
                await anext(microphone)
        finally:
            await microphone.aclose()

    asyncio.run(run())
    assert stream["closed"]
