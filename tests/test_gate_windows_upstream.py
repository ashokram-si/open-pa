"""Windows commands that got past the upstream gate (issues #3091 to #3103,
#3206 and #1797): each kind is refused or asked about here, and the harmless
commands and sentences next to them still pass. The Rust gate reads the same
cases (clients/brain/gate/tests/windows_upstream.rs)."""

import json
from pathlib import Path

import pytest

from brain_host import as_brain_host

from openpa.commands import Command
from openpa.safety.gate import DEFENDER_REASON, SafetyGate

CASES = json.loads(
    (Path(__file__).parents[1] / "clients/brain/gate/tests/fixtures/windows_upstream.json").read_text(encoding="utf-8")
)


@pytest.fixture(autouse=True)
def _windows_brain(monkeypatch):
    as_brain_host(monkeypatch, "windows")


def verdict(text):
    return SafetyGate(platform="windows").rule_check(Command("type", {"text": text}, raw=""))


@pytest.mark.parametrize("text", [t for texts in CASES["deny"].values() for t in texts])
def test_destructive_windows_commands_are_refused(text):
    assert verdict(text).action == "deny"


@pytest.mark.parametrize("text", CASES["ask"]["#1797"])
def test_defender_service_changes_ask_or_are_refused(text):
    v = verdict(text)
    if " delete " in text:  # deleting any service was refused before
        assert v.action == "deny"
    else:
        assert (v.action, v.reason) == ("confirm", DEFENDER_REASON)


@pytest.mark.parametrize("text", CASES["allow"])
def test_harmless_commands_and_prose_pass(text):
    assert verdict(text) is None
