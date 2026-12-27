# Speech to text

How the default speech to text was picked, and what Open PA does with what it hears. All of it ran on 27 December 2026 on one Mac (Apple M5 Pro, macOS 27.3.1) that was busy with other work. **Every voice here is synthetic** (macOS `say`). No person was recorded and no microphone was used, so nothing here says how well people are heard.

## Choice

- **Mac: macOS dictation** (`DictationTranscriber`, macOS 26 or later), told to expect the undo and cancel phrases. It is on the Mac already, asks no permission, and was the best on short commands and in noise.
- **Windows: Parakeet v3** (int8, ONNX, CPU), a 670 MB download the user agrees to. It was measured on this Mac's processor, not on Windows.

## Engines compared

Recordings played in at once; the time is the whole transcription. 10 voices (US, UK, Australia, Ireland, India, South Africa) say 22 requests and 16 control phrases; 4 of them again with noise 10 dB and 5 dB below the voice.

| Engine | Requests exact | Word errors | Median | Control phrases exact | Median | Requests at 10 / 5 dB | Control at 10 / 5 dB |
|---|---|---|---|---|---|---|---|
| Apple `SpeechTranscriber` | 84.5% | 4.3% | 60 ms | 85.6% | 51 ms | 87.5% / 71.6% | 93.8% / 75.0% |
| Apple dictation | 89.1% | 3.5% | 120 ms | 89.4% | 102 ms | 85.2% / 70.5% | 89.1% / 78.1% |
| **Apple dictation, told what to expect** | 89.1% | 3.4% | 144 ms | **91.9%** | 129 ms | 86.4% / 70.5% | 92.2% / **84.4%** |
| Parakeet v3 int8 | 89.5% | 4.0% | 81 ms | 81.2% | 50 ms | 71.6% / 54.5% | 75.0% / 56.2% |

Parakeet takes 1.2 s to load and up to 1.25 GB of memory. "Exact" counts "Ashok" written "Asha" as wrong.

Not measured: Whisper and Canary (only one model was downloaded for this), and Apple's older `SFSpeechRecognizer`, which needs a permission and is only the last fallback.

## In the app

`openpa-client transcribe` feeds the recordings to the app's own push-to-talk code at the speed they were said. Most of the work is done while the user talks, so the text is there soon after the keys come up. The target was a median under 500 ms.

| Recordings | n | Exact | Word errors | Median after release | 95th percentile |
|---|---|---|---|---|---|
| Requests | 220 | 87.7% | 3.7% | 16 ms | 67 ms |
| Control phrases | 160 | 90.6% | 8.3% | 13 ms | 36 ms |
| Requests, noise 10 dB | 88 | 86.4% | 3.3% | 15 ms | 43 ms |
| Control phrases, noise 10 dB | 64 | 92.2% | 6.0% | 13 ms | 30 ms |
| Requests, noise 5 dB | 88 | 70.5% | 10.9% | 16 ms | 114 ms |
| Control phrases, noise 5 dB | 64 | 84.4% | 13.8% | 13 ms | 95 ms |

## What it then does

`src/openpa/audio/heard.py` decides whether to run a transcript or ask first.

| macOS dictation | n | Right thing runs | Asks | Wrong text runs | Nothing |
|---|---|---|---|---|---|
| Requests | 220 | 87.3% | 5.9% | 6.8% | 0.0% |
| Control phrases | 160 | 92.5% | 6.2% | 0.6% | 0.6% |
| Requests, noise 10 / 5 dB | 88 / 88 | 85.2 / 69.3% | 8.0 / 17.0% | 6.8 / 13.6% | 0 / 0% |
| Control phrases, noise 10 / 5 dB | 64 / 64 | 95.3 / 84.4% | 0 / 3.1% | 3.1 / 6.2% | 1.6 / 6.2% |
| **Control phrases, 8 voices not used for tuning** | 128 | **77.3%** | 15.6% | 3.1% | 3.9% |
| Requests cut at 60% | 220 | - | 67.7% | 31.8% | 0.5% |
| Silence, noise alone | 14 | - | 0% | 0% | 100% |

- The sound-alike lists were written from the mistakes on the first 160 control phrases, so the row with 8 other voices is the fair one. There, "stop" and "cancel" phrases were right 52 times of 56, and "undo" phrases 19 times of 40 with 18 asked about. What was done about that is in the next part.
- Nothing else was taken for an undo or a cancel in these runs, but they hold no words that sound like an undo. The next part does.
- Parakeet on the first 160 control phrases: 85.6% right, 11.2% asked, 3.1% wrong. In noise it twice heard "No" as "Yeah".

## Undo, cut requests and other languages

A second round, with `more_sets.py`. Every table names its recordings:

| Set | Recordings | Used for |
|---|---|---|
| undo dev | 18 voices: 108 undo, 72 stop and cancel, 450 phrases that sound like an undo ("And do that") | finding the cause, writing the lists |
| cut dev | the same voices: 396 requests, 792 cut in the middle | writing the rules |
| undo test | 10 other voices, normal speed and 220 words a minute: 120, 80 and 500 | one measurement at the end |
| cut test | the 10 voices, 24 requests not used before: 240 and 480 cut | one measurement at the end |
| phrases dev | the 18 voices: 16 phrases (288), 34 sentences like them (612), 180 cut | choosing the phrase |
| phrases test | the 10 test voices at 3 speeds: 480, 30 new sentences (900), 300 cut | one measurement at the end |
| task dev | the 18 voices and 17 of other languages, 3 speeds: 8 phrases, 12 sentences | finding the false undos, choosing one phrase |
| close dev / test | 35 voices / 19 never used: 560 and 304 phrases, 2590 and 1406 close sentences, 2520 and 1368 cuts | the rule / one measurement at the end |
| commands dev | 26 voices used before: 12 verbs with 4 texts (1,248), 13 other commands (338), 34 other requests (884) | trying the ideas, writing the rule |
| commands test | 10 voices never used here and 16 used before, all with new sentences: 650, 312 and 884 | one measurement at the end |
| examples dev / test | 18 English voices / the 26 of commands test: 15 phrases / the 6 shown | choosing the phrases / one measurement |
| languages dev / test | 6 languages, no voice in both | the same split |

The 10 test voices are robotic ones, because every natural-sounding English voice on this Mac was already used. Seven of them have a relative in the dev set (Flo UK and Flo US). Read the test as a hard case.

**Why undo is missed.** The ending is right and "undo" is replaced by common words: "I'll do that", "I knew it". So the sound is there and the recognizer prefers ordinary English. On the undo dev set (108):

| Tried | Undo heard |
|---|---|
| Dictation with the expected phrases | 73 |
| The same without them | 67 |
| 400 ms of quiet around the recording | 69 |
| 10% slower / 12% faster | 66 / 67 |
| `SpeechTranscriber` | 47 |
| Dictation for Indian English | 32 |
| Parakeet v3 | 46 |
| Dictation, `SpeechTranscriber` or 12% faster: any of them | 84 |

A custom language model with phrase counts could not be built (`SFSpeechError` 1). So the app runs `SpeechTranscriber` beside dictation when its file is on the Mac, and tries a short recording that could be an undo once more, 12% faster. In this round an undo ran when one of them heard it, the others heard something like it, and none heard "and do that". **That was not safe, see "Close sentences": now a spoken undo always asks.** "Right" in these tables means that the undo was understood.

| Mac, just after a task | n | Right | "Undo that?" | Text shown to fix | Runs as something else | Nothing |
|---|---|---|---|---|---|---|
| Undo, dev, 8 natural-sounding synthetic voices | 48 | 100% | 0 | 0 | 0 | 0 |
| **Undo, test** | 120 | **30.8%** | 50.0% | 12.5% | 6.7% | 0 |
| Undo, test, before this round | 120 | 20.8% | 42.5% | 26.7% | 8.3% | 1.7% |
| Undo, test, Parakeet v3 (Windows) | 120 | 2.5% | 70.8% | 19.2% | 7.5% | 0 |
| Stop and cancel, test | 80 | 93.8% | 0 | 0 | 6.2% | 0 |

- **The goals were right at least 85% and right or asked at least 95%. The test gave 30.8% and 93.3%, so both were missed.** The change made after reading it (see cut requests) would give 95.0% on the same recordings, which proves nothing about new ones.
- **False undos on this set of 500 sound-alikes of "undo": 0** (before: 6; Parakeet: 0, before: 15). The price is a question: 203 of the 500 got "Undo that?" just after a task, 113 otherwise. The set holds only phrases chosen to sound like it.
- A second pass takes time: median 243 ms for an undo and 110 ms for a stop, with the file given at once.

**A phrase that is heard.** The single word "undo" stays hard, so 16 longer ways to say it were measured: on the 18 dev voices, then once on new recordings by the 10 test voices at three speeds (normal, 150 and 220 words a minute). The rules and the choice were fixed before that. The test sentences are new, the test voices had been used once before, for other phrases.

| Mac, transcript is exactly the phrase | Dev (18) | **Test (30)** |
|---|---|---|
| **Roll back the last task** | 18 | **30** |
| Reverse the last task | 17 | 28 |
| Put everything back | 15 | 23 |
| Undo the last task | 16 | 20 |
| Reverse that | 15 | 19 |
| Put it back | 12 | 13 |
| Undo that | 14 | 11 |
| Put that back | 8 | 11 |
| Undo everything | 14 | 6 |
| Open PA, undo that | 9 | 5 |
| Take it back | 11 | 4 |
| Roll that back | 6 | 4 |
| Undo my last task | 9 | 3 |
| Open PA, undo | 8 | 2 |
| Take that back | 8 | 2 |
| Revert that | 6 | 1 |

- The app teaches **"roll back the last task"**. "Reverse the last task" and "undo the last task" do the same. Dictation is told to expect these three; telling it "take that back" made it hear that in "take that bag".
- **All of these are synthetic voices.**
- False undos on the phrases test set: 0 of its 900 sentences and 0 of its 300 cut ones. **That set was too easy: it had no sentence that starts like a phrase and ends otherwise. "Close sentences" below has them, and there it went wrong.**
- "Put everything back", "take it back" and the like are not undo phrases, however well they are heard: "Take it back | to the store" cut short is the same words. On the dev set 41 of 47 such mix-ups were cut sentences.
- Parakeet v3 (Windows), exactly heard and undone: "roll back the last task" 15 of 18 dev, **19 of 30 test**; "reverse the last task" 16 and **25**; "undo that" 8 and 0. On that same easy set 0 false undos. It is not told what to expect. "Close sentences" compares the two on new recordings.
- The question after a sound-alike of "undo" (203 of 500 above) stays as frequent. It is now quiet: a few words beside the pointer for some seconds, no window, no keyboard taken, the draft untouched.

**Close sentences.** `more_sets.py close`: for each accepted phrase, sentences with the same start and another ending ("Roll back the last update"), sentences that sound like it ("Rehearse the last task", "Reverse the last ask"), and the phrase inside a longer request, which is also cut early and late. Dev: the 18 English voices and 17 of other languages reading English. Test: 19 synthetic voices of other languages that had never been used here, new sentences, two speeds, scored once. The rule and the phrase were fixed before that.

| Undone without a question, just after a task | Old rule, dev | Old rule, **test** | Now, **test** |
|---|---|---|---|
| Roll back the last task | 265 of 1120 | 89 of 608 | **0** |
| Reverse the last task | 88 of 700 | 27 of 380 | **0** |
| Undo the last task | 54 of 630 | 29 of 418 | **0** |
| Undo everything | 21 of 490 | 10 of 190 | **0** |
| Undo the last one | 8 of 490 | 8 of 266 | **0** |
| Undo that | 16 of 770 | 13 of 418 | **0** |
| Undo it | 7 of 420 | 6 of 228 | **0** |
| Undo | 37 of 490 | 24 of 266 | **0** |
| All, Mac | 496 of 5110 | **206 of 2774** | **0** |
| All, Parakeet v3 (Windows) | 101 of 5110 | 7 of 2774 | **0** |

"Now" is measured with every different transcript through the real server, each question answered with no.

The price, on the same test recordings, just after a task (at other times it asks less):

| **Test** | n | Shows the change and asks | Quiet "Undo that?" or text to fix | No question |
|---|---|---|---|---|
| Close sentences, Mac | 2774 | 62 | 863 | 1849 |
| Close sentences, Parakeet v3 | 2774 | 15 | 212 | 2547 |
| Real undo phrases, Mac | 304 | 101 | 126 | **77 missed** |
| Real undo phrases, Parakeet v3 | 304 | 66 | 63 | **175 missed** |

- **The hints were the main cause.** Dictation that expects "roll back the last task" wrote it for 55 of 105 "Roll back the last update of the app"; without the hint 0. "Rehearse the last task": 27, without 4.
- **Agreement does not make it safe.** Without hints, dictation and `SpeechTranscriber` agreed on "Reverse the last task" in 22 of 210 cuts of "Reverse the last task list". Parakeet v3 and Whisper large-v3 Turbo, two models Open PA offers on Windows, agreed on a wrong undo in 126 of 5110 on dev and 20 of 2774 on test ("Undo everything | in the third column"). The sound is the phrase itself. Whisper was run from another build of the same model; Whisper Small and the other pairs are not measured.
- **So a spoken undo always asks**, on every system, and names the change. The hinted words only lead to a question. When no other recognizer heard an undo it is the quiet one.
- The other expected phrases can only stop, show the receipt or be the name alone (`tests/test_spoken_undo_asks.py` reads the list from the app).

**One phrase for both systems: "roll back the last task".** Understood, so that a question appears:

| | Mac, dev (175) | Parakeet, dev (175) | Mac, **test** (38) | Parakeet, **test** (38) |
|---|---|---|---|---|
| **Roll back the last task** | 148 | 105 | **26** | **18** |
| Reverse the last task | 121 | 115 | 18 | 17 |
| Undo the last task | 134 | 49 | 31 | 8 |

On dev it was clearly better on the Mac (p < 0.001) and the small lead of "reverse" on Parakeet may be chance (p = 0.14). On the test "undo the last task" did better on the Mac and much worse on Parakeet. These voices read English with another accent; most miss often.

**Cut requests.** A command without its object, place or content now asks ("Move the file", "Remind me at 4:30").

| Cut requests that run | Before | After |
|---|---|---|
| Cut dev (792) | 27.1% | 15.0% |
| **Cut test (480)** | **15.2%** | **17.1%** |

- **The rules did not carry over to new requests.** On the same test transcripts the old rules let 93 run and the new ones 82. The recordings now end with 200 ms of quiet, so that the last word is not lost, and that also completes a cut word.
- Reading the test showed that the other recognizer often keeps the last word ("Share this document with"). Using that brings the dev set to 12.4% and this test to 13.5%. The second number is not independent any more.
- What the 65 would do: 14 look something up, 14 send, share or delete, 6 are the whole request, 31 act in another way ("Close all the tabs", "Change the title").
- **What they can do without a question.** 198 texts (every different transcript of a cut request that runs, from both sets and both recognizers, and every word-by-word cut of the 46 requests) went through the real server, each followed by 8 kinds of next step that can't be undone (send, delete, an unknown button, close, Return, drag, type and send, open), in 2 apps, with every question answered no. **Ran without a question and can't be undone: 0.** A spoken command that needs no AI ("Click", "Type hello", "Press delete") did skip the question; now it asks as well when it can't be undone. This holds for an app with undo; without it (Windows today) only the older safety check asks. `tests/test_cut_requests.py` keeps it so.
- None of the rules asked about a complete request that ran before in the dev or the test set, except four in dev.

**Other languages**, Parakeet v3, test set. No Apple dictation file for them is on this Mac, so **the Mac default is not tested in any language but English.**

| Language | Undo right / asked or shown | n | Cut requests that run | n |
|---|---|---|---|---|
| Spanish | 1 / 20 | 25 | 5 | 25 |
| French | 6 / 13 | 20 | 1 | 25 |
| German | 6 / 8 | 16 | 1 | 24 |
| Italian | 6 / 6 | 12 | 2 | 20 |
| Portuguese | 4 / 14 | 20 | 3 | 30 |
| Dutch (one voice) | 1 / 2 | 3 | 0 | 6 |

Before, no undo in these languages ran as one. Parakeet often writes nonsense for the robotic voices here ("Necessarily" for "Deshacer"), so these numbers say little about people. In any other language Open PA asks below 0.6 instead of 0.4; that is a cautious guess, not a measurement.

**Secrets.** 9 sentences with made-up passwords, PINs and card numbers, 4 voices, both recognizers: a password came out as several words, a PIN as "40 417", a card number with commas or a digit missing. The rule that keeps such words out of files hid one word only; it now hides all of these. Not caught: "Tied my password Hunter too", where "type" itself was misheard.

## When it asks

- The least sure word is below 0.4. That stops 42% of wrong dictation transcripts and 1.2% of right ones (Parakeet 51% and 2.5%).
- The words end where an English sentence cannot ("Send an email to").
- The voice is still loud in the last 30 ms. Keys let go right at the end of the last word: 0.5% asked for nothing. 30 ms too early: 10.8%. In the middle of the request: 61 to 70%.

## From sound to action, with no network

`python scripts/offline_voice.py` takes recordings through speech to text, an instant command or a planner, a simulated app, the receipt, and "Roll back the last task" in the same voice with one key as the yes. macOS refuses every connection of its processes but loopback; the command proves that first and last with calls that must fail, and asks macOS that its own speech process may not use the network either. `tests/test_offline_voice.py` runs a short form.

**Synthetic voices, busy Mac**: 10 voices (US, UK, Australia, Ireland, South Africa, two Indian; Hindi, Tamil and Dutch voices reading English), 8 phrases each. All of these voices were used before to choose rules, so this is no unseen test.

| | Mac dictation | Parakeet v3, as on Windows |
|---|---|---|
| Instant commands: right action | 48 of 60 | 47 of 60 |
| Wrong action (another text typed: "pillow world") | 1 | 2 |
| Shown to fix or confirm | 3 | 5 |
| Went to the planner as other words | 8 | 6 |
| Planned requests: the needed words heard, action done | 18 of 20 | 18 of 20 |
| Receipt right, when the action was | 66 of 66 | 65 of 65 |
| "Roll back the last task": change shown, asked | 42 of 48 | 43 of 47 |
| The same, quiet "Undo that?" | 6 | 0 |
| As before after the yes | 48 of 48 | 43 of 43 |

| Median ms (most) | Mac dictation | Parakeet v3 |
|---|---|---|
| Release of the keys to text | 44 (235) | in the next line |
| Text (Parakeet: end of sound) to an instant command | 8 (55) | 57 (606, the first one loads the model) |
| To the undo question | 2 (4) | 66 (105) |
| Yes to undone | 5 (9) | 5 (19) |

**The planner here is a stand-in server that writes the right plan.** A planner must read pictures, and no such model was in Ollama on this Mac; nothing was downloaded. `--planner auto` uses one when it is there.

The one local model there, gemma3:1b, reads no pictures. Run through a real Ollama without them, which the app does not offer, it got 0 of the 20 planned requests right: 11 stopped after 6 turns, 7 typed "1", 2 were asked about before. That is this model, not the way there.

Dictation in Dutch, Hindi and Tamil is not measured: this Mac does not have their speech files, and nothing was downloaded.

## Commands without a model

"Type hello world", "Scroll down" and the like run at once, so a misheard one either does something else or goes to the model as odd words ("Tight hello world"). `more_sets.py commands`, scored through the brain's own session by `evaluate_commands.py`. All voices are synthetic, on a busy Mac.

What was tried on the dev set:

| Idea | Result | Used |
|---|---|---|
| "Write" as another verb | heard right 34 of 104 times on macOS and 3 on Parakeet (it writes "Right"); "Type" 65 and 57 | no |
| "Dictate", "Enter", "Insert" | "Dictate" about the same as "Type" (64 and 66 of 104), the others worse | no |
| Telling macOS to expect the commands | "Type" 64 of 104 right with and without, one more wrong text. "Next tab" 11 to 19 of 26, "Page down" 16 to 20, but also "Press return", which can send something | no |
| Asking when the words only sound like a command, or the other recognizer heard one | most of those commands become one press of Return | yes |
| Asking about words to type that are less than 0.5 sure | "Type": 5 wrong texts become 2 on macOS for 1 right one asked about; on Parakeet 6 become 5 for 6. "Please type" on Parakeet: 8 become 7 for 8 | yes |

The confidence is not steady: macOS gave the same file 0.54 to 0.64 in 24 tries. So a right "Type hello world" is sometimes asked about.

"Type out hello world" typed the word "out" too, 68 of 104 times on Parakeet. It goes to the model now.

The rule was fixed (commit acb3337), then scored once. "One click": the question already has the right command. After the first look the scorer, not the rule, was corrected: it had counted "10 minutes" for "ten minutes" and the capital in "Maria" as wrong, before and after alike.

| Test, commands | | Right | One click | Asked | To the model as heard | Wrong | No words |
|---|---|---|---|---|---|---|---|
| macOS, 16 voices used before, 272 | before | 173 | 10 | 32 | 51 | 6 | 0 |
| | after | 172 | 31 | 28 | 35 | 6 | 0 |
| macOS, 10 unseen voices, 170 | before | 57 | 5 | 65 | 40 | 3 | 0 |
| | after | 55 | 15 | 64 | 33 | 3 | 0 |
| Parakeet, 16 voices used before, 272 | before | 189 | 12 | 24 | 46 | 0 | 1 |
| | after | 187 | 20 | 24 | 40 | 0 | 1 |
| Parakeet, 10 unseen voices, 170 | before | 49 | 2 | 86 | 26 | 5 | 2 |
| | after | 48 | 5 | 88 | 22 | 5 | 2 |

So the rule does not make more commands run by themselves: it turns requests with odd words into a question with the right answer. Of the 442, 16 say "Type nice to meet you" with voices used before and 10 with unseen ones; "to" sends those to the model on purpose.

The 884 other requests: a command nobody said, 13 before and 12 after on macOS, 2 and 2 on Parakeet, nearly all "Open the bank account", which finds no app and goes on to the model. Questions: 347 and 359, 239 and 253. The unseen voices speak another language and read English with its sounds (no English voice was left), so read them as a very hard accent.

The same ten voices and six commands as in the table of "From sound to action", run again with the rule: right 48 and 46 of 60 (were 48 and 47), wrong 1 and 2 (the same), a question 5 and 11 (3 and 5), to the model as other words 6 and 1 (8 and 6).

**What the app shows.** "What can I say?" lists six phrases, chosen on dev. Test, right or one click, of 16 voices used before and 10 unseen; no other command ran but twice "Open calculator" from an unseen voice on Parakeet ("Open salator").

| | macOS, 16 | Parakeet, 16 | macOS, unseen 10 | Parakeet, unseen 10 |
|---|---|---|---|---|
| Scroll down | 16 | 16 | 6 | 4 |
| Open calculator | 15 | 15 | 5 | 3 |
| Take a screenshot | 16 | 16 | 5 | 0 |
| Turn the volume down | 16 | 14 | 7 | 5 |
| Type sounds good | 16 | 15 | 2 | 2 |
| Roll back the last task | 16 | 13 | 7 | 4 |

## Run it again

```sh
python benchmarks/speech/generate.py OUT          # needs numpy and the macOS voices
cd app && swift build --product openpa-client
ls OUT/*.wav | xargs .build/debug/openpa-client transcribe > results.jsonl
python benchmarks/speech/evaluate.py OUT/set.json results.jsonl
python benchmarks/speech/more_sets.py undo dev OUT2      # or close, task, ...; then transcribe the same way
python benchmarks/speech/evaluate_more.py OUT2/set.json results2.jsonl
python benchmarks/speech/more_sets.py commands dev OUT3  # or examples
python benchmarks/speech/evaluate_commands.py OUT3/set.json results3.jsonl
python scripts/offline_voice.py --engine mac              # or parakeet; from sound to undo, no network
```
