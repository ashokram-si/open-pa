"""Tidy a folder with fixed rules: names, types and dates only. File contents
are never read, and no AI is needed."""

from __future__ import annotations

import os
import stat
import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .files import SECRET_FILE, FileActions, Refused

GROUPS = {
    "Pictures": "jpg jpeg png gif heic heif webp tiff tif bmp svg raw cr2 nef dng",
    "Documents": "pdf doc docx pages rtf txt md odt epub",
    "Spreadsheets": "xls xlsx numbers csv tsv ods",
    "Slides": "ppt pptx odp",
    "Videos": "mp4 mov mkv avi webm m4v",
    "Music": "mp3 m4a wav flac aac ogg aiff",
    "Archives": "zip tar gz tgz bz2 xz 7z rar",
    "Installers": "dmg pkg exe msi iso appx msix",
    "Code": "py js ts html css json xml yaml yml java c cpp h rs go rb sh swift ipynb",
    "Fonts": "ttf otf woff woff2",
}
BY_EXT = {ext: group for group, exts in GROUPS.items() for ext in exts.split()}
HALF_DOWNLOADED = {".crdownload", ".part", ".partial", ".download", ".tmp", ".opdownload"}
JUST_CHANGED = 10.0  # seconds: another app may still be writing it


@dataclass
class Plan:
    folder: Path
    moves: list[tuple[Path, Path]] = field(default_factory=list)
    new_folders: list[Path] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)

    @property
    def counts(self) -> dict[str, int]:
        return dict(Counter(dst.parent.name for _, dst in self.moves).most_common())

    def as_text(self) -> str:
        left = ", ".join(f"{n} {why}" for why, n in self.skipped.items())
        if not self.moves:
            if left:
                return f"Nothing to move in {self.folder.name} right now. Left alone: {left}."
            return f"{self.folder.name} is already tidy."
        parts = ", ".join(f"{n} to {name}" for name, n in self.counts.items())
        n = len(self.moves)
        text = f"Move {n} file{'' if n == 1 else 's'} in {self.folder.name}: {parts}."
        if left:
            text += f" Left alone: {left}."
        return text


def _free(target: Path, taken: set[str]) -> Path:
    """`a.txt`, then `a (2).txt`. Compares without case, as both systems do."""
    out, n = target, 2
    while str(out).casefold() in taken:
        out = target.with_name(f"{target.stem} ({n}){target.suffix}")
        n += 1
    taken.add(str(out).casefold())
    return out


def plan(
    folder: str | Path, by: str = "type", names: Mapping[str, str] | None = None, now: float | None = None
) -> Plan:
    """`by`: type or month. `names` may rename the groups; it can't point
    anywhere else."""
    folder, now = Path(folder), time.time() if now is None else now
    out, skipped = Plan(folder), Counter()
    taken, existing, listed = set(), {}, set()
    with os.scandir(folder) as entries:
        items = sorted(entries, key=lambda e: e.name)
    for e in items:
        if e.is_dir(follow_symlinks=False):
            existing[e.name.casefold()] = Path(e.path)
    for e in items:
        path = Path(e.path)
        st = e.stat(follow_symlinks=False)
        if e.name.startswith(".") or e.name.casefold() in ("desktop.ini", "thumbs.db"):
            continue
        if stat.S_ISDIR(st.st_mode):
            continue
        if not stat.S_ISREG(st.st_mode):
            skipped["links"] += 1
        elif SECRET_FILE.search(e.name):  # includes .key: Keynote and private keys share it
            skipped["that may hold passwords or keys"] += 1
        elif path.suffix.lower() in HALF_DOWNLOADED or 0 <= now - st.st_mtime < JUST_CHANGED:
            skipped["still in use"] += 1
        else:
            if by == "month":
                group = time.strftime("%Y-%m", time.localtime(st.st_mtime))
            else:
                group = BY_EXT.get(path.suffix.lower().lstrip("."), "Other")
            group = (names or {}).get(group, group)
            if Path(group).name != group or group in ("", ".", ".."):
                raise Refused("That is not a plain folder name.")
            place = existing.get(group.casefold())
            if place is None:
                place = existing[group.casefold()] = folder / group
                out.new_folders.append(place)
                listed.add(place)
            elif place not in listed:
                listed.add(place)
                taken |= {str(place / n).casefold() for n in os.listdir(place)}
            out.moves.append((path, _free(place / e.name, taken)))
    out.skipped = dict(skipped)
    return out


def run(
    files: FileActions,
    task: str,
    todo: Plan,
    stopped: Callable[[], bool] = lambda: False,
    progress: Callable[[int, int], None] = lambda _done, _all: None,
) -> tuple[int, list[str]]:
    """Carry out a plan. Returns how many files moved and what went wrong.
    One file that can't move doesn't stop the rest."""
    moved, problems = 0, []
    for place in todo.new_folders:
        if stopped():
            return moved, problems
        files.create_folder(task, place)
    for i, (src, dst) in enumerate(todo.moves, 1):
        if stopped():
            break
        try:
            files.move(task, src, dst)
            moved += 1
        except Refused as e:
            problems.append(f"{src.name}: {e}")
        progress(i, len(todo.moves))
    return moved, problems
