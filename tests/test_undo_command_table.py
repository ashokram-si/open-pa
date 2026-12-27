"""Every command there is has a class, by fixed rules and offline (J02).

A new command in commands.py fails here until its class is written down, and
until the session looks at it when it can change something."""

import pytest

from openpa import draw
from openpa.commands import FILE_VERBS, VERBS, parse_line
from openpa.server.undoing import CHANGES
from openpa.safety.gate import LINE_BREAKS
from openpa.undo.classify import BREAKS, Facts, classify, needs_hand
from openpa.undo.journal import FINAL, NO_EFFECT, UNDOABLE, UNSURE

ORDER = [NO_EFFECT, UNDOABLE, UNSURE, FINAL]
BUTTON, FIELD, CHAT = Facts("AXButton", "Frobnicate"), Facts("AXTextField", "Name", captured=True), Facts("AXTextArea", "Message", captured=True)  # fmt: skip
SEND, SHOW = Facts("AXButton", "Send"), Facts("AXButton", "Show more")

# command: (arguments, target, class). The first row of a command is what it
# is when nothing at all is known about its target.
NONE = Facts()
TABLE = {
    "click": [({}, NONE, UNSURE), ({}, BUTTON, UNSURE), ({}, SEND, FINAL), ({}, SHOW, NO_EFFECT), ({}, FIELD, NO_EFFECT),
              ({"button": "right"}, SEND, NO_EFFECT)],
    "double": [({}, NONE, UNSURE), ({}, SEND, FINAL)],
    "el_press": [({}, NONE, UNSURE), ({}, BUTTON, UNSURE), ({}, SEND, FINAL)],
    "drag": [({}, NONE, UNSURE), ({}, SEND, UNSURE)],
    "type": [({"text": "hi"}, NONE, UNSURE), ({"text": "hi"}, FIELD, UNDOABLE), ({"text": "hi\n"}, CHAT, FINAL)],
    "el_type": [({"text": "hi"}, NONE, UNSURE), ({"text": "hi"}, FIELD, UNDOABLE), ({"text": "hi\n"}, CHAT, FINAL)],
    "press": [({}, NONE, UNSURE), ({"keys": ["return"]}, NONE, UNSURE), ({"keys": ["return"]}, CHAT, FINAL),
              ({"keys": ["return"]}, SEND, FINAL), ({"keys": ["cmd", "q"]}, NONE, UNSURE), ({"keys": ["tab"]}, CHAT, NO_EFFECT)],
    "hold": [({}, NONE, UNSURE), ({"key": "mouse"}, SHOW, UNSURE), ({"key": "return"}, CHAT, FINAL), ({"key": "cmd"}, NONE, NO_EFFECT)],
    "release": [({}, NONE, UNSURE), ({"key": "mouse"}, NONE, UNSURE)],
    "copy": [({}, NONE, UNSURE)],
    "open": [({}, NONE, UNSURE), ({"text": "Notes"}, Facts(was_running=False), UNDOABLE), ({"text": "https://example.com"}, NONE, NO_EFFECT),
             ({"text": "https://docs.google.com/forms/d/e/x/formResponse?entry.1=a"}, NONE, FINAL)],
    "file.mkdir": [({}, NONE, UNDOABLE)], "file.move": [({}, NONE, UNDOABLE)], "file.rename": [({}, NONE, UNDOABLE)],
    "file.copy": [({}, NONE, UNDOABLE)], "file.trash": [({}, NONE, UNDOABLE)],
    "file.tidy": [({}, NONE, UNSURE)],  # shows its plan and asks; each file it moves is a file.move
}  # fmt: skip
# Commands that only look, talk, draw or wait.
HARMLESS = {
    "move", "scroll", "wait", "inspect", "say", "done", "task", "note", "point", "point_at", "focus", "el_focus",
    "el_point", "ink",
} | draw.ALL_DRAW_VERBS  # fmt: skip
ALL = set(VERBS) | set(FILE_VERBS) | {"el_press", "el_type", "el_focus", "el_point", "point_at"} | draw.ALL_DRAW_VERBS


def test_every_command_is_in_the_table():
    assert set(TABLE) | HARMLESS == ALL
    assert not set(TABLE) & HARMLESS


@pytest.mark.parametrize("verb", sorted(ALL))
def test_a_command_has_its_class(verb):
    for args, facts, want in TABLE.get(verb, [({}, NONE, NO_EFFECT), ({}, SEND, NO_EFFECT)]):
        got = classify(verb, args, facts)
        assert got == want, (verb, args, facts)
        # What the AI thinks can make it stricter and never less strict.
        for says in [*ORDER, "safe", "", None, 0, "undoable "]:
            assert ORDER.index(classify(verb, args, facts, says)) >= ORDER.index(want)


def test_a_command_nobody_wrote_a_rule_for_asks():
    assert classify("teleport", {}, FIELD) == UNSURE and classify("file.shred", {}, NONE) == UNSURE


@pytest.mark.parametrize("verb", sorted(ALL - set(FILE_VERBS)))
def test_the_session_looks_at_every_command_that_can_change_something(verb):
    if any(want != NO_EFFECT for _, _, want in TABLE.get(verb, ())):
        assert verb in CHANGES


def test_every_wire_command_really_parses():
    """The words the parser makes are the words the table knows."""
    els = {1: {"role": "AXButton", "title": "Send", "x": 1, "y": 1, "w": 5, "h": 5}}
    lines = ["move 1 1", "click 1 1", "double 1 1", "drag 1 1 2 2", "scroll 1 1 0 5", 'type "a"', "press a", "hold a",
             "release a", "wait 5", 'say "a"', 'done "a"', "press #1", 'type #1 "a"', "focus #1", 'open "Notes"',
             "copy 0 0 9 9", 'point "x"', 'note "a"', "inspect 0 0 9 9"]  # fmt: skip
    for line in lines:
        cmd = parse_line(line, width=50, height=50, elements=els)
        assert cmd is not None and getattr(cmd, "verb", "") in ALL, (line, cmd)


# Final buttons in plain letters. The user's own direct command asks for them.
PLAIN_FINAL = (
    "Skicka", "Skicka nu", "Svara", "Radera", "Ta bort", "Betala", "Betala nu", "Publicera", "Dela", "Boka", "Avboka",  # Swedish
    "Slet", "Slett", "Betal", "Send inn", "Publiser", "Bekreft", "Bestill", "Fjern", "Bekræft", "Køb",  # Danish, Norwegian
    "Poista", "Maksa", "Osta", "Vahvista", "Julkaise", "Lähetä",  # Finnish
    "Odeslat", "Smazat", "Koupit", "Zaplatit", "Potvrdit", "Kirim", "Hapus", "Bayar", "Trimite", "Sterge",
    "Αποστολή", "Διαγραφή",
)  # fmt: skip
# Ordinary buttons whose names come near those words.
ORDINARY = (
    "Show more", "Next", "Bold", "Italic", "Details", "Del Mar", "Boost", "Delta", "Deluxe", "Osaka", "Bookmarks",
    "Posters", "Slate", "Dela Cruz", "Kirim Tan", "Bayar Street", "Fjord", "Sterling", "Kiruna", "Maksim", "Poised", "Svarta", "Dell", "Skick",
    "Visa", "Tillbaka", "Meny", "Betalabs", "Betamax", "Tabort", "Bokashi", "Ny flik",
)  # fmt: skip


@pytest.mark.parametrize("label", PLAIN_FINAL)
def test_a_final_button_in_plain_letters_is_final(label):
    assert classify("click", {}, Facts("AXButton", label)) == FINAL
    assert classify("click", {}, Facts("AXButton", label.upper())) == FINAL


@pytest.mark.parametrize("label", ORDINARY)
def test_an_ordinary_button_is_not_final(label):
    assert classify("click", {}, Facts("AXButton", label)) != FINAL


@pytest.mark.parametrize(
    "keys",
    [["cmd", "shift", "d"], ["d", "shift", "cmd"], ["option", "s"], ["cmd", "return"], ["control", "return"],
     ["cmd", "shift", "delete"], ["cmd", "option", "delete"], ["shift", "delete"], ["shift", "forwarddelete"]],
    ids="+".join,
)  # fmt: skip
def test_a_shortcut_that_sends_or_deletes_for_good_is_final(keys):
    if keys[0] != "shift":  # with Shift, in a field, it takes back a letter
        assert classify("press", {"keys": keys}, FIELD) == FINAL
    assert classify("press", {"keys": keys}, NONE) == FINAL


@pytest.mark.parametrize("key", ["m", "j"])
def test_control_m_and_j_are_return(key):
    keys = {"keys": ["control", key]}
    assert classify("press", keys, CHAT) == FINAL and classify("press", keys, SEND) == FINAL


def test_pressing_with_the_mouse_button_needs_a_hand():
    for verb, args in [("hold", {"key": "mouse"}), ("release", {"key": "mouse"}), ("drag", {})]:
        assert needs_hand(classify(verb, args, NONE), verb, args, NONE), verb


def test_every_character_that_presses_return_counts_as_return():
    assert BREAKS == LINE_BREAKS
    for ch in BREAKS:
        assert classify("type", {"text": f"hi{ch}"}, CHAT) == FINAL
