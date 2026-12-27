"""A yes covers one exact action, once, for two minutes.

Based on the approval binding in NOCA `mcp_authorization_store.py`
(Apache-2.0), reduced to one user on one computer.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
from collections.abc import Callable
from typing import Any

from .journal import FINAL

LIFETIME = 120.0
HANDS = {"click", "key"}  # a voice can come from a video, so it never approves a FINAL action


def fingerprint(action: Any, target: Any, content: Any, screen: Any) -> str:
    text = json.dumps([action, target, content, screen], sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(text.encode()).hexdigest()


class Approvals:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock, self._lock = clock, threading.Lock()
        self._open: dict[str, tuple[str, float]] = {}

    def grant(self, action_id: str, print_: str, klass: str, by: str) -> bool:
        """The user said yes to the action shown as `print_`."""
        if by not in HANDS and (klass == FINAL or by != "voice"):
            return False
        with self._lock:
            self._open[action_id] = (print_, self._clock() + LIFETIME)
        return True

    def use(self, action_id: str, print_: str) -> bool:
        """True once, if this is still exactly what was approved. A wrong
        action cancels the approval too."""
        with self._lock:
            held = self._open.pop(action_id, None)
        return bool(held and self._clock() < held[1] and hmac.compare_digest(held[0], print_))

    def cancel_all(self) -> None:
        with self._lock:
            self._open.clear()
