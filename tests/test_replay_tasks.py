"""`openpa replay` of a folder and of a session with several tasks
(freefall 3332, 3237). Made-up logs."""

import json
import os

from openpa.cli import main


def write(path, *events, age=0):
    path.write_text("".join(json.dumps(e) + "\n" for e in events))
    os.utime(path, (1_000_000 - age, 1_000_000 - age))


def task(n, mode):
    return {"t": 0.0, "type": "task_start", "task_id": n, "mode": mode}


def timing(line):
    return {"t": 1.0, "type": "timing", "turn": 1, "index": 1, "command": line}


def end(status):
    return {"t": 2.0, "type": "run_done", "status": status, "summary": "x"}


def test_an_empty_newest_log_is_passed_over(tmp_path, capsys):
    write(tmp_path / "old.jsonl", end("timeout"), age=60)
    write(tmp_path / "new.jsonl")
    assert main(["replay", str(tmp_path)]) == 0
    assert "timeout" in capsys.readouterr().out


def test_only_empty_logs_is_no_run(tmp_path, capsys):
    write(tmp_path / "new.jsonl")
    assert main(["replay", str(tmp_path)]) == 1
    assert "no runs" in capsys.readouterr().out
    assert main(["replay", str(tmp_path / "new.jsonl")]) == 1
    assert "nothing was recorded" in capsys.readouterr().out


def test_each_task_keeps_its_own_steps_and_mode(tmp_path, capsys):
    path = tmp_path / "a.jsonl"
    write(
        path, task(41, "dry-run"), timing("type x"), end("done"), task(42, "background"), timing("scroll"), end("done")
    )
    assert main(["replay", str(path)]) == 0
    out = capsys.readouterr().out
    at = [out.index(w) for w in ("task 41 (dry-run)", "type x", "task 42 (background)", "scroll")]
    assert at == sorted(at)


def test_one_run_without_tasks_prints_as_before(tmp_path, capsys):
    path = tmp_path / "a.jsonl"
    write(path, timing("click 1 1"), end("done"))
    assert main(["replay", str(path)]) == 0
    out = capsys.readouterr().out
    assert "task " not in out and out.index("done: x") < out.index("click 1 1")
