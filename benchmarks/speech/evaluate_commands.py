"""What the brain does with transcripts of `more_sets.py commands` or `examples`.

  python benchmarks/speech/evaluate_commands.py SET.json RESULTS.jsonl

The brain's own session decides; nothing runs. For each group of recordings:
  right     the command that was said
  one click a question that already has the right command: Return runs it
  asked     another question, or a screen to fix the words
  model     sent to the planner with the words as heard
  wrong     another command than the one said, or a command nobody said
  nothing   no words
"""

import asyncio
import collections
import json
import re
import sys

from openpa import instant
from openpa.config import Config
from openpa.server.session import Session

KEYS = {
    "escape": "esc",
    "enter": "return",
    "control+tab": "tab",
    "control+shift+tab": "tab",
    "cmd+=": "zoom",
    "cmd+-": "zoom",
    "cmd+shift+3": "screenshot",
}


def plain(text):
    """Without capitals and marks; a recognizer writes "ten" as "10"."""
    words = re.sub(r"[^\w\s]", " ", text.casefold().replace("'", "")).split()
    return " ".join("10" if w == "ten" else w for w in words)


def does(text):
    """The command that runs without a model for this text, or None."""
    if re.match(r"undo\b|cancel", text):
        return text.split()[0]
    if (i := instant.match(text, platform="macos")) is None:
        return None
    if i.kind == "scroll":
        return "scroll " + ("down" if (i.dy or i.pages) > 0 else "up")
    if i.kind == "press":
        keys = "+".join(i.keys)
        return "press " + KEYS.get(keys, keys)
    return f"{i.kind} {plain(i.text)}".strip()


async def outcome(row, want):
    want = plain(want) if want.startswith("type ") else want
    s = Session(Config(stt="system"))
    s.capabilities = {"speech.heard"}
    asked, started = [], []

    async def emit(kind, **data):
        if kind == "speech.heard" and data["status"] != "run":
            asked.append(data["text"])

    async def start(text, user=False):
        started.append(text)

    async def stop(*_a, **_k):
        started.append("cancel")

    s.emit, s.start, s.stop = emit, start, stop
    also = tuple(row.get("alternatives") or ())
    await s.heard(row["heard"] or "", row.get("confidence"), bool(row.get("clipped")), also)
    if asked:
        return "one click" if want and does(asked[0]) == want else "asked"
    if not started:
        return "nothing"
    done = does(started[0])
    return "model" if done is None else "right" if done == want else "wrong"


async def main(set_file, results):
    rows = {r["path"]: r for r in json.load(open(set_file))}
    counts = collections.defaultdict(collections.Counter)
    for line in open(results):
        got = json.loads(line)
        if row := rows.get(got["path"]):
            name = row["text"]
            if row["kind"] == "type":
                name = name.removesuffix(" " + row["want"].removeprefix("type "))
            elif row["kind"] == "not":
                name = "other requests"
            elif "examples" not in set_file and row["group"]:
                name = "other commands"
            counts[row["group"], name][await outcome(got, row["want"])] += 1
    for (group, name), c in counts.items():
        print(f"{group:7} {name:24} {sum(c.values()):4}", *(f"{k} {v}" for k, v in sorted(c.items())), sep="  ")


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:3]))
