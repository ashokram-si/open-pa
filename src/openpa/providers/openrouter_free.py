"""`openrouter:free`: the free OpenRouter models in free_models.json, in order.

- Only ids that end in ":free" are ever asked, so a free route never becomes a
  paid one.
- A model that is busy or refuses is left alone for a while and the next one
  gets the turn. The loop asks for that (`recover`) only when nothing of the
  turn ran, and plans the turn again, because models write coordinates
  differently.
- A model marked `training` in the list belongs to a company that may keep what
  it gets and train on it. It is asked only when the user accepted that.
- A model that reads text only gets no screenshot, and runs only when the app
  sent a list of what is on screen.
"""

from __future__ import annotations

import json
import time
from contextlib import aclosing
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, AsyncIterator, Callable, Sequence

from .base import BLIP_STATUS, Frame, Message, ProviderError, StreamTiming, ToolSpec, _network, _status

if TYPE_CHECKING:
    from .openrouter import OpenRouterProvider

FREE = "free"
BUSY_S = 60.0
MAX_BUSY_S = 600.0
NO_MODEL_S = 3600.0  # no provider for it that keeps data private, or the model is gone
ALL_BUSY = (
    "Every free model is busy right now. Free models are often busy or slow. "
    "Try again in a minute, or pick another AI in Settings > Models."
)
NEEDS_LIST = (
    "The free models that can see pictures are busy, and the other one needs a list of this app's buttons, "
    "which the app does not give. Try again in a minute, or pick another AI in Settings > Models."
)
TEXT_ONLY = (
    "No screenshot is attached: you cannot see the screen. Use only the numbered elements (#N) listed above, "
    "never X Y coordinates. If what you need is not listed, say so."
)


@dataclass(frozen=True)
class FreeModel:
    id: str
    vision: bool
    training: bool = False


def is_free(model: str) -> bool:
    return model == FREE or model.endswith(":free")


@lru_cache(maxsize=1)
def data() -> dict:
    from importlib import resources  # start-up never needs it

    return json.loads(resources.files("openpa").joinpath("free_models.json").read_text(encoding="utf-8"))


def models() -> tuple[FreeModel, ...]:
    out = tuple(FreeModel(m["id"], bool(m["vision"]), m.get("training") is True) for m in data()["models"])
    if not out or not all(m.id.endswith(":free") for m in out):
        raise ProviderError("free_models.json may only name models that end in :free")
    return out


# model id -> time.monotonic() until which it is left alone, for every task of this process
_busy: dict[str, float] = {}


def text_only(messages: list[Message]) -> list[Message]:
    """The same request with a line saying that no screenshot is attached."""
    if not messages or messages[-1].role != "user":
        return [*messages, Message("user", TEXT_ONLY)]
    return [*messages[:-1], Message("user", f"{messages[-1].content}\n\n{TEXT_ONLY}")]


class FreeOpenRouter:
    supports_audio_in = False
    on_request: Callable[[], None] | None = None

    def __init__(
        self,
        key: str | None,
        base_url: str,
        clock: Callable[[], float] = time.monotonic,
        *,
        training_ok: bool = False,
    ):
        self.training_ok = training_ok
        self._key, self.base_url, self._clock = key, base_url, clock
        self._made: dict[str, OpenRouterProvider] = {}
        self._tried: set[str] = set()  # models that already failed on this turn
        self.model: FreeModel | None = None
        self._timing = StreamTiming()

    @property
    def name(self) -> str:
        return f"openrouter:{self.model.id if self.model else FREE}"

    @property
    def supports_images(self) -> bool:
        return self.model is None or self.model.vision

    @property
    def coordinate_space(self) -> str:
        return self._provider().coordinate_space if self.model else "pixels"

    @property
    def timing(self) -> StreamTiming:
        return self._provider().timing if self.model else self._timing

    def _provider(self) -> OpenRouterProvider:
        # Here: it loads httpx, which the brain's start does without.
        from .openrouter import OpenRouterProvider

        assert self.model is not None
        if self.model.id not in self._made:
            made = self._made[self.model.id] = OpenRouterProvider(self.model.id, self._key, self.base_url)
            made.training_ok = self.training_ok and self.model.training
        return self._made[self.model.id]

    def _pick(self, elements: bool) -> FreeModel | None:
        now = self._clock()
        return next(
            (
                m
                for m in models()
                if m.id not in self._tried
                and _busy.get(m.id, 0.0) <= now
                and (m.vision or elements)
                and (self.training_ok or not m.training)
            ),
            None,
        )

    def begin_turn(self, *, acted: bool = False, elements: bool = False) -> None:
        self._elements = elements
        self.model = self._pick(elements)
        if self.model is None:
            raise ProviderError(ALL_BUSY if elements or self._pick(True) is None else NEEDS_LIST)

    _elements = False

    def recover(self, exc: BaseException) -> bool:
        """After a failed request of which nothing ran: True when another free
        model can take the turn."""
        if self.model is None:
            return False
        status = _status(exc)
        if status in (401, 402, 403) or per_day(exc):
            return False  # the key or the day, not this model
        if status in (404, *BLIP_STATUS) or _network(exc) or isinstance(exc, ProviderError):
            wait = getattr(exc, "retry_after", None)
            hold = NO_MODEL_S if status == 404 else BUSY_S if wait is None else min(MAX_BUSY_S, max(1.0, wait))
            _busy[self.model.id] = self._clock() + hold
            self._tried.add(self.model.id)
            return self._pick(self._elements) is not None
        return False

    def replan(self, exc: BaseException, *, acted: bool, ran: bool, retried: bool) -> tuple[str, str]:
        """For the loop when there is no provider list (routed.py): another
        free model, else what the loop does for any provider."""
        if not ran and self.recover(exc):
            return "switch", "another free model"
        return "", ""

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        if self.model is None:
            self.begin_turn(elements=not images)
        assert self.model is not None
        p = self._provider()
        p.on_request = self.on_request
        if not self.model.vision:
            images, messages = (), text_only(messages)
        async with aclosing(p.stream(messages, images=images, tools=tools, max_tokens=max_tokens)) as reply:
            async for text in reply:
                yield text
        self._tried.clear()


def per_day(exc: BaseException) -> bool:
    """The provider said the day's requests are used up, not just this minute's."""
    text = str(exc).lower().replace("-", " ").replace("_", " ")
    return _status(exc) == 429 and ("per day" in text or "daily" in text or "perday" in text)
