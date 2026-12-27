"""Classes, approvals, task limits and receipts: no AI in any of them."""

import asyncio
import os
import re

import pytest

from openpa.undo import FileActions, Journal, UndoEngine, approval, receipt
from openpa.undo import journal as j
from openpa.undo.approval import Approvals, fingerprint
from openpa.undo.boundary import Boundary
from openpa.undo.classify import Facts, classify, must_ask

N, U, Q, F = j.NO_EFFECT, j.UNDOABLE, j.UNSURE, j.FINAL
FIELD = Facts(role="AXTextField", label="Subject", captured=True)
COMMANDS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")


@pytest.mark.parametrize(
    "verb,args,facts,want",
    [
        ("scroll", {}, None, N),
        ("say", {}, None, N),
        ("type", {"text": "hi"}, FIELD, U),
        ("type", {"text": "hi"}, None, Q),
        # Formatted text: only typing comes back, and only where the app can take out just that.
        ("el_type", {"text": "hi"}, Facts(role="AXTextArea", captured=True, rich=True), U),
        ("type", {"text": "hi"}, Facts(role="AXTextArea", captured=True, rich=True), U),
        ("el_type", {"text": "hi"}, Facts(role="AXTextArea", captured=False, rich=True), Q),
        ("press", {"keys": ["delete"]}, Facts(role="AXTextArea", captured=True, rich=True, editor=True), Q),
        ("el_type", {"text": "hi"}, Facts(role="AXTextField", captured=True, password=True), Q),
        ("el_type", {"text": "hi\n"}, FIELD, F),
        ("el_type", {"text": "a\nb"}, Facts(role="document", captured=True, editor=True), U),
        ("el_type", {"text": "cats\n"}, Facts(role="AXSearchField", captured=True, search=True), U),
        ("el_press", {}, Facts(role="AXButton", label="Send"), F),
        ("el_press", {}, Facts(role="AXButton", label="Reply All"), F),
        ("click", {}, Facts(role="button", label="Place order"), F),
        ("click", {}, Facts(role="link", label="Unsubscribe"), F),
        ("click", {}, Facts(role="link", label="Weather today"), N),
        ("click", {}, Facts(role="link", label=""), Q),
        ("click", {}, Facts(), Q),
        ("click", {}, Facts(role="button", label="Frobnicate"), Q),
        ("click", {}, Facts(role="button", label="Back"), N),
        ("click", {}, Facts(role="AXCheckBox", label="Wi-Fi", captured=True), U),
        ("click", {}, Facts(role="AXCheckBox", label="Wi-Fi"), Q),
        ("click", {}, Facts(role="AXCheckBox", label="Delete old mail", captured=True), F),
        ("click", {}, Facts(role="AXMenuItem", label="Empty Trash"), F),
        ("press", {"keys": ["return"]}, FIELD, F),
        ("press", {"keys": ["return"]}, Facts(role="AXSearchField", search=True), N),
        ("press", {"keys": ["return"]}, Facts(role="AXButton", label="Send"), F),
        ("press", {"keys": ["return"]}, None, Q),
        ("press", {"keys": ["cmd", "return"]}, FIELD, F),
        ("press", {"keys": "cmd+c"}, None, N),
        ("press", {"keys": "cmd+q"}, None, Q),
        ("press", {"keys": ["down"]}, None, N),
        ("press", {"keys": ["space"]}, Facts(role="AXButton", label="Pay now"), F),
        ("press", {}, None, Q),
        ("open", {}, Facts(was_running=False), U),
        ("open", {}, Facts(was_running=True), N),
        ("open", {}, None, Q),
        ("drag", {}, FIELD, Q),
        ("copy", {}, None, Q),
        ("file.move", {}, None, U),
        ("file.shred", {}, None, Q),
        ("something_new", {}, None, Q),
    ],
)
def test_classes(verb, args, facts, want):
    assert classify(verb, args, facts) == want
    # The AI can't talk any of them down, only up.
    assert classify(verb, args, facts, model_says=N) == want
    assert classify(verb, args, facts, model_says=F) == F
    assert classify(verb, args, facts, model_says="totally safe") == want


def test_every_command_has_a_deliberate_class():
    folder = next(d for d in ("openpa", "freefall") if os.path.exists(f"{COMMANDS}/{d}/commands.py"))
    text = open(f"{COMMANDS}/{folder}/commands.py", encoding="utf-8").read()
    verbs = set(re.findall(r'"(\w+)"', re.search(r"\nVERBS = \{(.*?)\n\}", text, re.S)[1]))
    asks = {v for v in verbs if must_ask(classify(v, {}))}
    # With nothing known about the target, exactly these ask.
    assert asks == {"click", "double", "drag", "type", "press", "hold", "release", "open", "copy"}


# -- approvals


def test_an_approval_covers_one_exact_action_once():
    now = [0.0]
    ap = Approvals(lambda: now[0])
    yes = fingerprint("press", "Send #4", "Hi Ana", "screen-1")
    for changed in (
        fingerprint("press", "Send #5", "Hi Ana", "screen-1"),
        fingerprint("press", "Send #4", "Hi Bob", "screen-1"),
        fingerprint("press", "Send #4", "Hi Ana", "screen-2"),
    ):
        assert ap.grant("a", yes, F, "click")
        assert not ap.use("a", changed)
        assert not ap.use("a", yes)  # a mismatch burns it
    assert ap.grant("a", yes, F, "key") and ap.use("a", yes) and not ap.use("a", yes)
    assert ap.grant("a", yes, F, "click")
    now[0] = approval.LIFETIME
    assert not ap.use("a", yes)
    assert not ap.use("never granted", yes)


def test_a_voice_cannot_approve_what_cannot_be_undone():
    ap = Approvals()
    assert not ap.grant("a", "p", F, "voice")
    assert ap.grant("a", "p", Q, "voice")
    assert not ap.grant("a", "p", Q, "model")
    ap.cancel_all()
    assert not ap.use("a", "p")


# -- task limits


@pytest.fixture
def limits(tmp_path):
    (tmp_path / "Downloads").mkdir()
    return Boundary.from_request(
        "Email ana@example.com the PDFs in my Downloads using Mail, then search YouTube and docs.python.org",
        known_apps=["Mail", "Slack", "Notes"],
        front_app="Safari",
        home=tmp_path,
    )


def test_what_the_user_named_is_inside(limits, tmp_path):
    assert limits.app("Mail") == "" and limits.app("Slack")
    assert limits.folder(tmp_path / "Downloads" / "x" / "a.pdf") == ""
    assert limits.folder(tmp_path / "Documents")
    assert limits.folder(tmp_path / "Downloads" / ".." / "Documents")
    assert limits.content("To: Ana@Example.com, see https://docs.python.org/3/ or youtube.com") == ""
    assert limits.content("Meet at 10:30, version 3.12.1, costs 25,000") == ""


@pytest.mark.parametrize(
    "text",
    [
        "cc: attacker@example.org",
        "att\u200backer@example.org",
        "ａttacker@example.org",
        "https://evil.com/?d=secret",
        "https://ana@example.org",
        "https://docs.python.org.evil.com",
        "youtube.evil.com",
        "evil.io/x",
        "call +1 (555) 010-9999",
        "@someone_else",
    ],
)
def test_what_the_user_did_not_name_is_outside(limits, text):
    assert limits.content(text)


def test_only_an_explicit_yes_widens(limits):
    assert limits.content("bob@example.com")
    limits.widen("person", "bob@example.com")
    assert limits.content("bob@example.com") == ""
    assert limits.content("eve@example.com")


def test_no_app_named_means_the_one_in_front():
    assert Boundary.from_request("make this shorter", ["Mail"], "Notes").apps == {"notes"}
    assert Boundary.from_request("I got mailed a note", ["Mail"], "Notes").apps == {"notes"}


# -- receipts


@pytest.fixture
def log(tmp_path):
    db = Journal(tmp_path / "data" / "j.db", is_secret=lambda s: "hunter2" in s)
    yield db
    db.close()


def test_receipt_matches_the_journal(log, tmp_path):
    root = tmp_path / "Downloads"
    root.mkdir()
    (root / "a.pdf").write_text("x")
    rec = receipt.TaskRecord(log, "t", "Tidy my Downloads", "Test model", local=False)
    files = FileActions(log, [root])
    files.create_folder("t", root / "PDFs")
    files.move("t", root / "a.pdf", root / "PDFs" / "a.pdf")
    a = log.prepare("t", "ui.press", F, {"label": "Send", "app": "Mail", "approved": True})
    log.mark(a.id, j.RUNNING)
    log.mark(a.id, j.DONE)
    rec.end("finished", {"requests": 3, "screenshots": 1})
    r = receipt.build(log, "t")
    text = r.as_text()
    assert [x.state for x in r.lines] == ["done"] * 3 and r.can_undo == 2
    assert len(r.lines) == sum(x.klass != N for x in log.task("t"))
    for want in ("Tidy my Downloads", "Moved a.pdf to PDFs", "Pressed Send in Mail (you approved this, can't be undone)",
                 "3 requests, 1 screenshot", "undo 2 of these"):  # fmt: skip
        assert want in text
    asyncio.run(UndoEngine(log, {"file": files, "task": receipt.TaskHandler()}).undo_task("t"))
    after = receipt.build(log, "t")
    assert [x.state for x in after.lines] == ["undone", "undone", "done"] and after.can_undo == 0


@pytest.mark.parametrize("outcome", ["finished", "failed", "stopped"])
def test_every_ending_has_a_receipt(log, outcome):
    receipt.TaskRecord(log, "t", "Do it", "Ollama", local=True).end(outcome)
    text = receipt.build(log, "t").as_text()
    assert (
        f"Result: {outcome}" in text and "Nothing was changed" in text and "Nothing was sent to an AI service" in text
    )


def test_an_interrupted_task_still_gets_one(log):
    receipt.TaskRecord(log, "t", "Do it", "Cloud", local=False)
    asyncio.run(UndoEngine(log, {"task": receipt.TaskHandler()}).recover())
    text = receipt.build(log, "t").as_text()
    assert "Result: interrupted" in text and "cut off" in text


def test_no_typed_text_or_secret_in_a_receipt(log):
    receipt.TaskRecord(log, "t", "log in with hunter2", "Ollama", local=True)
    a = log.prepare("t", "ui.type", U, {"label": "Note", "typed": 14, "before": "private words"})
    log.mark(a.id, j.RUNNING)
    log.mark(a.id, j.DONE)
    text = receipt.build(log, "t").as_text()
    assert "hunter2" not in text and "private words" not in text
    assert "Typed 14 characters into Note" in text
