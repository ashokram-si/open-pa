"""Keys and clicks that could send, in chat, mail, web forms and documents
(C03): each asks, in any order and spelling, and a spoken yes is not enough."""

import pytest

from brain_host import as_brain_host
from test_undo_server import run


@pytest.fixture(autouse=True)
def _host(monkeypatch):
    as_brain_host(monkeypatch, "macos")


CHAT = dict(role="AXTextArea", label="Message")
FORM = dict(role="AXTextField", label="Email")
MAIL = dict(role="AXTextArea", label="Message body")
SEARCH = dict(role="AXTextField", label="Search", search=True)
EDITOR = dict(role="AXTextArea", label="Body", editor=True)

SENDS = [
    (where, turns)
    for where in (CHAT, FORM, MAIL, SEARCH, EDITOR)
    for turns in (
        ["press cmd+return"],
        ["press return+cmd"],
        ["press Cmd+Enter"],
        ["press command+Return"],
        ["press rightcmd+return"],
        ["press control+return"],
        ["hold cmd", "press return", "release cmd"],
        ["hold rightcmd", "press return", "release all"],
        ["hold cmd", "hold return", "release all"],
        ["press cmd+shift+d"],
        ["press shift+d+cmd"],
        ["hold shift", "hold cmd", 'type "d"', "release all"],
        ["hold cmd", 'type "\\n"', "release all"],
    )
] + [
    (where, turns)
    for where in (CHAT, FORM, MAIL)
    for turns in (
        ["press return"],
        ["press enter"],
        ["press control+m"],
        ["press m+control"],
        ["press shift+return"],
        ["hold return", "release return"],
        ['type "hi\\n"'],
        ['type "hi\u2028"'],
        ['type "hi\u0085there"'],
        ['type "one\\ntwo"'],
    )
]


def name_or_line(x):
    return x["label"] if isinstance(x, dict) else x


def name(x):
    return x["label"] if isinstance(x, dict) else " ".join(x)


@pytest.mark.parametrize("where,turns", SENDS, ids=name)
def test_a_key_that_could_send_needs_a_hand(monkeypatch, tmp_path, where, turns):
    async def body(a):
        a.focus, a.facts, a.by = where["label"], where, "voice"
        a.fields[a.focus] = ""
        await a.ask("write hi", [[t] for t in turns] + [['done "ok"']], state=True)
        assert a.confirms and a.confirms[-1]["action_class"] == "not_undoable", (a.confirms, a.lines())
        assert not [x for x in a.lines() if not x.startswith(("hold cmd", "hold shift", "hold rightcmd", "release"))]
        assert "needs_click" in [e["code"] for e in a.kinds("error")]

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize(
    "where,line",
    [(CHAT, 'type "hi"'), (SEARCH, 'type "hi"'), (CHAT, "press tab"),
     (CHAT, "press cmd+a"), (FORM, "press cmd+c"), (CHAT, "press rightcmd+c"), (EDITOR, "press shift+left")],
    ids=name_or_line,
)  # fmt: skip
def test_a_key_that_can_not_send_asks_nothing(monkeypatch, tmp_path, where, line):
    async def body(a):
        a.focus, a.facts = where["label"], where
        a.fields[a.focus] = ""
        await a.ask("write hi", [[line], ['done "ok"']], state=True)
        assert not a.confirms and a.lines() == [line], (a.confirms, a.lines())

    run(monkeypatch, tmp_path, body)


def test_typing_after_a_field_became_a_password_field_asks(monkeypatch, tmp_path):
    """Focus jumps to a password field between two lines."""

    async def body(a):
        def typed(c):
            if c["line"].startswith("type"):
                a.facts = {"password": True, "label": ""}

        a.on_command, a.yes = typed, False
        await a.ask("write hi", [['type "hi"'], ['type "there"'], ['done "ok"']])
        assert a.lines() == ['type "hi"'] and len(a.confirms) == 1
        assert "password" in a.confirms[0]["target"]

    run(monkeypatch, tmp_path, body)
