"""freefall 2524 and 3241: the words Live shows. Scripted Realtime events
through the real adapter and LiveAgent; no microphone, network or model."""

import asyncio
import json
from unittest.mock import AsyncMock

from openpa.config import Config
from openpa.live.agent import LiveAgent
from openpa.live.openai import OpenAIRealtimeBackend
from openpa.server.session import Session

IN = "conversation.item.input_audio_transcription."


def start(item):
    return {"type": "input_audio_buffer.speech_started", "item_id": item}


def part(item, text):
    return {"type": IN + "delta", "item_id": item, "delta": text}


def whole(item, text):
    return {"type": IN + "completed", "item_id": item, "transcript": text}


def shown(messages, role="user"):
    """(text, final) of each caption the app gets for these provider events."""

    async def run():
        s = Session(Config(provider="fake:scripted", decider="local", grounder=""), ws=AsyncMock())
        backend = OpenAIRealtimeBackend("m", api_key="test")
        left = iter(messages)

        class Socket:
            async def recv(self):
                return json.dumps(next(left))

        backend._ws = Socket()
        agent = LiveAgent(s, backend, None, None)
        events = backend.events()
        try:
            while True:
                await agent._on_event(await events.__anext__())
        except (StopIteration, RuntimeError, StopAsyncIteration):
            pass
        finally:
            await s.close()
        return [json.loads(c.args[0]) for c in s.ws.send.await_args_list]

    return [
        (e["data"]["text"], e["data"]["final"])
        for e in asyncio.run(run())
        if e["type"] == "live.transcript" and e["data"]["role"] == role
    ]


def test_late_words_of_the_last_request_never_enter_the_new_one():
    late = [part("b", "New "), part("a", "Old"), whole("a", "Old."), part("b", "request"), whole("b", "New request.")]
    got = shown([start("a"), start("b"), *late])
    assert got == [("New ", False), ("New request", False), ("New request.", True)]


def test_a_late_whole_request_never_replaces_the_newer_one():
    assert shown([start("a"), start("b"), whole("b", "New."), whole("a", "Old.")]) == [("New.", True)]


def test_words_without_an_id_are_shown_as_before():
    assert shown([{"type": IN + "delta", "delta": "Hi"}, {"type": IN + "completed", "transcript": "Hi."}]) == [
        ("Hi", False),
        ("Hi.", True),
    ]


def reply(text):
    return {"type": "response.output_audio_transcript.delta", "delta": text}


def done(*texts, status="completed"):
    content = [{"type": "output_audio", "transcript": t} for t in texts]
    message = {"type": "message", "role": "assistant", "status": status, "content": content}
    return {"type": "response.done", "response": {"status": status, "output": [message]}}


def test_the_last_caption_is_the_whole_reply():
    got = shown([reply("I did "), reply("send the email."), done("I did not send the email.")], "agent")
    assert got[-1] == ("I did not send the email.", True)
    assert shown([done("Hello.")], "agent") == [("Hello.", True)]


def test_an_unfinished_or_unclear_reply_changes_nothing():
    said = [reply("I did "), reply("it.")]
    assert shown([*said, done("Other.", status="incomplete")], "agent")[-1] == ("I did it.", True)
    assert shown([*said, done("One.", "Two.")], "agent")[-1] == ("I did it.", True)
    assert shown([*said, {"type": "response.done", "response": {"output": "x"}}], "agent")[-1] == ("I did it.", True)
    assert shown([{"type": "response.done"}], "agent") == []
