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

A custom language model with phrase counts could not be built (`SFSpeechError` 1). So the app runs `SpeechTranscriber` beside dictation when its file is on the Mac, and tries a short recording that could be an undo once more, 12% faster. An undo runs only when one of them heard it, the others heard something like it, and none heard "and do that".

| Mac, just after a task | n | Right | "Undo that?" | Text shown to fix | Runs as something else | Nothing |
|---|---|---|---|---|---|---|
| Undo, dev, 8 natural-sounding synthetic voices | 48 | 100% | 0 | 0 | 0 | 0 |
| **Undo, test** | 120 | **30.8%** | 50.0% | 12.5% | 6.7% | 0 |
| Undo, test, before this round | 120 | 20.8% | 42.5% | 26.7% | 8.3% | 1.7% |
| Undo, test, Parakeet v3 (Windows) | 120 | 2.5% | 70.8% | 19.2% | 7.5% | 0 |
| Stop and cancel, test | 80 | 93.8% | 0 | 0 | 6.2% | 0 |

- **The goals were right at least 85% and right or asked at least 95%. The test gave 30.8% and 93.3%, so both were missed.** The change made after reading it (see cut requests) would give 95.0% on the same recordings, which proves nothing about new ones.
- **False undos on the 500 sound-alikes: 0** (before: 6; Parakeet: 0, before: 15). The price is a question: 203 of the 500 got "Undo that?" just after a task, 113 otherwise. The set holds only phrases chosen to sound like it.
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
- **False undos: 0 of 900 sentences that hold or sound like one of the 16 phrases, and 0 of 300 cut in the middle.** 1 and 7 of them got the question.
- "Put everything back", "take it back" and the like are not undo phrases, however well they are heard: "Take it back | to the store" cut short is the same words. On the dev set 41 of 47 such mix-ups were cut sentences.
- Parakeet v3 (Windows), exactly heard and undone: "roll back the last task" 15 of 18 dev, **19 of 30 test**; "reverse the last task" 16 and **25**; "undo that" 8 and 0. False undos 0 of 900 and 0 of 300. It is not told what to expect. So on Windows "reverse the last task" did better, but one test must not pick the phrase: that needs new recordings.
- The question after a sound-alike of "undo" (203 of 500 above) stays as frequent. It is now quiet: a few words beside the pointer for some seconds, no window, no keyboard taken, the draft untouched.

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

## Run it again

```sh
python benchmarks/speech/generate.py OUT          # needs numpy and the macOS voices
cd app && swift build --product openpa-client
ls OUT/*.wav | xargs .build/debug/openpa-client transcribe > results.jsonl
python benchmarks/speech/evaluate.py OUT/set.json results.jsonl
python benchmarks/speech/more_sets.py undo dev OUT2      # then transcribe the same way
python benchmarks/speech/evaluate_more.py OUT2/set.json results2.jsonl
```
