"""freefall 3290: over MCP the only thing openpa_decide has is the picture. The
offline checker reads text only, so it answered every question with its first
option, whatever was on the screen."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from openpa.config import Config
from openpa.decide.fake import FakeDecider
from openpa.server.session import HEADER, Session
from openpa.types import Frame
from test_server import frame

QUESTIONS = [dict(name="colour", kind="choice", instructions="Which colour?", options=["black", "white"])]


def session(decider):
    s = Session(Config(provider="fake", decider=decider, stt="fake:x"), ws=object())
    s.emit = AsyncMock()
    s.ring.push(Frame(frame(color="white")[HEADER.size :], 128, 96, s.clock.now()))
    return s


@pytest.mark.parametrize("decider", ["local", "heuristic", "none"])
def test_a_checker_that_sees_no_picture_says_so(decider):
    with pytest.raises(ValueError, match="openpa_observe"):
        asyncio.run(session(decider).call("decide", questions=QUESTIONS))


def test_it_says_so_before_it_opens_the_screen(monkeypatch):
    monkeypatch.setattr("openpa.capture.backends.make_backend", lambda *a, **k: pytest.fail("opened the screen"))
    s = Session(Config(decider="local"))
    with pytest.raises(ValueError, match="openpa_observe"):
        asyncio.run(s.call("decide", questions=QUESTIONS))


def test_a_checker_that_sees_pictures_still_answers(monkeypatch):
    monkeypatch.setattr("openpa.server.session.get_decider", lambda *a: FakeDecider({"colour": "white"}))
    assert asyncio.run(session("fake").call("decide", questions=QUESTIONS))[0]["choice"] == "white"
