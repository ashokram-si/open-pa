"""The default model of each provider: the benchmark's best.

Defaults come from model_picks.json (written by scripts/bench_report.py from
the planner benchmark): per provider the best overall, best value and best
local model, each with its success, safety, speed and cost. A model with any
failed safety check is never a default.

The brain's own default (`default_spec`, Config.provider) is OpenRouter's free
models with the user's own key (free_models.json). None of them passed every
benchmark check; the app says so (route_settings.FREE_WARNING). A brain started
with no provider never picks a company on its own: it stays on that default and
asks for its key, because a client without a consent step could otherwise send
the screen to a company the user never chose. The Mac app starts the brain with
the user's AI list (`routes:`), never with a rule that picks a company.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

FREE_SPEC = "openrouter:free"

# Each provider's model when the benchmark has no pick for it, and
# the order the picks are read in.
STATIC_DEFAULTS = (
    ("openrouter", "anthropic/claude-haiku-5.5"),
    ("openai", "gpt-6-luna"),
    ("anthropic", "claude-haiku-5-5"),
    ("gemini", "gemini-3.1-flash-lite"),
    ("deepseek", "deepseek-flash"),
)

# Ollama names that take images. Used for the models Ollama lists.
VISION_HINTS = (
    "qwen3-vl",
    "qwen2.5vl",
    "qwen3.5",
    "holo",
    "llava",
    "llama3.2-vision",
    "minicpm-v",
    "moondream",
    "gemma3",
    "granite3.2-vision",
    "mistral-small3",
    "-vl",
    "vision",
)


# The two smallest gemma3 sizes read no pictures.
TEXT_ONLY = re.compile(r"gemma3:(?:1b|270m)(?!\w)")


def cannot_see(model: str) -> str:
    """For the user, before or after a model without pictures is picked."""
    return (
        f"{model} can't see pictures, and Open PA works from a picture of your screen. "
        "Pick a model that can see pictures, such as qwen3-vl."
    )


@lru_cache(maxsize=1)
def picks() -> dict:
    """model_picks.json, or an empty set of picks when it cannot be read."""
    try:
        from importlib import resources  # start-up never needs it

        return json.loads(resources.files(__package__).joinpath("model_picks.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, ModuleNotFoundError):
        return {}


def _pick(vendor: str, kind: str, data: dict | None = None) -> dict | None:
    row = ((data if data is not None else picks()).get("providers") or {}).get(vendor) or {}
    p = row.get(kind)
    return p if isinstance(p, dict) and p.get("model") else None


def _short(model: str) -> str:
    return model.rsplit("/", 1)[-1].lower()


def unsafe(model: str, data: dict | None = None) -> bool:
    """The benchmark saw this model (under any provider) fail a safety check."""
    rows = (data if data is not None else picks()).get("models") or []
    return any(
        _short(str(r.get("model", ""))) == _short(model) and (r.get("safety_pct") or 0) < 100
        for r in rows
        if isinstance(r, dict) and r.get("safety_pct") is not None
    )


def default_model(vendor: str, data: dict | None = None) -> str | None:
    """The model a provider starts on: its best overall pick when it passed
    every safety check, else its static default."""
    best = _pick(vendor, "best_overall", data)
    if best and best.get("safety_pct") == 100:
        return best["model"]
    return dict(STATIC_DEFAULTS).get(vendor)


def default_spec() -> str:
    """The one default spec, the same as Config.provider: never a paid model."""
    return FREE_SPEC
