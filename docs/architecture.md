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

A client that supports undo lists `undo` in its capabilities. Without it, nothing is written to the journal and the brain asks as it did before. Existing messages keep their meaning.

Before a changing action:

```
brain -> app  undo.prepare   {id, cmd}                       cmd: the same object as in the action message
app -> brain  undo.prepared  {id, restorable, reason, before, target, facts}
brain -> app  the action, with journal_id: id
app -> brain  the usual result, plus undo: {id, after, outcome, target}
```

- `before` and `after`: the field's text, true or false for a checkbox, or the chosen item's name.
- `restorable`: true only if the app read the old value and knows how to put it back exactly. False for password fields and any value over 100,000 characters.
- Formatted text (`rich`): true only for typing at the cursor, when the Mac app can read how all the text looks. Undo then takes out exactly the typed stretch, and only if every letter and all formatting are still as they were right after. It never sets the whole text. Deleting, replacing or cutting formatted text asks first, because macOS gives other apps no way to put formatting back.
- `target`: `{app, bundle, pid, started, window, role, label, identifier, path}`. `started` is the process start time in seconds since 1970. `path` is the position in the control tree. For an app, `role` is `AXApplication` and `identifier` is its path on disk.
- `facts`: `{role, label, password, rich, search, editor, was_running}`, as the app read them. They feed the fixed classes.
- `outcome`: `done`, `failed` (nothing changed) or `unknown`.
- `target` in the result: only for an app the action opened, because before that it has no process. It is the first `target` again, now with `pid` and `started`. The brain ignores it if anything else in it differs.
- A password field sends no value, no length and no label.
- `undo.prepare` changes nothing. The app answers within 300 ms, or the brain treats the action as not restorable.

To put something back:

```
brain -> app  undo.restore   {id, target, kind, expect, value}      kind: text, toggle, choice, app
app -> brain  undo.restored  {id, outcome, now}                     outcome: undone, conflict, gone, failed
```

The app finds the control by all of `target`, and changes it only if the current value equals `expect`. For `app`, `value` false means quit normally, never force quit. It closes only the exact copy that was opened: same path, process and start time. `expect` and `value` are never null, and with both equal the app only checks.

When the user is asked, the existing messages carry more:

```
brain -> app  confirm.request  + {action_class, action, target, content}
app -> brain  confirm.reply    + {by}                          by: click, key, voice
```

- `action_class`: `no_effect`, `undoable`, `not_undoable` or `unknown`. `action` is the exact action, `target` where it happens, `content` what is typed. A secret or a password field shows `(hidden)`.
- A missing `by` counts as voice.

From the user:

```
app -> brain  undo.request   {scope, task}                   scope: last or task
brain -> app  undo.report    {task, undone, stopped, rows}
brain -> app  receipt.show   {receipt}                       when a task ends, and after an undo
app -> brain  receipt.get    {task}                          answered with receipt.show
brain -> app  undo.recover   {tasks}                         at start, if a task was cut off
app -> brain  undo.keep      {task}
app -> brain  undo.preview   {}                              show the last task's receipt, undo nothing
app -> brain  demo.start     {}                              the demo, without AI or network
```

- `task` in `undo.request` is optional: without it, the last task with something to undo.
- `rows` in `undo.report`: `{action, kind, outcome, reason, ours, now}`. `outcome` is `undone`, `conflict`, `not_possible` or `unknown`. `ours` is what Open PA left there and `now` is what is there. `stopped` is true when something was left as it is.
- `receipt`: `{task, request, outcome, provider, local, sent, started, lines, can_undo, file}`. `outcome` is `finished`, `stopped`, `failed`, `paused`, `interrupted`, `still running` or `not recorded`. `provider` names every service that got something. `sent` counts requests, screenshots, voice recordings, Live and pointer sessions, and is null if the task was cut off. `local` is only about AI services: the task itself may have sent a mail. `started` is in seconds since 1970.
- `file` in a receipt: `{name, text, holds}`, the receipt as plain text for **Save as file**. Keys are hidden in it once more. `holds` says if it has the user's words (`text`) or names of files (`files`); the app says so before it saves.
- `lines` in a receipt: `{text, state, can_undo, approved}`. `state` is `done`, `undone`, `not done` or `unclear`.
- `tasks` in `undo.recover`: a list of receipts.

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

Rows expire after 30 days, also those with an unknown outcome and those in a damaged history that was set aside. Detected secrets are not stored, so those actions are not undoable and ask first.

## Undo

Rows are undone newest first. Before each one, the current value must equal the saved new value. If it doesn't, that change is kept and both values are shown. Older changes to the same thing are kept too, and everything else is still undone. "Undo that" is only ever about the newest change. Spoken, it always asks first and names that change, because speech to text also writes it for other sentences. If it can't be undone, Open PA says so and touches nothing. File undo also checks size, time and file identity, and never overwrites.

## Files

File actions run in the brain, so Mac and Windows share one implementation. Only the Trash and Recycle Bin calls differ. Paths are resolved before the boundary check, links may not leave the named folder, and there is no permanent delete.

## Approval

An approval covers one journal row: action, target, content and screen state. A yes to one file or folder does not cover its folder or what is in it. It works once and expires after 120 seconds. Not undoable actions need a click or a key press, because a voice can come from a video. So does every button the rules do not know, in any language.

## The locked screen

When the screen is locked or another user takes over, a task stops before its next step. No picture, sound or button list is captured or sent, no question can be answered, and nothing that waits in a list starts. A step already sent may finish and is recorded. After unlocking the task stays paused until the user presses Continue, and it looks at the screen again first. A question that was open is asked again. Stop always works, and the receipt and undo stay complete. Live and the microphone go off. The time away counts for no limit. An app without a Continue button (the command-line clients, an undo in the Windows app) stops the task instead. `server/away.py` holds the rule; [the messages](../protocol/README.md#the-locked-screen) come from the app.

## Other programs

`openpa mcp` lets a program such as Claude Code use the running app ([setup](claude-code.md)). It goes through the same gate, limits, journal and receipts. `server/tool_calls.py` holds the only list of what it may do; answering a question and changing a setting are not on it.

- The user says yes to the program first, by click or key. The yes ends with the app session.
- Its words are never the user's: they name no folder, person or app for the limits, so those ask. They can't ask for a restart or a lock.
- It may ask for the user's mode or one that touches less, and it can't name the AI.
- A file command of its own always needs a click or a key, whatever the limits, the mode or the settings say. Hidden folders and settings folders are refused.
- `server/tool_guard.py` refuses lines that would start Open PA or a terminal, type into one (or into a code editor, which has one inside), or touch the settings of Open PA or Claude Code. There is no yes for these. It goes by the program behind the name (the bundle id on a Mac, the file name on Windows), so a renamed terminal is still one. If the app may be a terminal or shows another computer (screen sharing, remote desktop), or Return goes to an app Open PA doesn't know, the user is asked, also with confirmations off.
- It sees only its own tasks and receipts. An undo it asks for needs a click or a key.

## What we defend against

| Threat | Defence | What remains |
|---|---|---|
| A page or email gives the AI orders | Boundary, fixed classes, exact approvals. Tested with hostile screens and an AI that always obeys (`tests/hostile_set.py`) | Undoable changes inside the boundary. A web page can read text typed into its own fields before anything is sent, and undo can't take that back. On a site the user named, a plain word in the path of an address reaches that site without a question |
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
