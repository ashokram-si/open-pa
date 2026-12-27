"""The front page tells the truth (OPA-rel-9): links that work, the numbers of
the real demo, and nothing we can't prove."""

import re
from pathlib import Path

import pytest

from openpa.undo.demo import SAMPLES

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")


def anchors(page: Path) -> set[str]:
    """GitHub's own ids: lower case, no punctuation, -1 for a second one."""
    seen, out = {}, set()
    for title in re.findall(r"^#+ (.+)$", page.read_text(encoding="utf-8"), re.M):
        slug = re.sub(r"[^\w\- ]", "", re.sub(r"\]\([^)]*\)", "", title).lower()).replace(" ", "-")
        out.add(slug if slug not in seen else f"{slug}-{seen[slug]}")
        seen[slug] = seen.get(slug, 0) + 1
    return out


@pytest.mark.parametrize(
    "name", ["README.md", "docs/test-sessions.md", "docs/device-checks.md", "docs/windows-test.md"]
)
def test_every_link_leads_somewhere(name):
    page = ROOT / name
    text = page.read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'src="([^"]+)"', text)
    assert links
    for link in links:
        if re.match(r"https?:", link):
            continue
        path, _, anchor = link.partition("#")
        target = (page.parent / path).resolve() if path else page
        assert target.exists(), link
        assert not anchor or anchor in anchors(target), link


def test_the_numbers_are_those_of_the_demo():
    assert f"{len(SAMPLES)} files moved" in README and "19 changes in all" in README  # test_undo_tidy counts them
    assert f"{len(SAMPLES)} of {len(SAMPLES)}" in (ROOT / "assets/hero.svg").read_text(encoding="utf-8")


def test_it_says_what_is_not_there_yet():
    assert "Nothing is released yet" in README and "has never run on a real Windows PC" in README
    assert "it can't open apps" in README and "FREE-MODELS.md" in README


def test_it_claims_nothing_we_can_not_prove():
    assert not re.search(
        r"undo for every|nobody else|no one else|only assistant|\bfast\w*\b|\b\d+ ?(?:ms|milliseconds?|seconds?)\b",
        README,
        re.I,
    )
