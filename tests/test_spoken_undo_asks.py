"""A spoken undo never changes anything by itself. Speech to text writes
"roll back the last task" for "roll back the last update", so the user is
always shown what it would undo and has to agree. Typed words and the undo
shortcut's yes are not heard, so they do not ask again."""

import re
from pathlib import Path

import pytest

from brain_host import as_brain_host
from test_undo_server import WROTE, run

from openpa.audio.heard import control, judge
from openpa.undo import phrases

SWIFT = Path(__file__).parents[1] / "app/Sources/OpenPAClient/Dictation.swift"
HINTS = re.findall(r'"([^"]+)"', re.search(r"static let expected = \[(.*?)\]", SWIFT.read_text(), re.S)[1])
UNDO = [
    "undo", "undo that", "undo it", "undo this", "undo the last one", "undo everything", "undo all of it",
    "undo the last task", "undo my last task", "roll back the last task", "rollback my last task",
    "reverse the last task", "reverse my last task", "undo the whole task", "deshacer", "deshaz todo",
]  # fmt: skip


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


async def say(a, text, also=None):
    """As sure as speech can be: every recognizer wrote exactly this."""
    more = {} if also is None else {"alternatives": also}
    await a.send("input.text.append", text=text, spoken=True, confidence=1.0, **more)


@pytest.mark.parametrize("words", UNDO)
@pytest.mark.parametrize("both", [True, False])
def test_no_means_nothing_happens(monkeypatch, tmp_path, words, both):
    async def body(a):
        await a.ask("write hello", [['type "hello"'], WROTE])
        a.yes = False
        said = a.until("say")
        await say(a, words, [words, words] if both else None)
        assert (await said)["text"] == "Nothing was undone."
        assert len(a.confirms) == 1 and "Title" in a.confirms[0]["summary"]
        assert a.fields["Title"] == "hello" and not a.restores and not a.kinds("undo.report")

    run(monkeypatch, tmp_path, body, capabilities=["undo", "speech.heard"])


def test_yes_undoes_what_was_shown(monkeypatch, tmp_path):
    async def body(a):
        await a.ask("write hello", [['type "hello"'], WROTE])
        said = a.until("say")
        await say(a, "roll back the last task", ["Roll back the last task."])
        await said
        assert len(a.confirms) == 1 and a.fields["Title"] == ""

    run(monkeypatch, tmp_path, body, capabilities=["undo", "speech.heard"])


@pytest.mark.parametrize("corrects", [False, True])
def test_typed_or_confirmed_words_do_not_ask(monkeypatch, tmp_path, corrects):
    async def body(a):
        await a.ask("write hello", [['type "hello"'], WROTE])
        said = a.until("say")
        await a.send("input.text.append", text="undo that", **({"corrects": True} if corrects else {}))
        await said
        assert not a.confirms and a.fields["Title"] == ""

    run(monkeypatch, tmp_path, body, capabilities=["undo", "speech.heard"])


def test_the_apps_own_undo_asks_too(monkeypatch, tmp_path):
    async def body(a):
        a.yes = False
        await a.state("Safari")
        asked = a.until("confirm.request")
        await say(a, "undo in this app")
        await a.look()
        await asked
        assert len(a.confirms) == 1 and not a.lines()

    run(
        monkeypatch,
        tmp_path,
        body,
        capabilities=["undo", "speech.heard"],
        displays=[dict(id=7, width_pt=128, height_pt=96, scale=1, origin=[0, 0])],
    )


@pytest.mark.parametrize("hint", HINTS)
def test_a_phrase_we_tell_dictation_to_expect_can_not_do_harm(hint):
    """It may be written for something else, so each can only stop, show, or
    ask for an undo; none may be a request."""
    assert len(HINTS) > 5
    found = control(hint, just_done=True)
    if hint == "Open PA":  # the name alone: nothing to do yet
        assert found is None and judge(hint) == "cut"
        return
    assert found is not None or hint.startswith("stop")
    text = found.text if found else hint
    said = phrases.match(text)
    assert (
        text in ("cancel", "cancel that")
        or text.startswith("stop")
        or (said and said.what in ("last", "task", "receipt"))
    )
