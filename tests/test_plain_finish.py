"""A request of one plain step ends when the app shows it (OPA-ai-68), and
more ways to say "open" need no AI (OPA-ai-69). No model, no OS input."""

from __future__ import annotations

import pytest

from openpa.brain import table_proof as tp
from openpa.brain.table_proof import Ran
from openpa.instant import match

from test_table_proof import BEFORE, TYPED, field, fr, pressed, tbl, typed


def opened(name="Calculator", turn=1, ok=True, asked=False):
    return Ran(turn, "open", ok, asked, text=name)


@pytest.mark.parametrize(
    "task",
    [
        "Open Calculator",
        "Please start the calculator app for me",
        "could you launch Calculator please",
        "Run the Calculator application.",
        'open "Calculator"',
    ],
)
def test_a_plain_open_is_done_when_it_ran(task):
    assert tp.opens(task, [opened()], 2) == "Calculator"


@pytest.mark.parametrize(
    "task",
    [
        "Open Calculator and add 2 and 2",
        "Open Calculator, then Notes",
        "Open Calculator twice",
        "Start the calculator",  # maybe a thing in an app
        "Open Notes",
        "1. Open Calculator\n2. Open Notes",
        "What does Calculator say?",
    ],
)
def test_an_open_with_more_to_do_is_not_done(task):
    assert tp.opens(task, [opened()], 2) is None


def test_an_open_that_failed_or_was_not_alone_is_not_done():
    task = "Open Calculator"
    assert tp.opens(task, [opened(ok=False)], 2) is None
    assert tp.opens(task, [opened(asked=True)], 2) is None
    assert tp.opens(task, [opened(), opened("Notes")], 2) is None
    assert tp.opens(task, [opened(), Ran(1, "press", True, False, keys=("return",))], 2) is None
    assert tp.opens(task, [opened()], 3) is None  # not the last turn
    assert tp.opens(task, [opened("https://example.com"), opened(turn=2)], 3) is None  # more than the request


NAME = "Search"


@pytest.mark.parametrize("task", ["Type Jev in the {} field", "Please write the word Jev into the {} box for me"])
def test_plain_typing_is_done_when_the_field_shows_it(task):
    line = tp.types(task.format(NAME), [typed()], 2)
    assert line is not None
    assert tp.holds(line, TYPED, fr(2))


@pytest.mark.parametrize(
    "task",
    [
        "Search for Jev",
        "Type Jev in the {} field and press Search",
        "Type Jev twice in the {} field",
        "Type Jev in the Password field",
        "Type Jevons in the {} field",
        "Write an email that says Jev",
        "Type Jev in the {} field\nPress Search",
    ],
)
def test_typing_with_more_to_do_is_not_done(task):
    assert tp.types(task.format(NAME), [typed()], 2) is None


def test_a_field_that_does_not_show_the_words_is_not_done():
    line = tp.types(f"Type Jev in the {NAME} field", [typed()], 2)
    assert not tp.holds(line, None, fr(2))
    assert not tp.holds(line, tbl(field("Je"), seq=2), fr(2))
    assert not tp.holds(line, TYPED, fr(3))  # read before the newest picture
    assert not tp.holds(line, tbl(field("Jev"), {**field("Jev"), "n": 9}, seq=2), fr(2))  # which one?


def test_words_typed_in_two_turns_are_not_called_done():
    assert tp.types(f"Type Jev in the {NAME} field", [typed(), typed(turn=2)], 3) is None


@pytest.mark.parametrize(
    "said, app",
    [
        ("Please start the calculator app for me", "calculator"),
        ("launch the Notes app", "Notes"),
        ("Run the Activity Monitor application", "Activity Monitor"),
        ("Open Safari for me", "Safari"),
    ],
)
def test_more_ways_to_open_need_no_ai(said, app):
    intent = match(said)
    assert intent and intent.kind == "open" and intent.text == app


@pytest.mark.parametrize(
    "said",
    ["start the timer", "run the tests", "launch the campaign", "start the app", "start my app", "run a new app"]
    + ["start building the app", "start the calculator app and add 2", "start the music for me", "run another app"],
)
def test_these_still_go_to_the_ai(said):
    assert match(said) is None


def test_for_me_stays_when_it_is_what_to_type():
    assert match("Type cakes for me") is None  # reads like a request: the AI decides


# -- the same words are not typed into the same field again (OPA-ai-70)

MILK = "Add Jev to the list"


def again(task=MILK, lines=None, text="Jev", element=None, now=TYPED):
    lines = [typed()] if lines is None else lines
    return tp.already_typed(task, lines, text, element or BEFORE.get(1), now)


def test_words_still_at_the_end_of_the_field_are_not_typed_again():
    assert again()
    assert again(text=" jev ")
    # `press #1` then `type "Jev"`: the field is the one the press went to.
    focus = Ran(2, "el_press", True, False, element=TYPED.get(1), table=TYPED)
    assert tp.already_typed(MILK, [typed(), focus], "Jev", None, TYPED)


@pytest.mark.parametrize("text", ["bread, eggs", ", bread, eggs", "bread & eggs", "bread\u00a0und eggs"])
def test_a_list_joined_another_way_is_the_same_words(text):
    """The request says "bread and eggs"; a small model typed "bread, eggs" four times (OPA-ai-76)."""
    now, lines = (
        tbl(field("milk" + text), seq=2),
        [Ran(1, "el_type", True, False, element=BEFORE.get(1), text=text, table=BEFORE)],
    )
    assert again("Add bread and eggs to my note", lines, text, now=now)
    assert not again("Add bread and eggs, then bread and eggs again", lines, text, now=now)
    assert not again("Add bread and eggs to my note", lines, "eggs, bread", now=now)
    assert not again("Add bread and eggs to my note", lines, text, now=tbl(field("milk"), seq=2))


def test_in_the_same_turn_only_when_nothing_came_between():
    assert again(now=BEFORE)
    assert not again(now=BEFORE, lines=[typed(), pressed()])
    assert not again(now=BEFORE, lines=[typed(), Ran(1, "press", True, False, keys=("cmd", "a"), table=BEFORE)])


@pytest.mark.parametrize(
    "why",
    [
        dict(task="Add Jev to the list twice"),
        dict(task="Write Jev in every row"),
        dict(task="Add Jev, then add Jev again"),
        dict(task="Jev and Jev"),
        dict(task="Fill in the form"),  # the words are the model's own
        dict(lines=[]),
        dict(now=None),
        dict(now=tbl(field(""), seq=2)),  # sent, or cleared
        dict(now=tbl(field("Jev and more"), seq=2)),
        dict(text="Jev\n"),
        dict(element=BEFORE.get(2)),  # a button
        dict(element={**BEFORE.get(1), "y": 40}),  # another field of that name
        dict(task="Add ok to the list", text="ok"),
    ],
)
def test_typing_that_may_be_meant_still_runs(why):
    assert not again(**why)


# -- a switch is not pressed back (OPA-ai-80)


def switch(value, title="Bluetooth", **kw):
    return {"n": 1, "role": "AXCheckBox", "title": title, "x": 4, "y": 10, "w": 80, "h": 14, "value": value, **kw}


ON, OFF = tbl(switch("1")), tbl(switch("0"), seq=2)


def flipped(turn=1, table=ON, **kw):
    return Ran(turn, "el_press", True, False, element=table.get(1), table=table, **kw)


@pytest.mark.parametrize("task", ["Turn Bluetooth off", "please switch off the Bluetooth", "turn off my bluetooth."])
def test_a_plain_switch_request_is_done_when_the_app_shows_it(task):
    settings = Ran(1, "open", True, False, text="System Settings")
    line, want = tp.switches(task, [settings, flipped(2)], 3)
    assert want is False and tp.is_set(line, want, OFF, fr(2))
    assert not tp.is_set(line, want, tbl(switch("1"), seq=2), fr(2))
    assert not tp.is_set(line, want, OFF, fr(3))  # read before the newest picture


@pytest.mark.parametrize(
    "task", ["Turn Wi-Fi off", "Turn Bluetooth off and on", "Turn Bluetooth off and close the window", "Bluetooth"]
)
def test_other_switch_requests_are_not_called_done(task):
    assert tp.switches(task, [flipped()], 2) is None


def test_a_switch_that_moved_is_not_pressed_back():
    assert tp.already_switched("Turn Bluetooth off", [flipped()], OFF.get(1), OFF)
    assert tp.already_switched("Show me Bluetooth only", [flipped()], OFF.get(1), OFF)


@pytest.mark.parametrize(
    "task, lines, now",
    [
        ("Turn Bluetooth on", [flipped()], OFF),  # it was on: the press was wrong, the next one mends it
        ("Turn Bluetooth off and on again", [flipped()], OFF),
        ("Toggle Bluetooth", [flipped()], OFF),
        ("Turn Wi-Fi off", [flipped()], OFF),  # the wrong switch: it may be put back
        ("Turn Bluetooth off", [], OFF),
        ("Turn Bluetooth off", [flipped()], tbl(switch("1"), seq=2)),  # the press did nothing
        ("Turn Bluetooth off", [flipped()], tbl(switch(None), seq=2)),
        ("Turn Bluetooth off", [flipped()], None),
    ],
)
def test_a_press_that_may_be_meant_still_runs(task, lines, now):
    assert not tp.already_switched(task, lines, ON.get(1), now)
