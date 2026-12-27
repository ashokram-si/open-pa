"""Bugs reported against Freefall that were still in this copy: settings and
model replies that were read as something the user never asked for."""

from __future__ import annotations

import asyncio

import pytest

from openpa.app_notes import MAX_APPS, MAX_LINES, AppNotes
from openpa.config import ConfigError, load_config
from openpa.instant import match, plan
from openpa.live.resolve import ProviderGrounder, match_ax
from openpa.open_links import instant_link
from openpa.providers.gemini_computer_use import MAX_TYPE_CHARS, action_to_lines


@pytest.mark.parametrize("value", ["flase", "", "confirm", "2"])
def test_a_misspelled_true_or_false_is_an_error(tmp_path, monkeypatch, value):
    """freefall 1758: any unknown word turned the confirmations off."""
    path = tmp_path / "c.toml"
    path.write_text("")
    monkeypatch.setenv("OPENPA_CONFIRMATIONS", value or "nope")
    with pytest.raises(ConfigError, match="OPENPA_CONFIRMATIONS"):
        load_config(path)


@pytest.mark.parametrize(("value", "want"), [("Yes", True), (" on ", True), ("0", False), ("OFF", False)])
def test_known_true_and_false_words_still_work(tmp_path, monkeypatch, value, want):
    path = tmp_path / "c.toml"
    path.write_text("")
    monkeypatch.setenv("OPENPA_CONFIRMATIONS", value)
    assert load_config(path).confirmations is want


@pytest.mark.parametrize("value", ["60", "1.01", "-0.1"])
def test_a_risk_threshold_that_can_never_ask_is_an_error(tmp_path, value):
    """freefall 3428: 60 (meant as 60%) never asked."""
    path = tmp_path / "c.toml"
    path.write_text(f"risk_threshold = {value}\n")
    with pytest.raises(ConfigError, match="risk_threshold"):
        load_config(path)


@pytest.mark.parametrize("table", ['openai = "KEY"', "openai = [1]"])
def test_key_envs_must_be_lists_of_names(tmp_path, table):
    """freefall 3426."""
    path = tmp_path / "c.toml"
    path.write_text(f"[key_envs]\n{table}\n")
    with pytest.raises(ValueError, match="key_envs"):
        load_config(path)


@pytest.mark.parametrize("flag", ["clear_before_typing", "press_enter"])
@pytest.mark.parametrize("value", ["false", 1])
def test_gemini_text_flag_that_is_not_a_bool_runs_nothing(flag, value):
    """freefall 3176: the string "false" cleared the field or pressed Return."""
    lines = action_to_lines("type", {"text": "hi", flag: value}, width=1000, height=800)
    assert len(lines) == 1 and lines[0].startswith("say ")


@pytest.mark.parametrize("args", [{"x": 5}, {"x": "a", "y": 2}, {}])
def test_gemini_scroll_without_a_point_runs_nothing(args):
    """freefall 3129: it scrolled the middle of the screen instead."""
    action = "scroll_document" if args else "scroll_at"
    lines = action_to_lines(action, {"direction": "down", **args}, width=1000, height=800)
    assert len(lines) == 1 and lines[0].startswith("say ")


def test_gemini_scroll_document_without_a_point_scrolls_the_middle():
    assert action_to_lines("scroll_document", {"direction": "down"}, width=1000, height=800)[0].startswith("scroll ")


def test_gemini_long_text_does_not_gain_a_blank_line():
    """freefall 3301: a CRLF cut in two typed two line breaks."""
    text = "a" * (MAX_TYPE_CHARS - 1) + "\r\nb"
    lines = action_to_lines("type", {"text": text}, width=1000, height=800)
    assert "".join(line[6:-1] for line in lines).count("\\n") == 1


def test_adding_or_removing_a_note_keeps_notes_past_the_limits(tmp_path):
    """freefall 3451: the first change deleted everything past the limits."""
    import json

    store = AppNotes(tmp_path / "app-notes.json")
    apps = {f"App {i}": ["n"] for i in range(MAX_APPS + 3)} | {"App 0": [f"n{i}" for i in range(MAX_LINES + 4)]}
    store.path.write_text(json.dumps({"version": 1, "apps": apps}))
    store.add("App 1", "new")
    store.remove("App 2")
    kept = json.loads(store.path.read_text())["apps"]
    assert len(kept) == MAX_APPS + 2
    assert len(kept["App 0"]) == MAX_LINES + 4
    assert kept["App 1"] == ["n", "new"]


def test_a_note_file_that_names_an_app_twice_is_not_rewritten(tmp_path):
    from openpa.app_notes import AppNotesError

    store = AppNotes(tmp_path / "app-notes.json")
    text = '{"version": 1, "apps": {"Mail": ["a"], "Mail": ["b"]}}'
    store.path.write_text(text)
    with pytest.raises(AppNotesError, match="twice"):
        store.add("Notes", "x")
    assert store.path.read_text() == text


@pytest.mark.parametrize("name", ["invoice.zip", "clip.mov"])
def test_a_file_name_is_not_opened_as_a_site(name):
    """freefall 3123."""
    assert instant_link(name) is None


def test_press_cmd_plus_plus_keeps_the_plus():
    """freefall 3146: it pressed the modifier alone or nothing."""
    from openpa.commands import Command, parse_line

    lines = plan(match("press cmd++"), 1000, 800)
    parsed = parse_line(lines[0])
    assert isinstance(parsed, Command) and parsed.args["keys"] == ["cmd", "+"]
    assert "f4" not in match("press ctrl+f 4++").keys


def ax(role, title, y=0):
    return {"role": role, "title": title, "x": 0, "y": y, "w": 10, "h": 10}


def test_a_name_in_another_script_is_matched_by_name():
    """freefall 3149: only the role was compared, so the higher button won."""
    c, _ = match_ax("保存 button", [ax("AXButton", "取消", 0), ax("AXButton", "保存", 50)])
    assert c["title"] == "保存"


def test_this_is_not_part_of_a_name():
    """freefall 3159: "this" became "thi" and matched "Think"."""
    m = match_ax("this", [ax("AXButton", "Think")])
    assert m is None


class Replies:
    timing = None

    def __init__(self, text):
        self.text = text

    async def stream(self, *_a, **_k):
        yield self.text


@pytest.mark.parametrize("reply", ["scroll 500 400 0 5", "click 1 2\nclick 3 4", "click 5 6 right", "double 5 6"])
def test_only_one_plain_click_locates_a_target(reply):
    """freefall 2823: the anchor of a scroll was taken as the target."""
    from openpa.types import Frame

    g = ProviderGrounder.__new__(ProviderGrounder)
    g.provider, g.calls, g.input_tokens, g.output_tokens = Replies(reply), 0, 0, 0
    frame = Frame.__new__(Frame)
    object.__setattr__(frame, "width", 1000)
    object.__setattr__(frame, "height", 800)
    assert asyncio.run(g.locate("the button", frame)) is None
    g.provider = Replies("click 5 6")
    assert asyncio.run(g.locate("the button", frame)) == (5, 6)
