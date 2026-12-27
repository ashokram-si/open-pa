"""Everything docs/speed.md sets a limit for, measured with one command.

    .venv/bin/python scripts/measure_speed.py --freefall /path/to/freefall

Freefall (an untouched checkout of the commit in benchmarks/limits/speed.json)
and this checkout are timed on the same computer, one after the other, each
with its own scripts/bench_speed.py and exactly the arguments of the baseline
in benchmarks/freefall-39a6b9e: the scenarios, the agent loop step by step,
and a fresh start. Then, for this checkout only, what the baseline never timed:
an instant command from its text to the action, saving and recording an undo,
and a stop.

No real AI, microphone, screen or network: the simulator of bench_speed.py.
Its fixed delays (20 ms to run a command, 150 ms for the app to show it) are in
every total and no change here can remove them, so each task also gets an `own`
time: from the talk key's release to done, less those delays. Both are printed;
`own` is extra information and never changes the verdict.

It refuses to run while the computer is busy (--busy-ok measures anyway and
says so in the file). Results go to a folder under .scratch. Nothing is
published, and the exit code is 1 when a limit is missed or a task failed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
import time
import uuid
from pathlib import Path

import bench_speed as bench

ROOT = Path(__file__).resolve().parents[1]
LIMITS = ROOT / "benchmarks" / "limits" / "speed.json"
# The baseline's own arguments (benchmarks/freefall-39a6b9e/no-wait.txt).
NO_WAIT = "--stt-ms 0 --ttft-ms 0 --decide-ms 0 --jitter 0 --endpoint release:0".split()
KINDS = {"tasks": NO_WAIT, "loop": ["--loop", *NO_WAIT], "launch": ["--launch"]}
EXEC_MS, RENDER_MS = 20, 150  # bench_speed.py's defaults
SETTINGS = ("OPENPA_", "FREEFALL_")


def median(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


# ------------------------------------------------------------ both programs
def busy_load() -> float | None:
    """The load when something else is using this computer, else None."""
    load = os.getloadavg()[0] if hasattr(os, "getloadavg") else 0.0
    return load if load > max(1.5, 0.15 * (os.cpu_count() or 1)) else None


def commit(folder: Path) -> str:
    def git(*a):
        return subprocess.run(["git", "-C", str(folder), *a], capture_output=True, text=True, check=True).stdout

    return git("rev-parse", "HEAD").strip() + ("+changes" if git("status", "--porcelain", "-uno").strip() else "")


def bench_run(folder: Path, kind: str, name: str, runs: int, out: Path) -> dict:
    """One bench_speed.py run of the checkout in `folder`; its results."""
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY") and not k.startswith(SETTINGS)}
    # Both start from compiled code, as the installed app does, kept out of the checkouts.
    env.pop("PYTHONDONTWRITEBYTECODE", None)
    env.update(PYTHONPATH=str(folder / "src"), PYTHONPYCACHEPREFIX=str(out / "compiled"))
    label = f"{name}-{kind}"
    cmd = [sys.executable, str(folder / "scripts" / "bench_speed.py"), "--label", label, "--runs", str(runs)]
    cmd += [*KINDS[kind], "--scratch", str(out)]
    done = subprocess.run(cmd, env=env, cwd=out, capture_output=True, text=True)
    (out / f"{label}.txt").write_text(done.stdout + done.stderr)
    if done.returncode:
        raise SystemExit(f"{label} failed: see {out / f'{label}.txt'}")
    if f"brain from {folder / 'src'}" not in done.stdout:
        raise SystemExit(f"{label} did not run the code in {folder}: see {out / f'{label}.txt'}")
    saved = out / f"{'launch' if kind == 'launch' else 'speed'}-result-{label}.json"
    return json.loads(saved.read_text())["results"]


def task_times(runs: list[dict]) -> dict:
    """Medians of one task: first action, done and own time, and how many ended well."""

    def own(r):
        if r.get("done_ms") is None or r.get("endpoint_ms") is None:
            return None
        n = len(r.get("acted") or [])
        return max(0, r["done_ms"] - r["endpoint_ms"] - n * EXEC_MS - (RENDER_MS if n else 0))

    return {
        "action": median(r.get("action_ms") for r in runs),
        "done": median(r.get("done_ms") for r in runs),
        "own": median(own(r) for r in runs),
        "ok": sum(bool(r["ok"]) for r in runs),
        "runs": len(runs),
    }


def step_times(runs: list[dict]) -> float | None:
    return median(s["step_ms"] for r in runs for s in r.get("loop", {}).get("steps", []))


def faster(before: float | None, now: float | None) -> float | None:
    """How much less time `now` takes, in percent."""
    return None if not before or now is None else (before - now) / before * 100


# ------------------------------------------------------------ this program alone
class App:
    """A simulated app and client for one session of this checkout's brain."""

    def __init__(self, ws):
        self.ws, self.fx, self.seq, self.t0 = ws, bench.BenchFixture(full=False), 0, time.monotonic()
        self.jobs: set[asyncio.Task] = set()

    async def event(self, kind, **data):
        head = dict(type=kind, id=uuid.uuid4().hex, session="", ts=time.monotonic() - self.t0)
        await self.ws.send(json.dumps(head | {"data": data}))

    async def frame(self, changed):
        self.seq += 1
        seq = self.seq
        await self.ws.send(bench.HEADER.pack(1, time.monotonic() - self.t0, seq) + self.fx.render())
        size = dict(width=bench.W, height=bench.H, display=1, scale=2.0)
        await self.event("media.frame.meta", seq=seq, **size, changed_rect=changed)
        self.later(0.1, self.table, seq)

    async def table(self, seq):
        els = self.fx.elements()
        await self.event("ax.elements", table=f"e{seq}", frame_seq=seq, frame=[bench.W, bench.H], elements=els)

    def later(self, seconds, send, *args):
        async def go():
            await asyncio.sleep(seconds)
            await send(*args)

        job = asyncio.create_task(go())
        self.jobs.add(job)
        job.add_done_callback(self.jobs.discard)

    async def start(self):
        await self.event(
            "session.create",
            client="measure-speed",
            displays=[],
            modes=["dry-run", "background"],
            mode="background",
            input_backend="sim",
            target_app="FixtureSim",
            capabilities=["say.stream"],
        )
        await self.frame([0, 0, bench.W, bench.H])

    async def run(self, command):
        await self.event(
            "computer.command.results",
            results=[dict(cmd_id=command["cmd_id"], ok=True, at=time.monotonic() - self.t0)],
        )
        if self.fx.apply(command["line"]):
            self.later(0.05, self.frame, [0, 0, bench.W, bench.H // 2])

    def close(self):
        for job in self.jobs:
            job.cancel()


ENDED = ("done", "failed", "stopped", "cancelled")


async def instant_ms(app: App) -> float:
    """From sending the text of an instant command to its action arriving."""
    await asyncio.sleep(0.4)  # the picture and its button list are in, as when a person speaks
    sent, at = time.perf_counter(), None
    await app.event("input.text.append", text="scroll down")
    async for raw in app.ws:
        msg = json.loads(raw)
        if msg["type"] == "computer.commands":
            at = at or time.perf_counter()
            await app.run(msg["data"]["cmds"][0])
        elif msg["type"] == "task.updated" and msg["data"].get("state") in ENDED:
            break
    if at is None:
        raise SystemExit("the instant command never acted")
    return (at - sent) * 1000


async def stop_ms(app: App) -> float:
    """From Esc twice, in the middle of a long plan, to the last action the
    app was still sent (0: none after it). The app also refuses what is on its
    way by itself; this is what the brain does."""
    await asyncio.sleep(0.4)
    await app.event("input.text.append", text="look through the whole page")
    pressed, last, ran = None, None, 0
    async for raw in app.ws:
        msg = json.loads(raw)
        if msg["type"] == "computer.commands":
            if pressed is not None:
                last = time.perf_counter()
            await asyncio.sleep(EXEC_MS / 1000)
            await app.run(msg["data"]["cmds"][0])
            ran += 1
            if ran == 5:
                pressed = time.perf_counter()
                await app.event("computer.input.nack", scope="escape", cmd_ids=[], released=[])
        elif msg["type"] == "task.updated" and msg["data"].get("state") in ENDED:
            if pressed is None:
                raise SystemExit("the task ended before it could be stopped")
            break
    if ran > 20:
        raise SystemExit("the stop was not heard: the plan ran on")
    return 0.0 if last is None else (last - pressed) * 1000


async def _own(measure, script: str, runs: int, scratch: Path) -> list[float]:
    from openpa.config import load_config
    from openpa.server import Hub, dispatch
    from websockets.asyncio.client import connect
    from websockets.asyncio.server import serve

    config = bench.isolate(scratch)
    dispatch.SCRIPTED_VENDORS.clear()  # this process drives only the simulated app
    (scratch / "plan.txt").write_text(script)
    os.environ.update(
        OPENPA_FAKE_SCRIPT_FILE=str(scratch / "plan.txt"),
        OPENPA_FAKE_TTFT_MS="0",
        OPENPA_FAKE_CHUNK_MS="0",
        OPENPA_FAKE_DECIDE_MS="0",
        OPENPA_FAKE_ANSWERS=json.dumps({"step_done": 0.05, "risk": 0, "needs_replan": 0.05}),
    )
    over = dict(provider="fake:scripted", decider="fake", stt="fake:", data_dir=str(scratch / "data"))
    hub, times = Hub(load_config(str(config), over)), []
    async with serve(hub.websocket, "127.0.0.1", 0, max_size=8 << 20, origins=[None]) as server:
        port = server.sockets[0].getsockname()[1]
        for _ in range(runs):
            async with connect(f"ws://127.0.0.1:{port}/v1/session", max_size=8 << 20) as ws:
                app = App(ws)
                try:
                    async with asyncio.timeout(30):
                        await app.start()
                        times.append(await measure(app))
                finally:
                    app.close()
    return times


def own_runs(measure, script: str, runs: int, scratch: Path) -> list[float]:
    scratch.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    try:
        return asyncio.run(_own(measure, script, runs, scratch))
    finally:
        os.environ.clear()
        os.environ.update(env)


def undo_ms(runs: int, scratch: Path) -> list[float]:
    """What saving and recording an undo adds to one action, `runs` times:
    the same lines in the same fake app with undo and without."""
    sys.path.insert(0, str(ROOT / "tests"))
    try:
        import pytest
        from test_undo_overhead import as_brain_host, per_action_ms

        out = []
        for i in range(runs):
            with pytest.MonkeyPatch.context() as patch:
                as_brain_host(patch, "macos")
                plain = per_action_ms(patch, scratch / f"undo-{i}-a", [])
                saved = per_action_ms(patch, scratch / f"undo-{i}-b", ["undo"])
            out.append(saved[0] - plain[0])
        return out
    finally:
        sys.path.remove(str(ROOT / "tests"))


# ------------------------------------------------------------ the answer
def judge(limits: dict, before: dict | None, now: dict, own: dict) -> tuple[list[str], bool]:
    """The report's lines, and whether every limit holds."""

    def ms(v):
        return "-" if v is None else f"{v:.1f}" if v < 10 else f"{v:.0f}"

    def change(v):
        return "-" if v is None else f"{v:+.0f}%"

    good, lines = True, []

    def line(name, value, limit, ok):
        nonlocal good
        good &= ok
        lines.append(f"{'OK  ' if ok else 'MISS'}  {name}: {value} (limit {limit})")

    if before is not None:
        lines.append(
            "| task | Freefall action / done / own | Open PA action / done / own | done faster | own faster (extra, not judged) |"
        )
        lines.append("|---|---:|---:|---:|---:|")
        for kind in ("tasks", "loop"):
            for name, runs in now[kind].items():
                a, b = task_times(before[kind].get(name, [])), task_times(runs)
                cells = [" / ".join(ms(t[k]) for k in ("action", "done", "own")) for t in (a, b)]
                gain = change(faster(a["done"], b["done"])), change(faster(a["own"], b["own"]))
                lines.append(f"| {name} | {cells[0]} | {cells[1]} | {gain[0]} | {gain[1]} |")
        for key in ("listening_ms", "session_ms", "ready_ms"):
            a, b = (median(r.get(key) for r in x["launch"]["launch"]) for x in (before, now))
            lines.append(f"| start: {key[:-3]} | {ms(a)} | {ms(b)} | {change(faster(a, b))} | - |")
        lines.append("own: the time without the simulator's fixed delays. For information only.")
        lines.append("")
        steps = [step_times([r for runs in x["loop"].values() for r in runs]) for x in (before, now)]
        gain, want = faster(*steps), limits["step_faster_than_freefall_percent"]
        value = f"{ms(steps[0])} -> {ms(steps[1])} ms, {change(gain)}"
        line("a step, in the middle", value, f"{want}% faster", gain is not None and gain >= want)
        for name, runs in now["tasks"].items():
            a, b = task_times(before["tasks"].get(name, [])), task_times(runs)
            gain = faster(a["done"], b["done"])
            line(f"task {name}", change(gain), f"{want}% faster", gain is not None and gain >= want)
        for kind in ("tasks", "loop"):
            for name, runs in now[kind].items():
                a, b = task_times(before[kind].get(name, [])), task_times(runs)
                ok = b["runs"] > 0 and b["ok"] / b["runs"] >= (a["ok"] / a["runs"] if a["runs"] else 1)
                line(f"{name} ended well", f"{b['ok']}/{b['runs']}", f"Freefall's {a['ok']}/{a['runs']}", ok)
    for name, key, what in (
        ("instant", "instant_text_to_action_ms", "an instant command, from text to action"),
        ("undo", "undo_prepare_and_record_ms", "saving and recording an undo"),
        ("stop", "stop_to_last_input_ms", "a stop, to the last action sent"),
    ):
        m = median(own[name])
        line(what, f"{ms(m)} ms", f"under {limits[key]} ms", m is not None and m < limits[key])
    return lines, good


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--freefall", type=Path, help="an untouched Freefall checkout at the baseline commit")
    who.add_argument("--own-only", action="store_true", help="only what the baseline never timed")
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--busy-ok", action="store_true", help="measure on a busy computer; the numbers mean nothing")
    ap.add_argument("--out", type=Path, default=ROOT / ".scratch" / "speed")
    args = ap.parse_args(argv)
    limits, load = json.loads(LIMITS.read_text()), busy_load()
    if load is not None and not args.busy_ok:
        print(f"This computer is busy (load {load:.1f}): times taken now mean nothing. Try again when it is quiet.")
        return 2
    out = args.out.resolve() / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    before = now = None
    commits = {"openpa": commit(ROOT)}
    if args.freefall:
        folder = args.freefall.resolve()
        commits["freefall"] = commit(folder)
        if not commits["freefall"].startswith(limits["baseline_commit"]) or "+" in commits["freefall"]:
            print(f"{folder} is not an untouched checkout of Freefall {limits['baseline_commit']}")
            return 2
        before, now = {}, {}
        for kind in KINDS:  # side by side, so a change of the computer's mood hits both
            print(f"timing {kind} ...", flush=True)
            before[kind] = bench_run(folder, kind, "freefall", args.runs, out)
            now[kind] = bench_run(ROOT, kind, "openpa", args.runs, out)
    print("timing instant commands, undo and stop ...", flush=True)
    plan = "".join(f"scroll 640 400 0 {-n}\n" for n in range(1, 41)) + 'done "looked"\n'
    own = {
        "instant": own_runs(instant_ms, 'done "ok"\n', args.runs, out / "own"),
        "stop": own_runs(stop_ms, plan, args.runs, out / "own"),
        "undo": undo_ms(max(1, args.runs // 4), out),
    }
    lines, good = judge(limits, before, now, own)
    after = busy_load()
    if load is not None or after is not None:
        lines.insert(
            0, f"BUSY COMPUTER (load {load or 0:.1f} before, {after or 0:.1f} after): do not use these numbers."
        )
    raw = dict(kind="simulator", not_a_real_model_run=True, commits=commits, machine=bench.machine())
    raw.update(date=time.strftime("%Y-%m-%d"), runs=args.runs, busy=[load, after], limits=limits)
    raw.update(freefall=before, openpa=now, own=own, report=lines)
    (out / "all.json").write_text(json.dumps(raw, indent=1))
    print("\nSimulator run, no real AI. Middle values in ms.\n" + "\n".join(lines))
    print(f"\nRaw results: {out}")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
