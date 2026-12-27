"""Does this provider work with the key it has? One small request that sends
nothing from the screen and costs nothing, answered in plain words.

The key comes from the environment the app started the brain with (from its
Keychain); it is never taken from, or put into, a message.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import httpx

from .config import Config
from .providers._http import _safe_error_text, client
from .providers.anthropic import API_VERSION
from .route_settings import KINDS, NVIDIA_URL, Settings, key_for, needs_key

TIMEOUT = httpx.Timeout(10.0)


@dataclass(frozen=True)
class Checked:
    status: str  # ok | missing | invalid | no_credit | used_up | busy | offline | unknown
    message: str
    used: int | None = None  # free requests used today, as the provider counts them
    limit: int | None = None  # free requests a day


def _count(v: Any) -> int | None:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1e9 else None


def _refusal(name: str, status: int, body: bytes) -> Checked | None:
    """What an HTTP error says about the key; None for a good answer."""
    text = _safe_error_text(body).lower()
    if status == 401 or (status == 400 and "api key" in text):
        return Checked("invalid", f"{name} does not know this key. Copy it again from your {name} account.")
    if status == 402 or "insufficient_quota" in text or "credit balance is too low" in text:
        return Checked("no_credit", f"The key is right, but your {name} account has no credit left.")
    if status == 403:
        return Checked("invalid", f"{name} knows this key but does not allow it here. Check what the key may do.")
    if status == 429 or status >= 500:
        return Checked("busy", f"{name} is busy right now, so the key could not be checked. Try again in a minute.")
    if status >= 300:
        return Checked("unknown", f"{name} answered in a way we did not expect (HTTP {status}).")
    return None


def _openrouter(data: Any) -> Checked:
    d = data.get("data") if isinstance(data, dict) else None
    if not isinstance(d, dict):
        return Checked("unknown", "OpenRouter's answer could not be read. Try again later.")
    free = d.get("free_model_daily_requests")
    free = free if isinstance(free, dict) else {}
    used, limit = _count(free.get("used")), _count(free.get("limit"))
    left = d.get("limit_remaining")
    if isinstance(left, (int, float)) and not isinstance(left, bool) and left <= 0:
        return Checked("no_credit", "The key is right, but its spending limit at OpenRouter is used up.", used, limit)
    if limit and used is not None and used >= limit:
        return Checked(
            "used_up", f"The key works, but today's {limit} free requests are used up. They come back at 00:00 UTC.",
            used, limit,
        )  # fmt: skip
    count = f" {limit - used} of {limit} free requests are left today." if limit and used is not None else ""
    return Checked("ok", f"The key works.{count} Free models can be busy or slow.", used, limit)


async def check(route: str, config: Config, settings: Settings) -> Checked:
    """Check one provider that takes a key, or a server the user added."""
    kind = KINDS[route]
    name, key = kind.name.removesuffix(" (developer testing only)"), key_for(route, config)
    if needs_key(route) and not key:
        return Checked("missing", f"There is no {name} key yet.")
    if route in ("vercel", "nvidia"):
        # Their model list is public, so it says nothing about the key.
        return Checked(
            "unknown", f"Saved, not checked: {name} has no free way to check a key. The first request will tell."
        )
    if kind.address:
        base = settings.rows.get(route, {}).get("base_url") or ""
        if not base:
            return Checked("missing", "Enter the server's address first.")
    else:
        try:
            base = NVIDIA_URL if route == "nvidia" else config.base_url(kind.vendor)
        except ValueError as exc:
            return Checked("unknown", str(exc))
    headers = {"authorization": f"Bearer {key}"} if key else {}
    if route == "anthropic":
        headers = {"x-api-key": key or "", "anthropic-version": API_VERSION}
    elif route == "gemini":
        headers = {"x-goog-api-key": key or ""}
    path = "key" if route == "openrouter" else "models"
    try:
        r = await client(base).get(f"{base}/{path}", headers=headers, timeout=TIMEOUT)
    except asyncio.CancelledError:
        raise
    except (httpx.HTTPError, ValueError, UnicodeError):  # a key with odd characters is not a header
        if key and not (key.isascii() and key.isprintable()):
            return Checked("invalid", "This key has characters a key cannot have. Copy it again.")
        return Checked("offline", f"No connection to {name}. Check your internet connection, then try again.")
    if kind.address and r.status_code == 404:
        return Checked("ok", "The server answers. It gives no list of models, so check the model's name yourself.")
    if (bad := _refusal(name, r.status_code, r.content)) is not None:
        return bad
    if route == "openrouter":
        try:
            return _openrouter(r.json())
        except ValueError:
            return _openrouter(None)
    if kind.address:
        return Checked("ok", "The server answers.")
    return Checked("ok", "The key works. This check can't see how much credit is left.")
