# Speech to text

How the default speech to text was picked, and what Open PA does with what it hears. All of it ran on 27 December 2026 on one Mac (Apple M5 Pro, macOS 27.3.1) that was busy with other work. The recordings are made by macOS `say`, so they are cleaner and more regular than people. A real microphone in a real room is not measured here.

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

- The sound-alike lists were written from the mistakes on the first 160 control phrases, so the row with 8 other voices is the fair one. There, "stop" and "cancel" phrases were right 52 times of 56, and "undo" phrases 19 times of 40 with 18 asked about. Undo needs the most care: "undo" is often heard as "I do" or "don't do".
- Nothing else was taken for an undo or a cancel in any run.
- Parakeet on the first 160 control phrases: 85.6% right, 11.2% asked, 3.1% wrong. In noise it twice heard "No" as "Yeah".
- A cut request that still reads as a whole one ("Turn the volume") runs. The text is on screen and can be corrected in one step.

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
```
