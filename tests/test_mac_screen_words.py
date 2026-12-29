"""The Mac app's screen texts (app/Resources/Screens) match the Swift code they translate."""

import json
import plistlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted((ROOT / "app/Resources/Screens").glob("*.json"))
BLANK = re.compile(r"%(?:\d+\$)?(lld|@)")


def words(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def swift():
    text = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "app/Sources").rglob("*.swift"))
    return text.replace("\\u{201C}", "\u201c").replace("\\u{201D}", "\u201d")


def test_every_language_has_the_same_texts():
    assert [p.stem for p in FILES] == ["hi", "nl", "ta"]
    assert len({tuple(sorted(words(p))) for p in FILES}) == 1


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_the_blanks_are_kept(path):
    for english, text in words(path).items():
        assert text.strip() and "\u2014" not in text, english
        assert sorted(BLANK.findall(english)) == sorted(BLANK.findall(text)), english


def test_every_text_is_still_in_the_app(swift):
    """English that was changed in the code would silently lose its translation."""
    gone = [e for e in words(FILES[0]) if not all(part in swift for part in BLANK.split(e) if part not in ("lld", "@"))]
    assert not gone


def test_privacy_statements_stay_in_english():
    """Until a native speaker has checked them: a wrong one would mislead about what leaves the Mac."""
    said = re.compile(r"screen (stays|goes)|voice (stays|is sent|goes)|may (read|train)|streams", re.I)
    assert not [e for e in words(FILES[0]) if said.search(e)]


def test_the_build_makes_the_tables(tmp_path):
    subprocess.run([sys.executable, ROOT / "app/scripts/screen-words.py", tmp_path], check=True)
    assert plistlib.loads((tmp_path / "hi.lproj/Localizable.strings").read_bytes()) == words(
        ROOT / "app/Resources/Screens/hi.json"
    )
    assert (tmp_path / "en.lproj/Localizable.strings").exists()
