"""What push to talk does with what it heard: control phrases, sentences cut
short, and transcripts the recognizer was not sure of. No audio, no model."""

import asyncio
import math

import pytest

from openpa.audio.heard import Control, UNSURE, clipped, control, judge, likely_command, unfinished
from openpa.config import Config
from openpa.server.session import Session
from openpa.undo import phrases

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
        ("Ando.", "undo"),
        ("Undue that", "undo that"),
        ("Done do the last one.", "undo the last one"),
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
        "And do that.",
        "Until that.",
        "And do.",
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


@pytest.mark.parametrize("said", ["Do it", "Do that", "Don't do that", "Do everything", "Do the last one"])
def test_an_ordinary_request_is_a_question_only_just_after_a_task(said):
    assert control(said) is None
    found = control(said, just_done=True)
    assert found is not None and not found.sure and found.text.startswith("undo")


@pytest.mark.parametrize(
    "heard, also, meant, sure",
    [
        ("Undo that", ["Undo that."], "undo that", True),
        ("Undo that", ["I'll do that."], "undo that", False),  # only the one told to expect it
        ("I'll do that", ["Undo that."], "undo that", True),
        ("Undo that", ["And do that."], "undo that", False),  # said: "and do that"
        ("Undo that", ["Until that."], "undo that", False),
        ("And do that", ["Undo that."], "undo that", False),
        ("Undo it", ["Undo everything."], "undo it", False),  # one step or all of them
        ("I'll do it", ["Undo everything."], "undo everything", False),
        ("Send that", ["Undo that."], "undo that", False),  # nothing like an undo by itself
    ],
)
def test_two_recognizers_have_to_agree_before_an_undo_runs(heard, also, meant, sure):
    assert control(heard, also=also) == Control(meant, sure)


def test_any_recognizer_that_hears_stop_stops_a_running_task():
    assert control("Top", busy=True, also=["Stop."]) == Control("cancel", True)
    assert control("Top", also=["Stop."]) is None


@pytest.mark.parametrize(
    "said, meant",
    [
        ("Deshaz eso.", "undo that"),
        ("Deshaz todo", "undo everything"),
        ("Rückgängig", "undo that"),
        ("Mach das letzte rückgängig.", "undo the last one"),
        ("Annule tout.", "undo everything"),
        ("Annulla l\u2019ultima azione.", "undo the last one"),
        ("Desfaça isso.", "undo that"),
        ("Maak dat ongedaan.", "undo that"),
    ],
)
def test_undo_in_other_languages(said, meant):
    assert control(said) == Control(meant, True)


def test_a_misheard_undo_in_another_language_is_asked_about():
    assert control("Desaz todo.") == Control("undo everything", False)
    assert control("Fa\u00e7a isso.") is None  # "do that"
    assert control("Fa\u00e7a isso.", just_done=True) == Control("undo that", False)


def test_cancel_that_in_french_stops_a_running_task_and_is_an_undo_after_it():
    assert control("Annule \u00e7a", busy=True) == Control("cancel", True)
    assert control("Annule \u00e7a") == Control("undo that", True)


@pytest.mark.parametrize(
    "text",
    [
        "Open",
        "Search for",
        "Send a message",
        "Move the file report",
        "Rename the file",
        "Remind me at 4:30",
        "Remind me at 4:30 to call",
        "Set a timer for 20",
        "Delete the third",
        "Play the next",
        "Turn on dark",
        "Turn the volume",
        "Open the settings and turn off",
        "Reply that I will",
        "Write an email to Michael about",
        "Open PA",
        "Abre la carpeta de",
        "Mueve el informe.",
        "Envoie un message",
        "Stell einen Timer auf",
        "Sposta il rapporto",
        "Envie uma mensagem para",
        "Stuur een bericht naar",
    ],
)
def test_a_command_without_its_object_place_or_content_is_asked_about(text):
    assert judge(text, 0.9) == "cut"


@pytest.mark.parametrize(
    "text",
    [
        "Move the file report to the desktop",
        "Rename the file to budget",
        "Remind me to call Priya",
        "Set a timer for 25 minutes",
        "Set an alarm for 7am",
        "Turn the volume down",
        "Turn on dark mode",
        "Play the next song",
        "Send a message to Ashok",
        "Close this",
        "What time is it",
        "Tell me who they are",
        "Abre la carpeta de descargas",
        "Schick eine Nachricht an Karl",
        "D\u00e9place le rapport sur le bureau",
        "Zoek vluchten naar Madrid",
    ],
)
def test_a_complete_command_runs(text):
    assert judge(text, 0.9) == "run"


def test_the_other_recognizer_can_show_that_a_sentence_was_cut():
    assert judge("Share this document", 0.9, also=["Share this document with."]) == "cut"
    assert judge("Share this document", 0.9, also=["Share the document."]) == "run"
    assert judge("Stop", 0.9, also=["Stop the"]) == "run"


def test_a_language_without_checks_is_asked_about_sooner():
    assert judge("\u041e\u0442\u043a\u0440\u043e\u0439 \u043f\u0430\u043f\u043a\u0443", 0.5) == "unsure"
    assert judge("Otw\u00f3rz folder", 0.5, language="pl") == "unsure"
    assert judge("Open the folder", 0.5) == "run"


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


@pytest.mark.parametrize(
    "text, status",
    [
        ("Hello", "unsure"),
        ("Good morning team.", "unsure"),
        ("Hi Ana", "unsure"),
        ("Goedemorgen allemaal", "unsure"),
        ("नमस्ते", "unsure"),
        ("வணக்கம்", "unsure"),
        ("Type good morning team", "run"),
        ("Hello, open my notes", "run"),
        ("Say hello to Ana in Messages", "run"),
        ("Hey Open PA, scroll down", "run"),
        ("Hey stop", "run"),
        ("High contrast on", "run"),
    ],
)
def test_a_greeting_alone_asks_for_nothing(text, status):
    assert judge(text, 0.95) == status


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


def test_an_unclear_undo_is_a_question_with_what_was_heard():
    started, emitted, _, _ = play([{"text": "I'll do that", "spoken": True, "confidence": 0.9}])
    assert started == []
    assert emitted == [("speech.heard", {"text": "undo that", "status": "unsure", "heard": "I'll do that"})]


@pytest.mark.parametrize(
    "said, also, meant",
    [
        ("Tight Good morning team.", [], "type Good morning team."),
        ("Please tight hello world", [], "type hello world"),
        ("Taxi tomorrow", ["Type see tomorrow."], "Type see tomorrow."),
        ("Next time", [], "next tab"),
        ("Please return", [], "press return"),
        ("Presenter", [], "press enter"),
        ("Press game", ["Press escape."], "Press escape."),
    ],
)
def test_words_that_only_sound_like_a_command_are_a_question(said, also, meant):
    started, emitted, _, _ = play([{"text": said, "spoken": True, "confidence": 0.9, "alternatives": also}])
    assert started == []
    assert emitted == [("speech.heard", {"text": meant, "status": "unsure", "heard": said})]


@pytest.mark.parametrize(
    "said",
    [
        "Tie the two files together",
        "Please return the book",
        "Tight deadline on Friday",
        "Todd is late today",
        "Like this post",
    ]
    + ["Next time remind me", "Tidy up my desktop", "Hi good morning team", "Write hello world"],
)
def test_a_request_that_starts_like_a_command_stays_a_request(said):
    assert likely_command(said) is None
    assert play([{"text": said, "spoken": True, "confidence": 0.9}])[0] == [said]


def test_words_to_type_must_be_heard_more_surely():
    row = {"text": "Type pillow world", "spoken": True}
    assert play([{**row, "confidence": 0.48}])[0] == []
    assert play([{**row, "confidence": 0.52}])[0] == ["Type pillow world"]
    assert play([{**row, "text": "Scroll down", "confidence": 0.48}])[0] == ["Scroll down"]


def test_the_other_recognizer_makes_an_undo_sure():
    started, _, _, _ = play([{"text": "I'll do that", "spoken": True, "alternatives": ["Undo that."]}])
    assert started == ["undo that"]


def test_do_that_is_an_undo_question_only_just_after_a_task():
    def finished(s):
        if not s.tasks.list():
            s.tasks.done(s.tasks.add("Open Notes").id)

    assert play([{"text": "Do that", "spoken": True}])[0] == ["Do that"]
    started, emitted, _, _ = play([{"text": "Do that", "spoken": True}], prepare=finished)
    assert started == [] and emitted[0][1]["text"] == "undo that"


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
        {"spoken": True, "alternatives": "undo"},
        {"spoken": True, "alternatives": ["a"] * 5},
    ],
)
def test_bad_speech_fields_are_refused(bad):
    with pytest.raises(ValueError):
        play([{"text": "x", **bad}])


@pytest.mark.parametrize(
    "heard",
    ["Roll back the last task.", "Rollback the last task", "Rolled back my last task", "reverse the last task"]
    + ["Undo the last task", "Undo my last task"],
)
def test_the_clear_phrases_undo_the_last_task(heard):
    assert control(heard) == Control("undo the last task", True)
    assert phrases.match("undo the last task").what == "task"
    assert heard.startswith("Rolled") or phrases.match(heard).what == "task"


@pytest.mark.parametrize(
    "heard", ["Roll back to the last test.", "Roll back a last task", "Roll back", "Reverse the last"]
)
def test_a_near_miss_of_a_clear_phrase_is_asked_about(heard):
    assert control(heard) == Control("undo the last task", False)


def test_one_step_or_the_whole_task_is_asked_when_the_recognizers_differ():
    assert control("Undo it", also=["Roll back the last task."]) == Control("undo it", False)
    assert control("Roll back the last task", also=["Undo that."]) == Control("undo the last task", False)
    assert control("Roll back the last task", also=["Where is the last task?"]) == Control("undo the last task", False)


@pytest.mark.parametrize(
    "said",
    ["Take it back to the store", "Take it back", "Put everything back", "Roll that back", "Roll that bag"]
    + ["Reverse the last two rows", "Reverse the list", "Roll back the date to Monday", "Do the last task"]
    + ["Open the last task", "Where is the last task", "Roll back the last task in Jira"],
)
def test_words_that_only_look_like_the_clear_phrases_do_not_undo(said):
    assert control(said) is None and phrases.match(said) is None


@pytest.mark.parametrize("also", [(), ("And do that.",), ("Undo that.",)])
def test_and_do_that_never_undoes_by_itself(also):
    """People say it, so whatever the app reports, just after a task it is a question."""
    found = control("And do that.", also=also, just_done=True)
    assert found is not None and not found.sure and found.text == "undo that"


# What dictation, told to expect our phrases, and a second recognizer, told
# nothing, wrote for these sentences (benchmarks/speech, dev set).
@pytest.mark.parametrize(
    "said, other",
    [
        ("roll back the last task", "Roll back the last update of the app."),
        ("reverse the last task", "Rehearse the last task."),
        ("undo that", "Untie that."),
    ],
)
def test_the_expected_phrase_alone_is_not_enough(said, other):
    found = control(said, also=[other], just_done=True)
    assert found is not None and not found.sure
    assert control(said, also=[said.capitalize() + "."], just_done=True).sure
    started, emitted, _, _ = play([{"text": said, "spoken": True, "confidence": 1.0, "alternatives": [other]}])
    assert not started and emitted == [("speech.heard", {"text": found.text, "status": "unsure", "heard": other})]
