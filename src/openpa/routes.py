"""Which AI gets the next request: the user's order, consent, daily limits and
a spending cap. Fixed rules, no network.

- A provider the user has not accepted never gets a request.
- The provider changes only before a turn's first action, so nothing runs twice.
- A paid provider stops at the user's daily limit. An unknown price counts as
  over the limit. The estimated cost is written down before a request is sent
  and corrected after it, so a crash can only overcount.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .private_dir import make_private_dir
from .safety.acting import _try_lock

LOCAL, SIGNED_IN, FREE, PAID = "local", "signed_in", "free", "paid"
FIRST_GUESS = 6  # requests for one task, until this computer has its own history
KEEP_DAYS = 40
LOCK_WAIT_S = 3.0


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
    vision: bool = True  # False: never gets a screenshot, so it needs an element table
    problem: str = ""  # what the user must do before it can be used

    @property
    def leaves_computer(self) -> bool:
        return self.kind != LOCAL

    def cost(self, tokens_in: float, tokens_out: int) -> float | None:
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


class LedgerBusy(OSError):
    """The usage file is locked by another process. Nothing was sent."""


@dataclass(frozen=True)
class Ticket:
    """One request that was counted before it was sent."""

    route: str
    day: str
    usd: float


@contextmanager
def file_lock(path: Path, wait: float = LOCK_WAIT_S) -> Iterator[None]:
    """One process at a time (the app's brain and a command line one)."""
    make_private_dir(path.parent)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        end = time.monotonic() + wait
        while not _try_lock(fd):
            if time.monotonic() >= end:
                raise LedgerBusy(f"{path.name} is in use by another Open PA")
            time.sleep(0.01)
        try:
            yield
        finally:
            if os.name == "nt":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)


def write_json(path: Path, data: Any) -> None:
    """Replace `path` in one step, readable by this user only."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class Ledger:
    """What was used, per provider and day, with accepted providers and the
    size of past tasks. Counts only: no prompts, no keys. Every change reads
    the file again under a lock, so two processes never lose a count."""

    def __init__(self, path: str | Path, clock: Callable[[], float] = time.time):
        self.path, self.clock, self._lock = Path(path), clock, threading.RLock()
        self._data: dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        fresh: dict[str, Any] = {"days": {}, "accepted": {}, "tasks": []}
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict) or not all(isinstance(loaded.get(k), type(v)) for k, v in fresh.items()):
                raise ValueError("not a usage file")
            for row in (r for day in loaded["days"].values() for r in day.values()):
                if not all(isinstance(row[k], (int, float)) and 0 <= row[k] < math.inf for k in ("requests", "usd")):
                    raise ValueError("not a count")
            if not all(isinstance(n, int) for n in loaded["tasks"]):
                raise ValueError("not a count")
            fresh = loaded
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            # A damaged file must not reset a spending limit or a consent.
            fresh["days"] = {utc_day(self.clock()): {"*": {"requests": 0, "usd": 0.0, "unknown": True}}}
        self._data = fresh

    @contextmanager
    def _change(self) -> Iterator[None]:
        with self._lock, file_lock(self.path.with_suffix(".lock")):
            self._load()
            yield
            days = self._data["days"]
            for old in sorted(days)[:-KEEP_DAYS]:
                del days[old]
            write_json(self.path, self._data)

    def _today(self) -> dict[str, Any]:
        return self._data["days"].setdefault(utc_day(self.clock()), {})

    def refresh(self) -> None:
        """See what other processes counted."""
        with self._lock:
            self._load()

    def used(self, route: str) -> tuple[int, float]:
        with self._lock:
            row = self._today().get(route, {})
            return int(row.get("requests", 0)), float(row.get("usd", 0.0))

    @property
    def spending_unknown(self) -> bool:
        with self._lock:
            return bool(self._today().get("*", {}).get("unknown"))

    def _add(self, route: str, usd: float, requests: int) -> None:
        row = self._today().setdefault(route, {"requests": 0, "usd": 0.0})
        row["requests"] += requests
        row["usd"] += usd

    def count(self, route: str, usd: float = 0.0, requests: int = 1) -> None:
        with self._change():
            self._add(route, max(0.0, usd), requests)

    def start(
        self, route: Route, usd: float = 0.0, check: Callable[[], str] | None = None
    ) -> tuple[Ticket | None, str]:
        """Count one request just before it is sent. `check` runs on the newest
        counts, under the lock; its reason, if any, means: do not send."""
        with self._change():
            if check is not None and (why := check()):
                return None, why
            usd = usd if math.isfinite(usd) and usd > 0 else 0.0
            self._add(route.id, usd, 1)
            return Ticket(route.id, utc_day(self.clock()), usd), ""

    def settle(self, ticket: Ticket, usd: float) -> None:
        """Replace the estimate with what the request really cost."""
        if usd == ticket.usd or not math.isfinite(usd) or usd < 0:
            return
        with self._change():
            row = self._data["days"].setdefault(ticket.day, {}).setdefault(ticket.route, {"requests": 1, "usd": 0.0})
            row["usd"] = max(0.0, float(row["usd"]) - ticket.usd + usd)

    def server_says_empty(self, route: Route) -> None:
        """The provider refused for today, whatever our own count says."""
        with self._change():
            self._add(route.id, 0.0, 0)
            self._today()[route.id]["empty"] = True

    def server_says_used(self, route: Route, used: int) -> None:
        """The provider's own count for today, when it is higher than ours
        (the same key used elsewhere)."""
        with self._change():
            self._add(route.id, 0.0, 0)
            row = self._today()[route.id]
            row["requests"] = max(int(row["requests"]), used)

    def empty(self, route: str) -> bool:
        with self._lock:
            return bool(self._today().get(route, {}).get("empty"))

    def accept(self, route: Route) -> None:
        """The user read where their screen goes and said yes to this one."""
        with self._change():
            self._data["accepted"][route.id] = {"label": route.label, "at": self.clock()}

    def withdraw(self, route: str) -> None:
        with self._change():
            self._data["accepted"].pop(route, None)

    def accepted(self, route: Route) -> bool:
        if not route.leaves_computer:
            return True
        with self._lock:
            # A new receiver under an old id needs a new yes.
            row = self._data["accepted"].get(route.id)
            return isinstance(row, dict) and row.get("label") == route.label

    def task_took(self, requests: int) -> None:
        with self._change():
            self._data["tasks"] = [*self._data["tasks"], max(1, requests)][-50:]

    def usual_task(self) -> int:
        with self._lock:
            past = self._data["tasks"]
        import statistics  # start-up never needs it

        return max(1, round(statistics.median(past))) if past else FIRST_GUESS


class Router:
    def __init__(self, routes: Iterable[Route], ledger: Ledger):
        self.routes, self.ledger = list(routes), ledger
        if len({r.id for r in self.routes}) != len(self.routes):
            raise ValueError("two providers share an id")

    def left(self, route: Route) -> int | None:
        """Requests left today; None means no known limit."""
        if self.ledger.empty(route.id):
            return 0
        if route.requests_per_day is None:
            return None
        return max(0, route.requests_per_day - self.ledger.used(route.id)[0])

    def blocked(self, route: Route, next_usd: float | None = None) -> str:
        """Why this one can't take a request now, or ""."""
        if route.problem:
            return route.problem
        if not self.ledger.accepted(route):
            return "you haven't allowed it yet"
        if self.left(route) == 0:
            return "today's free requests are used up" if route.kind == FREE else "its limit for today is used up"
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

    def choose(
        self,
        *,
        current: str | None = None,
        acted: bool = False,
        failed: Iterable[str] | Mapping[str, str] = (),
        estimate: Callable[[Route], float | None] = lambda route: None,
        elements: bool = True,
    ) -> Choice:
        """The provider for the next request. `acted`: this turn already did
        something, so only `current` may continue it. `failed` may say why.
        `elements`: the app sent a list of what is on screen."""
        reasons = dict(failed) if isinstance(failed, Mapping) else dict.fromkeys(failed, "it didn't answer")
        skipped = []
        for route in self.routes:
            if acted and route.id != current:
                continue
            why = reasons.get(route.id) or self.blocked(route, estimate(route))
            if not why and not route.vision and not elements:
                why = "it can't see pictures, and this app gives no list of its buttons"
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
