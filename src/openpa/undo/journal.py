"""The undo journal: what is about to change, then what changed.

Append-only events in one SQLite file. An action's state is its last event, so
nothing is ever rewritten and every event can be hashed into a chain. The chain
shows accidental or casual edits. It does not stop someone who controls the
computer: they can rebuild it.

The locked append and hash-chain approach follows OpenJarvis
`security/audit.py` (Apache-2.0).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PREPARED = "prepared"  # intent and undo data are saved, nothing has changed yet
RUNNING = "running"  # the action may have started
DONE = "done"
FAILED = "failed"  # known not to have changed anything
UNKNOWN = "unknown"  # it may or may not have happened: never retried
UNDOING = "undoing"
UNDONE = "undone"
KEPT = "kept"  # the user chose to leave an interrupted action as it is

# The only moves allowed. Anything else is a bug in the caller.
NEXT = {
    None: {PREPARED},
    PREPARED: {RUNNING, FAILED},
    RUNNING: {DONE, FAILED, UNKNOWN},
    UNKNOWN: {DONE, FAILED, KEPT},
    DONE: {UNDOING},
    UNDOING: {UNDONE, DONE, UNKNOWN},
    FAILED: set(),
    UNDONE: set(),
    KEPT: set(),
}
OPEN = {PREPARED, RUNNING, UNKNOWN, UNDOING}

NO_EFFECT, UNDOABLE, FINAL, UNSURE = "no_effect", "undoable", "not_undoable", "unknown"
CLASSES = {NO_EFFECT, UNDOABLE, FINAL, UNSURE}

GENESIS = "0" * 64
KEEP_DAYS = 30


class JournalTampered(RuntimeError):
    pass


@dataclass
class Action:
    id: str
    task: str
    kind: str
    klass: str
    state: str
    seq: int
    created: float
    data: dict[str, Any] = field(default_factory=dict)


def _digest(prev: str, at: float, action: str, task: str, state: str, data: str) -> str:
    # JSON keeps the fields apart, so moving text between them changes the hash.
    line = json.dumps([prev, at, action, task, state, data], ensure_ascii=True)
    return hashlib.sha256(line.encode()).hexdigest()


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


BUSY_MS = 30  # how long one try waits for another process that writes
BUSY_S = 10.0  # how long a worker thread keeps trying


def is_busy(exc: BaseException) -> bool:
    return isinstance(exc, sqlite3.OperationalError) and "locked" in str(exc)


def _on_a_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


PATHS = {"src", "dst", "part", "roots"}  # of a file action: where a file or folder is


class Journal:
    """`is_secret(text)` says whether a string must never reach the disk, and
    `is_secret_path(text)` the same for where a file or folder is."""

    def __init__(
        self,
        path: str | Path,
        is_secret: Callable[[str], bool] | None = None,
        is_secret_path: Callable[[str], bool] | None = None,
    ):
        self.path = Path(path)
        self._is_secret = is_secret or (lambda _s: False)
        self._is_secret_path = is_secret_path or self._is_secret
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Made before SQLite opens it, so it is never readable by others. The
        # -wal and -shm files copy the mode of the main file.
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        os.close(fd)
        if os.name == "posix":
            os.chmod(self.path, 0o600)
        self._db = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None, timeout=10)
        db = self._db
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")  # the intent is on disk before we act
        db.execute("PRAGMA secure_delete=ON")
        db.execute(
            "CREATE TABLE IF NOT EXISTS events ("
            " seq INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, action TEXT NOT NULL,"
            " task TEXT NOT NULL, state TEXT NOT NULL, data TEXT NOT NULL, hash TEXT NOT NULL)"
        )
        db.execute("CREATE INDEX IF NOT EXISTS by_action ON events(action, seq)")
        db.execute("CREATE INDEX IF NOT EXISTS by_task ON events(task, seq)")
        db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute(f"PRAGMA busy_timeout={BUSY_MS}")

    @classmethod
    def reader(cls, path: str | Path) -> Journal:
        """An existing journal, to read only: it makes no file and changes none."""
        j = cls.__new__(cls)
        j.path, j._lock = Path(path), threading.RLock()
        j._is_secret = j._is_secret_path = lambda _s: False
        j._db = sqlite3.connect(
            f"{j.path.resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False, isolation_level=None, timeout=10
        )
        j._db.execute(f"PRAGMA busy_timeout={BUSY_MS}")
        return j

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # -- writing

    def prepare(self, task: str, kind: str, klass: str, data: dict[str, Any], action_id: str = "") -> Action:
        """Save the intent and the undo data. Call before anything changes.
        `action_id`: a fresh id the caller already gave out for it."""
        if klass not in CLASSES:
            raise ValueError(f"unknown class {klass!r}")
        body = {"kind": kind, "klass": klass, **self._clean(data, kind)}
        if body.get("withheld") and klass == UNDOABLE:
            body["klass"] = UNSURE  # the old value was not saved, so it can't come back
        aid = action_id or uuid.uuid4().hex
        self._append(aid, task, PREPARED, body)
        return self.get(aid)

    def mark(self, action_id: str, state: str, **data: Any) -> Action:
        kind = self.get(action_id).kind if PATHS & data.keys() else ""
        self._append(action_id, None, state, self._clean(data, kind))
        return self.get(action_id)

    def _clean(self, data: dict[str, Any], kind: str) -> dict[str, Any]:
        """Drop any field that holds a secret and name it in `withheld`."""
        kept, withheld = {}, []
        for key, value in data.items():
            path = key in PATHS and kind.startswith("file.")
            if any((self._is_secret_path if path else self._is_secret)(s) for s in _strings(value)):
                withheld.append(key)
            else:
                kept[key] = value
        if withheld:
            kept["withheld"] = withheld
        return kept

    def _append(self, aid: str, task: str | None, state: str, data: dict[str, Any]) -> None:
        """Another process may be writing. A worker thread waits for it. The
        event loop never does: it also reads the user's stop."""
        until = time.monotonic() + (0 if _on_a_loop() else BUSY_S)
        while True:
            try:
                return self._write(aid, task, state, data)
            except sqlite3.OperationalError as exc:
                if not is_busy(exc) or time.monotonic() >= until:
                    raise
            time.sleep(0.02)  # without the lock, so the loop is not held up by it

    def _write(self, aid: str, task: str | None, state: str, data: dict[str, Any]) -> None:
        text = json.dumps(data, ensure_ascii=True, sort_keys=True)
        with self._lock:
            db = self._db
            # Takes the write lock first: two writers must not chain to one row.
            db.execute("BEGIN IMMEDIATE")
            try:
                last = db.execute(
                    "SELECT state, task FROM events WHERE action=? ORDER BY seq DESC LIMIT 1", (aid,)
                ).fetchone()
                now = last[0] if last else None
                if state not in NEXT[now]:
                    raise ValueError(f"{now} can't become {state}")
                task = last[1] if last else task
                at = time.time()
                digest = _digest(self._tail(), at, aid, task or "", state, text)
                db.execute(
                    "INSERT INTO events(at, action, task, state, data, hash) VALUES (?,?,?,?,?,?)",
                    (at, aid, task, state, text, digest),
                )
                db.execute("INSERT OR REPLACE INTO meta VALUES ('tail', ?)", (digest,))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    def _tail(self) -> str:
        row = self._db.execute("SELECT hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        return row[0] if row else self._meta("anchor", GENESIS)

    def _meta(self, key: str, default: str) -> str:
        row = self._db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    # -- reading

    def _build(self, rows: list[tuple]) -> list[Action]:
        out: dict[str, Action] = {}
        for seq, at, aid, task, state, text in rows:
            data = json.loads(text)
            action = out.get(aid)
            if action is None:
                action = out[aid] = Action(aid, task, data.pop("kind"), data.pop("klass"), state, seq, at)
            action.state = state
            action.data.update(data)
        return list(out.values())

    def _select(self, where: str, args: tuple = ()) -> list[Action]:
        with self._lock:
            rows = self._db.execute(
                f"SELECT seq, at, action, task, state, data FROM events {where} ORDER BY seq", args
            ).fetchall()
        return self._build(rows)

    def get(self, action_id: str) -> Action:
        found = self._select("WHERE action=?", (action_id,))
        if not found:
            raise KeyError(action_id)
        return found[0]

    def task(self, task: str) -> list[Action]:
        """The task's actions, oldest first."""
        return self._select("WHERE task=?", (task,))

    def since(self, action: Action) -> list[Action]:
        """What came after it, in any task, oldest first."""
        return self._select(
            "WHERE action IN (SELECT action FROM events GROUP BY action HAVING MIN(seq) > ?)", (action.seq,)
        )

    def between(self, start: float, end: float) -> list[Action]:
        """Every action that began then, in any task, oldest first."""
        return self._select(
            "WHERE action IN (SELECT action FROM events GROUP BY action HAVING MIN(at) >= ? AND MIN(at) <= ?)",
            (start, end),
        )

    def last_task(self) -> str | None:
        """The newest task that still has something to undo."""
        action = self.last_undoable()
        return action.task if action else None

    def last_undoable(self) -> Action | None:
        return self._newest((DONE,), {UNDOABLE})

    def last_change(self) -> Action | None:
        """The newest thing that happened, or may have, whether or not it can
        be undone."""
        return self._newest((DONE, RUNNING, UNKNOWN, UNDOING), {UNDOABLE, UNSURE, FINAL})

    def _newest(self, states: tuple[str, ...], classes: set[str]) -> Action | None:
        # Newest event first, one action at a time: a month of rows must not
        # make "undo" slow.
        with self._lock:
            ids = self._db.execute(
                f"SELECT action FROM events e WHERE state IN ({','.join('?' * len(states))}) AND seq="
                " (SELECT MAX(seq) FROM events WHERE action=e.action)"
                " ORDER BY (SELECT MIN(seq) FROM events WHERE action=e.action) DESC",
                states,
            )
            for (aid,) in ids:
                action = self.get(aid)
                if action.klass in classes:
                    return action
        return None

    def newest_task(self) -> str | None:
        """The task of the newest action, undoable or not. Not a question
        another program asked: it must not hide the user's own receipt."""
        with self._lock:
            row = self._db.execute(
                "SELECT task FROM events WHERE action=(SELECT action FROM events WHERE state=? AND task NOT LIKE 'check-%'"
                " ORDER BY seq DESC LIMIT 1)"
                " LIMIT 1",
                (PREPARED,),
            ).fetchone()
        return row[0] if row else None

    def unfinished(self) -> list[Action]:
        marks = ",".join("?" * len(OPEN))
        return self._select(
            "WHERE action IN (SELECT action FROM events e WHERE seq="
            f" (SELECT MAX(seq) FROM events WHERE action=e.action) AND state IN ({marks}))",
            tuple(OPEN),
        )

    # -- integrity, expiry

    def verify(self) -> None:
        """Raise JournalTampered if a past event was changed, removed or added."""
        with self._lock:
            self._db.execute("BEGIN")  # one view: another writer may be adding rows
            try:
                prev = self._meta("anchor", GENESIS)
                for seq, at, aid, task, state, text, digest in self._db.execute(
                    "SELECT seq, at, action, task, state, data, hash FROM events ORDER BY seq"
                ):
                    if _digest(prev, at, aid, task, state, text) != digest:
                        raise JournalTampered(f"event {seq} does not match")
                    prev = digest
                if prev != self._meta("tail", GENESIS):
                    raise JournalTampered("the newest events are missing")
            finally:
                self._db.execute("ROLLBACK")

    def expire(self, days: float = KEEP_DAYS, now: float | None = None) -> int:
        """Drop old tasks from the start of the journal. A task is dropped only
        whole, and never while one of its actions is unfinished. An unknown
        outcome does not count: nobody may ever answer it."""
        cutoff = (time.time() if now is None else now) - days * 86400
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                rows = self._db.execute("SELECT seq, at, action, task, state, hash FROM events ORDER BY seq").fetchall()
                last = {task: seq for seq, _, _, task, _, _ in rows}
                state = {aid: st for _, _, aid, _, st, _ in rows}
                busy = {task for _, _, aid, task, _, _ in rows if state[aid] in OPEN - {UNKNOWN}}
                reach, cut, anchor = 0, 0, ""
                for seq, at, _aid, task, _st, digest in rows:
                    if at >= cutoff or task in busy:
                        break
                    reach = max(reach, last[task])
                    if reach == seq:  # every task seen so far ends here
                        cut, anchor = seq, digest
                gone = 0
                if cut:
                    gone = self._db.execute("DELETE FROM events WHERE seq<=?", (cut,)).rowcount
                    self._db.execute("INSERT OR REPLACE INTO meta VALUES ('anchor', ?)", (anchor,))
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            if gone:
                self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return gone

    def clear(self) -> None:
        """Forget everything. Nothing can be undone afterwards."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            self._db.execute("DELETE FROM events")
            self._db.execute("DELETE FROM meta")
            self._db.execute("COMMIT")
            self._db.execute("VACUUM")
            self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
