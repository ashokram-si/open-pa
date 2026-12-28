"""The settings screen's messages about AI providers (protocol/README.md,
"AI providers"), and what a session does when a task is paused.

Only for the app that started the brain: another client on this computer must
not accept a company for the user, raise a limit or start a download. Keys are
never in any message: a route only says whether it has one.
"""

from __future__ import annotations

import asyncio
from contextlib import aclosing
from typing import TYPE_CHECKING, Any

from .. import route_settings, voice_routes
from ..providers import chatgpt
from ..providers.base import ProviderError
from ..providers.routed import is_routes
from ..redact import error_text
from ..routes import PAID, Router
from ..tasks import paused

# key_check and ollama load httpx: only when a message needs them, so the
# brain's start stays fast.
if TYPE_CHECKING:
    from .session import Session

EVENTS = frozenset(
    {"providers.list", "providers.set", "providers.consent", "providers.check", "ollama.pull", "ollama.cancel"}
)
SETTINGS = (
    "enabled",
    "model",
    "usd_per_day",
    "usd_in",
    "usd_out",
    "base_url",
    "tier",
    "region_ok",
    "vision",
    "training",
)


def _only(data: dict[str, Any], *names: str) -> None:
    if set(data) - set(names):
        raise ValueError("unknown setting")


class ProvidersApi:
    def __init__(self, session: Session):
        self.s = session
        self.download: asyncio.Task | None = None
        self.checking: asyncio.Task | None = None

    # ------------------------------------------------------------ messages in
    async def handle(self, kind: str, data: dict[str, Any]) -> None:
        if not self.s.owner:
            await self.s.emit("error", code="providers", message="Only the Open PA app can change the AI settings.")
            return
        try:
            await self._handle(kind, data)
        except (ValueError, OSError) as exc:
            why = str(exc) if isinstance(exc, ValueError) else "The AI settings could not be saved."
            await self.s.emit("error", code="providers", message=why[:300])

    async def _handle(self, kind: str, d: dict[str, Any]) -> None:
        settings = route_settings.open_settings(self.s.cfg)
        if kind == "providers.set":
            _only(d, "id", "order", *SETTINGS)
            values = {k: d[k] for k in SETTINGS if k in d}
            if values and "id" not in d:
                raise ValueError("unknown provider")
            if d.get("id") == "ollama" and isinstance(name := d.get("model"), str) and name:
                await self._can_see(name)
            settings.change(d.get("id"), d.get("order"), **values)
        elif kind == "providers.consent":
            _only(d, "id", "receiver", "accept")
            self._consent(settings, d)
        elif kind == "providers.check":
            _only(d, "id", "ask")
            rid, ask = self._id(d), d.get("ask", False)
            if not isinstance(ask, bool):
                raise ValueError("ask must be true or false")
            if self.checking is not None and not self.checking.done():
                raise ValueError("Another check is still running. Try again in a moment.")
            self.checking = asyncio.create_task(self._quietly(self._check(rid, ask)))
            return
        elif kind == "ollama.pull":
            _only(d, "model", "agreed_gb")
            self._start_download(d)
            return
        elif kind == "ollama.cancel":
            if self.download is not None:
                self.download.cancel()
            return
        await self.send_state()

    async def _can_see(self, name: str) -> None:
        """Refuses a model that Ollama says reads no pictures."""
        from .. import first_model, ollama

        have = await ollama.installed(self.s.cfg) or []
        model = next((m for m in have if m.name == name), None)
        if first_model.TEXT_ONLY.search(name.lower()) if model is None else not model.vision:
            raise ValueError(first_model.cannot_see(name))

    @staticmethod
    def _id(d: dict[str, Any]) -> str:
        rid = d.get("id")
        if not isinstance(rid, str) or rid not in route_settings.known():
            raise ValueError("unknown provider")
        return rid

    async def _quietly(self, work: Any) -> None:
        """A background answer; a client that left is not an error."""
        try:
            await work
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass

    def _consent(self, settings: route_settings.Settings, d: dict[str, Any]) -> None:
        ledger = route_settings.open_ledger(self.s.cfg)
        given = d.get("id")
        voice = voice_routes.by_id(given, self.s.cfg) if isinstance(given, str) else None
        rid = voice.id if voice else self._id(d)
        if d.get("accept") is not True:
            ledger.withdraw(rid)
            return
        route = voice or route_settings.one(rid, settings.rows.get(rid, {}), self.s.cfg).route
        if d.get("receiver") != route.label:
            # The user must have read who receives it now.
            raise ValueError("Who receives your data has changed. Read it again before you allow it.")
        ledger.accept(route)

    # ------------------------------------------------------------ the list
    def state(self) -> dict[str, Any]:
        cfg = self.s.cfg
        settings = route_settings.open_settings(cfg)
        built = route_settings.build(settings, cfg, every=True)
        ledger = route_settings.open_ledger(cfg)
        router = Router([b.route for b in built], ledger)
        rows = []
        for b in built:
            r, row = b.route, settings.rows.get(b.route.id, {})
            on = row.get("enabled") is True
            used, usd = ledger.used(r.id)
            why = router.blocked(r)
            rows.append(
                {
                    "id": r.id,
                    "receiver": r.label,
                    "kind": r.kind,
                    "enabled": on,
                    "ready": on and not why,
                    "status": (why or "ready") if on else "off",
                    "accepted": ledger.accepted(r),
                    "leaves_computer": r.leaves_computer,
                    "model": r.model,
                    "vision": r.vision,
                    "needs_key": route_settings.needs_key(r.id),
                    "has_key": route_settings.key_for(r.id, cfg) is not None,
                    "requests_today": used,
                    "requests_per_day": r.requests_per_day,
                    "usd_today": round(usd, 6),
                    "usd_per_day": r.usd_per_day,
                    "usd_in": r.usd_in if r.kind == PAID else None,
                    "usd_out": r.usd_out if r.kind == PAID else None,
                    "price_from": b.price_from or None,
                    "base_url": b.base_url or None,
                    "tier": row.get("tier"),
                    "region_ok": row.get("region_ok") is True,
                    "training": b.training,
                    "warning": b.warning,
                }
            )
        return {
            "active": is_routes(cfg.provider),
            "routes": rows,
            "voice": voice_routes.state(cfg),
            "usual_requests": ledger.usual_task(),
            "spending_unknown": ledger.spending_unknown,
        }

    async def send_state(self) -> None:
        await self.s.emit("providers.state", **self.state())

    # ------------------------------------------------------------ checking
    async def _check(self, rid: str, ask: bool = False) -> None:
        cfg = self.s.cfg
        out: dict[str, Any] = {"id": rid}
        if rid == "codex":
            out["status"], out["message"] = await asyncio.to_thread(codex_status, cfg)
            route = route_settings.one("codex", route_settings.open_settings(cfg).rows.get("codex", {}), cfg).route
            # Only on a press, and nothing goes to OpenAI before that yes.
            if ask and out["status"] == "ok" and route_settings.open_ledger(cfg).accepted(route):
                if why := await chatgpt.try_it(route.model, cfg):
                    out["status"], out["message"] = "invalid", error_text(ProviderError(why))[:600]
                else:
                    out["message"] = "ChatGPT answered. " + out["message"]
        elif rid == "ollama":
            out |= await self._check_ollama()
        else:
            from .. import key_check

            settings = route_settings.open_settings(cfg)
            c = await key_check.check(rid, cfg, settings)
            out["status"], out["message"] = c.status, c.message[:300]
            if rid == "openrouter":
                try:
                    self._sync(settings, c)
                except OSError:
                    pass
        await self.s.emit("providers.checked", **out)
        await self.send_state()

    def _sync(self, settings: route_settings.Settings, c: Any) -> None:
        """OpenRouter counts the same key's use elsewhere too."""
        if c.limit:
            settings.change("openrouter", requests_per_day=c.limit)
        if c.used is not None:
            route = route_settings.one("openrouter", settings.rows.get("openrouter", {}), self.s.cfg).route
            if route.requests_per_day is not None:
                route_settings.open_ledger(self.s.cfg).server_says_used(route, c.used)

    async def _check_ollama(self) -> dict[str, Any]:
        from .. import ollama

        have = await ollama.installed(self.s.cfg)
        ram = await asyncio.to_thread(ollama.total_ram_gb)
        out: dict[str, Any] = {"memory_gb": ram, "models": [], "suggested": None}
        if have is None:
            return {**out, "status": "offline", "message": ollama.NOT_RUNNING}
        out["models"] = [
            {"name": m.name[:200], "size_gb": m.size_gb, "vision": m.vision, "fits": ollama.fits(m, ram)}
            for m in have[:100]
        ]
        # A model set before, or by hand: remember whether it takes pictures.
        settings = route_settings.open_settings(self.s.cfg)
        row = settings.rows.get("ollama", {})
        for m in have:
            if m.name == row.get("model") and m.vision != row.get("vision", True):
                try:
                    settings.change("ollama", vision=m.vision)
                except OSError:
                    pass
        model, ready = ollama.suggest(have, ram)
        if model is None:
            message = f"This computer has {ram:g} GB of memory, too little for the models we suggest."
        elif ready:
            message = f"{model.name} is installed and fits this computer."
        else:
            message = f"{model.name} fits this computer. {ollama.size_warning(model, ram)}"
        if model is not None:
            out["suggested"] = {"name": model.name[:200], "size_gb": model.size_gb, "installed": ready}
        return {**out, "status": "ok", "message": message[:300]}

    # ------------------------------------------------------------ downloads
    def _start_download(self, d: dict[str, Any]) -> None:
        if self.download is not None and not self.download.done():
            raise ValueError("A download is already running.")
        model, agreed = d.get("model"), d.get("agreed_gb")
        if not isinstance(model, str) or not isinstance(agreed, (int, float)) or isinstance(agreed, bool):
            raise ValueError("A download needs the model and the size you agreed to.")
        self.download = asyncio.create_task(self._quietly(self._pull(model[:200], float(agreed))))

    async def _pull(self, model: str, agreed: float) -> None:
        from .. import ollama

        async def tell(state: str, doing: str = "", share: float | None = None) -> None:
            await self.s.emit("ollama.progress", model=model, state=state, doing=doing[:300], share=share)

        shown: tuple[str, int] | None = None
        try:
            async with aclosing(ollama.pull(self.s.cfg, model, agreed_gb=agreed)) as steps:
                async for doing, share in steps:
                    now = (doing, int((share or 0) * 100))
                    if now != shown:
                        shown = now
                        await tell("downloading", doing, share)
        except asyncio.CancelledError:
            if not getattr(self.s, "closing", False):
                await tell("cancelled")
            raise
        except (ollama.OllamaError, ValueError) as exc:
            await tell("failed", str(exc))
        else:
            await tell("done", share=1.0)

    def close(self) -> None:
        for task in (self.download, self.checking):
            if task is not None and not task.done():
                task.cancel()

    # ------------------------------------------------------------ tasks
    def _paused(self) -> paused.Paused:
        return paused.Paused(route_settings.data_dir(self.s.cfg) / "paused.json")

    def resume(self, brain: Any, title: str) -> None:
        """Tell a task that was paused what it had done."""
        try:
            done = self._paused().take(title) if is_routes(self.s.cfg.provider) else None
        except OSError:
            return
        if done is None:
            return
        brain.paused_before = done
        brain.continue_paused()
        hint = paused.note(done)
        brain.hints.append(hint)
        brain.private_hints.append(hint)

    def keep(self, brain: Any, title: str, progress: list[str]) -> None:
        try:
            self._paused().keep(title, [*getattr(brain, "paused_before", []), *progress])
        except OSError:
            pass

    async def warn(self, brain: Any) -> None:
        """Before a task: say so when its AI may run out halfway."""
        ask = getattr(getattr(brain, "provider", None), "warning", None)
        if ask is not None and "providers" in getattr(self.s, "capabilities", ()) and (text := ask()):
            await self.s.emit("providers.notice", code="may_run_out", message=text[:300])


def codex_status(cfg: Any) -> tuple[str, str]:
    """Asks the Codex CLI itself (`codex login status`); no sign-in file is read."""
    if why := chatgpt.ownership_issue():
        return "missing", why[:300]
    exe = chatgpt.find_codex(cfg)
    if exe is None:
        return "missing", chatgpt.INSTALL_HINT
    said = chatgpt.login_status(exe)
    if said == "signed-out":
        return "invalid", f"Codex is installed but not signed in. {chatgpt.SIGN_IN_HINT}"
    if said == "api-key":
        return "invalid", f"Codex is signed in with an API key, which is billed per request. {chatgpt.SIGN_IN_HINT}"
    if said != "chatgpt":
        return "unknown", "Codex did not say whether it is signed in. Try again."
    try:
        chatgpt.launch_argv(exe)
    except ProviderError as exc:
        return "unknown", error_text(exc)[:300]
    return "ok", "Codex is signed in with your ChatGPT plan. Open PA uses it with files, shell and web turned off."
