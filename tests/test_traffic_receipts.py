"""What a receipt says was sent, against every connection the brain really
made (net_record.py), through the real server and a stand-in app (X04)."""

import asyncio
from contextlib import asynccontextmanager

import pytest

from brain_host import as_brain_host
from net_record import HOSTS, recorded
from undo_fake_app import app
from ws_test_server import APP_OWNER_TOKEN

from openpa.providers._http import aclose_all
from openpa.server import Hub

NAMES = {
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "groq": "Groq",
    "gemini": "Gemini",
    "openrouter": "OpenRouter",
    "deepseek": "DeepSeek",
}


@pytest.fixture
def net(monkeypatch):
    as_brain_host(monkeypatch, "macos")
    with recorded(monkeypatch) as t:
        yield t


def go(monkeypatch, tmp_path, net, body, app_kw=None, cut_off=(), **cfg):
    """`cut_off`: companies that a stop may have reached after the name was looked up, before the request."""

    async def main():
        hub = Hub(net.config(tmp_path, **cfg), owner_token=APP_OWNER_TOKEN)
        try:
            async with app(monkeypatch, tmp_path, hub=hub, **(app_kw or {})) as a:
                await body(a)
        finally:
            await aclose_all()

    asyncio.run(main())
    assert not net.refused, net.refused
    assert not net.programs, net.programs
    asked = {r.host for r in net.requests}
    assert asked == set(net.names) - ({HOSTS[c] for c in cut_off} - asked), "a connection that made no request"


def check(net, receipt, since=0):
    """The receipt names each company that got something, no other, and counts right."""
    sent = [r for r in net.requests[since:] if r.method == "POST"]
    got = {net.company(r) for r in sent}
    named = {k for k, v in NAMES.items() if v.lower() in receipt["provider"].lower()}
    assert named == got, (receipt["provider"], [(r.host, r.path) for r in sent])
    assert receipt["local"] == (not got)
    voice = [r for r in sent if r.path.endswith("/transcriptions")]
    n = receipt["sent"]
    assert n["requests"] == len(sent) - len(voice), (n, [(r.host, r.path) for r in sent])
    assert n.get("recordings", 0) == len(voice)
    assert n["screenshots"] == sum(r.images for r in sent), (n, [(r.host, r.images) for r in sent])


def test_a_typed_task(monkeypatch, tmp_path, net):
    async def body(a):
        net.turns = ['type "hi"\n', 'done "ok"\n']
        receipt = await a.ask("write hi")
        assert a.lines() == ['type "hi"']
        check(net, receipt)

    go(monkeypatch, tmp_path, net, body)


BUSY = (503, {"error": {"message": "overloaded"}})


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr("openpa.providers.base.BLIP_WAIT_S", 0.01)


def test_a_request_sent_again_is_counted_again(monkeypatch, tmp_path, net):
    async def body(a):
        net.turns = [BUSY, 'type "hi"\n', 'done "ok"\n']
        check(net, await a.ask("write hi"))
        assert len(net.posts("anthropic")) == 3

    go(monkeypatch, tmp_path, net, body)


@pytest.mark.parametrize(
    "model",
    ["gemini:gemini-2.5-flash", "gemini-computer-use:gemini-3-flash-preview"],
)
def test_a_request_the_adapter_sends_again_is_counted_again(monkeypatch, tmp_path, net, model):
    """Gemini refuses a thinking setting, and the adapter asks again by itself."""

    async def body(a):
        net.turns = [(400, {"error": {"code": 400, "message": "thinkingLevel is not supported"}}), 'done "ok"\n']
        check(net, await a.ask("write hi"))
        assert len(net.posts("gemini")) == 2

    go(monkeypatch, tmp_path, net, body, provider=model)


def test_a_free_model_that_is_busy_and_the_next_one(monkeypatch, tmp_path, net):
    from openpa.providers import openrouter_free

    openrouter_free._busy.clear()

    async def body(a):
        net.turns = [(429, {"error": {"message": "busy", "code": 429}}), 'type "hi"\n', 'done "ok"\n']
        check(net, await a.ask("write hi"))
        assert len(net.posts("openrouter")) == 3

    go(monkeypatch, tmp_path, net, body, provider="openrouter:free")
    openrouter_free._busy.clear()


def test_a_task_that_failed_says_what_it_sent(monkeypatch, tmp_path, net):
    async def body(a):
        net.turns = [(401, {"error": {"message": "bad key"}})] * 5
        receipt = await a.ask("write hi", state=True)
        assert receipt["outcome"] == "failed"
        check(net, receipt)

    go(monkeypatch, tmp_path, net, body)


def test_a_risky_line_goes_to_the_judge(monkeypatch, tmp_path, net):
    async def body(a):
        a.button = {"role": "AXButton", "label": "Frobnicate"}
        net.turns = ["click 30 30\n", 'done "ok"\n']
        check(net, await a.ask("press it"))
        assert net.posts("openai")

    go(monkeypatch, tmp_path, net, body)


def test_a_task_without_ai_sends_nothing(monkeypatch, tmp_path, net):
    async def body(a):
        receipt = await a.ask("open Calculator")
        assert a.lines() == ['open "Calculator"']
        check(net, receipt)
        assert not net.posts()

    go(monkeypatch, tmp_path, net, body, decider="local")


def test_two_tasks_each_have_their_own_count(monkeypatch, tmp_path, net):
    async def body(a):
        net.turns = ['type "hi"\n', 'done "ok"\n']
        check(net, await a.ask("write hi"))
        since = len(net.requests)
        net.turns = ['type "there"\n', 'say "x"\n', 'done "ok"\n']
        check(net, await a.ask("write there"), since)

    go(monkeypatch, tmp_path, net, body)


def test_another_address_is_on_the_receipt(monkeypatch, tmp_path, net):
    """The user's config sends this company's requests through another server:
    that server gets the screen, so the receipt has to name it."""

    async def body(a):
        receipt = await a.ask("write hi")
        assert "planner.example.com" in receipt["provider"], receipt["provider"]

    go(monkeypatch, tmp_path, net, body)


# -- voice


def voiced(ms):
    return b"\x00\x10\x00\xf0" * (24 * ms // 2)


async def speak(a, *parts, timeout=5):
    from openpa.server.session import HEADER

    receipt = a.until("receipt.show", timeout)
    n = 0
    for part in (*parts, b"\x00\x00" * 2400):
        for i in range(0, len(part), 960):
            await a.ws.send(HEADER.pack(2, 0, n) + part[i : i + 960])
            n += 1
        await asyncio.sleep(0.1)
    await a.send("input.audio.end", reason="ptt")
    await a.look()
    return (await receipt)["receipt"]


def test_a_spoken_task(monkeypatch, tmp_path, net):
    async def body(a):
        net.turns = ['type "hi"\n', 'done "ok"\n']
        check(net, await speak(a, voiced(600)))
        assert len(net.posts("groq")) == 1

    go(monkeypatch, tmp_path, net, body)


def test_every_early_recording_is_counted(monkeypatch, tmp_path, net):
    """stt_early = on sends what was said at every pause, then all of it."""

    async def body(a):
        quiet = b"\x00\x00" * (24 * 400)
        receipt = await speak(a, voiced(600), quiet, voiced(600), quiet, voiced(600))
        assert len(net.posts("groq")) == 3
        check(net, receipt)

    go(monkeypatch, tmp_path, net, body, stt_early="on")


# -- Live


@asynccontextmanager
async def live(a, monkeypatch, script):
    from openpa.live import fake

    backend = fake.FakeLiveBackend(script=script)
    backend.name = "gemini-live:test"  # hosted, as far as the brain knows
    monkeypatch.setattr("openpa.live.make_backend", lambda *_a, **_k: backend)
    await a.s.live_start("gemini-live:test")
    try:
        yield a.s.live
    finally:
        await a.s.live_stop()


def newest(a):
    from openpa.undo import receipt

    task = a.journal._db.execute("SELECT task FROM events ORDER BY seq DESC LIMIT 1").fetchone()[0]
    return receipt.build(a.journal, task).as_dict()


def test_helpers_of_live_are_on_its_receipt(monkeypatch, tmp_path, net):
    """Live finds a button with a second company's model, and checks the
    screen with a third: both get a picture."""

    async def body(a):
        async with live(a, monkeypatch, []) as agent:
            net.turns = ["click 30 30\n"]
            await agent.tool_check("Is it there?")
            await agent.tool_act(['click @"the blue thing"'])
        assert net.posts("openai") and net.posts("deepseek")
        said = newest(a)["provider"]
        assert "OpenAI" in said and "DeepSeek" in said and "live" in said.lower(), said

    go(monkeypatch, tmp_path, net, body, grounder="deepseek:test-eyes")


def test_a_task_live_hands_over_names_live(monkeypatch, tmp_path, net):
    async def body(a):
        async with live(a, monkeypatch, []) as agent:
            net.turns = ['type "hi"\n', 'done "ok"\n']
            receipt = a.until("receipt.show")
            await agent.tool_task("delegate", "write hi")
            await a.look()
            said = (await receipt)["receipt"]["provider"]
        assert "Anthropic" in said and "live" in said.lower(), said

    go(monkeypatch, tmp_path, net, body)


def test_a_recording_that_was_never_sent_is_not_counted(monkeypatch, tmp_path, net):
    async def body(a):
        monkeypatch.delenv("GROQ_API_KEY")
        failed = a.until("error")
        with pytest.raises(AssertionError):
            await speak(a, voiced(600), timeout=0.3)
        assert "Groq" in (await failed)["message"] and not net.posts("groq")
        net.turns = ['type "hi"\n', 'done "ok"\n']
        check(net, await a.ask("write hi"))

    go(monkeypatch, tmp_path, net, body)


def test_the_companys_own_address_is_not_spelled_out(tmp_path):
    from openpa.config import Config
    from openpa.server.undoing import through

    for vendor in ("openai", "anthropic", "gemini-live", "gemini", "openrouter", "groq", "ollama", "jev", "none", ""):
        assert through(vendor, Config()) == "", vendor
    cfg = Config()
    cfg.base_urls["openai"] = "https://user:pass" + "@gateway.example.com/v1"
    assert through("openai-responses", cfg) == through("realtime", cfg) == "gateway.example.com"
    assert through("openai-compatible", cfg) != "gateway.example.com"


# -- the user's own AI list, a pause and the rest of the task


def listed(net, tmp_path, *order):
    """The provider list with these companies on it, each allowed by the user."""
    from openpa import route_settings

    cfg = net.config(tmp_path, provider="routes:")
    s = route_settings.open_settings(cfg)
    s.change("openrouter", enabled=False)
    ledger = route_settings.open_ledger(cfg)
    for rid in order:
        extra = {"tier": "paid"} if rid == "gemini" else {}
        s.change(rid, enabled=True, model="test-model", usd_per_day=1.0, usd_in=1.0, usd_out=2.0, vision=True, **extra)
        ledger.accept(route_settings.one(rid, s.rows[rid], cfg).route)
    s.change(order=list(order))


def test_the_next_company_on_the_list_is_named_too(monkeypatch, tmp_path, net):
    listed(net, tmp_path, "anthropic", "gemini")

    async def body(a):
        net.turns = [(402, {"error": {"message": "no credit"}}), 'type "hi"\n', 'done "ok"\n']
        receipt = await a.ask("write hi")
        assert net.posts("anthropic") and net.posts("gemini")
        check(net, receipt)

    go(monkeypatch, tmp_path, net, body, provider="routes:")


def test_a_paused_and_a_continued_task_each_say_who_got_what(monkeypatch, tmp_path, net):
    listed(net, tmp_path, "anthropic", "gemini")

    async def body(a):
        net.turns = ['type "hi"\n', (402, {"error": {"message": "no credit"}})]
        first = await a.ask("write hi", state=True)
        assert first["outcome"] == "paused" and not net.posts("gemini")  # never switched halfway
        check(net, first)
        since = len(net.requests)
        net.turns = [(402, {"error": {"message": "no credit"}}), 'done "ok"\n']
        second = await a.ask("write hi", state=True)
        assert second["task"] != first["task"] and net.posts("gemini")
        check(net, second, since)

    go(monkeypatch, tmp_path, net, body, provider="routes:")


def test_a_stopped_task_says_what_it_sent(monkeypatch, tmp_path, net):
    async def body(a):
        net.turns = ["wait 4000\n"]
        shown = a.until("receipt.show")
        await a.send("input.text.append", text="wait for it")
        await a.look()
        while not net.posts("anthropic"):
            await asyncio.sleep(0.01)
        await a.s.stop()
        receipt = (await shown)["receipt"]
        assert receipt["outcome"] == "stopped"
        # A request is counted just before it goes out, so a stop at that moment
        # may leave one too many (OPA-sec-53). Never one too few.
        sent = [r for r in net.requests if r.method == "POST"]
        named = {k for k, v in NAMES.items() if v.lower() in receipt["provider"].lower()}
        assert named >= {net.company(r) for r in sent} and not receipt["local"]
        assert len(sent) <= receipt["sent"]["requests"] <= len(sent) + 1
        assert sum(r.images for r in sent) <= receipt["sent"]["screenshots"]
        # A company whose name was looked up is on the receipt, also when the stop came before its request.
        assert named >= {k for k, host in HOSTS.items() if host in net.names}

    go(monkeypatch, tmp_path, net, body, cut_off=("openai",))


def hold(monkeypatch, host, step):
    """Requests to `host` wait at `step`: opening the connection ("connect_tcp"),
    or reading the answer ("read"). Returns what is set once one waits."""
    from httpcore._backends import anyio as net_io
    from httpcore._backends.auto import AutoBackend

    there = asyncio.Event()
    connect, read, mine = AutoBackend.connect_tcp, net_io.AnyIOStream.read, []

    async def wait():
        there.set()
        await asyncio.sleep(30)

    async def connect_tcp(self, host_=None, *a, **kw):
        name = kw.get("host", host_)
        if name == host and step == "connect_tcp":
            await wait()
        stream = await connect(self, *([host_] if host_ else []), *a, **kw)
        if name == host:
            mine.append(stream)
        return stream

    async def answer(self, *a, **kw):
        if self in mine and step == "read":
            await wait()
        return await read(self, *a, **kw)

    monkeypatch.setattr(AutoBackend, "connect_tcp", connect_tcp)
    monkeypatch.setattr(net_io.AnyIOStream, "read", answer)
    return there


@pytest.mark.parametrize("step", ["connect_tcp", "read"])
def test_a_risk_check_stopped_on_its_way(monkeypatch, tmp_path, net, step):
    """OPA-sec-53: stopped while the connection opens, nothing left. Stopped
    while it waits for the answer, everything had left."""

    async def body(a):
        there = hold(monkeypatch, HOSTS["openai"], step)
        a.button = {"role": "AXButton", "label": "Frobnicate"}
        net.turns = ["click 30 30\n", 'done "ok"\n']
        shown = a.until("receipt.show")
        await a.send("input.text.append", text="press it")
        await a.look()
        await asyncio.wait_for(there.wait(), 10)
        await a.s.stop()
        receipt = (await shown)["receipt"]
        assert receipt["outcome"] == "stopped"
        assert ("OpenAI" in receipt["provider"]) == (step == "read"), receipt
        left = 1 if step == "read" else 0
        assert receipt["sent"]["requests"] == len(net.posts("anthropic")) + left

    go(monkeypatch, tmp_path, net, body)


# -- without a task


QUESTION = {"name": "q", "kind": "predicate", "instructions": "Is a dialog open?"}


def entries(a):
    from openpa.undo import receipt

    j = a.s.undo.journal
    names = [n for (n,) in j._db.execute("SELECT DISTINCT task FROM events ORDER BY seq")]
    return [r for t in names if (r := receipt.build(j, t)).request == "Another program had the screen checked"]


def test_a_check_another_program_asks_for_is_in_the_history(monkeypatch, tmp_path, net):
    """OPA-sec-52: the screen went to a company with no task and no record."""

    async def body(a):
        net.turns = ['type "hi"\n', 'done "ok"\n']
        await a.ask("write hi")
        since = len(net.requests)
        await a.s.call("decide", questions=[QUESTION])
        (r,) = entries(a)
        check(net, r.as_dict(), since)
        assert r.outcome == "finished" and r.sent["requests"] == 1 and "You asked" not in r.as_text()
        assert len(a.kinds("receipt.show")) == 1, "no window for it"
        await a.s.start("show receipt", user=True)
        assert a.kinds("receipt.show")[-1]["receipt"]["request"] == "write hi"

    go(monkeypatch, tmp_path, net, body)


def test_a_check_that_never_left_names_nobody(monkeypatch, tmp_path, net):
    async def body(a):
        there = hold(monkeypatch, HOSTS["openai"], "connect_tcp")
        await a.look()
        job = asyncio.create_task(a.s.call("decide", questions=[QUESTION]))
        await asyncio.wait_for(there.wait(), 10)
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
        (r,) = entries(a)
        assert r.outcome == "stopped" and r.local and r.sent["requests"] == 0

    go(monkeypatch, tmp_path, net, body)


def test_a_brain_with_nothing_to_do_talks_to_nobody(monkeypatch, tmp_path, net):
    async def body(a):
        await a.send("providers.list")
        await a.until("providers.state") if not a.kinds("providers.state") else None
        await a.look()
        await a.state()
        await asyncio.sleep(0.3)
        assert not net.requests and not net.names

    go(monkeypatch, tmp_path, net, body)


def test_a_key_check_asks_only_that_company_and_shows_it_nothing(monkeypatch, tmp_path, net):
    async def body(a):
        checked = a.until("providers.checked")
        await a.send("providers.check", id="deepseek")
        await checked
        assert {r.host for r in net.requests} == {"second.example.com"}
        assert all(r.method == "GET" and not r.body for r in net.requests)

    go(monkeypatch, tmp_path, net, body)
