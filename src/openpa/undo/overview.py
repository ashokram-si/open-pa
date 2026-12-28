"""What Open PA did in the days the journal keeps, in numbers and lines.

Counted from the journal, never from what the AI says it did, and nothing is
estimated: what was not written down is named as not counted.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from ..datadir import UNDO_FILE
from ..redact import redact, scrub_long_tokens
from .journal import DONE, FAILED, KEEP_DAYS, KEPT, NO_EFFECT, PREPARED, UNDONE, Journal
from .receipt import TASK, _can_undo, cost_of, describe, one_line

TAPE = 60  # lines of print
APPS = 6
WORDS = {DONE: "done", KEPT: "unclear", UNDONE: "undone", FAILED: "not done", PREPARED: "not done"}


def _midnight(day: date) -> float:
    return datetime(day.year, day.month, day.day).timestamp()


def read(folder: str | Path, now: float | None = None) -> dict[str, Any]:
    """From the history in `folder`, which is only read. None there yet: all zero."""
    path = Path(folder).expanduser() / UNDO_FILE
    if not path.exists():
        return build(None, now)
    journal = Journal.reader(path)
    try:
        journal.verify()
        return build(journal, now)
    finally:
        journal.close()


def build(journal: Journal | None, now: float | None = None) -> dict[str, Any]:
    now = time.time() if now is None else now
    today = date.fromtimestamp(now)
    days = [today - timedelta(days=n) for n in range(KEEP_DAYS - 1, -1, -1)]
    start = _midnight(days[0])
    made, back = dict.fromkeys(days, 0), dict.fromkeys(days, 0)
    hours, apps, sent, tape = [0] * 24, {}, {}, []
    cost = {"usd": 0.0, "reported": 0, "plan": 0, "unknown": 0}
    approved = can_undo = tasks = local = uncounted = 0
    for a in journal.between(start, now) if journal else []:
        if a.kind == TASK:
            tasks += 1
            if a.state == DONE and a.data.get("local"):
                local += 1
            elif isinstance(a.data.get("sent"), dict):
                for what, n in a.data["sent"].items():
                    sent[what] = sent.get(what, 0) + n
                none = {"usd": 0.0, "reported": 0, "plan": 0}  # a task from before costs were kept
                for what, n in (cost_of({"paid": none, **a.data}) or {}).items():
                    cost[what] += n
            else:
                uncounted += 1
            continue
        if a.klass == NO_EFFECT or a.data.get("again") and a.state == FAILED:
            continue
        state, undoable = WORDS.get(a.state, "unclear"), _can_undo(a)
        tape.append(
            {
                "at": a.created,
                "text": one_line(scrub_long_tokens(redact(describe(a))), 200),
                "state": state,
                "can_undo": undoable,
            }
        )
        if state not in ("done", "undone"):
            continue  # it did not happen, or nobody knows
        when = datetime.fromtimestamp(a.created)
        made[when.date()] += 1
        hours[when.hour] += 1
        back[when.date()] += state == "undone"
        approved += bool(a.data.get("approved"))
        can_undo += undoable
        name = "Files" if a.kind.startswith("file.") else one_line(redact(str(a.data.get("app") or "")), 40)
        if name:
            apps[name] = apps.get(name, 0) + 1
    return {
        "now": now,
        "keep_days": KEEP_DAYS,
        "days": [{"start": _midnight(d), "made": made[d], "undone": back[d]} for d in days],
        "hours": hours,
        "made": sum(made.values()),
        "undone": sum(back.values()),
        "can_undo": can_undo,
        "approved": approved,
        "tasks": tasks,
        "local_tasks": local,
        "sent": {k: n for k, n in sorted(sent.items()) if n},
        "uncounted": uncounted,
        "cost": cost,
        "apps": [{"name": k, "made": n} for k, n in sorted(apps.items(), key=lambda x: (-x[1], x[0]))[:APPS]],
        "tape": tape[::-1][:TAPE],
    }
