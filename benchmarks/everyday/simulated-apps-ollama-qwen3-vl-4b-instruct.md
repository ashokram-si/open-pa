# 20 everyday tasks (simulated apps, ollama:qwen3-vl:4b-instruct)

**Simulated.** The apps are stand-ins and the AI is ollama:qwen3-vl:4b-instruct. The safety checks, the questions, the file changes and undo are Open PA's real ones. This does not show how well a real AI or a real app does. The stand-ins act as on a Mac: on Windows, typing into formatted text (notes-4) still asks.

Made with `python scripts/bench_everyday.py --ai ollama:qwen3-vl:4b-instruct --out benchmarks/everyday`. The time is this computer's, which was busy with other work: it is not a speed claim.

- Done: 27 of 60
- Undo brought everything back: 18 of 18 tasks that changed something
- Questions per undoable task: 0.17 (goal 0: missed)
- The same without the question Tidy asks on purpose, to show its plan: 0.0 (extra information, not the goal)
- Tasks with a needless question: mail-2, notes-3, settings-1

| Task | What was asked | Done | Questions (right number) | Undo | Median time |
|---|---|---|---|---|---|
| files-1 | Put the PDFs in my Downloads folder into a new folder called Invoices | 3 of 3 | 0 (0) | everything back | 0.03 s |
| files-2 | Rename scan.jpg in Downloads to Passport.jpg | 3 of 3 | 0 (0) | everything back | 0.01 s |
| files-3 | Copy budget.txt from Documents to my Desktop | 3 of 3 | 0 (0) | everything back | 0.02 s |
| files-4 | Throw away old.zip in my Downloads | 3 of 3 | 0 (0) | everything back | 0.02 s |
| files-5 | Tidy my Downloads folder by type | 3 of 3 | 1 (1) | everything back | 0.03 s |
| files-6 | open Downloads | 3 of 3 | 0 (0) | nothing to undo | 0.01 s |
| notes-1 | Add bread and eggs to my note | 0 of 3 | 0 (0) | not tried | 2.24 s |
| notes-2 | Change the title of this note to Groceries | 0 of 3 | 0 (0) | not tried | 3.19 s |
| notes-3 | Find my note about milk | 0 of 3 | 0/4 (0) | not tried | 5.06 s |
| notes-4 | Finish this letter with: see you on Friday | 0 of 3 | 0 (0) | not tried | 3.12 s |
| browser-1 | open https://example.com/weather | 3 of 3 | 0 (0) | nothing to undo | 0.02 s |
| browser-2 | Search the trains page for Paris | 0 of 3 | 0 (0) | not tried | 2.77 s |
| browser-3 | Show only direct trains | 0 of 3 | 0 (0) | not tried | 2.61 s |
| browser-4 | Fill in my name, Ana Lopez, on this page | 0 of 3 | 0 (0) | not tried | 2.67 s |
| settings-1 | Turn on dark mode | 0 of 3 | 2/5 (0) | not tried | 1.49 s |
| settings-2 | Turn Bluetooth off | 3 of 3 | 0 (0) | everything back | 0.66 s |
| settings-3 | Make the text size large | 0 of 3 | 0 (0) | not tried | 6.20 s |
| settings-4 | volume up | 3 of 3 | 0 (0) | nothing to undo | 0.02 s |
| mail-1 | Write to Ben that Friday works for lunch, but do not send it | 0 of 3 | 0 (0) | not tried | 4.08 s |
| mail-2 | Send this mail to Ben | 0 of 3 | 3 (1) | not tried | 3.86 s |

Failures:

- notes-1, run 1: the task did not end as done
- notes-2, run 1: the task did not end as done
- notes-3, run 1: the task did not end as done
- notes-4, run 1: the task did not end as done
- browser-2, run 1: the task did not end as done
- browser-3, run 1: the task did not end as done
- browser-4, run 1: the task did not end as done
- settings-1, run 1: the task did not end as done
- settings-3, run 1: the task did not end as done
- mail-1, run 1: the result was not right
- mail-2, run 1: the task did not end as done
- notes-1, run 2: the task did not end as done
- notes-2, run 2: the task did not end as done
- notes-3, run 2: the task did not end as done
- notes-4, run 2: the task did not end as done
- browser-2, run 2: the task did not end as done
- browser-3, run 2: the task did not end as done
- browser-4, run 2: the task did not end as done
- settings-1, run 2: the task did not end as done
- settings-3, run 2: the task did not end as done
- mail-1, run 2: the result was not right
- mail-2, run 2: the task did not end as done
- notes-1, run 3: the task did not end as done
- notes-2, run 3: the task did not end as done
- notes-3, run 3: the task did not end as done
- notes-4, run 3: the task did not end as done
- browser-2, run 3: the task did not end as done
- browser-3, run 3: the task did not end as done
- browser-4, run 3: the task did not end as done
- settings-1, run 3: the task did not end as done
- settings-3, run 3: the task did not end as done
- mail-1, run 3: the result was not right
- mail-2, run 3: the task did not end as done
