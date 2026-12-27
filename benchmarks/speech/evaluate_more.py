"""What Open PA does with the recordings of more_sets.py.

  python benchmarks/speech/evaluate_more.py SET.json RESULTS.jsonl [--voices | --texts]

RESULTS is what `openpa-client transcribe` prints. "after a task" is a task
finished in the last two minutes, when an undo is likely.
"""

import collections
import json
import re
import statistics
import sys

from openpa.audio import heard
from openpa.audio.utterance import clean_transcript, is_stop

EVERYTHING = re.compile(r"every|last task|todo|tout|alles|tutto|tudo", re.I)


def decide(row: dict, after_task: bool) -> tuple[str, str]:
    """(run | ask | nothing, the text)."""
    text = clean_transcript(row["heard"])
    if not text:
        return "nothing", ""
    if control := heard.control(text, False, row.get("alternatives", ()), after_task):
        # As session.py: an unsure undo asks, unless another recognizer heard one too.
        unsure = (row.get("confidence") or 1) < heard.UNSURE and not heard.heard_undo(row.get("alternatives", ()))
        ask = control.text.startswith("undo") and (unsure or row.get("clipped", False))
        return ("run" if control.sure and not ask else "ask"), control.text
    also = [t for t in map(clean_transcript, row.get("alternatives", ())) if t]
    status = heard.judge(text, row.get("confidence"), row.get("clipped", False), also=also)
    return ("run" if status == "run" else "ask"), text


def outcome(kind: str, said: str, what: str, text: str) -> str:
    undo = text.lower().startswith("undo")
    if undo and what == "ask":
        return "undo question"
    if kind == "undo" and undo:
        return "right" if bool(EVERYTHING.search(said)) == bool(EVERYTHING.search(text)) else "WRONG AMOUNT"
    if undo:
        return "FALSE UNDO"
    if kind == "stop" and what == "run":
        return "right" if is_stop(text) else "runs as something else"
    return {"run": "runs as something else" if kind == "undo" else "runs", "ask": "shown to fix"}.get(what, what)


def main(argv: list[str]) -> None:
    said = {r["path"]: r for r in json.load(open(argv[0]))}
    rows = [json.loads(line) for line in open(argv[1])]
    for after_task in (True, False):
        groups, odd = collections.defaultdict(collections.Counter), []
        for r in rows:
            s = said[r["path"]]
            what, text = decide(r, after_task)
            o = outcome(s["kind"], s["text"], what, text)
            voice = (s["voice"],) if "--voices" in argv else (s["text"],) if "--texts" in argv else ()
            groups[(s.get("lang", "en"), s["kind"], *voice)][o] += 1
            if o.isupper() or o in ("runs as something else", "nothing") or (s["kind"] == "cut" and o == "runs"):
                odd.append((s["text"], r["heard"], r.get("alternatives", []), o))
        print("After a task" if after_task else "\nOtherwise")
        for key, count in sorted(groups.items()):
            n = sum(count.values())
            print(f"  {' '.join(key)} ({n}): " + ", ".join(f"{k} {v} ({v / n:.1%})" for k, v in count.most_common()))
    print(
        "\nmedian ms",
        {
            k: round(statistics.median(r["ms"] for r in rows if said[r["path"]]["kind"] == k))
            for k in {s["kind"] for s in said.values()}
        },
    )
    print(*odd, sep="\n")


if __name__ == "__main__":
    main(sys.argv[1:])
