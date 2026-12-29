"""Create, move, rename, copy and trash files, each with an undo.

Rules that hold for every action, including undo:
- only inside the folders the user named, after links are resolved
- never overwrite: the system call itself fails if the name is taken
- no permanent delete: removed files go to the Trash or Recycle Bin
- the journal has the intent before the file system changes

The secret-file and program-extension lists come from OpenUltron
`server/assistant_tools.py` (Apache-2.0), narrowed to whole words.
"""

from __future__ import annotations

import errno
import os
import re
import stat
import sys
import unicodedata
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import osfile
from .engine import Conflict
from .journal import DONE, FAILED, RUNNING, UNDOABLE, UNKNOWN, Action, Journal
from .said import said

SECRET_FILE = re.compile(
    r"(^\.env(\..+)?$|\.(pem|key|pfx|p12|kdbx|keychain(-db)?)$|^id_(rsa|dsa|ecdsa|ed25519)"
    r"|(^|[^a-z])(passwords?|passwd|secrets?|credentials?|wallet|seed phrase|recovery (key|codes?))([^a-z]|$))",
    re.I,
)
SECRET_DIRS = {".ssh", ".gnupg", ".aws", ".kube", ".docker", "keychains"}
PROGRAM_EXT = {
    ".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".hta", ".scr",
    ".lnk", ".jar", ".py", ".pyw", ".reg", ".com", ".cpl", ".msc", ".url", ".iso", ".img", ".app",
    ".command", ".terminal", ".sh", ".pkg", ".workflow", ".scpt",
}  # fmt: skip
BAD_WINDOWS_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]|[. ]$|^(con|prn|aux|nul|com\d|lpt\d)(\.|$)', re.I)


ELSEWHERE = "That is on another computer, so I leave it alone."


# Undo needs the names, and the journal never keeps such a one.
SECRET_NAME = "a name here looks like a card number, password or key, and I never write those down"


# Letters for the ten digits, see part_name.
_NO_DIGITS = str.maketrans("0123456789", "ghijklmnop")


def part_name() -> str:
    """A fresh name for an unfinished copy. It goes into the journal, which
    keeps no text that looks like a secret. Random digits look like a card
    number about once in 540 names, and the copy was then refused. So it has
    no digits."""
    return f".openpa-{uuid.uuid4().hex.translate(_NO_DIGITS)}.part"


class Refused(Exception):
    """A plain sentence for the user. Nothing was changed."""


def identity(path: str | Path) -> dict[str, Any] | None:
    """What makes this the same, unchanged item. None if nothing is there."""
    try:
        st = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    kind = (
        "link" if stat.S_ISLNK(st.st_mode)
        else "folder" if stat.S_ISDIR(st.st_mode)
        else "file" if stat.S_ISREG(st.st_mode)
        else "other"
    )  # fmt: skip
    out = {"kind": kind, "dev": st.st_dev, "ino": st.st_ino}
    if kind == "file":
        out |= {"size": st.st_size, "mtime": st.st_mtime_ns}
    return out


def same(a: dict | None, b: dict | None, moved_drive: bool = False) -> bool:
    if a is None or b is None:
        return False
    # Never `dev`: the number of a drive can differ after a restart or a reconnect.
    keys = ("kind", "size", "mtime") if moved_drive else ("kind", "ino", "size", "mtime")
    return all(a.get(k) == b.get(k) for k in keys)


def _own(journal: Journal | None) -> list[Path]:
    """Open PA's own data and settings. Moving them away would turn undo and
    the user's limits off, so no file command touches them."""
    home = Path.home()
    own = [home / ".openpa", home / ".config" / "openpa"]
    if (path := getattr(journal, "path", None)) is not None:
        own += [Path(str(path) + end) for end in ("", "-wal", "-shm", "-journal")]
    return [Path(os.path.realpath(p)) for p in own]


def _is_own(real: Path, own: list[Path]) -> bool:
    # Without case: both systems open ".OpenPA" as ".openpa".
    a = Path(str(real).casefold())
    return any(a.is_relative_to(b) or b.is_relative_to(a) for b in (Path(str(p).casefold()) for p in own))


class FileActions:
    def __init__(self, journal: Journal, roots: Iterable[str | Path]):
        self.journal = journal
        self.own = _own(journal)
        self.roots = []
        for r in roots:
            if osfile.elsewhere(r):
                raise Refused(ELSEWHERE)
            real = Path(os.path.realpath(Path(r).expanduser()))
            if not real.is_dir():
                raise Refused(f"There is no folder called {Path(r).name}.")
            if Path.home().resolve().is_relative_to(real):
                raise Refused("Name a folder inside your home folder, not the whole computer.")
            if any(Path(str(real).casefold()).is_relative_to(str(p).casefold()) for p in self.own):
                raise Refused(f"{real.name} holds Open PA's own data, so I leave it alone.")
            self.roots.append(real)

    # -- checks

    def _inside(self, path: str | Path, root: str | None = None) -> Path:
        """The real place of `path`. The last part is not followed, so a link
        is handled as a link. Its folder is resolved and must be inside."""
        p = Path(path).expanduser()
        if not p.is_absolute() or p.name in ("", ".", "..") or ".." in p.parts:
            raise Refused("That is not a full path to a file or folder.")
        if osfile.elsewhere(p):
            raise Refused(ELSEWHERE)
        real = Path(os.path.realpath(p.parent)) / p.name
        # Undo passes the folder the task was given, so it works after a restart.
        roots = [Path(root)] if root else self.roots
        base = next((r for r in roots if real != r and real.is_relative_to(r)), None)
        if base is None:
            raise Refused(f"{p.name} is outside the folders you named.")
        if _is_own(real, self.own):
            raise Refused(f"{p.name} holds Open PA's own data, so I leave it alone.")
        parts = real.relative_to(base).parts
        if any(x.casefold() in SECRET_DIRS for x in real.parts) or any(SECRET_FILE.search(x) for x in parts):
            raise Refused(f"{p.name} looks like it holds passwords or keys, so I leave it alone.")
        return real

    def _source(self, path: str | Path) -> tuple[Path, dict]:
        src = self._inside(path)
        ident = identity(src)
        if ident is None:
            raise Refused(f"{src.name} isn't there.")
        if not osfile.own_name(src):
            raise Refused(f"{src.name} is another name for a file. Use the name shown in its folder.")
        if ident["kind"] == "other":
            raise Refused(f"{src.name} isn't a normal file.")
        return src, ident

    def _target(self, path: str | Path, src: Path | None = None) -> Path:
        dst = self._inside(path)
        if BAD_WINDOWS_NAME.search(dst.name):
            raise Refused(f"{dst.name!r} can't be used as a name on every computer.")
        if not dst.parent.is_dir():
            raise Refused(f"There is no folder called {dst.parent.name}.")
        if src is not None:
            if dst == src:
                raise Refused("It's already there.")
            if dst.is_relative_to(src):
                raise Refused("A folder can't go inside itself.")
            if dst.suffix.lower() != src.suffix.lower() and dst.suffix.lower() in PROGRAM_EXT:
                raise Refused("I don't rename a file so that it becomes a program.")
        if identity(dst) is not None and not (src and osfile.case_only(src, dst)):
            raise Refused(f"There is already something called {dst.name} there.")
        return dst

    # -- actions

    def _run(self, task: str, kind: str, data: dict, act) -> Action:
        first = Path(data.get("src") or data["dst"])
        data["roots"] = {
            k: str(next(r for r in self.roots if Path(data[k]).is_relative_to(r))) for k in ("src", "dst") if k in data
        }
        action = self.journal.prepare(task, kind, UNDOABLE, data)
        if action.klass != UNDOABLE:  # the name itself was withheld as a secret
            self.journal.mark(action.id, FAILED, why=SECRET_NAME)
            raise Refused(f"I left {first.name} alone: {SECRET_NAME}. Nothing was changed.")
        self.journal.mark(action.id, RUNNING)
        try:
            after = act() or {}
        except Exception as e:
            state, found = split(self.check(self.journal.get(action.id)))
            if isinstance(e, FileExistsError):
                state = FAILED  # the system call refused, so nothing moved
            self.journal.mark(action.id, state, error=type(e).__name__, **found)
            if state == FAILED:
                raise Refused(_plain(e)) from e
            raise
        return self.journal.mark(action.id, DONE, **after)

    def create_folder(self, task: str, path: str | Path) -> Action:
        dst = self._target(path)

        def act():
            os.mkdir(dst)
            return {"after": identity(dst)}

        return self._run(task, "file.mkdir", {"dst": str(dst)}, act)

    def move(self, task: str, source: str | Path, target: str | Path) -> Action:
        src, before = self._source(source)
        dst = self._target(target, src)
        far = os.lstat(dst.parent).st_dev != before["dev"]
        if far and before["kind"] != "file":
            raise Refused("Moving a folder or link to another drive isn't supported yet.")
        if far and osfile.online_only(src):
            raise Refused(f"{src.name} is only in the cloud. Download it first.")
        data = {"src": str(src), "dst": str(dst), "before": before, "far": far}
        if far:
            data["part"] = str(dst.parent / part_name())

        def act():
            _relocate(src, dst, before, data.get("part"))
            return {"after": identity(dst)}

        return self._run(task, "file.move", data, act)

    def rename(self, task: str, source: str | Path, name: str) -> Action:
        if Path(name).name != name or name in ("", ".", ".."):
            raise Refused("That is not a plain file name.")
        return self.move(task, source, Path(source).expanduser().parent / name)

    def copy(self, task: str, source: str | Path, target: str | Path) -> Action:
        src, before = self._source(source)
        dst = self._target(target, src)
        if before["kind"] != "file":
            raise Refused("Copying folders and links isn't supported yet.")
        if osfile.online_only(src):
            raise Refused(f"{src.name} is only in the cloud. Download it first.")
        part = dst.parent / part_name()

        def act():
            _copy_exact(src, part, before)
            made = identity(part)
            osfile.rename_new(part, dst)
            return {"after": made}

        data = {"src": str(src), "dst": str(dst), "before": before, "part": str(part)}
        return self._run(task, "file.copy", data, act)

    def trash(self, task: str, source: str | Path) -> Action:
        src, before = self._source(source)
        if osfile.online_only(src):
            raise Refused(f"{src.name} is only in the cloud, so I couldn't bring it back.")
        if not osfile.has_bin(src):
            raise Refused(f"The drive of {src.name} has no Recycle Bin, so I couldn't bring it back.")

        def act():
            _still(src, before)
            return {"dst": _to_trash(src, before)}

        return self._run(task, "file.trash", {"src": str(src), "before": before}, act)

    # -- undo

    def undo(self, action: Action) -> None:
        d = action.data
        roots = d["roots"]
        if action.kind == "file.mkdir":
            dst = self._inside(d["dst"], roots["dst"])
            now = identity(dst)
            if not same(d.get("after"), now):
                raise Conflict(
                    said("why.replaced", "{name} was moved or replaced.", name=dst.name), d.get("after"), now
                )
            try:
                if os.listdir(dst) == [".DS_Store"] and not (dst / ".DS_Store").is_dir():
                    os.unlink(dst / ".DS_Store")  # Finder writes it when someone looks at the folder
                os.rmdir(dst)  # only ever removes an empty folder
            except OSError as e:
                if e.errno in (errno.ENOTEMPTY, errno.EEXIST) or getattr(e, "winerror", 0) == 145:
                    raise Conflict(
                        said("why.new_files", "{name} has new files in it.", name=dst.name), "empty", "not empty"
                    ) from e
                raise
            return
        if action.kind == "file.copy":
            dst = self._inside(d["dst"], roots["dst"])
            now = identity(dst)
            if not same(d.get("after"), now):
                raise Conflict(
                    said("why.copy_changed", "{name} changed since it was copied.", name=dst.name), d.get("after"), now
                )
            if osfile.has_bin(dst):
                _to_trash(dst, now)
                return
            src = self._inside(d["src"], roots["src"])
            if not same(d["before"], identity(src)) or not osfile.same_bytes(src, dst):
                raise Conflict(
                    said("why.only_copy", "{name} changed, so its copy is the only one left.", name=src.name),
                    d["before"],
                    identity(src),
                )
            os.unlink(dst)  # every byte of it is still in the original
            return
        # Move, rename and trash all go back to where they came from.
        src = self._inside(d["src"], roots["src"])
        place = d.get("dst")
        if place is None and action.kind == "file.trash":
            place = osfile.find_trashed(src, d["before"])  # the journal did not keep it: it looked like a secret
            if place is None:
                raise Conflict(
                    said("why.which_trash", "{name} is in the Trash, but I can't tell which one it is.", name=src.name),
                    d["before"],
                    None,
                )
        if osfile.elsewhere(place):
            raise Refused(ELSEWHERE)
        dst = Path(place) if action.kind == "file.trash" else self._inside(place, roots["dst"])
        want = d["before"] if action.kind == "file.trash" else (d.get("after") or d["before"])
        now = identity(dst)
        # The Trash keeps the item itself, so another one of that name is not it.
        if not same(want, now):
            raise Conflict(said("why.moved", "{name} changed or moved since.", name=src.name), want, now)
        if not src.parent.is_dir():
            raise Conflict(
                said("why.folder_gone", "The folder {name} is gone.", name=src.parent.name), str(src.parent), None
            )
        if identity(src) is not None and not osfile.case_only(dst, src):
            raise Conflict(
                said("why.taken", "Something else is now called {name}.", name=src.name), None, identity(src)
            )
        part = str(src.parent / part_name())
        _relocate(dst, src, now, part)
        if action.kind == "file.trash":
            osfile.forget_trash_record(dst)

    def touches(self, action: Action) -> list[tuple]:
        """Paths, in one case and one Unicode form, as the disk compares them."""
        paths = [action.data.get(k) for k in ("src", "dst")]
        return [
            ("file", *(unicodedata.normalize("NFC", part).casefold() for part in Path(str(p)).parts))
            for p in paths
            if p
        ]

    # -- what really happened

    def check(self, action: Action) -> str | tuple[str, dict]:
        """DONE, FAILED (nothing changed) or UNKNOWN, from the disk alone, with
        anything found out on the way.
        Removes only our own unfinished `.part` copy."""
        d = action.data
        if any(osfile.elsewhere(d[k]) for k in ("src", "dst", "part") if d.get(k)):
            return UNKNOWN  # a folder on the way was swapped for a link to another computer
        part = d.get("part")
        if part and Path(part).name.startswith(".openpa-") and identity(part):
            os.unlink(part)
        if action.kind == "file.mkdir":
            now = identity(d["dst"])
            if now is None:
                return FAILED
            return DONE if same(d.get("after"), now) else UNKNOWN
        src = identity(d["src"])
        if action.kind == "file.copy":
            now = identity(d["dst"])
            if now is None:
                return FAILED
            return DONE if same(d.get("after") or d["before"], now, "after" not in d) else UNKNOWN
        kept = same(d["before"], src, moved_drive=action.state == "undoing")
        if action.kind == "file.trash":
            if kept:
                return FAILED
            if d.get("dst") and same(d["before"], identity(d["dst"])):
                return DONE
            found = osfile.find_trashed(Path(d["src"]), d["before"]) if src is None else None
            return (DONE, {"dst": found}) if found else UNKNOWN
        dst = identity(d["dst"])
        if osfile.case_only(Path(d["src"]), Path(d["dst"])):
            names = os.listdir(Path(d["dst"]).parent)
            return DONE if Path(d["dst"]).name in names else FAILED
        arrived = same(d.get("after") or d["before"], dst, bool(d.get("far")))
        if arrived and src is None:
            return DONE
        if kept and not arrived:
            return FAILED  # whatever is at the new place isn't ours
        return UNKNOWN


def split(result: str | tuple[str, dict]) -> tuple[str, dict]:
    return result if isinstance(result, tuple) else (result, {})


def _plain(e: Exception) -> str:
    if isinstance(e, Refused):
        return str(e)
    if isinstance(e, FileExistsError):
        return "Something with that name appeared there first. Nothing was changed."
    if isinstance(e, PermissionError):
        return "The system did not allow it, or another app is using the file."
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return "The drive is full."
    return "The system could not do that. Nothing was changed."


def _still(path: Path, before: dict) -> None:
    if not same(before, identity(path)):
        raise Refused(f"{path.name} changed while I was working, so I left it alone.")


def _to_trash(path: Path, before: dict) -> str:
    """Trash it and make sure we know where it went. When two apps trash the
    same name at once, macOS can refuse, or name the other app's file."""
    try:
        where = osfile.trash(path)
    except OSError:
        if not same(before, identity(path)):
            raise
        where = osfile.trash(path)
    if same(before, identity(where), moved_drive=True) and (
        sys.platform == "win32" or identity(where)["ino"] == before["ino"]
    ):
        return where
    found = osfile.find_trashed(path, before)
    if found is None:
        raise OSError(errno.EIO, "it is in the Trash, but its place is not known")
    return found


def _copy_exact(src: Path, part: Path, before: dict) -> None:
    osfile.copy_new(src, part)
    _still(src, before)
    made = identity(part)
    if made is None or made["size"] != before["size"] or not osfile.same_bytes(src, part):
        raise OSError(errno.EIO, "the copy does not match")
    if made["mtime"] != before["mtime"]:
        os.utime(part, ns=(before["mtime"], before["mtime"]))


def _relocate(src: Path, dst: Path, before: dict, part: str | None) -> None:
    _still(src, before)
    try:
        osfile.rename_new(src, dst)
        return
    except OSError as e:
        if e.errno != errno.EXDEV and getattr(e, "winerror", 0) != 17:
            raise
    if before["kind"] != "file" or not part:
        raise Refused("Moving a folder or link to another drive isn't supported yet.")
    try:
        _copy_exact(src, Path(part), before)
        osfile.rename_new(Path(part), dst)
    except BaseException:
        if identity(part):
            os.unlink(part)
        raise
    # The checked copy is in place under its final name. Only now drop the old one.
    os.unlink(src)
