"""The few file calls that differ between macOS and Windows."""

from __future__ import annotations

import ctypes
import errno
import os
import re
import stat
import struct
import sys
import threading
from ctypes import c_bool, c_char_p, c_int, c_uint32, c_void_p, c_wchar_p
from pathlib import Path

MAC, WIN = sys.platform == "darwin", sys.platform == "win32"
_lock = threading.Lock()


# Maps of the Mac's automounter: a look in one connects to the computer named.
AUTOMOUNTED = {"net", "network", "home"}


def _windll():
    return ctypes.windll


def _names_other(path: str) -> bool:
    """The words alone: no call to the system."""
    if re.match(r"[\\/]{2}|[A-Za-z][\w+.-]+:[\\/]{2}", path):
        return True  # \\server\share, //server/share, \\?\UNC\..., \\.\..., file://server/...
    if MAC:
        parts = [p for p in path.casefold().split("/") if p]
        if parts[:3] == ["system", "volumes", "data"]:
            parts = parts[3:]
        return path.startswith("/") and parts[:1] != [] and parts[0] in AUTOMOUNTED
    return False


def _remote_drive(path: Path) -> bool:
    """A drive letter for a folder of another computer. Windows knows without asking it."""
    return WIN and bool(path.drive) and _windll().kernel32.GetDriveTypeW(path.drive + "\\") == 4


def _link_target(path: str) -> str | None:
    """Where a link or a Windows junction points, or None. Never follows it."""
    st = os.lstat(path)
    if not stat.S_ISLNK(st.st_mode) and getattr(st, "st_reparse_tag", 0) != 0xA0000003:
        return None
    # Windows writes a local target as \\?\C:\...
    return re.sub(r"^\\\\\?\\(?=[A-Za-z]:)", "", os.readlink(path))


def elsewhere(path: str | Path) -> bool:
    """Does the path lead to another computer, also through a link, a junction
    or a drive letter? Windows signs in to that computer as soon as such a path
    is looked up, so nothing may touch a path before this said no. Each part is
    looked at only after the part before it was found to be here."""
    todo = os.path.expanduser(str(path))
    for _ in range(40):
        p = Path(todo)
        if _names_other(todo) or _remote_drive(p):
            return True
        here, rest = p.anchor, list(p.parts[1:] if p.anchor else p.parts)
        while rest:
            before, here = here, os.path.join(here, rest.pop(0))
            try:
                target = _link_target(here)
            except (OSError, ValueError):
                return False  # nothing is there, so nothing behind it is either
            if target is not None:
                # What a target names is judged before it is joined and tidied.
                if _names_other(target):
                    return True
                todo = os.path.normpath(os.path.join(before, target, *rest))
                break
        else:
            return False
    return True  # links in a circle


def case_only(a: Path, b: Path) -> bool:
    """True if both names are one item on a disk that ignores case."""
    if a == b or a.parent != b.parent or a.name.casefold() != b.name.casefold():
        return False
    try:
        return os.path.samestat(os.lstat(a), os.lstat(b)) and not ({a.name, b.name} <= set(os.listdir(a.parent)))
    except OSError:
        return False


def rename_new(src: Path, dst: Path) -> None:
    """Rename, and fail with FileExistsError if `dst` exists, in one step."""
    if WIN or case_only(src, dst):
        os.rename(src, dst)  # Windows refuses an existing name by itself
        return
    if MAC:
        lib = ctypes.CDLL(None, use_errno=True)
        fn = lib.renamex_np
        fn.argtypes, fn.restype = [c_char_p, c_char_p, c_uint32], c_int
        if fn(os.fsencode(src), os.fsencode(dst), 4) == 0:  # RENAME_EXCL
            return
        code = ctypes.get_errno()
        if code not in (errno.ENOTSUP, errno.EINVAL):
            raise OSError(code, os.strerror(code), str(src), None, str(dst))
    # Drives without an exclusive rename (some network and USB drives).
    if os.path.lexists(dst):
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(dst))
    os.rename(src, dst)


def copy_new(src: Path, dst: Path) -> None:
    """Copy content, dates and attributes. Never writes over `dst`."""
    if WIN:
        # The system's own copy keeps the other streams, such as the mark that
        # a file came from the internet. True: fail when `dst` exists.
        fn = _windll().kernel32.CopyFileW
        fn.argtypes, fn.restype = [c_wchar_p, c_wchar_p, c_int], c_int
        if not fn(str(src), str(dst), True):
            raise ctypes.WinError()
        return
    if MAC:
        lib = ctypes.CDLL(None, use_errno=True)
        fn = lib.copyfile
        fn.argtypes, fn.restype = [c_char_p, c_char_p, c_void_p, c_uint32], c_int
        # COPYFILE_CLONE: an instant clone where the drive can, else a full
        # copy of data, dates and attributes. It includes EXCL and NOFOLLOW_SRC.
        if fn(os.fsencode(src), os.fsencode(dst), None, 1 << 24) != 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), str(dst))
        return
    import shutil

    with open(src, "rb") as r, open(dst, "xb") as w:
        shutil.copyfileobj(r, w, 1 << 20)
        w.flush()
        os.fsync(w.fileno())
    shutil.copystat(src, dst)


def same_bytes(a: Path, b: Path) -> bool:
    with open(a, "rb") as x, open(b, "rb") as y:
        while True:
            p, q = x.read(1 << 20), y.read(1 << 20)
            if p != q:
                return False
            if not p:
                return True


def online_only(path: Path) -> bool:
    """A cloud file that is listed here but not downloaded."""
    st = os.lstat(path)
    if WIN:
        # OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS
        return bool(st.st_file_attributes & (0x1000 | 0x40000 | 0x400000))
    return bool(getattr(st, "st_flags", 0) & 0x40000000)  # SF_DATALESS


# -- Trash and Recycle Bin


def trash(path: Path) -> str:
    """Move to the Trash or Recycle Bin and return where it is now."""
    if MAC:
        # Two programs trashing the same file name in the same instant can make
        # macOS overwrite one of them (seen on macOS 27.3). The lock rules that
        # out inside Open PA. Finder's Put Back needs this native call.
        with _lock:
            return _mac_trash(path)
    if WIN:
        if not has_bin(path):
            raise PermissionError(errno.EACCES, "this drive has no Recycle Bin", str(path))
        return _win_trash(path)
    raise OSError(errno.ENOTSUP, "no trash on this system")


def own_name(path: Path) -> bool:
    """Is this the item's real name? Windows also finds a file by a short name
    (REPORT~1.PDF), with a dot or space at the end, or by one of its streams
    (a.txt::$DATA). The Recycle Bin and our checks know only the real one."""
    if not WIN:
        return True
    return path.name.casefold() in (n.casefold() for n in os.listdir(path.parent))


def has_bin(path: Path) -> bool:
    """Windows has a Recycle Bin on fixed drives only. Elsewhere it offers to
    delete for good, which has no way back."""
    return not WIN or _windll().kernel32.GetDriveTypeW(path.drive + "\\") == 3


def find_trashed(src: Path, before: dict) -> str | None:
    """Where an item went if we stopped before writing its new place down."""
    if WIN:
        want = str(src).casefold()
        hits = [t for s, t in _bin_records(src.drive) if s.casefold() == want]
    else:
        import pwd

        bins = [Path(pwd.getpwuid(os.getuid()).pw_dir) / ".Trash"]  # macOS ignores HOME
        if len(src.parts) > 2 and src.parts[1] == "Volumes":
            bins.append(Path(*src.parts[:3]) / ".Trashes" / str(os.getuid()))
        hits = []
        for folder in bins:
            try:
                hits += list(folder.iterdir())
            except OSError:
                continue
    found = []
    for path in hits:
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if st.st_ino == before["ino"] and st.st_dev == before["dev"]:
            found.append(str(path))
    return found[0] if len(found) == 1 else None


def forget_trash_record(trashed: Path) -> None:
    """After a restore on Windows, drop the bin's record of the item."""
    if WIN and trashed.name.startswith("$R"):
        record = trashed.with_name("$I" + trashed.name[2:])
        if record.exists():
            record.unlink()


def _mac_trash(path: Path) -> str:
    objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
    objc.objc_getClass.restype = objc.sel_registerName.restype = c_void_p
    objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [c_char_p]
    objc.objc_autoreleasePoolPush.restype = c_void_p
    objc.objc_autoreleasePoolPop.argtypes = [c_void_p]

    def send(obj, name, *args, types=(), result=c_void_p):
        call = ctypes.CFUNCTYPE(result, c_void_p, c_void_p, *types)(("objc_msgSend", objc))
        return call(obj, objc.sel_registerName(name), *args)

    def cls(name):
        return objc.objc_getClass(name)

    pool = objc.objc_autoreleasePoolPush()
    try:
        text = send(cls(b"NSString"), b"stringWithUTF8String:", os.fsencode(path), types=(c_char_p,))
        url = send(cls(b"NSURL"), b"fileURLWithPath:", text, types=(c_void_p,))
        manager = send(cls(b"NSFileManager"), b"defaultManager")
        where, error = c_void_p(), c_void_p()
        ok = send(
            manager, b"trashItemAtURL:resultingItemURL:error:", url,
            ctypes.byref(where), ctypes.byref(error),
            types=(c_void_p, c_void_p, c_void_p), result=c_bool,
        )  # fmt: skip
        if not ok or not where:
            raise OSError(errno.EPERM, "the Trash did not take it", str(path))
        return os.fsdecode(send(send(where, b"path"), b"fileSystemRepresentation", result=c_char_p))
    finally:
        objc.objc_autoreleasePoolPop(pool)


def _bin_records(drive: str):
    """(original path, trashed file) for each item in this user's bin."""
    root = Path(drive + "\\$Recycle.Bin")
    try:
        users = list(root.iterdir())
    except OSError:
        return
    for user in users:
        try:
            records = [p for p in user.iterdir() if p.name.startswith("$I")]
        except OSError:
            continue  # another user's bin
        for rec in records:
            try:
                raw = rec.read_bytes()
            except OSError:
                continue
            item = parse_bin_record(raw)
            if item:
                yield item, rec.with_name("$R" + rec.name[2:])


def parse_bin_record(raw: bytes) -> str | None:
    """The original path in a `$I` file: version 2 (Windows 10+) or 1."""
    if len(raw) < 28:
        return None
    version = struct.unpack_from("<q", raw)[0]
    if version == 2:
        count = struct.unpack_from("<i", raw, 24)[0]
        text = raw[28 : 28 + count * 2]
    elif version == 1:
        text = raw[24 : 24 + 520]
    else:
        return None
    return text.decode("utf-16-le", "replace").split("\0", 1)[0]


def _win_trash(path: Path) -> str:
    from ctypes import wintypes

    class Op(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND), ("func", wintypes.UINT), ("src", c_void_p), ("dst", c_void_p),
            ("flags", ctypes.c_ushort), ("aborted", wintypes.BOOL), ("maps", c_void_p),
            ("title", wintypes.LPCWSTR),
        ]  # fmt: skip

    want = str(path).casefold()
    drive = path.drive
    with _lock:
        before = {str(t) for src, t in _bin_records(drive) if src.casefold() == want}
        names = ctypes.create_unicode_buffer(str(path) + "\0")  # the list ends with two nulls
        op = Op(None, 3, ctypes.cast(names, c_void_p), None, 0x0040 | 0x0010 | 0x0004 | 0x0400 | 0x4000)
        # ALLOWUNDO, NOCONFIRMATION, SILENT, NOERRORUI, WANTNUKEWARNING: the
        # last one makes it fail instead of deleting an item too big for the bin.
        fn = ctypes.windll.shell32.SHFileOperationW
        fn.argtypes, fn.restype = [ctypes.POINTER(Op)], c_int
        code = fn(ctypes.byref(op))
        if code or op.aborted:
            raise PermissionError(errno.EACCES, f"the Recycle Bin did not take it ({code})", str(path))
        found = [t for src, t in _bin_records(drive) if src.casefold() == want and str(t) not in before]
    if len(found) != 1:
        raise OSError(errno.EIO, "moved to the Recycle Bin, but its place is not known", str(path))
    return str(found[0])
