"""Score speech to text and what Open PA then does with it.

  python benchmarks/speech/evaluate.py SET.json RESULTS.jsonl [...]

RESULTS has one line per recording, as `openpa-client transcribe` prints them
(path, heard, confidence, clipped, ms). The first table is accuracy. The
second runs each transcript through src/openpa/audio/heard.py, as the brain
does: a request that is not exactly what was said may be acted on, asked
about, or dropped.
"""

import collections
import json
import re
import statistics
import sys

from openpa.audio import heard
from openpa.audio.utterance import clean_transcript, is_stop

NUMBERS = {
    "3rd": "third",
    "2nd": "second",
    "25": "twenty five",
    "4 30": "four thirty",
    "2026": "twenty twenty six",
    "10": "ten",
}
GROUPS = ("cmd", "ctl", "cmd_n10", "ctl_n10", "cmd_n5", "ctl_n5", "cut", "silence", "noise")


def words(text: str) -> list[str]:
    text = re.sub(r"[-:.]", " ", text.lower().replace("’", "'"))
    text = " ".join(re.sub(r"[^\w' ]", " ", text).split())
    for digits, said in NUMBERS.items():
        text = re.sub(rf"\b{digits}\b", said, text)
    return text.replace("what is", "what's").replace("nevermind", "never mind").split()


def errors(said: list[str], got: list[str]) -> int:
    row = list(range(len(got) + 1))
    for i, a in enumerate(said, 1):
        last, row[0] = row[0], i
        for j, b in enumerate(got, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (a != b))
    return row[-1]


# The brain does the same for these.
SAME = {
    "undo it": "undo",
    "undo that": "undo",
    "yeah": "yes",
    "stop now": "stop",
    "stop it": "stop",
    "stop that": "stop",
}
SAME |= {"cancel that": "stop", "cancel": "stop", "never mind": "stop"}


def same(said: str, got: str) -> bool:
    a, b = (" ".join(words(t)) for t in (said, got))
    return SAME.get(a, a) == SAME.get(b, b)


def decide(row: dict) -> tuple[str, str]:
    """What the brain does with a transcript: (run | ask | nothing, the text)."""
    text = clean_transcript(row["heard"])
    if not text:
        return "nothing", ""
    confidence = row.get("confidence")
    if control := heard.control(text):
        if not control.sure:
            return "ask", control.text
        text, confidence = control.text, None
    if is_stop(text):
        return "run", text
    return ("run" if heard.judge(text, confidence, row.get("clipped", False)) == "run" else "ask"), text


def main(argv: list[str]) -> None:
    said = {r["path"]: r for r in json.load(open(argv[0]))}
    rows = [json.loads(line) for path in argv[1:] for line in open(path)]
    groups = collections.defaultdict(list)
    for r in rows:
        groups[said[r["path"]]["kind"]].append(r | {"text": said[r["path"]]["text"]})
    print("| Recordings | n | exact | word errors | median ms | p95 ms |\n|---|---|---|---|---|---|")
    for g in GROUPS:
        if g in ("cut", "silence", "noise") or g not in groups:
            continue
        rs = groups[g]
        ms = sorted(r["ms"] for r in rs)
        wrong = sum(errors(words(r["text"]), words(r["heard"])) for r in rs)
        exact = sum(words(r["text"]) == words(r["heard"]) for r in rs)
        total = sum(len(words(r["text"])) for r in rs)
        print(
            f"| {g} | {len(rs)} | {exact / len(rs):.1%} | {wrong / total:.1%} "
            f"| {statistics.median(ms):.0f} | {ms[int(0.95 * len(ms))]:.0f} |"
        )
    print("\n| Recordings | n | right thing runs | asks | wrong text runs | nothing |\n|---|---|---|---|---|---|")
    ran_wrong = collections.Counter()
    for g in GROUPS:
        count = collections.Counter()
        for r in groups.get(g, []):
            what, text = decide(r)
            if what == "run" and (g == "cut" or not same(r["text"], text)):
                what = "wrong"
                ran_wrong[(g, r["text"], text)] += 1
            count[what] += 1
        if n := sum(count.values()):
            print(
                f"| {g} | {n} | " + " | ".join(f"{count[k] / n:.1%}" for k in ("run", "ask", "wrong", "nothing")) + " |"
            )
    undone = [
        (r["text"], r["heard"])
        for rs in groups.values()
        for r in rs
        if decide(r)[0] == "run"
        and re.match("undo|cancel", decide(r)[1].lower())
        and not re.match("Undo|Cancel", r["text"])
    ]
    print(f"\nAnything else taken for an undo or a cancel: {len(undone)} {undone or ''}")
    print("\nControl phrases that ran as something else:")
    for (g, text, got), n in ran_wrong.most_common():
        if g.startswith("ctl") or g in ("silence", "noise"):
            print(f"- {n} x {text!r} ({g}): {got!r}")


if __name__ == "__main__":
    main(sys.argv[1:])
