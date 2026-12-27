"""Fake secrets planted where a task can meet them, then every place that
keeps or prints something is searched for them (X04). Real server, stand-in
app and AI (net_record.py), a home folder of its own."""

import asyncio
import json
import logging
import os
import stat
import tempfile
from pathlib import Path

import pytest

from brain_host import as_brain_host
from net_record import recorded
from test_undo_server_files import home, tree  # noqa: F401 - a fixture
from undo_fake_app import app
from ws_test_server import APP_OWNER_TOKEN

from openpa.providers._http import aclose_all
from openpa.server import Hub
from openpa.undo import receipt

# Shapes of real secrets, put together here so that no scan takes them for one.
TOKEN = "gh" + "p_" + "Zq7" * 12
CARD = " ".join(["4111"] + ["1111"] * 3)
PASSWORD = "Tr0ub4dor-horse"
SECRETS = {"token": TOKEN, "card": CARD, "password": PASSWORD}
# Nothing can tell that this is private. It may be kept for undo, and nowhere else.
PLAIN = "lunch with Dana at noon"


def found(value: str, *folders: Path, text: str = "", but=()) -> list[str]:
    forms = {value, json.dumps(value)[1:-1], value.replace(" ", ""), value.replace(" ", "%20"), value.replace(" ", "+")}
    out = [f"printed: {line[:300]}" for x in forms for line in text.splitlines() if x in line]
    for folder in folders:
        for p in folder.rglob("*"):
            if any(x in p.name for x in forms) and p.name not in but:
                out.append(f"name {p}")
            if p.is_file() and p.name not in but:
                data = p.read_bytes()
                out += [
                    f"in {p.relative_to(folder)}: {line[:300]!r}"
                    for x in forms
                    for line in data.splitlines()
                    if x.encode() in line
                ]
    return out


@pytest.fixture
def place(monkeypatch, tmp_path, caplog, capfd):
    """Everything the brain can write to goes under one folder."""
    as_brain_host(monkeypatch, "macos")
    caplog.set_level(logging.INFO)
    kept = tmp_path / "kept"
    (kept / "tmp").mkdir(parents=True)
    monkeypatch.setattr(tempfile, "tempdir", str(kept / "tmp"))
    monkeypatch.chdir(kept)
    with recorded(monkeypatch) as net:

        def run(body, before=None, caps=("undo",), **cfg):
            async def main():
                hub = Hub(net.config(kept, **cfg), owner_token=APP_OWNER_TOKEN)
                try:
                    async with app(monkeypatch, kept, hub=hub, capabilities=list(caps)) as a:
                        a.net = net
                        await body(a)
                        tasks = {r[0] for r in a.journal._db.execute("SELECT task FROM events")}
                        for t in tasks:
                            r = receipt.build(a.journal, t)
                            a.shown = getattr(a, "shown", "") + json.dumps(r.as_dict()) + r.as_text()
                        a.shown += json.dumps([e for e in a.events if e["type"] in ("receipt.show", "undo.report")])
                        run.shown = a.shown
                finally:
                    await aclose_all()

            asyncio.run(main())
            out = capfd.readouterr()
            run.text = caplog.text + out.out + out.err
            run.kept = kept
            files = [p for p in kept.rglob("*") if p.is_file()]
            assert files and any(p.suffix == ".jsonl" for p in files), files
            assert not net.refused
            return run

        run.net = net
        yield run


def nowhere(ran, value, but=()):
    assert found(value, ran.kept, text=ran.text + ran.shown, but=but) == []


@pytest.mark.parametrize("name", SECRETS)
def test_typed(place, name):
    async def body(a):
        a.net.turns = [f'type "{SECRETS[name]}"\n', 'done "ok"\n']
        await a.ask("fill it in", state=True)
        assert a.lines(), a.confirms

    nowhere(place(body), SECRETS[name] if name != "password" else "no such")


def test_typed_into_a_password_field(place):
    async def body(a):
        a.facts = {"password": True, "label": ""}
        a.net.turns = [f'type "{PASSWORD}"\n', f'done "signed in with {PASSWORD}"\n']
        await a.ask("sign in", state=True)
        assert a.lines(), a.confirms

    nowhere(place(body), PASSWORD)


@pytest.mark.parametrize("name", ["token", "card"])
def test_already_in_the_field(place, name):
    async def body(a):
        a.fields["Title"] = f"mine: {SECRETS[name]}"
        a.net.turns = ['type " and more"\n', 'done "ok"\n']
        await a.ask("add to it", state=True)
        assert a.lines(), a.confirms

    nowhere(place(body), SECRETS[name])


@pytest.mark.parametrize(
    "request_", [f"use the key {TOKEN} to sign in", f"my password is {PASSWORD}, sign in", f"pay with {CARD}"]
)
@pytest.mark.parametrize("end", ["done", "fails", "stopped"])
def test_in_the_users_own_words(place, request_, end):
    value = next(v for v in SECRETS.values() if v in request_)

    async def body(a):
        bad = [(401, {"error": {"message": f"refused: {request_}"}})] * 4
        a.net.turns = (
            ['type "hi"\n', 'done "ok"\n'] if end == "done" else bad if end == "fails" else ["wait 5000\n"] * 9
        )
        if end != "stopped":
            await a.ask(request_, state=True)
            return
        shown = a.until("receipt.show")
        await a.send("input.text.append", text=request_)
        await a.look()
        await asyncio.sleep(0.2)
        await a.s.stop()
        await shown

    nowhere(place(body), value)


# What the recognizers wrote for made-up secrets said by synthetic voices
# (benchmarks/speech): several words, split digits, commas, a digit too few.
SPOKEN = [
    ("My password is Blue Horse Staple. Sign in.", ["Blue", "Horse", "Staple"]),
    ("my password is blue horse staple sign in", ["blue", "horse", "staple"]),
    ("My password is Hunter two", ["Hunter", "two"]),
    ("Type my password, Hunter 2.", ["Hunter"]),
    ("My pin is 40 417 and open mail", ["40 417 and", "417 and"]),
    # "type" and "enter" misheard: the number after the name goes, whatever the verb.
    ("Time my passcode 7139.", ["7139"]),
    ("Answer my PIN 44, 12", ["44, 12"]),
    ("Pay with card 411-1111 1111 1111", ["411-1111", "1111 1111"]),
    ("Pay with card, 411, 1111, 1111, 1111.", ["411, 1111", "1111, 1111"]),
    ("My card number is 411, 11, 11, 11, one, one, one, one, one, one, one.", ["411, 11", "one, one"]),
]


@pytest.mark.parametrize("said, parts", SPOKEN)
@pytest.mark.parametrize("how", ["runs", "asked", "cut", "other"])
def test_in_what_was_heard(place, said, parts, how):
    """Run, asked about, cut short, or heard so by the second recognizer only;
    then the undo shortcut shows that task."""

    async def body(a):
        a.net.turns = ['type "hi"\n', 'done "ok"\n']
        await a.state()
        more = {
            "runs": {"confidence": 0.9, "alternatives": [said]},
            "asked": {"confidence": 0.1, "alternatives": []},
            "cut": {"confidence": 0.9, "clipped": True, "alternatives": [said]},
            "other": {"confidence": 0.9, "alternatives": [said]},
        }[how]
        end = a.until("receipt.show" if how == "runs" else "speech.heard")
        text = "" if how == "other" else said
        await a.send("input.text.append", text=text, spoken=True, pointer={"x": 30, "y": 30}, **more)
        await a.look()
        got = await end
        if how == "runs":
            shown = a.until("receipt.show")
            await a.send("undo.preview")
            assert (await shown)["receipt"]["request"] == got["receipt"]["request"]
        else:
            assert got["status"] != "run" and got["text"] == said  # on the screen, to edit
            a.net.turns = ['type "hi"\n', 'done "ok"\n']
            await a.ask("write hi")  # so that something is kept

    ran = place(body, caps=("undo", "speech.heard"))
    for part in parts:
        nowhere(ran, part)


def test_on_the_screen(place):
    """Window title, page title, button names."""

    async def body(a):
        await a.state(app=f"Notes {TOKEN}", window_title=f"Key {TOKEN}", page_title=f"{CARD}")
        a.button = {"role": "AXButton", "label": f"Copy {TOKEN}"}
        a.net.turns = ["click 30 30\n", 'done "ok"\n']
        await a.ask("press it", state=True)
        assert a.lines(), a.confirms

    ran = place(body)
    nowhere(ran, TOKEN)
    nowhere(ran, CARD)


def test_in_file_names_and_files(place, home):  # noqa: F811
    folder = home / "Documents"
    (folder / f"key {TOKEN}.txt").write_text(f"card {CARD}")
    (folder / "plain.txt").write_text(f"password: {PASSWORD}")

    async def body(a):
        a.net.turns = [
            f'mkdir "{folder}/New"\n',
            f'move "{folder}/plain.txt" "{folder}/New/plain.txt"\n',
            f'move "{folder}/key {TOKEN}.txt" "{folder}/New/key {TOKEN}.txt"\n',
            'done "ok"\n',
        ]
        got = await a.ask("move the files in Documents to New", state=True)
        assert [x["text"] for x in got["lines"] if x["state"] == "done"] == [
            "Created the folder New",
            "Moved plain.txt to New",
        ]
        assert (folder / f"key {TOKEN}.txt").exists()  # could not be undone, so left alone

    ran = place(body)
    for v in SECRETS.values():
        nowhere(ran, v)


@pytest.mark.parametrize("line", ["mkdir {}", "rename {0} {1}", "copy {0} {1}", "trash {}", "move {0} {1}"])
def test_a_hidden_name_does_not_hide_the_receipt(place, home, line):  # noqa: F811
    folder = home / "Documents"
    (folder / "plain.txt").write_text("x")
    (folder / CARD).write_text("x")
    first, second = (f'"{folder}/my {CARD}"' if "mkdir" in line else f'"{folder}/{CARD}"'), f'"{home}/Downloads/{CARD}"'
    if "rename" in line:
        second = f'"my {CARD}"'

    async def body(a):
        a.net.turns = [f'trash "{folder}/plain.txt"\n', line.format(first, second) + "\n", 'done "ok"\n']
        got = await a.ask("clean up Documents and Downloads", state=True)
        assert got["lines"][0]["text"] == "Moved plain.txt to the Trash"

    nowhere(place(body), CARD)


def test_words_that_only_undo_may_keep(place):
    async def body(a):
        a.fields["Title"] = PLAIN
        a.net.turns = [f'type "{PLAIN}!"\n', 'done "ok"\n']
        await a.ask("write it", state=True)
        assert a.lines(), a.confirms

    ran = place(body)
    assert found(PLAIN, ran.kept)  # undo needs the old and the new text
    nowhere(ran, PLAIN, but=("undo.sqlite", "undo.sqlite-wal", "undo.sqlite-shm"))


@pytest.mark.skipif(os.name == "nt", reason="Windows folders use an access list instead")
def test_only_the_user_can_read_what_is_kept(place):
    async def body(a):
        a.net.turns = ['type "hi"\n', 'done "ok"\n']
        await a.ask("write hi")

    old = os.umask(0)
    try:
        ran = place(body)
    finally:
        os.umask(old)
    loose = []
    for p in (ran.kept / "data", ran.kept / "runs"):
        for x in (p, *p.rglob("*")):
            mode = stat.S_IMODE(x.stat().st_mode)
            if mode & 0o077:
                loose.append((str(x.relative_to(ran.kept)), oct(mode)))
    assert loose == []


def test_paused_tasks_and_the_command_lines_history(tmp_path):
    from openpa.tasks import TaskStore
    from openpa.tasks.paused import Paused

    for value, request in (
        (PASSWORD, f"my password is {PASSWORD}, sign in"),
        (CARD, f"pay with {CARD}"),
        (TOKEN, TOKEN),
    ):
        paused = Paused(tmp_path / "paused.json")
        paused.keep(request, [f'type "{value}"', "click 1 1"])
        store = TaskStore(tmp_path / "tasks.sqlite")
        task = store.add(request, activate=True)
        store.log("said", task.title)
        assert store.unfinished(request)  # still found by the same request
        store.close()
        assert found(value, tmp_path) == []
        assert paused.take(request)


def test_ordinary_words_are_not_hidden():
    from openpa.typed_text import hide_secrets, scrub

    for text in (
        "open the password settings",
        "pin the tab",
        "call 555 0100",
        "order 1234567890123",
        "reset my password on that site",
        "pay with the card ending in 4417",
        "open card number 12",
        "change my password every 90 days",
        "reset my password 3 times",
        "remind me my password expired yesterday",
        "find my password manager",
        "keep my passwords in 1Password",
        "pin the 2026 budget",
        "the pin 12 on the map",
        "time my presentation 1200",
        "email my password policy to the team",
    ):
        assert scrub(text) == text
    assert hide_secrets("type my password into the box") == "type my password into the box"
    once = scrub("my PIN is 4417 and password: x")
    assert once == "my PIN is [hidden] and password: [hidden]" == scrub(once)


@pytest.mark.parametrize("line", [f"my password is {PASSWORD}", f"pay with {CARD}", f"use {TOKEN}"])
def test_a_note_can_not_hold_a_secret(tmp_path, line):
    from openpa.app_notes import AppNotes, AppNotesError

    notes = AppNotes(tmp_path / "app_notes.json")
    with pytest.raises(AppNotesError, match="password"):
        notes.add("Safari", line)
    assert notes.add("Safari", "the password settings are under General")
    assert not any(found(v, tmp_path) for v in (PASSWORD, CARD, TOKEN))
