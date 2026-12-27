"""A connection for the app's settings screen only (`session.create` with
`purpose: "settings"`), so the AI list can be read and changed before the user
has allowed any company, and while no task runs.

It has no planner, no screen, no voice and no control channel: every message
except the AI settings ones is refused, so nothing about the user can leave
through it. Only for the app that started the brain.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from ..config import Config
from ..providers.routed import session_config
from ..redact import redact_value
from . import providers_api


class SettingsSession:
    owner = True

    def __init__(self, cfg: Config, ws: Any, owner_proof: str):
        self.cfg, self.ws, self.owner_proof = session_config(cfg), ws, owner_proof
        self.id = "ses_" + uuid.uuid4().hex
        self.capabilities: set[str] = set()
        self.closing = False
        self.api = providers_api.ProvidersApi(self)

    async def emit(self, kind: str, **data: Any) -> None:
        env = dict(type=kind, id="evt_" + uuid.uuid4().hex, session=self.id, ts=time.time(), data=redact_value(data))
        await self.ws.send(json.dumps(env, allow_nan=False))

    async def run(self) -> None:
        await self.emit(
            "session.created",
            session=self.id,
            brain="openpa/0.2",
            provider=self.cfg.provider,
            decider=self.cfg.decider,
            stt=self.cfg.stt,
            owner_proof=self.owner_proof,
        )
        async for raw in self.ws:
            try:
                message = json.loads(raw) if isinstance(raw, str) else None
                kind, data = message["type"], message.get("data", {})
                if kind not in providers_api.EVENTS or not isinstance(data, dict):
                    raise ValueError
            except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
                await self.emit("error", code="bad_event", message="This connection is only for the AI settings.")
                continue
            await self.api.handle(kind, data)

    async def close(self) -> None:
        self.closing = True
        self.api.close()
