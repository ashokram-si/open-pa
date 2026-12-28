"""The brain's one journal: opened, checked, expired and set aside here.

It is opened when the first app that supports undo connects, so a brain that
serves only older clients writes nothing new.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sqlite3
import threading
import time
from functools import partial
from pathlib import Path

from ..datadir import UNDO_FILE as FILE_NAME
from ..private_dir import ensure_private_dir
from ..redact import MAX_SCAN, redact_value
from ..typed_text import hide_secrets, holds_secret
from .journal import KEEP_DAYS, Journal, JournalTampered

LOCK_NAME = "undo.lock"
log = logging.getLogger("openpa.undo")


def is_secret(text: str, *, file_name: bool = False) -> bool:
    """`text` must never reach the disk. `file_name`: it is the path of a file
    or folder, where a date or a time is an ordinary name."""
    if holds_secret(text, file_name=file_name) or hide_secrets(text, file_name=file_name) != text:
        return True
    # Pieces overlap, so a key across a cut is seen whole in one of them.
    step = MAX_SCAN - 4096
    return any(
        redact_value(piece) != piece for piece in (text[i : i + MAX_SCAN] for i in range(0, max(len(text), 1), step))
    )


class UndoService:
    def __init__(self, data_dir: str | os.PathLike | None):
        self.folder = Path(data_dir or "~/.openpa").expanduser()
        self.journal: Journal | None = None
        self.notice = ""  # told to the user once: the history was set aside, or can't be kept
        self.active: set[str] = set()  # tasks running now, never "cut off"
        # Cut-off tasks not answered yet. The app opens a connection for each task,
        # so an offer outlives the one it was first made in.
        self.cut_off: dict[str, None] = {}
        # One undo or crash check at a time, over all connected apps: each
        # would settle the rows the other is working on.
        self.turn = asyncio.Lock()
        # Rows of any app that are still to be written: an undo waits for them.
        self.saving: set[asyncio.Future] = set()
        self._opened = False
        self._lock = threading.Lock()
        self._held: int | None = None
        self._expired = 0.0

    def open(self) -> Journal | None:
        """The journal, opened on the first call. None: it can't be kept, and
        every change asks first. Never raises. Call it off the event loop."""
        with self._lock:
            if not self._opened:
                self._opened = True
                try:
                    self._open()
                except Exception as exc:  # noqa: BLE001 - no journal is a state the gate handles
                    log.error("undo journal: %s", type(exc).__name__)
                    self.journal = None
                    self.notice = (
                        f"The undo history can't be saved ({type(exc).__name__}), so nothing can be undone. "
                        "Every change asks you first."
                    )
            self._expire()
            return self.journal

    def _expire(self) -> None:
        """Once a day, also in a brain that runs for months: drop what is
        older than 30 days, and histories that were set aside that long ago."""
        now = time.time()
        if self.journal is None or now - self._expired < 86400:
            return
        self._expired = now
        try:
            self.journal.expire()
            for path in self.folder.glob("undo-damaged-*.sqlite*"):
                if now - path.lstat().st_mtime > KEEP_DAYS * 86400:
                    path.unlink()
        except Exception as exc:  # noqa: BLE001
            self._expired = 0.0  # tried again at the next task
            log.error("undo journal: %s", type(exc).__name__)

    def _open(self) -> None:
        ensure_private_dir(self.folder, str(self.folder))
        self._held = _try_hold(self.folder / LOCK_NAME)
        path = self.folder / FILE_NAME
        journal = None
        try:
            journal = Journal(path, is_secret, partial(is_secret, file_name=True))
            journal.verify()
        except (JournalTampered, sqlite3.DatabaseError, ValueError, KeyError) as exc:
            if isinstance(exc, sqlite3.OperationalError) and not isinstance(exc, JournalTampered):
                raise  # locked, full or read-only: the history itself is fine
            if journal is not None:
                journal.close()
            aside = self._set_aside(path)
            self.notice = (
                "The undo history was changed or damaged outside Open PA, so it isn't used. "
                f"It was kept as {aside.name} in {self.folder}. Earlier tasks can't be undone."
            )
            journal = Journal(path, is_secret, partial(is_secret, file_name=True))
        self.journal = journal

    def _set_aside(self, path: Path) -> Path:
        aside = path.with_name(f"undo-damaged-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000:03d}.sqlite")
        for end in ("", "-wal", "-shm"):
            part = path.with_name(path.name + end)
            if part.exists():
                os.replace(part, aside.with_name(aside.name + end))
        return aside

    @property
    def recovers(self) -> bool:
        """Only one brain at a time may call another run's tasks cut off."""
        return self._held is not None

    def take_notice(self) -> str:
        text, self.notice = self.notice, ""
        return text

    def close(self) -> None:
        with self._lock:
            if self.journal is not None:
                self.journal.close()
                self.journal = None
            if self._held is not None:
                os.close(self._held)
                self._held = None
            self._opened = False


def _try_hold(path: Path) -> int | None:
    from ..safety.acting import _try_lock

    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    if _try_lock(fd):
        return fd
    os.close(fd)
    return None
