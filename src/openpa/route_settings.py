"""The user's AI list: which providers, in which order, with which model,
limit and price. Kept in `<data_dir>/providers.json`; never a key.

`build` turns it into routes.py Routes. A route says who receives the screen
(its label, which the user accepts) and what is still missing before it can be
used. Consent and usage live in routes.py's Ledger.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import first_model
from .config import DEFAULT_BASE_URLS, Config, check_base_url
from .routes import FREE, LOCAL, PAID, SIGNED_IN, Ledger, Route, file_lock, write_json

FREE_WARNING = (
    "Free models are often busy or slow, and none passed all our tests. If one doesn't work well, "
    "use your ChatGPT plan, a model on this computer, or a paid key."
)
# Who gets the screen when those free models are on. The user's yes is for these
# words (routes.py), so an older yes to "OpenRouter" alone does not count.
TRAINING_LABEL = "OpenRouter, and companies behind free models that may keep what you send and train their AI on it"
TRAINING_WARNING = (
    "To cost nothing, some free models let their company keep what you send, including pictures of your screen, and "
    "train AI on it. You can't take that back later. Don't use them with private things on screen. You can turn "
    "these models off here."
)
GEMINI_FREE_WARNING = (
    "On Gemini's free tier, people at Google may read what you send, including your screen, and Google uses it to "
    "improve its products. In the European Economic Area, the UK and Switzerland, apps must use the paid tier."
)
NVIDIA_WARNING = "For developer testing only. Don't use it with private content."
NVIDIA_URL = "https://integrate.api.nvidia.com/v1"
MAX_BYTES = 64 * 1024


@dataclass(frozen=True)
class Kind:
    """One kind of provider Open PA knows."""

    name: str  # who receives the request
    vendor: str
    model: str = ""
    address: bool = False  # the user gives the server's address


KINDS: dict[str, Kind] = {
    "openrouter": Kind("OpenRouter", "openrouter", "free"),
    "codex": Kind("OpenAI, with your ChatGPT plan", "chatgpt", "default"),
    "ollama": Kind("Ollama on this computer", "ollama"),
    "anthropic": Kind("Anthropic", "anthropic", first_model.default_model("anthropic") or ""),
    "openai": Kind("OpenAI", "openai", first_model.default_model("openai") or ""),
    "gemini": Kind("Google Gemini", "gemini", first_model.default_model("gemini") or ""),
    "deepseek": Kind("DeepSeek", "deepseek", "deepseek-flash"),
    "vercel": Kind("Vercel AI Gateway", "vercel"),
    "custom": Kind("Another AI server", "openai-compatible", address=True),
    "ollama-remote": Kind("Ollama on another computer", "ollama", address=True),
    "nvidia": Kind("NVIDIA (developer testing only)", "nvidia"),
}
# Text models we know of: they never get a screenshot.
TEXT_ONLY = frozenset({"deepseek-v4-pro"})

_FLAGS = ("enabled", "region_ok", "vision", "training")
_MONEY = ("usd_per_day", "usd_in", "usd_out")
_MODEL = re.compile(r"[A-Za-z0-9][\w./:@+~-]{0,199}")


def developer() -> bool:
    return os.environ.get("OPENPA_DEVELOPER") == "1"


def known() -> list[str]:
    return [k for k in KINDS if k != "nvidia" or developer()]


@lru_cache(maxsize=1)
def prices() -> dict[str, dict[str, list[float]]]:
    from importlib import resources  # start-up never needs it

    return json.loads(resources.files("openpa").joinpath("prices.json").read_text(encoding="utf-8"))["prices"]


@dataclass(frozen=True)
class Built:
    route: Route
    vendor: str
    base_url: str = ""  # only for a server the user added
    price_from: str = ""  # "user", "list" or "" (unknown)
    warning: str = ""
    training: bool | None = None  # may the company train on it? None: not a choice for this one


class Settings:
    """providers.json. A missing or damaged file means the first-run list:
    OpenRouter's free models, and nothing accepted."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.order: list[str] = []
        self.rows: dict[str, dict[str, Any]] = {}
        self.load()

    def load(self) -> None:
        self.order, self.rows = [], {}
        try:
            if self.path.stat().st_size > MAX_BYTES:
                raise ValueError("too large")
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for rid, row in data["routes"].items():
                if rid in KINDS:
                    self.rows[rid] = {k: checked(rid, k, v) for k, v in row.items()}
            self.order = [r for r in data["order"] if r in KINDS]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.order, self.rows = [], {"openrouter": {"enabled": True}}
        self.order = list(dict.fromkeys([*self.order, *KINDS]))

    def change(self, route: str | None = None, order: list[str] | None = None, **values: Any) -> None:
        """Change one route or the order. ValueError in plain words when a value is wrong."""
        if route is not None and route not in known():
            raise ValueError("unknown provider")
        clean = {k: checked(route or "", k, v) for k, v in values.items()}
        if order is not None and (
            not isinstance(order, list) or len(set(map(str, order))) != len(order) or not set(order) <= set(known())
        ):
            raise ValueError("invalid provider order")
        with file_lock(self.path.with_suffix(".lock")):
            self.load()
            if route is not None:
                row = self.rows.setdefault(route, {})
                if "model" in clean and clean["model"] != row.get("model", KINDS[route].model):
                    # Another model has another price, and may see pictures.
                    for old in ("usd_in", "usd_out", "vision"):
                        row.pop(old, None)
                if "base_url" in clean and clean["base_url"] != row.get("base_url"):
                    row.pop("usd_in", None)
                    row.pop("usd_out", None)
                row.update(clean)
                self.rows[route] = {k: v for k, v in row.items() if v is not None}
            if order is not None:
                self.order = list(dict.fromkeys([*order, *self.order]))
            write_json(self.path, {"order": self.order, "routes": self.rows})


def checked(route: str, key: str, value: Any) -> Any:
    """`value` if it is right for this setting, else ValueError. None clears it."""
    if value is None and key != "enabled":
        return None
    if key in _FLAGS:
        if isinstance(value, bool):
            return value
    elif key in _MONEY:
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        if ok and (0 < value <= 10_000 if key == "usd_per_day" else 0 <= value <= 10_000):
            return float(value)
    elif key == "requests_per_day":
        if type(value) is int and 0 < value <= 1_000_000:
            return value
    elif key == "model":
        if isinstance(value, str) and (value == "" or _MODEL.fullmatch(value)):
            return value
    elif key == "tier" and route == "gemini":
        if value in ("free", "paid"):
            return value
    elif key == "base_url" and route in KINDS and KINDS[route].address:
        if isinstance(value, str) and len(value) <= 500:
            url = value.strip().rstrip("/")
            check_base_url(route, url)
            if urlsplit(url).query or urlsplit(url).fragment:
                raise ValueError("the address must not have ? or # in it")
            if route == "ollama-remote" and not urlsplit(url).path:
                url += "/v1"
            return url
    raise ValueError(f"invalid {key.replace('_', ' ')}")


def _host(url: str) -> str:
    parts = urlsplit(url)
    return parts.netloc.lower()


def key_for(route: str, config: Config) -> str | None:
    """This provider's key, from the environment the app started us with."""
    if route == "nvidia":
        return os.environ.get("NVIDIA_API_KEY") or None
    vendor = KINDS[route].vendor
    if vendor == "chatgpt" or route == "ollama":
        return None
    return config.api_key(vendor)


def needs_key(route: str) -> bool:
    return route not in ("codex", "ollama", "ollama-remote", "custom")


def _model_gaps(rid: str, model: str) -> str:
    if model:
        return ""
    return "pick a model first" if rid not in ("ollama", "ollama-remote") else "pick an installed model first"


def one(rid: str, row: Mapping[str, Any], config: Config) -> Built:
    kind = KINDS[rid]
    model = row.get("model") or kind.model
    label, problem, warning, base, price_from = kind.name, _model_gaps(rid, model), "", "", ""
    route_kind = {"codex": SIGNED_IN, "ollama": LOCAL, "ollama-remote": FREE, "nvidia": FREE}.get(rid, PAID)
    per_day = None
    training: bool | None = None
    moved = False  # the user's config sends this provider's requests to another server
    if kind.address:
        base = row.get("base_url") or ""
        if base:
            label = f"{kind.name} ({_host(base)})"
        else:
            problem = "enter its address first"
    elif rid == "nvidia":
        base = NVIDIA_URL
    elif kind.vendor in DEFAULT_BASE_URLS:
        try:
            url = config.base_url(kind.vendor)
        except ValueError as exc:
            url, problem = "", str(exc)
        if url and rid != "ollama" and _host(url) != _host(DEFAULT_BASE_URLS[kind.vendor]):
            moved, label = True, f"{kind.name}, through {_host(url)}"
    if rid == "openrouter":
        from .providers.openrouter_free import data, is_free

        if is_free(model):
            route_kind, warning = FREE, FREE_WARNING
            training = row.get("training") is not False
            if training:
                label, warning = label.replace(kind.name, TRAINING_LABEL, 1), f"{TRAINING_WARNING} {FREE_WARNING}"
            per_day = row.get("requests_per_day") or int(data()["requests_per_day"])
    elif rid == "gemini":
        tier = row.get("tier")
        if tier == "free":
            route_kind, warning = FREE, GEMINI_FREE_WARNING
            label += ", free tier (people may read what you send)"
            if row.get("region_ok") is not True:
                problem = "confirm that you are not in the EEA, the UK or Switzerland, or use the paid tier"
        elif tier == "paid":
            label += ", paid tier"
        else:
            problem = "choose the free or the paid tier"
    elif rid == "nvidia":
        warning = NVIDIA_WARNING
        if not developer():
            problem = "it is for developer testing only"
    elif rid == "ollama" and model.lower().endswith((":cloud", "-cloud")):
        problem = "this model runs on Ollama's servers, not on this computer"
    if not problem and needs_key(rid) and not key_for(rid, config):
        problem = "it has no key yet"
    usd_in, usd_out = row.get("usd_in"), row.get("usd_out")
    if route_kind == PAID:
        if usd_in is not None and usd_out is not None:
            price_from = "user"
        elif not moved and (listed := prices().get(rid, {}).get(model)):
            (usd_in, usd_out), price_from = listed, "list"
        else:
            usd_in = usd_out = None
    vision = row.get("vision", True) is not False and model not in TEXT_ONLY
    if kind.vendor == "ollama" and first_model.TEXT_ONLY.search(model.lower()):
        vision = False
    route = Route(
        rid,
        label,
        route_kind,
        model,
        requests_per_day=per_day,
        usd_per_day=row.get("usd_per_day"),
        usd_in=usd_in,
        usd_out=usd_out,
        vision=vision,
        problem=problem,
    )
    return Built(route, kind.vendor, base, price_from, warning, training)


def build(settings: Settings, config: Config, *, every: bool = False) -> list[Built]:
    """The user's providers in their order; `every`: also those turned off."""
    return [
        one(rid, settings.rows.get(rid, {}), config)
        for rid in settings.order
        if rid in known() and (every or settings.rows.get(rid, {}).get("enabled") is True)
    ]


def data_dir(config: Config) -> Path:
    return Path(config.data_dir or Path.home() / ".openpa").expanduser()


def open_settings(config: Config) -> Settings:
    return Settings(data_dir(config) / "providers.json")


def open_ledger(config: Config) -> Ledger:
    return Ledger(data_dir(config) / "routes.json")
