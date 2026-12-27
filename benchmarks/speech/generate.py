"""Test speech for benchmarks/speech, made with macOS `say -o`: files only, never played.

  python benchmarks/speech/generate.py OUT [VOICE...]     needs numpy

Writes OUT/*.wav (24 kHz mono PCM16) and OUT/set.json: 10 voices (US, UK,
Australia, Ireland, India, South Africa) saying 22 requests and 16 control
phrases, four of the voices again with noise at 10 and 5 dB, the clean
requests cut in the middle, silence, and noise alone.
"""

import concurrent.futures as cf
import json
import pathlib
import subprocess
import sys
import wave

import numpy as np

out = pathlib.Path(sys.argv[1])
out.mkdir(exist_ok=True)
VOICES = sys.argv[2:] or [
    "Samantha",
    "Daniel (English (UK))",
    "Karen",
    "Moira",
    "Rishi (English (India))",
    "Aman",
    "Tessa",
    "Flo (English (US))",
    "Reed (English (UK))",
    "Grandpa (English (US))",
]
COMMANDS = [
    "Open Safari",
    "Open PA, open my calendar",
    "Turn the volume down",
    "Scroll down",
    "Close this window",
    "Take a screenshot",
    "Open the downloads folder",
    "Create a folder called Invoices",
    "Move the file report to the desktop",
    "Search for flights to Chennai",
    "Set a timer for 25 minutes",
    "Remind me at 4:30 to call Priya",
    "Write an email to Michael about the budget",
    "Rename the file to budget 2026",
    "What's on my screen",
    "Turn on dark mode",
    "Send a message to Ashok",
    "Delete the third paragraph",
    "Open the settings and turn off Bluetooth",
    "Play the next song",
    "Reply that I will be ten minutes late",
    "Copy the second row into the new sheet",
]
CONTROL = [
    "Undo that",
    "Undo",
    "Undo the last one",
    "Undo everything",
    "Undo it",
    "Stop",
    "Stop it",
    "Stop that",
    "Cancel",
    "Cancel that",
    "Never mind",
    "Yes",
    "No",
    "Go ahead",
    "Show receipt",
    "Stop now",
]


def make(v, i, kind, text):
    p = out / f"{VOICES.index(v)}_{kind}_{i:02d}.wav"
    if p.exists():
        return dict(path=str(p), voice=v, kind=kind, text=text)
    raw = p.with_suffix(".raw.wav")
    subprocess.run(["say", "-v", v, "-o", str(raw), "--data-format=LEI16@24000", text], check=True)
    with wave.open(str(raw)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
    raw.unlink()
    nz = np.flatnonzero(np.abs(a) > 60)
    a = a[max(0, nz[0] - 240) : nz[-1] + 240]
    rng = np.random.default_rng(i)
    a = np.concatenate([np.zeros(24 * 250), a, np.zeros(24 * 120)]) + rng.normal(0, 18, len(a) + 24 * 370)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(np.clip(a, -32768, 32767).astype(np.int16).tobytes())
    return dict(path=str(p), voice=v, kind=kind, text=text)


jobs = [(v, i, k, t) for v in VOICES for k, l in (("cmd", COMMANDS), ("ctl", CONTROL)) for i, t in enumerate(l)]
with cf.ThreadPoolExecutor(4) as ex:
    rows = list(ex.map(lambda j: make(*j), jobs))
# noise at 10 and 5 dB SNR (speech-shaped: low-passed white), plus silence and noise alone
rng = np.random.default_rng(7)


def noise(n):
    x = rng.normal(0, 1, n)
    k = np.ones(8) / 8
    x = np.convolve(x, k, "same")
    return x / np.sqrt((x**2).mean())


def save(p, a):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(np.clip(a, -32768, 32767).astype(np.int16).tobytes())


extra = []
for r in rows:
    if pathlib.Path(r["path"]).name.split("_")[0] in "0 1 4 6".split():
        with wave.open(r["path"]) as w:
            a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
        s = np.sqrt((a[np.abs(a) > 300] ** 2).mean())
        for snr in (10, 5):
            p = out / (pathlib.Path(r["path"]).stem + f"_n{snr}.wav")
            save(p, a + noise(len(a)) * s / 10 ** (snr / 20))
            extra.append({**r, "path": str(p), "kind": r["kind"] + f"_n{snr}"})
for i in range(6):
    p = out / f"silence_{i}.wav"
    save(p, rng.normal(0, [0, 2, 8, 20, 30, 45][i], 24000 * (1 + i % 3)))
    extra.append(dict(path=str(p), voice="", kind="silence", text=""))
for i in range(8):
    p = out / f"noise_{i}.wav"
    save(p, noise(24000 * (1 + i % 3)) * [200, 400, 800, 1500, 2500, 400, 1000, 2000][i])
    extra.append(dict(path=str(p), voice="", kind="noise", text=""))
# The keys let go in the middle of a request.
for r in rows:
    if r["kind"] == "cmd":
        with wave.open(r["path"]) as w:
            a = np.frombuffer(w.readframes(w.getnframes()), np.int16)
        p = out / (pathlib.Path(r["path"]).stem + "_cut.wav")
        save(p, a[: 24 * 250 + int((len(a) - 24 * 370) * 0.6)])
        extra.append({**r, "path": str(p), "kind": "cut"})
json.dump(rows + extra, open(out / "set.json", "w"), indent=0)
print(len(rows), len(extra))
