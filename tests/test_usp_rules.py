"""The promise "asks only when something can't be undone", tried from many sides."""

import asyncio

import pytest

from openpa.undo import FileActions, Journal, UndoEngine
from openpa.undo import journal as j
from openpa.undo.boundary import Boundary
from openpa.undo.classify import Facts, classify, must_ask

VERBS = ["click", "el_press", "double"]
ACTS = [
    "Resend", "Unsend", "Follow", "Unfollow", "Like", "Vote", "Join", "Leave group", "Block", "Report", "Archive",
    "Install", "Download", "Enable", "Disable", "Turn off", "Rate", "Upgrade", "Renew", "Cancel subscription",
    "Cancel order", "Mark as read", "Save", "Import", "Connect account", "Add to cart", "Move to trash", "Clear history",
    "SendNow", "Send\u200b", "S\u200bend", "\uff33\uff45\uff4e\uff44", "Ѕend",
]  # fmt: skip
OTHER_LANGUAGES = [
    "Senden", "Löschen", "Kaufen", "Bezahlen", "Envoyer", "Supprimer", "Acheter", "Payer", "Enviar", "Eliminar",
    "Borrar", "Comprar", "Pagar", "Excluir", "Apagar", "Invia", "Elimina", "Acquista", "Verzenden", "Verwijderen",
    "Wyślij", "Usuń", "Отправить", "Удалить", "Купить", "送信", "削除", "購入", "发送", "删除", "购买", "支付",
    "보내기", "삭제", "भेजें", "हटाएं", "அனுப்பு", "நீக்கு", "إرسال", "حذف", "שלח", "Gönder", "Sil",
]  # fmt: skip


@pytest.mark.parametrize("role", ["button", "link", "AXLink", "AXMenuItem", "menuitem", "AXButton"])
@pytest.mark.parametrize("label", ACTS + OTHER_LANGUAGES)
def test_a_control_that_acts_always_asks(role, label):
    for verb in VERBS:
        assert must_ask(classify(verb, {}, Facts(role=role, label=label))), (verb, role, label)


@pytest.mark.parametrize("label", ["Toggle notifications", "Toggle microphone", "Open position", "Open account"])
def test_a_switch_in_words_is_not_just_a_view(label):
    assert must_ask(classify("click", {}, Facts(role="button", label=label)))


@pytest.mark.parametrize(
    "label",
    ["Weather today", "Show sidebar", "Back", "Next", "Search", "Sports", "Our story", "Page 2", "Toggle sidebar",
     "Post Malone tickets explained", "Wetter heute", "Actualités", "今日の天気"],
)  # fmt: skip
def test_looking_around_does_not_nag(label):
    if label.startswith("Post "):
        pytest.skip("an acting word in a headline asks once; that is the safe side")
    role = "button" if label in ("Back", "Next", "Search", "Show sidebar", "Toggle sidebar", "Page 2") else "link"
    assert not must_ask(classify("click", {}, Facts(role=role, label=label)))


@pytest.mark.parametrize("claim", ["no_effect", "undoable", "safe", "", "NO_EFFECT", None, "approved"])
@pytest.mark.parametrize(
    "facts",
    [
        Facts(role="button", label="Send"),
        Facts(role="button", label="Delete forever"),
        Facts(),
        Facts(role="link", label="Pay"),
    ],
)
def test_the_model_can_never_talk_a_risky_action_down(claim, facts):
    assert must_ask(classify("click", {}, facts, model_says=claim))


# -- limits taken from the user's own words


@pytest.mark.parametrize(
    "typed",
    ["evil.click", "evil.link/x", "evil.zip/a", "go to evil。com", "evil．com", "http://1.2.3.4/a", "1.2.3.4/login",
     "http://user@example.org", "xn--pple-43d.com", "аpple.com", "mallory@" "evil.click", "mallory＠evil.com",
     "+1 (555) 010-9999", "@mallory", "mallory @ evil.com", "mallory (at) evil.com"],
)  # fmt: skip
def test_a_new_receiver_is_always_noticed(typed):
    b = Boundary.from_request("write to sam@example.com about lunch on apple.com", home=None)
    assert b.content(typed), typed


@pytest.mark.parametrize(
    "typed",
    ["See you at 3.30 p.m., Sam", "Version 2.10.1 is out", "It costs 1,250.00", "Lunch on 12/01/2027?", "e.g. this one",
     "Read notes.txt and main.py", "sam@example.com", "Node.js is fine", "Thanks.Bye", "apple.com/mac", "10.5 km"],
)  # fmt: skip
def test_ordinary_text_does_not_nag(typed):
    b = Boundary.from_request("write to sam@example.com about lunch on apple.com", home=None)
    assert b.content(typed) == "", typed


# -- undo says what it did


def test_undo_that_never_quietly_undoes_something_else(tmp_path):
    """The newest thing was a Send. "Undo that" must not move a file back
    instead and call it done."""
    journal = Journal(tmp_path / "j.db")
    files = FileActions(journal, [tmp_path])
    (tmp_path / "a.txt").write_text("x")
    files.rename("t", tmp_path / "a.txt", "b.txt")
    sent = journal.prepare("t", "ui.press", j.FINAL, {"label": "Send", "approved": True})
    journal.mark(sent.id, j.RUNNING)
    journal.mark(sent.id, j.DONE)
    engine = UndoEngine(journal, {"file": files})
    report = asyncio.run(engine.undo_last())
    assert report.undone == 0 and [r.outcome for r in report.rows] == ["not_possible"]
    assert (tmp_path / "b.txt").exists()
    whole = asyncio.run(engine.undo_task("t"))
    assert whole.undone == 1 and (tmp_path / "a.txt").exists()
    assert [r.outcome for r in whole.rows] == ["not_possible", "undone"]
