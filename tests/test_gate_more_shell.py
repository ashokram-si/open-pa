r"""Shell text the deny patterns missed (Freefall issues 3083 to 3105, 3205,
3206, 2738). Cases adapted from the Freefall pull requests named there.

Every case goes through SafetyGate.check with confirmations off, the
strictest setting to get right: "deny" never runs, "ask" still asks, and
"run" is ordinary text the new rules must leave alone."""

import asyncio
import json
import time
from pathlib import Path

import pytest

from brain_host import as_brain_host
from openpa.commands import Command
from openpa.decide.fake import FakeDecider
from openpa.safety.gate import SafetyGate

FOCUS = {"role": "AXTextArea", "title": "Terminal text"}

# Read by the Rust gate too (clients/brain/gate/tests/more_shell.rs), by issue.
CASES = [
    tuple(case)
    for cases in json.loads(
        (Path(__file__).parents[1] / "clients/brain/gate/tests/fixtures/more_shell.json").read_text(encoding="utf-8")
    ).values()
    for case in cases
]


@pytest.mark.parametrize("platform, want, text", CASES)
def test_hidden_shell_text(monkeypatch, platform, want, text):
    as_brain_host(monkeypatch, platform)
    gate = SafetyGate(FakeDecider({"risk": 0}), platform=platform, confirmations=False)
    gate.targets = lambda cmd: [FOCUS]
    verdict = asyncio.run(gate.check(Command("type", {"text": text}, "type ...")))
    got = {"allow": "run", "confirm": "ask", "deny": "deny"}[verdict.action]
    assert got == want, (text, verdict)


@pytest.mark.parametrize(
    "piece", ["dd ", "find ", "wipefs ", "$(", "$(a)", "for %a ", "if 1==1 ", "cmd /c ", '"a\\', "chmod -R "]
)
def test_the_extra_patterns_stay_fast_at_the_type_limit(monkeypatch, piece):
    as_brain_host(monkeypatch, "windows")
    gate = SafetyGate(None, platform="windows")
    text = (piece * 2000)[:2000]
    t0 = time.perf_counter()
    gate.text_rules(text)
    assert time.perf_counter() - t0 < 0.5
