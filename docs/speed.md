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

"Find" is the clearest target: almost all of its time is one wait after acting. The simulated app redraws for the find command but shows the same picture, so Freefall waits out its full 1.5 seconds for a change. A real app that opens a find bar changes the picture and does not cost that long.

About 170 ms of each acting task is the simulator itself: 20 ms to run the command and 150 ms for the app to show the result. No change to the program can remove that, so the measuring command also prints each task's "own time" without it. That is extra information: the limits are judged on the whole time, and a miss is a miss.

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

## What Open PA does differently

| Where time went | Now | What stays the same |
|---|---|---|
| A direct scroll waited for the list of buttons | It uses the newest list and does not wait | Clicks, keys and typing still wait for the list of the current picture |
| The picture was sent to check a task the button list had already proved done | The list is checked first | The proof itself is unchanged; without it the picture is still checked |
| The same picture could be sent twice in one request | Sent once | The newest picture is always sent |
| The button list was read after the picture was ready | Mac app: both are read at the same time | A list that does not match its picture is not used |
| The start-up check looked every 200 ms | The brain's own "listening" line ends the wait | The port, owner and identity checks |
| Claude read the same rules again on every request | They are marked for prompt caching | The task, buttons and picture are never marked, and the daily limit counts cached text |

Connections to AI services were already kept open between requests.

One idea was tried and taken back: ending the wait after a key as soon as the app redrew the same picture and the screen stayed still. A slow app can redraw first and react a second later, and the next step would then be planned on the old screen. So a key that shows no change still costs the full 1.5 seconds, as in the "find" task.

## Measure it

On a quiet computer:

```
.venv/bin/python scripts/measure_speed.py --freefall /path/to/freefall
```

It times an untouched Freefall checkout and this one with the baseline's arguments, then instant commands, undo and stop, and compares them with the limits in [`benchmarks/limits/speed.json`](../benchmarks/limits/speed.json). It refuses to run on a busy computer. The stop time is the brain's part: the Mac app also stops its own input as soon as it sees the keys, which this command does not time.

No result is published here until it has been measured. Open PA's own numbers are not in yet.

## Everyday tasks

```
.venv/bin/python scripts/bench_everyday.py --runs 3 --out benchmarks/everyday
```

It runs 20 everyday tasks with files, notes, a browser, settings and a mail draft. For each it records whether it was done, how many questions were asked, whether undo brought everything back, and the time. The current table is **simulated**: stand-in apps and a scripted AI that always writes the right steps. See [`benchmarks/everyday`](../benchmarks/everyday). Runs with a real AI use `--ai`; the run on a real Mac is not built yet.
