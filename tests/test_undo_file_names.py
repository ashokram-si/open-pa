"""Ordinary photo names are not card numbers (OPA-undo-time-names)."""

import asyncio
import itertools
import time
import uuid
from functools import partial
from pathlib import Path

import pytest

from brain_host import as_brain_host
from test_undo_server import undo
from test_undo_server_files import home, tree  # noqa: F401 - a fixture
from undo_fake_app import app

from openpa.typed_text import _luhn, forget_all, remember
from openpa.undo import files, osfile
from openpa.undo import journal as j
from openpa.undo.service import is_secret

HEAD, TAIL = "41111", "11111111111"


def lucky(make, n):
    """The first text whose digits pass the card checksum."""
    return next(t for t in map(make, range(n, n + 200)) if _luhn("".join(c for c in t if c.isdigit())))


TIME = lucky(str, 1718000000000)
DATES = {
    "Android": lucky(lambda i: f"Screenshot_20240611-14{i}", 2500),
    "Windows": lucky(lambda i: f"Screenshot 2024-06-11 14{i}", 2500),
    "Signal": lucky(lambda i: f"signal-2024-06-11-14{i}", 2500),
    "Signal with milliseconds": lucky(lambda i: f"signal-2024-06-11-14-25-30-{i}", 100),
    "a camera": lucky(lambda i: f"202406111425{i}", 10),
    "a second copy": lucky(lambda i: f"20240611-14{i} 2", 2500),
}
OTHERS = {
    "month 13": lucky(lambda i: f"20241311-14{i}", 2500),
    "30 February": lucky(lambda i: f"20240230-14{i}", 2500),
    "hour 24": lucky(lambda i: f"20240611-24{i}", 2500),
    "the year 2000": lucky(lambda i: f"20000611-14{i}", 2500),
    "the year 2034": lucky(lambda i: f"20340611-14{i}", 2500),
    "18 digits": lucky(lambda i: f"20240611142530{i}", 1000),
    "a received file": lucky(lambda i: f"received_1234567890123{i}", 100),
    "a Mir card": lucky(lambda i: f"2200061114253{i}", 100),
    "a Mastercard": lucky(lambda i: f"2221061114253{i}", 100),
    "15 digits of an old enRoute card": lucky(lambda i: f"201406111425{i}", 300),
    "said to be a card, with a date": "card 20240611-142530",
    "14 digits": lucky(str, 17180000000000),
    "13 digits of an old Visa card": lucky(str, 4222222222000),
    "13 digits from 2 on": lucky(str, 2000000000000),
    "a time and a number": lucky(lambda i: f"1718000000006 {i}", 100),
    "a time with a dash": lucky(lambda i: f"{i}-1718000000006", 100),
    "said to be a card": f"card {TIME}",
    "said to be a password": f"password is {TIME}",
    "a 16 digit card": f"{HEAD}{TAIL}",
}


@pytest.fixture
def place(tmp_path):
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "a.jpg").write_text("a")
    return files.FileActions(
        j.Journal(tmp_path / "undo.sqlite", is_secret, partial(is_secret, file_name=True)), [tmp_path / "in"]
    )


def test_a_photo_named_by_its_time_is_an_ordinary_file(monkeypatch, tmp_path, home):  # noqa: F811
    as_brain_host(monkeypatch, "macos")
    (home / "Downloads" / f"{TIME}.jpg").write_text("photo")
    can = tmp_path / "can"  # as the real Trash does, it keeps the name
    can.mkdir()
    monkeypatch.setattr(osfile, "trash", lambda p: str(Path(p).rename(can / Path(p).name)))

    async def body():
        async with app(monkeypatch, tmp_path / "data") as a:
            before = tree(home)
            lines = [
                f'mkdir "~/Downloads/{TIME}"',
                f'move "~/Downloads/{TIME}.jpg" "~/Downloads/{TIME}/{TIME}.jpg"',
                f'copy "~/Downloads/{TIME}/{TIME}.jpg" "~/Downloads/photo_{TIME}.jpg"',
                f'trash "~/Downloads/{TIME}/{TIME}.jpg"',
            ]
            got = await a.ask("Sort my Downloads folder", [lines, ['done "ok"']])
            assert got["can_undo"] == 4, got["lines"]
            assert f"Moved {TIME}.jpg to {TIME}" in [x["text"] for x in got["lines"]]
            assert (await undo(a, "task"))["undone"] == 4 and tree(home) == before

    asyncio.run(body())


@pytest.mark.parametrize("name", DATES.values(), ids=DATES)
def test_a_name_with_its_date_and_time_is_ordinary(place, tmp_path, name):
    assert is_secret(name)  # as typed text nothing changed
    row = place.rename("t", tmp_path / "in" / "a.jpg", f"{name}.jpg")
    assert row.state == j.DONE and row.data["dst"].endswith(f"{name}.jpg")


@pytest.mark.parametrize("name", OTHERS.values(), ids=OTHERS)
def test_every_other_number_is_treated_as_before(place, tmp_path, name):
    assert is_secret(name)
    with pytest.raises(files.Refused):
        place.rename("t", tmp_path / "in" / "a.jpg", f"{name}.jpg")
    assert (tmp_path / "in" / "a.jpg").exists()
    assert name not in (tmp_path / "undo.sqlite").read_bytes().decode("latin-1")


def test_a_typed_password_that_looks_like_a_time_stays_secret(place, tmp_path):
    remember(TIME, "password")
    try:
        with pytest.raises(files.Refused):
            place.rename("t", tmp_path / "in" / "a.jpg", f"{TIME}.jpg")
    finally:
        forget_all()


def test_only_names_of_files_are_excepted(tmp_path):
    book = j.Journal(tmp_path / "undo.sqlite", is_secret, partial(is_secret, file_name=True))
    typed = book.prepare("t", "ui.type", j.UNDOABLE, {"before": TIME, "src": TIME})
    assert set(typed.data["withheld"]) == {"before", "src"}
    file = book.prepare("t", "file.move", j.UNDOABLE, {"src": TIME, "note": TIME})
    assert file.data["src"] == TIME and file.data["withheld"] == ["note"]
    book.mark(file.id, j.RUNNING)
    assert book.mark(file.id, j.DONE, dst=TIME).data["dst"] == TIME
    assert is_secret(TIME)


def test_the_user_hears_why_a_name_was_refused(monkeypatch, tmp_path, home):  # noqa: F811
    as_brain_host(monkeypatch, "macos")
    name = OTHERS["14 digits"] + ".jpg"
    (home / "Downloads" / name).write_text("photo")

    async def body():
        async with app(monkeypatch, tmp_path / "data") as a:
            before = tree(home)
            got = await a.ask("Tidy my Downloads", [[f'rename "~/Downloads/{name}" "p.jpg"'], ['done "ok"']])
            (line,) = got["lines"]
            assert line["state"] == "not done" and not line["can_undo"]
            assert "looks like a card number, password or key" in line["text"] and name not in line["text"]
            told = a.planner.seen[1]
            assert "looks like a card number, password or key" in told and "Nothing was changed" in told
            assert tree(home) == before

    asyncio.run(body())


def test_times_from_2001_to_2033_only():
    """13 digits that start with 1 are just that span, and no card has them:
    those that start with 1 have 15 digits (UATP) or 16, 18 or 19 (GPN)."""
    assert time.gmtime(1_000_000_000_000 / 1000).tm_year == 2001
    assert time.gmtime(1_999_999_999_999 / 1000).tm_year == 2033


def test_a_random_id_that_looks_like_a_card_number_changes_nothing(monkeypatch, tmp_path, home):  # noqa: F811
    """About one random id in 540 does. No id goes through the secret check."""
    as_brain_host(monkeypatch, "macos")
    n = itertools.count()

    def unlucky():
        return uuid.UUID(
            f"{HEAD}{TAIL}{'a' * 12}{'abcdef'[(k := next(n)) // 36 % 6]}{'abcdef'[k // 6 % 6]}{'abcdef'[k % 6]}a"
        )

    monkeypatch.setattr(uuid, "uuid4", unlucky)
    assert is_secret(uuid.uuid4().hex)

    async def body():
        async with app(monkeypatch, tmp_path / "data") as a:
            before = tree(home)
            lines = ['move "~/Downloads/b.jpg" "~/Downloads/p.jpg"', 'copy "~/Downloads/c.jpg" "~/Downloads/d.jpg"']
            got = await a.ask("Sort my Downloads folder", [lines, ['type "Plan"', 'done "ok"']])
            assert got["can_undo"] == 3, got["lines"]
            rows = a.journal.task(got["task"])
            assert all(HEAD in x.id and "withheld" not in x.data for x in rows)
            assert (await undo(a, "task"))["undone"] == 3 and tree(home) == before

    asyncio.run(body())
