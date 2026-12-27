"""Small shared HTTP helpers for adapters (httpx only, no vendor SDKs)."""

from __future__ import annotations

import asyncio
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, AsyncGenerator, AsyncIterator, Callable, Iterator
from urllib.request import getproxies

import httpx

from ..config import _is_loopback
from ..first_model import cannot_see
from ..redact import redact_provider_text
from .base import ProviderError, StreamTiming, parse_retry_after

DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=30.0, pool=10.0)
# A model server on this computer (Ollama, LM Studio, vLLM...) may need well
# over a minute before its first token on a modest GPU or the CPU, most of it
# reading a large screenshot (public #1225). Nothing is billed and nothing
# leaves the machine, so it gets longer; the task's own time limit
# (max_seconds) still ends a run that takes too long.
LOCAL_TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=10.0)


def timeout_for(url: str) -> httpx.Timeout:
    """LOCAL_TIMEOUT for a loopback server, DEFAULT_TIMEOUT for anything else."""
    try:
        host = httpx.URL(url).host
    except Exception:
        return DEFAULT_TIMEOUT
    return LOCAL_TIMEOUT if host and _is_loopback(host) else DEFAULT_TIMEOUT


USER_AGENT = "openpa/0.1"
PROXY_UNUSABLE = (
    "Open PA cannot use the proxy set on this computer (system settings or a *_PROXY variable). "
    "Set an http:// or https:// proxy for hosted models, or pick a model on this computer."
)
_LINE_END = re.compile(r"\r\n|\n|\r(?!\Z)")

# How long an idle pooled connection is kept for the next call. httpx's own
# default is 5 s, shorter than the pause between two requests of a user, so
# the first call of every task paid a new TCP and TLS setup (tens to
# hundreds of ms, depending on the network; BENCHMARKS.md, "Model calls"). A
# connection the server has closed in the meantime is seen as closed when it
# is next taken from the pool and replaced.
KEEPALIVE_S = 120.0
LIMITS = httpx.Limits(keepalive_expiry=KEEPALIVE_S)
WARM_TIMEOUT = httpx.Timeout(5.0)

# base URL -> (event loop, pooled client). An httpx.AsyncClient belongs to
# the loop that first used it (its pool holds loop-owned sockets and locks),
# so a client from a finished loop must never be handed to the next one: the
# CLI runs several asyncio.run() blocks in one process.
_clients: dict[str, tuple[asyncio.AbstractEventLoop, httpx.AsyncClient]] = {}
# Clients of an earlier proxy setting: a reply may still be coming in on them.
_old_clients: list[tuple[asyncio.AbstractEventLoop, httpx.AsyncClient]] = []


def _proxy_mark() -> int:
    """Changes when the proxy settings do (httpx reads them only once, when a
    client is made). A hash: the settings can hold a password."""
    return hash(tuple(sorted(getproxies().items())))


def _origin(url: str) -> str:
    """Keep local and remote pools separate without caching paths or query strings."""
    target = httpx.URL(url)
    return f"{target.scheme}://{target.netloc.decode('ascii')}"


# How far the requests of one risk check got: {"connecting": True, "left": True}.
_progress: ContextVar[dict[str, bool] | None] = ContextVar("progress", default=None)


@contextmanager
def unless_sent(take_back: Callable[[], None]) -> Iterator[None]:
    """Call `take_back` when the requests made inside were proven not to
    leave: a connection was being opened and nothing was written to one."""
    seen: dict[str, bool] = {}
    token = _progress.set(seen)
    try:
        yield
    finally:
        _progress.reset(token)
        if seen.get("connecting") and not seen.get("left"):
            take_back()


async def _watch_progress(request: httpx.Request) -> None:
    seen = _progress.get()
    if seen is None:
        return

    async def trace(event: str, _info: Any) -> None:
        opening = event.startswith(("connection.connect_", "connection.start_tls.", "connection.retry."))
        seen["connecting" if opening else "left"] = True

    request.extensions = {**request.extensions, "trace": trace}


def client(base_url: str = "") -> httpx.AsyncClient:
    """One pooled client per base URL and event loop so TLS sessions are reused."""
    loop = asyncio.get_running_loop()
    # Match doctor: a local model should not require NO_PROXY to be reachable.
    local = _is_loopback(httpx.URL(base_url).host)
    mark = 0 if local else _proxy_mark()
    entry = _clients.get(base_url)
    if (
        entry is not None
        and entry[0] is loop
        and not entry[1].is_closed
        and getattr(entry[1], "_proxies", mark) != mark
    ):
        _old_clients.append(_clients.pop(base_url))
        entry = None
    if entry is None or entry[0] is not loop or entry[1].is_closed:
        try:
            c = httpx.AsyncClient(
                timeout=timeout_for(base_url),
                headers={"user-agent": USER_AGENT},
                trust_env=not local,
                limits=LIMITS,
                event_hooks={"request": [_watch_progress]},
            )
        except (ValueError, ImportError):
            # httpx refuses to start with a SOCKS4 or unknown proxy. Its text
            # can hold the proxy's password; never go direct instead.
            raise ProviderError(PROXY_UNUSABLE) from None
        c._proxies = mark  # type: ignore[attr-defined]
        _clients[base_url] = (loop, c)
    else:
        c = entry[1]
    return c


async def warm(base_url: str) -> bool:
    """Open the pooled connection to a model server before its first call:
    one HEAD of the server's root, without a key, a model name or anything
    from the screen, so the next real request skips DNS, TCP and TLS setup.
    Servers on this computer gain nothing and are left alone. Any answer
    counts; any failure is ignored (the real request reports its own).
    True when the connection was opened."""
    if not base_url:
        return False
    try:
        target = httpx.URL(base_url)
        if target.scheme != "https" or not target.host or _is_loopback(target.host):
            return False
        resp = await client(base_url).head(_origin(base_url) + "/", timeout=WARM_TIMEOUT)
        await resp.aclose()
        return True
    except asyncio.CancelledError:
        raise
    except Exception:
        return False


async def aclose_all() -> None:
    """Close this loop's pooled clients. Clients from another loop cannot be
    closed safely from here; they are dropped and reclaimed by the GC."""
    loop = asyncio.get_running_loop()
    for key in [k for k, (owner, _) in _clients.items() if owner is loop]:
        await _clients.pop(key)[1].aclose()
    for item in [i for i in _old_clients if i[0] is loop]:
        _old_clients.remove(item)
        await item[1].aclose()


def _safe_error_text(body: bytes, limit: int = 400) -> str:
    """Error message only, with credentials scrubbed. Drops account ids and
    other echoed fields; keeps the error code when the body has one."""
    text = body.decode("utf-8", "replace")
    try:
        data = json.loads(text)
        err = data.get("error", data) if isinstance(data, dict) else data
        if isinstance(err, list) and err and isinstance(err[0], dict):
            err = err[0].get("error", err[0])
        if isinstance(err, dict):
            text = str(err.get("message") or err.get("type") or err.get("status") or err)
            code = err.get("code") or err.get("status")
            if isinstance(code, (str, int)) and str(code) not in text:
                # After the message, not before: "invalid_api_key: Incorrect..."
                # reads to redact() as "api_key: <value>" and loses a word.
                text = f"{text} ({code})"
        else:
            text = str(err)
    except (ValueError, AttributeError):
        pass
    # Scrub before cutting, so a key is never left half-visible at the limit.
    return redact_provider_text(text)[:limit]


# After a stream's last event only the end of the HTTP body is left (the
# chunked-encoding terminator, already on its way). Reading it gives the
# connection back to the pool; left unread, httpx closed the connection, so
# every streamed call paid a new TCP and TLS setup. It is read off the
# caller's path (finish_later): the reply is complete at its last event, and
# a server that keeps the body open after it delays nothing; past DRAIN_S
# the connection is closed as before. A stopped run (Esc) never gets here:
# its stream is closed at once.
DRAIN_S = 1.0
_finishing: set[asyncio.Task] = set()


async def drain(rest: AsyncIterator[Any]) -> None:
    """Read what is left of a stream whose last event has arrived."""
    try:
        async with asyncio.timeout(DRAIN_S):
            async for _ in rest:
                pass
    except (TimeoutError, httpx.HTTPError, ProviderError):
        pass


def finish_later(resp: httpx.Response, rest: AsyncIterator[Any]) -> None:
    """Read the rest of `resp` (its lines iterator `rest`) in the background,
    then close it. A fully read response has already gone back to the pool."""

    async def finish() -> None:
        try:
            await drain(rest)
        finally:
            await resp.aclose()

    task = asyncio.create_task(finish())
    _finishing.add(task)
    task.add_done_callback(_finishing.discard)


async def stream_lines(resp: httpx.Response) -> AsyncIterator[str]:
    """The lines of an event stream. Not aiter_lines: that one also splits at
    signs JSON text may hold as they are (U+2028, U+2029, U+0085)."""
    rest = ""
    async for text in resp.aiter_text():
        rest += text
        # A last "\r" may be half of "\r\n": it waits for the next piece.
        *lines, rest = _LINE_END.split(rest)
        for line in lines:
            yield line
    if rest:
        yield rest.removesuffix("\r")


DONE = object()  # the `data: [DONE]` line: the server sends no more events


async def _sse_data(resp: httpx.Response, lines: AsyncIterator[str]) -> AsyncIterator[Any]:
    """Mark event boundaries with None, including a missing final blank line;
    DONE after `data: [DONE]`."""
    saw_data = False
    other = ""  # a plain answer instead of a stream: some servers send errors so
    async for line in lines:
        if not line:
            yield None
        elif line.startswith("data:"):
            data = line[5:].strip()
            if not data:
                continue
            saw_data = True
            if data == "[DONE]":
                yield None
                yield DONE
                return
            yield data
        elif not saw_data and len(other) < 2000 and not line.startswith((":", "event:", "id:", "retry:")):
            other += line + "\n"
    if not saw_data:
        kind = resp.headers.get("content-type", "").split(";")[0] or "no content type"
        why = f": {_safe_error_text(other[:2000].encode())}" if '"error"' in other else ""
        raise ProviderError(f"{resp.url.host} sent no stream events (reply type {kind})" + why)
    yield None


def model_not_found_hint(model_spec: str) -> str:
    """After a 404: which model Open PA asked for, and where that name is
    set (public #1276: a config model that was not the one used)."""
    vendor = model_spec.partition(":")[0]
    return (
        f' Open PA asked this server for the model "{model_spec}", from the `provider` setting.'
        " Pick a model the server has: in the app, Settings > Models; in ~/.config/openpa/config.toml,"
        f' provider = "{vendor}:<model name>".'
    )


# How Ollama, llama.cpp, vLLM and LM Studio refuse a picture.
_NO_PICTURES = re.compile(
    r"(?:does not|doesn't) support (?:multimodal|images?\b|vision)|not a multimodal model|"
    r"image input is not supported|required for image input",
    re.I,
)


async def sse_json(
    url: str,
    *,
    headers: dict[str, str],
    payload: dict[str, Any],
    timing: StreamTiming | None = None,
    base_url: str = "",
    model_spec: str = "",
    last: Callable[[dict[str, Any]], bool] | None = None,
    before: Callable[[], None] | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """POST `payload` and yield each SSE `data:` JSON object as it arrives.
    `model_spec` ("ollama:qwen2.5vl:7b") is named when the server answers 404.
    `last` tells the event after which the server sends nothing more: it is
    the last one yielded, and the caller may stop there (the rest of the body
    is read in the background, finish_later). `before` runs right before the
    request is sent and may refuse it by raising (Provider.on_request)."""
    c = client(base_url or _origin(url))
    if before is not None:
        before()
    resp = await c.send(c.build_request("POST", url, headers=headers, json=payload), stream=True)
    handed_off = False
    try:
        if timing:
            timing.mark_headers()
        if resp.status_code >= 400:
            body = await resp.aread()
            text = f"HTTP {resp.status_code} from {httpx.URL(url).host}: {_safe_error_text(body)}"
            if resp.status_code == 404 and model_spec:
                text += model_not_found_hint(model_spec)
            elif resp.status_code < 500 and _NO_PICTURES.search(text):
                text = cannot_see(model_spec.partition(":")[2] or "This AI model")
            raise ProviderError(
                text,
                status=resp.status_code,
                retry_after=parse_retry_after(resp.headers.get("retry-after")),
            )
        lines = stream_lines(resp)
        pending: list[str] = []
        async for data in _sse_data(resp, lines):
            if data is DONE:
                if timing:
                    timing.ended = True
                handed_off = True
                finish_later(resp, lines)
                return
            if data is None:
                if not pending:
                    continue
                raw = "\n".join(pending)
                pending.clear()
            elif pending:
                pending.append(data)
                continue
            else:
                # Some compatible servers omit separators between complete objects.
                raw = data
            try:
                event = json.loads(raw)
            except json.JSONDecodeError as exc:
                # Only an incomplete first line can continue after a newline.
                if data is not None and exc.pos == len(raw):
                    pending.append(data)
                    continue
                if timing is None or timing.first_token_at is None:
                    continue  # noise before the reply starts
                # Text is missing here. Skipping it would join the words
                # around it into a command the model never wrote.
                raise ProviderError(f"{httpx.URL(url).host} sent a piece of the reply that can't be read") from None
            if isinstance(event, dict):
                if last is not None and last(event):
                    handed_off = True
                    finish_later(resp, lines)
                    yield event
                    return
                yield event
    finally:
        if not handed_off:
            await resp.aclose()


async def post_json(
    url: str, *, headers: dict[str, str], payload: dict[str, Any], base_url: str = "", timeout: float | None = None
) -> dict[str, Any]:
    c = client(base_url or _origin(url))
    resp = await c.post(url, headers=headers, json=payload, timeout=timeout or timeout_for(url))
    if resp.status_code >= 400:
        raise ProviderError(
            f"HTTP {resp.status_code} from {httpx.URL(url).host}: {_safe_error_text(resp.content)}",
            status=resp.status_code,
            retry_after=parse_retry_after(resp.headers.get("retry-after")),
        )
    try:
        data = resp.json()
    except ValueError:
        raise ProviderError(f"invalid JSON from {httpx.URL(url).host}") from None
    if not isinstance(data, dict):
        raise ProviderError(f"unexpected response from {httpx.URL(url).host}")
    return data
