#!/usr/bin/env python3
"""Check a built OpenPA.app without starting the app. macOS, stdlib only.

    python3 scripts/check_bundle.py APP            signature, chip, names, paths, licences, size
    python3 scripts/check_bundle.py APP --brain    then its bundled brain does one dry run for a fake client

The brain runs in a sandbox: no network but this Mac, and it can neither read
nor write the home folder, so real settings, history and keys stay out of
reach. Nothing is clicked, typed or captured. scripts/check_dmg.sh calls this;
`check_dmg.sh --no-app` runs nothing else.
"""

from __future__ import annotations

import argparse
import ast
import os
import plistlib
import re
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dmg_brain as brain  # noqa: E402

OLD_NAME = re.compile(r"freefall", re.I)
# Credit to Freefall stays: its licence file, and the copyright line.
CREDIT_FILES = {"Freefall-MIT.txt"}
CREDIT_KEYS = {"NSHumanReadableCopyright"}
RUNTIME_TEXTS = "bzip2 cpython expat libffi liblzma mpdecimal openssl-3 pyobjc sqlite".split()
LICENCE_FILE = re.compile(r"(licen[cs]e|copying|notice)", re.I)


def signature(app: Path) -> list[str]:
    done = subprocess.run(["codesign", "--verify", "--strict", "--deep", str(app)], capture_output=True, text=True)
    return [f"signature: {done.stderr.strip()}"] if done.returncode else []


def chips(app: Path) -> list[str]:
    """Every program and library runs on Apple silicon."""
    files = [p for p in sorted(app.rglob("*")) if brain.is_macho(p)]
    out = [] if files else ["no program inside the app"]
    for p in files:
        done = subprocess.run(["lipo", "-archs", str(p)], capture_output=True, text=True)
        if "arm64" not in done.stdout.split():
            out.append(f"{p.relative_to(app)}: built for {done.stdout.strip() or 'an unknown chip'}, not arm64")
    return out


def _shown_strings(source: str) -> list[str]:
    """String values in Python code, docstrings and comments left out."""
    tree = ast.parse(source)
    docs = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr):
            docs.add(id(body[0].value))
    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
    ]


def old_names(app: Path) -> list[str]:
    """The project this one is based on is credited, and named nowhere else
    a user or the system would see: file names, Info.plist, the program, and
    the words the brain can say."""
    out = [
        f"{p.relative_to(app)}: old name"
        for p in sorted(app.rglob("*"))
        if OLD_NAME.search(p.name) and p.name not in CREDIT_FILES
    ]
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    out += [f"Info.plist {k}: old name" for k, v in info.items() if k not in CREDIT_KEYS and OLD_NAME.search(str(v))]
    for p in sorted((app / "Contents/MacOS").iterdir()):
        if OLD_NAME.search(p.read_bytes().decode("latin-1")):
            out.append(f"{p.relative_to(app)}: old name")
    for p in sorted((app / brain.BRAIN_DIR).glob("python/lib/python3*/site-packages/openpa/**/*.py")):
        if any(OLD_NAME.search(s) for s in _shown_strings(p.read_text(encoding="utf-8"))):
            out.append(f"{p.relative_to(app)}: old name in a string")
    return out


def paths(app: Path) -> list[str]:
    """Nothing of this Mac: not the build folder, not the home folder, in any
    file, the prebuilt packages included."""
    found = brain.leaks(app, brain.leak_needles())
    return [f"{f}: a path of this computer" for f in found]


def licences(app: Path) -> list[str]:
    folder = app / "Contents/Resources/Licences"
    want = ["LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"]
    want += [f"LICENSES/python-runtime/{n}.txt" for n in RUNTIME_TEXTS]
    out = [f"Licences/{w}: missing" for w in want if not (folder / w).is_file()]
    site = next((app / brain.BRAIN_DIR).glob("python/lib/python3*/site-packages"), None)
    if site is None:
        return [*out, "no brain packages"]
    for dist in sorted(site.glob("*.dist-info")):
        name = dist.name.split("-")[0]
        if name.startswith("pyobjc"):
            continue  # its one text is in RUNTIME_TEXTS
        if not any(LICENCE_FILE.search(p.name) for d in (dist, site / name) for p in d.rglob("*") if p.is_file()):
            out.append(f"{dist.name}: no licence text")
    return out


# Run by the bundled Python itself: the packages it needs are the shipped ones.
CLIENT = r"""
import asyncio, hashlib, hmac, json, secrets, subprocess, sys, time
from io import BytesIO
from PIL import Image
from websockets.asyncio.client import connect
from openpa.server.session import HEADER

token, port = sys.stdin.readline().strip(), sys.argv[1]
serve = [sys.executable, "-I", "-B", "-u", "-m", "openpa.cli", "serve", "--port", port, "--provider", "fake:demo",
         "--decider", "fake", "--stt", "fake:x", "--owner-token-stdin"]
t0 = time.monotonic()
child = subprocess.Popen(serve, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
child.stdin.write((token + "\n").encode()); child.stdin.flush()

def proof(role, nonce):
    return hmac.new(token.encode(), role + nonce.encode(), hashlib.sha256).hexdigest()

async def main():
    async with asyncio.timeout(60):
        while True:
            try:
                ws = await connect(f"ws://127.0.0.1:{port}/v1/session", proxy=None)
                break
            except OSError:
                if child.poll() is not None:
                    raise SystemExit("the brain ended: " + child.stdout.read().decode()[-1500:])
                await asyncio.sleep(0.1)
        ready = time.monotonic() - t0
        say = lambda kind, **data: ws.send(json.dumps({"type": kind, "data": data}))
        nonce = secrets.token_hex(16)
        await say("session.create", mode="dry-run", modes=["dry-run"], owner_nonce=nonce,
                  owner_proof=proof(b"openpa owner app\n", nonce))
        steps = 0
        while True:
            event = json.loads(await ws.recv())
            data = event["data"]
            if event["type"] == "session.created":
                if data.get("owner_proof") != proof(b"openpa owner brain\n", nonce):
                    raise SystemExit("the brain did not prove itself")
                picture = BytesIO()
                Image.new("RGB", (128, 96), "white").save(picture, "JPEG")
                await ws.send(HEADER.pack(1, 0.5, 17) + picture.getvalue())
                await say("media.frame.meta", seq=17, display=7)
                await say("input.text.append", text="click search")
            for c in data.get("cmds", []):
                steps += 1
                ok = {"cmd_id": c["cmd_id"], "at": 1, "ok": True, "error": ""}
                await say("computer.command.results", results=[ok])
            if event["type"] == "error" or data.get("state") in ("done", "failed", "stopped"):
                print(json.dumps({"end": data.get("state") or data, "steps": steps, "ready_s": round(ready, 2)}))
                await ws.close()
                return
try:
    asyncio.run(main())
finally:
    child.stdin.close()  # how the app's end reaches the brain
    try:
        print(json.dumps({"stopped_by_itself": child.wait(10) is not None}))
    except subprocess.TimeoutExpired:
        child.kill()
        raise SystemExit("the brain stayed after its app was gone")
"""


def sandbox(app: Path, scratch: Path, home: str) -> str:
    """No network but this Mac, nothing of the home folder but the app itself."""

    def q(p) -> str:
        return '"' + str(p).replace("\\", "\\\\").replace('"', '\\"') + '"'

    real = os.path.realpath
    return f"""(version 1)(allow default)
(deny network*)(allow network* (local ip "localhost:*") (remote ip "localhost:*") (subpath {q(real(scratch))}))
(deny file-read* file-write* (subpath {q(real(home))}))
(allow file-read* (subpath {q(real(app))}))
(allow file-read-metadata)
(deny file-write* (subpath {q(real(app))}))
(allow file-read* file-write* (subpath {q(real(scratch))}))
(deny mach-lookup (global-name "com.apple.SecurityServer") (global-name "com.apple.securityd.xpc"))"""


def run_brain(app: Path) -> tuple[list[str], str]:
    import socket

    py = app / brain.BRAIN_DIR / brain.PY_REL
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="openpa-brain-") as d:
        env = {"HOME": d, "TMPDIR": d, "PATH": "/usr/bin:/bin", "OPENPA_KEYCHAIN_SERVICE": "openpa-check-none"}
        env["OPENPA_EXIT_WITH_APP"] = "1"  # as the app starts it
        profile = sandbox(app, Path(d), os.path.expanduser("~"))
        done = subprocess.run(
            ["sandbox-exec", "-p", profile, str(py), "-I", "-B", "-c", CLIENT, str(port)],
            input=secrets.token_hex(24) + "\n",
            capture_output=True,
            text=True,
            env=env,
            cwd=d,
            timeout=120,
        )
    said = done.stdout.strip()
    if done.returncode or '"end": "done"' not in said or '"stopped_by_itself": true' not in said:
        return [f"brain: {said} {done.stderr.strip()[-1500:]}"], said
    return [], said


def size(app: Path) -> int:
    return sum(p.stat().st_size for p in app.rglob("*") if p.is_file() and not p.is_symlink())


CHECKS = (signature, chips, old_names, paths, licences)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("app", type=Path)
    ap.add_argument("--brain", action="store_true", help="also run the bundled brain against a fake client")
    a = ap.parse_args(argv)
    app = a.app.resolve()
    if not (app / "Contents/Info.plist").is_file():
        raise SystemExit(f"error: no app at {a.app}")
    bad = []
    for check in CHECKS:
        found = check(app)
        print(f"   {check.__name__.replace('_', ' ')}: {'ok' if not found else 'FAILED'}")
        bad += found
    if a.brain:
        found, said = run_brain(app)
        print(f"   brain: {'ok' if not found else 'FAILED'} {said}")
        bad += found
    print(f"   size: {size(app) / 1e6:.0f} MB")
    for b in bad[:30]:
        print(f"error: {b}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
