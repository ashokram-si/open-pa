"""Hosted speech and Live follow the same two rules as the AI list: a company
gets the user's voice only after a yes that names it, and every request is
counted per day.

Each job is its own entry in the ledger (`speech:openai`, `live:gemini`): a yes
for the screen is not a yes for the voice. Nothing here picks an engine or
another company; that is the voice settings' job (config `stt`).
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from . import route_settings
from .audio.local_speech import LocalSpeechError
from .config import DEFAULT_BASE_URLS, Config, split_spec
from .providers.routed import is_routes
from .routes import PAID, Route

SPEECH, LIVE = "speech", "live"
WHAT = {SPEECH: "your voice", LIVE: "your voice and your screen, while Live is on"}
# job -> spec vendor -> company (a key of COMPANIES).
VENDORS = {
    SPEECH: {"openai": "openai", "groq": "groq", "deepseek": "deepseek", "gemini": "gemini"},
    LIVE: {
        "gemini-live": "gemini", "gemini": "gemini", "gemini-duplex": "gemini",
        "openai-realtime": "openai", "realtime": "openai", "openai": "openai",
        "qwen": "dashscope", "qwen-omni": "dashscope", "dashscope": "dashscope",
    },
}  # fmt: skip
COMPANIES = {
    "openai": "OpenAI",
    "groq": "Groq",
    "deepseek": "DeepSeek",
    "gemini": "Google Gemini",
    "dashscope": "Alibaba Cloud",
}


class VoiceNotAllowed(LocalSpeechError):
    """No yes for this company yet. Nothing was sent."""


def _through(company: str, config: Config) -> str:
    """The host, when the user's config sends this company's requests elsewhere."""
    usual = urlsplit(DEFAULT_BASE_URLS.get(company, "")).netloc.lower()
    now = urlsplit(config.base_url_unchecked(company)).netloc.lower()
    return now if usual and now and now != usual else ""


def route(job: str, spec: str, config: Config) -> Route | None:
    """Who gets the voice with this setting; None when it stays on this computer."""
    from .safety import egress

    vendor = split_spec(spec)[0]
    if vendor == "fake" or (job == SPEECH and egress.stt_is_local(spec, config)):
        return None
    company = VENDORS[job].get(vendor, vendor)
    name = COMPANIES.get(company, company)
    host = _through(company, config)
    if vendor == "openai-compatible":
        name, host = "Another AI server", urlsplit(config.base_url_unchecked(vendor)).netloc.lower()
    label = f"{name}, through {host}" if host else name
    return Route(f"{job}:{company}"[:32], f"{label} ({WHAT[job]})", PAID)


def check(job: str, spec: str, config: Config) -> Route | None:
    """The route when the user allowed it. VoiceNotAllowed when they did not.
    A provider named directly on the command line has no list: nothing to check."""
    r = route(job, spec, config) if is_routes(config.provider) else None
    if r is None or route_settings.open_ledger(config).accepted(r):
        return r
    what = "Live" if job == LIVE else "Speech to text"
    raise VoiceNotAllowed(
        "Allow this voice service in Settings.",
        f"{what} would send {WHAT[job].split(',')[0]} to {r.label.split(' (')[0]}. You haven't allowed that yet, so "
        "nothing was sent. Allow it in Settings > Models, or keep speech on this computer in Settings > Voice.",
    )


def grounder(spec: str, live: str, config: Config) -> str:
    """The helper model that finds a button in a screen crop during Live: only
    the company the user allowed for Live, or one on this computer. Else none."""
    from .safety import egress

    if not spec or not is_routes(config.provider) or egress.is_local("provider", spec, config):
        return spec
    company = VENDORS[LIVE].get(split_spec(live)[0])
    mine = split_spec(spec)[0].removesuffix("-computer-use").removesuffix("-responses")
    return spec if company is not None and mine == company else ""


def count(r: Route | None, config: Config) -> None:
    if r is not None:
        route_settings.open_ledger(config).count(r.id)


class CountedSpeech:
    """A hosted speech-to-text that asks for the yes, and counts, right before
    each recording is sent: a yes taken back counts for the next one."""

    def __init__(self, stt: Any, spec: str, config: Config):
        self.stt, self.spec, self.config = stt, spec, config

    def __getattr__(self, name: str) -> Any:
        return getattr(self.stt, name)

    async def transcribe(self, pcm: bytes, rate: int) -> str:
        count(check(SPEECH, self.spec, self.config), self.config)
        return await self.stt.transcribe(pcm, rate)


def speech(stt: Any, config: Config) -> Any:
    """`stt`, with the rules above when it is hosted and the AI list is in use."""
    if not is_routes(config.provider) or route(SPEECH, config.stt, config) is None:
        return stt
    return CountedSpeech(stt, config.stt, config)


def by_id(rid: str, config: Config) -> Route | None:
    """The route of a settings message. The one in use first: its label may
    name a server the user added."""
    for r in _known(config):
        if r.id == rid:
            return r
    return None


def _known(config: Config) -> list[Route]:
    specs = [(SPEECH, config.stt), (LIVE, config.live_provider), (SPEECH, "openai"), (LIVE, "gemini"), (LIVE, "openai")]
    found = {}
    for job, spec in specs:
        r = route(job, spec, config)
        if r is not None:
            found.setdefault(r.id, r)
    return list(found.values())


def state(config: Config) -> list[dict[str, Any]]:
    """The rows for `providers.state`. `in_use`: the current voice setting."""
    ledger = route_settings.open_ledger(config)
    now = {r.id for r in (route(SPEECH, config.stt, config), route(LIVE, config.live_provider, config)) if r}
    rows = []
    for r in _known(config):
        job, company = r.id.split(":", 1)
        rows.append(
            {
                "id": r.id,
                "job": job,
                "receiver": r.label,
                "accepted": ledger.accepted(r),
                "in_use": r.id in now,
                "key_env": next(iter(config.key_envs.get(company, [])), None),
                "requests_today": ledger.used(r.id)[0],
            }
        )
    return rows
