"""Stream text commands from the OpenAI Responses SSE endpoint."""

import base64
import json
import os
from dataclasses import asdict

import httpx

from . import _http
from ._http import _safe_error_text
from .base import Frame, Message, ProviderError, StreamTiming, parse_retry_after


# What an error event after HTTP 200 would have been as a status.
STREAM_ERRORS = {"rate_limit_exceeded": 429, "server_error": 500}


def image_part(frame: Frame):
    data = base64.b64encode(frame.jpeg).decode("ascii")
    return {"type": "input_image", "image_url": "data:image/jpeg;base64," + data}


def inputs(messages, images):
    items = [{"role": m.role, "content": m.content} for m in messages]
    if images:
        if not items or items[-1]["role"] != "user":
            items.append({"role": "user", "content": ""})
        text = items[-1]["content"]
        parts = [{"type": "input_text", "text": text}] if text else []
        items[-1]["content"] = parts + [image_part(f) for f in images]
    return items


class OpenAIResponses:
    supports_images = True
    supports_audio_in = False
    on_request = None

    def __init__(self, model="gpt-6-luna", *, api_key=None, base_url="https://api.openai.com/v1"):
        self.model = model
        self.name = f"openai:{model}"
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timing = StreamTiming()

    async def stream(self, messages: list[Message], *, images=(), tools=(), max_tokens=800):
        self.timing = StreamTiming()
        body = {
            "model": self.model,
            "input": inputs(messages, images),
            "stream": True,
            "store": False,
            "max_output_tokens": max_tokens,
        }
        if tools:
            body["tools"] = [{"type": "function", **asdict(t)} for t in tools]
        key = self.api_key or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise ProviderError("no OpenAI API key (set OPENAI_API_KEY)")
        # The pooled client of this base URL: the connection of the last turn
        # (or the session's warm-up) is reused instead of a new TLS setup.
        c = _http.client(self.base_url)
        request = c.build_request(
            "POST", f"{self.base_url}/responses", headers={"Authorization": f"Bearer {key}"}, json=body
        )
        if self.on_request is not None:
            self.on_request()
        try:
            response = await c.send(request, stream=True)
        except httpx.HTTPError as exc:
            # Only the exception type: its text carries the endpoint URL.
            raise ProviderError(f"OpenAI Responses: {type(exc).__name__}") from None
        handed_off = False
        try:
            self.timing.mark_headers()
            host = httpx.URL(self.base_url).host
            if not response.is_success:
                # The body says why (invalid_api_key, model_not_found,
                # rate_limit_exceeded); keys are scrubbed from it.
                reason = _safe_error_text(await response.aread(), limit=200)
                raise ProviderError(
                    f"HTTP {response.status_code} from {host}" + (f": {reason}" if reason else ""),
                    status=response.status_code,
                    retry_after=parse_retry_after(response.headers.get("retry-after")),
                )
            pending: list[str] = []  # the data lines of an event that is not complete yet
            message, line_open = None, False  # the output message the last text was in, and whether its line is open
            lines = _http.stream_lines(response)
            async for data in _http._sse_data(response, lines):
                if data is _http.DONE:
                    self.timing.mark_done()
                    handed_off = True
                    _http.finish_later(response, lines)  # the connection goes back to the pool
                    return
                if data is None and not pending:
                    continue
                whole = "\n".join(pending) if data is None else data
                if data is not None and pending:
                    pending.append(data)
                    continue
                pending = []
                try:
                    event = json.loads(whole)
                except json.JSONDecodeError as exc:
                    if data is not None and exc.pos == len(whole):
                        pending = [data]  # it goes on in the next data line
                        continue
                    raise ProviderError(f"{host} sent a reply that is not valid JSON") from None
                kind = event.get("type") if isinstance(event, dict) else None
                if not isinstance(kind, str):
                    raise ProviderError(f"{host} sent a stream event with no type")
                if kind == "response.output_text.delta":
                    delta = event.get("delta")
                    if not isinstance(delta, str):
                        raise ProviderError(f"{host} sent a text delta that is not text")
                    self.timing.mark_token()
                    # A reply can hold several messages (a comment, then the
                    # commands). They are separate texts: joined, the first
                    # command would be lost in the sentence before it. Some
                    # servers change item_id inside one message, so
                    # output_index counts first.
                    index = event.get("output_index")
                    part = event.get("item_id") if index is None else index
                    if line_open and None not in (part, message) and part != message:
                        delta = "\n" + delta
                    message = part
                    if delta:
                        line_open = not delta.endswith("\n")
                    yield delta
                elif kind == "response.completed":
                    done = event.get("response")
                    if not isinstance(done, dict):
                        raise ProviderError(f"{host} sent a completed event with no response object")
                    self.timing.mark_done()
                    usage = done.get("usage")
                    usage = usage if isinstance(usage, dict) else {}
                    self.timing.input_tokens = usage.get("input_tokens")
                    self.timing.output_tokens = usage.get("output_tokens")
                    handed_off = True
                    _http.finish_later(response, lines)  # the connection goes back to the pool
                    return
                elif kind in (
                    "error",
                    "response.failed",
                    "response.incomplete",
                    "response.refusal.done",
                ):
                    reason = _event_reason(event)
                    status = next((s for code, s in STREAM_ERRORS.items() if code in reason), None)
                    raise ProviderError(f"OpenAI Responses: {kind}{reason}", status=status)
            raise ProviderError("Responses stream ended prematurely")
        except httpx.HTTPError as exc:
            raise ProviderError(f"OpenAI Responses: {type(exc).__name__}") from None
        finally:
            if not handed_off:
                await response.aclose()


def _event_reason(event: dict) -> str:
    """ ": <code>: <message>" of an error event, scrubbed, or ""."""
    err = event.get("error")
    if not isinstance(err, dict):
        response = event.get("response")
        err = response.get("error") or response.get("incomplete_details") if isinstance(response, dict) else None
    if not isinstance(err, dict):
        return ""
    text = _safe_error_text(json.dumps({"error": err}).encode(), limit=200)
    return f": {text}" if text else ""


def create(model, config):
    return OpenAIResponses(
        model,
        api_key=config.api_key("openai"),
        base_url=config.base_url("openai") or "https://api.openai.com/v1",
    )
