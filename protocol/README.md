# Open PA protocol

`openpa-protocol.v1.json` is the client-brain wire contract as JSON Schema
(draft 2020-12). One WebSocket per session at `ws://127.0.0.1:8765/v1/session`.
Each text frame is one JSON envelope `{type, id, session, ts, data}` and
validates against the schema; binary frames carry media with a 13-byte header
(`x-media`).

## What the file holds

- `$defs/Envelope`: the envelope, the list of event types, and which `data`
  schema each type uses. Brain frames always carry `id`, `session` and `ts`.
- One `$defs` entry per payload, with `x-events` (the event names that use it),
  `x-direction` (`client-to-brain` or `brain-to-client`), `x-swift` (the
  Swift type) and `examples`.
- `x-media`, `x-modes` (`dry-run` is the default), `x-capabilities`,
  `x-client-errors` and `x-observed-via`: the enumerations clients share.
- `x-draw`: drawing on screen (shapes, ink, the answer card): the lines, options,
  limits and user controls. The macOS client implements it; Windows and Linux
  are marked TODO there and do not send the `draw` capability yet.

Unknown fields are rejected (`additionalProperties: false`), so a field added
on one side and not here fails the tests.

## Who checks it

| Implementation | Test |
|---|---|
| Python brain | `tests/test_protocol_spec.py`: the events the brain receives and emits match the spec, emitted keyword fields are known, every frame of a fake dry-run session validates, the media header and modes match |
| Swift client | `tests/test_protocol_spec.py` reads `Protocol.swift` (events, fields, JSON types, what may be null); `ProtocolSpecTests.swift` decodes every example into the Swift types |
| Rust clients | `clients/core/tests/spec.rs`: events, media header, modes, client payload keys, brain examples parse |
| Rust brain | `clients/protocol/tests/spec.rs`: every client example decodes for each of its events, every payload accepts all of its schema's properties and rejects unknown ones |

`make test-protocol` runs all four.

## Changing the protocol

1. Edit the schema first, with an example for any new payload.
2. Update the brain, the Swift client and `clients/protocol/src/` (`lib.rs`
   for the clients, `brain.rs` for what the brain receives).
3. `make test-protocol`. A new optional field keeps v1; removing or renaming a
   field, or changing what a field means, needs v2 at a new path.

## Rules every client keeps

- Dry-run is the default mode: plan every event, post nothing.
- Guide mode never acts: the client itself refuses every input-posting line
  (click, press, type, element lines) in a guide session, whatever the brain sends.
- `session.create.platform` (`macos`, `windows`, `linux`; absent: the brain
  assumes its own OS) tells the brain which keyboard to plan for: ctrl
  shortcuts on Windows and Linux, where `cmd` is the Windows or Super key.
- Full-screen capture is the default; Private mode binds to one app instance
  (pid plus start time) and fails closed (no window, no frame; a foreign frame
  or a reused pid stops capture for good).
- With a target app, Accessibility reads only that target. Without one (the
  whole screen is shared), a client that says `ax.front` reads the app in
  front: never itself, never a password manager it hides, and only what no
  other window covers. A line on one of those elements runs only in the
  process it was read from. Secure text fields and everything
  under them are never read or listed. Another app's name never goes to the
  brain when one app is shared (`client.state.frontmost_app` is then the
  target's name or null).
- Esc twice stops everything (`computer.input.nack` with scope `escape`). A client
  that draws clears its drawings on one Esc and says so (`draw.event` cleared).
- Drawings never post input and are never drawn over a password field.
- A client without UI denies every `confirm.request`.
- The brain listens on loopback only unless the user opts into a remote brain.

## Undo and receipts

A client that lists `undo` in `session.create.capabilities` (and sees
`session.created.undo == true`) gets the messages below. Any other client gets
none of them, and works as before. The design is in `docs/architecture.md`.

| Message | Direction | When |
|---|---|---|
| `undo.prepare` / `undo.prepared` | brain asks | Before a line that may change something. Read only. Answer within 300 ms, or it counts as "can't be put back". It comes again with the same id after the user said yes, to check that nothing moved. |
| `computer.commands` with `journal_id` | brain to client | The result then carries `undo`: `{id, outcome, after}`. For an app it opened also `target`, now with `pid` and `started`. |
| `confirm.request` with `action_class`, `action`, `target`, `content` | brain to client | Show exactly this. A client in another language shows `parts` in place of `action`; the exact command in it stays as it is. |
| `confirm.reply` with `by` | client to brain | `click`, `key` or `voice`. Missing counts as voice, which is not enough for `not_undoable`. |
| `undo.request` | client to brain | `last`, or a whole `task`. A running task stops first. With `ask_old`, a change more than an hour old is asked about first. |
| `undo.restore` / `undo.restored` | brain asks | Put `value` back only if the target is the same and its value equals `expect`. With `expect` equal to `value` it is only a check: write nothing. |
| `undo.report`, `receipt.show` | brain to client | The end of every undo; the end of every task. |
| `undo.recover` | brain to client | After `session.created`, when a task was cut off. Answer with `undo.request`, `undo.keep` or `task.again`. |
| `task.again` | client to brain | The user chose "Start again" on a cut-off task that has `again: true`. Answered with `undo.recover` and the tasks that are left (maybe none), or with `error` code `undo` and why; then the offer stays. |
| `receipt.get` | client to brain | Show a task's receipt again. |
| `undo.preview` | client to brain | The undo shortcut: show what the last task changed. Answered with `receipt.show`, or `error` code `undo` when there is nothing. Changes nothing. |
| `demo.start` | client to brain | The demo: a sample folder, no AI, no network. |

**Start again.** Send `task.again` only for the user's own click, never by
itself. The brain keeps what it needs; the client sends only the task's name.
`again_in` says the mode and app it ran in, for a client that opens a session
per task: it waits for `undo.recover` in the new session, then sends
`task.again`. It starts from the beginning with the user's own words, never with the lines of
the receipt (they may hold text from the screen), after a fresh picture. It is
refused in another mode or app than before, while something else runs and while
the screen is locked. Not offered: a task of another program, a routine or one
short command, a request that held a secret, and a task from an older brain.
Every earlier yes is gone. When a line is `unclear`, say so before the button:
then every change of the new run asks first, also with confirmations off. A
message is never sent again without a question.

**The undo shortcut.** One key combination, from any app, never undoes
anything by itself. It sends `undo.preview` and shows that receipt with the
keyboard on it. A second, different key (Return) or a click then sends
`undo.request` with `scope: "task"`, that receipt's `task` and `ask_old: true`.
Return counts only after 0.7 s and when it is not a held key; pressing the
shortcut again, or typing anything else, never confirms. Esc closes.
The Mac default is Control+Shift+Command+Z, the Windows one
Ctrl+Alt+Shift+Backspace (Ctrl+Alt with a letter is AltGr, which types).

**A spoken undo always asks** with `confirm.request`, naming the newest change,
also when speech to text is sure: it writes an undo for other sentences too.
Only a click or a key answers. Words that were typed or edited do not ask.

## The locked screen

Any client that can tell sends `screen.lock {locked}` when the screen is locked
or another user takes over, and when the user is back.

| Message | Direction | When |
|---|---|---|
| `screen.lock` | client to brain | `locked: true` at once, also right after `session.created` when the screen is already locked. |
| `task.hold` | brain to client | `locked`, then `paused` when the user is back (show Continue and Stop), then `none`. |
| `task.continue` | client to brain | The user pressed Continue. Only then does the task go on, with a picture sent after it. |

While locked the client sends no picture, sound, element list or answer. It
answers a command with an error that starts with `held:`, which means nothing
ran. The brain asks no question, takes none as answered (open ones are asked
again later) and starts nothing; other events get the error `screen_locked`.
Stop, the receipt and the result of a step already sent still go through. A
client with no Continue button stops the task instead.

Three rules a client must keep: never send a password field's value, label or
length; never press, type or force anything to restore beyond the one named
control; and say `unknown` when it can't tell if an action happened, because
the brain then never sends it again.

`error` codes: `undo_history` (the history was damaged or can't be saved),
`needs_click` (a spoken yes was not enough), `changed` (files changed while the
user was asked), `undo_busy`, `undo` and `demo`.

## Speech

An app can turn a push to talk into text itself (Open PA for Mac does) or send
the sound. Its own text goes in `input.text.append` with `spoken: true`, and
with `confidence` (0 to 1, the least sure word), `clipped` (the recording was
cut), `alternatives` (what other recognizers on the computer wrote for the same
recording) and `pointer` (where it was as the keys came up). A recording goes as
audio frames, then `input.audio.end` with the same `pointer` and `clipped`.
The brain treats both the same way. When a recording might be an undo and the
brain is not sure, it also asks a second speech model already on the computer.
That model only decides which question is shown. The undo waits for a click or a
key either way.

A client that advertises `speech.heard` in `session.create` gets that event
for each push to talk. `run`: the task starts, and the text can be shown.
`cut` (the sentence stops in the middle) and `unsure` (a word the recognizer
was not sure of, or one that only sounds like a command): nothing runs until the
user edits or confirms the text. With `heard`, `text` is what those words
probably meant ("Tight hello world": "type hello world"), ready to run or edit.
For an undo or a cancel, ask "Undo that?" beside the pointer. Mostly it was not one, so
that question never takes the keyboard, never touches a draft and goes away by
itself (8 s on the Mac); the undo shortcut or a button answers it. A client
without `speech.heard` gets an `error` that asks to say it again. "Stop" is never questioned.
"And do that" only ever asks, whatever the client reports.

`input.text.append` with `corrects: true` replaces the last spoken request: the
brain stops the task it started, if that still runs, and does the new one.

An empty audio frame on the audio channel only says that the user began to
talk, so the brain can get its model ready. It carries no sound.

## Saved routines

A client that owns local routines advertises `routines` in `session.create`.
Wait for `session.created.routines == true` before sending `routines.set`.
That message replaces the named plans in this session only. An empty list
clears them. Registration never starts a task or reads another client's files.

In Private mode, the last `task.updated` for a successful, user-started
planner task can include a `routine` candidate. Offer it for review before
saving. A done status alone is insufficient. Each step names a role and
label, or explicitly returns control to the planner. A search step references
a one-based word in the original request. No element numbers, coordinates,
field values or raw typing commands belong in a routine. A single left click
can become a press on the named element under it. For other gestures the
element, when known, is only a hint for the planner.

The user can type or say `run <name>` in the same target app. An explicit Run
button sets `input.text.append.routine_only` to reject a missing routine
instead of treating the stale name as a new request. A unique,
enabled target in the current table goes through normal safety checks,
confirmation and client acknowledgment. Each following step waits for a
screen captured after the previous action, even if the pixels look the same.
For clients without capture timestamps, a frame received after acknowledgment
can serve as the fresh observation. If no fresh screen arrives, replay stops. An
unresolved step on a fresh screen passes the original request and progress to
the configured planner. A denial, a stop or an uncertain acknowledgment ends
the run. Guide never acts. Clients without this capability keep the ordinary task flow.

The Mac app can start a routine at a set time. To the brain it is the same request;
the app answers its first question with no and stops, because nobody asked for
the task at that moment.

## AI providers

The messages for the apps' AI settings screen. The Mac and the
Windows app use them (the flow is below).

The brain uses the user's list when it is started with `--app-provider
routes:` (the command line: `--provider routes:`; `session.created.provider`
is then `routes:`). An app always starts it that way. With any other provider
the list can be edited but is not used, and its consent and limits do not apply.

| Client sends | Brain answers |
|---|---|
| `providers.list` | `providers.state` |
| `providers.set` (`id` with settings, or `order`) | `providers.state` |
| `providers.consent` (`id`, `receiver`, `accept`) | `providers.state` |
| `providers.check` (`id`; `ask` for one short question to ChatGPT, only on a press) | `providers.checked`, then `providers.state` |
| `ollama.pull` (`model`, `agreed_gb`), `ollama.cancel` | `ollama.progress` |

- Only the app that started the brain may send them (its owner token). Anyone
  else, and any wrong value, gets `error` with code `providers`.
- No message holds a key, in either direction. The app keeps keys in the
  computer's own key store and gives them to the brain in its environment, one
  for every provider the user allowed and no other; `has_key` says whether one
  arrived.
- `receiver` names who gets the data. The user must read it before a yes,
  and the app sends it back unchanged. When it changes (another address,
  another Gemini tier) the old yes no longer counts.
- `voice` lists hosted speech to text (`speech:openai`) and Live
  (`live:gemini`). A company gets the voice only when the user picked it by
  name (the brain's `stt` setting; `in_use`) and allowed it here. Speech runs
  on this computer by default. Each has its own yes, sent with `providers.consent`; a yes
  for the screen is not a yes for the voice. Without it speech answers `error`
  code `audio` (with `speech_fallback`, so the app can use speech on this
  computer), and Live answers `live.state` with `on: false` and the reason.
- A paid provider needs `usd_per_day` and a price. `price_from: null` means
  the user must enter `usd_in` and `usd_out`.
- `error` with code `paused`: the task's AI ran out or failed after the task
  had started. What it did is kept for 48 hours. Send `task.activate` with the
  same task, or the same request again, to go on.
- `providers.notice` needs the `providers` capability in `session.create`.

## How a task ended

A client that sends the capability `task.outcome` gets `outcome` on
`task.updated` once a task has finished: `completed`, `stopped`, or
`needs_input` when it ended on a question to the user. The question is the last
note. The run is over; the user answers with a new request. Closing the task
settles the question. Active and queued tasks have no `outcome`.

## Words in the picture

A client that sends the capability `screen.text` may get `screen.text.get` and
answers with `screen.text`: the words in the frame it sent, read on this
computer. The brain asks only when the AI gets no pictures and the app in front
lists fewer than five named controls. The words are untrusted, name no control
and never make a click safe. The Mac app has it; the Windows app does not yet.

## Reminders

A client that sends the capability `reminders` gets `reminder.ask` and answers
with `reminder.answer`. The system keeps and rings the reminder, because the
app is connected only while a task runs. Every reminder is in the undo history,
and undo sends `cancel`. If no answer comes, the brain sends `cancel` too. The
Mac app has it; the Windows app does not yet.

### The settings connection

`session.create` with `purpose: "settings"` (and the owner proof) opens a
connection that takes only the messages above. It has no screen, voice, task
or control channel, so it may open before the user has allowed any company.
The task session opens as before, after the user said what may be sent.

### What a settings screen does, step by step

1. Start the brain with `--app-provider routes:` and the keys of the allowed
   providers (none on the first start). Open the settings connection and send
   `providers.list`.
2. Draw `routes` in their order. The active AI is the first with `ready: true`:
   show "on this computer" when `leaves_computer` is false, else its company.
   Show `status` in words and `warning` whenever it is not empty.
3. Turn one on: `providers.set` with `id`, `enabled: true`. Move one:
   `providers.set` with the whole `order`.
4. Ask for the yes: show `receiver` word for word with an Allow button, then
   send `providers.consent`. Never send it for the user.
5. A new key: check it (the app itself, or `providers.check` once the brain
   has it), save it in the key store, and only after the yes start the brain
   again with it. Start again only when the set of keys changes and no task
   runs. After a yes is taken back, start again without that key. A key that
   can't be checked for free (Vercel) says "Saved, not checked".
6. Paid keys: ask for `usd_per_day`; ask for `usd_in` and `usd_out` when
   `price_from` is null.
7. Requests left today: `requests_per_day - requests_today`, only when
   `requests_per_day` is not null. Today's cost: `usd_today` of `usd_per_day`.
8. Ollama: `providers.check` with `ollama`. Show `models` and `suggested`; a
   download starts only after the user saw and agreed to `size_gb`
   (`agreed_gb`). Show `ollama.progress`; Cancel sends `ollama.cancel`. The
   check again after `done` turns the model into a choice (`providers.set`
   with `model`).
9. An older app's saved choice becomes `providers.set` (enabled, model, first
   in `order`) once. It never becomes a `providers.consent`: the user is asked.
