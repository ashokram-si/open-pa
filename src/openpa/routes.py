"""Which AI gets the next request: the user's order, consent, daily limits and
a spending cap. Fixed rules, no network.

- A provider the user has not accepted never gets a request.
- The provider changes only before a turn's first action, so nothing runs twice.
- A paid provider stops at the user's daily limit. An unknown price counts as
  over the limit.
"""

from __future__ import annotations

import json
import os
import statistics
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

LOCAL, SIGNED_IN, FREE, PAID = "local", "signed_in", "free", "paid"
FIRST_GUESS = 6  # requests for one task, until this computer has its own history
KEEP_DAYS = 40


@dataclass(frozen=True)
class Route:
    id: str
    label: str  # who receives the request, in plain words
    kind: str
    model: str = ""
    requests_per_day: int | None = None
    usd_per_day: float | None = None  # the user's own limit, for PAID
    usd_in: float | None = None  # per million tokens
    usd_out: float | None = None

    @property
    def leaves_computer(self) -> bool:
        return self.kind != LOCAL

    def cost(self, tokens_in: int, tokens_out: int) -> float | None:
        if self.kind != PAID:
            return 0.0
        if self.usd_in is None or self.usd_out is None:
            return None
        return (tokens_in * self.usd_in + tokens_out * self.usd_out) / 1e6


@dataclass(frozen=True)
class Choice:
    route: Route | None
    reason: str = ""  # a sentence for the user when there is no route
    skipped: tuple[tuple[str, str], ...] = field(default=())


def utc_day(now: float) -> str:
    return datetime.fromtimestamp(now, UTC).strftime("%Y-%m-%d")


class Ledger:
    """What was used, per provider and day, with accepted providers and the
    size of past tasks. Counts only: no prompts, no keys."""

    def __init__(self, path: str | Path, clock: Callable[[], float] = time.time):
        self.path, self.clock, self._lock = Path(path), clock, threading.RLock()
        self._data: dict[str, Any] = {"days": {}, "accepted": {}, "tasks": []}
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and all(isinstance(loaded.get(k), type(v)) for k, v in self._data.items()):
                self._data = loaded
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            # A damaged file must not reset a spending limit or a consent.
            self._data["days"] = {utc_day(clock()): {"*": {"requests": 0, "usd": 0.0, "unknown": True}}}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        days = self._data["days"]
        for old in sorted(days)[:-KEEP_DAYS]:
            del days[old]
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".routes-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self._data, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def _today(self) -> dict[str, Any]:
        return self._data["days"].setdefault(utc_day(self.clock()), {})

    def used(self, route: str) -> tuple[int, float]:
        with self._lock:
            row = self._today().get(route, {})
            return int(row.get("requests", 0)), float(row.get("usd", 0.0))

    @property
    def spending_unknown(self) -> bool:
        with self._lock:
            return bool(self._today().get("*", {}).get("unknown"))

    def count(self, route: str, usd: float = 0.0, requests: int = 1) -> None:
        with self._lock:
            row = self._today().setdefault(route, {"requests": 0, "usd": 0.0})
            row["requests"] += requests
            row["usd"] += max(0.0, usd)
            self._save()

    def server_says_empty(self, route: Route) -> None:
        """The provider refused for today, whatever our own count says."""
        used, _ = self.used(route.id)
        left = (route.requests_per_day or used + 1) - used
        if left > 0:
            self.count(route.id, requests=left)

    def accept(self, route: Route) -> None:
        """The user read where their screen goes and said yes to this one."""
        with self._lock:
            self._data["accepted"][route.id] = {"label": route.label, "at": self.clock()}
            self._save()

    def withdraw(self, route: str) -> None:
        with self._lock:
            self._data["accepted"].pop(route, None)
            self._save()

    def accepted(self, route: Route) -> bool:
        if not route.leaves_computer:
            return True
        with self._lock:
            # A new receiver under an old id needs a new yes.
            return self._data["accepted"].get(route.id, {}).get("label") == route.label

    def task_took(self, requests: int) -> None:
        with self._lock:
            self._data["tasks"] = [*self._data["tasks"], max(1, requests)][-50:]
            self._save()

    def usual_task(self) -> int:
        with self._lock:
            past = self._data["tasks"]
        return max(1, round(statistics.median(past))) if past else FIRST_GUESS


class Router:
    def __init__(self, routes: Iterable[Route], ledger: Ledger):
        self.routes, self.ledger = list(routes), ledger
        if len({r.id for r in self.routes}) != len(self.routes):
            raise ValueError("two providers share an id")

    def left(self, route: Route) -> int | None:
        """Requests left today; None means no known limit."""
        if route.requests_per_day is None:
            return None
        return max(0, route.requests_per_day - self.ledger.used(route.id)[0])

    def blocked(self, route: Route, next_usd: float | None = None) -> str:
        """Why this one can't take a request now, or ""."""
        if not self.ledger.accepted(route):
            return "you haven't allowed it yet"
        if self.left(route) == 0:
            return "today's free requests are used up"
        if route.kind == PAID:
            if self.ledger.spending_unknown:
                return "today's spending couldn't be read"
            if route.usd_per_day is None:
                return "it has no spending limit yet"
            if route.usd_in is None or route.usd_out is None:
                return "its price isn't known"
            if self.ledger.used(route.id)[1] + (next_usd or 0.0) >= route.usd_per_day:
                return "today's spending limit is reached"
        return ""

    def choose(self, *, current: str | None = None, acted: bool = False, failed: Iterable[str] = ()) -> Choice:
        """The provider for the next request. `acted`: this turn already did
        something, so only `current` may continue it."""
        failed, skipped = set(failed), []
        for route in self.routes:
            if acted and route.id != current:
                continue
            why = "it didn't answer" if route.id in failed else self.blocked(route)
            if not why:
                return Choice(route, skipped=tuple(skipped))
            skipped.append((route.label, why))
        if not skipped:
            return Choice(None, "No AI is set up yet.")
        said = "; ".join(f"{label}: {why}" for label, why in skipped)
        lead = "I paused here and kept everything done so far. " if acted else ""
        return Choice(None, f"{lead}{said}.", tuple(skipped))

    def warning(self) -> str:
        """Before a task: say so if the free requests may run out halfway."""
        route = self.choose().route
        if route is None or (left := self.left(route)) is None:
            return ""
        need = self.ledger.usual_task()
        if left >= need:
            return ""
        return (
            f"{route.label} has {left} free request{'' if left == 1 else 's'} left today. A task usually takes {need}."
        )
