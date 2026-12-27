"""freefall 2033: the check that a task is done overlaps the next planner turn.
When it says done, that turn is dropped, and with it an answer or a question
that had arrived complete: the user got "done" and no answer. A complete reply
that only talks to the user is delivered first; one that acts stays dropped.
No model, no OS input, no real screen."""

import asyncio

import pytest

from openpa.decide.fake import FakeDecider

from test_brain import clicks, make

SCROLL = "scroll 30 20 0 32\n"


def run(reply, p=0.9, *, checked_late=True, stop=False, delay=0.0, truncated=False):
    """Turn 1 scrolls; `reply` is turn 2, held while the check runs."""
    ref = []

    class Check(FakeDecider):
        async def decide(self, questions, **kwargs):
            if "step_done" in [q.name for q in questions]:
                brain = ref[0]
                if checked_late:  # the whole reply is in, its lines are held
                    for _ in range(200):
                        if len(brain.provider.calls) > 1 and brain.provider.timing.done_at is not None:
                            break
                        await asyncio.sleep(0.005)
                    await asyncio.sleep(0.02)
                if stop:
                    brain.killswitch.trigger("Esc pressed twice")
            return await super().decide(questions, **kwargs)

    brain, provider, backend, _ = make(
        [SCROLL, reply, 'done "again"\n'],
        decider=Check({"risk": 0, "step_done": p}),
        delay=delay,
        app_response_timeout_s=0.05,
    )
    ref.append(brain)
    brain.cfg.dry_run = False
    if truncated:
        mark = type(provider.timing).mark_done

        def cut(timing):
            mark(timing)
            timing.truncated = len(provider.calls) > 1

        type(provider.timing).mark_done, old = cut, mark
        try:
            result = asyncio.run(brain.run("how many entries?"))
        finally:
            type(provider.timing).mark_done = old
    else:
        result = asyncio.run(brain.run("how many entries?"))
    return result, brain, provider, backend, [t.command for t in result.timings]


@pytest.mark.parametrize("p", [0.8, 1.0])
def test_a_complete_answer_is_delivered_before_done(p):
    result, _, provider, _, ran = run('answer "Two entries"\ndone "Checked the list"\n', p)
    assert ran == [SCROLL.strip(), 'answer "Two entries"', 'done "Checked the list"']
    assert (result.status, result.summary, result.verified_p) == ("done", "Checked the list", p)
    assert len(provider.calls) == 2


def test_a_complete_question_reaches_the_user():
    result, brain, provider, _, ran = run('say "Which list?"\n')
    assert ran[-1] == 'say "Which list?"' and brain.said == ["Which list?"]
    assert (result.status, result.summary) == ("asked", "Which list?")
    assert len(provider.calls) == 2


def test_a_statement_is_not_a_question():
    result, brain, _, _, _ = run('say "There are two entries."\n')
    assert brain.said == ["There are two entries."]
    assert (result.status, result.summary) == ("done", "There are two entries.")


@pytest.mark.parametrize(
    "reply",
    [
        'click 20 20\ndone "x"\n',
        'answer "Two"\nclick 20 20\ndone "x"\n',
        'say "Which list?"\npress return\n',
        'done "x"\n',
        'answer "Two"\nclick 99999 10\n',
    ],
)
def test_a_reply_that_acts_or_says_nothing_stays_dropped(reply):
    result, brain, _, backend, ran = run(reply)
    assert ran == [SCROLL.strip()] and not clicks(backend) and not brain.said
    assert result.status == "done" and result.verified_p == 0.9


def test_a_reply_still_arriving_is_not_waited_for():
    result, _, _, _, ran = run('answer "Two entries"\ndone "x"\n', checked_late=False, delay=0.05)
    assert ran == [SCROLL.strip()] and result.status == "done"


def test_a_reply_cut_at_the_token_limit_is_not_delivered():
    result, _, _, _, ran = run('answer "Two entries"\nanswer "and one', truncated=True)
    assert ran == [SCROLL.strip()] and result.status == "done"


def test_stop_still_wins():
    result, brain, _, _, ran = run('answer "Two entries"\ndone "x"\n', stop=True)
    assert ran == [SCROLL.strip()] and result.status == "stopped"
