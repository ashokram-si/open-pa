"""A planner with a daily limit is asked for several steps in one reply, so a
task takes fewer requests and ends the same way (scripts/bench_requests.py;
all cases: benchmarks/requests/per-task.json). No model, no real input."""

import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_requests  # noqa: E402
from brain_host import as_brain_host  # noqa: E402

CASES = ["finder-005-photos", "calendar-007-move-standup", "safari-013-slow-page"]


@pytest.mark.parametrize("cid", CASES)
def test_fewer_requests_and_the_same_end(cid, monkeypatch):
    as_brain_host(monkeypatch, "macos")
    monkeypatch.setenv("OPENROUTER_API_KEY", "not-a-key")
    [row] = asyncio.run(bench_requests.measure(bench_requests.fixture_cases([cid])))
    assert row["ok"] == [True, True] and row["after"] < row["before"], row
    recorded = json.loads((ROOT / "benchmarks/requests/per-task.json").read_text(encoding="utf-8"))["cases"]
    assert row in recorded
