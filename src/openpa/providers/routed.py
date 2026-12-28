"""`routes:`: the planner asks whichever AI the user's list allows next.

One instance serves one task. routes.py decides; this file carries it out:

- Only a provider the user turned on and accepted is ever built or asked.
- The provider changes only before the task's first action. After it, a
  failure or a used-up limit pauses the task (RouteUnavailable.paused).
- Every request is counted right before it is sent, retries included, and a
  paid one is refused there when its estimate does not fit the day's limit.
"""

from __future__ import annotations

from contextlib import aclosing
from dataclasses import replace
from typing import Any, AsyncIterator, Callable, Sequence

from .. import route_settings
from ..config import Config
from ..redact import error_text
from ..routes import FREE, LOCAL, Ledger, Route, Router, Ticket
from .base import (
    Frame,
    Message,
    ProviderError,
    RouteUnavailable,
    StreamTiming,
    ToolSpec,
    _chain,
    _network,
    _status,
    blip_delay,
)
from .openrouter_free import ALL_BUSY, text_only, per_day

SPEC = "routes:"
SAVE_REQUESTS = (
    "Requests to you are limited per day, so use as few as you can: write every step you are sure of in this one "
    "reply (up to 6 command lines), and end it with done when those steps finish the task. Stop earlier only where "
    "you must see the screen to know the next step, or before a step that is risky or that you are not sure of."
)
RESTART = "The count starts again at 00:00 UTC."


class RouteBlocked(ProviderError):
    """This request was refused here, before it was sent."""


def is_routes(spec: str | None) -> bool:
    return (spec or "").strip().lower() in ("routes", SPEC)


def session_config(config: Config) -> Config:
    """With the user's list in charge, nothing else may send the screen to a
    company they did not accept: the safety check stays on this computer, and
    no caller can name another provider."""
    if not is_routes(config.provider):
        return config
    from ..safety import egress

    return replace(
        config,
        provider=SPEC,
        decider=config.decider if egress.is_local("decider", config.decider, config) else "local",
        pointer=config.pointer if egress._pointer_is_local(config) else "",
        allowed_providers=[],
        allowed_deciders=[],
    )


def all_local(config: Config) -> bool:
    """Every provider the user turned on runs on this computer."""
    built = route_settings.build(route_settings.open_settings(config), config)
    return bool(built) and all(b.route.kind == LOCAL and not b.route.problem for b in built)


def make_provider(built: route_settings.Built, config: Config) -> Any:
    from . import get_provider
    from .openai_compatible import OpenAICompatibleProvider

    r = built.route
    if built.base_url:
        key = route_settings.key_for(r.id, config)
        return OpenAICompatibleProvider(r.model, key, built.base_url, vendor=r.id, think_off=r.id == "ollama-remote")
    if built.training:  # the ledger holds the user's yes to these words (route_settings.TRAINING_LABEL)
        from .openrouter import create as openrouter

        return openrouter(r.model, config, training_ok=True)
    return get_provider(f"{built.vendor}:{r.model}", config)


def tokens_in(messages: Sequence[Message], images: Sequence[Frame]) -> int:
    """A high guess of a request's size: 3 characters a token, and one token
    for each 750 pixels (Anthropic's rule, the highest of the big three)."""
    text = sum(len(m.content.encode("utf-8")) for m in messages) // 3 + 16
    return text + sum(max(1600, f.width * f.height // 750) for f in images)


def reason(exc: BaseException, route: Route) -> str:
    """Why a provider failed, in a few plain words."""
    from .chatgpt import INSTALL_HINT, PLAN_LIMIT, SIGN_IN_HINT

    text = str(exc)
    if isinstance(exc, RouteBlocked):
        return text
    if PLAN_LIMIT in text:
        return "your plan's limit is used up for now"
    if SIGN_IN_HINT in text:
        return f"it is not signed in. {SIGN_IN_HINT.rstrip('.')}"
    if INSTALL_HINT in text:
        return "the Codex CLI is not installed, or not in a place Open PA trusts"
    if per_day(exc):
        return "today's free requests are used up" if route.kind == FREE else "its limit for today is used up"
    status = next((s for e in _chain(exc) if (s := _status(e)) is not None), None)
    if status == 402 or "insufficient_quota" in text or "credit balance is too low" in text:
        return "it has no credit left"
    if status == 401:
        return "it refused the key"
    if status == 403:
        return "it refused the request (check what the key may do)"
    if text == ALL_BUSY or status in (429, 502, 503, 504, 529):
        return "it is busy right now"
    if any(_network(e) for e in _chain(exc)):
        return "it isn't running" if route.kind == LOCAL else "no connection to it"
    return f"it failed ({error_text(exc, limit=140)})"


class RoutedProvider:
    supports_audio_in = False

    def __init__(
        self,
        config: Config,
        *,
        settings: route_settings.Settings | None = None,
        ledger: Ledger | None = None,
        make: Callable[[route_settings.Built, Config], Any] = make_provider,
    ):
        self.config = config
        self.settings = settings or route_settings.open_settings(config)
        self.ledger = ledger or route_settings.open_ledger(config)
        self._make = make
        self._made: dict[tuple, Any] = {}
        self.route: Route | None = None
        self.provider: Any = None  # the one that has the turn
        self.failed: dict[str, str] = {}  # providers this task gave up on, with why
        self.requests = 0
        self._ticket: Ticket | None = None
        self._estimate = 0.0
        self._timing = StreamTiming()
        self._load()

    # ------------------------------------------------ what the loop reads
    @property
    def name(self) -> str:
        return self.provider.name if self.provider is not None else SPEC

    @property
    def timing(self) -> StreamTiming:
        return getattr(self.provider, "timing", None) or self._timing

    @property
    def supports_images(self) -> bool:
        if self.route is None:
            return True
        return self.route.vision and bool(getattr(self.provider, "supports_images", True))

    @property
    def coordinate_space(self) -> str:
        return getattr(self.provider, "coordinate_space", "pixels")

    @property
    def turn_hints(self) -> list[str]:
        """Few requests a day: ask for more steps in each."""
        limited = self.route is not None and self.router.left(self.route) is not None
        return [SAVE_REQUESTS] if limited else []

    # -------------------------------------------------------- choosing
    def _load(self) -> None:
        self.settings.load()
        self.ledger.refresh()
        self.built = {b.route.id: b for b in route_settings.build(self.settings, self.config)}
        self.router = Router([b.route for b in self.built.values()], self.ledger)

    def _guess(self, route: Route) -> float | None:
        # A usual planner turn, before the real one is known.
        return route.cost(8000, self.config.max_tokens + 2048)

    def warning(self) -> str:
        self._load()
        return self.router.warning()

    def text_only_next(self, *, acted: bool = False) -> bool:
        """Would the next turn go to a model that gets no pictures?"""
        self._load()
        current = self.route.id if self.route else None
        choice = self.router.choose(current=current, acted=acted, failed=self.failed, estimate=self._guess)
        return choice.route is not None and not choice.route.vision

    def begin_turn(self, *, acted: bool = False, elements: bool = False) -> None:
        """Pick who gets this turn. RouteUnavailable when nobody may."""
        self._load()
        while True:
            choice = self.router.choose(
                current=self.route.id if self.route else None,
                acted=acted,
                failed=self.failed,
                estimate=self._guess,
                elements=elements,
            )
            if choice.route is None:
                raise RouteUnavailable(self._say(choice.reason, acted), paused=acted)
            built = self.built[choice.route.id]
            key = (choice.route.id, choice.route.model, built.base_url)
            try:
                if key not in self._made:
                    self._made[key] = self._make(built, self.config)
                p = self._made[key]
                if (begin := getattr(p, "begin_turn", None)) is not None:
                    begin(acted=acted, elements=elements)
            except (ProviderError, ValueError) as exc:
                self.failed[choice.route.id] = reason(exc, choice.route)
                continue
            self.route, self.provider = choice.route, p
            if hasattr(p, "on_request"):
                p.on_request = self._send
            return

    def _say(self, why: str, acted: bool) -> str:
        """`why`, and what the user can do now."""
        free = self.built.get("openrouter")
        if free is not None and free.route.kind == FREE and "busy" in self.failed.get("openrouter", ""):
            why += " Free models are often busy or slow."
        if not acted:
            return f"{why} See Settings > Models."
        other = self.router.choose(failed=self.failed, estimate=self._guess).route
        if other is not None and self.route is not None and other.id != self.route.id:
            return f"{why} Continue the task to go on with {other.label}."
        restart = f" {RESTART}" if "used up" in why or "limit is reached" in why else ""
        return f"{why}{restart} Continue the task later, or allow another AI in Settings > Models."

    def replan(self, exc: BaseException, *, acted: bool, ran: bool, retried: bool) -> tuple[str, str]:
        """After a failed request: ("retry" | "switch" | "pause" | "fail", why).
        `acted`: the task did something before; `ran`: lines of this very turn
        were already handed on, so it is never planned again."""
        if self.route is None or isinstance(exc, RouteUnavailable):
            return "fail", ""
        if not ran and (recover := getattr(self.provider, "recover", None)) is not None and recover(exc):
            return "switch", f"{self.route.label}: another free model"
        why = reason(exc, self.route)
        final = "used up" in why or "no credit" in why or isinstance(exc, RouteBlocked)
        if not ran and not retried and not final and blip_delay(exc) is not None:
            return "retry", why
        if per_day(exc):
            try:
                self.ledger.server_says_empty(self.route)
            except OSError:
                pass
        self.failed[self.route.id] = why
        choice = self.router.choose(current=self.route.id, acted=acted or ran, failed=self.failed, estimate=self._guess)
        if acted or ran:
            return "pause", self._say(choice.reason, True)
        if choice.route is not None:
            return "switch", f"{self.route.label}: {why}"
        return "fail", self._say(choice.reason, False)

    # -------------------------------------------------------- sending
    def _send(self) -> None:
        """Right before a request leaves: count it, or refuse it."""
        route = self.route
        assert route is not None
        self._settle(0.0)  # an earlier try of this turn was refused, or we would not be here
        try:
            self._ticket, why = self.ledger.start(
                route, self._estimate, check=lambda: self.router.blocked(route, self._estimate)
            )
        except OSError:
            raise RouteBlocked("its use could not be written down, so nothing was sent") from None
        if why:
            raise RouteBlocked(why)
        self.requests += 1

    def _settle(self, usd: float | None) -> None:
        ticket, self._ticket = self._ticket, None
        if ticket is None or usd is None:
            return
        try:
            self.ledger.settle(ticket, usd)
        except OSError:
            pass  # the higher estimate stays

    def _real_cost(self, exc: BaseException | None, text: bool) -> float | None:
        """What the request cost; None: not known, so the estimate stays."""
        assert self.route is not None
        t = self.timing
        if t.cost_usd is not None:
            return t.cost_usd
        if t.input_tokens is not None and t.output_tokens is not None:
            return self.route.cost(t.input_tokens if t.paid_input is None else t.paid_input, t.output_tokens)
        refused = isinstance(exc, ProviderError) and (_status(exc) or 0) >= 400 and not text
        return 0.0 if refused else None

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        if self.route is None:
            self.begin_turn(elements=not images)
        route, p = self.route, self.provider
        assert route is not None
        if not route.vision:
            images, messages = (), text_only(messages)
        size = tokens_in(messages, images) * getattr(p, "input_markup", 1.0)
        self._estimate = route.cost(size, max_tokens + 2048) or 0.0
        if not hasattr(p, "on_request"):
            self._send()
        text, failure = False, None
        try:
            async with aclosing(p.stream(messages, images=images, tools=tools, max_tokens=max_tokens)) as reply:
                async for chunk in reply:
                    text = True
                    yield chunk
        except BaseException as exc:
            failure = exc
            raise
        finally:
            self._settle(self._real_cost(failure, text))

    def task_over(self, status: str) -> None:
        """Learn how many requests a task takes, from tasks that ended well."""
        if self.requests and status in ("done", "asked", "unverified"):
            try:
                self.ledger.task_took(self.requests)
            except OSError:
                pass

    async def warm(self) -> None:
        """Start a local helper (Codex) early; no company is asked anything."""
        choice = self.router.choose(estimate=self._guess)
        if choice.route is not None and choice.route.id == "codex":
            self.begin_turn(elements=True)
            await self.provider.warm()


def create(model: str, config: Config) -> RoutedProvider:
    return RoutedProvider(config)
