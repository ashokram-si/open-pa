#!/usr/bin/env python3
"""Check that every file taken from another project is credited. Stdlib only.

    python3 scripts/ci/check_notices.py [repo root]

LICENSES/lifted.txt lists the files. It fails when:

- a listed path does not exist, or THIRD_PARTY_NOTICES.md has no entry that
  names it;
- an entry has no source, copyright or licence, or its licence text is missing;
- a source file says it was ported, adapted, copied or lifted from a licensed
  work or a GitHub repository, but has no line of its own in the list.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

LIST = "LICENSES/lifted.txt"
NOTICES = "THIRD_PARTY_NOTICES.md"
FIELDS = ("Source", "Copyright", "Licence", "Used in")
CODE = {".py", ".rs", ".swift", ".sh", ".ps1", ".cmd", ".js", ".ts", ".tsx", ".css", ".html"}
# "Ported from X, MIT licensed", within a few lines of comment.
MARKER = re.compile(
    r"\b(?:ported|adapted|copied|lifted|derived|taken) from\b.{0,300}?"
    r"(?:\blicen[cs]ed\b|\bMIT\b|\bApache-2\.0\b|\bBSD\b|\bMPL\b|\bgithub\.com/)",
    re.I | re.S,
)
SELF = {"scripts/ci/check_notices.py", "tests/test_check_notices.py"}  # they quote the marker


def read_list(text: str) -> tuple[list[tuple[str, str]], list[str]]:
    rows, bad = [], []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        path, _, name = (part.strip() for part in line.partition("|"))
        if path and name:
            rows.append((path, name))
        else:
            bad.append(f"{LIST}:{n}: expected `path | entry`, got {line!r}")
    return rows, bad


def entries(text: str) -> dict[str, dict[str, str]]:
    """Each `## heading` with its `- Field: value` lines."""
    out: dict[str, dict[str, str]] = {}
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        head, _, body = block.partition("\n")
        out[head.strip()] = dict(re.findall(r"^- ([A-Z][\w ]*): *(\S.*)$", body, re.M))
    return out


def source_files(root: Path) -> list[str]:
    cmd = ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    done = subprocess.run(cmd, capture_output=True, check=True)
    return [f for f in done.stdout.decode("utf-8").split("\0") if Path(f).suffix in CODE]


def problems(root: Path, files: list[str] | None = None) -> list[str]:
    rows, out = read_list((root / LIST).read_text(encoding="utf-8"))
    known = entries((root / NOTICES).read_text(encoding="utf-8"))
    if not rows:
        out.append(f"{LIST} lists nothing")
    for path, name in rows:
        if not (root / path).exists():
            out.append(f"{path}: listed in {LIST} but not in the repository")
        if name not in known:
            out.append(f'{path}: no entry "{name}" in {NOTICES}')
        elif f"`{path}`" not in known[name].get("Used in", ""):
            out.append(f'{path}: the entry "{name}" in {NOTICES} does not name it under "Used in"')
    for name in dict.fromkeys(name for _, name in rows if name in known):
        entry = known[name]
        out += [f'"{name}" in {NOTICES} has no "{field}" line' for field in FIELDS if field not in entry]
        texts = re.findall(r"\]\((LICENSES/[^)]+)\)", entry.get("Licence", ""))
        if not texts:
            out.append(f'"{name}" in {NOTICES} links no licence text in LICENSES/')
        out += [f"{t}: linked from {NOTICES} but missing" for t in texts if not (root / t).is_file()]
    skip = {path for path, _ in rows} | SELF
    for f in source_files(root) if files is None else files:
        if f in skip or not (root / f).is_file():
            continue
        if MARKER.search((root / f).read_text(encoding="utf-8", errors="replace")):
            out.append(f"{f}: says it comes from another licensed work, but {LIST} has no line for it")
    return out


def main(argv: list[str]) -> int:
    root = Path(argv[0]) if argv else Path(__file__).resolve().parents[2]
    found = problems(root)
    for p in found:
        print(f"error: {p}", file=sys.stderr)
    if not found:
        print("third-party notices are complete")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
