"""Sentences that name themselves (undo/said.py, OPA-oth-19): the apps show
them in the user's language, and the English text is always there."""

import ast
import json
import re
from pathlib import Path

import pytest

import openpa
from openpa.server.file_commands import ACTION
from openpa.undo import receipt
from openpa.undo.journal import DONE, FINAL, UNDOABLE, Action
from openpa.undo.said import Said, part, said, say

PKG = Path(openpa.__file__).resolve().parent
LOCALES = PKG.parents[1] / "clients/app/locales"
TABLES = {c: json.loads((LOCALES / f"{c}.json").read_text(encoding="utf-8")) for c in ("en", "nl", "hi", "ta")}


def blanks(text):
    return set(re.findall(r"\{(\w+)\}", text))


def fixed():
    """(key, English) of every call of said() that is written out in full."""
    for path in PKG.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "said" and len(node.args) == 2:
                key, text = node.args
                if isinstance(key, ast.Constant) and isinstance(text, ast.Constant):
                    yield key.value, text.value


def test_every_sentence_is_in_every_language():
    calls = dict(fixed())
    calls |= {f"ask.file.{verb}": text for verb, text in ACTION.items()}
    assert len(calls) > 45
    for key, text in calls.items():
        assert TABLES["en"][key] == text
    ours = [k for k in TABLES["en"] if k.startswith(("step.", "why.", "ask."))]
    for key in ours:
        for code, table in TABLES.items():
            assert blanks(table[key]) == blanks(TABLES["en"][key]), (code, key)


def action(kind, klass=UNDOABLE, **data):
    return Action("a", "t", kind, klass, DONE, 1, 1.0, data)


@pytest.mark.parametrize("kind", ["ui.type", "ui.press", "ui.set", "ui.key", "ui.open", "ui.drag"])
@pytest.mark.parametrize("app", ["", "Mail"])
@pytest.mark.parametrize("label", ["", "Send {name}"])
@pytest.mark.parametrize("typed", [None, 1, 6])
def test_a_step_reads_the_same_by_its_key(kind, app, label, typed):
    for klass in (UNDOABLE, FINAL):
        text = receipt.describe(action(kind, klass, app=app, label=label, typed=typed))
        if not isinstance(text, Said):
            assert text == "Opened the screen"
            continue
        # The user's own braces stay: only the blanks of the sentence are filled.
        again = re.sub(r"\{(\w+)\}", lambda m, t=text: t.blanks[m[1]], TABLES["en"][text.key])
        assert again == text


def test_the_english_text_is_what_everyone_else_reads():
    text = said("why.changed", "{name} changed since.", name="Title")
    assert text == "Title changed since." and json.dumps(text) == '"Title changed since."'
    assert say(text) == {"key": "why.changed", "with": {"name": "Title"}}
    assert say("plain") is None and part("plain.") == {"text": "plain"}
