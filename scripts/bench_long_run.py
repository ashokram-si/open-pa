#!/usr/bin/env python3
"""Many tasks in a row, then a long idle time: does anything grow?

    .venv/bin/python scripts/bench_long_run.py                     # 100 tasks, 60 s idle
    .venv/bin/python scripts/bench_long_run.py --tasks 300 --idle 600 --json out.json

The brain is the real one: its safety checks, questions, undo history and
logs, in a temporary home folder. The app on the other side is a stand-in in
the same process and the AI is scripted, so nothing here is a real screen, a
real app or a real AI. The stand-in sends what the Mac app sends at rest: a
picture a second and its state twice a second. Its own work is part of the
numbers, so the brain alone uses less. The full 8 hours on a real Mac are in
docs/device-checks.md.
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import gc
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "src")]

import pytest  # noqa: E402
import ws_test_server  # noqa: E402
from brain_host import as_brain_host  # noqa: E402
from PIL import Image  # noqa: E402
from undo_fake_app import App, app, make_hub  # noqa: E402

from openpa.server.session import HEADER  # noqa: E402

CPU_GOAL = 1.0  # percent of one core, on average, at rest


def files() -> int:
    """Open files of this process."""
    return len(os.listdir("/dev/fd" if sys.platform == "darwin" else "/proc/self/fd")) if os.name == "posix" else 0


def memory_mb() -> float:
    if os.name != "posix":
        return 0.0
    out = subprocess.run(["ps", "-o", "rss=", "-p", str(os.getpid())], capture_output=True, text=True).stdout
    return round(int(out) / 1024, 1)


def folder(path: Path) -> dict[str, int]:
    """Bytes in each file or folder at the top of the data folder."""
    out: dict[str, int] = {}
    for p in path.rglob("*"):
        if p.is_file():
            top = p.relative_to(path).parts[0]
            out[top] = out.get(top, 0) + p.stat().st_size
    return dict(sorted(out.items()))


def sizes(s) -> dict[str, int]:
    """Lists the session keeps, by name: what grows shows here first."""
    out = {}
    for owner, thing in (("session", s), ("undo", s.undo), ("ring", s.ring)):
        for name, value in vars(thing).items():
            if isinstance(value, (list, dict, set)) or type(value).__name__ == "deque":
                out[f"{owner}.{name}"] = len(value)
    return out


def look(a, data: Path) -> dict:
    gc.collect()
    return dict(memory_mb=memory_mb(), files=files(), threads=threading.active_count(), tasks=len(asyncio.all_tasks()),
                objects=len(gc.get_objects()), disk=folder(data), prompt=a.prompt, lists=sizes(a.s))  # fmt: skip


class Quiet(App):
    """Keeps nothing of what it saw: only the brain may grow."""

    prompt = 0  # characters in the last request to the AI

    def forget(self):
        for kept in (self.events, self.sent, self.confirms, self.prepared, self.restores):
            kept.clear()
        self.waiting = [w for w in self.waiting if not w[1].done()]


def picture(n: int, size=(1280, 800)) -> bytes:
    img = Image.effect_noise(size, 40).convert("RGB")
    img.paste((n * 7 % 255, 90, 90), (0, 0, 200, 60))
    buf = BytesIO()
    img.save(buf, "JPEG", quality=70)
    return buf.getvalue()


async def tasks(a: Quiet, n: int, first: int) -> None:
    for i in range(first, first + n):
        turns, text = [
            ([['type "note"', 'done "ok"']], "Fill in the title"),
            ([["click 50 50", 'done "ok"']], "Press next"),
            ([['open "Mail"', 'done "ok"']], "Open mail and look at it"),
            ([['type "first"', 'type " second"'], ['done "ok"']], "Write two words in the title"),
        ][i % 4]
        await a.ask(text, turns, 20)
        a.prompt = len(a.planner.seen[-1])
        if i % 4 == 0:  # and every fourth one is taken back
            report = a.until("undo.report", 10)
            await a.send("undo.request", scope="task")
            await report
        a.fields["Title"] = ""
        a.forget()


async def rest(a: Quiet, seconds: float) -> dict:
    """What the Mac app sends while nothing happens."""
    same = picture(0)
    cpu, start, seq = time.process_time(), time.monotonic(), 1_000_000
    while time.monotonic() - start < seconds:
        seq += 1
        a.seq = seq
        await a.ws.send(HEADER.pack(1, time.monotonic(), seq) + same)
        await a.send("media.frame.meta", seq=seq, display=7)
        await a.state()
        await asyncio.sleep(0.5)
        await a.state()
        await asyncio.sleep(0.5)
        a.forget()
    took = time.monotonic() - start
    return dict(seconds=round(took), cpu_percent=round(100 * (time.process_time() - cpu) / took, 2))


async def run(n: int, idle: float, patch, root: Path) -> dict:
    home, data = root / "home", root / "data"
    home.mkdir()
    data.mkdir()
    patch.setenv("HOME", str(home))
    as_brain_host(patch, "macos")
    # The real apps do not compress; here that would be most of the work.
    for name in ("connect", "unix_connect"):
        patch.setattr(ws_test_server, name, functools.partial(getattr(ws_test_server, name), compression=None))
    hub = make_hub(patch, data)
    out = {"simulated": True, "tasks": n, "steps": []}
    async with app(patch, data, hub=hub, kind=Quiet, capabilities=["undo", "ax.front", "task.outcome"]) as a:
        a.s.consent = True
        warm = min(10, n)
        await tasks(a, warm, 0)
        out["steps"].append(dict(after=warm, **look(a, data)))
        part = max(1, (n - warm) // 3)
        done = warm
        while done < n:
            now = min(part, n - done)
            t0 = time.perf_counter()
            await tasks(a, now, done)
            done += now
            out["steps"].append(
                dict(after=done, seconds_each=round((time.perf_counter() - t0) / now, 3), **look(a, data))
            )
        await rest(a, min(5, idle))
        before = look(a, data)
        out["idle"] = await rest(a, idle)
        after = look(a, data)
        out["idle"].update(before=before, after=after)
    await asyncio.sleep(0.2)
    gc.collect()
    out["after_close"] = dict(tasks=len(asyncio.all_tasks()) - 1, threads=threading.active_count(), files=files())
    return out


def grown(first: dict, last: dict) -> dict:
    lists = {k: (first["lists"].get(k, 0), v) for k, v in last["lists"].items() if v > first["lists"].get(k, 0)}
    return {
        **{k: (first[k], last[k]) for k in ("memory_mb", "files", "threads", "tasks", "objects", "disk", "prompt")},
        "lists": lists,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tasks", type=int, default=100)
    p.add_argument("--idle", type=float, default=60, help="seconds")
    p.add_argument("--json", type=Path)
    a = p.parse_args()
    with pytest.MonkeyPatch.context() as patch, tempfile.TemporaryDirectory(prefix="longrun") as tmp:
        out = asyncio.run(run(a.tasks, a.idle, patch, Path(os.path.realpath(tmp))))
    if a.json:
        a.json.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print("simulated: stand-in app, scripted AI")
    for s in out["steps"]:
        print({k: v for k, v in s.items() if k != "lists"})
    print("tasks, first to last:", grown(out["steps"][0], out["steps"][-1]))
    idle = out["idle"]
    print(
        "idle, before to after:",
        idle["seconds"],
        "s, processor",
        idle["cpu_percent"],
        "% of one core",
        grown(idle["before"], idle["after"]),
    )
    print("after closing:", out["after_close"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
