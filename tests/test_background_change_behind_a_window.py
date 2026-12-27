"""freefall 3394: in Background the app can react behind another window. The
picture stays the same, but the client's list of elements shows the reaction.
The planner was told "No visible screen change", so it could do a thing that
worked a second time. Now the done check decides. The list alone never makes a
task done. No model, no OS input, no real screen."""

import asyncio

import pytest

from openpa.decide.fake import FakeDecider
from openpa.elements import ElementStore
from openpa.types import Frame

from test_brain import DISPLAY, _clicks, _live
from test_elements import RESULT, table

SIZE = (1280, 831)
CLOCK = dict(RESULT, n=5, id="clock", title="", label="", value="10:41")


def run(
    after, *, p=0.9, captured=1.6, seq=None, before=(RESULT,), size=SIZE, background=True, line="click 746 519", **cfg
):
    """One line, then done. `after`: the elements the client reports next."""
    brain, planner, backend, _ = _live(
        [f'{line}\ndone "opened"\n', 'done "already open"\n'],
        decider=FakeDecider({"risk": 0, "step_done": p}),
        early_done_threshold=None,
        background=background,
        **{"max_turns": 2, **cfg},
    )
    brain.elements = ElementStore()
    brain.elements.put(table(*before, seq=1, size=SIZE))
    execute = brain.executor.execute

    async def act(cmd, frame):
        res = await execute(cmd, frame)
        if cmd.raw == line:
            t = brain.clock.now()
            brain.ring.push(Frame(frame.jpeg, *SIZE, t, display=DISPLAY, changed=False, meta={"captured": captured}))
            if after is not None:
                newest = brain.ring.newest().seq if seq is None else seq
                brain.elements.put(table(*after, table="t2", seq=newest, size=size))
            res.posted_client_t, res.posted_t = 1.5, t + 0.05
        return res

    brain.executor.execute = act
    result = asyncio.run(brain.run("open search results"))
    said = "\n".join(str(c["messages"][1].content) for c in planner.calls[1:])
    return result, planner, backend, said


FOUND = (dict(RESULT, value="3 results"),)


@pytest.mark.parametrize("line", ["click 746 519", "press return"])
def test_a_reaction_only_the_elements_show_is_not_called_no_effect(line):
    result, planner, _, _ = run(FOUND, line=line)
    assert (result.status, result.summary, result.verified_p) == ("done", "opened", 0.9)
    assert len(planner.calls) == 1


def test_the_elements_alone_never_make_it_done():
    result, _, backend, said = run(FOUND, p=0.1)
    assert result.status == "unverified"
    assert "No visible screen change" not in said and "did not take effect" not in said
    assert "the app's elements did" in said
    assert _clicks(backend) == 1


@pytest.mark.parametrize(
    "case",
    [
        dict(after=(RESULT,)),  # the same elements
        dict(after=None),  # no newer list
        dict(after=FOUND, seq=1),  # read on the picture before the click
        dict(after=FOUND, captured=1.4),  # that picture was taken before the click
        dict(after=FOUND, size=(640, 400)),  # another window size
        dict(before=(RESULT, CLOCK), after=(RESULT, dict(CLOCK, value="10:42"))),  # only a clock moved on
        dict(after=(dict(RESULT, x=20),)),  # it only moved
        dict(after=FOUND, background=False),  # Drive: the window is in front, the picture tells
    ],
)
def test_without_a_fresh_reaction_it_is_still_no_effect(case):
    _, planner, _, said = run(**case)
    assert len(planner.calls) == 2 and "No visible screen change" in said


def test_without_the_done_check_the_elements_do_not_count():
    _, _, _, said = run(FOUND, verify_done=False)
    assert "No visible screen change" in said
