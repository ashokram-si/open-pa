# Test sessions: what to do first

One list for a real Mac and a real Windows PC, the most important first. The steps themselves are on the linked pages. Do block 1 and 2 first; everything after them is optional, in this order.

Write **OK** or what you saw, with the number of the block and step. The times are estimates; nobody has done these sessions yet. **Stop at once if Open PA acts in a window you did not name.**

## Before you start

| | Time | What |
|---|---|---|
| Mac | 10 minutes | Build it with `make app` and open it with `make open`, or use an `OpenPA.dmg` you were given. Have an AI ready: a paid key with a small daily limit, or Codex. [Free models were too weak or too busy](../benchmarks/models/FREE-MODELS.md) |
| Windows | 1 to 2 hours, mostly waiting | [Build the installer](windows-test.md#before-the-session-one-to-two-hours-mostly-waiting) |
| Both | 1 minute | Open [windows-test.html](windows-test.html) in a browser. It works on a Mac too and sends nothing |

## Block 1: Mac, 15 minutes

| # | Minutes | Do this | Expected |
|---|---|---|---|
| 1 | 2 | On the first page run the demo with the sample folder | 12 files are moved, then all are back. No key, no permission was needed |
| 2 | 3 | Finish the setup and give the permissions | Each one shows as on, and Open PA can work |
| 3 | 2 | With the test page in Safari, ask: `type Hello in the Title field`. Then press **Undo last** | Title gets the text, then says "Old title" again |
| 4 | 2 | Ask: `press the Send button`. Press Cancel, then ask again and say yes with a click | First "not pressed", then pressed once, with no undo for it |
| 5 | 2 | Hold the talk shortcut and say "undo the last task" | A question names the change. Nothing is undone before your click or key |
| 6 | 2 | [Stop](device-checks.md#stop), step 1, three times | Typing ends at once and no key is stuck |
| 7 | 2 | [Apps Open PA never touches](device-checks.md#apps-open-pa-never-touches), step 5 | Keychain Access is refused and black in the picture |

If 3, 4, 5, 6 or 7 is wrong, stop here: that must be fixed first.

## Block 2: Windows, 15 minutes

[Part 1](windows-test.md#part-1-the-15-minutes-that-matter), steps 1 to 12. It says which steps must be right before you go on.

## The rest, in this order

| Block | Where | Time | What |
|---|---|---|---|
| 3 | Mac | 15 minutes | [Stop](device-checks.md#stop), all steps |
| 4 | Windows | 15 minutes | [Files and strangers](windows-test.md#part-6-files-and-strangers-15-minutes) |
| 5 | Both | 20 minutes each | [What it reads, the locked screen, changing displays](device-checks.md#mac-and-windows-button-lists-and-the-locked-screen) |
| 6 | Mac | 5 minutes | [Apps Open PA never touches](device-checks.md#apps-open-pa-never-touches), the other steps |
| 7 | Mac | 10 minutes | [Installing on an account that never had it](device-checks.md#installing-the-app). Before the first release |
| 8 | Windows | 15 minutes | [More tasks and undo](windows-test.md#part-3-more-tasks-and-undo-15-minutes) |
| 9 | Windows | 15 minutes | [Your AI and your key](windows-test.md#part-2-your-ai-and-your-key-15-minutes) |
| 10 | Windows | 15 minutes | [Voice](windows-test.md#part-4-voice-15-minutes) |
| 11 | Mac | 15 minutes | [Permissions after an update](device-checks.md#permissions-after-an-update) |
| 12 | Mac | 20 minutes | [Fixes for Freefall bugs](device-checks.md#fixes-for-freefall-bugs) |
| 13 | Windows | 25 minutes | [Fixes for Freefall bugs](device-checks.md#fixes-for-freefall-bugs-1) |
| 14 | Windows | 15 minutes | [Looks and access](windows-test.md#part-5-looks-and-access-15-minutes) |
| 15 | Mac | 2 minutes | [Saving a receipt](device-checks.md#saving-a-receipt) |
| 16 | Both | 8 hours, mostly waiting | [A working day](device-checks.md#mac-and-windows-a-working-day) |

Not yet: [Stop on Windows](device-checks.md#stop-1) waits until Drive mode opens there, and [a new version](device-checks.md#a-new-version) until after the first release.
