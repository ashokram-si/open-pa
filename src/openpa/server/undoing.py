"""Undo in a session: the journal around every changing line, bound approvals,
task limits, and putting things back (docs/architecture.md).

One line goes: `prepare` (the app reads the old value, the journal gets the
intent, fixed rules give the class) -> the safety gate -> `tighten` (what the
class and the task's limits add) -> the user's yes, if asked -> `ready` (the
yes still fits what is there) -> `started` -> sent -> `settle`.

Only for a client that lists the capability `undo`; for any other, `on` is
False and nothing here runs.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from urllib.parse import urlsplit
from contextlib import suppress
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .. import activity
from ..commands import element_name
from ..audio.stt import AudioTooLong, MissingSTTKey, SpeechOff
from ..config import DEFAULT_BASE_URLS, Config, split_spec
from ..instant import is_browser
from ..providers._http import unless_sent
from ..redact import error_text
from ..safety import egress, which
from ..safety.acting import AgentActing, acting
from ..safety.gate import AX_FOCUS_FAILED, SECURE_FIELD, Verdict, describe_command, typed_key
from ..undo import Journal, UndoEngine, receipt
from ..undo import journal as j
from ..undo.approval import HANDS, Approvals, fingerprint
from ..undo.boundary import Boundary, where
from ..undo.classify import (
    MOUSE,
    MOVE_KEYS,
    ORDER,
    TEXT_ROLES,
    Facts,
    _role,
    classify,
    is_screenshot,
    is_text_field,
    needs_hand,
    stricter,
    unread,
)
from ..undo.engine import NOT_POSSIBLE, Conflict, overlap
from ..undo.files import FileActions
from ..undo.journal import is_busy
from ..voice_routes import VoiceNotAllowed
from ..undo.receipt import TaskHandler, TaskRecord
from ..undo.said import part, said, say
from . import reminders

log = logging.getLogger("openpa.undo")

CAPABILITY = "undo"
# Verbs that reach the client and can change something.
CHANGES = {"click", "double", "drag", "type", "press", "hold", "open", "copy", "el_press", "el_type", "release"}
PREPARE_S = 0.3  # no answer by then: the old value counts as not saved
RESTORE_S = 8.0  # an app may take a few seconds to quit
MAX_VALUE = 100_000
OLD_S = 3600  # a spoken "undo" of something older asks first
HIDDEN = "(hidden)"
HIDDEN_NAME = said("ask.hidden_name", "It holds something secret, and names something you didn't mention.")
OURS = ("open pa", "openpa")
NOTHING_SENT = (MissingSTTKey, AudioTooLong, SpeechOff, VoiceNotAllowed)
OWN_URL = ("openai-compatible", "openai", "gemini")  # gemini-live, openai-responses... use the same address
SAME_URL = {"decisions": "openai", "realtime": "openai", "jev": "typesafe"}
CANT = said("ask.cant", "this can't be undone")
UNSURE = said("ask.unsure", "I can't tell if this can be undone")
NOT_SAVED = said("ask.not_saved", "its old value could not be saved, so this can't be undone")
SECRET = said("ask.secret", "it holds a secret that is never saved, so this can't be undone")
NOT_KNOWN_BUTTON = said("ask.unknown_button", "I don't know what this does, so it needs a click or a key press")
NO_VOICE_UNKNOWN = NOT_KNOWN_BUTTON + ". A spoken yes is not enough. Nothing was done."
NO_VOICE = "This can't be undone, so it needs a click or a key press. A spoken yes is not enough. Nothing was done."
PICKS = {"menuitem", "listitem", "option"}  # choosing one can put its name somewhere


@dataclass
class Line:
    """One command between its look at the old value and its outcome."""

    cmd: Any
    cmd_id: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    klass: str = j.UNSURE
    why: str = UNSURE  # why it asks, when it does
    hand: bool = False  # only a click or a key press may say yes
    strange: bool = False  # it asks even when the user's own words are the command
    item: dict | None = None
    seen: dict | None = None  # the app's checked answer to undo.prepare
    row: str | None = None  # its journal row
    state: str = j.PREPARED
    content: str = ""
    secret: bool = False
    where: str = ""
    to: str = ""  # who gets it, from the app's own fields
    which: str = ""  # another control fits the request as well
    outside: list[tuple[str, str, str]] = field(default_factory=list)
    print_: str = ""
    asked: bool = False
    by: str | None = None


def _text(value: Any, most: int = 1000) -> bool:
    return isinstance(value, str) and len(value) <= most


FACTS = ("role", "label", "password", "rich", "search", "editor", "was_running")
NAMES = ("app", "bundle", "window", "role", "label", "identifier", "path")


def _target(t: Any) -> bool:
    """Is `t` a well-formed target: which control, or which app?"""
    if not isinstance(t, dict) or not t.keys() <= {*NAMES, "pid", "started"}:
        return False
    pid, started = t.get("pid"), t.get("started")
    return (
        all(_text(t.get(k), 4096) for k in NAMES)
        and (pid is None or type(pid) is int and pid > 0)
        and (started is None or type(started) in (int, float) and 0 < started < float("inf"))
    )


def launched(before: Any, now: Any) -> dict | None:
    """The app a line opened, with its process number and start time, or None.
    Only those two may be new: everything else must be what was read before
    the app started, so a result can't point undo at another app."""
    if not _target(before) or not _target(now) or now.get("pid") is None or now.get("started") is None:
        return None
    if before.get("pid") is not None or before.get("started") is not None or not now["identifier"]:
        return None
    return dict(now) if all(now[k] == before[k] for k in NAMES) else None


def checked(d: Any) -> dict | None:
    """An undo.prepared answer, or None when any part of it is wrong. The
    class of an action rests on it, so nothing in it is guessed."""
    if not isinstance(d, dict) or not isinstance(d.get("restorable"), bool):
        return None
    facts, target, before = d.get("facts"), d.get("target"), d.get("before")
    if facts is not None:
        if not isinstance(facts, dict) or not all(_text(facts.get(k)) for k in ("role", "label")):
            return None
        if not all(isinstance(facts.get(k), bool) for k in ("password", "rich", "search", "editor")):
            return None
        if not isinstance(facts.get("was_running"), (bool, type(None))):
            return None
        facts = {k: facts.get(k) for k in FACTS}  # a newer app may say more
    if target is not None and not _target(target):
        return None
    if not isinstance(before, (str, bool, type(None))) or (isinstance(before, str) and len(before) > MAX_VALUE):
        return None
    if facts and facts["password"]:
        # A password field says nothing about itself, whatever the app sent.
        before, facts = None, {**facts, "label": ""}
        target = target and {**target, "label": ""}
    return {"restorable": d["restorable"], "facts": facts, "target": target, "before": before}


class Counted:
    """The safety check's model, counting what is sent to it."""

    def __init__(self, decider, count):
        self._decider, self._count = decider, count

    def __getattr__(self, name):
        return getattr(self._decider, name)

    async def decide(self, questions, *args, **kw):
        images = 0 if getattr(self._decider, "text_only", False) else len(kw.get("images") or ())
        # Counted first: a crash may leave one too many, never one too few.
        with unless_sent(self._count(images) or (lambda: None)):
            return await self._decider.decide(questions, *args, **kw)


def through(vendor: str, cfg) -> str:
    """The server between Open PA and this company, when the user's config
    names one: it gets everything too."""
    vendor = next((v for v in OWN_URL if vendor == v or vendor.startswith(v + "-")), vendor)
    if vendor in SAME_URL:
        vendor = SAME_URL[vendor]
    now = urlsplit(cfg.base_url_unchecked(vendor)).netloc.lower().rpartition("@")[2]
    usual = DEFAULT_BASE_URLS.get(vendor) or Config().base_urls.get(vendor) or ""
    return "" if now == urlsplit(usual).netloc.lower() else now


class CountedPointer:
    """The pointer lane, counting its use."""

    def __init__(self, pointer, count):
        self._pointer, self._count = pointer, count

    def __getattr__(self, name):
        return getattr(self._pointer, name)

    async def point(self, *args, **kw):
        self._count()
        return await self._pointer.point(*args, **kw)


class CountedSpeech:
    """A hosted speech-to-text, counting each recording that goes to it, also
    one sent at a pause and thrown away."""

    def __init__(self, speech, undo, name):
        self._speech, self._undo, self._name = speech, undo, name

    def __getattr__(self, name):
        return getattr(self._speech, name)

    async def transcribe(self, *args, **kw):
        undo, undo.voice = self._undo, self._name
        undo.recordings += 1
        try:
            return await self._speech.transcribe(*args, **kw)
        except NOTHING_SENT:
            undo.recordings = max(0, undo.recordings - 1)
            raise


SAVED_S = 12.0  # a late row is written, or given up, within journal.BUSY_S
HELD = "Another program is using the undo history, so nothing was undone. Please try again."


class SessionUndo:
    def __init__(self, session, service=None):
        self.s = session
        self.service = service
        self.journal: Journal | None = None
        self.wanted = False
        self.approvals = Approvals()
        self.key: str | None = None  # the running task's name in the journal
        self.boundary = Boundary()
        self.request, self.told_which = "", set()
        self.guessed = ""  # one of several that fit was selected; asked before anything changes
        self.direct = False  # the user's own words are the command itself
        self.now: Line | None = None
        self._at: tuple[int, int] | None = None  # where the pointer is, when that is known
        self.orig = None  # the planner's own Command object behind `now`
        self.late: dict[str, None] = {}  # rows left unknown by a stop: a late result may still say
        self._classes: dict[int, tuple[Any, asyncio.Future]] = {}
        self._front = None
        self._start_apps: set[str] = set()
        self.sent: dict[str, int] | None = None
        self.used: str | None = None  # the hosted or local model that was really asked
        self.paid: dict = {"usd": 0.0, "reported": 0, "plan": 0}  # what the services say this task cost
        self.receivers: list[str] = []  # services not on this computer that got something
        self.recordings = 0  # sent to a hosted speech service since the last task
        self.voice: str | None = None  # that service
        self._saving: set[asyncio.Task] = set()
        self.helped: list[tuple[str, str, int]] = []  # asked for Live since its last action
        self.observed = 0  # pictures another program (MCP) got since the last task
        self.cut: dict[str, receipt.Restart] = {}  # cut-off tasks the user may start again
        self.maybe = ""  # for a task started again: what may already have happened
        self._cut_off: list[receipt.Receipt] = []
        self.confirm_by: dict[str, str] = {}  # how each open question was answered

    # -- the session

    @property
    def on(self) -> bool:
        """This session's screen changes go through the journal."""
        return self.wanted and self.s.mode in ("background", "drive")

    async def start(self) -> None:
        """session.create: open the journal, once per brain."""
        s = self.s
        self.wanted = CAPABILITY in s.capabilities and not s.local and self.service is not None
        if self.wanted:
            self.journal = await asyncio.to_thread(self.service.open)

    async def greet(self) -> None:
        """After session.created: what the user must know, and tasks cut off."""
        if not self.wanted:
            return
        if notice := self.service.take_notice():
            await self.s.emit("error", code="undo_history", message=notice)
        if self.journal is None or not self.service.recovers:
            return
        async with self.service.turn:
            cut = await self.engine().recover(skip=lambda task: task in self.service.active)
        for task in cut:
            if receipt.restart(self.journal, task) is not None:
                self.service.cut_off[task] = None
        tasks = dict.fromkeys([*self.service.cut_off, *cut])
        shown = [r for r in (receipt.build(self.journal, task) for task in tasks) if r.lines]
        for r in shown:
            if (restart := receipt.restart(self.journal, r.task)) is not None:
                self.cut[r.task], r.again = restart, True
                r.again_in = {"mode": restart.mode, "app": restart.app}
        self._cut_off = shown
        if shown:
            await self.s.emit("undo.recover", tasks=[r.as_dict() for r in shown])

    async def start_again(self, task: str) -> None:
        """The user's click on "Start again": the same words, from the
        beginning. Never by itself, never for another program's task."""
        s, r = self.s, self.cut.get(task) if task in self.service.cut_off else None
        if r is None:
            why = "This task can't be started again. Ask for it in your own words."
        elif r.mode != s.mode:
            why = f"This task ran in {r.mode.capitalize()} mode. Switch to it, then choose Start again."
        elif s.turn_busy():
            why = "Another task is running. Wait for it or stop it, then choose Start again."
        elif self._in_front() != r.app:
            why = f"This task ran in {r.app}. Bring {r.app} to the front, then choose Start again."
        else:
            # Before anything is awaited: two clicks start it once, also from two connections.
            del self.cut[task], self.service.cut_off[task]
            try:
                await s.start_again(r)
            except Exception as exc:  # no key, no picture yet: the offer stays, and the card says why
                self.cut[task], self.service.cut_off[task] = r, None
                await s.emit("error", code="undo", message=f"It could not start: {error_text(exc)}"[:300])
                return
            with suppress(Exception):
                self.engine().keep(task)
            self._answered(task)
            await s.emit("undo.recover", tasks=[x.as_dict() for x in self._cut_off])
            return
        await s.emit("error", code="undo", message=why)

    def _answered(self, task: str) -> None:
        """Undone, kept or started again: it isn't offered any more."""
        self.cut.pop(task, None)
        self.service.cut_off.pop(task, None)
        self._cut_off = [x for x in self._cut_off if x.task != task]

    def _in_front(self) -> str | None:
        front = self.s.target_app or self.s.state.get("frontmost_app")
        return front if isinstance(front, str) and front.casefold() not in OURS else None

    def label(self, spec: str) -> str:
        from .dispatch import VENDOR_NAMES

        vendor, model = split_spec(spec or "")
        name = f"{VENDOR_NAMES.get(vendor, vendor.capitalize() or 'none')} {model}".strip()
        host = through(vendor, self.s.cfg)
        return f"{name} through {host}" if host else name

    def is_local(self, kind: str, spec: str) -> bool:
        try:
            return egress.is_local(kind, spec, self.s.cfg)
        except Exception:  # noqa: BLE001 - unclear is not local
            return False

    def speech(self, stt):
        """`stt`, counted when it is not on this computer. The next task's
        receipt says so: that task is what the user said."""
        spec = self.s.cfg.stt
        try:
            local = egress.stt_is_local(spec, self.s.cfg)
        except Exception:  # noqa: BLE001 - unclear is not local
            local = False
        return stt if local or not self.wanted else CountedSpeech(stt, self, self.label(spec))

    def count(self, kind: str, spec: str, images: int):
        """A request goes out. What stays on this computer isn't counted.
        Returns how to take it back, should it never leave."""
        if self.sent is None:
            return None
        if self.is_local(kind, spec):
            if kind == "provider":
                self.used = self.label(spec)
            return None
        return self.left(self.label(spec), images)

    def left(self, name: str, images: int, what: str = "requests"):
        """Something goes to `name`, a service that isn't on this computer."""
        sent, receivers = self.sent, self.receivers
        if sent is None:
            return None
        new = name not in receivers
        if new:
            receivers.append(name)
        sent[what] = sent.get(what, 0) + 1
        sent["screenshots"] += images
        before = dict(sent)

        def take_back() -> None:
            # Only when nothing else was counted since: the name could be another request's.
            if sent != before:
                return
            sent[what] -= 1
            sent["screenshots"] -= images
            if new:
                receivers.remove(name)

        return take_back

    def costed(self, name: str, timing) -> None:
        """A turn is over: what its service says it cost. Only its own number
        counts; what gave none stays "not reported" (receipt.cost_of)."""
        paid = self.paid
        if self.sent is None:
            return
        usd, billing = activity.cost(activity.split_name(name)[0], timing)
        if billing == "reported":
            paid["reported"] += 1
            paid["usd"] += usd
        elif billing == "plan":
            paid["plan"] += 1

    def count_turn(self, provider, spec: str, images: int) -> None:
        """A turn of the planner, counted at each request it really sends: the
        AI list may refuse one, and an adapter may ask again by itself."""
        route = getattr(provider, "route", None)
        if route is None:
            return self._watch(provider, lambda: self.count("provider", spec, images))

        # The user's AI list (providers/routed.py), which has chosen who gets it.
        def sent() -> None:
            name = f"{route.label} {route.model}".strip()
            if route.leaves_computer:
                self.left(name, images if route.vision else 0)
            else:
                self.used = name

        self._watch(provider.provider, sent)

    @staticmethod
    def _watch(provider, sent) -> None:
        """Call `sent` at each request, or now for an adapter that can't say."""
        if not hasattr(provider, "on_request"):
            return sent()
        ask = getattr(provider.on_request, "asks", provider.on_request)  # not the last turn's count

        def on_request() -> None:
            if ask is not None:
                ask()  # raises when the list refuses it
            sent()

        on_request.asks = ask
        provider.on_request = on_request

    def live_helper(self, kind: str, spec: str, images: int) -> None:
        """A model that helps Live was asked. Between two actions nothing
        runs that could count it, so the next one's receipt says it."""
        if self.sent is None:
            self.helped.append((kind, spec, images))
        else:
            self.count(kind, spec, images)

    def helping(self, decider, grounder):
        """Live's two helpers, counted."""
        if self.wanted:
            spec = self.s.cfg.decider
            decider = Counted(decider, lambda images: self.live_helper("decider", spec, images))
            if grounder is not None:
                self._watch(grounder.provider, lambda: self.live_helper("provider", grounder.spec, 1))
        return decider

    def pointed(self, pointer):
        """The pointer lane, counted when a server elsewhere gets the picture."""
        if pointer is None or not self.wanted or egress._pointer_is_local(self.s.cfg):
            return pointer
        from ..point import pointer_url

        host = urlsplit(pointer_url(self.s.cfg.pointer, self.s.cfg)).hostname
        return CountedPointer(pointer, lambda: self.left(f"the pointer server {host}", 0, "pointer sessions"))

    def counted(self, decider, spec: str):
        if decider is None or not self.wanted:
            return decider
        return Counted(decider, lambda images: self.count("decider", spec, images))

    async def asked_by_program(self, decider, questions, images):
        """One question another program had checked, outside any task. When it
        goes to a company it gets its own entry in the history."""
        spec = self.s.cfg.decider
        if not self.wanted or self.is_local("decider", spec):
            return await decider.decide(questions, images=images)
        await asyncio.to_thread(self.service.open)
        name, sent, there = f"check-{uuid.uuid4().hex[:12]}", {"requests": 0, "screenshots": 0}, [self.label(spec)]
        record, outcome = None, "failed"
        self.service.active.add(name)

        def count(shown: int):
            sent.update(requests=1, screenshots=shown)

            def take_back() -> None:
                sent.update(requests=0, screenshots=0)
                there.clear()

            return take_back

        try:
            if self.journal is not None:
                with suppress(Exception):
                    record = await asyncio.to_thread(
                        TaskRecord,
                        self.journal,
                        name,
                        f"{receipt.OTHER_PROGRAM} had the screen checked",
                        receipt.NOT_KNOWN,
                        local=False,
                    )
            answers = await Counted(decider, count).decide(questions, images=images)
            outcome = "finished"
            return answers
        except asyncio.CancelledError:
            outcome = "stopped"
            raise
        finally:
            self.service.active.discard(name)
            if record is not None:
                who = {"provider": there[0] if there else "none", "local": not there}
                with suppress(Exception):
                    self._save(lambda: record.end(outcome, sent, **who))

    async def recorded(
        self,
        run,
        request: str,
        *,
        user: bool,
        direct=False,
        key: str | None = None,
        show=True,
        live=None,
        outside=False,
        again=None,
        maybe="",
    ):
        """Run one task (`run()` is its coroutine) with its own journal entry
        and receipt. `user`: the words are the user's own. Anything else (a
        model's or another program's request) names nothing for the limits.
        `live`: the Live provider that heard the user and wrote the lines.
        `outside`: another program wrote them, maybe with an AI of its own.
        `again`: the user's own planned task, which may be started again after
        a crash. `maybe`: this is one, and that may already have happened."""
        if not self.wanted:
            return await run()
        await asyncio.to_thread(self.service.open)  # opened long ago; drops what is too old
        s = self.s
        self.key = self._name(key)
        if outside:
            s.tool.keep(self.key)
        self.direct, self.sent, self.used, self.receivers = direct, {"requests": 0, "screenshots": 0}, None, []
        self.paid = {"usd": 0.0, "reported": 0, "plan": 0}
        if self.recordings:
            self.sent["recordings"] = self.recordings
            self.receivers.append(self.voice)
            self.recordings = 0
        shots, self.observed = self.observed, 0
        if outside or shots and not user:
            self.receivers.append("another program")
            self.sent["screenshots"] += shots
        helped, self.helped = self.helped, []
        if live is None and not user and not outside and s.live is not None:
            live = s.live.backend.name  # it heard the user, and asked for this task
        if live is not None:
            for kind, spec, images in helped:
                self.count(kind, spec, images)
            if self.is_local("provider", live):
                self.used = self.label(live)
            else:
                self.left(self.label(live), 0, "live sessions")
        self.approvals.cancel_all()
        front = self._in_front()
        self._start_apps = {front.casefold()} if front else set()
        self.request, self.told_which = "" if outside else request, set()
        self.guessed = ""
        self.boundary = Boundary.from_request(request if user else "", front_app=front)
        record = None
        restart = (
            {**again, "mode": s.mode, "app": front} if again is not None and front and user and not outside else None
        )
        self.maybe = maybe
        self.service.active.add(self.key)
        outcome = "failed"
        try:
            if self.journal is not None:
                with suppress(Exception):  # a full disk: every change asks (prepare)
                    # Nothing is known yet: a crash must not leave "nothing was sent" behind.
                    record = await asyncio.to_thread(
                        TaskRecord, self.journal, self.key, request, receipt.NOT_KNOWN, local=False, restart=restart
                    )
            result = await run()
            outcome = self._outcome(key)
            return result
        except asyncio.CancelledError:
            outcome = "stopped"
            raise
        finally:
            sent, self.sent = self.sent, None
            name, self.key = self.key, None
            self.direct, self.maybe = False, ""
            self.approvals.cancel_all()
            self.service.active.discard(name)
            if record is not None:
                provider = " and ".join(self.receivers) or self.used or "none"
                local, only_changes = not self.receivers, key is None or not self.on
                saved = True

                async def shown() -> None:
                    if show:
                        # A question answered in Guide, or lines that changed nothing
                        # for another program, need no receipt on screen.
                        await self.show(name, only_changes=only_changes)

                with suppress(Exception):
                    saved = self._save(
                        lambda: record.end(outcome, sent, provider=provider, local=local, paid=self.paid), then=shown
                    )
                if saved:
                    await shown()

    def _name(self, key: str | None) -> str:
        """The task's own id, as the app knows it. A task run again is a new
        entry, with its own receipt."""
        if key is None:
            return f"direct-{uuid.uuid4().hex[:12]}"
        name, n = key, 1
        with suppress(Exception):
            while self.journal is not None and self.journal.task(name):
                n += 1
                name = f"{key}-{n}"
        return name

    def _outcome(self, key: str | None) -> str:
        if key is None or not key.isdigit() or int(key) not in self.s.stopped:
            return "finished"
        if self.s.end_status == "paused":
            return "paused"  # its AI ran out; the same request goes on with it
        return "stopped" if self.s.stopping or self.s.end_status == "stopped" else "failed"

    async def show(self, task: str, only_changes: bool = False) -> None:
        """receipt.show, from the journal. A closed connection misses it: the
        app can ask with receipt.get."""
        with suppress(Exception):
            shown = receipt.build(self.journal, task)
            if shown.lines or not only_changes:
                await self.s.emit("receipt.show", receipt=shown.as_dict())

    # -- one line, before the gate

    def may_wait(self, cmd, targets=()) -> bool:
        """Could this line be undoable, so that its hosted risk question is
        worth holding back until the app has read the old value?"""
        role = "textfield"
        if cmd.verb in ("click", "double", "el_press"):
            el = cmd.args.get("element") or (targets[0] if len(targets) == 1 else None)
            role = str(el.get("role") or "") if isinstance(el, dict) else ""
        elif cmd.verb not in ("type", "el_type", "open"):
            return False
        best = Facts(role=role, captured=True, editor=True, was_running=False)
        return classify(cmd.verb, cmd.args, best) == j.UNDOABLE

    async def class_of(self, cmd) -> str:
        """The line's class, once it is next and the app has answered."""
        if self.now is not None and (cmd is self.now.cmd or cmd is self.orig):
            return self.now.klass
        held = self._classes.get(id(cmd))
        if held is None:
            held = self._classes[id(cmd)] = (cmd, asyncio.get_running_loop().create_future())
        return await asyncio.shield(held[1])

    def _tell(self, *cmds) -> None:
        for cmd in cmds:
            held = self._classes.pop(id(cmd), None)
            if held is not None and not held[1].done():
                held[1].set_result(self.now.klass if self.now else j.UNSURE)

    async def look(self, row: str, item: dict) -> dict | None:
        if self.journal is None:
            return None
        cmd = {k: v for k, v in item.items() if k not in ("image", "confirmed")}
        return checked(await self.s.request("undo:" + row, "undo.prepare", PREPARE_S, id=row, cmd=cmd))

    async def prepare(self, brain, cmd, frame) -> None:
        """Read the old value, fix the class and write the intent down."""
        self.now = None
        stays = self._stays(brain, cmd)
        if not self.on or cmd.verb not in CHANGES or stays:
            self._tell(cmd, self.orig)
            return
        line = Line(cmd, self.s.cmd_id)
        try:
            args = self._args(cmd, brain.gate)
            keys = args.get("keys") or [args.get("key")]
            if getattr(brain.provider, "name", "") == "instant" and not brain.outside_task:
                front = self.s.target_app or self.s.state.get("frontmost_app")
                args = {
                    **args,
                    "said": True,
                    "browser": is_browser(front),
                    "search": cmd.verb == "open"
                    and bool(brain.gate.own_link)
                    and args.get("text") == brain.gate.own_link,
                }  # the user's own short command, not an idea of an AI
            # An arrow key changes a slider or a choice: what has focus decides.
            quiet = classify(cmd.verb, args) == j.NO_EFFECT and not MOVE_KEYS & {str(k).lower() for k in keys}
            item = brain.executor.item(cmd, frame, image=False)
            line.item = item if isinstance(item, dict) else None
            if line.item is not None and not quiet:
                line.seen = await self.look(line.id, line.item)
            self._classify(line, args, quiet, brain.gate.held_keys())
            self._limits(line)
            self._journal(line)
            line.print_ = self._print(line)
            self.now = line
        finally:
            self._tell(cmd, self.orig)

    def _stays(self, brain, cmd) -> bool:
        """Follow the pointer. True for a release that drops nothing: no
        button is down, or it went down on this same spot, and the yes to
        that covers it."""
        a = cmd.args
        if cmd.verb == "release":
            down = brain._held_at
            if a.get("key") not in MOUSE or (down is None and not brain.gate.mouse_held()):
                return True
            return down is not None and down == self._at
        if "x2" in a:
            self._at = (a["x2"], a["y2"])
        elif "x" in a and cmd.verb in ("move", "click", "double", "scroll"):
            self._at = (a["x"], a["y"])
        elif cmd.verb.startswith("el_"):
            self._at = None
        return False

    @staticmethod
    def _args(cmd, gate) -> dict:
        """The line's arguments with what is held down counted in: `press q`
        under a held cmd is cmd+q."""
        if cmd.verb == "press":  # a right-hand Cmd is Cmd
            return {"keys": sorted(gate.keys_down(cmd))}
        if cmd.verb == "hold" and cmd.args.get("key") not in MOUSE:
            return {**cmd.args, "keys": sorted(gate.keys_down(cmd))}
        if cmd.verb == "type" and gate.chords():
            return {}  # not text: each letter is a shortcut
        if cmd.verb == "open":
            text = cmd.args.get("text", "").strip()
            if text.startswith(("~/", "/")) and not text.rstrip("/").lower().endswith(".app"):
                with suppress(OSError, RuntimeError):
                    if Path(text).expanduser().is_dir():
                        return {**cmd.args, "folder": True}
        return cmd.args

    def _facts(self, line: Line) -> tuple[Facts, dict]:
        seen = line.seen or {}
        facts = seen.get("facts") or {}
        el = line.cmd.args.get("element")
        if not facts and isinstance(el, dict):
            # The table is the app's own reading too, only older.
            facts = {"role": str(el.get("role") or ""), "label": element_name(el)}
        captured = bool(seen.get("restorable") and seen.get("target") and seen.get("before") is not None)
        return Facts(**facts, captured=captured), facts

    def _classify(self, line: Line, args: dict, quiet: bool, held=()) -> None:
        cmd = line.cmd
        facts, raw = self._facts(line)
        el = cmd.args.get("element")
        if cmd.verb == "type" and not args:
            # Each letter is a shortcut, such as the D of cmd+shift+d.
            pressed = [{"keys": [typed_key(ch), *held]} for ch in dict.fromkeys(cmd.args["text"])]
            line.klass = max((stricter(j.UNSURE, classify("press", k, facts)) for k in pressed), key=ORDER.index)
        elif quiet and not facts.password:
            line.klass, line.why = j.NO_EFFECT, ""
        else:
            line.klass = classify(cmd.verb, args, facts)
            if isinstance(el, dict) and not facts.password:
                # The name the user and the AI saw counts as well, only to be stricter.
                seen_as = classify(cmd.verb, args, replace(facts, label=element_name(el)))
                if seen_as == j.FINAL:
                    line.klass = j.FINAL
        target = (line.seen or {}).get("target") or {}
        if line.klass == j.UNDOABLE and not facts.captured:
            line.klass, line.why = j.UNSURE, NOT_SAVED
        elif line.klass == j.UNSURE and cmd.verb in ("type", "el_type") and not facts.captured:
            line.why = NOT_SAVED
        elif line.klass == j.FINAL:
            line.why = CANT
        line.hand = needs_hand(line.klass, cmd.verb, args, facts)
        if line.hand and line.klass == j.UNSURE:
            line.why = NOT_KNOWN_BUTTON
            line.strange = cmd.verb not in ("drag", "hold", "release") and unread(facts.label)
        if cmd.verb in ("type", "el_type", "open"):
            line.content = cmd.args.get("text", "")
            line.secret = facts.password or self.service_secret(line.content)
        name = "a password field" if facts.password else raw.get("label") or target.get("label") or ""
        app = target.get("app") or ""
        where_ = f"{name or raw.get('role') or 'the screen'}{f' in {app}' if app else ''}"
        window = target.get("window") or ""
        if window and window not in (name, app):
            where_ += f', window "{receipt.one_line(window, 80).replace(chr(34), chr(39))}"'
        if line.klass == j.FINAL or line.hand:
            line.to = "" if cmd.verb == "open" else which.recipients(self._table())
            if line.to:
                where_ += f", {line.to}"
            elif not window and cmd.verb != "open":
                where_ += ". Open PA can't see which window or who gets it"
        line.where = receipt.one_line(where_, 400)
        if not self.direct:
            self._which(line)

    def _table(self):
        """The app's newest list of controls, when it is for the screen shown now."""
        frame = self.s.ring.newest()
        elements = getattr(self.s, "elements", None)
        return elements.for_frame(frame.width, frame.height) if elements is not None and frame is not None else None

    def _which(self, line: Line) -> None:
        """Does another control fit the request as well? Selecting one changes
        nothing, so that is asked before the first line that does: Delete
        after a click on one of three reports."""
        if line.cmd.verb in ("click", "double", "el_press"):
            why, item = self._other_fits(line)
            if line.klass == j.NO_EFFECT:
                if item:  # another row is selected now; a click on a menu or a tab selects none
                    self.guessed = why
                return
            line.which = "" if why in self.told_which else why
        if line.klass != j.NO_EFFECT and not line.which and self.guessed not in self.told_which:
            line.which = self.guessed
        if not line.which and which.ONLY_ASKED not in self.told_which and self._writes_over(line):
            line.which = which.ONLY_ASKED

    def _writes_over(self, line: Line) -> bool:
        """The user only asked something, and this types into text that is there."""
        seen = line.seen or {}
        facts, before = seen.get("facts") or {}, seen.get("before")
        if self.direct or line.cmd.verb not in ("type", "el_type") or facts.get("search"):
            return False
        return isinstance(before, str) and bool(before.strip()) and which.only_asks(self.request)

    def _other_fits(self, line: Line) -> tuple[str, bool]:
        """Why to ask which one, and whether a row, file or choice was picked."""
        table, a = self._table(), line.cmd.args
        el = a.get("element")
        if table is not None and not isinstance(el, dict):
            el = which.at(table, a["x"], a["y"]) if "x" in a else None
        elif table is not None:
            el = table.get(a.get("el")) or el
        if not isinstance(el, dict):
            return "", False
        return which.unsure_which(table, el, self.request), which.is_item(el)

    def lands_in_field(self, cmd_id: str) -> bool:
        """The app says what this click lands on: a box to type in."""
        line = self.line(cmd_id)
        facts = ((line.seen or {}).get("facts") or {}) if line is not None else {}
        return is_text_field(str(facts.get("role") or ""))

    @staticmethod
    def service_secret(text: str) -> bool:
        from ..undo.service import is_secret

        return bool(text) and is_secret(text)

    def _limits(self, line: Line) -> None:
        """What this line would add to the task that the user did not name."""
        if self.direct:
            return  # the user gave this exact command
        cmd, seen, b = line.cmd, line.seen or {}, self.boundary
        found: list[tuple[str, str, str]] = []
        text = line.content
        if cmd.verb == "open" and not text.lower().startswith(("http://", "https://", "mailto:")):
            if text.startswith(("~/", "/")) and not text.rstrip("/").lower().endswith(".app"):
                if why := b.folder(text):
                    found.append(("folder", text, why))
            else:
                name = Path(text).name if "/" in text else text
                if name.casefold() not in self._start_apps and (why := b.app(name)):
                    found.append(("app", name, why))
        elif text:
            found += b.news(text)
            before = seen.get("before")
            if cmd.verb == "type" and isinstance(before, str) and before:
                # An address split over two lines is still that address.
                old = {v for _, v, _ in b.news(before)}
                found += [n for n in b.news(before + text) if n[1] not in old]
        if line.secret:  # say where it goes, not what it is
            to = "It sends something secret to {name}, which you didn't mention."
            found = [
                (k, v, said("ask.hidden_to", to, name=where(v)) if k in ("site", "sent") else HIDDEN_NAME)
                for k, v, _ in found
            ]
        app = (seen.get("target") or {}).get("app") or ""
        if not self._start_apps and app and app.casefold() not in OURS:
            self._start_apps = {app.casefold()}  # our own window hid it when the task started
        if cmd.verb != "open" and app and app.casefold() not in (*self._start_apps, *OURS) and (why := b.app(app)):
            found.append(("app", app, why))
        facts = seen.get("facts") or {}
        if cmd.verb in ("click", "double", "el_press") and _role(facts.get("role", "")) in PICKS:
            found += b.news(facts.get("label", ""))
        line.outside = list({v: (k, v, why) for k, v, why in found}.values())

    def _journal(self, line: Line) -> None:
        shot = line.klass == j.NO_EFFECT and line.cmd.verb == "press" and is_screenshot(line.cmd.args)
        if line.klass == j.NO_EFFECT and not shot:
            return
        if shot:  # nothing to undo, but it leaves a file: the receipt says so
            if self.journal is not None and self.key is not None:
                with suppress(Exception):
                    line.row = self.journal.prepare(self.key, "ui.screenshot", j.NO_EFFECT, {}, line.id).id
            return
        if self.journal is None or self.key is None:
            line.klass, line.why = stricter(line.klass, j.UNSURE), line.why or NOT_SAVED
            if line.klass == j.UNSURE:
                line.why = NOT_SAVED
            return
        cmd, seen = line.cmd, line.seen or {}
        target, facts = seen.get("target") or {}, self._facts(line)[1]
        hidden = bool(facts.get("password"))
        data: dict[str, Any] = {"app": target.get("app", ""), "role": facts.get("role", "")}
        data["label"] = "a password field" if hidden else facts.get("label") or target.get("label", "")
        undoable = line.klass == j.UNDOABLE
        kind = {"drag": "drag", "copy": "copy", "open": "open", "press": "key", "hold": "key"}.get(cmd.verb)
        if cmd.verb in ("type", "el_type"):
            kind = "type"
            if not hidden:
                data["typed"] = len(line.content)
        elif cmd.verb in ("press", "hold") and not hidden:  # each key is a letter of the password
            data["keys"] = "+".join(cmd.args.get("keys") or [str(cmd.args.get("key", ""))])
        elif cmd.verb == "open" and not data["app"]:
            data["app"] = HIDDEN if line.secret else line.content
        kind = kind or ("set" if undoable else "press")
        if undoable:
            before = seen["before"]
            restore = (
                "app"
                if cmd.verb == "open"
                else "toggle"
                if isinstance(before, bool)
                else "text"
                if kind == "type"
                or _role(facts.get("role", "")) in (TEXT_ROLES if kind == "key" else TEXT_ROLES - {"combobox"})
                else "choice"
            )
            data |= {"before": before, "target": target, "restore": restore}
            if kind == "type":
                data["text"] = line.content  # to recognise it after a crash
        try:
            row = self.journal.prepare(self.key, f"ui.{kind}", line.klass, data, line.id)
        except Exception as exc:  # noqa: BLE001 - nothing is saved, so nothing is undoable: ask
            log.error("undo journal: %s", type(exc).__name__)
            line.klass, line.why = stricter(line.klass, j.UNSURE), NOT_SAVED
            return
        line.row = row.id
        if row.klass != line.klass:
            line.klass, line.why = row.klass, SECRET

    def _print(self, line: Line) -> str:
        """What a yes covers: action, target, content and screen."""
        s, seen = self.s, line.seen or {}
        front = s.state.get("frontmost_app")
        if isinstance(front, str) and front.casefold() not in OURS:
            self._front = front  # our own window comes forward to ask
        frame = s.ring.newest()
        size = (frame.width, frame.height) if frame is not None else None
        target = seen.get("target") or (line.item or {}).get("element") or (line.item or {}).get("target")
        screen = [seen.get("before"), seen.get("facts"), size, None if seen.get("target") else self._front]
        return fingerprint([line.cmd.raw, line.item and line.item.get("mode")], target, line.content, screen)

    # -- the gate

    def line(self, cmd_id: str) -> Line | None:
        return self.now if self.on and self.now is not None and self.now.cmd_id == cmd_id else None

    def reasons(self, line: Line) -> list[str]:
        why = [sentence for _, _, sentence in line.outside] + [line.which] * bool(line.which)
        if self.maybe and line.klass != j.NO_EFFECT:
            why.append(self.maybe)
        if line.klass == j.FINAL or (line.klass == j.UNSURE and (line.strange or not self.direct)):
            why.append(line.why)
        return why

    def tighten(self, cmd_id: str, v: Verdict) -> Verdict:
        """Add what the class and the limits ask for. Never relaxes `v`."""
        line = self.line(cmd_id)
        if line is None or v.action == "deny" or not (why := self.reasons(line)):
            return v
        if v.action == "confirm" and v.reason:
            why.insert(0, v.reason)
        # `force`: also with confirmations off. That switch is about risk
        # scores; this is about what can't be put back.
        return Verdict("confirm", "; ".join(why), v.risk, v.decision_ms, v.backend, force=True)

    def fields(self, cmd, cmd_id: str) -> dict[str, Any]:
        """What the app shows of the exact action (confirm.request)."""
        line = self.line(cmd_id)
        if line is None:
            return {}
        content = HIDDEN if line.secret else line.content[:2000]
        type_, open_ = said("ask.type", "Type"), said("ask.open", "Open")
        action = {"type": type_, "el_type": type_, "open": open_}.get(cmd.verb) or describe_command(cmd)
        # A card may show only these, so the reasons are part of the action.
        parts = [part(x) for x in (action, *self.reasons(line))]
        action = ". ".join(p["text"] for p in parts)
        # An app offers a spoken yes for every class but this one.
        klass = j.FINAL if line.hand else line.klass
        return dict(action_class=klass, action=action, parts=parts, target=line.where, content=content)

    async def approve(self, cmd_id: str, by: str | None) -> bool:
        """The user said yes. False when this yes does not count."""
        line = self.line(cmd_id)
        if line is None:
            return True
        line.asked = True
        if not self.approvals.grant(line.id, line.print_, j.FINAL if line.hand else line.klass, by or "voice"):
            message = NO_VOICE if line.klass == j.FINAL else NO_VOICE_UNKNOWN
            await self.s.emit("error", code="needs_click", message=message)
            return False
        line.by = by or "voice"
        if line.which:  # this one is not asked about again in this task; the other one is
            self.told_which.add(line.which)
        for kind, value, _ in line.outside:
            if kind != "folder":  # a yes to show a folder is not one to change what is in it
                self.widen(kind, value)
        return True

    def widen(self, kind: str, value: str) -> None:
        """Only after the user's yes to exactly this."""
        self.boundary.widen(kind, str(Path(value).expanduser()) if kind == "folder" else value)

    # -- sending

    async def ready(self, cmd_id: str) -> str:
        """Right before it goes out: "" when it may, else why not."""
        line = self.line(cmd_id)
        if line is None:
            return ""
        if line.asked:
            # The user took a while. Look again: a yes is for what was there.
            if line.seen is not None:
                line.seen = await self.look(line.id, line.item)
            elif line.item is not None and line.klass != j.FINAL and (late := await self.look(line.id, line.item)):
                # Nobody knew what it was when it was asked. If it is final,
                # that yes was for less, and may have been spoken.
                if classify(line.cmd.verb, line.cmd.args, Facts(**(late["facts"] or {}))) == j.FINAL:
                    return "changed"
            if line.to and (which.recipients(self._table()) or line.to) != line.to:
                return "changed"  # someone else would get it now
            if not self.approvals.use(line.id, self._print(line)):
                return "changed"
        elif self.reasons(line):
            return "not_approved"  # nothing reaches here without a yes; if it does, it stops
        return ""

    def started(self, cmd_id: str) -> bool:
        """Write down that it may happen from now on. False: that could not
        be saved, so it must not be sent."""
        line = self.line(cmd_id)
        if line is None or line.row is None:
            return True
        extra = {"approved": True, "by": line.by} if line.asked else {}
        try:
            self.journal.mark(line.row, j.RUNNING, **extra)
        except Exception as exc:  # noqa: BLE001
            log.error("undo journal: %s", type(exc).__name__)
            return False
        line.state = j.RUNNING
        return True

    def settle(self, cmd_id: str, reply: Any, nothing: bool = False) -> str | None:
        """Save how it ended. `nothing`: a refusal that surely did nothing.
        Returns the saved state, None for a line without a row."""
        line = self.line(cmd_id)
        if line is None or line.row is None or line.state != j.RUNNING:
            return None
        state, found = j.UNKNOWN, {}
        error = ""
        if isinstance(reply, dict):
            error = str(reply.get("error") or "")
            state, found = self._result(line.row, reply)
            if state is None:
                state = j.DONE if reply.get("ok") is True else j.FAILED if nothing else j.UNKNOWN
        self._mark(line, state, found, error)
        if state == j.UNKNOWN and line.klass == j.NO_EFFECT:
            self._mark(line, j.KEPT)  # a screenshot: "unclear", and nothing to look at or ask about later
        elif state == j.UNKNOWN:
            self.late[line.row] = None
        return state

    def _result(self, row: str, reply: dict) -> tuple[str | None, dict]:
        """How it ended, and what to save with it: the new value and, for an
        app it opened, which process that is."""
        said = reply.get("undo")
        if not isinstance(said, dict) or said.get("id") != row:
            return None, {}
        if reply.get("ok") is True and said.get("outcome") == "failed":
            return j.UNKNOWN, {}  # it says two things
        state = {"done": j.DONE, "failed": j.FAILED}.get(said.get("outcome"), j.UNKNOWN)
        try:
            action = self.journal.get(row)
        except Exception as exc:  # noqa: BLE001 - it was sent: how it ended must still be said
            log.error("undo journal: %s", type(exc).__name__)
            return state, {}
        if action.klass != j.UNDOABLE:
            return state, {}
        found, after = {}, said.get("after")
        if isinstance(after, bool) or _text(after, MAX_VALUE):
            found["after"] = after
        if state == j.DONE and after is True and action.data.get("restore") == "app":
            if app := launched(action.data.get("target"), said.get("target")):
                found["target"] = app
        return state, found

    def _mark(self, line: Line, state: str, found: dict | None = None, error: str = "") -> None:
        data: dict[str, Any] = dict(found or {})
        if error.startswith((AX_FOCUS_FAILED, SECURE_FIELD)) and state == j.FAILED:
            data["again"] = True  # the brain asks and sends it as a new row
        try:
            self._save(lambda: self.journal.mark(line.row, state, **data))
            line.state = state
        except Exception as exc:  # noqa: BLE001 - it stays open: "unclear", settled later
            log.error("undo journal: %s", type(exc).__name__)

    def _save(self, write, then=None) -> bool:
        """Write down how something ended. While another process holds the
        history it is written a little later, off the loop: stop can't wait.
        `then`: a coroutine function to run after a late write. A write never
        overtakes a late one: the receipt has every row, and in order."""
        before = set(self._saving)
        if not before:
            try:
                write()
                return True
            except Exception as exc:
                if not is_busy(exc):
                    raise

        async def later() -> None:
            if before:
                await asyncio.wait(before)
            try:
                await asyncio.to_thread(write)
            except Exception as exc:  # noqa: BLE001 - it stays open: "unclear", settled later
                log.error("undo journal: %s", type(exc).__name__)
            if then is not None:
                await then()

        task = asyncio.create_task(later())
        for pending in (self._saving, self.service.saving):
            pending.add(task)
            task.add_done_callback(pending.discard)
        return False

    async def saved(self) -> bool:
        """Wait until every late row is written, also those of another app:
        an undo must not read or change a row while it changes. False: another
        process still holds the history."""
        if late := set(self.service.saving):
            await asyncio.wait(late, timeout=SAVED_S)
        return not self.service.saving

    def late_result(self, reply: dict) -> None:
        """A result that came after a stop or a time-out: the only change it
        makes is from "unknown" to what the app says happened."""
        said = reply.get("undo")
        row = said.get("id") if isinstance(said, dict) else None
        if not isinstance(row, str) or row not in self.late or self.journal is None:
            return
        state, found = self._result(row, reply)
        if state in (j.DONE, j.FAILED):
            del self.late[row]
            with suppress(Exception):
                self._save(lambda: self.journal.mark(row, state, **(found if state == j.DONE else {})))

    def finish(self) -> None:
        """The line is over. One that never went out changed nothing."""
        line, self.now = self.now, None
        self._tell(self.orig)
        if line is not None:
            self._tell(line.cmd)
            if line.row is not None and line.state == j.PREPARED:
                self._mark(line, j.FAILED)

    # -- putting it back

    def engine(self) -> UndoEngine:
        return UndoEngine(
            self.journal,
            {
                "ui": self,
                "file": FileActions(self.journal, []),
                "task": TaskHandler(),
                "reminder": reminders.ReminderHandler(self.s),
            },
            self.s.away.wait,
        )

    async def _restore(self, action: j.Action, expect: Any, value: Any) -> dict:
        d, rid = action.data, uuid.uuid4().hex
        reply = await self.s.request(
            "undo:" + rid, "undo.restore", RESTORE_S,
            id=rid, target=d["target"], kind=d["restore"], expect=expect, value=value,
        )  # fmt: skip
        return reply if isinstance(reply, dict) else {}

    async def undo(self, action: j.Action) -> None:
        """The engine's handler for screen changes."""
        d = action.data
        what = receipt.one_line(d.get("label") or d.get("app") or "It")
        if "after" not in d or "target" not in d:
            raise Conflict(
                said("why.no_value", "{name}: its new value isn't known, so it was left as it is.", name=what)
            )
        # A newer task worked there. Its value may even be the same one, and
        # quitting an app would throw the newer work away with its way back.
        ours = self.touches(action)
        if any(
            x.kind.startswith("ui.") and (x.klass, x.state) == (j.UNDOABLE, j.DONE)
            and any(overlap(a, b) for a in ours for b in self.touches(x))
            for x in self.journal.since(action)
        ):  # fmt: skip
            raise Conflict(
                said(
                    "why.newer",
                    "{name} has a newer change of mine, so it was left as it is. Undo that one first.",
                    name=what,
                )
            )
        # Also when both values are equal: then the app only looks. It may have
        # shown the change after it said there was none.
        reply = await self._restore(action, d["after"], d["before"])
        now = reply.get("now")
        match reply.get("outcome"):
            case "undone":
                return
            case "conflict":
                raise Conflict(said("why.changed", "{name} changed since.", name=what), d["after"], now)
            case "gone":
                raise Conflict(said("why.gone", "{name} isn't there any more.", name=what), d["after"], None)
            case "failed" if now is not None and now == d["after"]:
                raise Conflict(said("why.stuck", "{name} would not change back.", name=what), d["after"], now)
        raise RuntimeError("The app didn't say what happened.")

    def touches(self, action: j.Action) -> list[tuple]:
        """The control it changed; for an app opened, everything in that app."""
        t = action.data.get("target")
        if not isinstance(t, dict):
            return []  # not known: older changes stay
        app = ("ui", t.get("bundle") or t.get("app") or "")
        if action.data.get("restore") == "app":
            return [app]
        return [(*app, t.get("window", ""), t.get("path", ""), t.get("identifier", ""), t.get("label", ""))]

    async def check(self, action: j.Action) -> str | tuple[str, dict]:
        """What is really there, after a crash or a silence. Asks the app to
        put the old value where the old value must already be, so it can
        change nothing."""
        d = action.data
        if "target" not in d or "before" not in d:
            return j.UNKNOWN
        if d.get("restore") == "app":
            if d["target"].get("pid") is None:
                return j.UNKNOWN  # nobody knows which copy it opened
            reply = await self._restore(action, True, True)
            if reply.get("outcome") == "undone":
                return j.DONE  # that very process still runs
            return j.FAILED if reply.get("outcome") == "gone" and reply.get("now") is False else j.UNKNOWN
        if d.get("restore") not in ("text", "toggle", "choice"):
            return j.UNKNOWN
        reply = await self._restore(action, d["before"], d["before"])
        now = reply.get("now")
        if reply.get("outcome") == "undone":
            return j.FAILED  # the old value is there: it did not happen, or it was put back
        if reply.get("outcome") != "conflict" or not isinstance(now, (str, bool)):
            return j.UNKNOWN
        if "after" in d:
            return j.DONE if now == d["after"] else j.UNKNOWN
        text = d.get("text")
        ours = (
            isinstance(now, bool)
            if d["restore"] == "toggle"
            else bool(text) and isinstance(now, str) and (now == text or now.replace(text, "", 1) == d["before"])
        )
        return (j.DONE, {"after": now}) if ours else j.UNKNOWN

    async def run(self, scope: str, task: str | None = None) -> str:
        """undo.request: stop what runs, undo, report. Uses no AI. Returns
        the sentence for the user."""
        s, report, busy = self.s, None, False
        if self.journal is not None:
            await s.label("Working")
            try:
                async with self.service.turn:
                    with acting():
                        if await self.saved():
                            engine = self.engine()
                            report = await (engine.undo_last(task) if scope == "last" else engine.undo_task(task))
                        else:
                            busy = True
            except AgentActing as exc:
                await s.emit("error", code="busy_agent", message=str(exc))
            finally:
                await s.label("Listening")
        if report is None:
            if busy:
                await s.emit("error", code="undo", message=HELD)
            await s.emit("undo.report", task=task or "none", undone=0, stopped=busy, rows=[])
            if busy:
                return HELD
            return "There is nothing of mine to undo."
        rows = [r.as_dict() for r in report.rows]
        self._answered(report.task)
        await s.emit("undo.report", task=report.task, undone=report.undone, stopped=report.stopped, rows=rows)
        await self.show(report.task)
        return self.said(report)

    @staticmethod
    def said(report) -> str:
        n = report.undone
        text = f"Undid {n} change{'' if n == 1 else 's'}. " if n else ""
        left = [r for r in report.rows if r.outcome != j.UNDONE]
        final = sum(r.outcome == NOT_POSSIBLE for r in left)
        if len(left) == 1:
            text += left[0].reason or "One change could not be put back."
        elif left:
            text += f"{len(left)} were left as they are" + (f", {final} because they can't be undone" if final else "")
            text += f". The newest: {left[0].reason}" if left[0].reason else "."
        return text.strip() or "There is nothing left to undo there."

    async def preview(self) -> None:
        """undo.preview, the undo shortcut: what the last task changed, and
        nothing else. A newer change that is final is shown as that, never
        replaced by an older task that can be undone."""
        action = self.journal.last_change() or self.journal.last_undoable() if self.journal is not None else None
        if action is None:
            await self.s.emit("error", code="undo", message="There is nothing to undo.")
        else:
            await self.show(action.task)

    async def said_no(self, scope: str, task: str | None = None, spoken: bool = False) -> bool:
        """Say what an undo would undo, and ask; True unless the user agrees.
        Asked when it was spoken, because speech to text also writes "undo the
        last task" for other sentences, and long after the last change, when
        it probably means something else. Not asked otherwise. A voice can't
        agree to a spoken one: it is what may have been misheard."""
        find = self.journal and (self.journal.last_undoable if scope == "task" else self.journal.last_change)
        action = find() if find else None
        if action is not None and task is not None and action.task != task:
            left = [a for a in self.journal.task(task) if a.klass == j.UNDOABLE and a.state == j.DONE]
            action = left[-1] if left else None
        if action is None or action.klass != j.UNDOABLE:
            return False  # nothing it could undo
        old = time.time() - action.created >= OLD_S
        if not (spoken or old):
            return False
        key = uuid.uuid4().hex
        when = time.strftime(" from %d %b, %H:%M", time.localtime(action.created)) if old else ""
        n = receipt.build(self.journal, action.task).can_undo if scope == "task" else 1
        what = "this" if n == 1 else f"{n} changes"
        newest = "" if n == 1 else "The newest: "
        parts = [said("ask.undo.one", "Undo this")]
        if n != 1:
            parts = [said("ask.undo.many", "Undo {n} changes, starting with the newest", n=n)]
        if when:
            parts.append(said("ask.undo.from", "It is from {when}", when=when.removeprefix(" from ")))
        parts = [part(t) for t in (*parts, receipt.describe(action))]
        yes = await self.s.request(
            key,
            "confirm.request",
            60,
            confirm_id=key,
            cmd_id=None,
            parts=parts,  # English shows the summary
            summary=receipt.one_line(f"Undo {what}{when}? {newest}{receipt.describe(action)}", 400),
            countdown_s=60,
            action_class=j.UNDOABLE,
        )
        by = self.confirm_by.pop(key, None)
        return yes is not True or (spoken and by not in HANDS)

    def newest_is_in(self, app: str) -> bool:
        action = self.journal.last_undoable() if self.journal is not None else None
        return action is not None and bool(app) and str(action.data.get("app", "")).casefold() == app.casefold()

    async def demo(self) -> None:
        """demo.start: each step as a sentence, then the receipt and the undo."""
        from ..undo.demo import SAMPLES, demo, moved_words, undone_words

        s = self.s
        if self.journal is None:
            raise RuntimeError("the undo history can't be saved")
        task = None

        async def tell(text: str) -> None:
            how = say(text)
            await s.emit("say", text=str(text), **({"say": how} if how else {}))

        async for step, detail in demo(self.journal):
            match step:
                case "made":
                    await tell(said("demo.made", "Here is a sample folder with {n} mixed files.", n=len(SAMPLES)))
                case "plan":
                    await tell(detail)
                case "moved":
                    await tell(moved_words(detail, then_undo=True))
                case "receipt":
                    task = detail.task
                case "undone":
                    n, stopped = detail["undone"], not detail["exact"]
                    await s.emit("undo.report", task=task or "none", undone=n, stopped=stopped, rows=[])
                    await self.show(task)
                    await tell(undone_words(detail))

    def keep(self, task: str) -> None:
        self._answered(task)
        if self.journal is not None:
            self.engine().keep(task)
