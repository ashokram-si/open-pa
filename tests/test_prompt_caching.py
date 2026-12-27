"""The rules at the start of every planner request are the same each turn, so
Anthropic is asked to keep them ready (docs: prompt caching). Only the rules:
never the task, the button list or the picture. What a cached request costs is
counted in full, so the daily limit holds.
"""

import json

import pytest
from fake_ai import KEY, KEY_ENVS, fake_ai, reply
from test_routed_provider import run, setup

from openpa import route_settings
from openpa.brain.prompt import build_context, system_prompt
from openpa.providers.anthropic import build_payload
from openpa.providers.base import Frame, Message
from openpa.providers.openrouter import OpenRouterProvider

MSGS = [Message("system", "the rules"), Message("user", "delete the draft to Erin")]
IMAGE = Frame(b"\xff\xd8jpeg", 1280, 800, 0.0)
MARK = {"type": "ephemeral"}


@pytest.fixture
def ai(monkeypatch):
    for name in KEY_ENVS:
        monkeypatch.setenv(name, KEY)
    with fake_ai() as fake:
        yield fake


def marks(payload) -> int:
    return json.dumps(payload).count("cache_control")


def test_only_the_rules_are_marked():
    p = build_payload("claude-haiku-5-5", MSGS, [IMAGE], 100)
    assert p["system"] == [{"type": "text", "text": "the rules", "cache_control": MARK}]
    assert marks(p) == 1 and marks(p["messages"]) == 0
    assert "system" not in build_payload("claude-haiku-5-5", MSGS[1:], [], 100)


def test_openrouter_marks_them_for_claude_only_and_still_denies_data_collection():
    p = OpenRouterProvider("anthropic/claude-haiku-5.5", "k", "http://x").payload(MSGS, [IMAGE], 100)
    assert p["messages"][0] == {
        "role": "system",
        "content": [{"type": "text", "text": "the rules", "cache_control": MARK}],
    }
    assert marks(p) == 1 and p["provider"] == {"data_collection": "deny"}
    for model in ("google/gemma-4-31b-it:free", "openai/gpt-5.2"):
        p = OpenRouterProvider(model, "k", "http://x").payload(MSGS, [IMAGE], 100)
        assert marks(p) == 0 and p["messages"][0]["content"] == "the rules"


def test_the_rules_do_not_change_from_turn_to_turn():
    """Anything that changes belongs in the user's message, or the start of
    the request would never be the same twice."""
    a, b = (system_prompt("norm1000", elements=True, platform="macos") for _ in range(2))
    assert a == b
    words = build_context.__code__.co_varnames
    assert {"task", "confirmed", "feedback", "elements"} <= set(words)


def _usage(**cached):
    return {"input_tokens": 100, **cached}


@pytest.mark.parametrize(
    "usage, total, paid",
    [
        (_usage(), 100, 100),
        (_usage(cache_creation_input_tokens=1000, cache_read_input_tokens=0), 1100, 1350),
        (_usage(cache_creation_input_tokens=0, cache_read_input_tokens=1000), 1100, 200),
        (_usage(cache_creation_input_tokens=None), 100, 100),
    ],
)
def test_cached_tokens_are_counted_and_the_day_is_charged_for_them(ai, tmp_path, usage, total, paid, monkeypatch):
    plain = reply("/v1/messages", 'done "ok"\n')
    plain[0]["message"]["usage"] = usage
    monkeypatch.setattr("fake_ai.reply", lambda *a, **k: plain)
    cfg = setup(ai, tmp_path, accept=("anthropic",))
    _, provider, _ = run(cfg)
    assert provider.timing.input_tokens == total and provider.timing.paid_input == paid
    asked, usd = route_settings.open_ledger(cfg).used("anthropic")
    assert asked == 1 and usd == pytest.approx((paid * 1 + 10 * 2) / 1e6)  # $1 in, $2 out per million


def test_the_guess_before_sending_covers_a_first_write(ai, tmp_path):
    """The day's limit is checked against a guess that is never below the bill."""
    cfg = setup(ai, tmp_path, accept=("anthropic",))
    _, provider, _ = run(cfg)
    body = ai.posts[0][2]
    text = sum(
        len(b["text"].encode()) for m in [body["system"], body["messages"][0]["content"]] for b in m if "text" in b
    )
    assert provider._estimate >= 1.25 * (text // 3) * 1.0 / 1e6
