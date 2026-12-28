# 20 everyday tasks (simulated apps, scripted AI)

**Simulated.** The apps are stand-ins and the AI is a script that always writes the right steps. The safety checks, the questions, the file changes and undo are Open PA's real ones. This does not show how well a real AI or a real app does. The stand-ins act as on a Mac: on Windows, typing into formatted text (notes-4) still asks.

Made with `python scripts/bench_everyday.py --out benchmarks/everyday`. The time is this computer's, with no wait for an AI: it is not a speed claim.

- Done: 60 of 60
- Undo brought everything back: 48 of 48 tasks that changed something
- Questions per undoable task: 0.06 (goal 0: missed)
- The same without the question Tidy asks on purpose, to show its plan: 0.0 (extra information, not the goal)
- Tasks with a needless question: none

| Task | What was asked | Done | Questions (right number) | Undo | Median time |
|---|---|---|---|---|---|
| files-1 | Put the PDFs in my Downloads folder into a new folder called Invoices | 3 of 3 | 0 (0) | everything back | 0.02 s |
| files-2 | Rename scan.jpg in Downloads to Passport.jpg | 3 of 3 | 0 (0) | everything back | 0.01 s |
| files-3 | Copy budget.txt from Documents to my Desktop | 3 of 3 | 0 (0) | everything back | 0.01 s |
| files-4 | Throw away old.zip in my Downloads | 3 of 3 | 0 (0) | everything back | 0.01 s |
| files-5 | Tidy my Downloads folder by type | 3 of 3 | 1 (1) | everything back | 0.03 s |
| files-6 | open Downloads | 3 of 3 | 0 (0) | nothing to undo | 0.02 s |
| notes-1 | Add bread and eggs to my note | 3 of 3 | 0 (0) | everything back | 0.23 s |
| notes-2 | Change the title of this note to Groceries | 3 of 3 | 0 (0) | everything back | 0.24 s |
| notes-3 | Find my note about milk | 3 of 3 | 0 (0) | everything back | 0.23 s |
| notes-4 | Finish this letter with: see you on Friday | 3 of 3 | 0 (0) | everything back | 0.23 s |
| browser-1 | open https://example.com/weather | 3 of 3 | 0 (0) | nothing to undo | 0.01 s |
| browser-2 | Search the trains page for Paris | 3 of 3 | 0 (0) | everything back | 0.23 s |
| browser-3 | Show only direct trains | 3 of 3 | 0 (0) | everything back | 0.23 s |
| browser-4 | Fill in my name, Ana Lopez, on this page | 3 of 3 | 0 (0) | everything back | 0.23 s |
| settings-1 | Turn on dark mode | 3 of 3 | 0 (0) | everything back | 0.43 s |
| settings-2 | Turn Bluetooth off | 3 of 3 | 0 (0) | everything back | 0.23 s |
| settings-3 | Make the text size large | 3 of 3 | 0 (0) | everything back | 0.43 s |
| settings-4 | volume up | 3 of 3 | 0 (0) | nothing to undo | 0.02 s |
| mail-1 | Write to Ben that Friday works for lunch, but do not send it | 3 of 3 | 0 (0) | everything back | 0.23 s |
| mail-2 | Send this mail to Ben | 3 of 3 | 1 (1) | can't be undone | 0.43 s |
