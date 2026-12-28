"""Plain file requests need no AI (OPA-ai-77). When anything is unsure, None: the AI plans it."""

import os

import pytest

from openpa.commands import Command, parse_file_line
from openpa.instant_files import MAX_FILES, match


@pytest.fixture
def home(tmp_path):
    for name in ("Downloads", "Documents", "Desktop"):
        (tmp_path / name).mkdir()
    for name in ("rent.pdf", "phone.PDF", "scan.jpg", "old.zip", "Trip 2026.txt", "budget.txt"):
        (tmp_path / "Downloads" / name).write_text("x")
    (tmp_path / "Documents" / "budget.txt").write_text("x")
    (tmp_path / "Downloads" / "Old stuff").mkdir()
    return tmp_path


def lines(text, home):
    found = match(text, home)
    return found and list(found.lines)


@pytest.mark.parametrize(
    "text, want",
    [
        ("Throw away old.zip in my Downloads", ['trash "~/Downloads/old.zip"']),
        ("Please delete the file OLD.ZIP from my downloads folder.", ['trash "~/Downloads/old.zip"']),
        ("Move old dot zip in Downloads to the trash", ['trash "~/Downloads/old.zip"']),
        ("Rename scan.jpg in Downloads to Passport.jpg", ['rename "~/Downloads/scan.jpg" "Passport.jpg"']),
        ("rename trip 2026.txt to Rome.txt in my Downloads", ['rename "~/Downloads/Trip 2026.txt" "Rome.txt"']),
        ("Rename the folder Old stuff in Downloads to Archive", ['rename "~/Downloads/Old stuff" "Archive"']),
        ("Copy budget.txt from Documents to my Desktop", ['copy "~/Documents/budget.txt" "~/Desktop/budget.txt"']),
        ("Move scan.jpg from Downloads to Documents", ['move "~/Downloads/scan.jpg" "~/Documents/scan.jpg"']),
        ("Make a new folder called Taxes in Documents", ['mkdir "~/Documents/Taxes"']),
        ("create a folder on my Desktop named Taxes 2026", ['mkdir "~/Desktop/Taxes 2026"']),
        ("Tidy my Downloads folder", ['tidy "~/Downloads" by type']),
        ("sort my downloads by month", ['tidy "~/Downloads" by month']),
        (
            "Put the PDFs in my Downloads folder into a new folder called Invoices",
            [
                'mkdir "~/Downloads/Invoices"',
                'move "~/Downloads/phone.PDF" "~/Downloads/Invoices/phone.PDF"',
                'move "~/Downloads/rent.pdf" "~/Downloads/Invoices/rent.pdf"',
            ],
        ),
    ],
)
def test_plain_file_requests(text, want, home):
    assert lines(text, home) == want
    assert all(isinstance(parse_file_line(line), Command) for line in want)


@pytest.mark.parametrize(
    "text",
    [
        "Delete everything in Downloads",
        "Delete the report in my Downloads",  # no file has exactly this name
        "Delete old.zip and scan.jpg in Downloads",
        "Delete old.zip",  # where?
        "Delete old.zip in Downloads and empty the trash",
        "Delete old.zip in ../Downloads",
        "Delete ../Documents/budget.txt in Downloads",
        "Don't delete old.zip in Downloads",
        "Rename scan.jpg in Downloads to Passport",  # does the ending stay?
        "Rename scan.jpg in Downloads to old.zip",
        "Rename scan.jpg in Downloads to ../scan.jpg",
        "Rename scan.jpg in Downloads to a.jpg and open it",
        "Copy budget.txt from Documents to Downloads",  # the name is taken there
        "Copy Old stuff from Downloads to Documents",
        "Move scan.jpg from Downloads to Work",
        "Make a folder called Old Stuff in Downloads",  # there already
        "Make a folder called a/b in Downloads",
        "Put the zips in Documents into a new folder called Z",  # there are none
        "Tidy my Music folder",  # not on this computer
        "Tidy my Downloads and my Desktop",
        "Tidy my Downloads by size",
        "Delete old.zip in Downloads\nand more",
        "",
        "x" * 400,
    ],
)
def test_anything_unsure_goes_to_the_ai(text, home):
    assert match(text, home) is None


def test_links_hidden_files_and_odd_names_go_to_the_ai(home):
    down = home / "Downloads"
    os.symlink(home / "Documents", down / "docs")
    (down / ".secret").write_text("x")
    assert match("Delete docs in Downloads", home) is None
    assert match("Delete .secret in Downloads", home) is None
    os.symlink(home / "Documents", home / "Pictures")
    assert match("Tidy my Pictures", home) is None
    if os.name != "nt":
        (down / 'a"b.txt').write_text("x")
        assert match('Delete a"b.txt in Downloads', home) is None


def test_too_many_files_go_to_the_ai(home):
    for i in range(MAX_FILES):
        (home / "Downloads" / f"{i}.pdf").write_text("x")
    assert match("Put the PDFs in Downloads into a new folder called P", home) is None


def test_a_folder_on_another_computer_is_not_even_looked_at(home, monkeypatch):
    monkeypatch.setattr("openpa.instant_files.elsewhere", lambda p: "Downloads" in str(p))
    monkeypatch.setattr("openpa.instant_files.os.scandir", lambda p: pytest.fail(f"looked at {p}"))
    assert match("Tidy my Downloads", home) is None
    assert match("Delete old.zip in Downloads", home) is None
