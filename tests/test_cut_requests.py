"""A request whose keys were let go too early and that still looks whole
("Close all the tabs" | "except this one"). It may run, but nothing it does
that can't be undone may happen without a question. Through the real server,
the safety gate and the undo rules; the words are what the recognizers wrote
in benchmarks/speech (dev and test sets, cut requests that run)."""

import asyncio

import pytest

from brain_host import as_brain_host
from test_undo_server import WROTE, run, ui
from undo_fake_app import App

from openpa.undo import journal as j

CUT = [
    "Close all the tabs", "Close all the tabs except", "Delete the old screen", "Delete the third pair", "Create a folder",
    "Move the file report to the desk", "Rename the file to budget", "Reply that I will be 10 minutes", "Remove the left",
    "Send a message to Ash", "Write an email to Michael", "Forward this email to the account", "Share this document",
    "Tell Maria that the meeting moved", "Wake me up at seven", "Make it", "Mute", "Launch", "Print two copies",
]  # fmt: skip
# What an AI could write for any of them: each can't be put back.
WORST = {
    "send": ("Send", "click 30 30"),
    "delete": ("Delete", "click 30 30"),
    "unknown button": ("Go", "click 30 30"),
    "close": ("Go", "press cmd+w"),
    "return": ("Go", "press return"),
    "drag": ("Go", "drag 10 10 60 60"),
    "type and send": ("Go", 'type "hello\\n"'),
}


MAC = dict(
    capabilities=["undo", "speech.heard"], displays=[dict(id=7, width_pt=128, height_pt=96, scale=1, origin=[0, 0])]
)


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


async def spoken(a: App, text: str) -> None:
    ended = [a.until(k, 8) for k in ("receipt.show", "error", "confirm.request")]
    await a.send(
        "input.text.append", text=text, spoken=True, confidence=0.9, alternatives=[], pointer={"x": 30, "y": 30}
    )
    await a.look()
    done, waiting = await asyncio.wait(ended, return_when=asyncio.FIRST_COMPLETED)
    for w in waiting:
        w.cancel()
    for _ in range(800):
        await asyncio.sleep(0.01)
        if not a.s.turn_busy():
            return
    raise AssertionError(f"{text} never ended")


def unasked(a: App) -> list:
    """What ran, can't be put back, and was not agreed to."""
    return [r for r in ui(a) if r.state != j.FAILED and r.klass != j.UNDOABLE and not r.data.get("approved")]


@pytest.mark.parametrize("worst", WORST)
def test_a_planned_step_that_cant_be_undone_always_asks(monkeypatch, tmp_path, worst):
    async def body(a):
        a.yes = False
        label, line = WORST[worst]
        for n, text in enumerate(CUT):
            a.button = {"role": "AXButton", "label": label}
            await a.state("Notes")
            a.plan([[line], WROTE])
            await spoken(a, text)
            assert len(a.confirms) == n + 1, text
        assert not a.lines() and not unasked(a)

    run(monkeypatch, tmp_path, body, **MAC)


# These run without AI, as the user's exact words. Each is also how a longer
# request begins: "Type hello | to Maria", "Click | the blue one", "Open Mail | and ...".
@pytest.mark.parametrize(
    "text", ["Type hello", "Click", "Double click", "Press command s", "Press delete", "Open Mail"]
)
def test_a_spoken_command_that_cant_be_undone_asks_too(monkeypatch, tmp_path, text):
    async def body(a):
        a.yes = False
        a.button = {"role": "AXButton", "label": "Go"}
        a.facts = {"rich": True}  # the old text can't be read
        real = a.read
        a.read = lambda d: {
            **(r := real(d)),
            "facts": {**r["facts"], "was_running": None},
            "restorable": False,
            "before": None,
        }
        await a.state("Notes")
        await spoken(a, text)
        assert len(a.confirms) == 1 and not a.lines() and not unasked(a)

    run(monkeypatch, tmp_path, body, **MAC)


@pytest.mark.parametrize("text", ["Scroll down", "Open Music", "Next tab", "Type hello"])
def test_a_spoken_command_that_can_be_undone_or_changes_nothing_just_runs(monkeypatch, tmp_path, text):
    async def body(a):
        await a.state("Notes")
        await spoken(a, text)
        assert not a.confirms and len(a.lines()) == 1

    run(monkeypatch, tmp_path, body, **MAC)


def test_the_same_command_typed_does_not_ask(monkeypatch, tmp_path):
    """Nothing typed is cut short."""

    async def body(a):
        a.facts = {"rich": True}
        await a.state("Notes")
        await a.ask("type hello")
        assert not a.confirms and len(a.lines()) == 1

    run(monkeypatch, tmp_path, body, **MAC)
