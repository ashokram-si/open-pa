"""Google Gemini `streamGenerateContent` (SSE) over httpx."""

from __future__ import annotations

import re
from contextlib import aclosing
from typing import Any, AsyncIterator, Mapping, Sequence

from ..redact import redact_provider_text
from ._http import sse_json
from .base import Frame, Message, ProviderError, StreamTiming, ToolSpec

# Error text shown to the user is cut here (after scrubbing, never before).
ERROR_TEXT_LIMIT = 400
# Google's whole message when a field value is refused without saying which
# one. The thinking setting is the only model-specific field we send, so this
# one is treated as a thinking rejection too.
_GENERIC_INVALID_ARGUMENT = "request contains an invalid argument"


# Generation 4 models are also named without their number: gemini-helium.
_NAMED_4 = re.compile(r"gemini-(?:helium|hydrogen|neon|argon|carbon)\b")


def _version(model: str) -> tuple[int, int]:
    if m := re.search(r"gemini-(\d+)(?:\.(\d+))?", model):
        return int(m[1]), int(m[2] or 0)
    return (4, 0) if _NAMED_4.search(model) else (2, 0)


def takes_temperature(model: str) -> bool:
    """3.5 Flash-Lite, 3.6 and later no longer document `temperature`."""
    version = _version(model)
    return version < (3, 5) or (version == (3, 5) and "lite" not in model)


def default_thinking(model: str) -> dict | None:
    """Lowest-latency thinking setting for a control loop.

    Gemini 2.x Flash takes `thinkingBudget: 0`; Gemini 3.x Flash (except 3.8)
    uses `thinkingLevel: minimal`; Gemini 4 models and `gemini-3.8-flash`
    reject `minimal` and support `low` as their lowest level. Gemini 2/3 Pro
    models keep defaults.
    """
    major, minor = _version(model)
    if major >= 4:
        if any(tag in model for tag in ("live", "image", "tts", "embedding", "decision")):
            return None
        return {"thinkingLevel": "low"}
    if "flash" not in model:
        return None
    if major < 3:
        return {"thinkingBudget": 0}
    if major == 3 and minor >= 8:
        return {"thinkingLevel": "low"}
    return {"thinkingLevel": "minimal"}


def stream_error_text(err: Any) -> str:
    """`STATUS: message` for an error object Gemini sends inside a stream (or
    a Live session), scrubbed of keys and cut to ERROR_TEXT_LIMIT."""
    if not isinstance(err, Mapping):
        return redact_provider_text(str(err))[:ERROR_TEXT_LIMIT]
    status = str(err.get("status") or err.get("code") or "unknown")
    message = str(err.get("message") or "").strip()
    text = f"{status}: {message}" if message and status not in message else (message or status)
    return redact_provider_text(text)[:ERROR_TEXT_LIMIT]


def is_thinking_rejection(exc: Exception) -> bool:
    """True when an HTTP 400 is about the thinking setting: its message names
    thinking (thinkingLevel, thinkingBudget, thinking_config ...) or is
    Google's generic invalid-argument message. A bad key, an unsupported
    region or any other 400 is not retried."""
    text = str(exc)
    if "HTTP 400" not in text:
        return False
    lower = text.lower()
    # The HTTP error text ends with the body's code when it has one: "... (400)".
    lower = re.sub(r"\s*\([^()]*\)\s*$", "", lower.rstrip())
    return "think" in lower or lower.rstrip().rstrip(".").endswith(_GENERIC_INVALID_ARGUMENT)


# Gemini counts thinking tokens against maxOutputTokens: gemini-4-hydrogen at
# thinkingLevel low spent 53 to 183 of them on one planner turn, and with a
# budget below that it returned no text (finishReason MAX_TOKENS). A model
# that may think gets this much room on top of the turn's own max_tokens;
# unused room costs nothing.
THINKING_HEADROOM = 2048
# The lowest output cap among current models (gemini-4-argon and -carbon).
MAX_OUTPUT_CAP = 32768


def output_budget(max_tokens: int, thinking: dict | None) -> int:
    """maxOutputTokens for a turn of `max_tokens` visible tokens. No headroom
    when thinking is off (thinkingBudget 0) or minimal; otherwise the model
    may think, at the level asked or at its own default."""
    if thinking and (thinking.get("thinkingBudget") == 0 or thinking.get("thinkingLevel") == "minimal"):
        return max_tokens
    return max(max_tokens, min(max_tokens + THINKING_HEADROOM, MAX_OUTPUT_CAP))


def build_payload(messages: list[Message], images: Sequence[Frame], max_tokens: int, thinking: dict | None) -> dict:
    system = "\n\n".join(m.content for m in messages if m.role == "system")
    contents: list[dict] = []
    for m in messages:
        if m.role == "system":
            continue
        role = "model" if m.role == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": m.content}]})
    if images:
        if not contents or contents[-1]["role"] != "user":
            contents.append({"role": "user", "parts": []})
        parts = [{"inline_data": {"mime_type": f.mime, "data": f.b64()}} for f in images]
        contents[-1]["parts"] = parts + contents[-1]["parts"]
    gen: dict = {"maxOutputTokens": output_budget(max_tokens, thinking), "temperature": 0.2}
    if thinking:
        gen["thinkingConfig"] = dict(thinking)
    payload: dict = {"contents": contents, "generationConfig": gen}
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    return payload


def _drop_thinking_for_retry(payload: dict, exc: ProviderError, max_tokens: int) -> bool:
    """Retry a bad request once, reusing the frames encoded for this turn."""
    # Only the prefix comes from the HTTP status. The error body or an SSE
    # error on a successful response can also mention "HTTP 400".
    if not str(exc).startswith("HTTP 400 from "):
        return False
    gen = payload["generationConfig"]
    if gen.pop("thinkingConfig", None) is None:
        return False
    # Now the model thinks as much as it does by default, out of this budget.
    gen["maxOutputTokens"] = output_budget(max_tokens, None)
    return True


class GeminiProvider:
    on_request = None
    supports_images = True
    supports_audio_in = True  # via inline audio parts; the MVP streams text only
    # Gemini writes points on a 0-1000 grid whatever the prompt asks; the brain
    # converts them to the frame's pixels (commands.grid_to_frame).
    coordinate_space = "norm1000"

    def __init__(self, model: str, api_key: str | None, base_url: str, thinking: dict | None | str = "auto"):
        self.model = model.removeprefix("models/")
        self.name = f"gemini:{self.model}"
        self._key = api_key
        self.base_url = base_url
        # Flash models think by default; for a control loop latency matters more.
        self.thinking = default_thinking(self.model) if thinking == "auto" else thinking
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
            raise ProviderError("no Gemini API key (set GEMINI_API_KEY)")
        url = f"{self.base_url}/models/{self.model}:streamGenerateContent?alt=sse"
        headers = {"x-goog-api-key": self._key, "content-type": "application/json"}
        self.timing = StreamTiming()
        payload = build_payload(messages, images, max_tokens, self.thinking)
        if not takes_temperature(self.model):
            payload["generationConfig"].pop("temperature", None)
        retried = False
        while True:
            yielded = False
            try:
                events = sse_json(
                    url,
                    headers=headers,
                    payload=payload,
                    timing=self.timing,
                    base_url=self.base_url,
                    model_spec=self.name,
                    before=self.on_request,
                )
                async with aclosing(events):
                    async for ev in events:
                        if "error" in ev:
                            err = ev["error"]
                            code = err.get("code") if isinstance(err, dict) else None
                            raise ProviderError(
                                f"Gemini error: {stream_error_text(err)}", status=code if type(code) is int else None
                            )
                        for cand in ev.get("candidates", []):
                            for part in cand.get("content", {}).get("parts", []):
                                text = part.get("text")
                                if text and not part.get("thought"):
                                    self.timing.mark_token()
                                    # Any output rules out retrying the first request.
                                    # Only a nonblank reply confirms the fallback.
                                    if not yielded:
                                        yielded = not retried or not text.isspace()
                                    yield text
                            self.timing.ended = self.timing.ended or bool(cand.get("finishReason"))
                            if cand.get("finishReason") == "MAX_TOKENS":
                                self.timing.truncated = True
                        usage = ev.get("usageMetadata")
                        if usage:
                            self.timing.input_tokens = usage.get("promptTokenCount")
                            self.timing.output_tokens = usage.get("candidatesTokenCount")
                            thought = usage.get("thoughtsTokenCount")
                            if isinstance(thought, int) and thought > 0:  # billed as output, reported apart
                                self.timing.output_tokens = (self.timing.output_tokens or 0) + thought
            except ProviderError as exc:
                # Some models reject a thinking setting with HTTP 400: drop it
                # once and retry, reusing the frames encoded for this turn.
                if (
                    not yielded
                    and not retried
                    and is_thinking_rejection(exc)
                    and _drop_thinking_for_retry(payload, exc, max_tokens)
                ):
                    retried = True
                    self.timing = StreamTiming()
                    continue
                raise
            # An empty or blocked reply yields nothing: the loop ends the turn
            # with "the planner returned no text" (public #1064, #1165).
            if retried and yielded:
                self.thinking = None
            self.timing.cut_if_not_ended()
            self.timing.mark_done()
            return


def create(model: str, config) -> GeminiProvider:
    return GeminiProvider(model, config.api_key("gemini"), config.base_url("gemini"))
