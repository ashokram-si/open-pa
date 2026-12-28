"""The AI settings messages (protocol/README.md, "AI providers") on a real
Session, and a paused task that goes on. Every message is checked against the
schema. A fake server on loopback; no real company, no download, no Codex."""

import asyncio
import json

import pytest

from fake_ai import BAD_KEY, KEY, KEY_ENVS, fake_ai
from openpa import route_settings
from openpa.brain.loop import RunResult
from openpa.providers import chatgpt, openrouter_free
from openpa.providers.base import ProviderError
from openpa.providers._http import aclose_all
from openpa.server.session import Session, failure_message
from openpa.tasks.paused import KEEP_S, Paused, note
from test_protocol_spec import B2C, C2B, DEFS, SPEC, events
from jsonschema import Draft202012Validator


@pytest.fixture
def ai(monkeypatch):
    for name in KEY_ENVS:
        monkeypatch.setenv(name, KEY)
    openrouter_free._busy.clear()
    with fake_ai() as fake:
        yield fake


def valid(kind, data):
    name = {**events(C2B), **events(B2C)}.get(kind)
    if name:
        errors = list(Draft202012Validator({"$defs": DEFS, "$ref": f"#/$defs/{name}"}).iter_errors(data))
        assert not errors, (kind, errors)


class Client:
    def __init__(self):
        self.got = []
        self.new = asyncio.Event()

    async def send(self, raw):
        if isinstance(raw, str):
            assert KEY not in raw
            event = json.loads(raw)
            valid(event["type"], event["data"])
            self.got.append((event["type"], event["data"]))
            self.new.set()

    async def wait(self, kind, n=1, where=lambda d: True):
        async with asyncio.timeout(10):
            while len(found := [d for k, d in self.got if k == kind and where(d)]) < n:
                self.new.clear()
                await self.new.wait()
        return found[-1]


def talk(cfg, body, owner=True):
    async def go():
        ws = Client()
        s = Session(cfg, ws)
        s.owner = owner

        async def say(kind, check=True, **data):
            if check:
                valid(kind, data)
            await s.receive(json.dumps({"type": kind, "id": "evt_c", "session": s.id, "ts": 0.1, "data": data}))

        try:
            await body(s, ws, say)
        finally:
            await s.close()
            await aclose_all()

    asyncio.run(go())


def rows(state):
    return {r["id"]: r for r in state["routes"]}


def test_the_schema_examples_validate():
    for name, d in DEFS.items():
        if name.startswith(("Providers", "Ollama")):
            for example in d["examples"]:
                part = Draft202012Validator({"$defs": DEFS, "$ref": f"#/$defs/{name}"})
                assert not list(part.iter_errors(example)), name
    assert "providers" in SPEC["x-capabilities"]


def test_list_set_order_consent(ai, tmp_path):
    async def body(s, ws, say):
        await say("providers.list")
        state = await ws.wait("providers.state")
        first = state["routes"][0]
        assert state["active"] and first["id"] == "openrouter" and first["enabled"] and first["has_key"]
        assert not first["accepted"] and not first["ready"] and "nvidia" not in rows(state)
        assert "busy or slow" in first["warning"]

        await say("providers.consent", id="openrouter", receiver="Somebody else", accept=True)
        assert "has changed" in (await ws.wait("error"))["message"]
        await say("providers.consent", id="openrouter", receiver=first["receiver"], accept=True)
        assert rows(await ws.wait("providers.state", 2))["openrouter"]["ready"]

        await say("providers.set", id="anthropic", enabled=True)
        r = rows(await ws.wait("providers.state", 3))["anthropic"]
        # Another address than Anthropic's own (here the fake server): its price is not known.
        assert r["price_from"] is None and r["status"] == "you haven't allowed it yet"
        await say("providers.set", id="anthropic", usd_in=1, usd_out=5)
        await ws.wait("providers.state", 4)
        await say("providers.consent", id="anthropic", receiver=r["receiver"], accept=True)
        r = rows(await ws.wait("providers.state", 5))["anthropic"]
        assert not r["ready"] and "no spending limit" in r["status"]
        await say("providers.set", id="anthropic", usd_per_day=2)
        assert rows(await ws.wait("providers.state", 6))["anthropic"]["ready"]
        await say("providers.set", order=["anthropic", "openrouter"])
        assert [r["id"] for r in (await ws.wait("providers.state", 7))["routes"]][:2] == ["anthropic", "openrouter"]
        await say("providers.consent", id="anthropic", accept=False)
        assert not rows(await ws.wait("providers.state", 8))["anthropic"]["accepted"]

    talk(ai.config(tmp_path, provider="routes:"), body)


def test_wrong_messages_get_a_plain_error_and_change_nothing(ai, tmp_path):
    cfg = ai.config(tmp_path, provider="routes:")

    async def body(s, ws, say):
        bad = [
            ("providers.set", {"id": "anthropic", "api_key": KEY}),
            ("providers.set", {"id": "nope", "enabled": True}),
            ("providers.set", {"id": ["x"], "enabled": True}),
            ("providers.set", {"enabled": True}),
            ("providers.set", {"id": "anthropic", "usd_per_day": -1}),
            ("providers.set", {"order": ["anthropic", "anthropic"]}),
            ("providers.set", {"id": "custom", "base_url": "http://example.com/v1"}),
            ("providers.set", {"id": "openrouter", "requests_per_day": 9999}),
            ("providers.consent", {"id": "nvidia", "receiver": "x", "accept": True}),
            ("providers.check", {"id": {}}),
            ("providers.check", {"id": "codex", "ask": "yes"}),
            ("ollama.pull", {"model": "qwen3-vl:4b-instruct"}),
            ("ollama.pull", {"model": "qwen3-vl:4b-instruct", "agreed_gb": True}),
        ]
        for i, (kind, data) in enumerate(bad, 1):
            await say(kind, check=False, **data)
            assert (await ws.wait("error", i))["code"] == "providers"

    talk(cfg, body)
    assert not (tmp_path / "data" / "providers.json").exists() and ai.asked == []


def test_only_the_app_that_started_the_brain_may_ask(ai, tmp_path):
    async def body(s, ws, say):
        for i, (kind, data) in enumerate(
            [
                ("providers.list", {}),
                ("providers.set", {"id": "openrouter", "enabled": True}),
                ("providers.consent", {"id": "openrouter", "receiver": "OpenRouter", "accept": True}),
                ("providers.check", {"id": "openrouter"}),
                ("ollama.pull", {"model": "qwen3-vl:4b-instruct", "agreed_gb": 9}),
            ],
            1,
        ):
            await say(kind, **data)
            assert "Only the Open PA app" in (await ws.wait("error", i))["message"]
        assert not [k for k, _ in ws.got if k.startswith(("providers.", "ollama."))]

    talk(ai.config(tmp_path, provider="routes:"), body, owner=False)
    assert ai.asked == []


def test_checking_a_key_syncs_the_free_count(ai, tmp_path):
    ai.gets["/api/v1/key"] = (
        200,
        {"data": {"limit_remaining": None, "free_model_daily_requests": {"used": 990, "limit": 1000}}},
    )

    async def body(s, ws, say):
        await say("providers.check", id="openrouter")
        assert (await ws.wait("providers.checked"))["status"] == "ok"
        r = rows(await ws.wait("providers.state"))["openrouter"]
        assert (r["requests_today"], r["requests_per_day"]) == (990, 1000)
        ai.gets["/api/v1/key"] = BAD_KEY
        await say("providers.check", id="openrouter")
        assert (await ws.wait("providers.checked", 2))["status"] == "invalid"

    talk(ai.config(tmp_path, provider="routes:"), body)


def test_ollama_is_checked_and_a_download_runs_and_is_cancelled(ai, tmp_path, monkeypatch):
    monkeypatch.setattr("openpa.ollama.total_ram_gb", lambda: 16.0)
    ai.gets["/api/tags"] = (200, {"models": [{"name": "llama3:8b", "size": 4_700_000_000}]})
    name = "qwen3-vl:4b-instruct"

    async def body(s, ws, say):
        await say("providers.check", id="ollama")
        c = await ws.wait("providers.checked")
        assert c["suggested"] == {"name": name, "size_gb": 3.3, "installed": False} and "3.3 GB" in c["message"]
        await say("ollama.pull", model=name, agreed_gb=1)
        assert "only after you agree" in (await ws.wait("ollama.progress"))["doing"]
        assert ai.posts == []
        ai.script = [[{"status": "pulling manifest"}, None, {"status": "x"}, {"status": "y"}, {"status": "success"}]]
        await say("ollama.pull", model=name, agreed_gb=3.3)
        await ws.wait("ollama.progress", 2)
        await say("ollama.pull", model=name, agreed_gb=3.3)
        assert "already running" in (await ws.wait("error"))["message"]
        await say("ollama.cancel")
        assert (await ws.wait("ollama.progress", 3))["state"] == "cancelled"
        assert len(ai.posts) == 1

    talk(ai.config(tmp_path, provider="routes:"), body)


def test_a_local_model_that_reads_no_pictures_is_refused_in_plain_words(ai, tmp_path):
    rows = [{"name": "gemma3:1b", "size": 815_000_000}, {"name": "qwen3-vl:4b", "size": 3_300_000_000}]
    rows += [{"name": "new:7b", "size": 1, "capabilities": ["completion"]}]
    ai.gets["/api/tags"] = (200, {"models": rows})

    async def body(s, ws, say):
        for n, model in enumerate(("gemma3:1b", "new:7b"), 1):
            await say("providers.set", id="ollama", enabled=True, model=model)
            message = (await ws.wait("error", n))["message"]
            assert message.startswith(f"{model} can't see pictures") and "qwen3-vl" in message
            assert "ollama" not in route_settings.open_settings(s.cfg).rows
        await say("providers.set", id="ollama", enabled=True, model="qwen3-vl:4b")
        row = next(r for r in (await ws.wait("providers.state"))["routes"] if r["id"] == "ollama")
        assert row["model"] == "qwen3-vl:4b" and row["vision"] is True

    talk(ai.config(tmp_path, provider="routes:"), body)


def test_a_text_model_set_before_gets_no_pictures(ai, tmp_path):
    ai.gets["/api/tags"] = (200, {"models": [{"name": "new:7b", "size": 1, "capabilities": ["completion"]}]})
    cfg = ai.config(tmp_path, provider="routes:")
    settings = route_settings.open_settings(cfg)
    settings.change("ollama", model="new:7b", enabled=True)

    async def body(s, ws, say):
        await say("providers.check", id="ollama")
        await ws.wait("providers.checked")
        row = next(r for r in (await ws.wait("providers.state"))["routes"] if r["id"] == "ollama")
        assert row["vision"] is False
        # Another model starts afresh.
        settings.change("ollama", model="other:7b")
        assert route_settings.one("ollama", settings.rows["ollama"], cfg).route.vision

    talk(cfg, body)


# ------------------------------------------------------------ Codex, a stand-in only
def test_codex_is_asked_through_its_own_status_command(ai, tmp_path, monkeypatch):
    answers = {
        None: ("missing", "Codex"),
        "signed-out": ("invalid", "not signed in"),
        "api-key": ("invalid", "billed per request"),
        "unknown": ("unknown", "did not say"),
        "chatgpt": ("ok", "files, shell and web turned off"),
    }
    now = {}
    monkeypatch.setattr(chatgpt, "ownership_issue", lambda *a: None)
    monkeypatch.setattr(chatgpt, "find_codex", lambda cfg: "/stub/codex" if now["is"] else None)
    monkeypatch.setattr(chatgpt, "login_status", lambda exe: now["is"])
    monkeypatch.setattr(chatgpt, "launch_argv", lambda exe: [exe])

    async def body(s, ws, say):
        for i, (said, (status, words)) in enumerate(answers.items(), 1):
            now["is"] = said
            await say("providers.check", id="codex")
            c = await ws.wait("providers.checked", i)
            await ws.wait("providers.state", i)
            await asyncio.sleep(0.01)
            assert c["status"] == status and words in c["message"], c

    talk(ai.config(tmp_path, provider="routes:"), body)


def test_chatgpt_is_tried_with_one_question_only_after_the_yes(ai, tmp_path, monkeypatch):
    """A plan can refuse every model Codex lists (OPA-ai-73)."""
    refused, asked = "Codex error: The 'gpt-5.5' model is not supported when using Codex.", []
    monkeypatch.setattr(chatgpt, "ownership_issue", lambda *a: None)
    monkeypatch.setattr(chatgpt, "find_codex", lambda cfg: "/stub/codex")
    monkeypatch.setattr(chatgpt, "login_status", lambda exe: "chatgpt")
    monkeypatch.setattr(chatgpt, "launch_argv", lambda exe: [exe])
    says = {"error": refused, "text": ""}

    class Stub:
        async def stream(self, messages, *a, **kw):
            asked.append([m.content for m in messages])
            if says["error"]:
                raise ProviderError(says["error"])
            yield says["text"]

    monkeypatch.setattr(chatgpt, "create", lambda model, cfg: Stub())
    cfg = ai.config(tmp_path, provider="routes:")

    async def body(s, ws, say):
        async def check(n, **ask):
            await say("providers.check", id="codex", **(ask or {"ask": True}))
            c = await ws.wait("providers.checked", n)
            await ws.wait("providers.state", n)
            await asyncio.sleep(0.01)
            return c

        assert (await check(1))["status"] == "ok" and not asked  # not allowed yet: nothing is sent
        rows = route_settings.open_settings(cfg).rows
        route_settings.open_ledger(cfg).accept(route_settings.one("codex", rows.get("codex", {}), cfg).route)
        assert (await check(2, ask=False))["status"] == "ok" and not asked  # opening the page asks nothing
        c = await check(3)
        assert c["status"] == "invalid" and "not supported" in c["message"] and asked == [["Reply with: ok"]]
        says["error"] = ""
        assert (await check(4))["status"] == "invalid"  # an empty answer is none
        says["text"] = "ok"
        c = await check(5)
        assert c["status"] == "ok" and c["message"].startswith("ChatGPT answered.")

    talk(cfg, body)


# ------------------------------------------------------------ a paused task
def accept(cfg, rid="openrouter"):
    s = route_settings.open_settings(cfg)
    route_settings.open_ledger(cfg).accept(route_settings.one(rid, s.rows[rid], cfg).route)


def test_a_paused_task_is_kept_and_goes_on_with_what_it_did(ai, tmp_path):
    cfg = ai.config(tmp_path, provider="routes:")
    accept(cfg)
    seen = []

    class Brain:
        def __init__(self, results):
            self.results, self.hints, self.private_hints, self.asks = results, [], [], 0

        def continue_paused(self):
            self.asks += 1

    async def body(s, ws, say):
        first = Brain(None)
        s.providers.resume(first, "send the report")
        assert first.hints == [] and first.asks == 0
        s.providers.keep(first, "send the report", ['open "Mail"', "click 100 200"])
        again = Brain(None)
        s.providers.resume(again, "send the report")
        seen.append(again)
        s.providers.keep(again, "send the report", ["press cmd+n"])

    talk(cfg, body)
    assert seen[0].asks == 1 and "click 100 200" in seen[0].hints[0] and seen[0].hints == seen[0].private_hints
    # Another session (after a restart) reads the whole story.
    assert Paused(tmp_path / "data" / "paused.json").take("send the report") == [
        'open "Mail"', "click 100 200", "press cmd+n",
    ]  # fmt: skip
    assert Paused(tmp_path / "data" / "paused.json").take("send the report") is None, "once"


def test_a_real_session_pauses_then_goes_on_the_next_day(ai, tmp_path):
    from openpa.server.session import HEADER
    from test_protocol_spec import FakeWS, client_says, drive, errors, jpeg

    cfg = ai.config(tmp_path, provider="routes:", decider="fake")
    route_settings.open_settings(cfg).change("openrouter", requests_per_day=1)
    accept(cfg)
    ai.script = ["click 60 40\n"]
    task = "archive the old reports"

    async def session(done):
        ws, sent = FakeWS(), []
        s = Session(cfg, ws)
        s.owner = True
        await s.create({**DEFS["SessionCreate"]["examples"][0], "capabilities": ["providers"]})
        s.media(HEADER.pack(1, 0.5, 17) + jpeg())
        await client_says(
            s, "media.frame.meta", sent, seq=17, width=128, height=96, display=1, scale=2.0, changed_rect=[]
        )
        await client_says(s, "client.state", sent, held=[], frontmost_app=None, pointer={"x": 10, "y": 10})
        await client_says(s, "input.text.append", sent, text=task)
        await drive(s, ws, sent, done)
        await s.close()
        await aclose_all()
        for f in ws.text:
            assert not errors(f)
        return ws.text

    first = asyncio.run(session(lambda e: e["type"] == "error"))
    notice = [f["data"]["message"] for f in first if f["type"] == "providers.notice"]
    assert notice and "1 free request left today" in notice[0]
    end = first[-1]["data"] if first[-1]["type"] == "error" else [f for f in first if f["type"] == "error"][-1]["data"]
    assert end["code"] == "paused" and "kept everything done so far" in end["message"], end
    assert len(ai.posts) == 1

    # The next day (here: the count is gone), after a restart of the brain.
    usage = tmp_path / "data" / "routes.json"
    data = json.loads(usage.read_text())
    usage.write_text(json.dumps({**data, "days": {}}))
    asyncio.run(session(lambda e: e["type"] == "task.updated" and e["data"]["state"] in ("done", "stopped")))
    said = str(ai.posts[1][2]["messages"])
    assert "This task was paused and now goes on" in said and "click 60 40" in said


def test_paused_tasks_are_forgotten_after_two_days_and_a_bad_file_is_no_crash(tmp_path):
    now = [1000.0]
    p = Paused(tmp_path / "paused.json", clock=lambda: now[0])
    p.keep("a", ["x"])
    now[0] += KEEP_S + 1
    assert p.take("a") is None
    p.path.write_text("[1]")
    assert p.take("a") is None
    assert "nothing on screen yet" in note([])


def test_the_words_for_a_paused_task():
    result = RunResult("paused", error="I paused here and kept everything done so far. OpenRouter: used up.")
    assert failure_message(result).startswith("I paused here and kept everything")
