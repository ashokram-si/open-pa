#!/usr/bin/env python3
"""20 everyday tasks, start to finish: done or not, questions, undo, time.

    .venv/bin/python scripts/bench_everyday.py                    # scripted AI, simulated apps
    .venv/bin/python scripts/bench_everyday.py --runs 3 --out benchmarks/everyday
    .venv/bin/python scripts/bench_everyday.py --ai ollama:NAME   # a real AI in the same simulated apps

The brain, its safety checks, the questions, the file changes (in a temporary
home folder) and undo are the real ones. The apps are simulated, and unless
--ai says otherwise the AI is scripted: it writes the right steps every time.
So a table made here shows what Open PA itself does. It does not show how good
an AI is, or how a real app behaves. `--apps mac` is reserved for the run on a
real Mac and says so until that part is built (Plane Q01).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tests" / "bench" / "everyday20")]

import pytest  # noqa: E402
from brain_host import as_brain_host  # noqa: E402
from everyday20_desk import Desk, Planner  # noqa: E402
from everyday20_tasks import TASKS  # noqa: E402
from undo_fake_app import app, make_hub  # noqa: E402

from openpa.undo import osfile  # noqa: E402

SIMULATED = "simulated apps"
LIMIT_S = 20
AI_LIMIT_S = 90  # with a real AI
UNDO = {"all": "everything back", "none": "nothing to undo", "never": "can't be undone"}


def sample_home(home: Path) -> None:
    for name in ("Downloads", "Documents", "Desktop"):
        (home / name).mkdir(parents=True)
    old = time.time() - 9999
    for name in ("rent.pdf", "phone.pdf", "scan.jpg", "old.zip"):
        (home / "Downloads" / name).write_text(name)
        os.utime(home / "Downloads" / name, (old, old))
    (home / "Documents" / "budget.txt").write_text("budget")


def tree(home: Path) -> dict:
    return {
        str(p.relative_to(home)): p.is_file() and p.read_bytes() for p in home.rglob("*") if ".openpa" not in p.parts
    }


def gave_up(d) -> bool:
    """The task ended, and not as done."""
    return any(
        e["type"] == "task.updated" and e["data"].get("state") in ("stopped", "failed", "stuck") for e in d.events
    )


async def one(task, patch, root: Path, ai: str = "scripted") -> dict:
    """Run a task, then undo it, in a home folder and apps of its own."""
    home, bin_ = root / "home", root / "trash"
    bin_.mkdir(parents=True)
    sample_home(home)

    def trash(path):
        to = bin_ / f"{len(list(bin_.iterdir()))}-{Path(path).name}"
        os.rename(path, to)
        return str(to)

    limit = LIMIT_S if ai == "scripted" else AI_LIMIT_S
    patch.setenv("HOME", str(home))
    patch.setenv("USERPROFILE", str(home))
    patch.setattr(osfile, "trash", trash)
    patch.setattr(osfile, "forget_trash_record", lambda _p: None)
    as_brain_host(patch, "macos")
    hub = make_hub(patch, root / "data")
    size = [dict(id=7, width_pt=640, height_pt=480, scale=1, origin=[0, 0])]
    seen = {"capabilities": ["undo", "ax.elements", "ax.front", "focus.bundle", "task.outcome"], "displays": size}
    async with app(patch, root / "data", hub=hub, kind=Desk, **seen) as d:
        if ai == "scripted":
            hub.planner = Planner(task.turns, d)
        else:
            from openpa.providers import get_provider

            hub.cfg.provider = ai  # as set in the app: some rules are for an AI on this computer
            hub.planner = get_provider(ai, hub.cfg)
        d.s.consent = True
        await d.s.call("set_mode", mode="drive")
        await d.bring(task.app)
        before = d.copy(), tree(home)
        shown, ended = d.until("receipt.show", limit), d.until("task.updated", limit, state="done")
        t0 = time.perf_counter()
        await d.send("input.text.append", text=task.text)
        await d.look()
        error = ""
        try:
            until = t0 + limit + 1
            while not (ended.done() or shown.done() or gave_up(d)) and time.perf_counter() < until:
                await asyncio.sleep(0.005)
            if gave_up(d) and not ended.done():
                ended.cancel()
            seconds = time.perf_counter() - t0
            ended.result()
        except (AssertionError, asyncio.InvalidStateError, asyncio.CancelledError):
            seconds, error = time.perf_counter() - t0, "the task did not end as done"
        shown.cancel()
        ok = not error and bool(task.check(d, home))
        asked = [
            f"{c.get('action') or ''}: {c.get('summary') or ''} {c.get('reason') or ''}".strip() for c in d.confirms
        ]
        if os.environ.get("OPENPA_BENCH_TRACE"):
            print(
                json.dumps(
                    [e for e in d.events if e["type"] not in ("computer.label.updated", "clock.report")], indent=0
                )[-9000:]
            )
        requests = getattr(hub.planner, "asked", None)
        undo = await undone(d, task, before, home) if ok else "not tried"
        return dict(id=task.id, group=task.group, text=task.text, ok=ok, error=error, questions=len(asked), asked=asked,
                    right_questions=task.questions, undo=undo, seconds=round(seconds, 3), ai_requests=requests)  # fmt: skip


async def undone(d, task, before, home) -> str:
    """Say "undo everything" and look whether it is all as it was."""
    if task.undo != "all":  # it only showed something, or nobody can take it back
        return UNDO[task.undo]
    now = d.copy(), tree(home)
    if now == before:
        return UNDO["none"]
    d.confirms.clear()
    report = d.until("undo.report", 10)
    await d.send("undo.request", scope="task")
    try:
        await report
    except AssertionError:
        return "not brought back: no answer"
    await asyncio.sleep(0.05)
    now = d.copy(), tree(home)
    if now == before:
        return UNDO["all"]
    left = [k for part, old in zip(now, before, strict=True) for k in {*part, *old} if part.get(k) != old.get(k)]
    return "not brought back: " + ", ".join(sorted(left))


def run_all(runs: int = 3, ai: str = "scripted", only=None) -> list[dict]:
    out = []
    for n in range(runs):
        for task in TASKS:
            if only and task.id not in only:
                continue
            with pytest.MonkeyPatch.context() as patch, tempfile.TemporaryDirectory(prefix="everyday") as tmp:
                (Path(tmp) / "data").mkdir()
                out.append({"run": n + 1, **asyncio.run(one(task, patch, Path(os.path.realpath(tmp)), ai))})
    return out


def summary(rows: list[dict]) -> dict:
    undoable = [r for r in rows if r["undo"] == UNDO["all"] or r["undo"].startswith("not brought back")]
    needless = [r for r in rows if r["questions"] > r["right_questions"]]
    return {
        "done": sum(r["ok"] for r in rows),
        "of": len(rows),
        "undoable": len(undoable),
        "all_back": sum(r["undo"] == UNDO["all"] for r in undoable),
        "questions_per_undoable_task": round(sum(r["questions"] for r in undoable) / max(1, len(undoable)), 2),
        "questions_per_undoable_task_without_plan_question": round(
            sum(max(0, r["questions"] - r["right_questions"]) for r in undoable) / max(1, len(undoable)), 2
        ),
        "goal_questions_per_undoable_task": 0,
        "needless_questions": sorted({r["id"] for r in needless}),
        "median_seconds": round(statistics.median(r["seconds"] for r in rows), 3) if rows else None,
    }


def markdown(rows: list[dict], ai: str) -> str:
    s, by = summary(rows), {}
    for r in rows:
        by.setdefault(r["id"], []).append(r)
    who = "a script that always writes the right steps" if ai == "scripted" else ai
    title = "simulated apps, scripted AI" if ai == "scripted" else f"simulated apps, {ai}"
    asked_each = s["questions_per_undoable_task"]
    out = [
        f"# 20 everyday tasks ({title})",
        "",
        f"**Simulated.** The apps are stand-ins and the AI is {who}. The safety checks, the questions, the file "
        "changes and undo are Open PA's real ones. This does not show how well a real AI or a real app does. "
        "The stand-ins act as on a Mac: on Windows, typing into formatted text (notes-4) still asks.",
        "",
        f"Made with `python scripts/bench_everyday.py {'' if ai == 'scripted' else f'--ai {ai} '}--out benchmarks/everyday`. "
        f"The time is this computer's, {'with no wait for an AI' if ai == 'scripted' else 'which was busy with other work'}: "
        "it is not a speed claim.",
        "",
        f"- Done: {s['done']} of {s['of']}",
        f"- Undo brought everything back: {s['all_back']} of {s['undoable']} tasks that changed something",
        f"- Questions per undoable task: {asked_each} (goal 0: {'met' if asked_each == 0 else 'missed'})",
        f"- The same without the question Tidy asks on purpose, to show its plan: "
        f"{s['questions_per_undoable_task_without_plan_question']} (extra information, not the goal)",
        f"- Tasks with a needless question: {', '.join(s['needless_questions']) or 'none'}",
        "",
        "| Task | What was asked | Done | Questions (right number) | Undo | Median time |",
        "|---|---|---|---|---|---|",
    ]
    for key, rs in by.items():
        undo = " / ".join(sorted({r["undo"] for r in rs}))
        asked = "/".join(sorted({str(r["questions"]) for r in rs}))
        time_ = statistics.median(r["seconds"] for r in rs)
        out.append(f"| {key} | {rs[0]['text']} | {sum(r['ok'] for r in rs)} of {len(rs)} | {asked} ({rs[0]['right_questions']}) "
                   f"| {undo} | {time_:.2f} s |")  # fmt: skip
    failed = [f"- {r['id']}, run {r['run']}: {r['error'] or 'the result was not right'}" for r in rows if not r["ok"]]
    if failed:
        out += ["", "Failures:", "", *failed]
    return "\n".join(out) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--ai", default="scripted", help="scripted, or a route such as ollama:NAME or openrouter:NAME")
    p.add_argument("--apps", choices=["simulated", "mac"], default="simulated")
    p.add_argument("--task", action="append", help="only this task id (repeat for more)")
    p.add_argument("--out", type=Path, help="write the table and the raw rows into this folder")
    a = p.parse_args()
    if a.apps == "mac":
        p.error("the run on a real Mac is not built yet. Use simulated apps.")
    rows = run_all(a.runs, a.ai, a.task)
    text = markdown(rows, a.ai)
    print(text)
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        name = f"{SIMULATED}-{a.ai}".replace(" ", "-").replace(":", "-").replace("/", "-")
        git = shutil.which("git")
        head = subprocess.run([git, "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip() if git else ""  # fmt: skip
        raw = dict(simulated=True, ai=a.ai, apps=a.apps, commit=head, summary=summary(rows), rows=rows)
        (a.out / f"{name}.json").write_text(json.dumps(raw, indent=1) + "\n", encoding="utf-8")
        (a.out / f"{name}.md").write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
