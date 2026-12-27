"""File commands and the kinds of path only Windows has."""

import os
from pathlib import PureWindowsPath

import pytest

from openpa.commands import Rejected, parse_file_line
from openpa.undo import osfile
from openpa.undo.boundary import Boundary
from openpa.undo.files import UNKNOWN, FileActions, Refused
from openpa.undo.journal import Journal

SERVER = "//files.example.com/share"


@pytest.fixture
def touched(monkeypatch):
    """Every path that reaches the system, so that a test can show none did."""
    seen = []
    for name in ("lstat", "stat", "readlink", "listdir", "scandir", "mkdir", "rename"):
        real = getattr(os, name)

        def spy(path, *a, _real=real, **kw):
            seen.append(str(path))
            return _real(path, *a, **kw)

        monkeypatch.setattr(os, name, spy)
    return seen


def foreign(seen):
    return [p for p in seen if "example.com" in p or p.lower().startswith(("/net", "/network"))]


@pytest.mark.parametrize(
    "path",
    [
        "//files.example.com/share/a.txt",
        "/\\files.example.com\\share\\a.txt",
        "\\\\files.example.com\\share\\a.txt",
        "//?/UNC/files.example.com/share/a.txt",
        "//files.example.com@SSL/share/a.txt",
        "//./pipe/a",
    ],
)
def test_a_file_command_never_names_another_computer(path):
    """Windows signs in to a server as soon as such a path is looked up, which
    is before the question (OPA-sec-57)."""
    assert PureWindowsPath(path).drive.startswith("\\\\")
    for line in (f'copy "{path}" "~/a.txt"', f'copy "~/a.txt" "{path}"', f'trash "{path}"', f'tidy "{path}" by type'):
        assert isinstance(parse_file_line(line), Rejected), line


@pytest.mark.parametrize("path", ["~/Documents/a.txt", "/Applications/a.txt", "C:\\Work\\a.txt", "C:/Work/a.txt"])
def test_ordinary_paths_still_work(path):
    assert parse_file_line(f'trash "{path}"').args == {"path": path}


def test_links_to_another_computer_are_seen_without_following_them(tmp_path, touched):
    (tmp_path / "deep").mkdir()
    (tmp_path / "share").symlink_to(SERVER)
    (tmp_path / "deep" / "again").symlink_to("../share")
    (tmp_path / "here").symlink_to("deep")
    (tmp_path / "loop").symlink_to("loop")
    for name in ("share", "share/a.txt", "deep/again/a.txt", "here/again", "loop/x"):
        assert osfile.elsewhere(tmp_path / name), name
    for name in ("", "deep/a.txt", "here/a.txt", "missing/a.txt"):
        assert not osfile.elsewhere(tmp_path / name), name
    assert not foreign(touched)


@pytest.mark.parametrize("path", ["/net/files.example.com/a", "/Network/Servers/x", "/System/Volumes/Data/net/x"])
def test_the_macs_automounter_is_left_alone(path, touched, monkeypatch):
    monkeypatch.setattr(osfile, "MAC", True)
    assert osfile.elsewhere(path)
    assert not osfile.elsewhere("/Applications/net/a") and not osfile.elsewhere("/Volumes/Stick/a")
    assert not foreign(touched)


@pytest.mark.parametrize("path", ["file://files.example.com/a", "smb://files.example.com/a", "afp://files.example.com"])
def test_addresses_are_not_paths(path):
    assert osfile.elsewhere(path)


def test_a_drive_letter_of_another_computer(monkeypatch):
    kinds = {"Z:\\": 4, "C:\\": 3}

    class Kernel:
        GetDriveTypeW = staticmethod(kinds.__getitem__)

    monkeypatch.setattr(osfile, "WIN", True)
    monkeypatch.setattr(osfile.ctypes, "windll", type("W", (), {"kernel32": Kernel}), raising=False)
    assert osfile._remote_drive(PureWindowsPath("Z:/a"))
    assert not osfile._remote_drive(PureWindowsPath("C:/a"))


def test_the_task_limits_and_undo_never_look_there(tmp_path, touched):
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    limits = Boundary.from_request(f'tidy "{SERVER}/x" and my documents', home=home)
    assert "another computer" in limits.folder(f"{SERVER}/a.txt")
    assert limits.folder(home / "Documents" / "a.txt") == ""
    files = FileActions(Journal(tmp_path / "j.sqlite"), [home / "Documents"])
    with pytest.raises(Refused, match="another computer"):
        files.trash("t", f"{SERVER}/a.txt")
    with pytest.raises(Refused, match="another computer"):
        FileActions(files.journal, [SERVER])
    # A folder of an old task was swapped for a link to another computer.
    file = home / "Documents" / "sub" / "a.txt"
    file.parent.mkdir()
    file.write_text("x")
    action = files.move("t", file, home / "Documents" / "a.txt")
    file.parent.rmdir()
    file.parent.symlink_to(SERVER)
    touched.clear()
    with pytest.raises(Refused, match="another computer"):
        files.undo(files.journal.get(action.id))
    assert files.check(files.journal.get(action.id)) == UNKNOWN
    assert not foreign(touched)


def test_the_brain_asks_nothing_and_touches_nothing_there(monkeypatch, tmp_path, touched):
    """The real server and planner loop: a page made the AI write these lines."""
    from test_undo_server import WROTE
    from test_undo_server_files import go

    from brain_host import as_brain_host

    as_brain_host(monkeypatch, "macos")
    home = tmp_path / "home"
    (home / "Downloads").mkdir(parents=True)
    (home / "Downloads" / "a.txt").write_text("x")
    (home / "Downloads" / "share").symlink_to(SERVER)
    monkeypatch.setenv("HOME", str(home))

    async def body(a):
        for line in (
            f'copy "{SERVER}/a.txt" "~/Downloads/b.txt"',
            f'copy "~/Downloads/a.txt" "{SERVER}/a.txt"',
            'copy "~/Downloads/a.txt" "~/Downloads/share/a.txt"',
            'tidy "~/Downloads/share"',
            'trash "/Network/Servers/files.example.com/a.txt"',
        ):
            touched.clear()
            await a.ask("Sort my Downloads folder", [[line], WROTE])
            assert not a.confirms, line
            assert not foreign(touched), line
        assert "another computer" in str(a.planner.seen)

    go(monkeypatch, tmp_path, body)
