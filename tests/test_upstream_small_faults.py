"""Small bugs reported against Freefall that were still in this copy: wrong
messages, lost text, and odd files or addresses that stopped a feature."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import time
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace

import pytest

from openpa import app_notes, app_status, catalog, cli, datadir, draw, privacy
from openpa.audio import sources, stt
from openpa.capture.displays import display_at
from openpa.commands import Command, parse_line
from openpa.config import Config, _service
from openpa.decide.local import imperative
from openpa.live import fallbacks
from openpa.open_links import instant_link
from openpa.providers.base import ProviderError, parse_retry_after
from openpa.server import routines
from openpa.server.dispatch import stale
from openpa.tasks import TaskStore
from openpa.types import Frame


def test_claude_and_google_are_the_same_services_as_their_other_names():
    """freefall 1727: `claude:` lost the model of the config file."""
    assert _service("claude:x") == _service("anthropic:x")
    assert _service("google:x") == _service("gemini:x")


def test_gemini_live_keeps_its_fallback_for_a_models_name():
    """freefall 1734."""
    assert fallbacks("gemini-live:models/gemini-live-1") == fallbacks("gemini-live:gemini-live-1") != ()


@pytest.mark.parametrize(
    "text", ["I don't see it", "3 emails are unread", "42", "2.5 GB is free", "it's 5 o'clock, don't wait"]
)
def test_an_answer_without_quotes_keeps_its_words(text):
    """freefall 2968, 3449."""
    p = parse_line(f"answer {text}", width=128, height=96)
    assert isinstance(p, Command) and p.args["text"] == text


@pytest.mark.parametrize("line", ["answer 10 20", 'answer 500 20 "Here"', 'answer 10 "Here"'])
def test_an_answer_with_a_broken_place_is_still_refused(line):
    assert not isinstance(parse_line(line, width=128, height=96), Command)


def test_an_answer_that_is_only_a_link_is_refused():
    """freefall 3148."""
    assert isinstance(draw._text('"[](https://example.org)"', "answer"), draw.Bad)


def test_a_bad_rate_does_not_destroy_the_recording(tmp_path):
    """freefall 1791."""
    path = tmp_path / "a.wav"
    sources.write_wav(path, bytes(320), 16000)
    before = path.read_bytes()
    with pytest.raises(ValueError):
        sources.write_wav(path, bytes(320), 2**32)
    assert path.read_bytes() == before


def test_a_failed_turn_counts_the_commands_that_ran():
    """freefall 1637."""
    from test_brain import make

    async def stream(*_a, **_k):
        yield "move 10 10\n"
        await asyncio.sleep(0.2)
        raise ProviderError("the server went away")

    b = make("", dry_run=True, verify_done=False)[0]
    b.provider.stream = stream
    result = asyncio.run(b.run("look around"))
    assert result.status == "error" and result.commands == 1


def test_gemini_gives_the_retry_room_to_think():
    """freefall 2527."""
    from openpa.providers import gemini

    payload = gemini.build_payload([], [], 800, {"thinkingBudget": 0})
    assert payload["generationConfig"]["maxOutputTokens"] == 800
    assert gemini._drop_thinking_for_retry(payload, ProviderError("HTTP 400 from x"), 800)
    assert payload["generationConfig"]["maxOutputTokens"] == 800 + gemini.THINKING_HEADROOM


def test_a_copy_is_cut_from_its_own_picture_and_is_never_stale():
    """freefall 2715."""
    from io import BytesIO

    from PIL import Image

    def shot(color, t):
        buf = BytesIO()
        Image.new("RGB", (100, 100), color).save(buf, "JPEG")
        return Frame(buf.getvalue(), 100, 100, t)

    frame, newer = shot("red", 0.0), shot("blue", 9.0)
    assert not stale(parse_line("copy 1 1 50 50"), frame, newer, 10.0)


def test_the_run_record_keeps_its_result_after_done_was_typed(tmp_path):
    """freefall 3046."""
    from openpa.clock import SessionClock
    from openpa.telemetry import Telemetry
    from openpa.typed_text import remember

    remember("done")
    t = Telemetry(tmp_path, SessionClock())
    t.event("run_done", status="done", summary="ok")
    t.close()
    assert json.loads(t.path.read_text(encoding="utf-8").splitlines()[-1])["status"] == "done"


def test_keep_going_is_not_counted_as_a_task(monkeypatch, capsys):
    """freefall 3047."""
    monkeypatch.setattr(cli, "run_task", lambda *a, **k: 0, raising=False)
    args = []
    for i in range(20):
        args += ["--text", f"task {i}"]
    seen = []
    monkeypatch.setattr(cli.asyncio, "run", lambda co: (co.close(), seen.append(1), 0)[-1])
    cli.main(["run", *args, "--text", "keep going if one fails", "--dry-run"])
    assert "at most" not in capsys.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="? is not allowed in a Windows path")
def test_a_data_folder_with_url_characters_is_readable(tmp_path):
    """freefall 3122."""
    folder = tmp_path / "a#b?c%20d"
    folder.mkdir()
    TaskStore(folder / "tasks.sqlite").close()
    assert datadir._tasks_problem(folder / "tasks.sqlite") == ""


def test_a_routine_is_found_in_either_unicode_spelling():
    """freefall 3138."""
    assert routines._key("Cafe\u0301") == routines._key("CAFÉ")


def test_request_words_are_found_in_either_unicode_spelling():
    """freefall 3153."""
    assert imperative("öffne den Kalender") and imperative("o\u0308ffne den Kalender")


def test_a_busy_drawing_is_reported_as_failed_and_error_text_is_not():
    """freefall 3147."""
    from openpa.live.agent import drawn

    assert not drawn(['say "x" (busy: another action is running)'])
    assert not drawn(["answer (not drawn: too many)"])
    assert drawn(['answer "access denied, an error" (ok)'])


def test_only_the_covered_pixels_are_left_out():
    """freefall 3152."""
    from PIL import Image

    g = Image.new("L", (40, 40), 0)
    g.putpixel((26, 20), 255)  # first column after 10 + 10 + pad 6
    assert privacy._lit_outside_rects(g, [[10, 10, 10, 10]]) > 0


def test_a_port_makes_a_name_an_address():
    """freefall 3156."""
    assert instant_link("example.app:8443") == "https://example.app:8443"
    assert instant_link("Notes.app") is None


def test_no_displays_means_none(monkeypatch):
    """freefall 3157."""
    monkeypatch.setattr("openpa.capture.displays.list_displays", lambda: pytest.fail("asked again"))
    assert display_at(1, 1, []) is None


def test_a_local_speech_address_drops_its_query():
    """freefall 3162."""
    assert stt.loopback_url("http://127.0.0.1:8080/v1?key=a#b") == "http://127.0.0.1:8080/v1"


@pytest.mark.parametrize("base", ["https://api.deepseek.com", "https://api.deepseek.com/v1", "https://x.example/v1/"])
def test_deepseek_speech_has_one_v1(base):
    """freefall 3275."""
    url = stt.DeepSeekTranscription("k", base).endpoint()
    assert url.endswith("/v1/tools/asr") and url.count("/v1") == 1


def test_each_custom_server_has_its_own_model_list(tmp_path):
    """freefall 3267."""
    one, two = Config(data_dir=str(tmp_path)), Config(data_dir=str(tmp_path))
    two.base_urls = {**two.base_urls, "openrouter": "https://proxy.example/v1"}
    assert catalog.cache_path(one, "openrouter").name == "openrouter.json"
    assert catalog.cache_path(two, "openrouter") != catalog.cache_path(one, "openrouter")


def test_a_capability_that_is_an_object_is_not_a_capability():
    """freefall 3448."""
    m = catalog._openrouter(
        {"id": "a/b", "architecture": {"input_modalities": {"image": False}}, "supported_parameters": {"tools": False}}
    )
    assert not m.vision and not m.tools
    m = catalog._vercel({"id": "a/b", "tags": {"vision": False, "tool-use": False}})
    assert not m.vision and not m.tools


def test_retry_after_can_be_a_date():
    """freefall 3450."""
    assert 50 < parse_retry_after(formatdate(time.time() + 60, usegmt=True)) <= 60
    assert parse_retry_after(formatdate(time.time() - 60, usegmt=True)) is None
    assert parse_retry_after("soon") is None and parse_retry_after("3") == 3


def test_dexter_uses_the_same_limit_for_one_and_two_clicks():
    """freefall 3369."""
    from openpa.point.gestures import presses_twice

    at = [[0, 0, v, 0, 0] for v in (0.5, 0.0, 0.5)]
    assert not presses_twice(at, 0.5) and presses_twice([[0, 0, v, 0, 0] for v in (0.9, 0, 0.9)], 0.5)


def test_a_permission_check_from_the_future_is_not_just_now():
    """freefall 3371."""
    assert "clock" in app_status._age("2030-01-01T00:00:00Z", 1_700_000_000.0)


def test_a_status_field_cannot_add_rows(tmp_path):
    """freefall 3406."""
    status = {
        "version": 1,
        "checked_at": "2026-01-01T00:00:00Z",
        "screen_recording": True,
        "accessibility": True,
        "microphone": "allowed",
        "app_path": "/Applications/OpenPA.app\n  Microphone  ok",
        "talk_shortcut_problem": "taken\n  Accessibility     ok",
    }
    path = tmp_path / "readiness.json"
    path.write_text(json.dumps(status), encoding="utf-8")
    lines, _ = app_status.report(app_status.read_status(path), None, 1_800_000_000.0)
    assert all("\n" not in row for row in lines) and any("NOT WORKING" in row for row in lines)


def test_notes_are_read_by_task_through_an_index(tmp_path):
    """freefall 3404."""
    store = TaskStore(tmp_path / "t.sqlite")
    plan = store.db.execute("EXPLAIN QUERY PLAN SELECT id, text FROM notes WHERE task_id=1 ORDER BY id DESC").fetchall()
    store.close()
    assert "notes_by_task" in str(plan)


def test_notes_for_a_greek_app_are_found_by_its_file_name():
    """freefall 3425."""
    assert app_notes.app_key("ΦΩΣ.app") == app_notes.app_key("ΦΩΣ")


def test_unfinished_tasks_are_one_short_line_in_the_prompt():
    """freefall 3429: a pasted resume went out again in every prompt."""
    store = TaskStore(":memory:")
    store.add("fill the form\n" + "private line\n" * 200, activate=True)
    store.add("now", activate=True)
    text = store.summary(current="now")
    assert "private line" not in text and len(text) < 200 and "[active] now" in text
    assert "private line" in store.summary() or len(store.summary()) < 200


def test_the_greeting_names_the_real_version():
    """freefall 3440."""
    from openpa import __version__
    from openpa.server.session import Session

    async def run():
        s = Session(Config(provider="fake:demo", decider="fake", stt="fake"))
        seen = {}

        async def emit(kind, **data):
            seen.setdefault(kind, data)

        s.emit = emit
        await s.create({"platform": "macos", "capabilities": []})
        assert seen["session.created"]["brain"] == f"openpa/{__version__}"
        await s.close()

    asyncio.run(run())


def test_listing_tasks_does_not_end_a_running_local_dry_run(monkeypatch, tmp_path):
    """freefall 2630."""
    from openpa.mcp import Bridge

    async def run():
        b, closed = Bridge(), []

        async def local_call(op, **_):
            return "local"

        async def close():
            closed.append(1)

        class Reader:
            async def readline(self):
                return b'{"value": "app"}\n'

        writer = SimpleNamespace(write=lambda _: None, drain=lambda: asyncio.sleep(0), close=lambda: None)

        async def connect(*_a, **_k):
            return Reader(), writer

        monkeypatch.setattr(asyncio, "open_unix_connection", connect, raising=False)
        monkeypatch.setattr(sys, "platform", "darwin")
        b.local = SimpleNamespace(turn_busy=lambda: True, call=local_call, close=close)
        b.close = close
        assert await b.call("tasks") == "local" and not closed

    asyncio.run(run())


def test_cancelled_live_calls_are_remembered_up_to_the_same_limit():
    """freefall 3370."""
    from openpa.live.agent import LiveAgent

    a = LiveAgent.__new__(LiveAgent)
    a._answered = {}
    for i in range(200):
        a._remember(f"c{i}", {"ok": False})
    assert len(a._answered) == 64


assert sqlite3


def test_every_text_file_is_read_as_utf8():
    """freefall 2334: Windows reads with the code page of the computer."""
    src = Path(__file__).parent.parent / "src" / "openpa"
    bare = [f"{p.name}" for p in src.rglob("*.py") if ".read_text()" in p.read_text(encoding="utf-8")]
    assert bare == []


def test_replay_shows_the_error_of_a_failed_run(tmp_path, capsys):
    """freefall 1808."""
    log = tmp_path / "run.jsonl"
    log.write_text(json.dumps({"type": "run_done", "t": 1.0, "status": "error", "error": "no key"}) + "\n")
    cli.main(["replay", str(log)])
    assert "error: no key" in capsys.readouterr().out


@pytest.mark.parametrize(
    "line, text",
    [
        ('type "She said “yes”, it’s fine"', "She said “yes”, it’s fine"),  # freefall 1768
        ("type “it’s fine”", "it’s fine"),
        ("type “smart quotes”", "smart quotes"),
        ('type "plain"', "plain"),
    ],
)
def test_curly_quotes_inside_the_text_stay(line, text):
    cmd = parse_line(line)
    assert isinstance(cmd, Command) and cmd.args["text"] == text


def test_a_line_after_curly_quotes_is_still_refused():
    assert not isinstance(parse_line("type “a” press return"), Command)


def test_a_text_only_gemma_is_not_picked():  # freefall 1806
    from openpa.first_model import vision_model

    assert vision_model(["gemma3:1b", "gemma3:270m-it-qat", "library/gemma3:1b-it-q4_K_M"]) is None
    assert vision_model(["gemma3:1b", "gemma3:12b"]) == "gemma3:12b"
    assert vision_model(["gemma3"]) == "gemma3"


def test_erasing_an_area_frees_kept_places():  # freefall 2717
    budget = draw.DrawBudget(per_turn=99, per_window=99)
    keep = [Command("box", {"keep": True}, "box") for _ in range(budget.max_kept)]
    assert [budget.check(c, i) for i, c in enumerate(keep)] == [None] * len(keep)
    assert budget.check(keep[0], 50)
    assert budget.check(Command("erase", {"x": 0, "y": 0, "w": 9, "h": 9}, "erase 0 0 9 9"), 51) is None
    assert budget.check(keep[0], 52) is None
