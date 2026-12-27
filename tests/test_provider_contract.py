"""The same checks for every AI provider, against one fake server on loopback:
what is sent, what is counted, which failures are told apart, and that a key
never comes back in an error, a repr, a log line or crash text. Codex, which
speaks to a local program instead, has its own checks at the end.
"""

import asyncio
import logging
import traceback

import pytest

from fake_ai import BAD_KEY, BUSY, DOWN, DROP, ERROR_LATE, HALF, KEY, KEY_ENVS, NO_CREDIT, fake_ai
from openpa import route_settings
from openpa.providers import get_provider, openrouter_free
from openpa.providers._http import aclose_all
from openpa.providers.base import Message, ProviderError, _chain, _network, _status, blip_delay
from openpa.providers.routed import make_provider
from openpa.redact import describe_error
from openpa.types import DisplayGeometry, Frame

MESSAGES = [Message("system", "sys"), Message("user", "do it")]
IMAGE = Frame(b"\xff\xd8SCREEN", 1280, 800, 0.0, display=DisplayGeometry(1, 0, 0, 1280, 800, 1.0))
NAMES = ["openrouter", "openrouter-free", "anthropic", "openai", "gemini", "deepseek", "ollama", "custom", "nvidia"]


@pytest.fixture
def ai(monkeypatch):
    for name in (*KEY_ENVS, "NVIDIA_API_KEY"):
        monkeypatch.setenv(name, KEY)
    openrouter_free._busy.clear()
    with fake_ai() as fake:
        monkeypatch.setattr(route_settings, "NVIDIA_URL", fake.url + "/v1")
        yield fake
    openrouter_free._busy.clear()


def make(name, ai, tmp_path):
    cfg = ai.config(tmp_path)
    specs = {
        "openrouter": "openrouter:google/gemini-3.1-flash-lite",
        "openrouter-free": "openrouter:free",
        "anthropic": "anthropic:claude-haiku-5-5",
        "openai": "openai:gpt-6-luna",
        "gemini": "gemini:gemini-3.1-flash-lite",
        "deepseek": "deepseek:deepseek-flash",
        "ollama": "ollama:qwen3-vl:4b",
    }
    if name in specs:
        return get_provider(specs[name], cfg)
    row = {"model": "some/model", "enabled": True, "base_url": ai.url + "/v1"}
    return make_provider(route_settings.one(name, row, cfg), cfg)


def ask(provider, images=(IMAGE,)):
    async def go():
        try:
            return "".join([t async for t in provider.stream(list(MESSAGES), images=list(images), max_tokens=50)])
        finally:
            await aclose_all()

    return asyncio.run(go())


def fail(provider):
    with pytest.raises(Exception) as caught:
        ask(provider)
    return caught.value


def everything_said(exc) -> str:
    chain = "\n".join(f"{e!r} {e}" for e in _chain(exc))
    return "\n".join([chain, describe_error(exc), "".join(traceback.format_exception(exc))])


@pytest.mark.parametrize("name", NAMES)
def test_a_reply_is_streamed_counted_once_and_measured(name, ai, tmp_path):
    p = make(name, ai, tmp_path)
    counted = []
    p.on_request = lambda: counted.append(len(ai.posts))
    assert ask(p) == 'done "ok"\n'
    assert counted == [0], "counted once, before the request left"
    path, headers, body = ai.posts[0]
    assert "U0NSRUVO" in str(body) or "/9hTQ1JFRU4" in str(body), "the screenshot is in the request"
    assert (p.timing.input_tokens, p.timing.output_tokens) == (100, 10)
    assert KEY not in path and KEY not in str(body), "a key goes in a header only"
    if name == "ollama":
        assert KEY not in str(headers)
    if name.startswith("openrouter"):
        assert body["provider"] == {"data_collection": "deny"}


@pytest.mark.parametrize("name", NAMES)
def test_a_refused_count_sends_nothing(name, ai, tmp_path):
    p = make(name, ai, tmp_path)

    def refuse():
        raise ProviderError("the limit is reached")

    p.on_request = refuse
    assert "the limit is reached" in str(fail(p))
    assert ai.posts == []


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize(
    "answer, status",
    [(BAD_KEY, 401), (NO_CREDIT, 402), (BUSY, 429), (DOWN, 503)],
    ids=["bad key", "no credit", "busy", "down"],
)
def test_an_http_error_keeps_its_status(name, answer, status, ai, tmp_path):
    p = make(name, ai, tmp_path)
    ai.script = [answer] * 4
    exc = fail(p)
    assert next(s for e in _chain(exc) if (s := _status(e))) == status
    assert (blip_delay(exc) is not None) == (status in (429, 503))


@pytest.mark.parametrize("name", NAMES)
def test_an_error_inside_the_stream_is_a_busy_server_not_a_reply(name, ai, tmp_path):
    p = make(name, ai, tmp_path)
    ai.script = [ERROR_LATE]
    exc = fail(p)
    assert blip_delay(exc) is not None, exc


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("answer", [DROP, HALF])
def test_a_broken_connection_is_told_apart_from_a_finished_reply(name, answer, ai, tmp_path):
    p = make(name, ai, tmp_path)
    ai.script = [answer] * 4
    assert any(_network(e) for e in _chain(fail(p)))


@pytest.mark.parametrize("name", NAMES)
def test_no_key_in_an_error_a_repr_a_log_or_crash_text(name, ai, tmp_path, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    p = make(name, ai, tmp_path)
    said = [repr(p), str(p), p.name]
    for answer in (BAD_KEY, NO_CREDIT, BUSY, DOWN, DROP, HALF, ERROR_LATE):
        ai.script = [answer] * 4
        said.append(everything_said(fail(make(name, ai, tmp_path))))
    out, err = capfd.readouterr()
    for text in [*said, caplog.text, out, err]:
        assert KEY not in text and "SECRETSECRET" not in text


# ------------------------------------------------------------ OpenRouter's rules
@pytest.mark.parametrize("model", ["free", "google/gemma-4-31b-it:free", "anthropic/claude-haiku-5.5"])
def test_openrouter_always_refuses_data_collection_and_never_changes_the_id(model, ai, tmp_path):
    p = get_provider(f"openrouter:{model}", ai.config(tmp_path))
    ask(p)
    ai.script = [BUSY, DOWN, DROP]
    for _ in range(3):
        fail(get_provider(f"openrouter:{model}", ai.config(tmp_path)))
        openrouter_free._busy.clear()
    assert len(ai.posts) >= 4
    for _, _, body in ai.posts:
        assert body["provider"]["data_collection"] == "deny"
        assert "models" not in body and "route" not in body  # no fallback list of OpenRouter's own
        assert body["model"].endswith(":free") if model.endswith("free") else body["model"] == model


def test_the_free_list_names_free_models_only():
    assert all(m.id.endswith(":free") for m in openrouter_free.models())
    openrouter_free.data.cache_clear()


def test_a_list_with_a_paid_id_is_refused(monkeypatch):
    monkeypatch.setattr(openrouter_free, "data", lambda: {"models": [{"id": "x/paid", "vision": True}]})
    with pytest.raises(ProviderError, match=":free"):
        openrouter_free.models()


def test_a_busy_free_model_is_skipped_then_text_only_with_a_list_only(ai, tmp_path):
    cfg = ai.config(tmp_path)
    vision = [m.id for m in openrouter_free.models() if m.vision and not m.training]
    text = [m.id for m in openrouter_free.models() if not m.vision and not m.training]
    p = get_provider("openrouter:free", cfg)
    ai.script = [BUSY] * len(vision)
    for i in range(len(vision)):
        p.begin_turn(elements=True)
        assert p.name == f"openrouter:{vision[i]}"
        assert p.recover(fail(p)) is True
    # Every model that sees pictures is busy. Without a list of what is on screen nobody is asked.
    blind = get_provider("openrouter:free", cfg)
    with pytest.raises(ProviderError, match="needs a list"):
        blind.begin_turn(elements=False)
    asked = len(ai.posts)
    p.begin_turn(elements=True)
    assert p.name == f"openrouter:{text[0]}" and p.supports_images is False
    ask(p)  # even when a caller still passes the picture
    body = ai.posts[-1][2]
    assert len(ai.posts) == asked + 1 and body["model"] == text[0]
    assert "image" not in str(body) and "No screenshot is attached" in str(body)


def test_a_key_problem_or_the_day_limit_does_not_try_the_next_free_model(ai, tmp_path):
    from fake_ai import DAY_OVER

    for answer in (BAD_KEY, NO_CREDIT, DAY_OVER):
        p = get_provider("openrouter:free", ai.config(tmp_path))
        ai.script = [answer]
        assert p.recover(fail(p)) is False


def test_geminis_thinking_tokens_are_paid_output(ai, tmp_path, monkeypatch):
    def with_thoughts(path, text, tokens=(100, 10)):
        usage = {"promptTokenCount": 100, "candidatesTokenCount": 10, "thoughtsTokenCount": 40}
        part = {"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}
        return [{"candidates": [part], "usageMetadata": usage}]

    monkeypatch.setattr("fake_ai.reply", with_thoughts)
    p = make("gemini", ai, tmp_path)
    ask(p)
    assert (p.timing.input_tokens, p.timing.output_tokens) == (100, 50)
