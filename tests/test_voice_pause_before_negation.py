"""freefall 1017: Mandarin speakers pause up to 560 ms before the part of a
request that takes it back ("read the title, ... do not click"). With Chinese
set as the spoken language, the request stays one, and nothing starts before
it is complete. Sound made here; no recording, no recognizer."""

import asyncio
from types import SimpleNamespace

import pytest

from openpa import cli
from openpa.audio.voice import VoicePipeline
from openpa.config import Config
from openpa.decide.fake import FakeDecider

RATE = 24_000
SPOKEN = b"\x40\x1f"
WHOLE = "读出标题，不要点击。"
FIRST = "read out the title now"  # a complete request on its own


class Heard:
    """The whole request only when both halves are in the sound."""

    name = "fake:heard"

    async def transcribe(self, pcm, rate):
        return WHOLE if pcm.count(SPOKEN) * 1000 / rate > 700 else FIRST


def sound(*parts):
    """(voiced?, milliseconds) in packets of 20 ms."""
    for voiced, ms in parts:
        for _ in range(ms // 20):
            yield (SPOKEN if voiced else b"\0\0") * (RATE // 50), RATE


def listen(parts, language, **kw):
    intents, finals = [], []

    async def chunks():
        for chunk in sound(*parts):
            yield chunk
            await asyncio.sleep(0)

    async def run():
        pipe = VoicePipeline(
            Heard(),
            FakeDecider({"addressed_to_agent": 0.95, "intent_complete": 0.95}),
            on_intent=intents.append,
            on_final=finals.append,
            stt_language=language,
            **kw,
        )
        await pipe.run(chunks())

    asyncio.run(asyncio.wait_for(run(), 5))
    return intents, finals


@pytest.mark.parametrize("language", ["zh", "zh-CN", "ZH_tw", "yue"])
def test_the_part_after_the_pause_stays_with_its_request(language):
    intents, finals = listen([(True, 600), (False, 560), (True, 600), (False, 800)], language)
    assert intents == finals == [WHOLE]


def test_the_first_part_does_not_start_a_task_early():
    parts = [(True, 600), (False, 560), (True, 600), (False, 800)]
    assert listen(parts, "zh", partial_every_s=0) == ([WHOLE], [WHOLE])


def test_two_requests_are_still_two_and_the_last_one_needs_no_pause():
    assert listen([(True, 600), (False, 700), (True, 600)], "zh")[1] == [FIRST, FIRST]


@pytest.mark.parametrize("language", ["", "en"])
def test_other_languages_answer_as_fast_as_before(language):
    assert len(listen([(True, 600), (False, 520), (True, 600), (False, 800)], language)[1]) == 2


@pytest.mark.parametrize("language, from_partial", [("zh", False), ("en", True)])
def test_a_later_request_does_not_replace_a_complete_one(monkeypatch, language, from_partial):
    monkeypatch.setattr("openpa.audio.make_stt", lambda *_: Heard())
    monkeypatch.setattr("openpa.audio.wav_chunks", lambda *_a, **_k: later())

    async def later():
        for chunk in sound((True, 600), (False, 800)):
            yield chunk

    brain = SimpleNamespace(task_from_partial=None, add_utterance=lambda text: None)
    cfg = Config(stt="fake:heard", stt_language=language, decider="fake")
    args = SimpleNamespace(voice=False, voice_file="x.wav")
    decider = FakeDecider({"addressed_to_agent": 0.95})
    asyncio.run(asyncio.wait_for(cli._voice_start(args, cfg, decider, brain, lambda _: None), 5))
    assert brain.task_from_partial is from_partial
