"""What push to talk does with what it heard: control phrases, sentences cut
short, and transcripts the recognizer was not sure of. No audio, no model."""

import asyncio
import math

import pytest

from openpa.audio.heard import Control, UNSURE, clipped, control, judge, unfinished
from openpa.config import Config
from openpa.server.session import Session

RATE = 24_000


def tone(seconds: float, level: float) -> bytes:
    n = int(RATE * seconds)
    return b"".join(
        int(level * 32767 * math.sin(2 * math.pi * 220 * i / RATE)).to_bytes(2, "little", signed=True) for i in range(n)
    )


@pytest.mark.parametrize(
    "heard, meant",
    [
        ("Undo that.", "undo that"),
        ("And do.", "undo"),
        ("Ando.", "undo"),
        ("Undue that", "undo that"),
        ("And do the last one.", "undo the last one"),
        ("Undo everything", "undo everything"),
        ("Pancil", "cancel"),
        ("Cabsol that.", "cancel that"),
        ("Show receive", "show receipt"),
    ],
)
def test_a_sound_alike_that_means_nothing_else_is_the_control_phrase(heard, meant):
    found = control(heard)
    assert found is not None and found.sure and found.text == meant


@pytest.mark.parametrize(
    "heard",
    [
        "I'll do that.",
        "Don't do that.",
        "I do it.",
        "I'll do everything",
        "I knew it.",
        "I do",
        "I'll do it the last one",
    ],
)
def test_ordinary_english_that_sounds_like_undo_is_only_asked_about(heard):
    found = control(heard)
    assert found is not None and not found.sure and found.text.startswith("undo")


@pytest.mark.parametrize(
    "said",
    [
        "Open Safari",
        "Do the dishes list in Notes",
        "Undo the bold in this paragraph",
        "Cancel my subscription",
        "Pencil in a meeting",
        "Show receipts from Amazon",
        "And do it in Notes",
        "What do I do",
        "Unto dust",
        "",
    ],
)
def test_a_longer_request_is_never_taken_for_a_control_phrase(said):
    assert control(said) is None


def test_a_likely_cancel_stops_a_running_task_and_is_asked_about_otherwise():
    assert control("Don't do that.", busy=True) == Control("cancel", True)
    assert control("Capsule.", busy=True).sure
    assert not control("Capsule.", busy=False).sure


@pytest.mark.parametrize(
    "text", ["Send an email to", "Open the", "Create a folder called", "Remind me at 4 and", "Type hello..."]
)
def test_a_sentence_that_cannot_end_there_is_cut_short(text):
    assert unfinished(text) and judge(text, 0.99) == "cut"


@pytest.mark.parametrize(
    "text", ["Turn it on", "Log in", "Who is this from?", "Who is this for", "Open Safari", "Undo", "Scroll down"]
)
def test_a_whole_request_is_not_cut_short(text):
    assert not unfinished(text) and judge(text, 0.99) == "run"


def test_an_unsure_transcript_is_asked_about_but_a_stop_never_is():
    assert judge("Send it to Bob", UNSURE - 0.01) == "unsure"
    assert judge("Send it to Bob", UNSURE) == "run"
    assert judge("Send it to Bob", None) == "run"  # an engine that does not say
    assert judge("Stop.", 0.01, cut_off=True) == "run"
    for sound in ("I", "Oh.", "Uh"):  # what is left of a short command
        assert judge(sound, 0.9) == "unsure"


def test_clipped_is_a_voice_still_loud_at_the_release():
    assert clipped(tone(0.6, 0.3), RATE)
    assert not clipped(tone(0.6, 0.3) + tone(0.09, 0.02), RATE)
    assert not clipped(b"\0\0" * RATE, RATE)
    assert not clipped(tone(0.1, 0.3), RATE)  # too short to say


def play(events_in, *, caps=("speech.heard",), prepare=None):
    """Runs client events through a session; returns (started, emitted, session)."""

    async def run():
        s = Session(Config(stt="system"))
        s.capabilities = set(caps)
        started, emitted = [], []

        async def emit(kind, **data):
            emitted.append((kind, data))

        async def start(text, user=False):
            started.append(text)
            s.current = len(started)

        s.emit, s.start = emit, start
        stops = []

        async def stop(*a, **k):
            stops.append(s.current)

        s.stop = stop
        if prepare:
            prepare(s)
        import json

        for data in events_in:
            await s.receive(json.dumps({"type": "input.text.append", "data": data}))
            if prepare:
                prepare(s)
        return started, emitted, stops, s

    return asyncio.run(run())


def test_a_sure_transcript_is_shown_and_runs():
    started, emitted, _, s = play(
        [{"text": "Open Safari", "spoken": True, "confidence": 0.9, "pointer": {"x": 3, "y": 4}}]
    )
    assert started == ["Open Safari"]
    assert emitted == [("speech.heard", {"text": "Open Safari", "status": "run"})]
    assert s.request_pointer is not None


@pytest.mark.parametrize(
    "data, status",
    [
        ({"text": "Delete the reports", "confidence": 0.2}, "unsure"),
        ({"text": "Delete the", "confidence": 0.9}, "cut"),
        ({"text": "Delete the rep", "confidence": 0.9, "clipped": True}, "cut"),
        ({"text": "I'll do that", "confidence": 0.9}, "unsure"),
    ],
)
def test_nothing_runs_for_an_unsure_or_cut_short_transcript(data, status):
    started, emitted, _, _ = play([{**data, "spoken": True}])
    assert started == []
    assert [(k, d["status"]) for k, d in emitted] == [("speech.heard", status)]


@pytest.mark.parametrize("text", ["", "   ", "[BLANK_AUDIO]", "(coughs)", "..."])
def test_an_empty_result_never_runs(text):
    started, emitted, _, _ = play([{"text": text, "spoken": True, "confidence": 1}])
    assert started == [] and emitted == [("error", {"code": "audio", "message": "No speech heard"})]


def test_a_client_that_cannot_show_the_words_is_told_to_say_it_again():
    started, emitted, _, _ = play([{"text": "Open the", "spoken": True}], caps=())
    assert started == [] and emitted[0][0] == "error" and len(emitted[0][1]["message"]) <= 40


class Running:
    def __init__(self, done=False):
        self._done = done

    def done(self):
        return self._done


def test_a_correction_stops_the_task_the_wrong_words_started_and_runs_once():
    def running(s):
        s.job = Running()

    started, _, stops, _ = play(
        [{"text": "Open Sopari", "spoken": True}, {"text": "Open Safari", "corrects": True}], prepare=running
    )
    assert started == ["Open Sopari", "Open Safari"] and stops == [1]


def test_a_correction_never_stops_a_task_it_did_not_start():
    def other(s):
        s.job, s.current = Running(), 7

    started, _, stops, _ = play([{"text": "Open Safari", "corrects": True}], prepare=other)
    assert started == ["Open Safari"] and stops == []


@pytest.mark.parametrize(
    "bad",
    [
        {"spoken": True, "confidence": 2},
        {"spoken": True, "confidence": True},
        {"spoken": True, "clipped": "yes"},
        {"spoken": True, "corrects": True},
    ],
)
def test_bad_speech_fields_are_refused(bad):
    with pytest.raises(ValueError):
        play([{"text": "x", **bad}])
