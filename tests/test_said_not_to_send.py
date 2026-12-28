"""A request that says not to send never sends (OPA-ai-79), and one line is not
asked about without end (OPA-ai-78)."""

import asyncio

import brain_host
import pytest

from openpa.brain.loop import NAMES_SEND, NOT_TO_SEND, REPLY_ASK_LIMIT, SAME_ASK_LIMIT
from test_repeat_sends import _brain, _returns


def says_no(text):
    return bool(NOT_TO_SEND.search(text)) and not NAMES_SEND.search(NOT_TO_SEND.sub(" ", text))


@pytest.mark.parametrize(
    "text",
    [
        "Write to Ben that Friday works, but do not send it",
        "Draft a reply. Don’t send!",
        "reply to Ana without sending",
        "Fill in the form but don't submit it",
        "Schreib Ben, aber nicht senden",
    ],
)
def test_the_request_says_not_to_send(text):
    assert says_no(text)


@pytest.mark.parametrize(
    "text",
    [
        "Send it to Ben",
        "Don't forget to send it",
        "Do not wait, send it now",
        "Don't send it to Ben, send it to Ana",
        "Don't send it until you have added the file",
        "Write to Ben",
        "Write that we never send spam and send it",
    ],
)
def test_these_ask_as_before(text):
    assert not says_no(text)


@pytest.fixture
def mac(monkeypatch):
    brain_host.as_brain_host(monkeypatch, "macos")


def test_return_in_a_chat_is_not_sent_nor_asked_about(mac):
    script = ['type "Hi Sam"\npress return\n', 'say "It is ready."\ndone "written"\n']
    brain, backend, asked, _ = _brain(script, confirmations=True, answers=[True] * 9)
    asyncio.run(brain.run("Write Hi Sam in WhatsApp to Sam but do not send it"))
    assert not [line for line, _ in asked if "return" in line]
    assert _returns(backend) == 0


def test_the_same_request_without_the_no_is_sent(mac):
    script = ['type "Hi Sam"\npress return\n', 'done "sent"\n']
    brain, backend, _, _ = _brain(script, confirmations=True, answers=[True] * 9)
    asyncio.run(brain.run("Send Hi Sam to Sam in WhatsApp"))
    assert _returns(backend) == 1


def test_the_same_question_is_asked_three_times_at_most_in_one_reply(mac):
    lines = "press cmd+shift+delete\n" * 40 + "press tab\n"
    brain, backend, asked, _ = _brain([lines, 'say "stuck"\n'], confirmations=True, answers=[True] * 99, max_turns=2)
    asyncio.run(brain.run("empty it"))
    assert len(asked) == SAME_ASK_LIMIT, asked[:5]
    assert not [e for e in backend.posted if e.kind == "key_down" and e.key == "tab"]
    assert "again and again" in brain.provider.calls[1]["messages"][1].content


GUESSED = "".join(
    f"press {c}\n" for c in ("cmd+shift+d", "cmd+w", "cmd+shift+w", "cmd+q", "cmd+alt+w", "cmd+delete") * 4
)


def test_guessed_shortcuts_are_not_asked_about_without_end(mac):
    """OPA-ai-82: 46 questions in one run, each for another shortcut."""
    brain, _, asked, ks = _brain([GUESSED] * 5, confirmations=True, answers=[True] * 99, max_turns=5)
    asyncio.run(brain.run("Turn on dark mode"))
    assert len(asked) == 2 * REPLY_ASK_LIMIT, len(asked)
    assert "yes to 6 shortcuts" in brain.provider.calls[1]["messages"][1].content
    assert "too many questions" in str(ks.reason)


def test_a_message_to_many_people_is_still_sent(mac):
    names = ["Ana", "Ben", "Cem", "Dia", "Eli", "Fay", "Gus", "Hal"]
    script = ["".join(f'type "Hi {n}"\npress return\n' for n in names), 'done "sent"\n']
    brain, backend, _, _ = _brain(script, confirmations=True, answers=[True] * 99)
    asyncio.run(brain.run("Send Hi to my eight friends"))
    assert _returns(backend) == len(names)
