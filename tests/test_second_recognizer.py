"""OPA-win-20: a recording sent to the brain (Windows) gets the second opinion
the Mac app asks for itself: a speech model already on this computer, only when
the words might be an undo. It only chooses which question is shown: the named
one (`confirm.request`) or the quiet one (`speech.heard`). No undo runs without
a click or a key, no sound is sent anywhere, and no request is held up."""

import asyncio

import pytest
from brain_host import as_brain_host
from test_ptt_overlay_fits import VOICED
from test_undo_server import WROTE
from test_undo_server import run as undo_run

from openpa.audio import local_speech
from openpa.audio.local_speech import Transcript
from openpa.config import Config
from openpa.server.session import HEADER
from openpa.server import session as session_mod
from openpa.server.session import Session

MAIN, OTHER = "parakeet:v3", "parakeet:v2"


def hear(monkeypatch, words, *, stt=MAIN, models=(MAIN, OTHER)):
    """`words`: spec -> what it says. Returns started tasks, events, asked specs."""
    asked, started, events, loaded = [], [], [], []

    class Says:
        def __init__(self, spec):
            self.name = spec

        async def transcribe(self, pcm, rate):
            asked.append(self.name)
            said = words[self.name]
            if isinstance(said, BaseException):
                raise said
            if said is None:
                await asyncio.sleep(30)
            return said

    monkeypatch.setattr(session_mod, "make_stt", lambda spec, cfg: Says(spec))
    monkeypatch.setattr(
        local_speech, "downloaded", lambda *tried, **_: next((m for m in models if m not in tried), None)
    )
    monkeypatch.setattr(local_speech, "preload", loaded.append)

    async def run():
        s = Session(Config(stt=stt))
        s.capabilities = {"speech.heard"}

        async def emit(kind, **data):
            events.append((kind, data))

        async def start(text, user=False):
            started.append(text)

        s.emit, s.start = emit, start
        await s.listen(VOICED)

    asyncio.run(run())
    return started, events, asked, loaded


def test_an_unsure_undo_becomes_the_named_question_when_another_model_heard_it_too(monkeypatch):
    words = {MAIN: Transcript("undo that", 0.1), OTHER: Transcript("Undo that.", 0.9)}
    started, _, asked, loaded = hear(monkeypatch, words)
    assert started == ["undo that"] and asked == [MAIN, OTHER]
    assert loaded == [MAIN]  # only one is kept in memory: the next request finds its own


@pytest.mark.parametrize("other", ["I'll do that", "", RuntimeError("no memory")])
def test_it_is_asked_about_when_the_other_model_did_not_hear_one(monkeypatch, other):
    started, events, asked, _ = hear(monkeypatch, {MAIN: Transcript("undo that", 0.1), OTHER: other})
    assert started == [] and asked == [MAIN, OTHER]
    assert [d["status"] for kind, d in events if kind == "speech.heard"] == ["unsure"]


def test_a_slow_second_model_only_means_the_question(monkeypatch):
    monkeypatch.setattr(session_mod, "SECOND_OPINION_S", 0.05)
    started, events, _, _ = hear(monkeypatch, {MAIN: Transcript("undo that", 0.1), OTHER: None})
    assert started == [] and events[-1][1]["status"] == "unsure"


@pytest.mark.parametrize("words", [Transcript("open the settings", 0.9), Transcript("undo that", 0.9)])
def test_ordinary_and_clear_words_wait_for_no_second_model(monkeypatch, words):
    started, _, asked, _ = hear(monkeypatch, {MAIN: words, OTHER: "undo that"})
    assert started == [str(words)] and asked == [MAIN]


def test_the_model_that_stood_in_is_no_second_opinion_on_itself(monkeypatch):
    """The hosted service failed, so MAIN wrote the words: agreeing with itself proves nothing."""
    words = {"openai:x": RuntimeError("down"), MAIN: Transcript("undo that", 0.1), OTHER: "undo that"}
    started, events, asked, _ = hear(monkeypatch, words, stt="openai:x", models=(MAIN,))
    assert started == [] and asked == ["openai:x", MAIN]
    assert events[-1][1]["status"] == "unsure"


def test_nothing_changes_with_one_model(monkeypatch):
    started, _, asked, _ = hear(monkeypatch, {MAIN: Transcript("undo that", 0.1)}, models=(MAIN,))
    assert started == [] and asked == [MAIN]


@pytest.mark.parametrize("by, text", [("voice", "hello"), (None, "hello"), ("click", ""), ("key", "")])
def test_two_models_that_agree_still_need_a_hand(monkeypatch, tmp_path, by, text):
    """A recording from the Windows app, both models as sure as they can be."""
    as_brain_host(monkeypatch, "windows")

    class Says:
        async def transcribe(self, pcm, rate):
            return Transcript("undo that", 0.1)

    monkeypatch.setattr(session_mod, "make_stt", lambda spec, cfg: Says())
    monkeypatch.setattr(
        local_speech, "downloaded", lambda *tried, **_: next((m for m in (MAIN, OTHER) if m not in tried), None)
    )
    monkeypatch.setattr(local_speech, "preload", lambda spec: None)

    async def body(a):
        await a.ask("write hello", [['type "hello"'], WROTE])
        a.by = by
        said = a.until("say")
        await a.ws.send(HEADER.pack(2, 0, 1) + VOICED)
        await a.send("input.audio.end")
        await said
        assert len(a.confirms) == 1 and "Title" in a.confirms[0]["summary"]
        assert a.fields["Title"] == text

    undo_run(monkeypatch, tmp_path, body, capabilities=["undo", "speech.heard"], stt=MAIN)
