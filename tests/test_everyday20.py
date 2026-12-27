"""The 20 everyday tasks (Plane Q01), once each: simulated apps, scripted AI."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import bench_everyday as bench  # noqa: E402

# Needless questions that are known, each a bug in Plane. Take one out when it
# is fixed; never add one without logging it first.
KNOWN: dict[str, str] = {}


def test_there_are_20_tasks_in_the_five_groups():
    assert len({t.id for t in bench.TASKS}) == 20
    assert {t.group for t in bench.TASKS} == {"files", "notes", "browser", "settings", "mail draft"}


@pytest.mark.parametrize("task", [t.id for t in bench.TASKS])
def test_everyday_task(task):
    (row,) = bench.run_all(1, only=[task])
    assert row["ok"], row
    if task in KNOWN:
        assert row["questions"] > row["right_questions"], f"{KNOWN[task]} is fixed: take it out of KNOWN"
        return
    assert row["questions"] == row["right_questions"], row["asked"]
    assert not row["undo"].startswith("not brought back"), row


def test_the_table_says_it_is_simulated_and_counts_failures():
    row = dict(id="x", text="t", ok=False, error="", questions=2, asked=[], right_questions=1,
               undo="not tried", seconds=1.0, run=1)  # fmt: skip
    text = bench.markdown([row], "scripted")
    assert text.startswith("# 20 everyday tasks (simulated apps, scripted AI)") and "**Simulated.**" in text
    assert "Done: 0 of 1" in text and "Failures:" in text and "needless question: x" in text


def test_a_question_on_purpose_still_counts_against_the_goal():
    row = dict(id="x", text="t", ok=True, error="", questions=1, asked=[], right_questions=1,
               undo=bench.UNDO["all"], seconds=1.0, run=1)  # fmt: skip
    text = bench.markdown([row, {**row, "id": "y", "questions": 0, "right_questions": 0}], "scripted")
    assert "Questions per undoable task: 0.5 (goal 0: missed)" in text and "show its plan: 0.0 (extra" in text


def test_the_real_mac_run_is_refused_until_it_exists(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["bench_everyday.py", "--apps", "mac"])
    with pytest.raises(SystemExit):
        bench.main()
    assert "not built yet" in capsys.readouterr().err


def test_the_saved_table_is_from_the_simulated_run():
    raw = json.loads((ROOT / "benchmarks/everyday/simulated-apps-scripted.json").read_text(encoding="utf-8"))
    assert raw["simulated"] is True and raw["ai"] == "scripted" and raw["summary"]["of"] == 60
