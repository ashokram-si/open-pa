"""freefall 980: after the proxy changed, calls to a hosted model still went to
the old one until Open PA was started again."""

import asyncio

import pytest

from openpa.providers import _http


@pytest.fixture
def proxies(monkeypatch):
    now = {}
    monkeypatch.setattr(_http, "getproxies", lambda: dict(now), raising=False)
    monkeypatch.setattr(_http, "_clients", {})
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    return now


def test_a_new_proxy_gets_a_new_connection_pool(proxies):
    async def run():
        first = _http.client("https://models.invalid")
        assert _http.client("https://models.invalid") is first
        proxies["https"] = "http://127.0.0.1:9"
        second = _http.client("https://models.invalid")
        assert second is not first and _http.client("https://models.invalid") is second
        assert not first.is_closed  # a reply may still be coming in on it
        await _http.aclose_all()
        assert first.is_closed and second.is_closed

    asyncio.run(run())


def test_a_model_on_this_computer_uses_no_proxy(proxies):
    async def run():
        first = _http.client("http://127.0.0.1:11434")
        proxies["http"] = "http://127.0.0.1:9"
        assert _http.client("http://127.0.0.1:11434") is first
        await _http.aclose_all()

    asyncio.run(run())
