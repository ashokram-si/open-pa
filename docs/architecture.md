# How Open PA works

Design for v0.1. It describes what we are building; parts marked **new** do not exist yet.

## Parts

| Part | Language | Job |
|---|---|---|
| Mac app | Swift | Window, microphone, screen reading, clicks and typing, stop key |
| Windows app | Rust, Tauri | The same, on Windows |
| Brain | Python, bundled | Talks to the AI, decides what needs a yes, keeps the journal, moves files |

The app starts the brain. They talk over a WebSocket on this computer only, and the brain rejects any client that can't prove it is the app that started it. Nothing listens on the network.

We keep all three languages in v1. A rewrite would cost weeks and give users nothing.

## The life of one action (**new** steps in bold)

1. The AI proposes a typed action, such as `press #12`. It never gets a shell.
2. **Class.** Fixed code puts it in a class: no effect, undoable, not undoable or unknown.
3. **Boundary.** Fixed code checks it stays within the apps, folders and people the user named.
4. Existing hard blocks still apply and always win.
5. **Prepare.** The brain writes the intent to the journal. The app reads the current value and returns it. The brain saves that before anything changes.
6. Not undoable and unknown actions ask the user. So does an undoable action whose old value could not be saved.
7. The app checks the target is still the same, then acts.
8. **Record.** The app returns the new value. The brain marks the row done, failed or unknown.
9. **Receipt.** Built from the journal when the task ends, never from what the AI says it did.

An action with an unknown outcome is never retried automatically.

## New messages

Existing messages keep their meaning. Both apps and the brain must support these before any action runs.

| Message | From | Carries |
|---|---|---|
| `action.prepare` | brain | `journal_id`, action, target identity |
| `action.prepared` | app | `journal_id`, `before`, `target`, `restorable`, `reason` |
| `action.commit` | brain | `journal_id`, approval id if one was needed |
| `action.result` | app | `journal_id`, `after`, `outcome`: done, failed or unknown |
| `undo.request` | app | `scope`: last or task, `task_id` |
| `undo.result` | brain | per row: undone, conflict, not possible |
| `receipt.show` | brain | the finished receipt |

`target` is process id and start time, window, control role, label and position in the tree. An index alone is never enough.

Password fields return `restorable: false` and no value.

## Classes

| Action | Class |
|---|---|
| Move pointer, scroll, wait, look, speak, draw | No effect |
| Type in a field whose old text was saved | Undoable |
| Checkbox, tab or list choice | Undoable |
| Open an app that was not running | Undoable |
| Create, move, rename, copy or trash a file | Undoable |
| Press a button named send, post, pay, delete or similar | Not undoable |
| Enter in a chat, mail or form field | Not undoable |
| Rich text, a click on a bare screen position, a drag | Unknown |
| Anything not listed | Unknown |

The AI can make a class stricter. It can never relax one.

## Journal

One SQLite file, readable only by the user. Each row holds the task, action, class, target, old and new value, approval, outcome, time and a hash of the row before it. The hash shows accidental or casual edits. It does not stop someone who controls the computer.

Rows expire after 30 days by default. Detected secrets are not stored, so those actions are not undoable and ask first.

## Undo

Rows are undone newest first. Before each one, the current value must equal the saved new value. If it doesn't, undo stops and shows both. File undo also checks size, time and file identity, and never overwrites.

## Files

File actions run in the brain, so Mac and Windows share one implementation. Only the Trash and Recycle Bin calls differ. Paths are resolved before the boundary check, links may not leave the named folder, and there is no permanent delete.

## Approval

An approval covers one journal row: action, target, content and screen state. It works once and expires after 120 seconds. Not undoable actions need a click or a key press, because a voice can come from a video.

## What we defend against

| Threat | Defence | What remains |
|---|---|---|
| A page or email gives the AI orders | Boundary, fixed classes, exact approvals | Undoable changes inside the boundary |
| The AI misreads the screen | Named controls first, check before and after | Wrong but undoable steps |
| Another program talks to the brain | Owner proof on a local-only socket | Malware running as the same user |
| A leaked API key | Keychain or Credential Manager, never logged | Malware running as the same user |
| A crash halfway | Journal written before acting | One action may be marked unknown |
| The AI provider sees private content | Consent screen, text first, hidden password fields, Ollama | Whatever is needed for the task goes to a cloud provider |

We do not claim to stop malware, a person at the unlocked computer, or every trick aimed at the AI.

## Speed budgets

Measured against the untouched Freefall base on the same machine.

| Measure | Budget |
|---|---|
| Median step in the stub test | 30% lower |
| Instant command | under 50 ms |
| Prepare and record, both together | under 10 ms |
| Stop | under 200 ms |
