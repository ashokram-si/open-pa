# Speed

Open PA must be measurably faster than Freefall, the project it started from. This page holds the numbers to beat and the limits new code must stay within.

## The baseline

Freefall at commit `39a6b9e`, measured on 27 December 2026 with its own `scripts/bench_speed.py` on an Apple M5 Pro (macOS, Python 3.12). The AI, speech and safety replies were simulated and answered at once, so these times are the program's own overhead, not the wait for a real AI. Raw output: [`benchmarks/freefall-39a6b9e`](../benchmarks/freefall-39a6b9e).

| Test task | First action | Done |
|---|---:|---:|
| Search | 7 ms | 162 ms |
| Answer | none | 64 ms |
| Scroll | 43 ms | 197 ms |
| Find | 27 ms | 1531 ms |
| Click | 27 ms | 182 ms |

"Find" is the clearest target: almost all of its time is a fixed wait after acting.

The computer was busy during part of the run, so compare medians, and rerun both versions on the same computer before claiming a win.

## Limits for Open PA

| What | Limit (median) |
|---|---:|
| A step, compared with Freefall on the same computer | at least 30% faster |
| An instant command, from text to action | under 50 ms |
| Saving how to undo a change, and recording it | under 10 ms |
| Stopping, from pressing the key to the last click or keystroke | under 200 ms |

Two rules come before speed:

- Open PA still checks whether a task is really finished. Freefall tried a shortcut that sometimes skipped that check. It passed its usual test tasks, but failed one task in all 20 runs: it typed the search and stopped before pressing Search (`loop-split` in `benchmarks/latency/parts.json`).
- Undo data is saved before the action, never after.

No result is published here until it has been measured. Open PA's own numbers are not in yet.
