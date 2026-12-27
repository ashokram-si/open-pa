#!/usr/bin/env python3
"""Print the test files of one CI shard, one per line. Stdlib only.

    python3 scripts/ci/shard.py 2/5

Every test file is in exactly one shard. The slow files below go first, each to
the emptiest shard; the rest count as DEFAULT_S. The times only balance the
shards: a wrong or missing one makes a shard slower, never skips a test.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_S = 3.0
# Seconds on a developer Mac, 27 Dec 2026, for the files over 15 s.
SLOW_S = {
    "test_still_turns.py": 92,
    "test_table_proof.py": 86,
    "test_gate_backtracking.py": 67,
    "test_drive_ask.py": 51,
    "test_window_out_of_sight.py": 48,
    "test_repeat_sends.py": 42,
    "test_stale_app_focus.py": 37,
    "test_bench_speed.py": 35,
    "test_failing_batches.py": 32,
    "test_voice_file_stt_errors.py": 26,
    "test_covered_window_limits.py": 24,
    "test_gate_never_laxer_probe.py": 23,
    "test_gate_bypasses.py": 22,
    "test_gate_round4.py": 22,
    "test_e2e_suite.py": 20,
    "test_voice_e2e.py": 20,
    "test_serve_sigterm.py": 19,
    "test_e2e_keys.py": 18,
    "test_open_same_address_once.py": 18,
    "test_gate_round5.py": 17,
    "test_stale_element_numbers.py": 17,
    "test_chatgpt_provider.py": 16,
    "test_update.py": 16,
    "test_planner_chat_return.py": 15,
}


def test_files(root: Path = ROOT) -> list[str]:
    """What pytest collects under tests/ (testpaths in pyproject.toml), as POSIX paths."""
    files = sorted(p.relative_to(root).as_posix() for p in (root / "tests").rglob("test_*.py"))
    spaced = [f for f in files if re.search(r"\s", f)]
    if spaced:
        raise SystemExit(f"shard.py: a test path has a space: {spaced[0]}")
    return files


def shard(index: int, count: int, files: list[str]) -> list[str]:
    if not 1 <= index <= count:
        raise SystemExit(f"shard.py: no shard {index} of {count}")
    loads = [0.0] * count
    shards: list[list[str]] = [[] for _ in range(count)]
    for f in sorted(files, key=lambda f: (-SLOW_S.get(Path(f).name, DEFAULT_S), f)):
        i = loads.index(min(loads))
        loads[i] += SLOW_S.get(Path(f).name, DEFAULT_S)
        shards[i].append(f)
    return sorted(shards[index - 1])


def main(argv: list[str]) -> int:
    m = re.fullmatch(r"(\d+)/(\d+)", argv[0]) if len(argv) == 1 else None
    if not m:
        raise SystemExit("usage: shard.py INDEX/COUNT")
    files = shard(int(m.group(1)), int(m.group(2)), test_files())
    if not files:
        raise SystemExit("shard.py: an empty shard would run every test")  # pytest with no paths
    # Plain newlines on Windows too: the CI step splits the output in bash.
    sys.stdout.reconfigure(newline="\n")
    print("\n".join(files))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
