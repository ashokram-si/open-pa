"""What the model is told when an action may not have worked.

freefall 1663: Page Up moved nothing and was simply sent again.
freefall 3400: on a screen that moves by itself (a video) the same Play click
twice went by without a word, and the second one stops what the first started."""

import asyncio

import pytest

from openpa.types import Frame
from test_brain import DISPLAY, make


def told(provider, turn):
    return provider.calls[turn]["messages"][1].content


@pytest.mark.parametrize("line", ["press pageup", "press pagedown", "press end", "scroll 640 400 0 500"])
def test_paging_that_moves_nothing_is_said_and_is_not_done(line):
    brain, provider, _, _ = make(
        [f'{line}\ndone "went up"\n', 'done "already there"\n'],
        dry_run=False,
        app_response_timeout_s=0.01,
        early_done_threshold=None,
    )
    brain.gate.confirmations = False
    result = asyncio.run(brain.run("page up once"))
    assert result.status == "done" and len(provider.calls) == 2
    assert f"No visible screen change after {line}" in told(provider, 1)


@pytest.mark.parametrize("line", ["press shift+end", "press a", "press escape"])
def test_other_keys_may_change_nothing_you_can_see(line):
    brain, provider, _, _ = make(
        [f"{line}\n", 'done "ok"\n'], dry_run=False, app_response_timeout_s=0.01, early_done_threshold=None
    )
    brain.gate.confirmations = False
    asyncio.run(brain.run("select to the end"))
    assert "No visible screen change" not in told(provider, 1)


def moving(lines):
    """A brain whose screen changes after every action, as a video does."""
    brain, provider, backend, _ = make(lines, dry_run=False, app_response_timeout_s=0.01, early_done_threshold=None)
    brain.gate.confirmations = False
    run = brain.executor.execute

    async def execute(cmd, frame):
        res = await run(cmd, frame)
        t = brain.ring.newest().t
        brain.ring.push(Frame(b"\xff\xd8video" + bytes([brain.ring.seq]), 1280, 831, t, display=DISPLAY))
        return res

    brain.executor.execute = execute
    return brain, provider


def test_the_same_click_on_a_moving_screen_asks_for_a_look_first():
    brain, provider = moving(["click 746 519\n", "click 746 519\n", 'done "playing"\n'])
    asyncio.run(brain.run("play the video"))
    assert "same actions again while the screen changed" not in told(provider, 1)
    assert "same actions again while the screen changed" in told(provider, 2)


def test_other_clicks_on_a_moving_screen_are_left_alone():
    brain, provider = moving(["click 746 519\n", "click 100 200\n", 'done "ok"\n'])
    asyncio.run(brain.run("play the video"))
    assert "same actions again" not in told(provider, 2)
