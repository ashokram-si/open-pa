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
from .journal import Journal
from .receipt import TaskHandler, TaskRecord, build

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
        yield "plan", todo.as_text()
        record = TaskRecord(journal, task, "Tidy this folder", "none, fixed rules", local=True)
        moved, _problems = tidy.run(files, task, todo)
        record.end("finished")
        yield "moved", moved
        yield "receipt", build(journal, task)
        report = await UndoEngine(journal, {"file": files, "task": TaskHandler()}).undo_task(task)
        yield "undone", {"undone": report.undone, "exact": snapshot(folder) == before and not report.stopped}
    finally:
        shutil.rmtree(base, ignore_errors=True)
