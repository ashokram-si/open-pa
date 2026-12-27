"""What the journal and the look at the old value add to each action, with a
fake app that answers at once: under 10 ms in the middle."""

import asyncio
import statistics
import sys
import time

from brain_host import as_brain_host
from undo_fake_app import app

LINES = 60


def per_action_ms(monkeypatch, folder, capabilities):
    async def go():
        async with app(monkeypatch, folder, capabilities=capabilities) as a:
            a.s.cfg.max_turns = 50
            times = []

            async def quick(c):
                times.append(time.perf_counter())
                await a.result(c, after=a.run(c))
                return True

            a.on_command = quick
            for n in range(0, LINES, 12):
                await a.s.call("act", lines=[f'type "w{i}."' for i in range(n, n + 12)])
            assert len(times) == LINES
            gaps = [(b - x) * 1000 for i, (x, b) in enumerate(zip(times, times[1:]), 1) if i % 12]
            return statistics.median(gaps), sorted(gaps)[int(len(gaps) * 0.95)]

    return asyncio.run(go())


def test_undo_adds_under_10_ms_to_an_action(monkeypatch, tmp_path):
    as_brain_host(monkeypatch, "macos")
    without = per_action_ms(monkeypatch, tmp_path / "a", [])
    with_undo = per_action_ms(monkeypatch, tmp_path / "b", ["undo"])
    added = with_undo[0] - without[0]
    print(
        f"median {without[0]:.2f} -> {with_undo[0]:.2f} ms (+{added:.2f}), p95 {without[1]:.2f} -> {with_undo[1]:.2f}"
    )
    assert added < (10 if sys.platform != "win32" else 40)
