"""From a recorded phrase to the action, the receipt and the undo, with no network.

  python scripts/offline_voice.py [--engine mac|parakeet] [--planner auto|fake|ollama:MODEL] [--quick] [--out FILE]

macOS only. It records phrases with `say` (synthetic voices, files only,
nothing is played), and starts itself again in a sandbox in which every process
may reach this computer's loopback and nothing else (scripts/no_network.py).
There each phrase goes through:

1. speech to text: the Mac app's own path (`openpa-client transcribe`), or
   Parakeet in the brain, the way the Windows app sends sound;
2. the brain: an instant command, or a plan by a local Ollama model. The
   command starts its own `ollama serve` on the models already here and never
   downloads one. Without Ollama, or without a model that reads pictures, a
   stand-in server that writes the right plan answers, and the result says so.
   A model named with --planner that reads no pictures gets none, which the
   app itself does not offer (OPA-voice-36);
3. a simulated app (tests/undo_fake_app.py). No real app, screen, keyboard or
   microphone is used;
4. the receipt;
5. "Roll back the last task" in the same voice, the question, one key as the
   yes, and a check that the app is as it was.

macOS does its own dictation in a system process that this command did not
start. Apple runs that one in a sandbox of its own; the command asks macOS
whether it may use the network, and stops when it may.
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import itertools
import json
import os
import re
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(ROOT / "src")]
import no_network  # noqa: E402

UNDO = "Roll back the last task"
# The words, who does it, what the simulated app must show, and whether it can be undone.
PHRASES = [
    ("Type hello world", "instant", ("typed", "hello world"), True),
    ("Type good morning team", "instant", ("typed", "good morning team"), True),
    ("Open calculator", "instant", ("open", "calculator"), True),
    ("Open Safari", "instant", ("open", "safari"), True),
    ("Scroll down", "instant", ("line", r"scroll "), False),
    ("Press return", "instant", ("line", r"press return"), False),
    ("Write the word hello in the title field", "model", ("typed", "hello"), True),
    ("Bring up the calculator for me", "model", ("open", "calculator"), True),
    ("Please start the calculator app for me", "instant", ("open", "calculator"), True),
]
VOICES = {
    "Samantha": "US",
    "Daniel (English (UK))": "UK",
    "Karen": "Australia",
    "Moira": "Ireland",
    "Tessa": "South Africa",
    "Rishi (English (India))": "India",
    "Tara": "India",
    "Lekha": "Hindi voice",
    "Vani": "Tamil voice",
    "Xander": "Dutch voice",
}
QUICK_VOICES = ("Samantha", "Rishi (English (India))")
QUICK = (0, 2, 4, 6)
RATE = 24_000


def plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())


# -- recordings


def record(folder: Path, voices, phrases) -> list[dict]:
    from concurrent.futures import ThreadPoolExecutor

    have = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, check=True).stdout
    voices = [v for v in voices if re.search(rf"^{re.escape(v)}\s", have, re.M)]
    jobs = [(v, t) for v in voices for t in [*(p[0] for p in phrases), UNDO]]

    def one(job):
        i, (voice, text) = job
        path = folder / f"{i}.wav"
        subprocess.run(
            ["say", "-v", voice, "-o", str(path), f"--data-format=LEI16@{RATE}", text], check=True, timeout=60
        )
        return dict(voice=voice, text=text, path=str(path))

    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(one, enumerate(jobs)))


def pcm(path: str) -> bytes:
    """As from the microphone: a breath of silence before and after the words."""
    with wave.open(path) as w:
        return bytes(RATE // 5 * 2) + w.readframes(w.getnframes()) + bytes(RATE // 5 * 2)


# -- the processes


def children(pid: int) -> list[int]:
    lib, found, todo = ctypes.CDLL("/usr/lib/libproc.dylib"), [], [pid]  # `ps` can't run in a sandbox
    while todo:
        p = todo.pop()
        found.append(p)
        kids = (ctypes.c_int * 256)()
        todo += kids[: max(0, lib.proc_listchildpids(p, kids, ctypes.sizeof(kids)))]
    return found


def all_blocked(pid: int) -> int:
    """How many processes `pid` is and started; raises when one is outside the sandbox."""
    check = ctypes.CDLL("/usr/lib/libSystem.dylib").sandbox_check
    alive = []
    for p in children(pid):
        try:
            os.kill(p, 0)
        except OSError:
            continue
        if check(p, b"network-outbound", 0) != 1:
            raise SystemExit(f"process {p} may use the network")
        alive.append(p)
    return len(alive)


def client() -> str | None:
    for kind in ("debug", "release"):
        path = ROOT / "app/.build" / kind / "openpa-client"
        if path.exists():
            return str(path)
    return None


def models_dir() -> Path:
    return Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama/models")


def ollama() -> tuple[str, str] | None:
    """The program and its model folder, when it is here."""
    exe = shutil.which("ollama") or "/Applications/Ollama.app/Contents/Resources/ollama"
    return (exe, str(models_dir())) if os.access(exe, os.X_OK) and models_dir().is_dir() else None


def fitting(url: str, wanted: str) -> tuple[str, bool] | None:
    """(model, reads pictures) to plan with, of those already here; None: none fits."""
    from openpa.ollama import _is_vision

    rows = json.load(urllib.request.urlopen(url + "/api/tags", timeout=10))["models"]
    have = {r["name"]: _is_vision(r) for r in rows if not r["name"].endswith("cloud")}
    if wanted != "auto":
        name = wanted.partition(":")[2]
        if name not in have:
            raise SystemExit(f"{name} is not in Ollama here, and this command downloads nothing")
        return name, have[name]
    return next(((n, True) for n, reads in have.items() if reads), None)


class Ollama:
    """Our own `ollama serve` in this sandbox: the user's one is not blocked."""

    def __init__(self, exe: str, models: str, home: Path):
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        env = dict(os.environ, OLLAMA_HOST=f"127.0.0.1:{port}", OLLAMA_MODELS=models, OLLAMA_NOPRUNE="1")
        self.log = open(home / "ollama.log", "wb")  # noqa: SIM115
        self.child = subprocess.Popen([exe, "serve"], env=env, stdout=self.log, stderr=self.log, start_new_session=True)
        for _ in range(100):
            try:
                urllib.request.urlopen(self.url + "/api/version", timeout=1).read()
                return
            except OSError:
                if self.child.poll() is not None:
                    break
                time.sleep(0.1)
        raise SystemExit("ollama did not start: " + (home / "ollama.log").read_text()[-500:])

    def close(self):
        os.killpg(self.child.pid, signal.SIGTERM)
        try:
            self.child.wait(10)
        except subprocess.TimeoutExpired:
            os.killpg(self.child.pid, signal.SIGKILL)
        self.log.close()


# -- one phrase


def settled(ask, limit=2.0) -> int:
    """The sandbox's answer once it stands. A speech process has no sandbox yet
    in its first moments: 20 to 35 ms in nine starts, blocked ever after."""
    end = time.monotonic() + limit
    while (denied := ask()) == 0 and time.monotonic() < end:
        time.sleep(0.02)
    return denied


def is_apples_speech(path: str) -> bool:
    """This Mac's own one. An iPhone Simulator runs another of the same name."""
    return path.startswith("/System/") and path.endswith("/localspeechrecognition")


def apples_speech() -> set[int]:
    """The macOS processes that write the words; raises when one may use the network."""
    lib, pids, path = ctypes.CDLL("/usr/lib/libproc.dylib"), (ctypes.c_int * 8192)(), ctypes.create_string_buffer(4096)
    check = ctypes.CDLL("/usr/lib/libSystem.dylib").sandbox_check
    found = set()
    for p in pids[: max(0, lib.proc_listallpids(pids, ctypes.sizeof(pids)))]:
        if lib.proc_pidpath(p, path, 4096) > 0 and is_apples_speech(os.fsdecode(path.value)):
            denied = settled(lambda p=p: check(p, b"network-outbound", 0))
            if denied == 0:
                raise SystemExit(f"macOS speech recognition (process {p}) may use the network")
            if denied == 1:  # -1: it ended meanwhile
                found.add(p)
    return found


def mac_speech(exe: str, clips: list[dict], real_time: bool, folder: Path) -> int:
    """How many of macOS's own speech processes were checked."""
    seen: set[int] = set()
    with open(folder / "heard.jsonl", "w+") as out_file, open(folder / "heard.err", "w+") as err_file:
        child = subprocess.Popen(
            [exe, "transcribe", *([] if real_time else ["--fast"]), *(c["path"] for c in clips)],
            stdout=out_file,
            stderr=err_file,
        )
        all_blocked(child.pid)
        while child.poll() is None:
            seen |= apples_speech()
            time.sleep(0.05)
        out_file.seek(0)
        err_file.seek(0)
        out, err = out_file.read(), err_file.read()
    if child.returncode:
        raise SystemExit("speech to text: " + err.strip()[-300:])
    if not seen:
        raise SystemExit("macOS's own speech process was not seen, so nobody knows whether it may use the network")
    rows = {r["path"]: r for r in map(json.loads, out.splitlines())}
    for c in clips:
        c.update({k: rows[c["path"]].get(k) for k in ("heard", "alternatives", "confidence", "clipped", "ms")})
    return len(seen)


class Run:
    def __init__(self, a, engine):
        self.a, self.engine = a, engine

    async def speak(self, clip) -> float:
        """Send what was said as the app of that system does; when it went out."""
        a = self.a
        if self.engine == "mac":
            at = time.perf_counter()
            await a.send(
                "input.text.append",
                text=clip["heard"],
                spoken=True,
                clipped=clip["clipped"],
                alternatives=clip["alternatives"],
                pointer={"x": 1, "y": 1},
                **({} if clip["confidence"] is None else {"confidence": clip["confidence"]}),
            )
            return at
        from openpa.server.session import HEADER

        said, step = pcm(clip["path"]), 960
        for n, i in enumerate(range(0, len(said), step)):
            await a.ws.send(HEADER.pack(2, 0, n) + said[i : i + step])
        at = time.perf_counter()
        await a.send("input.audio.end", pointer={"x": 1, "y": 1}, clipped=False)
        return at

    async def first(self, since: int, timeout: float, *kinds) -> dict | None:
        """The first new event of these kinds; None in time."""
        until = time.perf_counter() + timeout
        while time.perf_counter() < until:
            for e in self.a.events[since:]:
                if e["type"] in kinds and not (e["type"] == "speech.heard" and e["data"]["status"] == "run"):
                    return e
            await asyncio.sleep(0.002)
        return None


def did(a, want) -> bool:
    kind, value = want
    if kind == "typed":
        return plain(a.fields["Title"]) == value
    if kind == "open":
        return value in {plain(n) for n in a.running}
    return any(re.match(value, line) for line in a.lines())


async def phrase(clip, undo, spec, engine, planner, base_url, folder) -> dict:
    from undo_fake_app import App, app
    from ws_test_server import APP_OWNER_TOKEN

    from openpa.config import Config
    from openpa.server import Hub

    class Simulated(App):
        def parsed(self, cmd):
            """A line that names a control by its number (`focus #1`). The only one here is the Title field."""
            line = re.sub(r"^type #1 ", "type ", cmd["line"])
            line = re.sub(r"^(?:focus|press) #1$", "click 50 18", line)
            return super().parsed({**cmd, "line": line})

        def run(self, c):
            before, done = set(self.running), super().run(c)
            self.app = next(iter(self.running - before), self.app)  # an app that opens comes to the front
            return done

    text, by, want, undoable = spec
    row = dict(voice=clip["voice"], said=text, by=by, heard=clip.get("heard"), did=False, receipt=False)
    cfg = Config(
        provider=planner, decider="local", stt="parakeet:v3", data_dir=str(folder), runs_dir=str(folder / "runs")
    )
    cfg.base_urls["ollama"] = base_url + "/v1"
    hub = Hub(cfg, owner_token=APP_OWNER_TOKEN)
    async with app(
        None, folder, hub=hub, kind=Simulated, capabilities=["undo", "speech.heard", "ax.elements", "ax.front"]
    ) as a:
        a.button = {"role": "AXTextField", "label": "Title"}  # what a click lands on
        before = (dict(a.fields), set(a.running))
        moving = asyncio.create_task(pictures(a))
        run = Run(a, engine)
        try:
            at = await run.speak(clip)
            limit = 90 if by == "model" else 15
            end = await run.first(0, limit, "receipt.show", "error", "speech.heard")
            heard = [e["data"]["text"] for e in a.events if e["type"] == "speech.heard"]
            if engine != "mac":
                row["heard"] = heard[0] if heard else ""
            if a.sent:
                row["to_action_ms"] = round((a.acted - at) * 1000, 1)
                # From the end of the words (the keys come up) to the action.
                row["spoken_to_action_ms"] = round((clip.get("ms") or 0) + row["to_action_ms"], 1)
            row["end"] = end and end["type"]
            row["lines"] = [c["line"] for c in a.sent]
            row["did"] = did(a, want)
            if by == "model" and planner == "ollama:fake":
                # The stand-in writes the right plan whatever it is asked: only count
                # it when the words a planner needs were heard.
                row["did"] = row["did"] and want[1] in plain(row["heard"] or "").split()
            row["wrong"] = not row["did"] and any(not x.startswith(("done", "say")) for x in row["lines"])
            receipt = (end or {}).get("data", {}).get("receipt")
            if receipt is None:
                row["error"] = (end or {}).get("data")
                return row
            row["receipt_ms"] = round((time.perf_counter() - at) * 1000, 1)
            row["receipt"] = receipt["outcome"] == "finished" and (not undoable or receipt["can_undo"] >= 1)
            if not (row["did"] and undoable):
                return row
            await idle(a)
            a.on_confirm = lambda _d: True  # the script answers
            since = len(a.events)
            at = await run.speak(undo)
            asked = await run.first(since, 15, "confirm.request", "speech.heard", "error", "say", "receipt.show")
            row["undo_heard"] = undo.get("heard") or next(
                (e["data"]["text"] for e in a.events[since:] if e["type"] == "speech.heard"), ""
            )
            if (dict(a.fields), set(a.running)) == before:
                raise SystemExit("an undo ran without a question")
            row["undo"] = "missed"
            if asked and asked["type"] == "speech.heard" and asked["data"]["text"].startswith("undo"):
                row["undo"] = "quiet question"
                # The user's click on "Undo that?" sends the words as confirmed.
                since = len(a.events)
                await a.send("input.text.append", text=asked["data"]["text"], corrects=True)
            elif asked and asked["type"] == "confirm.request":
                row["undo"] = "question"
                row["to_question_ms"] = round((time.perf_counter() - at) * 1000, 1)
                yes = time.perf_counter()
                await a.answer(asked["data"], True, "key")
            else:
                return row
            await run.first(since, 10, "undo.report")
            row["undone"] = (dict(a.fields), set(a.running)) == before
            if row["undo"] == "question":
                row["undo_ms"] = round((time.perf_counter() - yes) * 1000, 1)
            return row
        finally:
            moving.cancel()


async def pictures(a):
    """The app's new pictures of its screen and what is on them, so that a
    model which reads no pictures sees the field, and a plan's next turn can start."""
    for n in itertools.count(1):
        await a.look()
        field = dict(n=1, role="AXTextField", title="Title", value=a.fields["Title"], x=10, y=10, w=80, h=16)
        await a.send("ax.elements", table=f"t{n}", frame_seq=a.seq, frame=[128, 96], elements=[field])
        await asyncio.sleep(0.2)


async def idle(a):
    for _ in range(500):
        if not a.s.turn_busy():
            return
        await asyncio.sleep(0.01)


# -- all of them


def summary(rows: list[dict], clips: list[dict]) -> dict:
    def share(xs, key):
        xs = list(xs)
        return f"{sum(bool(x.get(key)) for x in xs)} of {len(xs)}"

    def ms(values):
        v = sorted(x for x in values if x is not None)
        return dict(n=len(v), median=round(statistics.median(v)), most=round(v[-1])) if v else None

    out = {}
    for by in ("instant", "model"):
        some = [r for r in rows if r["by"] == by]
        if not some:
            continue
        tried = [r for r in some if "undo" in r]
        out[by] = dict(
            right_action=share(some, "did"),
            wrong_action=share(some, "wrong"),
            asked_or_shown_to_fix=f"{sum(r.get('end') == 'speech.heard' for r in some)} of {len(some)}",
            receipt=share((r for r in some if r["did"]), "receipt"),
            undo_question=f"{sum(r['undo'] == 'question' for r in tried)} of {len(tried)}",
            undo_quiet_question=f"{sum(r['undo'] == 'quiet question' for r in tried)} of {len(tried)}",
            undone_after_a_yes=share((r for r in tried if r["undo"] != "missed"), "undone"),
            text_or_sound_to_action_ms=ms(r.get("to_action_ms") for r in some if r["did"]),
            end_of_speech_to_action_ms=ms(r.get("spoken_to_action_ms") for r in some if r["did"]),
            to_receipt_ms=ms(r.get("receipt_ms") for r in some if r["did"]),
            undo_words_to_question_ms=ms(r.get("to_question_ms") for r in some),
            yes_to_undone_ms=ms(r.get("undo_ms") for r in some),
        )
    if clips and clips[0].get("ms") is not None:
        out["speech_to_text_ms"] = ms(c["ms"] for c in clips)
    return out


def inside(args, folder: Path) -> dict:
    no_network.prove()
    clips = json.loads((folder / "clips.json").read_text())
    apples = 0
    if args.engine == "mac":
        apples = mac_speech(args.client, clips, not args.quick, folder)
    elif why := __import__("openpa.audio.local_speech", fromlist=["problem"]).problem("parakeet:v3"):
        raise SystemExit(why)
    else:
        from openpa.audio import local_speech

        local_speech.Model("parakeet:v3")  # so the first phrase does not pay for the disk
    by_words = {(c["voice"], c["text"]): c for c in clips}
    phrases = [PHRASES[i] for i in QUICK] if args.quick else PHRASES
    voices = list(dict.fromkeys(c["voice"] for c in clips))
    server = fake = None
    try:
        model = None
        if args.ollama:
            server = Ollama(*args.ollama, folder)
            model = fitting(server.url, args.planner)
        elif args.planner.startswith("ollama:"):
            raise SystemExit("Ollama is not on this Mac, and this command downloads nothing")
        if model:
            base, planner = server.url, "ollama:" + model[0]
            if not model[1]:
                from openpa.providers.openai_compatible import OpenAICompatibleProvider

                OpenAICompatibleProvider.supports_images = False
            urllib.request.urlopen(  # loads the model, as the app's warm-up does
                urllib.request.Request(base + "/api/generate", json.dumps(dict(model=model[0])).encode()), timeout=120
            ).read()
        else:
            import threading

            from fake_ai import FakeAI

            fake = FakeAI()
            threading.Thread(target=fake.server.serve_forever, daemon=True).start()
            base, planner = fake.url, "ollama:fake"
        processes = [all_blocked(os.getpid())]
        rows = []
        for voice in voices:
            for spec in phrases:
                if fake and spec[1] == "model":
                    kind, value = spec[2]
                    fake.script[:] = [f'{"type" if kind == "typed" else "open"} "{value}"\n', 'done "ok"\n']
                data = folder / f"data{len(rows)}"
                data.mkdir()
                rows.append(
                    asyncio.run(
                        phrase(by_words[voice, spec[0]], by_words[voice, UNDO], spec, args.engine, planner, base, data)
                    )
                )
        processes.append(all_blocked(os.getpid()))
    finally:
        if server:
            server.close()
    no_network.prove()  # still
    return dict(
        what="synthetic voices, busy Mac" if os.getloadavg()[0] > 4 else "synthetic voices",
        load=round(os.getloadavg()[0], 1),
        engine=args.engine,
        planner="stand-in server that writes the right plan, no real model" if fake else planner,
        pictures=bool(fake or model[1]),
        voices=len(voices),
        network="blocked and proven before and after",
        processes_checked=max(processes),
        apple_speech_processes_checked=apples,
        **summary(rows, clips),
        rows=rows,
    )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--engine", choices=("mac", "parakeet"), default="mac")
    ap.add_argument("--planner", default="auto", help="auto, fake, or ollama:MODEL for one already here")
    ap.add_argument("--quick", action="store_true", help="two voices and four phrases, for the test suite")
    ap.add_argument("--out", type=Path, help="write every row as JSON")
    ap.add_argument("--inside", type=Path, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if sys.platform != "darwin":
        raise SystemExit("macOS only: it needs `say` and `sandbox-exec`")
    args.client = client()
    if args.engine == "mac" and not args.client:
        raise SystemExit("build the speech tool first: cd app && swift build --product openpa-client")
    args.ollama = None if args.planner == "fake" else ollama()
    if args.inside:
        args.ollama = json.loads(os.environ["OFFLINE_OLLAMA"])
        print(json.dumps(inside(args, args.inside)))
        return 0
    phrases = [PHRASES[i] for i in QUICK] if args.quick else PHRASES
    with tempfile.TemporaryDirectory(prefix="offline-voice-") as d:
        folder = Path(d)
        clips = record(folder, QUICK_VOICES if args.quick else VOICES, phrases)
        (folder / "clips.json").write_text(json.dumps(clips))
        home, keys = os.path.expanduser("~"), "/.config/open-pa"
        more = f"""(deny file-write* (subpath {no_network.quoted(models_dir())}))
(deny file-read* file-write* (subpath {no_network.quoted(home + keys)}))
(deny mach-lookup (global-name "com.apple.SecurityServer") (global-name "com.apple.securityd.xpc"))"""
        env = {"HOME": d, "TMPDIR": d, "PATH": "/usr/bin:/bin", "OFFLINE_OLLAMA": json.dumps(args.ollama)}
        for name in ("OPENPA_MODELS_DIR",):
            if name in os.environ:
                env[name] = os.environ[name]
        done = subprocess.run(
            ["sandbox-exec", "-p", no_network.profile(d, "/tmp", more=more), sys.executable, __file__]
            + ["--inside", d, "--engine", args.engine, "--planner", args.planner, *(["--quick"] if args.quick else [])],
            env=env,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=3600,
        )
    if done.returncode:
        sys.stderr.write(done.stderr[-3000:])
        return done.returncode
    result = json.loads(done.stdout.splitlines()[-1])
    if args.out:
        args.out.write_text(json.dumps(result, indent=1))
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
