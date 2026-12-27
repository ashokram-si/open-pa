"""Bugs reported against Freefall that were still in this copy: the wrong
control or the wrong amount, and bad data that stopped a command."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import sqlite3
import sys

import pytest

from openpa import cli, instant, update
from openpa.act.events import OSEvent
from openpa.audio.vad import EnergyVAD
from openpa.commands import Command, parse_line
from openpa.config import Config
from openpa.live.resolve import Ambiguous, Resolver, match_ax
from openpa.server.session import Session
from openpa.tasks import TaskStore


def ax(role, title="", value="", x=0, y=0, w=80, h=20, **more):
    return {"role": role, "title": title, "value": value, "x": x, "y": y, "w": w, "h": h, **more}


def find(target, *rows):
    async def query():
        return list(rows)

    return asyncio.run(Resolver(query, None, lambda: None).find(target, wait_s=0))


# ------------------------------------------------------- live targets (3396)
def test_the_controls_own_name_beats_text_that_only_mentions_it():
    bar = ax("AXTextField", "Address", value="https://shop.example/mouse", y=5)
    link = ax("AXLink", "Mouse", y=300)
    assert match_ax("mouse", [bar, link])[0] is link


def test_a_word_that_only_begins_with_the_same_letters_is_not_the_name():
    pads, mouse = ax("AXLink", "Mou", y=5), ax("AXLink", "Mousepads", y=50)
    assert match_ax("mouse", [pads, mouse])[0] is mouse


def test_the_shorter_exact_name_wins():
    every, one = ax("AXButton", "Delete all files", y=5), ax("AXButton", "Delete", y=50)
    assert match_ax("the delete button", [every, one])[0] is one


@pytest.mark.parametrize(
    ("target", "x", "y"),
    [("the bottom save button", 0, 400), ("the top save button", 0, 5), ("second save button", 0, 400)],
)
def test_a_position_in_the_words_decides_between_equal_names(target, x, y):
    f = find(target, ax("AXButton", "Save", x=x, y=5), ax("AXButton", "Save", x=x, y=400))
    assert (f.x, f.y) == (x + 40, y + 10)


def test_two_equal_controls_are_asked_about_and_never_guessed():
    f = find("the reply button", ax("AXButton", "Reply", y=5), ax("AXButton", "Reply", y=400))
    assert isinstance(f, Ambiguous) and "more than one" in f.message


def test_one_control_listed_twice_is_still_one():
    f = find("reply", ax("AXButton", "Reply", x=10, y=10), ax("AXButton", "Reply", x=12, y=11, w=70, h=16))
    assert not isinstance(f, Ambiguous) and f.label == "AXButton 'Reply'"


def test_an_open_menu_still_wins_without_a_question():
    f = find("save", ax("AXButton", "Save", y=5), ax("AXButton", "Save", y=200, layer="menu"))
    assert f.y == 210


def test_live_act_runs_nothing_for_two_equal_controls():
    from test_live import local_session

    async def run():
        s, _ = local_session()
        rows = [ax("AXButton", "Reply", y=5), ax("AXButton", "Reply", y=400)]

        async def query():
            return rows

        s.ax_query = query
        await s.live_start()
        s.live.resolver.ax_query = query
        out = await s.live.tool_act(['click @"the reply button"'])
        assert out["ok"] is False and out["done"] == [] and "more than one" in out["error"]
        await s.live_stop()

    asyncio.run(run())


@pytest.mark.parametrize("target", ["the save button", "save button"])
def test_windows_role_names_count_as_roles(target):
    """freefall 3284: the Windows client says "button", not "AXButton"."""
    field, button = ax("field", "Save", y=5), ax("button", "Save", y=300)
    assert match_ax(target, [field, button])[0] is button


# ------------------------------------------------------ live scroll (3026)
@pytest.mark.parametrize(("line", "sign"), [("scroll down", 1), ("Scroll up", -1)])
def test_live_scroll_without_a_target_moves_the_page(line, sign):
    from test_live import local_session

    async def run():
        s, _ = local_session()
        await s.live_start()
        resolved, err = await s.live._resolve_line(line)
        p = parse_line(resolved) if resolved else None
        assert err is None and isinstance(p, Command)
        assert (p.args["x"], p.args["y"]) == (640, 415) and p.args["dy"] * sign > 100
        await s.live_stop()

    asyncio.run(run())


def test_live_scroll_aimed_at_a_tab_moves_the_page_instead():
    from test_live import local_session

    async def run():
        s, _ = local_session()

        async def query():
            return [ax("AXTab", "News today", x=100, y=5)]

        await s.live_start()
        s.live.resolver.ax_query = query
        resolved, err = await s.live._resolve_line('scroll @"news page" 0 600')
        assert err is None and resolved.startswith("scroll 640 415 ")
        await s.live_stop()

    asyncio.run(run())


# ------------------------------------------------------- instant (3447, 3423)
@pytest.mark.parametrize("text", ["scroll ıt", "zoom ın", "scroll down ①", "scroll down ² pages"])
def test_a_letter_that_only_looks_the_same_is_not_a_command(text):
    try:
        assert instant.match(text) is None
    except ValueError as exc:
        pytest.fail(f"raised {exc}")


def test_a_number_of_lines_scrolls_lines():
    """freefall 3423: "3 lines" went three notches, nine lines."""
    assert instant.match("scroll down 3 lines").dy == 120
    assert instant.match("scroll up 1 line").dy == -40
    assert instant.match("scroll down 3").dy == 360 == instant.match("scroll down 3 notches").dy


# ------------------------------------------- a long typed task (3424)
def grounded(text, typed):
    from types import SimpleNamespace

    from openpa.brain import Brain

    asked = []
    b = Brain.__new__(Brain)
    b.typed_task, b.transcript = typed, ""
    b.ax_chain = lambda x, y: asked.append(1) or []
    b.cursor = lambda: (5, 5)
    asyncio.run(b.ground_target(text, SimpleNamespace(display=object())))
    return bool(asked)


def test_a_long_typed_task_is_not_tied_to_the_control_under_the_pointer():
    long = "fill this job application with my details " + "word " * 40
    assert grounded(long, typed=False) and grounded("click this", typed=True)
    assert not grounded(long, typed=True)


def test_the_text_box_marks_its_task_as_typed():
    async def run():
        s = Session(Config(provider="fake:demo", decider="fake", stt="fake"))
        await s.start("fill this form", user=True, typed=True)
        (tid,) = s.typed_tasks
        assert s.tasks.get(tid).title == "fill this form"
        await s.stop()
        await s.close()

    asyncio.run(run())


def test_drive_says_once_that_the_app_is_open(monkeypatch):
    """freefall 3365: "open Safari" ran again and again until a stop."""
    from test_background_open_note import run

    told = asyncio.run(run("drive", {"open": "app", "opened_app": "Safari"}, monkeypatch))
    assert "Do not open it again" in told[1] and "Safari should be in front" in told[1]


# -------------------------------------------------- Windows input (3393, 3395)
class User32:
    def __init__(self, swapped):
        self.swapped = swapped

    def GetSystemMetrics(self, n):
        return int(self.swapped) if n == 23 else 0


def posted(monkeypatch, *events, swapped=False):
    from openpa.act import windows

    sent = []
    monkeypatch.setattr(windows, "_mouse_input", lambda flags, dx=0, dy=0, data=0: sent.append((flags, data)))
    b = windows.WindowsBackend.__new__(windows.WindowsBackend)
    b._user32 = User32(swapped)
    b._dispatch = lambda inputs: None
    for e in events:
        b.post(e)
    return sent


def test_a_windows_scroll_line_is_a_third_of_a_notch(monkeypatch):
    from openpa.act import windows

    sent = posted(monkeypatch, OSEvent("scroll", dy=3, dx=0))
    assert (windows.MOUSEEVENTF_WHEEL, 120) in sent


def test_windows_clicks_follow_a_swapped_mouse(monkeypatch):
    from openpa.act import windows

    down, up = OSEvent("mouse_down", button="left", click_state=1), OSEvent("mouse_up", button="left", click_state=1)
    sent = posted(monkeypatch, down, up, swapped=True)
    assert [f for f, _ in sent] == [windows.BUTTON_DOWN["right"], windows.BUTTON_UP["right"]]
    sent = posted(monkeypatch, down, up)
    assert [f for f, _ in sent] == [windows.BUTTON_DOWN["left"], windows.BUTTON_UP["left"]]


# ------------------------------------------------------------- data in the wrong shape
def test_a_live_tool_call_keeps_its_arguments_as_text():
    """freefall 1799: a call that came as a step lost them, or crashed."""
    from openpa.live.interactions import GeminiInteractionsBackend

    b = GeminiInteractionsBackend.__new__(GeminiInteractionsBackend)
    step = {"type": "function_call", "call_id": "c9", "id": "x", "name": "act", "arguments": '{"lines": ["wait 1"]}'}
    (ev,) = b._map({"event_type": "step.start", "step": step}, {})
    assert ev.args == {"lines": ["wait 1"]} and ev.call_id == "c9"
    (ev,) = b._map({"event_type": "function_call", "name": "act", "arguments": "[1]"}, {})
    assert isinstance(ev.args, dict)


def test_an_update_key_that_is_not_text_is_a_message(tmp_path):
    """freefall 3128."""
    path = tmp_path / "keys.json"
    path.write_text(json.dumps({"keys": [{"ed25519": 7}]}), encoding="utf-8")
    with pytest.raises(update.UpdateError):
        update.load_keys(path)


def test_models_prints_every_row_on_a_narrow_code_page(monkeypatch):
    """freefall 3106: the list stopped at the first name it could not write."""
    from types import SimpleNamespace

    from openpa import catalog

    rows = [SimpleNamespace(id=i, vision=True, tools=True, tested=False) for i in ("a", "模型", "z")]
    cat = SimpleNamespace(vendor="openrouter", models=rows, date="d", source="s", filtered=lambda **_: rows)
    monkeypatch.setattr(catalog, "load", lambda *a, **k: cat)
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252", write_through=True))
    assert cli.main(["models", "--provider", "openrouter"]) == 0
    assert b"openrouter:z" in raw.getvalue()


def test_an_event_split_over_several_data_lines_is_read(monkeypatch):
    """freefall 3134."""
    import httpx

    from openpa.providers import _http
    from openpa.providers.base import Message
    from openpa.providers.openai_responses import OpenAIResponses

    body = (
        'data: {"type": "response.output_text.delta",\ndata:  "delta": "wait 5"}\n\n'
        'data: {"type": "response.completed", "response": {}}\n\n'
    )
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})
        )
    )
    monkeypatch.setattr(_http, "client", lambda *_a: client)

    async def run():
        p = OpenAIResponses(model="m", api_key="test")
        return "".join([c async for c in p.stream([Message("user", "hi")])])

    assert asyncio.run(run()) == "wait 5"


@pytest.mark.parametrize("bad", [1.9, True, "99999999999999999999999", 2**70, "x", None, [1]])
def test_an_odd_task_id_never_changes_a_task(bad):
    """freefall 2406: 1.9 closed task 1, a huge id raised."""

    async def run():
        s = Session(Config(provider="fake:demo", decider="fake", stt="fake"))
        t = s.tasks.add("keep me", activate=True)
        with pytest.raises(ValueError, match="unknown task"):
            await s.receive(json.dumps({"type": "task.dismiss", "data": {"task_id": bad}}))
        assert s.tasks.get(t.id).status == "active"
        await s.close()

    asyncio.run(run())


class Failing:
    """The database, with one statement or commit that fails."""

    def __init__(self, db, word):
        self.db, self.word, self.left = db, word, 1

    def __getattr__(self, name):
        return getattr(self.db, name)

    def __enter__(self):
        return self.db.__enter__()

    def __exit__(self, *exc):
        return self.db.__exit__(*exc)

    def commit(self):
        if self.word == "commit":
            raise sqlite3.OperationalError("disk full")
        self.db.commit()

    def execute(self, sql, *a):
        if self.word in sql and "INSERT INTO tasks" in sql:
            self.left -= 1
            if self.left < 0:
                raise sqlite3.OperationalError("disk full")
        return self.db.execute(sql, *a)


def test_a_rejected_list_leaves_no_task_behind():
    """freefall 3274: its first items stayed in the task list."""
    store = TaskStore(":memory:")
    store.db = Failing(store.db, "INSERT INTO tasks")
    with pytest.raises(sqlite3.OperationalError):
        store.add_many(["one", "two", "three"])
    assert store.list() == []


def test_a_note_that_was_not_committed_is_not_saved_by_the_next_write():
    """freefall 3168."""
    store = TaskStore(":memory:")
    t = store.add("a task", activate=True)
    db = store.db
    db.execute("CREATE TRIGGER no BEFORE INSERT ON notes BEGIN SELECT RAISE(FAIL, 'full'); END")
    with pytest.raises(sqlite3.Error):
        store.note_for(t.id, "lost")
    assert not db.in_transaction


def test_flush_ends_the_utterance_completely():
    """freefall 3160: the next sound opened a new request at once."""
    loud, quiet = b"\x00\x20" * 640, bytes(1280)
    vad = EnergyVAD(rate=16000)
    for _ in range(5):
        vad.feed(loud)
    assert vad.flush()
    assert vad.feed(quiet) == [] and vad.feed(loud) == []
    assert vad._peak_db > -120.0 and len(vad._pre) == 2


def test_local_whisper_prepares_the_sound_outside_the_event_loop(monkeypatch):
    """freefall 3282: a stop waited until the conversion was over."""
    import threading

    from openpa.audio import sources, stt

    seen = []
    monkeypatch.setattr(sources, "resample", lambda pcm, *_: seen.append(threading.current_thread()) or pcm)
    w = stt.LocalWhisper("m", base_url="http://127.0.0.1:9/v1")

    async def run():
        with pytest.raises(stt.LocalSpeechError):
            await w.transcribe(bytes(320), 16000)
        assert seen and seen[0] is not threading.current_thread()

    asyncio.run(run())


def test_the_windows_greeting_does_not_load_the_planner(monkeypatch):
    """freefall 3229: on a slow PC the client gave up waiting for it."""
    from openpa.server import session as mod

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    async def run():
        s = Session(Config(provider="openai:gpt-6", decider="fake", stt="fake"))
        out = {}
        real = mod.load_task_modules
        monkeypatch.setattr(mod, "load_task_modules", lambda: out.setdefault("loaded", list(out)) and None or real())

        async def emit(kind, **data):
            out.setdefault(kind, data)

        s.emit = emit
        await s.create({"platform": "windows", "capabilities": []})
        assert "session.created" in out.get("loaded", ["session.created"])
        assert out["session.created"]["missing_key_env"] == "OPENAI_API_KEY"

    asyncio.run(run())


assert base64
