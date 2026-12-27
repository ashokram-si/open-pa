"""The user's AI list (route_settings.py), key checks and models on this
computer (key_check.py, ollama.py). A fake server on loopback, no real company,
no download."""

import asyncio
import json
import multiprocessing

import pytest

from fake_ai import KEY, KEY_ENVS, fake_ai
from openpa import key_check, ollama, route_settings
from openpa.config import Config
from openpa.ollama import LocalModel, OllamaError
from openpa.providers._http import aclose_all
from openpa.routes import FREE, PAID, Ledger


@pytest.fixture
def ai(monkeypatch):
    for name in KEY_ENVS:
        monkeypatch.setenv(name, KEY)
    with fake_ai() as fake:
        yield fake


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    for name in KEY_ENVS:
        monkeypatch.setenv(name, KEY)
    monkeypatch.delenv("OPENPA_DEVELOPER", raising=False)
    return Config(data_dir=str(tmp_path))


def run(work):
    async def go():
        try:
            return await work
        finally:
            await aclose_all()

    return asyncio.run(go())


# ------------------------------------------------------------ the list
def test_the_first_run_list_is_the_users_own_free_openrouter_key(cfg):
    built = route_settings.build(route_settings.open_settings(cfg), cfg)
    assert [b.route.id for b in built] == ["openrouter"]
    r = built[0].route
    assert (r.kind, r.model, r.requests_per_day) == (FREE, "free", 50)
    assert "busy or slow" in built[0].warning and "ChatGPT plan" in built[0].warning
    assert not route_settings.open_ledger(cfg).accepted(r), "nothing is accepted for the user"


def test_no_key_is_shipped_or_kept_in_the_file(cfg, monkeypatch):
    s = route_settings.open_settings(cfg)
    with pytest.raises(ValueError):
        s.change("openrouter", api_key=KEY)
    s.change("anthropic", enabled=True)
    assert KEY not in s.path.read_text()
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert route_settings.one("openrouter", {}, cfg).route.problem == "it has no key yet"


@pytest.mark.parametrize(
    "text", ["", "{", "[]", '{"order": 1}', '{"order": [], "routes": {"openrouter": {"model": 7}}}']
)
def test_a_damaged_file_means_the_first_run_list(cfg, text):
    s = route_settings.open_settings(cfg)
    s.path.parent.mkdir(parents=True, exist_ok=True)
    s.path.write_text(text)
    s.load()
    assert s.rows == {"openrouter": {"enabled": True}}


@pytest.mark.parametrize(
    "values",
    [
        {"usd_per_day": 0},
        {"usd_per_day": float("nan")},
        {"usd_per_day": True},
        {"usd_in": -1},
        {"model": "x\ny"},
        {"enabled": "yes"},
        {"enabled": None},
        {"base_url": "https://evil.example"},  # Anthropic's address is not the user's to change here
        {"unknown": 1},
    ],
)
def test_wrong_values_are_refused(cfg, values):
    with pytest.raises(ValueError):
        route_settings.open_settings(cfg).change("anthropic", **values)


def test_a_paid_route_needs_a_price_and_a_new_model_forgets_the_old_one(cfg):
    s = route_settings.open_settings(cfg)
    b = route_settings.one("anthropic", {}, cfg)
    assert b.route.kind == PAID and b.price_from == "list" and b.route.usd_in > 0
    s.change("custom", base_url="https://ai.example.com/v1", model="m1", usd_in=1, usd_out=2)
    assert route_settings.one("custom", s.rows["custom"], cfg).price_from == "user"
    s.change("custom", model="m2")
    b = route_settings.one("custom", s.rows["custom"], cfg)
    assert b.price_from == "" and b.route.cost(1000, 1000) is None


def test_gemini_free_tier_needs_the_region_and_warns(cfg):
    assert "choose the free or the paid tier" in route_settings.one("gemini", {}, cfg).route.problem
    b = route_settings.one("gemini", {"tier": "free"}, cfg)
    assert "European Economic Area" in b.warning and "people at Google" in b.warning and "EEA" in b.route.problem
    ok = route_settings.one("gemini", {"tier": "free", "region_ok": True}, cfg)
    paid = route_settings.one("gemini", {"tier": "paid"}, cfg)
    assert ok.route.problem == "" and ok.route.kind == FREE and paid.route.kind == PAID and paid.warning == ""
    ledger = route_settings.open_ledger(cfg)
    ledger.accept(paid.route)
    assert not ledger.accepted(ok.route), "a yes to the paid tier is not a yes to people reading it"


def test_nvidia_is_hidden_without_the_developer_switch(cfg, monkeypatch):
    assert "nvidia" not in route_settings.known()
    with pytest.raises(ValueError):
        route_settings.open_settings(cfg).change("nvidia", enabled=True)
    monkeypatch.setenv("OPENPA_DEVELOPER", "1")
    s = route_settings.open_settings(cfg)
    assert "nvidia" in route_settings.known() and "nvidia" not in [b.route.id for b in route_settings.build(s, cfg)]


def test_a_new_address_is_a_new_receiver(cfg):
    s, ledger = route_settings.open_settings(cfg), route_settings.open_ledger(cfg)
    s.change("custom", base_url="https://one.example/v1", model="m")
    ledger.accept(route_settings.one("custom", s.rows["custom"], cfg).route)
    s.change("custom", base_url="https://two.example/v1")
    r = route_settings.one("custom", s.rows["custom"], cfg).route
    assert "two.example" in r.label and not ledger.accepted(r)


def test_ollama_means_this_computer(cfg):
    for url in ("https://ollama.example.com/v1", "http://192.168.1.9:11434/v1", "http://localhost.evil.example/v1"):
        cfg.base_urls["ollama"] = url
        with pytest.raises(ValueError):
            cfg.base_url("ollama")
        assert route_settings.one("ollama", {"model": "m"}, cfg).route.problem
        assert run(ollama.installed(cfg)) is None
    s = route_settings.open_settings(cfg)
    s.change("ollama-remote", base_url="https://ollama.example.com", model="m")
    r = route_settings.one("ollama-remote", s.rows["ollama-remote"], cfg).route
    assert r.leaves_computer and "ollama.example.com" in r.label and not r.problem


# ------------------------------------------------------------ the ledger
def _count(path, n):
    for _ in range(n):
        Ledger(path).count("openrouter", 0.01)


def test_two_processes_lose_no_count(tmp_path):
    path = tmp_path / "routes.json"
    ctx = multiprocessing.get_context("spawn")
    jobs = [ctx.Process(target=_count, args=(path, 15)) for _ in range(3)]
    for j in jobs:
        j.start()
    for j in jobs:
        j.join(60)
    assert Ledger(path).used("openrouter") == (45, pytest.approx(0.45))


def test_a_damaged_usage_file_stops_paid_use_and_forgets_consent(tmp_path):
    path = tmp_path / "routes.json"
    path.write_text('{"days": {"2026-01-01": {"a": {"requests": 1, "usd": "free"}}}, "accepted": {}, "tasks": []}')
    assert Ledger(path).spending_unknown


# ------------------------------------------------------------ key checks
def free_key(used=3, limit=50, **more):
    return {"data": {"limit": None, "limit_remaining": None,
                     "free_model_daily_requests": {"used": used, "limit": limit}, **more}}  # fmt: skip


@pytest.mark.parametrize(
    "answer, status, says",
    [
        ((200, free_key()), "ok", "47 of 50 free requests are left"),
        ((200, free_key(used=50)), "used_up", "00:00 UTC"),
        ((200, free_key(limit_remaining=0)), "no_credit", "spending limit"),
        ((401, {"error": {"message": f"No auth {KEY}"}}), "invalid", "does not know this key"),
        ((402, {}), "no_credit", "no credit left"),
        ((403, {}), "invalid", "does not allow"),
        ((429, {}), "busy", "busy right now"),
        ((503, {}), "busy", "busy right now"),
        ((200, ["odd"]), "unknown", "could not be read"),
        ((418, {}), "unknown", "HTTP 418"),
    ],
)
def test_the_openrouter_key_check_in_plain_words(answer, status, says, ai, tmp_path):
    ai.gets["/api/v1/key"] = answer
    cfg = ai.config(tmp_path)
    c = run(key_check.check("openrouter", cfg, route_settings.open_settings(cfg)))
    assert c.status == status and says in c.message and KEY not in repr(c)
    assert [(m, p) for m, p, _, _ in ai.asked] == [("GET", "/api/v1/key")]
    assert ai.asked[0][2].get("authorization") == f"Bearer {KEY}"


@pytest.mark.parametrize("rid", ["anthropic", "openai", "gemini", "deepseek"])
def test_the_other_key_checks(rid, ai, tmp_path):
    cfg = ai.config(tmp_path)
    path = {"gemini": "/v1beta/models", "deepseek": "/models"}.get(rid, "/v1/models")
    for answer, status in [
        ((200, {"data": []}), "ok"),
        ((400, {"error": {"message": "API key not valid. Please pass a valid API key."}}), "invalid"),
        ((401, {}), "invalid"),
        ((500, {}), "busy"),
    ]:
        ai.gets[path] = answer
        c = run(key_check.check(rid, cfg, route_settings.open_settings(cfg)))
        assert c.status == status and KEY not in repr(c)


def test_no_connection_no_key_and_an_odd_key(ai, tmp_path, monkeypatch):
    cfg = ai.config(tmp_path)
    settings = route_settings.open_settings(cfg)
    cfg.base_urls["openrouter"] = "http://127.0.0.1:9/api/v1"
    assert run(key_check.check("openrouter", cfg, settings)).status == "offline"
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-\nx")
    assert run(key_check.check("openrouter", cfg, settings)).status == "invalid"
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert run(key_check.check("openrouter", cfg, settings)).status == "missing"
    assert ai.asked == []


# ------------------------------------------------------------ models on this computer
def tags(*rows):
    return (200, {"models": list(rows)})


def test_installed_models_without_the_cloud_ones(ai, tmp_path):
    ai.gets["/api/tags"] = tags(
        {"name": "qwen3-vl:4b", "size": 3_300_000_000, "capabilities": ["completion", "vision"]},
        {"name": "llama3:8b", "size": 4_700_000_000},
        {"name": "gpt-oss:120b-cloud", "size": 300},
        {"name": "big:latest", "size": 300, "remote_host": "https://ollama.com"},
    )
    have = run(ollama.installed(ai.config(tmp_path)))
    assert have == [LocalModel("qwen3-vl:4b", 3.3, True), LocalModel("llama3:8b", 4.7, False)]
    ai.gets["/api/tags"] = (500, {})
    assert run(ollama.installed(ai.config(tmp_path))) is None


@pytest.mark.parametrize(
    "ram, name",
    [(0, None), (4, None), (8, "2b"), (12, "4b"), (16, "4b"), (32, "4b"), (64, "30b-a3b")],
)
def test_a_model_that_fits_this_computer(ram, name):
    model, ready = ollama.suggest([], ram)
    assert not ready and (model.name == f"qwen3-vl:{name}-instruct" if name else model is None)


def test_an_installed_model_that_fits_comes_first():
    have = [LocalModel("a:vision", 3.0, True), LocalModel("huge", 60.0, True), LocalModel("text", 5.0, False)]
    assert ollama.suggest(have, 16) == (have[0], True)


def test_the_memory_of_this_computer_can_be_read():
    assert ollama.total_ram_gb() > 1


GB = 1_000_000_000
PULL = [
    {"status": "pulling manifest"},
    {"status": "pulling abc", "total": 4 * GB, "completed": GB},
    {"status": "success"},
]


async def pulled(cfg, name, agreed):
    return [step async for step in ollama.pull(cfg, name, agreed_gb=agreed)]


def test_a_download_needs_the_agreed_size_and_a_suggested_model(ai, tmp_path):
    cfg = ai.config(tmp_path)
    for name, agreed in [("qwen3-vl:4b-instruct", None), ("qwen3-vl:4b-instruct", 1.9), ("other:70b", 99)]:
        with pytest.raises(OllamaError):
            run(pulled(cfg, name, agreed))
    assert ai.asked == []
    ai.script = [PULL]
    assert run(pulled(cfg, "qwen3-vl:4b-instruct", 3.3)) == [
        ("pulling manifest", None), ("pulling abc", 0.25), ("success", None),
    ]  # fmt: skip
    assert ai.posts[0][2] == {"model": "qwen3-vl:4b-instruct"}


@pytest.mark.parametrize("answer", [PULL[:2], [{"error": "no space left"}], (500, {"error": "boom"})])
def test_a_download_that_stops_says_so(answer, ai, tmp_path):
    ai.script = [answer]
    with pytest.raises(OllamaError, match="ended early|could not download"):
        run(pulled(ai.config(tmp_path), "qwen3-vl:4b-instruct", 3.3))


def test_the_size_warning_names_the_size_and_a_small_computer():
    big = ollama.SUGGESTED[0]
    assert "downloads 20 GB" in ollama.size_warning(big, 64) and "very slow" not in ollama.size_warning(big, 64)
    assert "This computer has 8 GB" in ollama.size_warning(big, 8)


def test_the_data_files_ship_with_the_package():
    from pathlib import Path

    toml = (Path(__file__).parents[1] / "pyproject.toml").read_text()
    for name in ("free_models.json", "prices.json"):
        assert f'"{name}"' in toml
        data = json.loads((Path(route_settings.__file__).parent / name).read_text())
        assert data["checked"]


def test_a_key_that_cannot_be_checked_is_saved_not_checked(ai, tmp_path, monkeypatch):
    monkeypatch.setenv("AI_GATEWAY_API_KEY", KEY)
    cfg = ai.config(tmp_path)
    c = run(key_check.check("vercel", cfg, route_settings.open_settings(cfg)))
    assert c.status == "unknown" and c.message.startswith("Saved, not checked: ") and ai.asked == []


def test_a_model_we_tested_comes_before_a_larger_one():
    small, large = LocalModel("qwen3-vl:4b-instruct", 3.3, True), LocalModel("qwen3-vl:8b-instruct", 6.1, True)
    assert ollama.suggest([large, small], 24) == (small, True)
    assert ollama.suggest([large], 24) == (large, True)
