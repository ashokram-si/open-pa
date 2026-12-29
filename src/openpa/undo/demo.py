"""The one-minute demo: tidy a sample folder, then undo everything. It uses no
AI, no login and no network, and touches only its own folder."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from . import tidy
from .engine import UndoEngine
from .files import FileActions
from .journal import DONE, Journal
from .receipt import TASK, TaskHandler, TaskRecord, build
from .said import said

SAMPLES = [
    "Holiday 01.jpg", "Holiday 02.jpg", "Screenshot 2026-12-01.png", "Invoice March.pdf",
    "Recipe - lentil soup.txt", "Budget.csv", "Birthday song.mp3", "Cat video.mp4", "Backup.zip",
    "Meeting notes.md", "invoice march.PDF.txt", "Untitled",
]  # fmt: skip


def snapshot(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(p.relative_to(folder)): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def moved_words(moved: dict[str, int], then_undo: bool = False) -> str:
    """Counted like the receipt and the undo: a folder made is a change too."""
    if then_undo:
        return said(
            "demo.moved.now",
            "Made {folders} folders and moved {files} files, {changes} changes in all. Now I undo everything.",
            **moved,
        )
    return said("demo.moved", "Made {folders} folders and moved {files} files, {changes} changes in all.", **moved)


def undone_words(undone: dict) -> str:
    n = undone["undone"]
    if undone["exact"]:
        return said("demo.undone", "Undid {n} changes. Every file is back exactly as it was.", n=n)
    return said("demo.partly", "Undid {n} changes. Not everything went back.", n=n)


def plan_words(todo: tidy.Plan) -> str:
    """The plan in one sentence. Files left alone are named in English only."""
    if todo.skipped or len(todo.moves) < 2:
        return todo.as_text()
    where = ", ".join(f"{name}: {n}" for name, n in todo.counts.items())
    return said(
        "demo.plan", "Move {n} files in {folder}. {where}.", n=len(todo.moves), folder=todo.folder.name, where=where
    )


async def demo(journal: Journal, parent: str | Path | None = None) -> AsyncIterator[tuple[str, object]]:
    """Yields (step, detail) for the app to show: made, plan, moved, receipt,
    undone. The sample folder is removed at the end, also if the app stops."""
    base = Path(tempfile.mkdtemp(prefix="Open PA demo ", dir=parent))
    try:
        folder = base / "Messy folder"
        folder.mkdir()
        old = time.time() - 86400
        for i, name in enumerate(SAMPLES):
            (folder / name).write_text(f"Sample file {i + 1} for the Open PA demo.\n", encoding="utf-8")
            os.utime(folder / name, (old + i, old + i))
        before = snapshot(folder)
        yield "made", folder
        task = f"demo-{uuid.uuid4().hex[:12]}"
        files = FileActions(journal, [folder])
        todo = tidy.plan(folder)
        yield "plan", plan_words(todo)
        record = TaskRecord(journal, task, "Tidy this folder", "none, fixed rules", local=True)
        tidy.run(files, task, todo)
        record.end("finished")
        receipt = build(journal, task)
        done = [a.kind for a in journal.task(task) if a.state == DONE and a.kind != TASK]
        folders = done.count("file.mkdir")
        yield "moved", {"files": len(done) - folders, "folders": folders, "changes": len(done)}
        yield "receipt", receipt
        report = await UndoEngine(journal, {"file": files, "task": TaskHandler()}).undo_task(task)
        yield "undone", {"undone": report.undone, "exact": snapshot(folder) == before and not report.stopped}
    finally:
        shutil.rmtree(base, ignore_errors=True)
