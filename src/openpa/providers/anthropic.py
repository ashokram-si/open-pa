"""Anthropic Messages API (streaming SSE) over httpx."""

from __future__ import annotations

import re
from contextlib import aclosing
from typing import AsyncIterator, Sequence

from ._http import sse_json
from .base import Frame, Message, ProviderError, StreamTiming, ToolSpec

# What an error event after HTTP 200 would have been as a status
# (platform.claude.com/docs/en/api/errors).
STREAM_ERRORS = {"rate_limit_error": 429, "api_error": 500, "timeout_error": 504, "overloaded_error": 529}
API_VERSION = "2023-06-01"

# Claude counts thinking against max_tokens, and Claude 5 models think unless
# told not to (some of them cannot turn it off at all). At the planner's 600
# tokens a turn that thinks longer ends with no command (public #2971). The
# same room thinking Gemini and reasoning OpenRouter turns get, on top of the
# caller's own max_tokens; room a reply does not use costs nothing. Never above
# the Claude 5 output cap, which the server would refuse.
THINKING_HEADROOM = 2048
MAX_OUTPUT_CAP = 128000
CLAUDE_GENERATION = re.compile(r"claude-(?:[a-z]+-)?(\d+)")  # claude-haiku-5-5, claude-3-5-haiku-20241022


def output_budget(model: str, max_tokens: int) -> int:
    """max_tokens for a reply of `max_tokens` visible tokens. Claude 4 and
    older think only when asked, which Open PA never does, and a model that
    is not Claude (behind a compatible server) may have a lower output cap:
    both get what the caller asked for. A Claude name we cannot read gets the
    room."""
    if "claude" not in model:
        return max_tokens
    m = CLAUDE_GENERATION.search(model)
    if m and int(m.group(1)) < 5:
        return max_tokens
    return max(max_tokens, min(max_tokens + THINKING_HEADROOM, MAX_OUTPUT_CAP))


CACHE = {"type": "ephemeral"}
# Prices of cached input against plain input (docs: prompt caching, 5 minutes).
# Some models read for less; the higher one keeps the daily limit honest.
CACHE_WRITE, CACHE_READ = 1.25, 0.1
USAGE = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def _count(v: object) -> int | None:
    return v if type(v) is int and v >= 0 else None


def build_payload(model: str, messages: list[Message], images: Sequence[Frame], max_tokens: int) -> dict:
    system = "\n\n".join(m.content for m in messages if m.role == "system")
    convo: list[dict] = []
    for m in messages:
        if m.role == "system":
            continue
        convo.append({"role": m.role, "content": [{"type": "text", "text": m.content}]})
    if images:
        if not convo or convo[-1]["role"] != "user":
            convo.append({"role": "user", "content": []})
        blocks = [
            {"type": "image", "source": {"type": "base64", "media_type": f.mime, "data": f.b64()}} for f in images
        ]
        # Images before the text of the last user turn, as Anthropic recommends.
        convo[-1]["content"] = blocks + convo[-1]["content"]
    payload = {"model": model, "max_tokens": output_budget(model, max_tokens), "messages": convo, "stream": True}
    if system:
        # The same rules start every request, so the server may keep them ready
        # for the next turn (prompt caching, 5 minutes; a text that is too
        # short is simply not kept). Never the task, the button list or the
        # picture: those change every turn.
        payload["system"] = [{"type": "text", "text": system, "cache_control": CACHE}]
    return payload


class AnthropicProvider:
    supports_images = True
    supports_audio_in = False
    on_request = None
    input_markup = CACHE_WRITE  # what a first request may cost over the plain price

    def __init__(self, model: str, api_key: str | None, base_url: str):
        self.model = model
        self.name = f"anthropic:{model}"
        self._key = api_key
        self.base_url = base_url
        self.timing = StreamTiming()

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        if not self._key:
            raise ProviderError("no Anthropic API key (set ANTHROPIC_API_KEY)")
        self.timing = StreamTiming()
        headers = {"x-api-key": self._key, "anthropic-version": API_VERSION, "content-type": "application/json"}
        payload = build_payload(self.model, messages, images, max_tokens)
        events = sse_json(
            f"{self.base_url}/messages",
            headers=headers,
            payload=payload,
            timing=self.timing,
            base_url=self.base_url,
            model_spec=self.name,
            before=self.on_request,
            last=lambda ev: ev.get("type") == "message_stop",
        )
        async with aclosing(events):
            async for ev in events:
                kind = ev.get("type")
                if kind == "content_block_delta":
                    delta = ev.get("delta")
                    if not isinstance(delta, dict):
                        raise ProviderError("Anthropic sent an invalid content block delta")
                    if delta.get("type") != "text_delta":
                        continue
                    text = delta.get("text")
                    if not isinstance(text, str):
                        raise ProviderError("Anthropic sent an invalid content block delta")
                    if text:
                        self.timing.mark_token()
                        yield text
                elif kind == "message_start":
                    usage = ev.get("message", {}).get("usage", {})
                    plain, wrote, read = (_count(usage.get(k)) for k in USAGE)
                    if plain is not None:
                        self.timing.input_tokens = plain + (wrote or 0) + (read or 0)
                        self.timing.paid_input = plain + CACHE_WRITE * (wrote or 0) + CACHE_READ * (read or 0)
                elif kind == "message_delta":
                    self.timing.output_tokens = ev.get("usage", {}).get("output_tokens")
                    if (ev.get("delta") or {}).get("stop_reason") == "max_tokens":
                        self.timing.truncated = True
                elif kind == "error":
                    name = str(ev.get("error", {}).get("type", "unknown"))
                    raise ProviderError(f"Anthropic error: {name}", status=STREAM_ERRORS.get(name))
                elif kind == "message_stop":
                    self.timing.mark_done()
                    return
        raise ProviderError("Anthropic stream ended before message_stop")


def create(model: str, config) -> AnthropicProvider:
    return AnthropicProvider(model, config.api_key("anthropic"), config.base_url("anthropic"))
