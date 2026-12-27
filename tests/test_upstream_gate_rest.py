"""Freefall gate issues 2684 and 2048 (fixed) and 3417 (fixed where the app says what a click lands on)."""

import asyncio
import json

import pytest
from brain_host import as_brain_host
from test_elements import client, payload
from test_gate_bypasses import LOW, SEND
from test_repeat_sends import _brain
from test_server import send

from openpa.providers.fake import FakeProvider
from openpa.safety.gate import search_or_address_field
from openpa.server.dispatch import FOCUS_REPORT_LAG_S


@pytest.mark.parametrize(
    "name",
    [
        "Address and search bar",
        "Barre d'adresse et de recherche",
        "Barre d\u2019adresse et de recherche",
        "Adress- und Suchleiste",
        "Barra de direcciones y de búsqueda",
    ],
)
def test_chromes_address_bar_is_known_in_other_languages(name):
    assert search_or_address_field({"role": "AXTextField", "title": name})
    assert not search_or_address_field({"role": "AXTextArea", "title": name})
    assert not search_or_address_field({"role": "AXTextField", "title": f"{name} de livraison"})


FORM = ['click 20 20\ntype "Sam Lee"\nclick 20 30\ntype "sam@example.com"\n', 'click 20 40\ntype "Friday"\n']
FILL = "Fill in the form: name Sam Lee, email sam@example.com, message Friday. Then save the draft."


@pytest.mark.parametrize("field", [True, False])
def test_filling_in_a_form_over_two_turns_asks_only_when_nobody_knows_the_field(monkeypatch, field):
    """freefall 3417: the app says the click lands on a box to type in, so it is no second send."""
    as_brain_host(monkeypatch, "macos")
    brain, _, asked, _ = _brain(FORM, max_turns=2)
    monkeypatch.setattr(brain, "lands_in_field", lambda _cmd: field)
    asyncio.run(brain.run(FILL))
    assert [line for line, _ in asked] == ([] if field else ["click 20 40"])


def test_a_second_send_still_asks_when_the_first_click_was_a_field(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    turns = ['click 20 20\ntype "Friday"\nclick 20 30\n', "click 20 30\n", 'type "Friday"\nclick 20 30\n']
    brain, _, asked, _ = _brain(turns, max_turns=3)
    monkeypatch.setattr(brain, "lands_in_field", lambda cmd: cmd.args["y"] == 20)
    asyncio.run(brain.run("Send Sam the message Friday"))
    assert asked and all("sends again" in why for _, why in asked)


BAR = {"role": "AXTextField", "title": "Address and search bar"}


def lines_asked(monkeypatch, reply, focus=lambda: BAR, task="go to the site"):
    as_brain_host(monkeypatch, "macos")
    brain, backend, asked, _ = _brain([reply], max_turns=1, confirmations=True)
    monkeypatch.setattr(brain, "client_focus", focus)
    asyncio.run(brain.run(task))
    pressed = sum(e.kind == "key_down" and e.key == "return" for e in backend.posted)
    return [line for line, _ in asked], pressed


@pytest.mark.parametrize("field", [BAR, {"role": "AXSearchField", "title": "Search"}])
def test_return_after_typing_an_address_does_not_ask(monkeypatch, field):
    """freefall 2048: the same words typed as one line with their Return never asked."""
    assert lines_asked(monkeypatch, 'type "example.com"\npress return\n', lambda: field) == ([], 1)


@pytest.mark.parametrize(
    "reply",
    [
        'type "javascript:alert(1)"\npress return\n',  # runs code, loads no page
        'type "java"\ntype "script:alert(1)"\npress return\n',
        'type "example.com"\nwait 500\npress return\n',  # something else may have come up
        'type "example.com"\npress tab\npress return\n',
        'type "example.com\\t"\npress return\n',
        'type "example.com"\nclick 20 20\npress return\n',
        'type "example.com"\npress cmd+return\n',
        'hold shift\ntype "example.com"\npress return\n',
        'press return\ntype "x"\npress return\n',
    ],
)
def test_control_any_other_return_in_the_same_reply_still_asks(monkeypatch, reply):
    asked, _ = lines_asked(monkeypatch, reply)
    assert asked


@pytest.mark.parametrize(
    "field",
    [
        None,
        {"role": "AXTextField", "title": "Email address"},
        {"role": "AXTextArea", "title": "Message"},
        {"role": "AXTextField", "title": "Smart search field"},  # Safari: what is in it already is unknown
        {"role": "AXButton", "title": "Delete"},
        {**BAR, "dialog": "Delete all pages?"},
    ],
)
def test_control_a_return_after_typing_anywhere_else_still_asks(monkeypatch, field):
    assert lines_asked(monkeypatch, 'type "example"\npress return\n', lambda: field)[1] == 0


@pytest.mark.parametrize("later", [{"role": "AXButton", "title": "Delete"}, {"role": "AXTextArea", "title": "Message"}])
def test_control_focus_that_moved_after_typing_asks(monkeypatch, later):
    """The report that comes in after the text was typed names something else."""
    as_brain_host(monkeypatch, "macos")
    brain, backend, asked, _ = _brain(['type "example.com"\npress return\n'], max_turns=1, confirmations=True)
    monkeypatch.setattr(brain, "client_focus", lambda: later if backend.posted else BAR)
    asyncio.run(brain.run("go to the site"))
    assert [line for line, _ in asked] == ["press return"]
    assert not any(e.kind == "key_down" and e.key == "return" for e in backend.posted)


def server_return(monkeypatch, after, text="example.com", reports=True):
    """The real server path: the client reports `after` as the focus once the
    typed line has run, as the Mac client's settled report does."""

    async def go():
        monkeypatch.setenv("OPENPA_FAKE_ANSWERS", json.dumps({"risk": LOW, "step_done": 1.0}))
        planner = FakeProvider(script=[f'type "{text}"\npress return\ndone "ok"\n'])
        monkeypatch.setattr("openpa.server.session.get_provider", lambda *_: planner)
        as_brain_host(monkeypatch, "macos")
        ran, asked, later = [], [], []
        async with client(decider="fake", mode="background", platform="macos") as (ws, _):

            async def report(focus):
                await send(ws, "client.state", held=[], frontmost_app="Browser", ax_focus=focus)

            async def settled(cmd_id):
                await asyncio.sleep(FOCUS_REPORT_LAG_S + 0.1)
                await report({**after, "after_cmd": cmd_id})

            await send(ws, "ax.elements", **payload(SEND))
            await report(BAR)
            await asyncio.sleep(0.05)
            await send(ws, "input.text.append", text="go to the site")
            async with asyncio.timeout(15):
                while True:
                    event = json.loads(await ws.recv())
                    kind, data = event["type"], event["data"]
                    if kind == "computer.commands":
                        for c in data["cmds"]:
                            ran.append(c["line"])
                            result = dict(cmd_id=c["cmd_id"], at=1, ok=True)
                            await send(ws, "computer.command.results", results=[result])
                            if reports and c["line"].startswith("type"):
                                later.append(asyncio.create_task(settled(c["cmd_id"])))
                    elif kind == "confirm.request":
                        asked.append(data["summary"])
                        await send(ws, "confirm.reply", confirm_id=data["confirm_id"], approved=False)
                    elif kind == "task.updated" and data.get("state") in ("done", "failed", "stopped", "cancelled"):
                        return "press return" in ran, asked

    return asyncio.run(go())


def test_the_server_reads_the_report_that_follows_the_typing(monkeypatch):
    assert server_return(monkeypatch, BAR) == (True, [])


@pytest.mark.parametrize(
    "case",
    [
        {"after": {"role": "AXButton", "title": "Delete account"}},
        {"after": {**BAR, "context": "Delete all pages?"}},
        {"after": BAR, "reports": False},
        {"after": BAR, "text": "javascript:alert(1)"},
    ],
)
def test_control_the_server_asks_when_focus_moved_or_is_not_known(monkeypatch, case):
    ran, asked = server_return(monkeypatch, **case)
    assert not ran and len(asked) == 1, asked
