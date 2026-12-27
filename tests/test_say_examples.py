""" "What can I say?" in both apps: the same phrases, the ones that were
measured (SHOWN in benchmarks/speech/more_sets.py), and each does something
here without a model."""

import ast
import json
import re
from pathlib import Path

import pytest

from openpa import instant
from openpa.audio.heard import control, judge

ROOT = Path(__file__).parents[1]
TREE = ast.parse((ROOT / "benchmarks/speech/more_sets.py").read_text(encoding="utf-8"))
SHOWN = next(
    ast.literal_eval(n.value)
    for n in TREE.body
    if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "SHOWN"
)


def test_both_apps_show_the_measured_phrases():
    swift = (ROOT / "app/Sources/OpenPACore/Protocol.swift").read_text(encoding="utf-8")
    assert re.findall(r'\(say: "([^"]+)"', swift) == SHOWN
    for language in ("en", "nl"):
        words = json.loads((ROOT / f"clients/app/locales/{language}.json").read_text(encoding="utf-8"))
        # The commands are English in every language.
        assert [words[k] for k in sorted(words) if re.fullmatch(r"say\.\d", k)] == SHOWN
    assert f'v-for="n in {len(SHOWN)}"' in (ROOT / "clients/app/ui/src/App.vue").read_text(encoding="utf-8")


@pytest.mark.parametrize("phrase", SHOWN)
@pytest.mark.parametrize("platform", ["macos", "windows"])
def test_each_phrase_works_without_a_model(phrase, platform):
    assert judge(phrase, 0.9) == "run"
    assert control(phrase) or instant.match(phrase, platform=platform)
