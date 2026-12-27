"""The user's AI list in charge of the planner (`--provider routes:`).

A failure is forced at every point of a request. Whatever happens: a provider
that was not accepted is never asked, nothing that ran is ever planned again,
the limits hold, and every request is counted, retries and refusals too. Real
adapters against a fake server on loopback, the real loop, no real input.
"""

import asyncio
import itertools
import json

import pytest

from fake_ai import (
    BAD_KEY, BUSY, DAY_OVER, DOWN, DROP, ERROR_LATE, HALF, KEY, KEY_ENVS, NO_CREDIT, fake_ai,
)  # fmt: skip
from openpa import route_settings
from openpa.decide.fake import FakeDecider
from openpa.providers import get_provider, openrouter_free
from openpa.providers._http import aclose_all
from openpa.providers.base import ProviderError, StreamTiming
from openpa.providers.routed import SAVE_REQUESTS, RoutedProvider, session_config
from openpa.routes import Ledger
from test_brain import _clicks, _live

CLICK = "click 100 200\n"
DONE = 'done "ok"\n'
FAILURES = {
    "bad key": BAD_KEY,
    "no credit": NO_CREDIT,
    "busy": BUSY,
    "day over": DAY_OVER,
    "down": DOWN,
    "dropped": DROP,
    "half": HALF,
    "error late": ERROR_LATE,
}


@pytest.fixture
def ai(monkeypatch):
    for name in KEY_ENVS:
        monkeypatch.setenv(name, KEY)
    openrouter_free._busy.clear()
    with fake_ai() as fake:
        yield fake
    openrouter_free._busy.clear()


def setup(ai, tmp_path, *, accept=("anthropic", "gemini"), limit=1.0, order=("anthropic", "gemini", "deepseek")):
    """Three paid providers, all turned on, `accept` of them accepted."""
    cfg = ai.config(tmp_path, provider="routes:")
    s = route_settings.open_settings(cfg)
    s.change("openrouter", enabled=False)
    for rid in order:
        extra = {"tier": "paid"} if rid == "gemini" else {}
        s.change(rid, enabled=True, usd_per_day=limit, usd_in=1.0, usd_out=2.0, **extra)
    s.change(order=list(order))
    ledger = route_settings.open_ledger(cfg)
    for rid in accept:
        ledger.accept(route_settings.one(rid, s.rows[rid], cfg).route)
    return cfg


def vendor(path: str) -> str:
    return (
        "anthropic" if path.endswith("/messages") else "gemini" if "streamGenerateContent" in path else "deepseek"
        if path == "/chat/completions" else "openrouter"
    )  # fmt: skip


def run(cfg, *, max_turns=6, task="open the report", before=None, brain_hook=None):
    brain, _, backend, _ = _live(
        "", decider=FakeDecider({"risk": 0, "step_done": 0.99}), max_turns=max_turns, early_done_threshold=None
    )
    brain.provider = provider = get_provider("routes:", cfg)

    async def no_wait(_s):
        pass

    brain._blip_sleep = no_wait
    if brain_hook:
        brain_hook(brain)

    async def go():
        try:
            return await brain.run(task)
        finally:
            await aclose_all()

    return asyncio.run(go()), provider, backend


def used(cfg, rid):
    return route_settings.open_ledger(cfg).used(rid)[0]


# ------------------------------------------------------------ the usual way
def test_the_first_accepted_provider_does_the_whole_task(ai, tmp_path):
    cfg = setup(ai, tmp_path)
    ai.script = [CLICK, DONE]
    result, provider, backend = run(cfg)
    assert result.status == "done" and _clicks(backend) == 1
    assert [vendor(p) for p, _, _ in ai.posts] == ["anthropic", "anthropic"]
    assert used(cfg, "anthropic") == 2 and used(cfg, "gemini") == 0
    # The estimate was replaced by what the reply said: 2 x (100 in, 10 out).
    assert route_settings.open_ledger(cfg).used("anthropic")[1] == pytest.approx(2 * (100 * 1 + 10 * 2) / 1e6)
    assert route_settings.open_ledger(cfg).usual_task() == 2


def test_the_users_order_decides(ai, tmp_path):
    cfg = setup(ai, tmp_path, order=("gemini", "anthropic"))
    run(cfg)
    assert vendor(ai.posts[0][0]) == "gemini"


# ------------------------------------------------------------ failures at every point
@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("turn", [1, 2, 3])
def test_a_failure_at_any_turn_never_repeats_an_action_or_asks_a_stranger(failure, turn, ai, tmp_path):
    cfg = setup(ai, tmp_path)
    clicks = ["click 100 200\n", "click 300 400\n", "click 500 600\n"]
    # Good replies up to the failure, then this provider fails for good.
    ai.script = clicks[: turn - 1]
    ai.default = lambda path: DONE if vendor(path) == "gemini" else FAILURES[failure]
    result, provider, backend = run(cfg)
    asked = [vendor(p) for p, _, _ in ai.posts]
    assert "deepseek" not in asked and "openrouter" not in asked, "never accepted, never asked"
    # "half" hands on the one click of the broken reply, too: once, or not at all.
    assert _clicks(backend) in ((turn - 1, turn) if failure == "half" else (turn - 1,)), "each click at most once"
    assert used(cfg, "anthropic") == asked.count("anthropic") and used(cfg, "gemini") == asked.count("gemini")
    if failure == "half":
        # A line of this turn was handed on: nobody plans it again.
        assert asked.count("gemini") == 0 and result.status == "paused"
    elif turn == 1:
        assert result.status == "done" and asked[-1] == "gemini", result.error
    else:
        # The task had done something: it pauses instead of changing hands.
        assert "gemini" not in asked and result.status == "paused"
        assert len(result.progress) == turn - 1
        assert "Continue the task to go on with Gemini" in result.error or "Google" in result.error
    assert KEY not in (result.error or "")


@pytest.mark.parametrize("failure", FAILURES)
def test_with_nobody_else_accepted_the_task_ends_and_says_why(failure, ai, tmp_path):
    cfg = setup(ai, tmp_path, accept=("anthropic",))
    ai.default = FAILURES[failure]
    result, _, backend = run(cfg)
    assert {vendor(p) for p, _, _ in ai.posts} == {"anthropic"} and len(ai.posts) <= 2
    assert result.status in ("error", "paused") and "Anthropic" in result.error
    assert _clicks(backend) <= (failure == "half")


def test_a_blip_gets_one_more_try_and_both_are_counted(ai, tmp_path):
    cfg = setup(ai, tmp_path)
    ai.script = [BUSY, DONE]
    result, *_ = run(cfg)
    assert result.status == "done" and [vendor(p) for p, _, _ in ai.posts] == ["anthropic"] * 2
    assert used(cfg, "anthropic") == 2


def test_nobody_accepted_means_nothing_is_sent(ai, tmp_path):
    cfg = setup(ai, tmp_path, accept=())
    result, *_ = run(cfg)
    assert ai.asked == [] and result.status == "error" and "haven't allowed it yet" in result.error


def test_consent_taken_back_during_a_task_stops_the_next_request(ai, tmp_path):
    cfg = setup(ai, tmp_path, accept=("anthropic",))

    def answer(path):
        route_settings.open_ledger(cfg).withdraw("anthropic")
        return CLICK

    ai.script = [answer]
    result, _, backend = run(cfg)
    assert len(ai.posts) == 1 and _clicks(backend) == 1 and result.status == "paused"


# ------------------------------------------------------------ limits
def test_the_spending_limit_stops_the_next_request_and_keeps_the_work(ai, tmp_path):
    cfg = setup(ai, tmp_path, accept=("anthropic",), limit=0.05)
    s = route_settings.open_settings(cfg)
    s.change("anthropic", usd_in=10.0, usd_out=10.0)  # a turn is guessed at over $0.10
    result, *_ = run(cfg)
    assert ai.posts == [] and "spending limit is reached" in result.error
    s.change("anthropic", usd_in=1.0, usd_out=1.0)

    def costly(path):
        route_settings.open_ledger(cfg).count("anthropic", 0.049, 0)
        return CLICK

    ai.script = [costly]
    result, _, backend = run(cfg)
    assert len(ai.posts) == 1 and _clicks(backend) == 1
    assert result.status == "paused" and result.progress and "spending limit is reached" in result.error


def test_an_unknown_price_or_no_limit_means_not_asked(ai, tmp_path):
    cfg = setup(ai, tmp_path, accept=("anthropic",))
    s = route_settings.open_settings(cfg)
    s.change("anthropic", model="new/model-nobody-priced")
    result, *_ = run(cfg)
    assert ai.posts == [] and "its price isn't known" in result.error
    s.change("anthropic", usd_in=1.0, usd_out=1.0, usd_per_day=None)
    result, *_ = run(cfg)
    assert ai.posts == [] and "no spending limit yet" in result.error


def test_the_cost_is_written_down_before_a_request_and_a_lost_reply_keeps_it(ai, tmp_path):
    cfg = setup(ai, tmp_path, accept=("anthropic",))
    seen = []

    def look(path):
        seen.append(json.loads((tmp_path / "data" / "routes.json").read_text())["days"])
        return HALF

    ai.script = [look]
    run(cfg)
    before = next(iter(seen[0].values()))["anthropic"]
    assert before["requests"] == 1 and before["usd"] > 0
    assert route_settings.open_ledger(cfg).used("anthropic") == (1, pytest.approx(before["usd"]))


def free(ai, tmp_path, per_day=50):
    cfg = ai.config(tmp_path, provider="routes:")
    s = route_settings.open_settings(cfg)
    s.change("openrouter", requests_per_day=per_day)
    route_settings.open_ledger(cfg).accept(route_settings.one("openrouter", s.rows["openrouter"], cfg).route)
    return cfg


def test_free_requests_run_out_mid_task_then_it_goes_on_with_another(ai, tmp_path):
    cfg = free(ai, tmp_path, per_day=2)
    ai.script = [CLICK, "click 300 400\n"]
    result, _, backend = run(cfg)
    assert result.status == "paused" and _clicks(backend) == 2 and len(ai.posts) == 2
    assert "free requests are used up" in result.error and "00:00 UTC" in result.error
    assert len(result.progress) == 2
    # The next run (after "continue") goes to the other accepted provider at once.
    s = route_settings.open_settings(cfg)
    s.change("deepseek", enabled=True, usd_per_day=1, usd_in=1.0, usd_out=1.0)
    route_settings.open_ledger(cfg).accept(route_settings.one("deepseek", s.rows["deepseek"], cfg).route)
    result, *_ = run(cfg)
    assert result.status == "done" and vendor(ai.posts[-1][0]) == "deepseek"


def test_the_next_day_starts_at_zero(tmp_path):
    now = [1_800_000_000.0]
    ledger = Ledger(tmp_path / "routes.json", clock=lambda: now[0])
    from openpa.routes import FREE, Route, Router

    r = Route("openrouter", "OpenRouter", FREE, requests_per_day=1)
    ledger.accept(r)
    ledger.count("openrouter")
    ledger.server_says_empty(r)
    assert Router([r], ledger).choose().route is None
    now[0] += 86400
    assert Router([r], ledger).choose().route == r


def test_a_busy_free_model_gives_the_turn_to_the_next_and_429s_are_counted(ai, tmp_path):
    cfg = free(ai, tmp_path)
    ai.script = [BUSY, DONE]
    result, *_ = run(cfg)
    models = [b["model"] for _, _, b in ai.posts]
    assert result.status == "done" and len(set(models)) == 2 and all(m.endswith(":free") for m in models)
    assert used(cfg, "openrouter") == 2


def test_every_free_model_busy_says_so_honestly(ai, tmp_path):
    cfg = free(ai, tmp_path)
    ai.default = BUSY
    result, *_ = run(cfg)
    assert result.status == "error" and "busy" in result.error
    assert "Free models are often busy or slow" in result.error and "Settings > Models" in result.error
    assert used(cfg, "openrouter") == len(ai.posts), "every request is counted"
    asked = [b["model"] for _, _, b in ai.posts]
    assert asked == [m.id for m in openrouter_free.models() if m.vision], "no element list: no text-only model"


def test_the_day_limit_told_by_the_server_closes_the_provider_for_today(ai, tmp_path):
    cfg = free(ai, tmp_path)
    ai.default = DAY_OVER
    run(cfg)
    assert len(ai.posts) == 1
    result, *_ = run(cfg)
    assert len(ai.posts) == 1 and "used up" in result.error


def test_a_limited_provider_is_asked_for_several_steps_and_a_paid_one_is_not(ai, tmp_path):
    cfg = free(ai, tmp_path)
    run(cfg)
    assert SAVE_REQUESTS in str(ai.posts[0][2]["messages"])
    paid = setup(ai, tmp_path / "paid")
    run(paid)
    assert SAVE_REQUESTS not in str(ai.posts[-1][2])


def test_a_warning_before_a_task_that_may_run_out(ai, tmp_path):
    cfg = free(ai, tmp_path, per_day=8)
    assert get_provider("routes:", cfg).warning() == ""
    route_settings.open_ledger(cfg).count("openrouter", requests=5)
    assert "3 free requests left today. A task usually takes 6" in get_provider("routes:", cfg).warning()


# ------------------------------------------------------------ nothing goes around the list
def test_the_safety_check_stays_on_this_computer(tmp_path):
    from openpa.config import Config

    cfg = Config(provider="routes:", decider="openai:gpt-6-luna", pointer="openrouter:x/y")
    cfg.allowed_providers, cfg.allowed_deciders = ["openai:gpt-6-luna"], ["openai:gpt-6-luna"]
    got = session_config(cfg)
    assert got.decider == "local" and got.pointer == "" and not got.allowed_providers and not got.allowed_deciders
    same = Config(provider="openrouter:free", decider="openai:gpt-6-luna")
    assert session_config(same) is same


def test_no_key_in_the_files_or_the_repr(ai, tmp_path):
    cfg = setup(ai, tmp_path)
    ai.default = BAD_KEY
    result, provider, _ = run(cfg)
    files = "".join(p.read_text(errors="replace") for p in (tmp_path / "data").rglob("*") if p.is_file())
    for text in (files, repr(provider), repr(result), repr(provider.settings), repr(provider.built)):
        assert KEY not in text


# ------------------------------------------------------------ every short story of failures
class Story:
    """A provider that plays one outcome per call."""

    name, supports_images, supports_audio_in, coordinate_space = "story", True, False, "pixels"
    on_request = None

    def __init__(self, rid, log, outcomes):
        self.rid, self.log, self.outcomes, self.timing = rid, log, outcomes, StreamTiming()

    async def stream(self, messages, **kw):
        self.timing = StreamTiming()
        if self.on_request:
            self.on_request()
        self.log.append(self.rid)
        what = next(self.outcomes, "done")
        if what == "blip":
            raise ProviderError("HTTP 503 from x: down", status=503)
        if what == "dead":
            raise ProviderError("HTTP 401 from x: no", status=401)
        if what == "ran then blip":
            yield f"click {100 + 10 * len(self.log)} 200\n"
            await asyncio.sleep(0.05)
            raise ProviderError("HTTP 503 from x: down", status=503)
        yield f"click {100 + 10 * len(self.log)} 200\n" if what == "click" else DONE


@pytest.mark.parametrize("story", itertools.product(["click", "blip", "dead", "ran then blip"], repeat=3))
def test_all_short_stories(story, tmp_path, monkeypatch, ai):
    cfg = setup(ai, tmp_path)
    log, outcomes, made = [], iter(story), {}

    def make(built, _cfg):
        return made.setdefault(built.route.id, Story(built.route.id, log, outcomes))

    brain, _, backend, _ = _live(
        "", decider=FakeDecider({"risk": 0, "step_done": 0.99}), max_turns=6, early_done_threshold=None
    )
    brain.provider = RoutedProvider(cfg, make=make)

    async def no_wait(_s):
        pass

    brain._blip_sleep = no_wait
    result = asyncio.run(brain.run("open the report"))
    told = story[: len(log)]
    acted = [i for i, what in enumerate(told) if what in ("click", "ran then blip")]
    assert "deepseek" not in log
    assert _clicks(backend) <= len(acted), "never more clicks than were planned"
    if acted:
        first = acted[0]
        assert len(set(log[first:])) == 1, "the provider never changes once something ran"
    assert sum(used(cfg, r) for r in ("anthropic", "gemini")) == len(log)
    assert result.status in ("done", "paused", "error", "stuck")  # stuck: three clicks that change nothing
    if "ran then blip" in told:
        assert told.index("ran then blip") == len(told) - 1, "nothing is asked again after a line was handed on"
