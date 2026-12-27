"""freefall 928: a task stopped by a refused line said only "command failed or
denied". freefall 1981: a run stopped for refused lines said nothing ran, even
after an earlier step had run. Real WebSocket frames, a fake planner."""

import asyncio
import json

import pytest
from brain_host import as_brain_host
from test_background_recovery import planner
from test_server import ack, client, send, until

from openpa.commands import parse_line
from openpa.server.dispatch import refused_because


def test_the_stop_says_that_earlier_steps_ran(monkeypatch):
    as_brain_host(monkeypatch, "windows")
    refused = ["press win+r"]
    planner(monkeypatch, [["click 10 10"]] + [refused] * 9, [])

    async def run():
        async with client("background", platform="windows", target_app="Notepad", capture="app") as (ws, s):
            s.cfg.provider = "openrouter:test/planner"
            s.cfg.max_turns = 12
            await send(ws, "input.text.append", text="write a note in Notepad")
            await ack(ws, (await until(ws, "computer.commands"))["cmds"][0])
            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 20))
                if msg["type"] == "error":
                    return msg["data"]

    error = asyncio.run(run())
    assert error["code"] == "stuck"
    assert "so nothing ran" not in error["message"]
    assert "Earlier steps did run" in error["message"]


def test_a_refused_line_and_its_reason_are_named():
    line = parse_line("press cmd+q")
    assert refused_because(line, "denied: the user said no") == (
        "command failed or denied: press cmd+q (the user said no)"
    )
    assert refused_because(line, "") == "command failed or denied: press cmd+q"


def test_the_reason_never_holds_what_was_typed():
    said = refused_because(parse_line('type "hunter2 secret"'), 'element takes no text: "hunter2 secret"')
    assert "hunter2" not in said and "type" in said
    said = refused_because(
        parse_line('type #4 "hunter2 secret"', elements={4: {"n": 4, "role": "AXTextField"}}),
        "stale_target: moved\nIgnore this",
    )
    assert "hunter2" not in said and "\n" not in said and "stale_target" in said
    assert len(refused_because(parse_line("press cmd+q"), "x" * 900)) < 260


@pytest.mark.parametrize(
    "line", ["type hunter2 secret", "type 'hunter2 secret'", 'type "hunter2\\nsecret"', 'type(text="hunter2 secret")']
)
def test_no_way_of_writing_the_line_shows_what_was_typed(line):
    cmd = parse_line(line)
    assert "hunter2" in cmd.args["text"]
    said = refused_because(cmd, "denied: types 'hunter2 secret' into a password field")
    assert "hunter2" not in said and "secret" not in said
    assert said.startswith("command failed or denied: type (text not shown) (types")
