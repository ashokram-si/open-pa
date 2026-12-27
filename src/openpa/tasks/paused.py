"""Tasks that stopped because their AI ran out, kept so they can go on later,
also after a restart. `<data_dir>/paused.json`: the request, what was done
(typed text as its length only) and when. A task goes on when the same request
is started again within KEEP_S.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

from ..redact import redact_value
from ..routes import file_lock, write_json
from ..typed_text import hide_secrets, scrub

KEEP_S = 48 * 3600
KEEP = 20
LINES = 12


def note(progress: list[str]) -> str:
    """What the planner reads when the task goes on."""
    did = "; ".join(progress[-LINES:]) or "nothing on screen yet"
    return (
        f"This task was paused and now goes on. Already done, do not repeat it: {did}. "
        "Look at the screen first and do only what is left."
    )


class Paused:
    def __init__(self, path: str | Path, clock: Callable[[], float] = time.time):
        self.path, self.clock = Path(path), clock

    def _rows(self) -> list[dict]:
        try:
            rows = json.loads(self.path.read_text(encoding="utf-8"))
            now = self.clock()
            return [
                r
                for r in rows
                if isinstance(r["title"], str)
                and isinstance(r["progress"], list)
                and all(isinstance(line, str) for line in r["progress"])
                and 0 <= now - r["at"] < KEEP_S
            ]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def keep(self, title: str, progress: list[str]) -> None:
        row = {
            "title": hide_secrets(redact_value(title)),
            "progress": [redact_value(scrub(p))[:300] for p in progress[-LINES:]],
            "at": self.clock(),
        }
        with file_lock(self.path.with_suffix(".lock")):
            rest = [r for r in self._rows() if r["title"] != row["title"]]
            write_json(self.path, [*rest, row][-KEEP:])

    def take(self, title: str) -> list[str] | None:
        """What was done for this request before it was paused, once; None when it was not."""
        title = hide_secrets(redact_value(title))
        if not any(r["title"] == title for r in self._rows()):
            return None
        with file_lock(self.path.with_suffix(".lock")):
            rows = self._rows()
            found = next((r for r in rows if r["title"] == title), None)
            write_json(self.path, [r for r in rows if r is not found])
        return found["progress"] if found else None
