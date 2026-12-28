"""The receipt's cost is the service's own number, or it says there is none."""

from types import SimpleNamespace as NS

import pytest

from openpa.server.undoing import SessionUndo
from openpa.undo import journal as j
from openpa.undo import overview
from openpa.undo.receipt import TaskRecord, build, cost_of, dollars


@pytest.fixture
def log(tmp_path):
    log = j.Journal(tmp_path / "undo.sqlite")
    yield log
    log.close()


def ended(log, task, sent, paid=None, local=False):
    r = TaskRecord(log, task, "do it", "OpenRouter x", local=local)
    r.end("finished", sent, **({} if paid is None else {"paid": paid}))
    return build(log, task)


@pytest.mark.parametrize(
    "sent, paid, says",
    [
        ({"requests": 2}, (0.0012, 2, 0), "Cost: $0.0012, as the AI service reported."),
        ({"requests": 2, "screenshots": 2}, (0.0, 2, 0), "Cost: free, as the AI service reported."),
        ({"requests": 2}, (0.0, 0, 0), "Cost: not reported by the AI service."),
        ({"requests": 3, "recordings": 1}, (0.5, 2, 0), "Cost: $0.50, as the AI service reported; not reported for 2."),
        ({"requests": 2}, (0.0, 0, 2), "Cost: 2 counted toward your plan."),
        ({"requests": 1}, (0.00001, 1, 0), "Cost: less than $0.0001, as the AI service reported."),
    ],
)
def test_the_price_is_what_was_reported(log, sent, paid, says):
    r = ended(log, "t", sent, dict(zip(("usd", "reported", "plan"), paid)))
    assert r.as_text().splitlines()[-1] == says and r.as_dict()["cost"]["usd"] == paid[0]


def test_no_line_where_there_is_nothing_to_say(log):
    zero = {"usd": 0.0, "reported": 0, "plan": 0}
    for n, r in enumerate(
        [
            ended(log, "a", {"requests": 0}, zero),
            ended(log, "b", {"requests": 1}),
            ended(log, "c", {}, zero, local=True),
        ]
    ):
        assert "cost" not in r.as_dict() and "Cost" not in r.as_text(), n
    assert cost_of({"sent": None, "paid": zero}) is None


def test_only_a_real_number_counts():
    u = SessionUndo.__new__(SessionUndo)
    u.sent, u.paid = {"requests": 0}, {"usd": 0.0, "reported": 0, "plan": 0}
    for name, usd in (
        ("openrouter:a", 0.002),
        ("openrouter:b", None),
        ("openai:c", True),
        ("openai:d", -1),
        ("codex:e", None),
    ):
        u.costed(name, NS(cost_usd=usd))
    assert u.paid == {"usd": 0.002, "reported": 1, "plan": 1}
    u.sent = None  # no task runs
    u.costed("openrouter:a", NS(cost_usd=1.0))
    assert u.paid["usd"] == 0.002


def test_the_overview_adds_them_up(log):
    ended(log, "a", {"requests": 2}, {"usd": 0.01, "reported": 1, "plan": 0})
    ended(log, "b", {"requests": 3})  # from before costs were kept
    ended(log, "c", {}, local=True)
    assert overview.build(log)["cost"] == {"usd": 0.01, "reported": 1, "plan": 0, "unknown": 4}


def test_dollars():
    assert [dollars(x) for x in (0.0, 0.0999, 0.1, 12)] == ["$0.0000", "$0.0999", "$0.10", "$12.00"]
