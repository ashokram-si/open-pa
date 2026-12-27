"""scripts/measure_speed.py: the same measure as the baseline, a plain verdict,
and never a number from a busy computer passed off as a result."""

import importlib.util
import sys
from pathlib import Path

import pytest

from openpa.server import dispatch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "measure_speed.py"
pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="needs scripts/measure_speed.py")


@pytest.fixture(scope="module")
def ms():
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("measure_speed", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop("bench_speed", None)
    sys.path.remove(str(SCRIPT.parent))


LIMITS = {
    "step_faster_than_freefall_percent": 30,
    "instant_text_to_action_ms": 50,
    "undo_prepare_and_record_ms": 10,
    "stop_to_last_input_ms": 200,
}
FAST = {"instant": [5.0], "undo": [3.0], "stop": [0.0]}


def results(done, step, ok=True):
    run = dict(ok=ok, endpoint_ms=-40, action_ms=10, done_ms=done, acted=["click 1 1"])
    return {
        "tasks": {"click": [run] * 3},
        "loop": {"loop-search": [run | {"loop": {"steps": [{"step_ms": step}]}}] * 3},
        "launch": {"launch": [dict(listening_ms=100, session_ms=110, ready_ms=120)]},
    }


def test_it_times_both_with_the_baselines_own_arguments(ms):
    said = (ROOT / "benchmarks" / "freefall-39a6b9e" / "no-wait.txt").read_text()
    assert " ".join(ms.NO_WAIT) in said and "--runs 20" in said
    assert ms.KINDS["tasks"] == ms.NO_WAIT and ms.KINDS["launch"] == ["--launch"]
    assert set(LIMITS) < set(ms.json.loads(ms.LIMITS.read_text()))


def test_the_verdict_is_on_the_whole_time_and_shows_the_own_time(ms):
    before = results(200, 200)
    lines, good = ms.judge(LIMITS, before, results(130, 130), FAST)
    assert good and not [x for x in lines if x.startswith("MISS")]
    # Own time went from 70 to 20 ms, the whole from 200 to 150: not 30%.
    lines, good = ms.judge(LIMITS, before, results(150, 150), FAST)
    assert not good
    assert [x for x in lines if x.startswith("MISS")] == [
        "MISS  a step, in the middle: 200 -> 150 ms, +25% (limit 30% faster)",
        "MISS  task click: +25% (limit 30% faster)",
    ]
    assert any("| click | 10 / 200 / 70 | 10 / 150 / 20 | +25% | +71% |" == x for x in lines)


def test_faster_but_less_often_right_is_a_miss(ms):
    lines, good = ms.judge(LIMITS, results(200, 200), results(100, 100, ok=False), FAST)
    assert not good and any(x.startswith("MISS  click ended well: 0/3") for x in lines)


@pytest.mark.parametrize("what, value", [("instant", 50.0), ("undo", 10.0), ("stop", 200.0)])
def test_every_own_limit_counts(ms, what, value):
    lines, good = ms.judge(LIMITS, None, {}, FAST | {what: [value]})
    assert not good and len([x for x in lines if x.startswith("MISS")]) == 1


def test_a_busy_computer_is_refused(ms, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ms, "busy_load", lambda: 12.0)
    assert ms.main(["--own-only", "--out", str(tmp_path)]) == 2
    assert "busy" in capsys.readouterr().out and not list(tmp_path.iterdir())


def test_another_checkout_is_not_the_baseline(ms, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(ms, "busy_load", lambda: None)
    monkeypatch.setattr(ms, "commit", lambda folder: "39a6b9e0+changes")
    assert ms.main(["--freefall", str(tmp_path), "--out", str(tmp_path / "out")]) == 2
    assert "not an untouched checkout" in capsys.readouterr().out


def test_an_instant_command_and_a_stop_are_timed_on_the_real_wire(ms, tmp_path, monkeypatch):
    # The script empties this list for its own process. Left empty here, every
    # later test would run without the check that keeps Demo from clicking.
    monkeypatch.setattr(dispatch, "SCRIPTED_VENDORS", set(dispatch.SCRIPTED_VENDORS))
    home = ms.os.environ.get("HOME")
    assert len(ms.own_runs(ms.instant_ms, 'done "ok"\n', 1, tmp_path / "a")) == 1
    plan = "".join(f"scroll 640 400 0 {-n}\n" for n in range(1, 41))
    assert len(ms.own_runs(ms.stop_ms, plan, 1, tmp_path / "b")) == 1
    assert ms.os.environ.get("HOME") == home
