import json
import itertools

import pytest

from openpa.routes import FREE, LOCAL, PAID, SIGNED_IN, Ledger, Route, Router

DAY = 86400
OR = Route("openrouter", "OpenRouter", FREE, requests_per_day=50)
CODEX = Route("codex", "OpenAI, with your ChatGPT plan", SIGNED_IN)
OLLAMA = Route("ollama", "Ollama", LOCAL)
KEY = Route("anthropic", "Anthropic", PAID, usd_per_day=1.0, usd_in=3.0, usd_out=15.0)


class World:
    def __init__(self, path, *routes, accept=True):
        self.now, self.path = 1_800_000_000.0, path
        self.ledger = Ledger(path, lambda: self.now)
        self.router = Router(routes, self.ledger)
        for r in routes if accept else ():
            if r.leaves_computer:
                self.ledger.accept(r)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "x" / "routes.json"


def test_the_users_order_wins(path):
    assert World(path, CODEX, OR, OLLAMA).router.choose().route is CODEX
    w = World(path, OR, CODEX, OLLAMA)
    assert w.router.choose(failed=["openrouter"]).route is CODEX
    assert w.router.choose(failed=["openrouter", "codex"]).route is OLLAMA


def test_nothing_goes_to_a_provider_the_user_did_not_accept(path):
    w = World(path, OR, CODEX, KEY, accept=False)
    assert w.router.choose().route is None
    w.ledger.accept(CODEX)
    for failed in itertools.chain.from_iterable(
        itertools.combinations(["openrouter", "codex", "anthropic"], n) for n in range(4)
    ):
        assert w.router.choose(failed=failed).route in (CODEX, None)
    w.ledger.withdraw("codex")
    assert w.router.choose().route is None
    w.ledger.accept(OR)
    moved = Route("openrouter", "Someone else", FREE)  # same id, new receiver
    assert Router([moved], w.ledger).choose().route is None


def test_no_change_of_provider_after_the_first_action(path):
    w = World(path, OR, CODEX, OLLAMA)
    choice = w.router.choose(current="openrouter", acted=True, failed=["openrouter"])
    assert choice.route is None and "kept everything done so far" in choice.reason
    assert w.router.choose(current="openrouter", acted=True).route is OR


def test_free_requests_run_out_and_come_back(path):
    w = World(path, OR)
    w.ledger.count("openrouter", requests=47)
    assert w.router.left(OR) == 3 and "3 free requests left" in w.router.warning()
    w.ledger.count("openrouter", requests=3)
    assert "used up" in w.router.choose().reason
    w.now += DAY
    assert w.router.choose().route is OR and w.router.warning() == ""


def test_the_server_knows_better(path):
    w = World(path, OR, OLLAMA)
    w.ledger.server_says_empty(OR)
    assert w.router.choose().route is OLLAMA


def test_the_spending_limit_stops_new_requests(path):
    w = World(path, KEY)
    cost = KEY.cost(100_000, 10_000)
    assert cost == pytest.approx(0.45)
    w.ledger.count("anthropic", cost)
    w.ledger.count("anthropic", cost)
    assert w.router.choose().route is KEY
    assert "limit is reached" in w.router.blocked(KEY, next_usd=0.2)
    w.ledger.count("anthropic", cost)
    assert "spending limit is reached" in w.router.choose().reason
    w.now += DAY
    assert w.router.choose().route is KEY


@pytest.mark.parametrize("gap", [{"usd_per_day": None}, {"usd_in": None}, {"usd_out": None}])
def test_a_paid_key_needs_a_limit_and_a_price(path, gap):
    from dataclasses import replace

    r = replace(KEY, **gap)
    assert World(path, r).router.choose().route is None


def test_it_survives_a_restart_and_a_damaged_file(path):
    w = World(path, KEY, OR)
    w.ledger.count("anthropic", 5.0)
    again = Router([KEY, OR], Ledger(path, lambda: w.now))
    assert again.choose().route is OR
    path.write_text("{ broken")
    broken = Router([KEY, OR, OLLAMA], Ledger(path, lambda: w.now))
    assert broken.choose().route is OLLAMA  # no spending and no consent is assumed
    broken.ledger.accept(KEY)
    assert "couldn't be read" in broken.blocked(KEY)


def test_only_counts_are_stored(path):
    w = World(path, OR)
    w.ledger.count("openrouter")
    w.ledger.task_took(4)
    assert set(json.loads(path.read_text())) == {"days", "accepted", "tasks"}
    assert w.ledger.usual_task() == 4
