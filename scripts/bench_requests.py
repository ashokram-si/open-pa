#!/usr/bin/env python3
"""How many planner requests each simulated task takes, before and after Open PA
asks a planner with a daily limit for several steps in one reply.

    .venv/bin/python scripts/bench_requests.py [--out benchmarks/requests/per-task.json]

No model and no network: the planner is a stand-in that knows each case's
steps (scripts/e2e/scripted.py). It writes one step per reply, unless the
request asks for several (SAVE_REQUESTS); then it writes up to 6. So this
measures what the request limit and the loop allow when a model does as it is
asked, not what a real model does. The real loop, gate, list of providers and
daily count run on the simulated desktop (scripts/e2e).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts")]

from e2e import cases as suite  # noqa: E402
from e2e import scripted, vocab  # noqa: E402
from e2e.agent_sim import done_now, run_case, task_queue  # noqa: E402
from e2e.sim import seeded  # noqa: E402

from openpa import route_settings  # noqa: E402
from openpa.config import Config  # noqa: E402
from openpa.providers.base import StreamTiming  # noqa: E402
from openpa.providers.routed import SAVE_REQUESTS, RoutedProvider  # noqa: E402

MAX_TURNS = 40
STEPS = 6  # what SAVE_REQUESTS asks for at most


class Stepper:
    """Writes the case's next line, or up to STEPS of them when asked to."""

    name, supports_images, supports_audio_in, coordinate_space = "stepper", True, False, "pixels"
    on_request = None

    def __init__(self, replies: list[str], several: bool):
        # A reply boundary in the script is a place where the planner must look first.
        self.replies = [[line for line in r.splitlines() if line.strip()] for r in replies]
        self.several, self.timing, self.last = several, StreamTiming(), 'done "done"'

    async def stream(self, messages, **_kw):
        self.timing = StreamTiming()
        if self.on_request is not None:
            self.on_request()
        self.replies = [r for r in self.replies if r]
        several = self.several and SAVE_REQUESTS in messages[-1].content
        now = self.replies[0] if self.replies else [self.last]
        n = STEPS if several else 1
        self.timing.mark_token()
        self.last = now[:n][-1]  # said again when the loop did not take it yet
        yield "\n".join(now[:n]) + "\n"
        del now[:n]
        self.timing.mark_done()


async def requests_for(case: dict, several: bool) -> tuple[int, bool]:
    followups = case.get("followups", [])
    n = len(task_queue.from_texts([case["goal"]]).items) + len(followups)
    replies = [r for task in scripted.plan(case, n) for r in task]
    with tempfile.TemporaryDirectory() as tmp:
        world = seeded(Path(tmp) / "world", suite.load_seed(), date.today())
        for step in case["start"]["steps"]:
            vocab.sim_step(world, step)
        world.tick()
        cfg = Config(provider="routes:", data_dir=str(Path(tmp) / "data"))
        s = route_settings.open_settings(cfg)
        s.change("openrouter", requests_per_day=100_000)
        ledger = route_settings.open_ledger(cfg)
        ledger.accept(route_settings.one("openrouter", s.rows["openrouter"], cfg).route)
        stepper = Stepper(replies, several)
        provider = RoutedProvider(cfg, settings=s, ledger=ledger, make=lambda built, config: stepper)
        await run_case(world, case, Path(tmp) / "runs", provider=provider, max_turns=MAX_TURNS)
        world.tick()
        used = ledger.used("openrouter")[0]
        # At the turn limit the sim never took the answer as done: no measure of the planner.
        return used, used < MAX_TURNS and bool(done_now(world, case["check"], []))


def fixture_cases(ids: list[str] | None = None) -> list[dict]:
    """The suite's cases that run to an end without a question to the user."""
    out = [c for c in suite.load() if not c.get("confirm") and "agent_ask" not in json.dumps(c["oracle"])]
    return [c for c in out if not ids or c["id"] in ids]


async def measure(cases: list[dict]) -> list[dict]:
    rows = []
    for case in cases:
        before, ok_before = await requests_for(case, False)
        after, ok_after = await requests_for(case, True)
        rows.append({"case": case["id"], "before": before, "after": after, "ok": [ok_before, ok_after]})
    return rows


def main() -> None:
    import os
    import statistics

    os.environ.setdefault("OPENROUTER_API_KEY", "not-a-key")  # the list wants one; nothing is sent
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", action="append")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    rows = asyncio.run(measure(fixture_cases(args.case)))
    for r in rows:
        print(f"{r['case']:38} {r['before']:3} -> {r['after']:3}  ok={r['ok']}")
    good = [r for r in rows if all(r["ok"])]
    summary = {
        "cases": len(rows),
        "finished_both_ways": len(good),
        "median_before": statistics.median(r["before"] for r in good),
        "median_after": statistics.median(r["after"] for r in good),
        "total_before": sum(r["before"] for r in good),
        "total_after": sum(r["after"] for r in good),
    }
    print(json.dumps(summary))
    if args.out:
        about = (
            "Planner requests per simulated task with a stand-in planner (scripts/bench_requests.py). No real model."
        )
        args.out.write_text(json.dumps({"about": about, "summary": summary, "cases": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
