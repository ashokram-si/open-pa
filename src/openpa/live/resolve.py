"""Resolve a spoken target ("the search field", "the second result") to a point.

Order, cheapest first:
1. the accessibility tree from the client (zero model cost, a few ms);
2. a grounding model on the newest frame (configurable: Gemini computer use,
   any vision model through a provider spec, or a local MLX/LM Studio server
   through `openai-compatible:` / `lmstudio:`).

The live model never sends raw coordinates it is unsure of: it names the
target and this module finds it.
"""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from ..capture.ring import FrameRing
from ..commands import Command, parse_line
from ..elements import ElementStore, ElementTable
from ..providers.base import Message
from ..types import Frame

TEXT_ROLES = {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox", "AXSecureTextField"}
BUTTON_ROLES = {
    "AXButton",
    "AXMenuButton",
    "AXPopUpButton",
    "AXLink",
    "AXCheckBox",
    "AXRadioButton",
    "AXTab",
    "AXMenuItem",
}
ROLE_WORDS: dict[str, set[str]] = {
    "field": TEXT_ROLES,
    "box": TEXT_ROLES,
    "input": TEXT_ROLES,
    "textbox": TEXT_ROLES,
    "searchbox": TEXT_ROLES,
    "bar": TEXT_ROLES,
    "button": BUTTON_ROLES,
    "password": {"AXSecureTextField"},
    "link": {"AXLink"},
    "checkbox": {"AXCheckBox"},
    "tab": {"AXTab", "AXRadioButton"},
    "menu": {"AXMenuItem", "AXMenuButton", "AXPopUpButton", "AXMenuBarItem"},
}
# The Windows client answers ax.query with plain role names; macOS sends AX
# names. Both are scored alike.
PLAIN_ROLES = {
    "button": "AXButton",
    "field": "AXTextField",
    "password": "AXSecureTextField",
    "link": "AXLink",
    "tab": "AXTab",
    "menuitem": "AXMenuItem",
    "cell": "AXCell",
    "row": "AXRow",
    "checkbox": "AXCheckBox",
    "radio": "AXRadioButton",
    "combobox": "AXComboBox",
    "text": "AXStaticText",
    "image": "AXImage",
}
# Words that say where a control is. They choose between controls the other
# words cannot tell apart; alone, or in a control's own name, they are its name.
PLACES = {
    "left": (-1, 0),
    "right": (1, 0),
    "sidebar": (-1, 0),
    "top": (0, -1),
    "upper": (0, -1),
    "header": (0, -1),
    "toolbar": (0, -1),
    "bottom": (0, 1),
    "lower": (0, 1),
    "footer": (0, 1),
}
ORDINALS = {
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
    "sixth": 6,
    "6th": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
    "last": -1,
}
STOP = {
    "the",
    "a",
    "an",
    "on",
    "in",
    "of",
    "to",
    "at",
    "for",
    "please",
    "that",
    "this",
    "it",
    "one",
    "item",
    "element",
    "named",
    "called",
    "labeled",
    "with",
    "list",
    "page",
    "screen",
    "window",
    "click",
    "open",
    "press",
    "tap",
}
INTERACTIVE = (
    TEXT_ROLES | BUTTON_ROLES | {"AXCell", "AXRow", "AXMenuBarItem", "AXDisclosureTriangle", "AXImage", "AXStaticText"}
)


def words(text: str) -> list[str]:
    """Lower-case words of any script, without a plural s. A word in STOP is
    kept whole, so it is still dropped there ("this" is not "thi")."""
    out = []
    for w in re.findall(r"[^\W_]+", text.lower()):
        plural = w not in STOP and len(w) > 3 and w.endswith("s") and not w.endswith("ss")
        out.append(w[:-1] if plural else w)
    return out


@dataclass
class Found:
    x: int
    y: int
    label: str
    via: str  # "ax" | "grounder:<name>"
    ms: float
    score: float = 1.0
    role: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"x": self.x, "y": self.y, "label": self.label, "via": self.via, "ms": round(self.ms, 1)}


@dataclass(frozen=True)
class Ambiguous:
    """Several controls fit the words equally well: only the user can say which."""

    target: str
    labels: tuple[str, ...]

    @property
    def message(self) -> str:
        return (
            f"more than one control fits {self.target!r}: {', '.join(self.labels)}. "
            "Ask the user which one, or say where it is (top, bottom, left, right, first, second). Never guess"
        )


def ax_role(c: dict) -> str:
    role = c.get("role", "")
    return PLAIN_ROLES.get(role, role)


def name_words(c: dict) -> set[str]:
    return set(words(" ".join(str(c.get(k) or "") for k in ("title", "label", "placeholder", "id"))))


def _hit(word: str, name: set[str], value: set[str]) -> float:
    """How well one word of the target fits. The control's own name counts
    more than its value (an address bar holds the title of the page), a whole
    word more than its beginning, and "mouse" is never "Mou"."""
    for found, whole, begins in ((name, 1.0, 0.85), (value, 0.75, 0.6)):
        if word in found:
            return whole
        if len(word) > 2 and any(x.startswith(word) for x in found):
            return begins
    return 0.0


def describe(c: dict) -> str:
    name = next((c[k] for k in ("title", "label", "placeholder", "id") if c.get(k)), "")
    return f"{c.get('role', '')} '{name}'".strip()


def score_candidate(target_words: list[str], roles: set[str] | None, c: dict) -> float:
    if not target_words:
        s = 0.6 if roles else 0.0
    else:
        name, value = name_words(c), set(words(str(c.get("value") or "")))
        s = sum(_hit(w, name, value) for w in target_words) / len(target_words)
    role = ax_role(c)
    if roles:
        s = s + 0.3 if role in roles else s * 0.5
    if role == "AXStaticText":
        s *= 0.8
    elif role not in INTERACTIVE:
        s *= 0.6
    if c.get("w", 1) <= 0 or c.get("h", 1) <= 0:
        s = 0.0
    return min(s, 1.0)


def _same_place(a: dict, b: dict) -> bool:
    """One control listed twice (a button and the text inside it)."""

    def inside(o: dict, i: dict) -> bool:
        x, y = i["x"] + i["w"] / 2, i["y"] + i["h"] / 2
        return o["x"] <= x <= o["x"] + o["w"] and o["y"] <= y <= o["y"] + o["h"]

    return inside(a, b) and inside(b, a)


def match_or_ask(target: str, candidates: list[dict]) -> tuple[dict, float] | Ambiguous | None:
    """`match_ax`, but Ambiguous where it could only guess."""
    equal: list[dict] = []
    m = match_ax(target, candidates, equal=equal)
    if m is None:
        return None
    others = [c for c in equal if c is not m[0] and not _same_place(c, m[0])]
    if not others:
        return m
    shown = sorted([m[0], *others], key=lambda c: (c["y"], c["x"]))[:5]
    return Ambiguous(target, tuple(f"{describe(c)} at {int(c['x'])},{int(c['y'])}" for c in shown))


def match_ax(
    target: str, candidates: list[dict], threshold: float = 0.5, *, equal: list[dict] | None = None
) -> tuple[dict, float] | None:
    """Best AX candidate for a description, with ordinals ("second result").
    `equal` collects every candidate the target's words cannot tell from it."""
    toks = words(target)
    ordinal = next((ORDINALS[t] for t in toks if t in ORDINALS), None)
    roles: set[str] | None = None
    for t in toks:
        if t in ROLE_WORDS:
            roles = (roles or set()) | ROLE_WORDS[t]
    said = [t for t in toks if t not in STOP and t not in ORDINALS and t not in ROLE_WORDS]
    content = [t for t in said if t not in PLACES] or said
    places = [t for t in said if t in PLACES and t not in content]

    def score(ws: list[str]) -> list[tuple[float, dict]]:
        return [(s, c) for c in candidates if (s := score_candidate(ws, roles, c)) > 0]

    scored = score(content)
    if places and max((s for s, _ in scored), default=0) < threshold:
        content, places = said, []  # the place was part of a name
        scored = score(content)
    if not scored:
        return None
    best = max(s for s, _ in scored)
    if best < threshold:
        return None
    if ordinal is None:
        # Equal matches: what sits in an open menu, popover, sheet or dialog
        # wins (it is on top; the one behind may be covered), then the name
        # with the fewest other words, then the place the user named.
        def rank(sc: tuple[float, dict]) -> tuple:
            s, c = sc
            name = name_words(c)
            own = [p for p in places if p in name]  # "Move Left" next to "Move Right"
            exact = sum(w in name for w in [*content, *own]) / max(len(name), len(content), 1)
            x = sum(PLACES[p][0] for p in places if p not in own) * c.get("x", 0)
            y = sum(PLACES[p][1] for p in places if p not in own) * c.get("y", 0)
            return round(s, 4), bool(c.get("layer")), len(own), round(exact, 4), x + y

        s, c = max(scored, key=lambda sc: (*rank(sc), -sc[1].get("y", 0)))
        if equal is not None:
            equal += [o for t, o in scored if rank((t, o)) == rank((s, c))]
        return c, s
    # Ordinals: among good matches, keep the most common role (rows of
    # results rather than the heading that also says "results"), then count
    # in reading order.
    group = [(s, c) for s, c in scored if s >= best - 0.15]
    counts: dict[str, int] = {}
    for _, c in group:
        counts[ax_role(c)] = counts.get(ax_role(c), 0) + 1
    role = max(counts, key=lambda r: (counts[r], r in INTERACTIVE and r != "AXStaticText"))
    group = sorted((c for _, c in group if ax_role(c) == role), key=lambda c: (round(c.get("y", 0) / 8), c.get("x", 0)))
    if not group:
        return None
    i = len(group) - 1 if ordinal == -1 else ordinal - 1
    if i >= len(group):
        return None
    return group[i], best


class ProviderGrounder:
    """Ask a vision model for one `click X Y` line on the newest frame.

    Works with `gemini-computer-use:<model>` (native computer-use actions on
    a 0-999 grid, mapped back to frame pixels by the adapter), any provider
    that takes images, and local servers (MLX via `mlx_vlm.server` or LM
    Studio) through `openai-compatible:` / `lmstudio:` specs.
    """

    def __init__(self, spec: str, config):
        from ..providers import get_provider

        self.spec = spec
        self.provider = get_provider(spec, config)
        self.name = spec
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    async def locate(self, target: str, frame: Frame) -> tuple[int, int] | None:
        from ..commands import GRID, NORM1000, coordinate_space, grid_to_frame

        grid = coordinate_space(self.provider) == NORM1000  # e.g. Gemini models point on a 0-1000 grid
        units = (
            f"on a 0-{GRID} grid (0 0 top-left, {GRID} {GRID} bottom-right)"
            if grid
            else f"in screenshot pixels (the screenshot is {frame.width}x{frame.height})"
        )
        prompt = (
            f"Click the center of: {target}.\n"
            f'Reply with exactly one line `click X Y` {units}, or `say "not found"` if it is not visible.'
        )
        msgs = [
            Message("system", "You are a GUI grounding model. Output one command line only."),
            Message("user", prompt),
        ]
        text = ""
        self.calls += 1
        async for chunk in self.provider.stream(msgs, images=[frame], max_tokens=200):
            text += chunk
        t = getattr(self.provider, "timing", None)
        self.input_tokens += getattr(t, "input_tokens", 0) or 0
        self.output_tokens += getattr(t, "output_tokens", 0) or 0
        # Only one plain click names the target. The point of a scroll can be
        # the middle of the screen with the target nowhere in sight.
        lines = text.strip().splitlines()
        if len(lines) != 1:
            return None
        width, height = (GRID + 1, GRID + 1) if grid else (frame.width, frame.height)
        p = parse_line(lines[0], width=width, height=height)
        if not isinstance(p, Command) or p.verb != "click" or p.args["button"] != "left" or p.args["count"] != 1:
            return None
        if grid:
            p = grid_to_frame(p, frame.width, frame.height)
        return int(p.args["x"]), int(p.args["y"])


AxQuery = Callable[[], Awaitable[list[dict] | None]]
AX_POLL_S = 0.25


class Resolver:
    """Tiers: AX fuzzy match (free, ms) -> a choice question over the numbered
    AX table (Decisions API, text only) -> pixel grounder on the frame."""

    def __init__(
        self,
        ax_query: AxQuery | None,
        grounder: ProviderGrounder | None,
        frame: Callable[[], Frame | None],
        chooser=None,
        max_choices: int = 40,
        *,
        elements: ElementStore | None = None,
        ring: FrameRing | None = None,
    ):
        self.ax_query = ax_query
        self.elements = elements
        self.ring = ring  # a changed frame wakes a pending AX retry
        self.grounder = grounder
        self.frame = frame
        self.chooser = chooser  # a Decider; None disables the choice tier
        self.max_choices = max_choices
        self.stats = {"ax": 0, "ax_choice": 0, "grounder": 0, "miss": 0, "ambiguous": 0}

    def _found(self, c: dict, via: str, t0: float, score: float) -> Found:
        return Found(
            int(c["x"] + c["w"] / 2),
            int(c["y"] + c["h"] / 2),
            describe(c),
            via,
            (time.perf_counter() - t0) * 1000,
            score,
            c.get("role", ""),
        )

    async def _choose(self, target: str, cands: list[dict]) -> dict | None:
        from ..decide.base import Question

        usable = [c for c in cands if c.get("w", 0) > 0 and c.get("h", 0) > 0][: self.max_choices]
        if not usable:
            return None
        # Reading order, numbered, so "second" and "below X" are answerable.
        usable.sort(key=lambda c: (round(c.get("y", 0) / 8), c.get("x", 0)))
        options = [
            f"{i + 1}. {describe(c)}" + (f" = {c['value'][:40]!r}" if c.get("value") else "")
            for i, c in enumerate(usable)
        ]
        options.append("none of these")
        q = Question(
            name="target",
            kind="choice",
            instructions=f"Elements of the app on screen, in reading order (top to bottom). Which one does the user mean by: {target!r}?",
            options=options,
        )
        try:
            async with asyncio.timeout(6):
                answers = await self.chooser.decide([q])
        except Exception:
            return None
        a = answers[0] if answers else None
        if a is None or not a.choice or a.choice == "none of these":
            return None
        p = (a.probabilities or {}).get(a.choice, a.confidence if a.confidence is not None else 1.0)
        if p is not None and p < 0.4:
            return None
        return usable[options.index(a.choice)] if a.choice in options else None

    async def _matching_table(self, target: str, previous: ElementTable | None) -> None:
        while True:
            previous = await self.elements.next_table(previous)
            if match_ax(target, list(previous.elements.values())):
                return

    async def _wait_for_retry(self, target: str, previous: ElementTable | None, delay: float, seq: int) -> None:
        """Wait up to `delay` for a reason to query AX again: a pushed table
        that matches (never act on its coordinates) or a changed screen frame
        after `seq` (public #71: the control usually appears with the frame,
        so the retry runs then instead of at the end of a fixed delay)."""
        waits = []
        if self.elements is not None:
            waits.append(self._matching_table(target, previous))
        if self.ring is not None:
            waits.append(self.ring.wait_for(lambda f: f.seq > seq and f.changed, timeout=delay))
        if not waits:
            await asyncio.sleep(delay)
            return
        tasks = [asyncio.ensure_future(w) for w in waits]
        try:
            # The table can be truncated or the client may not push one: the delay still bounds the wait.
            await asyncio.wait(tasks, timeout=delay, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def find(self, target: str, *, wait_s: float = 1.5) -> Found | Ambiguous | None:
        """AX first (retrying briefly: the element may be about to appear),
        then the grounder. Ambiguous when only the user can say which one."""
        t0 = time.perf_counter()
        deadline = t0 + wait_s
        cands: list[dict] | None = None
        while self.ax_query is not None:
            # A table can arrive while the client is answering ax.query.
            previous = self.elements.latest if self.elements is not None else None
            seq = self.ring.seq if self.ring is not None else 0  # a frame during the query wakes the retry
            cands = await self.ax_query()
            if cands is None:  # client cannot answer AX queries
                break
            m = match_or_ask(target, cands)
            if isinstance(m, Ambiguous):
                self.stats["ambiguous"] += 1
                return m
            if m:
                c, s = m
                self.stats["ax"] += 1
                return self._found(c, "ax", t0, s)
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                break
            await self._wait_for_retry(target, previous, min(AX_POLL_S, remaining), seq)
        if cands and self.chooser is not None:
            c = await self._choose(target, cands)
            if c is not None:
                self.stats["ax_choice"] += 1
                return self._found(c, "ax+choice", t0, 0.8)
        frame = self.frame()
        if self.grounder is not None and frame is not None:
            try:
                async with asyncio.timeout(15):
                    pt = await self.grounder.locate(target, frame)
            except Exception:
                pt = None
            if pt:
                self.stats["grounder"] += 1
                return Found(
                    pt[0], pt[1], target, f"grounder:{self.grounder.name}", (time.perf_counter() - t0) * 1000, 0.7
                )
        self.stats["miss"] += 1
        return None
